"""Reusable themed components. Anything painted by hand reads theme.tokens() at paint
time, so a theme switch only needs a repaint."""

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
                               QToolButton, QVBoxLayout, QWidget)

from . import icons
from .theme import tokens, soft
from ..i18n import tr

KIND_TEXT = {"identic": "Identical", "egal": "Same name and size",
             "apropiat": "Similar size", "diferit": "Different content"}
KIND_TOKEN = {"identic": "status.confirmed", "egal": "status.likely",
              "apropiat": "status.caution", "diferit": "status.caution"}
KIND_GLYPH = {"identic": "✓", "egal": "≈", "apropiat": "~", "diferit": "≠"}
RISK_TEXT = {"game": "Game files", "app": "App files", "system": "System"}


def label(text="", role=None, wrap=False, tone=None):
    w = QLabel(text)
    if role:
        w.setProperty("role", role)
    if tone:
        w.setProperty("tone", tone)
    w.setWordWrap(wrap)
    w.setTextInteractionFlags(Qt.TextSelectableByMouse if role == "mono" else Qt.NoTextInteraction)
    return w


def button(text, variant=None, size=None, tip=None):
    b = QPushButton(text)
    if variant:
        b.setProperty("variant", variant)
    if size:
        b.setProperty("size", size)
    if tip:
        b.setToolTip(tip)
    b.setCursor(Qt.PointingHandCursor)
    return b


def chip(text, checked=False):
    b = QPushButton(text)
    b.setProperty("chip", True)
    b.setCheckable(True)
    b.setChecked(checked)
    b.setCursor(Qt.PointingHandCursor)
    return b


def repolish(w):
    w.style().unpolish(w)
    w.style().polish(w)
    w.update()


def divider():
    f = QFrame()
    f.setProperty("divider", True)
    return f


def hbox(*items, spacing=8, margins=(0, 0, 0, 0)):
    lay = QHBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for it in items:
        if it is None:
            lay.addStretch(1)
        elif isinstance(it, int):
            lay.addSpacing(it)
        elif isinstance(it, QWidget):
            lay.addWidget(it)
        else:
            lay.addLayout(it)
    return lay


def vbox(*items, spacing=8, margins=(0, 0, 0, 0)):
    lay = QVBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for it in items:
        if it is None:
            lay.addStretch(1)
        elif isinstance(it, int):
            lay.addSpacing(it)
        elif isinstance(it, QWidget):
            lay.addWidget(it)
        else:
            lay.addLayout(it)
    return lay


class Card(QFrame):
    """Rounded surface; optionally selectable (toggles on click or Space)."""
    clicked = Signal()

    def __init__(self, selectable=False, parent=None):
        super().__init__(parent)
        self.setProperty("card", True)
        self._selectable = selectable
        if selectable:
            self.setProperty("hoverable", True)
            self.setCursor(Qt.PointingHandCursor)
            self.setFocusPolicy(Qt.StrongFocus)

    def setSelected(self, on):
        self.setProperty("selected", bool(on))
        repolish(self)
        self.setAccessibleDescription(tr("selected") if on else "")

    def isSelected(self):
        return bool(self.property("selected"))

    def mouseReleaseEvent(self, e):
        if self._selectable and e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        if self._selectable and e.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter):
            self.clicked.emit()
            return
        super().keyPressEvent(e)


def paint_pill(p, x, cy, text, token, glyph=None, icon_name=None, font=None, height=20):
    """Draws a badge pill starting at x, vertically centred on cy. Returns its width."""
    t = tokens()
    f = QFont(font or p.font())
    f.setPixelSize(11)
    f.setWeight(QFont.DemiBold)
    fm = QFontMetrics(f)
    lead = 14 if (glyph or icon_name) else 0
    w = fm.horizontalAdvance(text) + 14 + lead
    r = QRectF(x, cy - height / 2, w, height)
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen if not t["contrast"] else QPen(QColor(t[token]), 1))
    p.setBrush(QColor(soft(token, 0.16)))
    p.drawRoundedRect(r, 4, 4)
    p.setFont(f)
    p.setPen(QColor(t[token]))
    tx = x + 7
    if icon_name:
        icons.paint(p, icon_name, QRectF(tx, cy - 5.5, 11, 11), t[token])
        tx += lead
    elif glyph:
        p.drawText(QRectF(tx, r.top(), 12, height), Qt.AlignVCenter | Qt.AlignLeft, glyph)
        tx += lead
    p.drawText(QRectF(tx, r.top(), w, height), Qt.AlignVCenter | Qt.AlignLeft, text)
    p.restore()
    return w


class Badge(QWidget):
    """Confidence or risk pill as a standalone widget (detail pane, review)."""

    def __init__(self, kind=None, risk=None, parent=None):
        super().__init__(parent)
        self.kind, self.risk = kind, risk
        self.setFixedHeight(22)

    def set(self, kind=None, risk=None):
        self.kind, self.risk = kind, risk
        self.updateGeometry()
        self.update()

    def _parts(self):
        out = []
        if self.kind:
            out.append((tr(KIND_TEXT[self.kind]), KIND_TOKEN[self.kind], KIND_GLYPH[self.kind], None))
        if self.risk:
            out.append((tr(RISK_TEXT[self.risk]), "status.danger", None, "lock"))
        return out

    def sizeHint(self):
        f = QFont(self.font())
        f.setPixelSize(11)
        f.setWeight(QFont.DemiBold)
        fm = QFontMetrics(f)
        w = sum(fm.horizontalAdvance(t) + 28 + 6 for t, *_ in self._parts())
        return QSize(max(w, 1), 22)

    def paintEvent(self, _):
        p = QPainter(self)
        x = 0
        for text, token, glyph, ic in self._parts():
            x += paint_pill(p, x, self.height() / 2, text, token, glyph, ic) + 6


class NavRail(QFrame):
    changed = Signal(str)

    ITEMS = (("space", "map", "Space Map"), ("home", "scan", "Duplicates"), ("results", "results", "Results"),
             ("review", "basket", "Cleanup"), ("history", "history", "History"))

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Rail")
        self.setFixedWidth(64)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 14, 10, 14)
        lay.setSpacing(6)
        self.logo = QLabel()
        self.logo.setFixedSize(44, 44)
        self.logo.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.logo)
        lay.addSpacing(10)
        self.buttons, self.badges = {}, {}
        for key, ic, text in self.ITEMS:
            lay.addWidget(self._make(key, ic, text))
        lay.addStretch(1)
        lay.addWidget(self._make("settings", "settings", "Settings"))
        self.overlay = _BadgeOverlay(self)

    def _make(self, key, ic, text):
        b = QToolButton()
        b.setCheckable(True)
        b.setAutoExclusive(True)
        b.setFixedSize(44, 40)
        b.setIconSize(QSize(20, 20))
        b.setCursor(Qt.PointingHandCursor)
        b.setFocusPolicy(Qt.TabFocus)
        b.setProperty("icon_name", ic)
        b.setProperty("label", text)
        b.clicked.connect(lambda _=False, k=key: self.changed.emit(k))
        self.buttons[key] = b
        return b

    def retheme(self):
        t = tokens()
        from .appicon import logo_pixmap
        self.logo.setPixmap(logo_pixmap(34))
        for b in self.buttons.values():
            col = t["accent"] if b.isChecked() else t["text.secondary"]
            b.setIcon(icons.icon(b.property("icon_name"), col))
            b.setToolTip(tr(b.property("label")))
            b.setAccessibleName(tr(b.property("label")))
        self.update()

    def select(self, key):
        if key in self.buttons:
            self.buttons[key].setChecked(True)
        self.retheme()

    def set_badge(self, key, text):
        self.badges[key] = text
        self.overlay.update()

    def resizeEvent(self, e):
        self.overlay.setGeometry(self.rect())
        self.overlay.raise_()
        super().resizeEvent(e)


class _BadgeOverlay(QWidget):
    """Draws the count badges above the rail buttons."""

    def __init__(self, rail):
        super().__init__(rail)
        self.rail = rail
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def paintEvent(self, e):
        t = tokens()
        self.badges, self.buttons = self.rail.badges, self.rail.buttons
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        f = QFont(self.font())
        f.setPixelSize(10)
        f.setWeight(QFont.Bold)
        p.setFont(f)
        fm = QFontMetrics(f)
        for key, text in self.badges.items():
            if not text:
                continue
            b = self.buttons[key]
            w = fm.horizontalAdvance(text) + 8
            r = QRectF(b.geometry().right() - w + 4, b.geometry().top() - 3, w, 14)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(t["accent"]))
            p.drawRoundedRect(r, 7, 7)
            p.setPen(QColor(t["accent.on"]))
            p.drawText(r, Qt.AlignCenter, text)


class UsageBar(QWidget):
    def __init__(self, frac=0.0, height=6, parent=None):
        super().__init__(parent)
        self.frac = frac
        self.setFixedHeight(height)

    def set(self, frac):
        self.frac = max(0.0, min(1.0, frac))
        self.update()

    def paintEvent(self, _):
        t = tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = self.height()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(t["track"]))
        p.drawRoundedRect(QRectF(0, 0, self.width(), h), h / 2, h / 2)
        if self.frac > 0:
            p.setBrush(QColor(t["accent"]))
            p.drawRoundedRect(QRectF(0, 0, max(h, self.width() * self.frac), h), h / 2, h / 2)


class SpaceBar(QWidget):
    """Stacked bar of reclaimable space per segment, with a legend. Click filters."""
    segmentClicked = Signal(object)
    TOKENS = ("accent", "status.likely", "status.confirmed", "status.caution", "text.secondary")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.segments = []        # [(key, label, value)]
        self.active = None
        self.setFixedHeight(40)
        self.setMouseTracking(True)
        self._rects = []

    def set(self, segments, active=None):
        self.segments, self.active = segments, active
        self.update()

    def paintEvent(self, _):
        t = tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        total = sum(v for _, _, v in self.segments) or 1
        x, W, gap = 0.0, self.width(), 3
        self._rects = []
        n = len(self.segments)
        avail = W - gap * max(0, n - 1)
        for i, (key, lab, v) in enumerate(self.segments):
            w = max(4.0, avail * v / total)
            col = QColor(t[self.TOKENS[i % len(self.TOKENS)]])
            if self.active is not None and key != self.active:
                col.setAlphaF(0.35)
            path = QPainterPath()
            path.addRoundedRect(QRectF(x, 0, w, 12), 6, 6)
            p.fillPath(path, col)
            self._rects.append((QRectF(x, 0, w, 40), key))
            x += w + gap
        f = QFont(self.font())
        f.setPixelSize(12)
        p.setFont(f)
        fm = QFontMetrics(f)
        x = 0
        for i, (key, lab, v) in enumerate(self.segments):
            col = QColor(t[self.TOKENS[i % len(self.TOKENS)]])
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(x, 25, 9, 9), 3, 3)
            p.setPen(QColor(t["text.primary"] if key == self.active else t["text.secondary"]))
            p.drawText(QPointF(x + 15, 34), lab)
            x += 15 + fm.horizontalAdvance(lab) + 20

    def mouseReleaseEvent(self, e):
        for r, key in self._rects:
            if r.contains(e.position()):
                self.segmentClicked.emit(None if key == self.active else key)
                return


class ProgressRing(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.value = None          # None = indeterminate
        self.caption = ""
        self._spin = 0
        self.setFixedSize(190, 190)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def set(self, value, caption=""):
        self.value, self.caption = value, caption
        if value is None and not self._timer.isActive():
            self._timer.start(30)
        elif value is not None:
            self._timer.stop()
        self.update()

    def stop(self):
        self._timer.stop()

    def _tick(self):
        self._spin = (self._spin + 6) % 360
        self.update()

    def paintEvent(self, _):
        t = tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(10, 10, self.width() - 20, self.height() - 20)
        pen = QPen(QColor(t["track"]), 14)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawArc(r, 0, 360 * 16)
        pen.setColor(QColor(t["accent"]))
        p.setPen(pen)
        if self.value is None:
            p.drawArc(r, int(-self._spin * 16), int(-90 * 16))
            big = "…"
        else:
            p.drawArc(r, 90 * 16, int(-360 * 16 * self.value))
            big = f"{self.value * 100:.0f}%"
        f = QFont(self.font())
        f.setPixelSize(30)
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        p.setPen(QColor(t["text.primary"]))
        p.drawText(QRectF(0, 0, self.width(), self.height() - 18), Qt.AlignCenter, big)
        f.setPixelSize(13)
        f.setWeight(QFont.Normal)
        p.setFont(f)
        p.setPen(QColor(t["text.secondary"]))
        p.drawText(QRectF(0, 40, self.width(), self.height() - 18), Qt.AlignCenter, self.caption)


class Stepper(QWidget):
    """Phase stepper: Find files, Group, Verify content."""

    def __init__(self, steps, parent=None):
        super().__init__(parent)
        self.steps = steps
        self.current = 0
        self.setFixedHeight(28)

    def set(self, i):
        self.current = i
        self.update()

    def paintEvent(self, _):
        t = tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        f = QFont(self.font())
        f.setPixelSize(13)
        fm = QFontMetrics(f)
        x, cy = 1, 14
        for i, s in enumerate(self.steps):
            done, now = i < self.current, i == self.current
            r = QRectF(x, cy - 11, 22, 22)
            if done:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(t["status.confirmed"]))
                p.drawEllipse(r)
                icons.paint(p, "check", r.adjusted(5, 5, -5, -5), t["accent.on"] if t["base"] == "dark" else "#FFFFFF")
            else:
                p.setPen(QPen(QColor(t["accent"] if now else t["border.subtle"]), 1.5))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(r)
                f.setWeight(QFont.Bold)
                p.setFont(f)
                p.setPen(QColor(t["accent"] if now else t["text.secondary"]))
                p.drawText(r, Qt.AlignCenter, str(i + 1))
            f.setWeight(QFont.DemiBold if now else QFont.Normal)
            p.setFont(f)
            p.setPen(QColor(t["text.primary"] if (now or done) else t["text.secondary"]))
            text = tr(s)
            p.drawText(QPointF(x + 30, cy + 5), text)
            x += 30 + fm.horizontalAdvance(text) + 16
            if i < len(self.steps) - 1:
                p.setPen(QPen(QColor(t["border.subtle"]), 1.5))
                p.drawLine(QPointF(x, cy), QPointF(x + 48, cy))
                x += 64


class Toast(QFrame):
    """Bottom-right, non-blocking message with an optional action (e.g. Undo)."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setProperty("raised", True)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.action = button("", "ghost")
        self.close_btn = button("✕", "ghost")
        self.close_btn.setFixedWidth(30)
        self.close_btn.setAccessibleName(tr("Close"))
        self.setLayout(hbox(self.text, self.action, self.close_btn, spacing=8, margins=(16, 8, 8, 8)))
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)
        self.close_btn.clicked.connect(self.hide)
        self._cb = None
        self.action.clicked.connect(self._run)
        self.hide()

    def _run(self):
        self.hide()
        if self._cb:
            self._cb()

    def show_message(self, text, action=None, callback=None, ms=6000):
        self.text.setText(text)
        self._cb = callback
        self.action.setVisible(bool(action))
        self.action.setText(action or "")
        self.setFixedWidth(min(460, self.parent().width() - 48))
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self.timer.start(ms)

    def reposition(self):
        par = self.parent()
        self.move(par.width() - self.width() - 24, par.height() - self.height() - 24)

    def enterEvent(self, e):
        self.timer.stop()
        super().enterEvent(e)

    def leaveEvent(self, e):
        if self.isVisible():
            self.timer.start(3000)
        super().leaveEvent(e)


class Banner(QFrame):
    """Inline message with buttons; replaces modal yes/no dialogs."""

    def __init__(self, text="", kind="info", parent=None):
        super().__init__(parent)
        self.setProperty("note", kind)
        self.label = label(text, wrap=True)
        self.lay = hbox(self.label, None, spacing=8, margins=(14, 10, 10, 10))
        self.setLayout(self.lay)

    def add(self, b):
        self.lay.addWidget(b)
        return b


def expanding(w):
    w.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    return w
