import os, sys, re
from collections import OrderedDict
from PySide6.QtGui import QColor, QPixmap, QPainter, QPen
from pathlib import Path
from multiselect import MultiSelect, draw_check
from PySide6.QtCore import QRect
from PySide6.QtCore import (
    Qt,
    QTimer,
    QThreadPool,
    QRunnable,
    QObject,
    Signal,
    QAbstractTableModel,
    QModelIndex,
    QSize,
)
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QWidget,
    QTableView,
    QTreeView,
    QListView,
    QStyle,
    QStyledItemDelegate,
    QHeaderView,
    QFileDialog,
    QLineEdit,
    QFrame,
    QCheckBox,
    QDialog,
    QScrollArea,
    QButtonGroup,
    QRadioButton,
    QPlainTextEdit,
)
from widgets import (
    display_path,
    FilterCombo,
    WorkspaceCard,
    ViewButton,
    Notice,
    RatingPanel,
    TagBar,
    window_frame,
    Glass,
    btn,
    row,
    tell,
    ask,
    play,
    theme,
    metrics,
    Preview,
    Editor,
    BatchDialog,
    frequency,
)
from library import Library, actual, standard, read, atomic, exists, OUT
from media import Queue, video_cover

CONFIG = Path(os.environ["LOCALAPPDATA"]) / "Reelarium" / "config.json"


class Result(QObject):
    done = Signal(object, object)
    progress = Signal(object)


class Job(QRunnable):
    def __init__(self, fn, callback):
        super().__init__()
        self.fn = fn
        self.result = Result()
        self.result.done.connect(callback, Qt.QueuedConnection)

    def run(self):
        try:
            value = self.fn()
        except Exception as e:
            self.result.done.emit(None, e)
        else:
            self.result.done.emit(value, None)


class CoverGrid(QListView):
    columns = 4

    def update_size(self):
        # Keep one gutter reserved so adding the scrollbar cannot change row count.
        available = (
            self.maximumViewportSize().width()
            - self.verticalScrollBar().sizeHint().width()
        )
        width = max(1, (available - 1) // self.columns)
        height = round(max(1, width - 22) * 9 / 16) + 50
        size = QSize(width, height)
        if size != self.gridSize():
            self.setGridSize(size)
            QTimer.singleShot(0, self.doItemsLayout)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_size()


class CoverDelegate(QStyledItemDelegate):
    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.reset()

    def reset(self):
        self.pool.clear()
        self.images = OrderedDict()
        self.loading = {}

    def cover(self, p, k):
        if p in self.images:
            self.images.move_to_end(p)
            return self.images[p]
        if p in self.loading:
            return None
        lib = self.main.lib
        info = self.main.info.get(p)
        loading = self.loading

        def ready(image, error):
            if loading is not self.loading or loading.get(p) is not job:
                return
            loading.pop(p, None)
            self.images[p] = QPixmap.fromImage(image) if image else QPixmap()
            if len(self.images) > 80:
                self.images.popitem(last=False)
            self.main.grid.viewport().update()

        job = Job(lambda: video_cover(lib, p, k, info), ready)
        loading[p] = job
        self.pool.start(job)
        return None

    def sizeHint(self, option, index):
        return self.main.grid.gridSize()

    def paint(self, painter, option, index):
        p, k, _ = index.model().rows[index.row()]
        pix = self.cover(p, k)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        box = option.rect.adjusted(4, 4, -4, -4)
        selected = (
            p in self.main.multi.paths
            if self.main.page
            else bool(option.state & QStyle.State_Selected)
        )
        hover = bool(option.state & QStyle.State_MouseOver)
        painter.setBrush(
            QColor("#29496c" if selected else "#344255" if hover else "#252e3a")
        )
        painter.setPen(QPen(QColor("#83c3ff" if selected else "#425267")))
        painter.drawRoundedRect(box, 8, 8)
        target = box.adjusted(7, 7, -7, -35)
        if pix is not None and not pix.isNull():
            source = pix.rect()
            if pix.width() * 9 > pix.height() * 16:
                source.setWidth(round(pix.height() * 16 / 9))
            else:
                source.setHeight(round(pix.width() * 9 / 16))
            source.moveCenter(pix.rect().center())
            painter.drawPixmap(target, pix, source)
        else:
            painter.fillRect(target, QColor("#181f29"))
            painter.setPen(QColor("#adc1d7"))
            painter.drawText(
                target, Qt.AlignCenter, "加载中…" if pix is None else "暂无预览"
            )
        caption = box.adjusted(7, box.height() - 33, -7, -2)
        painter.setPen(QColor("#e5eef8"))
        painter.drawText(
            caption,
            Qt.AlignCenter,
            option.fontMetrics.elidedText(p.name, Qt.ElideMiddle, caption.width()),
        )
        if self.main.page and (selected or self.main.multi.hover == index.row()):
            draw_check(
                painter, QRect(target.x() + 5, target.y() + 5, 26, 26), selected, True
            )
        painter.restore()


class Model(QAbstractTableModel):
    def __init__(self):
        super().__init__()
        self.rows = []

    def rowCount(self, parent=QModelIndex()):
        return len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 7

    def remove_paths(self, paths):
        end = len(self.rows)
        while end:
            if self.rows[end - 1][0] not in paths:
                end -= 1
                continue
            start = end - 1
            while start and self.rows[start - 1][0] in paths:
                start -= 1
            self.beginRemoveRows(QModelIndex(), start, end - 1)
            del self.rows[start:end]
            self.endRemoveRows()
            end = start

    def headerData(self, i, orient, role):
        if role == Qt.DisplayRole and orient == Qt.Horizontal:
            return ["文件名", "相对路径", "时长", "大小", "分辨率", "", "Tag"][i]

    def data(self, index, role):
        if index.isValid() and role in (Qt.DisplayRole, Qt.ToolTipRole):
            p, k, values = self.rows[index.row()]
            if index.column() == 5:
                return ""
            if index.column() == 6:
                return values[5] if len(values) > 5 else ""
            return display_path(p) if role == Qt.ToolTipRole else values[index.column()]


def natural(s):
    return [int(v) if v.isdecimal() else v for v in re.split(r"(\d+)", str(s).lower())]


class Main(Glass):
    def __init__(self, config):
        super().__init__()
        self.setWindowTitle("Reelarium")
        self.filters = {}
        self.resize(1220, 790)
        self.config = config
        self.lib = self.queue = None
        self.info = {}
        self.pending = []
        self.keys = {}
        self.sizes = {}
        self.busy = False
        self.page = 0
        self.tagset = set()
        self.rating = "全部"
        self.body = QVBoxLayout(self)
        window_frame(self)
        self.body.setContentsMargins(20, 16, 20, 15)
        self.body.setSpacing(12)
        self.tabs = [
            btn(t, lambda i=i: self.switch(i), state=i == 0)
            for i, t in enumerate(["已整理", "待整理"])
        ]
        self.owner = btn("获取修改权", self.take)
        self.owner.hide()
        self.path = WorkspaceCard()
        self.path.clicked.connect(self.choose)
        row(
            self.body,
            *self.tabs,
            self.path,
            self.owner,
            btn("视频去重", self.dedupe),
            btn("刷新", self.reload),
        ).setStretch(2, 1)
        divider = QFrame(objectName="sectionLine")
        divider.setFixedHeight(1)
        self.body.addWidget(divider)
        center = QHBoxLayout()
        self.body.addLayout(center, 1)
        self.ratings = RatingPanel()
        center.addWidget(self.ratings)
        self.ratings.selected.connect(self.choose_rating)
        right = QVBoxLayout()
        center.addLayout(right, 1)
        self.tagbar = TagBar()
        right.addWidget(self.tagbar)
        self.folder = FilterCombo()
        self.folder.setMaximumWidth(230)
        self.search = QLineEdit()
        self.search.setClearButtonEnabled(True)
        self.regex = QCheckBox("正则")
        self.sort = FilterCombo()
        self.reverse = btn("↑", self.filter, state=False)
        self.view_button = ViewButton()
        self.view_button.clicked.connect(self.toggle_view)
        self.norm = btn("规范化文件名", self.normalize)
        row(
            right,
            self.folder,
            self.search,
            self.regex,
            self.sort,
            self.reverse,
            self.view_button,
            self.norm,
        ).setStretch(1, 1)
        self.table = QTableView()
        self.model = Model()
        self.table.setModel(self.model)
        right.addWidget(self.table, 1)
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setSelectionMode(QTableView.SingleSelection)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(37)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        for i, w in enumerate([200, 98, 130, 126], 1):
            self.table.setColumnWidth(i, w)
        self.table.selectionModel().selectionChanged.connect(self.selection)
        self.table.clicked.connect(self.clicked)
        self.grid = CoverGrid()
        self.grid.setViewMode(QListView.IconMode)
        self.grid.setMovement(QListView.Static)
        self.grid.setResizeMode(QListView.Adjust)
        self.grid.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.grid.update_size()
        self.grid.setMouseTracking(True)
        self.grid.setSelectionMode(QListView.SingleSelection)
        self.grid.setModel(self.model)
        self.grid.setSelectionModel(self.table.selectionModel())
        self.covers = CoverDelegate(self)
        self.grid.setItemDelegate(self.covers)
        self.grid.clicked.connect(self.clicked)
        right.addWidget(self.grid, 1)
        self.grid.hide()
        self.multi = MultiSelect(self)
        self.status = QLabel(objectName="muted")
        self.status.setFixedHeight(33)
        self.actions = [
            btn(t, lambda t=t: self.action(t), "play" if t == "播放视频" else "")
            for t in [
                "播放视频",
                "查看缩略图",
                "重命名",
                "修改 Tag",
                "修改评级",
                "删除记录",
            ]
        ]
        self.chosen = QLabel()
        self.chosen.setStyleSheet("color:#9aceff;font-weight:600")
        self.batch_actions = [
            btn(t, lambda i=i: self.batch(i), "play" if i == 0 else "")
            for i, t in enumerate(["批量评级", "添加Tag", "移除Tag"])
        ]
        self.notice = Notice(self)
        self.line = QFrame(objectName="actionLine")
        self.line.setFixedSize(2, 29)
        footer = QWidget()
        footer.setFixedHeight(33)
        bottom = QHBoxLayout(footer)
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.setSpacing(10)
        bottom.addWidget(self.status)
        bottom.addSpacing(14)
        bottom.addWidget(self.chosen)
        bottom.addStretch(1)
        self.batch_line = QFrame(objectName="actionLine")
        self.batch_line.setFixedSize(2, 29)
        bottom.addWidget(self.batch_actions[0])
        bottom.addWidget(self.batch_line)
        for action in self.batch_actions[1:]:
            bottom.addWidget(action)
        for i, action in enumerate(self.actions):
            if i == 2:
                bottom.addSpacing(6)
                bottom.addWidget(self.line)
                bottom.addSpacing(6)
            bottom.addWidget(action)
        self.body.addWidget(footer)
        self.search.textChanged.connect(self.filter)
        self.sort.currentIndexChanged.connect(self.filter)
        self.regex.toggled.connect(self.filter)
        self.folder.currentIndexChanged.connect(self.filter)
        self.watch = QTimer(self)
        self.watch.timeout.connect(self.check_owner)
        self.watch.start(3000)
        self.repaint_timer = QTimer(self)
        self.repaint_timer.setSingleShot(True)
        self.repaint_timer.timeout.connect(self.filter)
        self.switch(0)

    def save_config(self):
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        atomic(CONFIG, self.config)

    def choose(self):
        picker = QFileDialog(self)
        picker.setOption(QFileDialog.DontUseNativeDialog)
        picker.setFileMode(QFileDialog.Directory)
        picker.setOption(QFileDialog.ShowDirsOnly)
        picker.setWindowTitle("选择视频根目录")
        picker.setLabelText(QFileDialog.Accept, "选择文件夹")
        picker.setLabelText(QFileDialog.Reject, "取消")
        picker.setLabelText(QFileDialog.FileType, "类型")
        if self.config.get("last_root_path"):
            picker.setDirectory(self.config["last_root_path"])
        window_frame(picker)
        picker.resize(
            min(1080, self.screen().availableGeometry().width()), picker.height()
        )
        tree = picker.findChild(QTreeView, "treeView")
        if tree:
            tree.header().setStretchLastSection(False)
            for i, width in enumerate((320, 96, 125, 190)):
                tree.setColumnWidth(i, width)
            tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        path = picker.selectedFiles()[0] if picker.exec() else None
        picker.deleteLater()
        if path:
            self.open_root(path)
        elif not self.lib:
            self.close()

    def start(self):
        p = self.config.get("last_root_path")
        if p and Path(p).is_dir():
            self.open_root(p)
        else:
            self.choose()

    def shutdown(self):
        self.notice.clear()
        if self.queue:
            self.queue.close()
        if self.lib:
            try:
                self.lib.release()
            except OSError:
                pass

    def closeEvent(self, event):
        if self.busy:
            event.ignore()
            return
        self.shutdown()

    def open_root(self, path):
        lib = Library(path)
        if not self.lib or self.lib.root != lib.root:
            self.multi.paths.clear()
        self.shutdown()
        self.lib = lib
        self.keys = {}
        self.folder.blockSignals(True)
        self.folder.setCurrentIndex(0)
        self.folder.blockSignals(False)
        self.info = {}
        self.pending = []
        self.sizes = {}
        self.rating = "全部"
        self.tagset.clear()
        self.model.beginResetModel()
        self.model.rows = []
        self.model.endResetModel()
        self.path.setText(str(lib.root))
        self.owner.hide()
        self.config["last_root_path"] = str(lib.root)
        self.save_config()
        self.switch(0)
        self.reload()

    def check_owner(self):
        if not self.lib or self.busy:
            return
        try:
            self.lib.db.stat()
            mine = self.lib.mine()
            if not mine:
                self.owner.show()
            self.owner.setText("已获修改权" if mine else "获取修改权")
            self.owner.setEnabled(not mine)
        except OSError:
            if self.owner.text() != "连接中断":
                self.owner.setText("连接中断")
                self.notice.setText("目录不可访问，操作已中断，请恢复连接后刷新")

    def take(self):
        if self.lib and ask(self, "获取修改权后，原设备将进入只读状态。继续吗？"):
            self.acquire()

    def acquire(self):
        previous = self.lib.data
        self.write = self.lib.load(True)
        self.check_owner()
        changed = previous["revision"] != self.lib.data["revision"]
        if changed:
            records = self.lib.data["videos"]
            old = previous["videos"]
            self.lib.missing.intersection_update(records)
            completed = {}
            for key, record in records.items():
                if record == old.get(key):
                    continue
                path = actual(record)
                if exists(self.lib.root / path):
                    self.lib.missing.discard(key)
                    self.sizes[path] = int(key.split(":")[0])
                    source = Path(record["source_path"])
                    if source in self.pending and not exists(self.lib.root / source):
                        completed[source] = key
                else:
                    self.lib.missing.add(key)
            self.finish_pending(completed)
            self.finish_edits(
                {k: actual(r) for k, r in old.items() if records.get(k) != r}
            )
        # The running indexer already owns the unprocessed paths.
        self.check_recorded_copies(self.lib.data["videos"].keys())
        self.prioritize()
        return changed

    def check_recorded_copies(self, keys):
        copies = [p for p in self.pending if self.keys.get(p) in keys]
        if copies:
            self.index_remaining(copies)

    def writable(self):
        if self.lib.mine():
            return True
        if ask(self, "当前为只读。获取修改权后原设备将失去修改权，继续吗？"):
            if self.acquire():
                raise RuntimeError("视频库已更新，请重新选择后重试")
            return True
        return False

    def work(self, label, fn, callback):
        self.busy = True
        self.setEnabled(False)
        if self.notice.isHidden():
            self.notice.setText(label)

        def done(value, error):
            self.busy = False
            self.setEnabled(True)
            if self.notice.text() == label:
                self.notice.items[0].dismiss()
            if error:
                self.notice.setText("操作中断，请检查目录后刷新")
                tell(self, error)
            else:
                callback(value)

        self.job = Job(fn, done)
        QThreadPool.globalInstance().start(self.job)

    def reload(self):
        self.covers.reset()
        if not self.lib:
            return
        if self.queue:
            self.queue.close()
        lib = self.lib

        def scan():
            owner = lib.load()
            pending = lib.classified(False)
            sizes = {
                actual(r): (lib.root / actual(r)).stat().st_size
                for k, r in lib.data["videos"].items()
                if k not in lib.missing
            }
            return pending, sizes, owner

        def done(value):
            extra, self.sizes, self.write = value
            self.info = {
                actual(r): {x: r[x] for x in ("duration_ms", "width", "height")}
                for r in lib.data["videos"].values()
                if all(x in r for x in ("duration_ms", "width", "height"))
            }
            self.queue = Queue(lib)
            q = self.queue
            q.info.connect(
                lambda p, v: self.receive(p, v) if q == self.queue else None,
                Qt.QueuedConnection,
            )
            q.error.connect(self.notice.setText)
            self.check_owner()
            self.update_facets()
            if not self.page:
                self.filter()

            def scan_pending():
                sizes = {}
                cached = {}
                for p in extra + list(lib.pending()):
                    st = (lib.root / p).stat()
                    sizes[p] = st.st_size
                    key = lib.ids.peek(p, st)
                    if key:
                        cached[p] = key
                return sizes, cached

            def loaded(value):
                ps, self.keys = value
                self.pending = list(ps)
                self.multi.paths.intersection_update(ps)
                self.sizes.update(ps)
                self.rebuild()
                self.index_background()

            self.work("正在扫描待整理视频…", scan_pending, loaded)

        self.work("正在检查已整理目录…", scan, done)

    def receive(self, p, v):
        if p not in self.sizes:
            return
        self.info[p] = v
        if not self.repaint_timer.isActive():
            self.repaint_timer.start(650)

    @staticmethod
    def matches_rating(group, rating):
        return rating != "Del" if group == "全部" else group == "缺失" or rating == group

    def update_facets(self):
        lib = self.lib
        preset = ["S", "A", "B", "C"]
        custom = [g for g in lib.data["ratings"] if g not in preset + ["Oth", "Del"]]
        totals = dict.fromkeys(lib.data["ratings"], 0)
        for key, record in lib.data["videos"].items():
            if key not in lib.missing:
                totals[record["rating"]] += 1
        custom.sort(key=lambda g: -totals[g])
        self.groups = ["全部"] + preset + custom + ["Oth", "Del", "缺失"]
        counts = []
        rs = lib.data["videos"]
        for g in self.groups:
            n = (
                len(lib.missing)
                if g == "缺失"
                else (len(rs) - len(lib.missing) - totals["Del"] if g == "全部" else totals[g])
            )
            counts.append((g, n))
        self.ratings.populate(counts, self.rating)
        counts = frequency(lib)
        self.tagbar.populate(sorted(lib.data["tags"], key=lambda t: -counts[t]), self.tagset, self.toggle)
        self.tagbar.setVisible(not self.page and bool(lib.data["tags"]))
        self.tabs[0].setText(f"已整理   {len(rs)-len(lib.missing)}")
        self.tabs[1].setText(f"待整理   {len(self.pending)}")

    def rebuild(self):
        self.update_facets()
        self.folder.blockSignals(True)
        old = self.folder.currentData()
        self.folder.clear()
        self.folder.addItem("全部子目录")
        for folder in sorted(
            {str(f) for p in self.pending for f in p.parents if f != Path(".")},
            key=natural,
        ):
            self.folder.addItem(display_path(folder), folder)
        self.folder.setCurrentIndex(max(0, self.folder.findData(old)))
        self.folder.blockSignals(False)
        self.filter()

    def finish_pending(self, completed):
        """Apply successful file changes without rescanning or changing filters."""
        if not completed:
            return
        removed = set(completed)
        self.pending = [p for p in self.pending if p not in removed]
        self.multi.paths -= removed
        for p, key in completed.items():
            self.keys.pop(p, None)
            info = self.info.pop(p, None)
            size = self.sizes.pop(p, 0)
            self.covers.images.pop(p, None)
            if key in self.lib.data["videos"]:
                dest = actual(self.lib.data["videos"][key])
                self.sizes[dest] = size
                if info:
                    self.info[dest] = info
        self.update_facets()
        if self.page:
            self.model.remove_paths(removed)
            self.update_summary()
            self.selection()
            self.prioritize()
        else:
            self.filter()

    def finish_edits(self, previous):
        """Move in-memory metadata together with the edited files, including swaps."""
        records = self.lib.data["videos"]
        selected = self.selected()
        view = self.grid if self.table.isHidden() else self.table
        position = view.verticalScrollBar().value()
        tag_position = self.tagbar.verticalScrollBar().value()
        rating_position = self.ratings.area.verticalScrollBar().value()
        moved = {}
        for key, source in previous.items():
            if key not in records:
                self.lib.missing.discard(key)
            elif source.as_posix() == actual(records[key]).as_posix():
                continue
            self.covers.loading.pop(source, None)
            moved[key] = (
                self.sizes.pop(source, None),
                self.info.pop(source, None),
                self.covers.images.pop(source, None),
            )
        for key, (size, info, cover) in moved.items():
            if key not in records or key in self.lib.missing:
                continue
            dest = actual(records[key])
            self.sizes[dest] = size if size is not None else int(key.split(":")[0])
            if info:
                self.info[dest] = info
            if cover is not None:
                self.covers.images[dest] = cover
        self.update_facets()
        self.filter()
        if selected and selected[1]:
            for i, (_, key, _) in enumerate(self.model.rows):
                if key == selected[1]:
                    self.table.selectRow(i)
                    break
        view.verticalScrollBar().setValue(position)
        self.tagbar.verticalScrollBar().setValue(tag_position)
        self.ratings.area.verticalScrollBar().setValue(rating_position)

    def prioritize(self):
        if not self.queue or self.queue.stop:
            return
        all_files = [(p, None) for p in self.pending] + [
            (actual(r), k)
            for k, r in self.lib.data["videos"].items()
            if k not in self.lib.missing
        ]
        self.queue.order(
            [(p, k) for p, k, v in self.model.rows], all_files, self.info, self.write
        )

    def toggle_view(self):
        grid = self.grid.isHidden()
        index = self.table.currentIndex()
        self.table.setVisible(not grid)
        self.grid.setVisible(grid)
        self.view_button.set_grid(grid)
        if index.isValid():
            view = self.grid if grid else self.table
            view.scrollTo(index.siblingAtColumn(0))

    def switch(self, page):
        self.multi.cancel()
        if self.sort.count():
            self.filters[self.page] = (
                self.search.text(),
                self.sort.currentIndex(),
                self.reverse.isChecked(),
            )
        self.page = page
        self.table.setColumnHidden(5, not page)
        self.table.setColumnHidden(6, not page)
        self.table.setColumnHidden(1, not page)
        self.grid.columns = 5 if page else 4
        self.grid.update_size()
        for i, b in enumerate(self.tabs):
            b.setChecked(i == page)
        self.tagbar.setVisible(not page and bool(self.lib and self.lib.data["tags"]))
        for w in [self.ratings, self.norm]:
            w.setVisible(not page)
        for w in [self.regex, self.folder]:
            w.setVisible(bool(page))
        self.search.setPlaceholderText("文件名筛选" if page else "全局搜索文件名")
        self.search.clear()
        self.sort.clear()
        self.sort.addItems(
            ["文件名", "完整路径", "时长", "大小", "分辨率"]
            if page
            else ["序号", "大小", "分辨率"]
        )
        query, index, reverse = self.filters.get(page, ("", 0, False))
        self.search.setText(query)
        self.sort.setCurrentIndex(index)
        self.reverse.setChecked(reverse)
        self.filter()

    def can_swap(self):
        return (not self.page and not self.busy and not self.search.text()
                and self.sort.currentText() == "序号"
                and self.rating not in ("全部", "缺失", "Del"))

    def swap_sequences(self, first, second):
        if not self.can_swap():
            return
        try:
            if not self.writable():
                return
            lib = self.lib
            previous = {k: actual(lib.data["videos"][k]) for k in (first, second)}
            self.work("正在交换序号", lambda: lib.swap_sequences(first, second),
                      lambda _: self.finish_edits(previous))
        except Exception as exc:
            tell(self, str(exc))

    def choose_rating(self, i):
        if i >= 0:
            self.rating = self.groups[i]
            self.filter()

    def toggle(self, t):
        self.tagset.symmetric_difference_update({t})
        self.filter()

    def filter(self, *_):
        if self.multi.view:
            self.repaint_timer.start(200)
            return
        self.selection()
        if not self.lib or not hasattr(self, "groups"):
            return
        lib = self.lib
        q = self.search.text()
        self.ratings.setEnabled(not q)
        self.tagbar.setEnabled(not q)
        self.reverse.setText("↓" if self.reverse.isChecked() else "↑")
        try:
            rx = re.compile(
                q if self.page and self.regex.isChecked() else re.escape(q), re.I
            )
        except re.error as e:
            self.notice.setText(str(e))
            self.search.setToolTip(str(e))
            return
        if self.search.toolTip():
            self.search.setToolTip("")
        old = self.selected()
        records = lib.data["videos"]
        rows = []
        if self.page:
            folder = Path(self.folder.currentData() or ".")
            for p in self.pending:
                if self.folder.currentIndex() > 0 and folder not in p.parents:
                    continue
                if rx.search(p.name):
                    rows.append((p, None))
        else:
            for k, r in records.items():
                if (k in lib.missing) != self.show_missing():
                    continue
                if not q and (
                    not self.matches_rating(self.rating, r["rating"])
                    or not self.tagset.issubset(r["tags"])
                ):
                    continue
                if rx.search(r["current_filename"]):
                    rows.append((actual(r), k))

        def sortkey(item):
            p, k = item
            info = self.info.get(p) or {}
            r = records.get(k, {})
            return {
                "文件名": natural(p.name),
                "完整路径": natural(p),
                "时长": info.get("duration_ms", 0),
                "大小": self.sizes.get(p, 0),
                "分辨率": info.get("width", 0) * info.get("height", 0),
                "序号": r.get("sequence") or 0,
            }.get(self.sort.currentText(), 0)

        rows.sort(key=sortkey, reverse=self.reverse.isChecked())
        if not self.page and self.sort.currentText() == "序号":
            order = {g: i for i, g in enumerate(self.groups)}
            rows.sort(key=lambda item: order[records[item[1]]["rating"]])
        updated = [
            (
                p,
                k,
                metrics(
                    p,
                    self.sizes.get(p, int(k.split(":")[0]) if k else 0),
                    self.info.get(p),
                    records[k]["original_filename"] if k else None,
                )
                + ["、".join(lib.tags_for(self.keys.get(p))) if not k else ""],
            )
            for p, k in rows
        ]
        if (
            not self.page
            and len(updated) == len(self.model.rows)
            and all(a[1] == b[1] for a, b in zip(updated, self.model.rows))
        ):
            for i, item in enumerate(updated):
                if item != self.model.rows[i]:
                    self.model.rows[i] = item
                    self.model.dataChanged.emit(
                        self.model.index(i, 0), self.model.index(i, 6)
                    )
        elif updated != self.model.rows:
            view = self.grid if self.table.isHidden() else self.table
            scroll = view.verticalScrollBar()
            position = scroll.value()
            self.model.beginResetModel()
            self.model.rows = updated
            self.model.endResetModel()
            if old in rows:
                self.table.selectRow(rows.index(old))
            if self.sender() == self.repaint_timer:
                scroll.setValue(position)
        self.update_summary()
        self.norm.setEnabled(
            not self.page
            and not self.show_missing()
            and any(not lib.normalized(k, self.sizes) for p, k in rows)
        )
        self.selection()
        if self.sender() != self.repaint_timer or self.sort.currentText() in (
            "时长",
            "分辨率",
        ):
            self.prioritize()

    def update_summary(self):
        total = sum(self.sizes.get(p, 0) for p, _, _ in self.model.rows)
        self.status.setText(
            f"{len(self.model.rows)} 个视频   ·   {total/1073741824:.2f} GB"
        )

    def show_missing(self):
        return not self.page and not self.search.text() and self.rating == "缺失"

    def selected(self):
        indexes = self.table.selectionModel().selectedIndexes()
        if not indexes:
            return None
        i = indexes[0].row()
        if 0 <= i < len(self.model.rows):
            return self.model.rows[i][:2]

    def selection(self, *_):
        visible = self.multi.visible() if self.page else []
        self.multi.update_header(len(visible), len(self.model.rows))
        self.batch_line.setVisible(bool(self.page))
        for i, b in enumerate(self.batch_actions):
            b.setVisible(bool(self.page))
            b.setEnabled(
                bool(visible)
                and (
                    i != 2
                    or any(
                        p not in self.keys or self.lib.tags_for(self.keys[p])
                        for p in visible
                    )
                )
            )
        self.chosen.setVisible(bool(visible))
        self.chosen.setText(
            f"已选 {len(visible)} 个   ·   {sum(self.sizes.get(p,0) for p in visible)/1073741824:.2f} GB"
        )
        self.line.setVisible(not self.page and not self.show_missing())
        for i, b in enumerate(self.actions):
            b.setVisible(not self.page and (i == 5) == self.show_missing())
            b.setEnabled(bool(self.selected()))

    def clicked(self, index):
        if not self.page or not index.isValid() or not self.writable():
            return
        paths = [p for p, k, v in self.model.rows[index.row() :]]
        geometry = None
        completed = {}
        try:
            for i, p in enumerate(paths):
                if not exists(self.lib.root / p):
                    completed.setdefault(p, None)
                    continue
                key = self.lib.ids.get(p)
                if self.lib.recognize(p):
                    self.notice.setText(f"{p.name} 已整理，已处理重复副本或恢复原记录")
                    completed[p] = key
                    continue
                dlg = Editor(self, p, more=i < len(paths) - 1)
                if geometry:
                    dlg.restoreGeometry(geometry)
                result = dlg.exec()
                geometry = dlg.saveGeometry()
                dlg.deleteLater()
                if result:
                    key = dlg.pending_key
                    completed[p] = key
                    copies = [
                        other
                        for other in self.pending
                        if other != p and self.lib.ids.peek(other) == key
                    ]
                    if copies:
                        errors = []
                        _, removed = self.lib.reconcile({key: copies}, errors, True)
                        completed.update(dict.fromkeys(removed, key))
                        self.report(errors)
                if result != 2:
                    break
        finally:
            self.finish_pending(completed)

    def action(self, mode):
        if not self.selected():
            return
        p, k = self.selected()
        if mode == "播放视频":
            play(self.lib.root / p)
            return
        if mode == "查看缩略图":
            from library import ART

            if (
                not exists(
                    self.lib.root
                    / ART
                    / self.lib.data["videos"][k]["thumbnail_filename"]
                )
                and not self.writable()
            ):
                return
            dlg = QDialog(self)
            dlg.resize(1100, 740)
            dlg.setWindowTitle(p.name)
            dlg.setWindowFlag(Qt.WindowMaximizeButtonHint)
            preview = Preview()
            QVBoxLayout(dlg).addWidget(preview)
            window_frame(dlg)

            def received(path, target):
                if path == p:
                    preview.load(target)

            self.queue.error.connect(preview.setText)
            self.queue.image.connect(received, Qt.QueuedConnection)
            self.queue.urgent(p, k)
            dlg.exec()
            self.queue.image.disconnect(received)
            dlg.deleteLater()
            return
        if not self.writable():
            return
        if mode == "删除记录":
            if ask(self, f"删除缺失记录及缩略图？\n{display_path(p)}"):
                self.lib.forget(k)
                self.finish_edits({k: p})
        else:
            dlg = Editor(self, p, k, mode)
            if dlg.exec():
                self.finish_edits({k: p})
            dlg.deleteLater()

    def normalize(self):
        if not self.writable():
            return
        keys = [k for p, k, v in self.model.rows]
        moves = self.lib.normalize(keys)
        if not moves:
            self.norm.setEnabled(False)
            return
        dlg = QDialog(self)
        dlg.setWindowTitle(f"规范化文件名 · {len(moves)} 项")
        dlg.resize(850, 440)
        layout = QVBoxLayout(dlg)
        window_frame(dlg)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText(
            "\n\n".join(
                f"{display_path(a)}\n     →   {display_path(b)}" for a, b in moves
            )
        )
        layout.addWidget(text)
        row(
            layout,
            None,
            btn("取消", dlg.reject),
            btn("确认执行", dlg.accept, "primary"),
        )
        if dlg.exec():
            if self.lib.normalize(keys) != moves:
                raise RuntimeError("结果已变化，请重新预览")
            previous = {k: actual(self.lib.data["videos"][k]) for k in keys}
            self.lib.normalize(keys, True)
            self.finish_edits(previous)
        dlg.deleteLater()

    def report(self, errors):
        from collections import Counter

        reasons = Counter()
        for e in errors:
            reason = getattr(e, "strerror", None) or str(e)
            if getattr(e, "winerror", None) in (32, 33):
                reason = "文件被占用，请关闭播放器后重试"
            reasons[reason] += 1
        for reason, n in reasons.items():
            self.notice.setText(f"{n} 个文件处理失败 · {reason}")

    def index_background(self):
        lib = self.lib
        paths = list(self.pending)
        # Process known duplicates first after a commit, without waiting for the
        # rest of the library to finish hashing.
        found = {}
        if self.write:
            for p, key in self.keys.items():
                if key in lib.data["videos"]:
                    found.setdefault(key, []).append(p)
        if found:
            errors = []

            def finish_known(value):
                self.report(errors)
                remaining = [p for p in paths if self.keys.get(p) not in found]
                self.finish_pending({p: self.keys[p] for p in value[1]})
                self.index_remaining(remaining)

            self.work(
                "正在清理已整理视频的重复副本…",
                lambda: lib.reconcile(found, errors, True),
                finish_known,
            )
            return
        self.index_remaining(paths)

    def index_remaining(self, paths):
        lib = self.lib
        queue = self.queue

        def stale():
            return queue.stop or queue is not self.queue

        def progress(batch):
            if stale() or self.busy:
                return
            self.keys.update((p, k) for p, k in batch.items() if p in self.sizes)
            if self.page and not self.repaint_timer.isActive():
                self.repaint_timer.start(400)

        def run():
            return lib.index_pending(paths, stale, job.result.progress.emit)

        def done(result, error):
            if stale():
                return
            if self.busy or self.multi.view or QApplication.activeModalWidget():
                QTimer.singleShot(150, lambda: done(result, error))
                return
            if error:
                self.notice.setText(str(error))
                return
            groups, errors = result
            # Files can be committed while the background index is still running.
            pending = set(self.pending)
            groups = {k: [p for p in ps if p in pending] for k, ps in groups.items()}
            groups = {k: ps for k, ps in groups.items() if ps}
            self.keys.update({p: k for k, ps in groups.items() for p in ps})

            def complete(value):
                manual, removed = value
                self.report(errors)
                if manual:
                    self.notice.setText("当前路径下存在重复文件，请先使用视频去重")
                if removed:
                    self.finish_pending({p: self.keys[p] for p in removed})
                else:
                    self.filter()

            if self.write and groups.keys() & lib.data["videos"].keys():
                self.work(
                    "正在清理已整理视频的重复副本…",
                    lambda: lib.reconcile(groups, errors, True),
                    complete,
                )
            else:
                complete(lib.reconcile(groups, errors, False))

        job = self.index_job = Job(run, done)
        job.result.progress.connect(progress, Qt.QueuedConnection)
        QThreadPool.globalInstance().start(self.index_job)

    def batch(self, mode):
        paths = self.multi.visible()
        if not paths or not self.writable():
            return
        lib = self.lib

        def identify():
            items = {}
            errors = []
            for p in paths:
                try:
                    items[p] = lib.ids.get(p)
                except OSError as e:
                    lib.check_available()
                    errors.append(e)
            return items, errors

        def ready(result):
            items, errors = result
            self.keys.update(items)
            self.report(errors)
            if not items:
                return
            recorded = set(items.values()) & lib.data["videos"].keys()
            if recorded:
                self.notice.setText("所选视频已有整理记录，正在重新检查重复副本")
                self.check_recorded_copies(recorded)
                return
            if mode == 2 and not any(lib.tags_for(k) for k in items.values()):
                self.notice.setText("所选视频没有 Tag")
                self.selection()
                return
            dialog = BatchDialog(self, mode, items)
            accepted = dialog.exec()
            dialog.deleteLater()
            if not accepted:
                return
            changes = dialog.result_tags
            completed = {}
            cleanup_errors = []

            def apply():
                if mode == 0:
                    failures = lib.rate_many(
                        items, changes[0], self.info.copy(), completed
                    )
                    rated = set(completed.values())
                    copies = {}
                    for p in self.pending:
                        if p not in items:
                            key = lib.ids.peek(p)
                            if key in rated:
                                copies.setdefault(key, []).append(p)
                    _, removed = lib.reconcile(copies, cleanup_errors, True)
                    completed.update(
                        {p: k for k, ps in copies.items() for p in ps if p in removed}
                    )
                    return failures
                valid = []
                failed = []
                for p, key in items.items():
                    try:
                        if lib.ids.get(p) != key:
                            raise ValueError("视频已变化，请刷新")
                        valid.append(key)
                    except (OSError, ValueError) as e:
                        lib.check_available()
                        failed.append(e)
                if valid:
                    lib.edit_pending(valid, changes, mode == 2)
                return failed

            def finished(failed):
                self.report(failed + cleanup_errors)
                count = len(items) - len(failed)
                if count:
                    self.notice.setText(
                        f"已完成{['批量评级','添加 Tag','移除 Tag'][mode]} · {count} 个视频"
                    )
                if mode == 0:
                    self.finish_pending(completed)
                else:
                    self.filter()

            self.work("正在批量处理…", apply, finished)

        self.work("正在获取所选视频的特征码…", identify, ready)

    def dedupe(self):
        if not self.writable():
            return
        lib = self.lib

        def inspect():
            paths = lib.classified(False) + list(lib.pending())
            groups, errors = lib.index_pending(paths)
            manual, removed = lib.reconcile(groups, errors, True)
            return (
                manual,
                {p: k for k, ps in groups.items() for p in ps if p in removed},
                errors,
            )

        def done(result):
            manual, removed, errors = result
            self.report(errors)
            self.finish_pending(removed)
            if not manual and not errors:
                self.notice.setText("没有发现重复视频")
            if manual:
                self.review(manual)

        self.work("正在检查重复视频…", inspect, done)

    def review(self, groups):
        if not groups:
            self.notice.setText("没有发现重复视频")
            return
        dlg = QDialog(self)
        dlg.resize(980, 560)
        dlg.setWindowTitle("视频去重 · 选择保留项")
        layout = QVBoxLayout(dlg)
        window_frame(dlg)
        area = QScrollArea()
        layout.addWidget(area)
        panel = QWidget()
        body = QVBoxLayout(panel)
        choices = []
        for i, (key, paths) in enumerate(groups.items(), 1):
            g = QButtonGroup(dlg)
            body.addWidget(QLabel(f"第 {i} 组   ·   {len(paths)} 份"))
            h = QHBoxLayout()
            body.addLayout(h)
            for j, p in enumerate(paths):
                if j and j % 2 == 0:
                    h = QHBoxLayout()
                    body.addLayout(h)
                radio = QRadioButton(display_path(p))
                radio.setToolTip(str(self.lib.root / display_path(p)))
                g.addButton(radio, j)
                h.addWidget(radio)
                radio.setChecked(j == 0)
            choices.append((g, paths, key))
        area.setWidget(panel)
        row(
            layout,
            QLabel("未保留的副本将直接删除，不进入回收站。"),
            None,
            btn("取消", dlg.reject),
            btn("确认删除副本", dlg.accept, "danger"),
        )
        if dlg.exec():
            removed = {}
            try:
                for g, paths, k in choices:
                    keep = paths[g.checkedId()]
                    for p in paths:
                        if p != keep:
                            self.lib.discard(keep, p, k)
                            removed[p] = k
            finally:
                self.finish_pending(removed)
        dlg.deleteLater()


def main():
    app = QApplication(sys.argv)
    theme(app)
    sys.excepthook = lambda typ, e, tb: tell(app.activeWindow(), e)
    window = Main(read(CONFIG) if exists(CONFIG) else {})
    window.show()
    QTimer.singleShot(0, window.start)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
