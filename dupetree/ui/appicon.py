"""The DupeTree icon: two stacked file sheets with a check, on a rounded square.
Drawn with QPainter so the in-app logo follows the accent colour; the .ico used by
the exe is generated from the same drawing (tools/make_icon.py)."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap

from .theme import mix, tokens

BRAND = ("#5B6CFF", "#9B5CF6")


def draw(p, size, c1=BRAND[0], c2=BRAND[1]):
    s = float(size)
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(0, 0, s, s)
    g.setColorAt(0, QColor(c1))
    g.setColorAt(1, QColor(c2))
    p.setPen(Qt.NoPen)
    p.setBrush(g)
    p.drawRoundedRect(QRectF(0, 0, s, s), s * 0.23, s * 0.23)

    def sheet(x, y, w, h, alpha):
        fold = w * 0.3
        path = QPainterPath()
        path.moveTo(x, y)
        path.lineTo(x + w - fold, y)
        path.lineTo(x + w, y + fold)
        path.lineTo(x + w, y + h)
        path.lineTo(x, y + h)
        path.closeSubpath()
        col = QColor("#FFFFFF")
        col.setAlphaF(alpha)
        p.setBrush(col)
        r = s * 0.035
        p.drawPath(path)
        return r

    w, h = s * 0.40, s * 0.50
    sheet(s * 0.20, s * 0.16, w, h, 0.45)            # the copy behind
    sheet(s * 0.38, s * 0.32, w, h, 1.0)             # the original in front
    pen = QPen(QColor(c1), max(1.5, s * 0.06))
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    path = QPainterPath(QPointF(s * 0.47, s * 0.58))
    path.lineTo(s * 0.55, s * 0.66)
    path.lineTo(s * 0.70, s * 0.49)
    p.drawPath(path)


def logo_pixmap(size, ratio=2.0):
    t = tokens()
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    a = t.get("accent", BRAND[0])
    draw(p, pm.width(), a, mix(a, "#9B5CF6", 0.5) if not t.get("contrast") else a)
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


def app_icon():
    ic = QIcon()
    for sz in (16, 24, 32, 48, 64, 128, 256):
        pm = QPixmap(sz, sz)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        draw(p, sz)
        p.end()
        ic.addPixmap(pm)
    return ic
