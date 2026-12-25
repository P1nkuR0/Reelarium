"""Pending video selection is independent of Qt's current row."""

from PySide6.QtCore import (
    Qt,
    QObject,
    QEvent,
    QTimer,
    QPoint,
    QRect,
    QElapsedTimer,
    QSize,
)
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QStyledItemDelegate,
    QStyle,
    QAbstractItemView,
)
from PySide6.QtGui import QColor, QPen, QPainter


def draw_check(painter, rect, checked, large=False):
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    if large:
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(12, 18, 26, 215))
        painter.drawRoundedRect(rect.adjusted(-3, -3, 3, 3), 7, 7)
    painter.translate(rect.topLeft())
    painter.scale(rect.width() / 20, rect.height() / 20)
    painter.setBrush(QColor("#2369a6" if checked else "#192532"))
    painter.setPen(QPen(QColor("#b8e0ff" if checked else "#b1c3da"), 1.6))
    painter.drawRoundedRect(1, 1, 18, 18, 4, 4)
    if checked:
        painter.setPen(QPen(Qt.white, 2.3, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(5, 10, 9, 14)
        painter.drawLine(9, 14, 16, 6)
    painter.restore()


class Details(QStyledItemDelegate):
    def __init__(self, selection):
        super().__init__(selection.main.table)
        self.selection = selection

    def paint(self, painter, option, index):
        s = self.selection
        if not s.main.page:
            return super().paint(painter, option, index)
        checked = s.path(index.row()) in s.paths
        if checked:
            option.state |= QStyle.State_Selected
        if index.column() != 5:
            return super().paint(painter, option, index)
        if checked:
            painter.fillRect(option.rect, QColor("#2b4968"))
        if checked or s.hover == index.row():
            rect = QRect(0, 0, 20, 20)
            rect.moveCenter(option.rect.center())
            draw_check(painter, rect, checked)


class MultiSelect(QObject):
    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self.paths = set()
        self.hover = -1
        self.view = None
        self.clock = QElapsedTimer()
        self.hold = QTimer(self, singleShot=True)
        self.hold.setTimerType(Qt.PreciseTimer)
        self.hold.timeout.connect(self.activate)
        self.scroll = QTimer(self, interval=35)
        self.scroll.timeout.connect(self.autoscroll)
        self.frames = {}
        self.swap_start = None
        for v in (main.table, main.grid):
            v.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)
            vp = v.viewport()
            vp.setMouseTracking(True)
            vp.installEventFilter(self)
            band = QFrame(vp)
            band.setStyleSheet(
                "background:rgba(80,161,255,45);border:1px solid #7fc6ff;"
            )
            band.setAttribute(Qt.WA_TransparentForMouseEvents)
            band.hide()
            self.frames[v] = band
        main.table.setItemDelegate(Details(self))
        h = main.table.horizontalHeader()
        h.moveSection(h.visualIndex(5), 0)
        h.moveSection(h.visualIndex(6), 2)
        main.table.setColumnWidth(5, 40)
        main.table.setColumnWidth(6, 160)
        self.all = QCheckBox(h.viewport())
        self.all.setTristate(True)
        self.all.setToolTip("全选 / 取消当前筛选")
        self.all.setFixedSize(22, 24)
        self.all.clicked.connect(self.select_all)
        h.geometriesChanged.connect(self.locate)
        h.sectionResized.connect(self.locate)
        main.table.horizontalScrollBar().valueChanged.connect(self.locate)
        self.locate()

    def locate(self, *args):
        h = self.main.table.horizontalHeader()
        self.all.move(
            h.sectionViewportPosition(5) + (h.sectionSize(5) - 22) // 2,
            (h.height() - 24) // 2,
        )

    def path(self, i):
        return self.main.model.rows[i][0]

    def visible(self):
        return [p for p, _, _ in self.main.model.rows if p in self.paths]

    def select_all(self):
        shown = {p for p, _, _ in self.main.model.rows}
        if shown <= self.paths:
            self.paths -= shown
        else:
            self.paths |= shown
        self.refresh()

    def refresh(self):
        self.main.selection()
        for v in self.frames:
            v.viewport().update()

    def update_header(self, n, total):
        self.all.setVisible(bool(self.main.page))
        self.all.setEnabled(total > 0)
        self.all.setCheckState(
            Qt.Unchecked if not n else Qt.Checked if n == total else Qt.PartiallyChecked
        )
        self.locate()

    def near(self, v, index, pos):
        if not index.isValid():
            return False
        if v == self.main.table:
            return index.column() == 5
        return QRect(v.visualRect(index).topLeft(), QSize(48, 48)).contains(pos)

    def swap_event(self, obj, event):
        t = event.type()
        if t not in (QEvent.MouseButtonPress, QEvent.MouseMove, QEvent.MouseButtonRelease):
            return False
        view = self.main.grid if obj == self.main.grid.viewport() else self.main.table
        pos = event.position().toPoint()
        index = view.indexAt(pos)
        key = self.main.model.rows[index.row()][1] if index.isValid() else None
        if t == QEvent.MouseButtonPress:
            self.cancel()
            if event.button() == Qt.LeftButton and key and self.main.can_swap():
                self.swap_start = (view, key, pos)
            return False
        if not self.swap_start or self.swap_start[0] != view:
            return False
        _, first, start = self.swap_start
        if t == QEvent.MouseMove and not event.buttons() & Qt.LeftButton:
            self.cancel()
            return False
        if (pos - start).manhattanLength() >= 10:
            obj.setCursor(Qt.ClosedHandCursor)
            self.frames[view].hide()
            if key and key != first:
                rect = view.visualRect(index)
                if view == self.main.table:
                    rect.setLeft(0)
                    rect.setRight(obj.width() - 1)
                self.frames[view].setGeometry(rect)
                self.frames[view].show()
            if t == QEvent.MouseButtonRelease and key and key != first:
                self.cancel()
                QTimer.singleShot(0, lambda: self.main.swap_sequences(first, key))
                return False
        if t == QEvent.MouseButtonRelease:
            self.cancel()
            return False
        return True

    def eventFilter(self, obj, event):
        if not self.main.page:
            return self.swap_event(obj, event)
        t = event.type()
        if t == QEvent.Leave:
            self.hover = -1
            obj.update()
        if t not in (
            QEvent.MouseButtonPress,
            QEvent.MouseButtonDblClick,
            QEvent.MouseMove,
            QEvent.MouseButtonRelease,
        ):
            return False
        v = self.main.grid if obj == self.main.grid.viewport() else self.main.table
        pos = event.position().toPoint()
        index = v.indexAt(pos)
        if t == QEvent.MouseMove:
            hover = index.row() if self.near(v, index, pos) else -1
            if self.hover != hover:
                self.hover = hover
                obj.update()
            if self.view:
                self.pos = pos
                if (pos - self.start).manhattanLength() >= 12:
                    self.active = True
                self.drag()
                return True
            return False
        if event.button() != Qt.LeftButton:
            return False
        if t in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick):
            self.view = v
            self.start = self.pos = pos
            self.origin = pos + self.offset()
            self.initial = self.paths.copy()
            self.item = index.row()
            self.box = self.near(v, index, pos)
            self.active = False
            self.clock.start()
            self.hold.start(500)
            return True
        if not self.view:
            return True
        self.pos = pos
        if self.clock.elapsed() >= 500 or (pos - self.start).manhattanLength() >= 12:
            self.active = True
        if self.active:
            self.drag()
        item = self.item
        if not self.active and self.box:
            self.paths.symmetric_difference_update([self.path(item)])
        open_item = not self.active and not self.box and item >= 0
        self.cancel()
        self.refresh()
        if open_item:
            path = self.path(item)

            def open_clicked():
                if self.main.page and not self.main.busy:
                    for i, (p, _, _) in enumerate(self.main.model.rows):
                        if p == path:
                            self.main.clicked(self.main.model.index(i, 0))
                            break

            QTimer.singleShot(0, open_clicked)
        return True

    def cancel(self):
        if self.swap_start:
            view = self.swap_start[0]
            self.frames[view].hide()
            view.viewport().unsetCursor()
            self.swap_start = None
        self.scroll.stop()
        self.hold.stop()
        if self.view:
            self.frames[self.view].hide()
        self.view = None

    def offset(self):
        return QPoint(
            self.view.horizontalScrollBar().value(),
            self.view.verticalScrollBar().value(),
        )

    def activate(self):
        if self.view:
            self.active = True
            self.drag()

    def drag(self):
        v = self.view
        rectangle = QRect(self.origin - self.offset(), self.pos).normalized()
        if self.pos != self.start:
            band = self.frames[v]
            band.setGeometry(rectangle)
            band.raise_()
            band.show()
        if not self.active:
            return
        if not self.scroll.isActive():
            self.scroll.start()
        hits = set()
        if (
            self.pos == self.start
            and self.item >= 0
            and self.offset() + self.pos == self.origin
        ):
            hits.add(self.path(self.item))
        else:
            count = len(self.main.model.rows)
            if v == self.main.table:
                height = v.rowHeight(0) if count else 1
                lo = max(0, (rectangle.top() + self.offset().y()) // height)
                hi = min(count, (rectangle.bottom() + self.offset().y()) // height + 1)
                if rectangle.right() >= 0 and rectangle.left() < v.viewport().width():
                    hits.update(self.path(i) for i in range(lo, hi))
            else:
                height = max(1, v.gridSize().height())
                lo = max(0, (rectangle.top() + self.offset().y()) // height * v.columns)
                hi = min(
                    count,
                    ((rectangle.bottom() + self.offset().y()) // height + 1)
                    * v.columns,
                )
                for i in range(lo, hi):
                    if rectangle.intersects(
                        v.visualRect(self.main.model.index(i, 0)).adjusted(4, 4, -4, -4)
                    ):
                        hits.add(self.path(i))
        self.paths = self.initial ^ hits
        self.refresh()

    def autoscroll(self):
        if self.pos == self.start:
            return
        v = self.view
        step = (
            -18
            if self.pos.y() < 20
            else 18 if self.pos.y() > v.viewport().height() - 20 else 0
        )
        if step:
            bar = v.verticalScrollBar()
            bar.setValue(bar.value() + step)
            self.drag()
