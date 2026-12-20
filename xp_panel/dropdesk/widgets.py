"""Small shared Qt widgets and the client-relative image selection canvas."""

import json
from datetime import datetime
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QIcon,
    QImage,
    QPainter,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .calibration import LABELS, SCREENS, Box
from .vision import RESOURCES

LIME = "#bafa63"
EDGE = "#2a323e"
MUTE = "#9caabd"
BLUE = "#6cccfb"
COLORS = (LIME, BLUE, "#ffc677", "#c5a1ff")
ICONS = json.loads((RESOURCES / "icons.json").read_text(encoding="utf-8"))


def install_style(app):
    from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator

    QLocale.setDefault(QLocale("ru_RU"))
    translator = QTranslator(app)
    if translator.load("qtbase_ru", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(translator)
    for path in sorted(RESOURCES.glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(path))
    app.setStyle("Fusion")
    app.setFont(QFont("Manrope", 10, QFont.Weight.DemiBold))
    app.setStyleSheet((RESOURCES / "theme.qss").read_text("utf-8").replace("ASSETS", RESOURCES.as_posix()))


@lru_cache(maxsize=200)
def glyph(name: str, color=MUTE, size=18):
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" '
        f'fill="none" stroke="{color}" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round">'
        f"{ICONS[name]}</svg>"
    )
    img = QPixmap(size * 2, size * 2)
    img.fill(Qt.GlobalColor.transparent)
    paint = QPainter(img)
    QSvgRenderer(svg.encode("utf-8")).render(paint)
    paint.end()
    img.setDevicePixelRatio(2.0)
    return img


def icon(name, color=MUTE, size=18):
    return QIcon(glyph(name, color, size))


def mark(name, color=MUTE, size=18):
    out = QLabel()
    out.setPixmap(glyph(name, color, size))
    out.setFixedSize(size, size)
    return out


def title(text, kind="title", wrap=False):
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setText(str(text))
    label.setObjectName(kind)
    label.setWordWrap(wrap)
    if kind in ("pill", "hint"):
        label.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    return label


def button(text, symbol="", handler=None, kind="normal", tip=""):
    b = QPushButton(text)
    b.setObjectName(kind)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if symbol:
        color = {"primary": "#13200e", "danger": "#fff7f7", "link": LIME, "flat": MUTE, "nav": MUTE}.get(
            kind, "#c4cfda"
        )
        ico = icon(symbol, color)
        if kind == "nav":
            ico.addPixmap(glyph(symbol, LIME), QIcon.Mode.Normal, QIcon.State.On)
        b.setIcon(ico)
        b.setIconSize(QSize(18, 18))
    if handler:
        b.clicked.connect(lambda _checked=False: handler())
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(tip)
    return b


def layout(orient, parent=None, margin=0, space=10):
    box = (QHBoxLayout if orient == "h" else QVBoxLayout)(parent)
    if isinstance(margin, int):
        margin = (margin,) * 4
    box.setContentsMargins(*margin)
    box.setSpacing(space)
    return box


def row(*items, space=10):
    line = layout("h", space=space)
    for it in items:
        if it is None:
            line.addStretch()
        elif isinstance(it, QWidget):
            line.addWidget(it)
        else:
            line.addLayout(it)
    return line


def panel(name="panel", orient="v", margin=16, space=10):
    frame = QFrame()
    frame.setObjectName(name)
    return frame, layout(orient, frame, margin, space)


def clock_text(sec):
    sec = max(0, int(sec))
    return f"{sec // 3600:02}:{sec // 60 % 60:02}:{sec % 60:02}"


def local_date(t):
    return datetime.fromtimestamp(t).strftime("%d.%m · %H:%M:%S")


def table(headers):
    v = QTableWidget(0, len(headers))
    v.setHorizontalHeaderLabels(headers)
    v.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    v.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    v.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    v.setShowGrid(False)
    v.verticalHeader().hide()
    v.verticalHeader().setDefaultSectionSize(38)
    v.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
    v.horizontalHeader().setStretchLastSection(True)
    v.horizontalHeader().setMinimumSectionSize(50)
    v.setWordWrap(False)
    return v


def fill_table(widget, rows):
    widget.setRowCount(len(rows))
    for i, cols in enumerate(rows):
        for j, value in enumerate(cols):
            it = QTableWidgetItem(str(value))
            it.setToolTip(str(value))
            widget.setItem(i, j, it)


def qimage(frame):
    h, w = frame.shape[:2]
    return QImage(frame.data, w, h, frame.strides[0], QImage.Format.Format_BGR888).copy()


class FrameCanvas(QWidget):
    """The same widget previews an image and maps rubber-band selection into its pixels."""

    selected = Signal(object)

    def __init__(self, hint="Нет кадра", editable=False):
        super().__init__()
        self.setMinimumSize(260, 145)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.hint = hint
        self.image = None
        self.boxes = {}
        self.scores = {}
        self.editable = editable
        self.focus_key = None
        self.start_pos = None
        self.end_pos = None
        self.outlines = True
        if editable:
            self.setCursor(Qt.CursorShape.CrossCursor)

    def set_frame(self, frame, boxes=None, scores=None, focus=None):
        self.image = qimage(frame) if frame is not None else None
        self.boxes = dict(boxes or {})
        self.scores = dict(scores or {})
        self.focus_key = focus
        self.start_pos = self.end_pos = None
        self.update()

    def target_rect(self):
        if self.image is None:
            return QRectF()
        bound = QRectF(self.rect()).adjusted(6, 7, -6, -7)
        scale = min(bound.width() / self.image.width(), bound.height() / self.image.height())
        w, h = self.image.width() * scale, self.image.height() * scale
        return QRectF(bound.center().x() - w / 2, bound.center().y() - h / 2, w, h)

    def mousePressEvent(self, event):
        if (
            self.editable
            and event.button() == Qt.MouseButton.LeftButton
            and self.target_rect().contains(event.position())
        ):
            self.start_pos = self.end_pos = event.position()
            self.update()

    def mouseMoveEvent(self, event):
        if self.start_pos is not None:
            self.end_pos = event.position()
            self.update()

    def mouseReleaseEvent(self, event):
        if self.start_pos is None:
            return
        r = self.target_rect()
        chosen = QRectF(self.start_pos, event.position()).normalized().intersected(r)
        self.start_pos = self.end_pos = None
        if min(chosen.width(), chosen.height()) >= 4:
            self.selected.emit(
                Box(
                    (chosen.x() - r.x()) / r.width(),
                    (chosen.y() - r.y()) / r.height(),
                    chosen.width() / r.width(),
                    chosen.height() / r.height(),
                )
            )
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#0c1015"))
        if self.image is None:
            self._empty(p)
        else:
            area = self.target_rect()
            p.drawImage(area, self.image)
            if self.outlines:
                for key, box in self.boxes.items():
                    if self.focus_key and key != self.focus_key:
                        continue
                    if not self.editable and key in SCREENS and self.scores.get(key, 0) < 0.81:
                        continue
                    r = QRectF(
                        area.x() + box.x * area.width(),
                        area.y() + box.y * area.height(),
                        box.w * area.width(),
                        box.h * area.height(),
                    )
                    color = QColor(LIME if key in SCREENS else BLUE)
                    p.setPen(QPen(color, 1.5))
                    p.drawRect(r)
                    p.setFont(QFont("Manrope", 8, QFont.Weight.Bold))
                    text = LABELS.get(key, key)
                    tw = p.fontMetrics().horizontalAdvance(text) + 12
                    badge = QRectF(max(1, min(r.left(), self.width() - tw)), max(1, r.top() - 19), tw, 18)
                    p.fillRect(badge, color)
                    p.setPen(QColor("#0c151d"))
                    p.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)
            if self.start_pos is not None:
                p.setPen(QPen(QColor(LIME), 2))
                r = QRectF(self.start_pos, self.end_pos).normalized().intersected(area)
                p.fillRect(r, QColor("#30bafa63"))
                p.drawRect(r)
        p.end()

    def _empty(self, p):
        c = QPointF(self.width() / 2, self.height() / 2)
        gradient = QRadialGradient(c, max(180, self.height() * 0.82))
        gradient.setColorAt(0, QColor("#192622"))
        gradient.setColorAt(1, QColor("#0c1015"))
        p.fillRect(self.rect(), gradient)
        p.setPen(QPen(QColor("#172026"), 1))
        for x in range(int(c.x()) % 36, self.width(), 36):
            p.drawLine(x, 0, x, self.height())
        for y in range(int(c.y()) % 36, self.height(), 36):
            p.drawLine(0, y, self.width(), y)
        if self.hint:
            p.drawPixmap(int(c.x() - 20), int(c.y() - 38), glyph("scan", LIME, 40))
            p.setPen(QColor("#b9c9cc"))
            p.setFont(QFont("Manrope", 10, QFont.Weight.DemiBold))
            p.drawText(
                self.rect().adjusted(10, 55, -10, 0),
                Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                self.hint,
            )
