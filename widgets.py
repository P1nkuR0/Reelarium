import random
from pathlib import Path
from collections import Counter
from PySide6.QtCore import (
    Qt,
    QTimer,
    QPoint,
    QPropertyAnimation,
    QUrl,
    Signal,
    QRectF,
    QSize,
    QPointF,
    QObject,
    QEvent,
    QTranslator,
    QLibraryInfo,
)
from PySide6.QtGui import (
    QColor,
    QLinearGradient,
    QPainter,
    QPolygonF,
    QPen,
    QIcon,
    QPixmap,
    QDesktopServices,
    QImageReader,
)
from PySide6.QtWidgets import (
    QApplication,
    QWidget,
    QFrame,
    QDialog,
    QLabel,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QButtonGroup,
    QLineEdit,
    QComboBox,
    QScrollArea,
    QGraphicsScene,
    QGraphicsBlurEffect,
    QGraphicsOpacityEffect,
    QToolTip,
    QSizePolicy,
    QProxyStyle,
    QStyle,
)
from library import check, actual, OUT, read, atomic
from media import clock

RATING_NAMES = {"Oth": "无评级", "Del": "待删除"}


def display_path(path):
    path = Path(path)
    if len(path.parts) >= 2 and Path(path.parts[0]) == OUT:
        rating = path.parts[1]
        path = OUT / RATING_NAMES.get(rating, rating) / Path(*path.parts[2:])
    return str(path)


def display_duration(ms):
    seconds = ms // 1000
    if seconds > 3600:
        return f"{seconds//3600}小时{seconds%3600//60}分钟"
    if seconds > 60:
        return f"{seconds//60}分钟{seconds%60}秒"
    return f"{seconds}秒"


def filename_text(metrics, name, width):
    suffix = Path(name).suffix
    if not suffix:
        return metrics.elidedText(name, Qt.ElideRight, width)
    return (
        metrics.elidedText(
            name[: -len(suffix)],
            Qt.ElideRight,
            max(0, width - metrics.horizontalAdvance(suffix)),
        )
        + suffix
    )


class FileHeading(QLabel):
    def __init__(self, p):
        super().__init__(objectName="heading")
        self.filename = p.name
        self.setTextFormat(Qt.PlainText)
        self.setToolTip(display_path(p))
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setFixedHeight(29)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setText(filename_text(self.fontMetrics(), self.filename, self.width()))


QSS = """
QWidget {color:#eee;font:14px "Microsoft YaHei UI";selection-background-color:#345781;}
QDialog,QMessageBox,QFileDialog {background:#2d3948}
QFrame#titleBar {background:#22272f;border-bottom:1px solid #373e48}
QLabel#titleName {font-size:14px;font-weight:700}
QPushButton#windowControl,QPushButton#close {background:transparent;border:0;padding:0;border-radius:6px}
QPushButton#windowControl:hover {background:#353d48}
QPushButton#close:hover {color:#ff4444;background:#422d34}
QFrame#card {background:rgba(255,255,255,16);border:1px solid #3a4049;border-radius:10px}
QFrame#workspace {background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #303e50,stop:1 #232c38);border:1px solid #52667e;border-radius:7px}
QFrame#workspace:hover,QFrame#workspace:focus {border-color:#91caff}
QLabel#pathLabel {color:#afd5fa;font-weight:600}
QFrame#sectionLine {background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #79b8ee,stop:0.14 #55789b,stop:0.45 #425165,stop:1 #343e4c)}
QFrame#actionLine {background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 transparent,stop:0.5 #94afce,stop:1 transparent)}
QLabel#notice {background:#aad7ff;color:#102840;border-radius:15px;padding:0 13px;font-weight:600}
QPushButton#play {background:#aad7ff;color:#102840;border-color:#badfff;font-weight:700}
QPushButton#play:hover {background:#d2ebff}
QPushButton#play:pressed {background:#86bce9}
QPushButton#play:disabled {background:#94aabe;color:#354658;border-color:#94aabe}
QPushButton#pin {border:0;background:transparent;padding:0}
QPushButton#pin:hover {background:#353d48}
QPushButton#pin:checked {background:#31567f}
QComboBox#filterCombo {padding-right:34px}
QComboBox#filterCombo::drop-down {width:26px;background:#b3c9e1;border-left:1px solid #7792af;border-top-right-radius:6px;border-bottom-right-radius:6px}
QComboBox#filterCombo::drop-down:hover {background:#daebff}
QComboBox#filterCombo::drop-down:disabled {background:#758498}
QPushButton#ratingRow {padding:0;min-height:36px;background:#282f39;border-color:#526074}
QPushButton#ratingRow:hover {background:#354252;border-color:#91accb}
QPushButton#ratingRow:checked {background:#29496c;border-color:#73baff}
QPushButton#ratingRow:focus {border-color:#a6d7ff}
QPushButton#ratingRow:disabled {background:#232932;border-color:#414b58}
QPushButton#ratingRow:disabled:checked {background:#323e4d;border-color:#637287}
QPushButton#ratingRow QLabel {background:transparent;color:#e4edf8}
QPushButton#ratingRow QLabel#divider {color:#91a5bd;font-size:19px}
QPushButton#ratingRow QLabel:disabled {color:#9aa7ba}
QLabel#heading {font-size:18px;font-weight:700} QLabel#muted {color:#adb8ca}
QLineEdit,QPushButton,QComboBox {padding:6px 10px; border:1px solid #68778c;background:rgba(255,255,255,14);border-radius:7px;min-height:19px}
QLineEdit,QComboBox {border-color:#8493a9;background:#222a35}
QPushButton:hover,QComboBox:hover,QLineEdit:hover {background:#373f49;border-color:#a4b6cd}
QCheckBox,QRadioButton {spacing:7px;padding:3px 2px}
QCheckBox:checked,QRadioButton:checked {color:#acd9ff}
QCheckBox:disabled,QRadioButton:disabled {color:#a4b0c2}
QRadioButton:disabled:checked {color:#c1def9}
QToolButton:hover,QToolButton:focus {background:#3a506a}
QPushButton#danger {color:#ff7979}
QPushButton:checked,QPushButton#primary {background:#294465;border-color:#71b6f7;color:#d5ebff}
QPushButton#primary:hover,QPushButton:checked:hover {background:#345781}
QPushButton#danger:checked {background:#672e38;color:#ffbaba;border-color:#cc5050}
QLabel#choiceHeading {font-size:17px;font-weight:700;color:#dceafa}
QPushButton[organizerAction="true"] {font-size:16px;padding:0 6px;min-height:31px}
QPushButton:focus,QLineEdit:focus,QComboBox:focus,QPlainTextEdit:focus {border-color:#8bcaff}
QPushButton:disabled,QPushButton#primary:disabled,QPushButton#danger:disabled,QLineEdit:disabled,QComboBox:disabled {color:#9aa7ba;background:#20242a;border-color:#465365}
QAbstractItemView,QMenu,QToolTip,QPlainTextEdit {background:#1b2028;alternate-background-color:#202630;border:1px solid #384250;border-radius:6px;outline:none}
QTableView::item,QListWidget::item {padding:6px;border:0}
QAbstractItemView::item:selected,QMenu::item:selected {background:#2b4968;color:white}
QListWidget::item:disabled,QMenu::item:disabled {color:#a3afbf;background:#20242a}
QListWidget::item:disabled:selected {background:#343e4c}
QTableView::item:hover:!selected,QListWidget::item:hover:!selected {background:#2d3847}
QHeaderView::section {background:#282f39;padding:7px;border:0;color:#b9c7da}
QTableCornerButton::section {background:#282f39}
QScrollArea,QScrollArea>QWidget>QWidget {background:transparent;border:0}
QScrollArea#tagCard {background:rgba(255,255,255,16);border:1px solid #465365;border-radius:10px;padding:5px 9px}
QScrollBar {background:#20242b;border:0}
QScrollBar:vertical {width:9px} QScrollBar:horizontal {height:9px}
QScrollBar::handle {background:#798aa1;border-radius:4px;min-height:20px;min-width:20px}
QScrollBar::handle:hover {background:#abc6e5}
QScrollBar::add-line,QScrollBar::sub-line {width:0;height:0}
QScrollBar::add-page,QScrollBar::sub-page {background:transparent}
QToolTip {background:#242932;color:#f1f6ff;border:1px solid #64768f;padding:5px}
"""


class DarkStyle(QProxyStyle):
    """Keep indicator geometry and hit testing in Qt, paint legible marks at any DPI."""

    def standardIcon(self, icon, option=None, widget=None):
        angles = {
            QStyle.SP_ArrowLeft: -90,
            QStyle.SP_ArrowRight: 90,
            QStyle.SP_FileDialogToParent: 0,
        }
        if icon not in angles:
            return super().standardIcon(icon, option, widget)
        result = QIcon()
        for mode, color in [(QIcon.Normal, "#d5e7fc"), (QIcon.Disabled, "#738198")]:
            pix = QPixmap(48, 48)
            pix.fill(Qt.transparent)
            with QPainter(pix) as painter:
                painter.setRenderHint(QPainter.Antialiasing)
                painter.translate(24, 24)
                painter.rotate(angles[icon])
                painter.setPen(QPen(QColor(color), 5, Qt.SolidLine, Qt.RoundCap))
                painter.drawLine(0, 16, 0, -15)
                painter.drawLine(-14, -1, 0, -15)
                painter.drawLine(14, -1, 0, -15)
            result.addPixmap(pix, mode)
        return result

    def pixelMetric(self, metric, option=None, widget=None):
        if metric in (
            QStyle.PM_IndicatorWidth,
            QStyle.PM_IndicatorHeight,
            QStyle.PM_ExclusiveIndicatorWidth,
            QStyle.PM_ExclusiveIndicatorHeight,
        ):
            return 18
        return super().pixelMetric(metric, option, widget)

    def drawPrimitive(self, element, option, painter, widget=None):
        if element not in (QStyle.PE_IndicatorCheckBox, QStyle.PE_IndicatorRadioButton):
            return super().drawPrimitive(element, option, painter, widget)
        enabled = bool(option.state & QStyle.State_Enabled)
        selected = bool(option.state & QStyle.State_On)
        active = enabled and bool(
            option.state & (QStyle.State_MouseOver | QStyle.State_HasFocus)
        )
        edge = "#90d0ff" if active or selected else "#b1c3da"
        if not enabled:
            edge = "#90b5d8" if selected else "#78899e"
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        painter.translate(option.rect.topLeft())
        painter.scale(option.rect.width() / 18, option.rect.height() / 18)
        painter.setPen(QPen(QColor(edge), 2))
        painter.setBrush(QColor("#25476a" if active else "#141c27"))
        if element == QStyle.PE_IndicatorRadioButton:
            painter.drawEllipse(QRectF(1, 1, 16, 16))
            if selected:
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor("#72c1ff" if enabled else "#afcae6"))
                painter.drawEllipse(QRectF(4.5, 4.5, 9, 9))
        else:
            if selected:
                painter.setBrush(QColor("#2369a6" if enabled else "#465c74"))
            painter.drawRoundedRect(QRectF(1, 1, 16, 16), 4, 4)
            if option.state & QStyle.State_NoChange:
                painter.drawLine(5, 9, 13, 9)
            if selected:
                painter.setPen(QPen(QColor("#ffffff"), 2.2, Qt.SolidLine, Qt.RoundCap))
                painter.drawLine(4, 9, 8, 13)
                painter.drawLine(8, 13, 14, 5)
        painter.restore()


def theme(app):
    app.setStyle(DarkStyle("Fusion"))
    pal = app.palette()
    for name, value in dict(
        Window="#2d3948",
        Base="#191e26",
        Button="#292f38",
        WindowText="#eeeeee",
        Text="#eeeeee",
        ButtonText="#eeeeee",
        PlaceholderText="#a5b3c6",
        ToolTipBase="#242932",
        ToolTipText="#f1f6ff",
        HighlightedText="#ffffff",
        Highlight="#314c70",
    ).items():
        pal.setColor(getattr(pal.ColorRole, name), QColor(value))
    app.setPalette(pal)
    QToolTip.setPalette(pal)
    app.setStyleSheet(QSS)
    if not hasattr(app, "dialog_filter"):
        app.qt_translation = QTranslator(app)
        if app.qt_translation.load(
            "qtbase_zh_CN", QLibraryInfo.path(QLibraryInfo.TranslationsPath)
        ):
            app.installTranslator(app.qt_translation)
        app.dialog_filter = DialogFilter(app)
        app.installEventFilter(app.dialog_filter)


class Glass(QWidget):
    def __init__(self):
        super().__init__()
        images = list((Path(__file__).parent / "bg").glob("*.png"))
        self.bg = None
        if images:
            pix = QPixmap(str(random.choice(images)))
            if pix.isNull():
                return
            scene = QGraphicsScene()
            item = scene.addPixmap(
                pix.scaled(1000, 1000, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            )
            effect = QGraphicsBlurEffect()
            effect.setBlurRadius(9)
            item.setGraphicsEffect(effect)
            self.bg = QPixmap(item.pixmap().size())
            self.bg.fill(Qt.transparent)
            with QPainter(self.bg) as painter:
                scene.render(painter, QRectF(self.bg.rect()), item.boundingRect())

    def paintEvent(self, event):
        with QPainter(self) as p:
            g = QLinearGradient(0, 0, self.width(), self.height())
            colors = (
                ("#222830", "#191d23", "#14171b")
                if self.bg
                else ("#344357", "#2d3948", "#242f3d")
            )
            for x, c in zip((0, 0.45, 1), colors):
                g.setColorAt(x, QColor(c))
            p.fillRect(self.rect(), g)
            if self.bg:
                p.setOpacity(0.24)
                size = self.bg.size().scaled(self.size(), Qt.KeepAspectRatioByExpanding)
                p.drawPixmap(
                    (self.width() - size.width()) // 2,
                    (self.height() - size.height()) // 2,
                    size.width(),
                    size.height(),
                    self.bg,
                )


def btn(text, fn=None, style="", state=None):
    b = QPushButton(text, objectName=style)
    b.setAutoDefault(False)
    b.setCursor(Qt.PointingHandCursor)
    if state is not None:
        b.setCheckable(True)
        b.setChecked(state)
    if fn:
        b.clicked.connect(lambda: fn())
    return b


class TitleButton(QPushButton):
    def __init__(self, icon, tip, callback, checked=False):
        super().__init__(
            objectName=icon if icon in ("pin", "close") else "windowControl"
        )
        self.symbol = icon
        if icon == "pin":
            self.setCheckable(True)
            self.setChecked(checked)
        self.setFixedSize(29, 27)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAutoDefault(False)
        self.setAccessibleName(tip)
        self.setToolTip(tip)
        self.clicked.connect(callback)

    def paintEvent(self, event):
        super().paintEvent(event)
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.translate(self.width() / 2, self.height() / 2)
            color = (
                "#ff8585" if self.symbol == "close" and self.underMouse() else "#c9e5ff"
            )
            painter.setPen(
                QPen(QColor(color), 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            )
            if self.symbol == "close":
                painter.drawLine(-6, -6, 6, 6)
                painter.drawLine(-6, 6, 6, -6)
                return
            if self.symbol == "minimize":
                painter.drawLine(-6, 0, 6, 0)
                return
            if self.symbol == "maximize":
                if self.window().isMaximized():
                    painter.drawPolyline(
                        QPolygonF(
                            [
                                QPointF(-3, -5),
                                QPointF(-3, -7),
                                QPointF(7, -7),
                                QPointF(7, 3),
                                QPointF(5, 3),
                            ]
                        )
                    )
                    painter.drawRoundedRect(QRectF(-6, -3, 9, 9), 1.5, 1.5)
                else:
                    painter.drawRoundedRect(QRectF(-6, -6, 12, 12), 2, 2)
                return
            if not self.isChecked():
                painter.rotate(35)
            if self.isChecked():
                painter.setBrush(QColor("#8ac7ff"))
            painter.drawPolygon(
                QPolygonF(
                    [
                        QPointF(x, y)
                        for x, y in [
                            (-4, -7),
                            (4, -7),
                            (3, -5),
                            (3, -1),
                            (5.5, 2),
                            (-5.5, 2),
                            (-3, -1),
                            (-3, -5),
                        ]
                    ]
                )
            )
            painter.drawLine(0, 2, 0, 8)


class TitleBar(QFrame):
    def __init__(self, window, maximize):
        super().__init__(window, objectName="titleBar")
        self.setFixedHeight(40)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 8, 0)
        layout.setSpacing(8)
        self.label = QLabel(objectName="titleName")
        self.label.setTextFormat(Qt.PlainText)
        self.label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.label.setAttribute(Qt.WA_TransparentForMouseEvents)
        layout.addWidget(self.label, 1)
        window.windowTitleChanged.connect(self.update_title)
        self.can_maximize = maximize

        if not isinstance(window, QDialog):
            layout.addWidget(TitleButton("minimize", "最小化", window.showMinimized))
        if maximize:
            layout.addWidget(TitleButton("maximize", "最大化 / 还原", self.toggle_size))
        layout.addWidget(TitleButton("close", "关闭", window.close))

    def add_pin(self, checked, callback):
        pin = TitleButton("pin", "窗口置顶", callback, checked)
        self.layout().insertWidget(self.layout().indexOf(self.label) + 1, pin)
        return pin

    def update_title(self):
        title = self.window().windowTitle() or "Reelarium"
        self.label.setText(
            filename_text(self.label.fontMetrics(), title, self.label.width())
        )
        self.label.setToolTip(title)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_title()

    def toggle_size(self):
        w = self.window()
        if w.isMaximized():
            w.showNormal()
        else:
            w.showMaximized()

    def mouseDoubleClickEvent(self, event):
        if self.can_maximize and event.button() == Qt.LeftButton:
            self.toggle_size()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.window().windowHandle().startSystemMove()


class ResizeHandle(QWidget):
    """Transparent edge or corner, independent of the content layout."""

    def __init__(self, window, edges, cursor):
        super().__init__(window)
        self.edges = edges
        self.setCursor(cursor)
        window.installEventFilter(self)

    def eventFilter(self, window, event):
        if event.type() in (QEvent.Resize, QEvent.Show, QEvent.WindowStateChange):
            corner, border = 12, 5
            w, h = window.width(), window.height()
            horizontal = self.edges & (Qt.LeftEdge | Qt.RightEdge)
            vertical = self.edges & (Qt.TopEdge | Qt.BottomEdge)
            thickness = corner if horizontal and vertical else border
            x = (
                (0 if horizontal == Qt.LeftEdge else w - thickness)
                if horizontal
                else corner
            )
            y = (0 if vertical == Qt.TopEdge else h - thickness) if vertical else corner
            self.setGeometry(
                x,
                y,
                thickness if horizontal else w - 2 * corner,
                thickness if vertical else h - 2 * corner,
            )
            self.setVisible(not window.isMaximized() and not window.isFullScreen())
            self.raise_()
        return False

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.window().windowHandle().startSystemResize(self.edges)


def window_frame(window, maximize=True):
    window.setWindowFlag(Qt.FramelessWindowHint)
    window.layout().setMenuBar(TitleBar(window, maximize))
    if isinstance(window, QDialog):
        window.setSizeGripEnabled(False)
    if maximize:
        cursors = {
            Qt.LeftEdge: Qt.SizeHorCursor,
            Qt.RightEdge: Qt.SizeHorCursor,
            Qt.TopEdge: Qt.SizeVerCursor,
            Qt.BottomEdge: Qt.SizeVerCursor,
            Qt.TopEdge | Qt.LeftEdge: Qt.SizeFDiagCursor,
            Qt.BottomEdge | Qt.RightEdge: Qt.SizeFDiagCursor,
            Qt.TopEdge | Qt.RightEdge: Qt.SizeBDiagCursor,
            Qt.BottomEdge | Qt.LeftEdge: Qt.SizeBDiagCursor,
        }
        window.resize_handles = {
            edges: ResizeHandle(window, edges, cursor)
            for edges, cursor in cursors.items()
        }


class DialogFilter(QObject):
    def eventFilter(self, obj, event):
        # Qt may create additional prompts inside its directory picker.
        if (
            event.type() == QEvent.Polish
            and isinstance(obj, QDialog)
            and obj.isWindow()
            and obj.layout()
            and not obj.layout().menuBar()
            and not obj.windowFlags() & Qt.FramelessWindowHint
        ):
            window_frame(obj, False)
        return False


def row(layout, *items):
    h = QHBoxLayout()
    layout.addLayout(h)
    for x in items:
        if x is None:
            h.addStretch()
        else:
            h.addWidget(x)
    return h


def card(layout):
    w = QFrame(objectName="card")
    layout.addWidget(w)
    return QVBoxLayout(w)


def tell(parent, e):
    msg = str(e)
    if isinstance(e, PermissionError) and getattr(e, "winerror", None) in (5, 32, 33):
        msg = "请关闭正在占用文件的播放器，并检查访问权限后重试。\n" + msg
    message(parent, msg, False)


def ask(parent, text):
    return message(parent, text, True)


def message(parent, text, confirm):
    dlg = QDialog(parent)
    dlg.setWindowTitle("操作确认" if confirm else "Reelarium · 提示")
    layout = QVBoxLayout(dlg)
    window_frame(dlg, False)
    layout.setContentsMargins(18, 16, 18, 14)
    label = QLabel(text)
    label.setTextFormat(Qt.PlainText)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    label.setWordWrap(True)
    label.setFixedWidth(410)
    layout.addWidget(label)
    ok = btn("确定", dlg.accept, "primary")
    if confirm:
        cancel = btn("取消", dlg.reject)
        row(layout, None, cancel, ok)
        cancel.setDefault(True)
    else:
        row(layout, None, ok)
        ok.setDefault(True)
    result = dlg.exec()
    dlg.deleteLater()
    return result == QDialog.Accepted


def play(path):
    path.stat()
    if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
        raise OSError("无法调用默认播放器")


def metrics(p, size, info, display_name=None):
    return [
        display_name or p.name,
        display_path(p.parent),
        clock(info["duration_ms"] / 1000) if info else "—",
        f"{size/1048576:,.1f} MB",
        f"{info['width']} × {info['height']}" if info else "—",
    ]


class FilterCombo(QComboBox):
    def __init__(self):
        super().__init__(objectName="filterCombo")

    def paintEvent(self, event):
        super().paintEvent(event)
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#172638"))
            painter.translate(self.width() - 14, self.height() / 2)
            painter.drawPolygon(
                QPolygonF([QPointF(-5, -2.5), QPointF(5, -2.5), QPointF(0, 3.5)])
            )


class Bubble(QLabel):
    def __init__(self, stack, text):
        super().__init__(stack.parent(), objectName="notice")
        self.stack = stack
        self.setTextFormat(Qt.PlainText)
        self.setText(text)
        self.setToolTip(text)
        self.setFixedHeight(33)
        self.setCursor(Qt.PointingHandCursor)
        self.adjustSize()
        self.effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(self.effect)
        self.effect.setOpacity(0)
        self.fade = QPropertyAnimation(self.effect, b"opacity", self)
        self.slide = QPropertyAnimation(self, b"pos", self)
        self.minimum_time = QTimer(self, singleShot=True)
        self.minimum_time.setTimerType(Qt.PreciseTimer)
        self.minimum_time.timeout.connect(self.expired)
        self.interacted = False
        self.minimum_time.start(5000)
        self.show()
        self.raise_()
        self.animate(self.fade, 1.0, 180)

    def animate(self, animation, end, duration):
        animation.stop()
        animation.setDuration(duration)
        animation.setEndValue(end)
        animation.start()

    def mousePressEvent(self, event):
        self.dismiss()
        event.accept()

    def expired(self):
        if self.interacted:
            self.dismiss()

    def dismiss(self):
        if self not in self.stack.items:
            return
        self.stack.items.remove(self)
        if not self.stack.items:
            QApplication.instance().removeEventFilter(self.stack)
        self.minimum_time.stop()
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.fade.finished.connect(self.deleteLater)
        self.animate(self.fade, 0.0, 220)
        self.animate(self.slide, self.pos() - QPoint(38, 0), 220)
        self.stack.arrange()


class Notice(QObject):
    def __init__(self, parent):
        super().__init__(parent)
        self.items = []

    def setText(self, text):
        if not text or any(b.text() == text for b in self.items):
            return
        if not self.items:
            QApplication.instance().installEventFilter(self)
        bubble = Bubble(self, text)
        self.items.insert(0, bubble)
        self.arrange(bubble)

    def arrange(self, new=None):
        for i, b in enumerate(self.items):
            b.setMaximumWidth(max(180, self.parent().width() - 60))
            target = QPoint(28, self.parent().height() - 100 - 41 * i)
            if b is new:
                b.move(target - QPoint(0, 16))
            b.animate(b.slide, target, 180)

    def eventFilter(self, obj, event):
        if not self.items:
            return False
        if obj is self.parent() and event.type() == QEvent.Resize:
            self.arrange()
        if event.type() in (
            QEvent.MouseButtonPress,
            QEvent.KeyPress,
            QEvent.Wheel,
            QEvent.TouchBegin,
        ):
            for b in self.items[:]:
                b.interacted = True
                if not b.minimum_time.isActive():
                    b.dismiss()
        return False

    def clear(self):
        for b in self.items[:]:
            b.dismiss()

    def text(self):
        return self.items[0].text() if self.items else ""

    def isHidden(self):
        return not self.items

    def isVisible(self):
        return bool(self.items)

    @property
    def minimum_time(self):
        return self.items[0].minimum_time


class ViewButton(QPushButton):
    def __init__(self):
        super().__init__()
        self.setFixedSize(36, 33)
        self.setCursor(Qt.PointingHandCursor)
        self.set_grid(False)

    def set_grid(self, grid):
        self.grid = grid
        hint = "切换到详情" if grid else "切换到缩略图"
        self.setToolTip(hint)
        self.setAccessibleName(hint)
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.translate(self.width() / 2, self.height() / 2)
            color = QColor("#c9e5ff" if self.isEnabled() else "#899bb0")
            painter.setPen(QPen(color, 1.5, Qt.SolidLine, Qt.RoundCap))
            if self.grid:
                for y in (-6, 0, 6):
                    painter.drawLine(-3, y, 8, y)
                    painter.setBrush(color)
                    painter.drawEllipse(QPointF(-7, y), 0.8, 0.8)
            else:
                for x in (-7.5, 1.5):
                    for y in (-7.5, 1.5):
                        painter.drawRoundedRect(QRectF(x, y, 6, 6), 1, 1)


class WorkspaceCard(QFrame):
    clicked = Signal()

    def __init__(self):
        super().__init__(objectName="workspace")
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName("选择视频根目录")
        self.setFixedHeight(33)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 12, 0)
        layout.setSpacing(2)
        layout.addWidget(QLabel("工作路径：", objectName="pathLabel"))
        self.value = QLabel()
        self.value.setTextFormat(Qt.PlainText)
        self.value.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout.addWidget(self.value, 1)
        for label in self.findChildren(QLabel):
            label.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setText("")

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.clicked.emit()
        else:
            super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)

    def setText(self, path):
        self.setToolTip(path)
        self.value.setText(
            self.value.fontMetrics().elidedText(
                path or "未选择", Qt.ElideMiddle, self.value.width()
            )
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setText(self.toolTip())


class TagBar(QScrollArea):
    def __init__(self):
        super().__init__(objectName="tagCard")
        self.buttons = []
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.setFixedHeight(56)

    def populate(self, tags, selected, toggle):
        panel = QWidget()
        self.buttons = []
        for tag in tags:
            button = btn(
                tag.replace("&", "&&"), lambda t=tag: toggle(t), state=tag in selected
            )
            button.setParent(panel)
            button.setToolTip(tag)
            self.buttons.append(button)
        self.setWidget(panel)
        self.reflow()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.reflow()

    def reflow(self):
        if not self.buttons:
            return
        width = max(1, self.viewport().width())
        x = y = 0
        for button in self.buttons:
            length = min(width, button.sizeHint().width())
            if x and x + length > width:
                x = 0
                y += 40
            button.setGeometry(x, y, length, 33)
            x += length + 7
        self.widget().resize(width, y + 33)
        self.setFixedHeight(min(256, y + 56))


class RatingPanel(QFrame):
    selected = Signal(int)

    def __init__(self):
        super().__init__(objectName="card")
        self.setFixedWidth(174)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        layout.addWidget(self.area)

    def populate(self, counts, current):
        content = QWidget()
        group = QButtonGroup(content)
        group.idClicked.connect(self.selected)
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(7)
        for i, (name, count) in enumerate(counts):
            selected = name == current
            name = RATING_NAMES.get(name, name)
            button = btn("", style="ratingRow", state=selected)
            button.setFixedHeight(38)
            button.setAccessibleName(f"{name} · {count}")
            button.setToolTip(f"{name} · {count}")
            group.addButton(button, i)
            cells = QHBoxLayout(button)
            cells.setContentsMargins(5, 0, 5, 0)
            cells.setSpacing(0)
            for text, role in [
                (name, "rating"),
                ("·", "divider"),
                (str(count), "count"),
            ]:
                label = QLabel(objectName=role)
                label.setTextFormat(Qt.PlainText)
                label.setAlignment(Qt.AlignCenter)
                label.setAttribute(Qt.WA_TransparentForMouseEvents)
                if role == "divider":
                    label.setFixedWidth(12)
                else:
                    label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
                label.setText(label.fontMetrics().elidedText(text, Qt.ElideRight, 59))
                cells.addWidget(label, int(role != "divider"))
            layout.addWidget(button)
        layout.addStretch()
        self.area.setWidget(content)


class Preview(QLabel):
    def __init__(self):
        super().__init__("正在生成缩略图…")
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(180, 140)
        self.setSizePolicy(
            self.sizePolicy().Policy.Ignored, self.sizePolicy().Policy.Ignored
        )
        self.path = None

    def load(self, path):
        self.path = path
        reader = QImageReader(str(path))
        if not reader.canRead():
            self.setText("无法读取图集")
            return
        ratio = self.devicePixelRatioF()
        size = reader.size().scaled(self.size() * ratio, Qt.KeepAspectRatio)
        reader.setScaledSize(size)
        pix = QPixmap.fromImage(reader.read())
        pix.setDevicePixelRatio(ratio)
        self.setPixmap(pix)

    def resizeEvent(self, e):
        if self.path:
            self.load(self.path)


def frequency(lib):
    return Counter(
        t
        for k, r in lib.data["videos"].items()
        if k not in lib.missing and r["rating"] != "Del"
        for t in r["tags"]
    )


class Choices(QScrollArea):
    changed = Signal()
    height_changed = Signal()

    def __init__(self, lib, tags=None, rating=None, operation=None):
        super().__init__()
        self.rating = rating is not None
        self.known = lib.data["ratings"][:] if self.rating else lib.data["tags"][:]
        if not self.rating:
            counts = frequency(lib)
            self.known.sort(key=lambda t: -counts[t])
        self.operation = operation
        self.selected = (
            ([rating] if rating else []) if self.rating else list(tags or [])
        )
        self.locked = set(self.selected) if operation == "add" else set()
        if operation == "remove":
            self.known = self.selected[:]
        self.editing = None
        self.inner = QWidget()
        self.setWidget(self.inner)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.controls = []
        self.entry = QLineEdit(self.inner)
        self.entry.setPlaceholderText("新评级" if self.rating else "新增 Tag")
        self.entry.setMinimumWidth(0)
        self.entry.editingFinished.connect(self.finish)
        self.entry.textChanged.connect(self.reflow)
        self.draw()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.reflow()

    def reflow(self):
        if not self.controls:
            return
        width = max(1, self.viewport().width())
        x = y = 0
        gap = 7
        height = 33
        for b in self.controls:
            if self.rating:
                length = max(1, (width - 4 * gap) // 5)
            elif b is self.entry:
                fm = b.fontMetrics()
                length = (
                    max(
                        fm.horizontalAdvance("新增标签"), fm.horizontalAdvance(b.text())
                    )
                    + 32
                )
            else:
                length = b.sizeHint().width()
            length = min(width, length)
            if x and x + length > width:
                y += height + gap
                x = 0
            b.setGeometry(x, y, length, height)
            x += length + gap
        total = y + height
        self.inner.resize(width, total)
        # Reserve two rows. Long lists stay scrollable on smaller screens.
        preferred = max(73, min(total, 233))
        if self.minimumHeight() != preferred:
            self.setFixedHeight(preferred)
            self.height_changed.emit()
        if self.entry.hasFocus():
            self.ensureWidgetVisible(self.entry, 0, 0)

    def draw(self):
        for b in self.controls:
            if b != self.entry:
                b.hide()
                b.deleteLater()
        self.controls = []
        self.entry.hide()
        if self.rating:
            items = self.known[:]
            if self.selected and self.selected[0] not in items:
                items.insert(-2, self.selected[0])
            if self.editing == "":
                items.insert(-2, "")
            items.append(None)
        elif self.operation == "remove":
            items = self.known
        else:
            items = self.selected + [x for x in self.known if x not in self.selected]
            if self.editing is None:
                items.append("")
        for t in items:
            if t == "" or t is not None and t == self.editing:
                b = self.entry
                b.show()
            else:
                label = RATING_NAMES.get(t, t) if self.rating else t
                b = btn(
                    (label or "+").replace("&", "&&"),
                    lambda t=t: self.pick(t),
                    (
                        "danger"
                        if self.rating
                        and t == "Del"
                        or self.operation == "remove"
                        and t not in self.selected
                        else ""
                    ),
                    t in self.selected,
                )
                b.setParent(self.inner)
                if t in self.locked:
                    b.setEnabled(False)
                    b.setStyleSheet(
                        "background:#314965;color:#aec9df;border-color:#517093"
                    )
                b.setToolTip(label or "新增评级")
                b.setFocusPolicy(Qt.NoFocus)
                b.show()
            self.controls.append(b)
        self.reflow()
        self.changed.emit()

    def pick(self, t):
        if t in self.locked or self.operation == "remove" and t not in self.known:
            return
        if self.rating and t in self.known:
            self.editing = None
            self.entry.clear()
            self.selected = [t]
            self.draw()
            return
        if not self.finish():
            return
        if t not in self.known:
            if (
                self.rating
                and t is None
                and self.selected
                and self.selected[0] not in self.known
            ):
                t = self.selected[0]
            self.editing = t or ""
            self.entry.setText(t or "")
            self.draw()
            self.entry.setFocus()
            self.entry.selectAll()
            return
        if t in self.selected:
            self.selected.remove(t)
        else:
            self.selected.append(t)
        self.draw()

    def finish(self):
        t = self.entry.text().strip()
        old = self.editing
        if not t and old is None:
            return True
        try:
            if t:
                check(t, "评级" if self.rating else "Tag")
            if self.rating and t.lower() in [x.lower() for x in self.known]:
                raise ValueError("评级名称重复")
        except ValueError as e:
            QToolTip.showText(
                self.entry.mapToGlobal(self.entry.rect().bottomLeft()),
                str(e),
                self.entry,
            )
            self.entry.selectAll()
            QTimer.singleShot(0, self.entry.setFocus)
            return False
        self.editing = None
        self.entry.clear()
        if self.rating:
            self.selected = [t] if t else []
        else:
            index = (
                self.selected.index(old) if old in self.selected else len(self.selected)
            )
            if old in self.selected:
                self.selected.remove(old)
            if t and t not in self.known and t not in self.selected:
                self.selected.insert(index, t)
        self.draw()
        return True


def action_button(label, callback, style):
    button = btn(label, callback, style)
    button.setProperty("organizerAction", True)
    button.setFixedHeight(33)
    button.setIconSize(QSize(25, 20))
    icon = QIcon()
    for mode, color in [
        (QIcon.Normal, "#102840" if style == "play" else "#d5ebff"),
        (QIcon.Disabled, "#9aa7ba"),
    ]:
        # Include a five-pixel gutter between the painted symbol and its caption.
        pix = QPixmap(75, 60)
        pix.fill(Qt.transparent)
        with QPainter(pix) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.scale(3.75, 3.75)
            painter.setPen(
                QPen(QColor(color), 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            )
            if label == "播放":
                painter.setBrush(QColor(color))
                painter.drawPolygon(
                    QPolygonF([QPointF(4, 2), QPointF(14, 8), QPointF(4, 14)])
                )
            elif label == "确认":
                painter.drawPolygon(
                    QPolygonF(
                        [
                            QPointF(x, y)
                            for x, y in [(2, 2), (11, 2), (14, 5), (14, 14), (2, 14)]
                        ]
                    )
                )
                painter.drawLine(5, 5, 9, 5)
                painter.drawRect(QRectF(5, 9, 6, 5))
            else:
                painter.drawLine(1, 8, 14, 8)
                painter.drawLine(9, 3, 14, 8)
                painter.drawLine(9, 13, 14, 8)
        icon.addPixmap(pix, mode)
    button.setIcon(icon)
    return button


class BatchDialog(QDialog):
    def __init__(self, main, mode, items):
        super().__init__(main)
        self.mode = mode
        self.setWindowTitle(
            f"{['批量评级','添加 Tag','移除 Tag'][mode]} · 已选择 {len(items)} 个视频"
        )
        layout = QVBoxLayout(self)
        window_frame(self, False)
        self.setMinimumWidth(490 if not mode else 610)
        lib = main.lib
        if mode:
            layout.addWidget(
                QLabel(
                    (
                        "仅添加所选 Tag，不会移除视频已有的 Tag。"
                        if mode == 1
                        else "仅移除取消选中的 Tag，不会添加新的 Tag。"
                    ),
                    objectName="muted",
                )
            )
            groups = [lib.tags_for(k) for k in dict.fromkeys(items.values())]
            union = list(dict.fromkeys(t for group in groups for t in group))
            common = set.intersection(*(set(g) for g in groups))
            self.original = [t for t in union if t in common] if mode == 1 else union
            self.choices = Choices(
                lib, tags=self.original, operation="add" if mode == 1 else "remove"
            )
        else:
            self.choices = Choices(lib, rating="")
        card(layout).addWidget(self.choices)
        self.save = action_button("确认", self.confirm, "primary")
        self.save.setFixedWidth(110)
        row(layout, None, self.save)
        self.choices.changed.connect(self.refresh)
        self.choices.entry.textChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        selected = self.choices.selected
        if self.mode == 2:
            self.result_tags = [t for t in self.original if t not in selected]
        elif self.mode == 1:
            self.result_tags = [t for t in selected if t not in self.original]
        else:
            self.result_tags = selected
        self.save.setEnabled(
            bool(self.result_tags or self.choices.entry.text().strip())
        )

    def confirm(self):
        if self.choices.finish() and self.result_tags:
            self.accept()


class Editor(QDialog):
    def __init__(self, main, p, key=None, mode="整理视频", more=False):
        super().__init__(main)
        self.main = main
        self.p = p
        self.key = key
        self.mode = mode
        self.setMinimumWidth(430)
        self.lib = main.lib
        r = self.lib.data["videos"].get(key, {})
        self.setWindowTitle(mode + "  ·  " + p.name)
        self.setWindowFlag(Qt.WindowMaximizeButtonHint)
        body = QVBoxLayout(self)
        window_frame(self)
        self.tags = self.rating = self.name = None
        if not key:
            self.build_organizer(body, more)
            return
        side = card(body)
        side.parentWidget().setFixedWidth(406)
        side.addWidget(FileHeading(p))
        if mode == "修改 Tag":
            side.addWidget(QLabel("Tag", objectName="muted"))
            self.tags = Choices(self.lib, tags=r["tags"])
            side.addWidget(self.tags)
        if mode == "修改评级":
            side.addWidget(QLabel("评级", objectName="muted"))
            self.rating = Choices(self.lib, rating=r["rating"])
            side.addWidget(self.rating)
        if mode == "重命名":
            orig = Path(r["original_filename"])
            self.name = QLineEdit(orig.stem)
            row(side, self.name, QLabel(orig.suffix))
        self.save = btn("确认修改", self.submit, "primary")
        self.caption = QLabel(objectName="muted")
        self.caption.setWordWrap(True)
        side.addWidget(self.caption)
        row(side, btn("取消", self.reject), self.save)
        for w in (self.rating, self.tags):
            if w is not None:
                w.changed.connect(self.refresh)
                w.entry.textChanged.connect(lambda: self.save.setEnabled(True))
        if self.name:
            self.name.textChanged.connect(self.refresh)
        self.refresh()

    def build_organizer(self, body, more):
        self.pin = body.menuBar().add_pin(
            self.main.config.get("pin", False), self.toggle_pin
        )
        self.setWindowFlag(Qt.WindowStaysOnTopHint, self.pin.isChecked())
        body.setContentsMargins(14, 10, 14, 14)
        body.setSpacing(10)
        strip = QHBoxLayout()
        strip.setSpacing(10)
        body.addLayout(strip)
        self.rating = Choices(
            self.lib,
            rating=self.p.parent.name if self.p.parent.parent == OUT else "",
        )
        self.pending_key = self.lib.ids.get(self.p)
        self.tags = Choices(self.lib, tags=self.lib.tags_for(self.pending_key))
        for label, editor, width in [
            ("评级", self.rating, 450),
            ("Tag", self.tags, None),
        ]:
            group = card(strip)
            group.setContentsMargins(11, 9, 11, 11)
            group.setSpacing(7)
            if width:
                group.parentWidget().setFixedWidth(width)
            heading = QLabel(label, objectName="choiceHeading")
            heading.setFixedSize(43, 73)
            heading.setAlignment(Qt.AlignCenter)
            fields = row(group, heading, editor)
            fields.setSpacing(10)
            fields.setAlignment(heading, Qt.AlignTop)
            fields.setStretch(1, 1)
            group.addStretch()
            editor.height_changed.connect(self.schedule_fit)
        strip.setStretch(1, 1)
        actions = card(strip)
        actions.setContentsMargins(12, 9, 12, 11)
        actions.parentWidget().setFixedWidth(356)
        actions.setSpacing(7)
        self.details = QLabel(objectName="muted")
        self.details.setAlignment(Qt.AlignCenter)
        self.details.setFixedHeight(33)
        self.details.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.update_info()
        actions.addWidget(self.details)
        self.save = action_button("确认", self.submit, "primary")
        self.next_btn = action_button("继续", lambda: self.submit(True), "primary")

        def enable():
            selected = bool(self.rating.selected or self.rating.entry.text().strip())
            self.save.setEnabled(selected)
            self.next_btn.setEnabled(selected and more)

        self.rating.changed.connect(enable)
        self.rating.entry.textChanged.connect(enable)
        enable()
        buttons = row(
            actions,
            action_button("播放", lambda: play(self.lib.root / self.p), "play"),
            self.save,
            self.next_btn,
        )
        for i in range(3):
            buttons.setStretch(i, 1)
        actions.addStretch()
        self.preview = Preview()
        self.preview.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        body.addWidget(self.preview, 1)
        self.setMinimumWidth(1000)
        self.aspect = None
        self.resize(min(1490, self.screen().availableGeometry().width()), 450)
        self.main.queue.image.connect(self.received)
        self.main.queue.error.connect(self.preview.setText)
        self.main.queue.info.connect(self.updated)
        self.main.queue.urgent(self.p, None)

    def schedule_fit(self):
        QTimer.singleShot(0, self.fit_preview)

    def fit_preview(self):
        if not self.aspect or not self.isVisible() or self.isMaximized():
            return
        self.layout().activate()
        screen = self.screen().availableGeometry()
        height = (
            self.preview.y()
            + max(140, round(self.preview.width() * self.aspect))
            + self.layout().contentsMargins().bottom()
        )
        self.resize(self.width(), min(height, screen.height() - 24))
        if self.geometry().bottom() > screen.bottom():
            self.move(self.x(), max(screen.top(), screen.bottom() - self.height() + 1))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self.key and event.oldSize().width() != event.size().width():
            self.schedule_fit()

    def updated(self, p, info):
        if p == self.p:
            self.update_info()

    def update_info(self):
        info = self.main.info.get(self.p)
        values = metrics(self.p, (self.lib.root / self.p).stat().st_size, info)
        length = display_duration(info["duration_ms"]) if info else "—"
        self.details.setText("  ·  ".join([length, *values[3:]]))

    def toggle_pin(self):
        self.main.config["pin"] = self.pin.isChecked()
        self.main.save_config()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, self.pin.isChecked())
        self.show()

    def received(self, p, target):
        if p == self.p:
            size = QImageReader(str(target)).size()
            if size.isValid() and size.width():
                self.aspect = size.height() / size.width()
                self.fit_preview()
            self.preview.load(target)

    def args(self):
        return dict(
            src=None if self.key else self.p,
            key=self.key or self.pending_key,
            info=self.main.info.get(self.p),
            tags=self.tags.selected if self.tags else None,
            rating=self.rating.selected[0] if self.rating else None,
            stem=self.name.text() if self.name else None,
        )

    def refresh(self):
        r = self.lib.data["videos"][self.key]
        try:
            args = self.args()
            self.caption.setText(self.lib.edit(**args, preview=True).name)
            self.save.setEnabled(
                any(
                    v is not None and v != r.get(k)
                    for k, v in [("tags", args["tags"]), ("rating", args["rating"])]
                )
                or bool(
                    self.name and self.name.text() != Path(r["original_filename"]).stem
                )
            )
        except Exception as e:
            self.caption.setText(str(e))
            self.save.setEnabled(False)

    def submit(self, more=False):
        for w in (self.tags, self.rating):
            if w is not None and not w.finish():
                return
        if self.rating and not self.rating.selected:
            return
        try:
            if not self.main.writable():
                return
            self.lib.edit(**self.args())
            self.done(2 if more else 1)
        except Exception as e:
            tell(self, e)
