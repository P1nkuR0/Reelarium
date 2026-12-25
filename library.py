"""Windows video library. All persistent video paths are relative to the library root."""

import hashlib, os, json, secrets, socket, time, msvcrt, stat, re
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from copy import deepcopy
from collections import defaultdict
from threading import Lock, RLock

OUT = Path("Reelarium")
ART = OUT / "缩略图"
CACHE = ART / "待整理"
EXT = set(
    ".mp4 .mkv .avi .mov .wmv .flv .webm .m4v .ts .m2ts .mpg .mpeg .rmvb .rm .3gp .vob .mts .asf".split()
)
DEFAULT = ["S", "A", "B", "C", "Oth", "Del"]
BAD = '\\/:*?"<>|'


def check(s, kind="文件名"):
    if not s or not s.strip() or s.endswith((" ", ".")):
        raise ValueError(f"{kind}为空或末尾含空格、点号")
    for c in s:
        if c in BAD or ord(c) < 32 or (kind == "Tag" and c in ".[]"):
            raise ValueError(f"{kind} 中不能包含「{c}」")
    if units(s) > 255 or (kind != "Tag" and Path(s).is_reserved()):
        raise ValueError("名称过长或属于系统保留名称")
    if kind == "评级" and (
        s.lower() in ("缩略图", "缺失", "全部", "reelarium.json", "reelarium.tmp")
        or s.startswith(".")
    ):
        raise ValueError("评级名称与系统目录冲突")
    return s


def units(s):
    return len(s.encode("utf-16-le")) // 2


def exists(p):
    try:
        p.stat()
        return True
    except FileNotFoundError:
        return False


def fingerprint(p):
    with p.open("rb") as f:
        size = os.fstat(f.fileno()).st_size
        b = f.read(1048576)
        if len(b) != min(size, 1048576):
            raise IOError("读取视频失败")
        return f"{size}:" + hashlib.blake2b(b, digest_size=16).hexdigest()


def atomic(p, data):
    tmp = p.with_name("." + p.name + ".tmp")
    with tmp.open("w", encoding="utf8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(p)


def read(p):
    return json.loads(p.read_text(encoding="utf8"))


class Fingerprints:
    """Shared per-library cache. Serialize only requests for the same file."""

    def __init__(self, lib):
        self.lib = lib
        self.path = lib.folder / ".reelarium.cache.json"
        self.mutex = RLock()
        self.readers = defaultdict(Lock)
        self.files = {}
        self.dirty = 0
        self.last = time.monotonic()
        try:
            data = read(self.path)
            if data["schema_version"] == 1:
                for name, r in data["files"].items():
                    if (
                        re.fullmatch(r"[0-9]+:[0-9a-f]{32}", r["fingerprint"])
                        and int(r["fingerprint"].split(":")[0]) == r["size"]
                    ):
                        self.files[Path(name)] = r
        except (FileNotFoundError, ValueError, TypeError, KeyError, AttributeError):
            self.files.clear()

    def peek(self, p, st=None):
        with self.mutex:
            hit = self.files.get(p)
            if hit and (
                st is None
                or (hit.get("mtime_ns"), hit["size"]) == (st.st_mtime_ns, st.st_size)
            ):
                return hit["fingerprint"]

    def get(self, p):
        with self.mutex:
            reader = self.readers[p]
        with reader:
            path = self.lib.root / p
            st = path.stat()
            key = self.peek(p, st)
            if key:
                return key
            key = fingerprint(path)
            after = path.stat()
            if (st.st_size, st.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                raise IOError("采样期间文件发生变化")
            self.store(p, key, after)
            return key

    def store(self, p, key, st):
        with self.mutex:
            self.files[p] = dict(
                size=st.st_size, mtime_ns=st.st_mtime_ns, fingerprint=key
            )
            self.dirty += 1

    def remove(self, p):
        with self.mutex:
            if self.files.pop(p, None):
                self.dirty += 1

    def flush(self, force=False):
        if (
            not self.dirty
            or not force
            and self.dirty < 50
            and time.monotonic() - self.last < 2
        ):
            return
        with self.lib.lock():
            if not self.lib.mine():
                return
            with self.mutex:
                count = self.dirty
                data = {p.as_posix(): r for p, r in self.files.items()}
            atomic(self.path, dict(schema_version=1, files=data))
            with self.mutex:
                self.dirty -= count
                self.last = time.monotonic()


def actual(r):
    return OUT / r["rating"] / r["current_filename"]


def cache(key):
    return CACHE / (key.replace(":", "-") + ".jpg")


def standard(r):
    num = r["sequence"]
    prefix = (
        "" if num is None else str(num).zfill(4 if r["rating"] == "Oth" else 3) + "-"
    )
    tags = "".join(f"[{t}]" for t in r["tags"])
    return prefix + tags + ("-" if tags else "") + r["original_filename"]


def numbered(p, i):
    return p if not i else p.with_stem(p.stem + f"-{i}")


def empty():
    return dict(
        schema_version=1,
        revision=0,
        ratings=DEFAULT.copy(),
        tags=[],
        sequences={},
        pending={},
        videos={},
    )


def validate(d):
    d.setdefault("pending", {})
    for key, value in d["pending"].items():
        if key in d["videos"] or not set(value["tags"]) <= set(d["tags"]):
            raise ValueError("待整理标签记录冲突")
    if d["schema_version"] != 1 or not set(DEFAULT) <= set(d["ratings"]):
        raise ValueError("视频库格式异常")
    for g in d["ratings"]:
        check(g, "评级")
    for t in d["tags"]:
        check(t, "Tag")
    paths = set()
    for k, r in d["videos"].items():
        if not re.fullmatch(r"\d+:[a-f0-9]{32}", k) or r["rating"] not in d["ratings"]:
            raise ValueError("无效记录")
        for field in [
            "original_filename",
            "current_filename",
            "thumbnail_filename",
            "source_filename",
        ]:
            check(r[field])
        if actual(r).suffix.lower() not in EXT or not r["thumbnail_filename"].endswith(
            ".jpg"
        ):
            raise ValueError("无效文件类型")
        if not set(r["tags"]) <= set(d["tags"]) or actual(r) in paths:
            raise ValueError("分类记录冲突")
        paths.add(actual(r))
    return d


def strict_walk(root):
    def fail(e):
        raise e

    for base, dirs, files in os.walk(root, onerror=fail):
        dirs[:] = [n for n in dirs if not is_link(Path(base) / n)]
        yield Path(base), dirs, files


def is_link(p):
    return bool(p.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


class Library:
    def __init__(self, root):
        self.root = Path(root).absolute()
        self.root.stat()
        self.folder = self.root / OUT
        self.folder.mkdir(exist_ok=True)
        if is_link(self.folder):
            raise ValueError(f"{OUT} 目录不能是链接")
        self.db = self.folder / "reelarium.json"
        self.log = self.folder / ".pending.json"
        self.owner = self.folder / ".owner.json"
        self.token = secrets.token_hex(12)
        self.data = empty()
        self.missing = set()
        self.ids = Fingerprints(self)
        self.local_lock = Lock()

    @contextmanager
    def lock(self):
        with self.local_lock, (self.folder / ".lock").open("a+b") as f:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)

    def mine(self):
        return exists(self.owner) and read(self.owner)["token"] == self.token

    def load(self, take=False):
        with self.lock():
            self.folder.stat()
            if exists(self.db):
                self.data = validate(read(self.db))
            elif self.data["revision"]:
                raise ValueError("视频库 JSON 不可用")
            if take or not exists(self.owner) or self.mine():
                atomic(self.owner, dict(token=self.token, host=socket.gethostname()))
                if exists(self.log):
                    self.replay(read(self.log))
                if not exists(self.db):
                    atomic(self.db, self.data)
                self.file(CACHE).mkdir(parents=True, exist_ok=True)
                return True
            return False

    def release(self):
        self.ids.flush(True)
        with self.lock():
            if self.mine():
                self.owner.unlink()

    def guard(self):
        if not self.mine():
            raise PermissionError("修改权已转移，请刷新或重新获取修改权")
        if exists(self.log):
            raise RuntimeError("上次操作未完成，请刷新以恢复")
        if read(self.db)["revision"] != self.data["revision"]:
            raise RuntimeError("视频库已变化，请刷新")

    def file(self, p):
        p = Path(p)
        if p.anchor or ".." in p.parts or ":" in str(p):
            raise ValueError("路径异常")
        q = self.root / p
        if not q.resolve().is_relative_to(self.root.resolve()) or any(
            is_link(x)
            for x in [q, *q.parents]
            if x != self.root and x.is_relative_to(self.root) and exists(x)
        ):
            raise ValueError("路径越界或包含链接")
        return q

    def prune(self, p):
        while (
            p != self.root
            and p.is_relative_to(self.root)
            and not p.is_relative_to(self.folder)
        ):
            try:
                p.rmdir()
            except OSError:
                break
            p = p.parent

    def replay(self, j):
        # Each step is restartable after a disconnect between rename and checkpoint.
        d = validate(j["data"])
        if d["revision"] not in (self.data["revision"], self.data["revision"] + 1):
            raise ValueError("恢复记录版本异常")
        while j["moves"]:
            s, t = j["moves"][0]
            a, b = self.file(s), self.file(t)
            if (
                a.suffix.lower() not in EXT | {".jpg"}
                or a.suffix.lower() != b.suffix.lower()
            ):
                raise ValueError("异常移动记录")
            if exists(a):
                b.parent.mkdir(parents=True, exist_ok=True)
                a.rename(b)
            else:
                b.stat()
            j["moves"].pop(0)
            atomic(self.log, j)
            self.prune(a.parent)
        atomic(self.db, d)
        self.data = d
        self.log.unlink()

    def commit(self, d, moves):
        with self.lock():
            self.guard()
            if d["revision"] != self.data["revision"]:
                raise RuntimeError("视频库已变化，请刷新")
            validate(d)
            d["revision"] += 1
            moves = [(a, b) for a, b in moves if a.as_posix() != b.as_posix()]
            first = []
            last = []
            sources = {a for a, b in moves}
            for a, b in moves:
                self.file(a).stat()
                if b in sources:
                    tmp = OUT / (".stage-" + secrets.token_hex(10) + a.suffix)
                    first.append((a, tmp))
                    last.append((tmp, b))
                else:
                    first.append((a, b))
            j = dict(
                data=d, moves=[[a.as_posix(), b.as_posix()] for a, b in first + last]
            )
            atomic(self.log, j)
            try:
                self.replay(j)
            except OSError:
                if (
                    first
                    and len(j["moves"]) == len(first + last)
                    and exists(self.file(first[0][0]))
                ):
                    self.log.unlink()
                raise

    def fit(self, r):
        p = Path(r["original_filename"])
        if not p.stem:
            raise ValueError("基础文件名为空")
        stem = p.stem
        while stem:
            r["original_filename"] = stem + p.suffix
            name = standard(r)
            art = r["rating"] + "-" + Path(name).stem + ".jpg"
            if (
                units(art) <= 249
                and units(name) <= 249
                and max(
                    units(str(self.root / ART / art)),
                    units(str(self.folder / r["rating"] / name)),
                )
                <= 253
            ):
                return
            stem = stem[:-1].rstrip(" .")
        raise ValueError("Tag 或评级太长，无法保留基础文件名")

    def free(self, p, allowed, reserved):
        i = 0
        while True:
            q = numbered(p, i)
            if q not in reserved and (q in allowed or not exists(self.root / q)):
                reserved.add(q)
                return q
            i += 1

    def edit(
        self,
        *,
        src=None,
        key=None,
        rating=None,
        tags=None,
        stem=None,
        info=None,
        preview=False,
    ):
        d = deepcopy(self.data)
        initial = src is not None
        if src is not None:
            if not rating:
                raise ValueError("请选择评级")
            self.file(src)
            k = self.ids.get(src)
            if key and k != key:
                raise ValueError("文件已变化，请刷新")
            if k in d["videos"]:
                raise ValueError("已有整理记录，请刷新")
            pending = d["pending"].pop(k, {})
            if tags is None:
                tags = pending.get("tags", [])
            key = k
            r = d["videos"][k] = dict(
                source_path=src.as_posix(),
                source_filename=src.name,
                original_filename=src.name,
                classified_at=datetime.now().astimezone().isoformat(),
                **(info or {}),
            )
            old = cache(k)
        else:
            r = d["videos"][key]
            src = actual(r)
            old = ART / r["thumbnail_filename"]
        if stem is not None:
            r["original_filename"] = check(stem) + src.suffix
        if tags is not None:
            r["tags"] = list(dict.fromkeys(tags))
            for t in tags:
                if check(t, "Tag") not in d["tags"]:
                    d["tags"].append(t)
        if rating and rating != r.get("rating"):
            check(rating, "评级")
            if rating not in d["ratings"]:
                if rating.lower() in [x.lower() for x in d["ratings"]]:
                    raise ValueError("评级重复")
                d["ratings"].insert(-2, rating)
            r.update(rating=rating, sequence=None)
            if rating != "Del":
                seq = d["sequences"]
                seq[rating] = r["sequence"] = seq.get(rating, 0) + 1
        self.fit(r)
        dest = self.free(
            OUT / r["rating"] / standard(r),
            {src},
            {actual(x) for k, x in d["videos"].items() if k != key},
        )
        r["current_filename"] = dest.name
        art = self.free(
            ART / (r["rating"] + "-" + Path(standard(r)).stem + ".jpg"),
            {old},
            {ART / x["thumbnail_filename"] for k, x in d["videos"].items() if k != key},
        )
        r["thumbnail_filename"] = art.name
        moves = [(src, dest)]
        if exists(self.root / old):
            moves.append((old, art))
        if not preview:
            self.commit(d, moves)
            if initial:
                if src != dest:
                    self.ids.remove(src)
                self.ids.store(dest, key, (self.root / dest).stat())
        return dest

    def normalized(self, k, paths):
        r = self.data["videos"][k]
        p = actual(r)
        expected = p.with_name(standard(r))
        if p.name == expected.name:
            return True
        m = re.fullmatch(
            re.escape(expected.stem) + r"-(\d+)" + re.escape(p.suffix), p.name
        )
        return bool(
            m
            and int(m[1]) <= len(paths)
            and all(numbered(expected, i) in paths for i in range(int(m[1])))
        )

    def swap_sequences(self, first, second):
        d = deepcopy(self.data)
        records = d["videos"]
        a, b = records[first], records[second]
        if (a["rating"] != b["rating"] or a["rating"] == "Del"
                or not a["sequence"] or not b["sequence"]
                or a["sequence"] == b["sequence"] or self.missing.intersection((first, second))):
            raise ValueError("只能交换同一评级内两个有效序号")
        a["sequence"], b["sequence"] = b["sequence"], a["sequence"]
        allowed = set()
        reserved = set()
        for k, r in records.items():
            paths = (actual(r), ART / r["thumbnail_filename"])
            if k in (first, second):
                allowed.add(paths[0])
                if exists(self.root / paths[1]):
                    allowed.add(paths[1])
            else:
                reserved.update(paths)
        moves = []
        for r in (a, b):
            old, sheet = actual(r), ART / r["thumbnail_filename"]
            self.fit(r)
            name = standard(r)
            dest = self.free(old.with_name(name), allowed, reserved)
            art = self.free(ART / (r["rating"] + "-" + Path(name).stem + ".jpg"), allowed, reserved)
            r.update(current_filename=dest.name, thumbnail_filename=art.name)
            moves.append((old, dest))
            if sheet in allowed:
                moves.append((sheet, art))
        self.commit(d, moves)
        for path in allowed:
            if path.suffix.lower() in EXT:
                self.ids.remove(path)
        for key in (first, second):
            path = actual(records[key])
            self.ids.store(path, key, (self.root / path).stat())

    def normalize(self, keys, apply=False):
        d = deepcopy(self.data)
        allowed = {actual(d["videos"][k]) for k in keys}
        used = {actual(r) for k, r in d["videos"].items() if actual(r) not in allowed}
        moves = []
        for k in sorted(
            keys,
            key=lambda k: actual(d["videos"][k])
            != actual(d["videos"][k]).with_name(standard(d["videos"][k])),
        ):
            r = d["videos"][k]
            a = actual(r)
            b = self.free(a.with_name(standard(r)), allowed, used)
            if a.as_posix() != b.as_posix():
                moves.append((a, b))
                r["current_filename"] = b.name
        if apply and moves:
            self.commit(d, moves)
        return moves

    def discard(self, keep, drop, key):
        if keep == drop:
            raise ValueError("保留项与删除项相同")
        with self.lock():
            self.guard()
            a, b = self.file(keep), self.file(drop)
            if (
                a.suffix.lower() not in EXT
                or b.suffix.lower() not in EXT
                or self.ids.get(keep) != key
                or self.ids.get(drop) != key
            ):
                raise ValueError("文件已变化，未删除，请刷新")
            if drop in {actual(r) for r in self.data["videos"].values()}:
                raise ValueError("无法删除已整理项")
            a.stat()
            b.unlink()
            self.ids.remove(drop)
            self.prune(b.parent)

    def recognize(self, p):
        self.file(p)
        k = self.ids.get(p)
        if k not in self.data["videos"]:
            return False
        target = actual(self.data["videos"][k])
        if target == p:
            return True
        if exists(self.root / target):
            self.discard(target, p, k)
        else:
            d = deepcopy(self.data)
            r = d["videos"][k]
            dest = self.free(target.with_name(p.name), {p}, set())
            r["current_filename"] = dest.name
            self.commit(d, [(p, dest)])
            self.ids.remove(p)
            self.ids.store(dest, k, (self.root / dest).stat())
            self.missing.discard(k)
        return True

    def classified(self, write):
        videos = self.data["videos"]
        known = {actual(r): k for k, r in videos.items()}
        pending = []
        unknown = []
        for g in self.folder.iterdir():
            if (
                g.name.startswith(".")
                or g == self.root / ART
                or not stat.S_ISDIR(g.stat().st_mode)
                or is_link(g)
            ):
                continue
            for f in g.iterdir():
                if (
                    f.suffix.lower() not in EXT
                    or not stat.S_ISREG(f.stat().st_mode)
                    or is_link(f)
                ):
                    continue
                p = f.relative_to(self.root)
                if p not in known:
                    unknown.append(p)
        for p in unknown:
            if write and self.recognize(p):
                continue
            pending.append(p)
        self.folder.stat()
        self.missing = {
            k
            for k, r in self.data["videos"].items()
            if not exists(self.root / actual(r))
        }
        self.db.stat()
        return pending

    def pending(self):
        for base, dirs, files in strict_walk(self.root):
            if base == self.root:
                dirs[:] = [n for n in dirs if Path(n) != OUT]
            for n in files:
                p = base / n
                if p.suffix.lower() in EXT and not is_link(p):
                    yield p.relative_to(self.root)

    def forget(self, k):
        d = deepcopy(self.data)
        r = d["videos"].pop(k)
        self.folder.stat()
        if k not in self.missing or exists(self.file(actual(r))):
            raise ValueError("记录状态已变化")
        self.commit(d, [])
        with self.lock():
            self.guard()
            self.file(ART / r["thumbnail_filename"]).unlink(missing_ok=True)

    def duplicates(self, paths):
        sizes = defaultdict(list)
        groups = defaultdict(list)
        for p in paths:
            sizes[(self.root / p).stat().st_size].append(p)
        for ps in sizes.values():
            if len(ps) > 1:
                for p in ps:
                    groups[self.ids.get(p)].append(p)
        return {k: ps for k, ps in groups.items() if len(ps) > 1}

    def tags_for(self, key):
        return self.data["pending"].get(key, {}).get("tags", [])

    def edit_pending(self, keys, changes, remove=False):
        d = deepcopy(self.data)
        for key in dict.fromkeys(keys):
            if key in d["videos"]:
                raise ValueError("视频已整理，请刷新")
            tags = self.tags_for(key)
            if remove:
                tags = [t for t in tags if t not in changes]
            else:
                tags = list(dict.fromkeys([*tags, *changes]))
            if tags:
                d["pending"][key] = {"tags": tags}
            else:
                d["pending"].pop(key, None)
        if not remove:
            for t in changes:
                if check(t, "Tag") not in d["tags"]:
                    d["tags"].append(t)
        if self.data != d:
            self.commit(d, [])

    def index_pending(self, paths, cancel=lambda: False, progress=lambda batch: None):
        groups = defaultdict(list)
        errors = []
        batch = {}
        for i, p in enumerate(paths):
            if cancel():
                break
            try:
                key = self.ids.get(p)
                groups[key].append(p)
                batch[p] = key
            except OSError as e:
                self.folder.stat()
                errors.append(e)
            if i % 50 == 0:
                progress(batch)
                batch = {}
            self.ids.flush()
        self.ids.flush(True)
        return groups, errors

    def reconcile(self, groups, errors, write):
        """Only a committed video record authorizes automatic duplicate deletion."""
        manual = {}
        removed = set()
        for key, paths in groups.items():
            if key not in self.data["videos"]:
                if len(paths) > 1:
                    manual[key] = paths
                continue
            if not write:
                continue
            for p in paths:
                try:
                    if self.ids.get(p) != key:
                        raise ValueError("文件已变化，请刷新")
                    if self.recognize(p):
                        removed.add(p)
                except (OSError, ValueError) as e:
                    self.check_available()
                    errors.append(e)
        return manual, removed

    def check_available(self):
        self.db.stat()
        if not self.mine() or exists(self.log):
            raise RuntimeError("修改权已转移或文件操作中断，请刷新")

    def rate_many(self, items, rating, info, completed=None):
        errors = []
        for p, key in items.items():
            try:
                if key in self.data["videos"]:
                    if exists(self.root / p):
                        self.recognize(p)
                else:
                    self.edit(src=p, key=key, rating=rating, info=info.get(p))
                if completed is not None:
                    completed[p] = key
            except (ValueError, OSError) as e:
                self.check_available()
                errors.append(e)
        return errors
