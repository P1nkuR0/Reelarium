"""Probe and sample video without enumerating all frames."""

import os, ctypes, msvcrt
from ctypes import wintypes as win
from contextlib import contextmanager


@contextmanager
def open_video(path):
    # Let an in-progress preview survive our own Windows rename.
    create = ctypes.WinDLL("kernel32", use_last_error=True).CreateFileW
    create.argtypes = [
        win.LPCWSTR,
        win.DWORD,
        win.DWORD,
        win.LPVOID,
        win.DWORD,
        win.DWORD,
        win.HANDLE,
    ]
    create.restype = win.HANDLE
    handle = create(str(path), 0x80000000, 7, None, 3, 0, None)
    if handle == win.HANDLE(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    with os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY), "rb") as f:
        with av.open(f) as container:
            yield container


from io import BytesIO
from threading import Condition, Thread
from heapq import heapify, heappop, heappush
from PySide6.QtCore import QObject, Signal, QRect, Qt
from PySide6.QtGui import QImageReader, QImage
import av
from PIL import Image, ImageChops, ImageStat, ImageDraw, ImageFont
from library import ART, cache, actual, exists


def clock(seconds):
    m, s = divmod(int(seconds), 60)
    return f"{m//60:02}:{m%60:02}:{s:02}"


def duration(c, s):
    return (
        float(s.duration * s.time_base)
        if s.duration
        else (c.duration or 0) / av.time_base
    )


def probe(path):
    with open_video(path) as c:
        s = c.streams.video[0]
        w, h = s.cctx.width, s.cctx.height
        frame = next(c.decode(s), None)
        if frame and frame.rotation % 180:
            w, h = h, w
        return dict(width=w, height=h, duration_ms=int(duration(c, s) * 1000))


def sample(c, s, t, ordinary=False):
    start = s.start_time or 0
    try:
        c.seek(start + int(max(0, t) / s.time_base), stream=s, backward=True)
        s.codec_context.skip_frame = "DEFAULT" if ordinary else "NONKEY"
        for i, f in enumerate(c.decode(s)):
            sec = float(((f.pts if f.pts is not None else start) - start) * s.time_base)
            if ordinary and sec < t and i < 30:
                continue
            scale = min(1, 640 / max(f.width, f.height))
            im = f.reformat(
                width=max(1, round(f.width * scale)),
                height=max(1, round(f.height * scale)),
                format="rgb24",
            ).to_image()
            if f.rotation:
                im = im.rotate(f.rotation, expand=True)
            thumb = im.resize((64, 36)).convert("L")
            return max(0, sec), im, thumb
    except (av.FFmpegError, EOFError):
        pass


def choose(c, s, t, lo, hi, prev, edge=0):
    span = min(30, hi - lo)
    offsets = [0, 0.15, 1, 4, 12, 30] if edge else [0, 0.2, -0.2, 0.5, -0.5]
    best = None
    score = -1
    tried = set()
    for i, o in enumerate(offsets + [0]):
        at = min(hi, max(lo, t + (edge * min(o, span) if edge else o * span)))
        if at in tried and i < len(offsets):
            continue
        tried.add(at)
        item = sample(c, s, at, i == len(offsets))
        if not item:
            continue
        sec, im, thumb = item
        if prev and sec <= prev[0] + 0.001 or sec > hi + 0.05:
            continue
        if edge and sec < lo - 0.05:
            continue
        mean = ImageStat.Stat(thumb).mean[0]
        delta = (
            ImageStat.Stat(ImageChops.difference(prev[2], thumb)).mean[0]
            if prev
            else 100
        )
        value = (100 if mean > 9 else 0) + delta
        if value > score:
            best = item
            score = value
        if mean > 9 and delta >= 9:
            break
    return best


def sheet(path, cancel=lambda: False):
    with open_video(path) as c:
        s = c.streams.video[0]
        end = max(0.001, duration(c, s))
        count = min(30, max(6, int(end // 60) + 1))
        limit = min(30, end * 0.18)
        first = choose(c, s, 0, 0, limit, None, 1)
        last = choose(c, s, end - 0.001, end - limit, end, None, -1)
        frames = [first] if first else []
        lo = first[0] if first else 0
        hi = last[0] if last and last[0] > lo else end
        step = (hi - lo) / (count - 1)
        for i in range(1, count - 1):
            if cancel():
                return
            t = lo + step * i
            item = choose(
                c,
                s,
                t,
                t - step * 0.49,
                t + step * 0.49,
                frames[-1] if frames else None,
            )
            if item:
                frames.append(item)
        if last and (not frames or last[0] > frames[-1][0] + 0.001):
            frames.append(last)
    if not frames:
        raise ValueError("没有可解码画面")
    w, h = frames[0][1].size
    atlas = Image.new(
        "RGB", (w * min(6, len(frames)), h * ((len(frames) + 5) // 6)), "#171a20"
    )
    font = ImageFont.load_default(size=max(9, min(22, w // 10, h // 5)))
    for i, (sec, im, _) in enumerate(frames):
        ImageDraw.Draw(im).text(
            (6, h - 6),
            clock(sec),
            anchor="ls",
            font=font,
            fill="white",
            stroke_width=2,
            stroke_fill="black",
        )
        atlas.paste(im, ((i % 6) * w, (i // 6) * h))
    buf = BytesIO()
    atlas.save(buf, "JPEG", quality=87)
    return buf.getvalue()


def video_cover(lib, p, key, info):
    """Read one tile from an existing contact sheet, or sample a single video."""
    dest = (
        ART / lib.data["videos"][key]["thumbnail_filename"]
        if key
        else cache(lib.ids.get(p))
    )
    reader = QImageReader(str(lib.root / dest))
    size = reader.size()
    if size.isValid() and info and info.get("width") and info.get("height"):
        w, h = info["width"], info["height"]
        scale = min(1, 640 / max(w, h))
        w, h = max(1, round(w * scale)), max(1, round(h * scale))
        cols, rows = size.width() // w, size.height() // h
        if cols and rows and not size.width() % w and not size.height() % h:
            # The last row can be incomplete. Pick the middle of a full row.
            x = (cols // 2) * w
            y = ((rows - 1) // 2) * h
            reader.setClipRect(QRect(x, y, w, h))
            image = reader.read()
            if not image.isNull():
                return image
    with open_video(lib.root / p) as c:
        stream = c.streams.video[0]
        end = duration(c, stream)
        frame = choose(c, stream, end * 0.45, 0, end, None)
        if frame:
            image = frame[1]
            return QImage(
                image.tobytes(), image.width, image.height, QImage.Format_RGB888
            ).copy()
    return QImage()


class Queue(QObject):
    info = Signal(object, object)
    image = Signal(object, object)
    error = Signal(str)

    def __init__(self, lib):
        super().__init__()
        self.lib = lib
        self.cv = Condition()
        self.jobs = {}
        self.stop = False
        self.jobs = {"info": [], "sheet": []}
        self.ready = set()
        self.thread = Thread(target=self.run, args=("sheet",), daemon=True)
        self.prober = Thread(target=self.run, args=("info",), daemon=True)
        self.thread.start()
        self.prober.start()

    def order(self, visible, all_files, known, write):
        with self.cv:
            self.jobs = {
                kind: [item for item in tasks if item[0] == 0]
                for kind, tasks in self.jobs.items()
            }
            for i, (p, key) in enumerate(dict.fromkeys(visible + all_files)):
                if p not in known:
                    self.jobs["info"].append((1, i, p, key))
                if write and p not in self.ready:
                    self.jobs["sheet"].append((2 if not key else 3, i, p, key))
            for tasks in self.jobs.values():
                heapify(tasks)
            self.cv.notify_all()

    def urgent(self, p, key):
        with self.cv:
            heappush(self.jobs["sheet"], (0, -self._request_id(), p, key))
            self.cv.notify_all()

    def _request_id(self):
        self.serial = getattr(self, "serial", 0) + 1
        return self.serial

    def close(self):
        with self.cv:
            self.stop = True
            self.cv.notify_all()

    def run(self, kind):
        while True:
            with self.cv:
                self.cv.wait_for(lambda: self.stop or self.jobs[kind])
                if self.stop:
                    return
                priority, _, p, key = heappop(self.jobs[kind])
                if kind == "sheet" and priority and p in self.ready:
                    continue
            try:
                if kind == "info":
                    self.info.emit(p, probe(self.lib.root / p))
                else:
                    self.generate(p, key, priority)
            except Exception as e:
                if kind == "info":
                    self.info.emit(p, {})
                if priority == 0:
                    self.error.emit(str(e))

    def generate(self, p, key, priority):
        lib = self.lib
        if key:
            r = lib.data["videos"][key]
            dest = ART / r["thumbnail_filename"]
        else:
            dest = cache(lib.ids.get(p))
        target = lib.root / dest
        if not exists(target):
            if not lib.mine():
                raise PermissionError("图集尚未生成，需要获取修改权")

            def interrupted():
                with self.cv:
                    tasks = self.jobs["sheet"]
                    return self.stop or (
                        priority > 0 and tasks and tasks[0][0] == 0 and tasks[0][2] != p
                    )

            data = sheet(lib.root / p, interrupted)
            if not data or self.stop:
                if not self.stop:
                    with self.cv:
                        heappush(self.jobs["sheet"], (priority, 0, p, key))
                return
            with lib.lock():
                if self.stop:
                    return
                lib.guard()
                if not exists(lib.root / p):
                    return
                if (
                    key
                    and lib.data["videos"].get(key, {}).get("thumbnail_filename")
                    != dest.name
                ):
                    return
                tmp = target.with_suffix(".tmp")
                tmp.write_bytes(data)
                tmp.replace(target)
        with self.cv:
            self.ready.add(p)
        if priority == 0:
            self.image.emit(p, target)
