"""Original vector icons drawn with QPainter (no third-party assets)."""
from __future__ import annotations

from functools import lru_cache

from .qt import QPointF, QRectF, Qt
from .qt import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF

INK = QColor("#3c4043")
RED = QColor("#E53935")
BLUE = QColor("#1a73e8")


def _pm(draw) -> QIcon:
    pm = QPixmap(48, 48)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(2, 2)
    draw(p)
    p.end()
    return QIcon(pm)


def _pen(c=INK, w=2.0):
    pen = QPen(c, w)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def _text(p, s, c=INK, size=13, bold=True):
    f = QFont()
    f.setPixelSize(size)
    f.setBold(bold)
    p.setFont(f)
    p.setPen(c)
    p.drawText(QRectF(0, 0, 24, 24), int(Qt.AlignmentFlag.AlignCenter), s)


def _arrow(p, a, b, c=RED):
    p.setPen(_pen(c, 2.4))
    p.drawLine(a, b)
    p.setBrush(c)
    p.setPen(_pen(c, 1))
    p.drawPolygon(QPolygonF([b, QPointF(b.x() - 7, b.y() + 1), QPointF(b.x() - 1, b.y() + 7)]))


DRAW = {
    "select": lambda p: (p.setPen(_pen(INK, 1.5)), p.setBrush(QColor("white")),
                         p.drawPolygon(QPolygonF([QPointF(6, 3), QPointF(6, 19), QPointF(10, 15),
                                                  QPointF(13, 21), QPointF(15, 20), QPointF(12, 14),
                                                  QPointF(18, 14)]))),
    "draw": lambda p: (p.setPen(_pen(RED, 2.2)),
                       p.drawPolyline(QPolygonF([QPointF(4, 19), QPointF(8, 11), QPointF(13, 15), QPointF(19, 5)])),
                       p.setPen(_pen(INK, 1.4)), p.setBrush(QColor("#fbbc04")),
                       p.drawEllipse(QRectF(17, 3, 4, 4))),
    "erase": lambda p: (p.setPen(_pen(INK, 1.5)), p.setBrush(QColor("#f48fb1")),
                        p.drawPolygon(QPolygonF([QPointF(5, 14), QPointF(14, 5), QPointF(21, 12), QPointF(12, 21)])),
                        p.setBrush(QColor("white")),
                        p.drawPolygon(QPolygonF([QPointF(5, 14), QPointF(9, 10), QPointF(16, 17), QPointF(12, 21)])),
                        p.setPen(_pen(INK, 1.6)), p.drawLine(QPointF(3, 21), QPointF(21, 21))),
    "arrow": lambda p: _arrow(p, QPointF(4, 20), QPointF(19, 5)),
    "line": lambda p: (p.setPen(_pen(RED, 2.6)), p.drawLine(QPointF(4, 20), QPointF(20, 4))),
    "rect": lambda p: (p.setPen(_pen(RED, 2.2)), p.drawRect(QRectF(4, 6, 16, 12))),
    "ellipse": lambda p: (p.setPen(_pen(RED, 2.2)), p.drawEllipse(QRectF(3, 6, 18, 12))),
    "callout": lambda p: (p.setPen(_pen(INK, 1.6)), p.setBrush(QColor("white")),
                          p.drawRoundedRect(QRectF(3, 4, 18, 11), 3, 3),
                          p.drawPolygon(QPolygonF([QPointF(7, 15), QPointF(5, 21), QPointF(11, 15)])),
                          p.setPen(_pen(RED, 1.6)), p.drawLine(QPointF(6, 9.5), QPointF(17, 9.5))),
    "text": lambda p: _text(p, "A", RED, 17),
    "highlight": lambda p: (p.fillRect(QRectF(3, 9, 18, 7), QColor(255, 235, 59)),
                            p.setPen(_pen(INK, 1.2)), p.drawLine(QPointF(5, 12.5), QPointF(19, 12.5))),
    "blur": lambda p: [p.fillRect(QRectF(4 + 4 * (i % 4), 4 + 4 * (i // 4), 4, 4),
                                  QColor(90 + (i * 37) % 140, 110 + (i * 53) % 120, 150 + (i * 29) % 100))
                       for i in range(16)],
    "insert": lambda p: (p.setPen(_pen(INK, 1.6)), p.setBrush(QColor("#e3f2fd")), p.drawRoundedRect(QRectF(2, 3, 15, 13), 2, 2),
                          p.setPen(Qt.PenStyle.NoPen), p.setBrush(QColor("#43a047")), p.drawEllipse(QRectF(4, 5, 3.5, 3.5)),
                          p.setBrush(QColor("#1e88e5")), p.drawPolygon(QPolygonF([QPointF(4, 14), QPointF(9, 8.5), QPointF(12, 12), QPointF(14, 10), QPointF(16, 14)])),
                          p.setPen(_pen(QColor("white"), 4.2)), p.drawLine(QPointF(18.5, 13), QPointF(18.5, 22)), p.drawLine(QPointF(14, 17.5), QPointF(23, 17.5)),
                          p.setPen(_pen(RED, 2.4)), p.drawLine(QPointF(18.5, 13), QPointF(18.5, 22)), p.drawLine(QPointF(14, 17.5), QPointF(23, 17.5))),
    "step": lambda p: (p.setPen(Qt.PenStyle.NoPen), p.setBrush(RED), p.drawEllipse(QRectF(3, 3, 18, 18)),
                       _text(p, "1", QColor("white"), 12)),
    "fill": lambda p: (p.setPen(_pen(INK, 1.6)), p.setBrush(QColor("#e8f0fe")),
                       p.drawPolygon(QPolygonF([QPointF(4, 12), QPointF(12, 4), QPointF(19, 11), QPointF(11, 19)])),
                       p.setBrush(RED), p.setPen(Qt.PenStyle.NoPen),
                       p.drawEllipse(QRectF(17, 14, 5, 6))),
    "cutout": lambda p: (p.setPen(_pen(INK, 1.4)), p.setBrush(QColor("#e8f0fe")),
                         p.drawRect(QRectF(3, 3, 18, 6)), p.drawRect(QRectF(3, 15, 18, 6)),
                         p.setPen(QPen(RED, 1.8, Qt.PenStyle.DashLine)),
                         p.drawLine(QPointF(2, 12), QPointF(22, 12))),
    "crop": lambda p: (p.setPen(_pen(INK, 2.2)), p.drawPolyline(QPolygonF([QPointF(7, 2), QPointF(7, 17), QPointF(22, 17)])),
                       p.drawPolyline(QPolygonF([QPointF(2, 7), QPointF(17, 7), QPointF(17, 22)]))),
    "canvas": lambda p: (p.setPen(_pen(INK, 1.2)), p.setBrush(QColor("#e8f0fe")), p.drawRect(QRectF(7, 7, 10, 10)),
                         _arrow(p, QPointF(12, 12), QPointF(21, 3), BLUE)),
    "effects": lambda p: (p.fillRect(QRectF(7, 7, 14, 14), QColor(0, 0, 0, 70)),
                          p.setPen(_pen(INK, 1.4)), p.setBrush(QColor("white")), p.drawRect(QRectF(3, 3, 14, 14))),
    "region": lambda p: (p.setPen(QPen(BLUE, 1.8, Qt.PenStyle.DashLine)), p.drawRect(QRectF(3, 5, 18, 14)),
                         p.setPen(_pen(RED, 2)), p.drawLine(QPointF(12, 9), QPointF(12, 15)),
                         p.drawLine(QPointF(9, 12), QPointF(15, 12))),
    "window": lambda p: (p.setPen(_pen(INK, 1.6)), p.setBrush(QColor("white")), p.drawRect(QRectF(3, 4, 18, 16)),
                         p.fillRect(QRectF(3, 4, 18, 4), BLUE)),
    "fullscreen": lambda p: (p.setPen(_pen(INK, 1.6)), p.setBrush(QColor("#e8f0fe")), p.drawRect(QRectF(2, 4, 20, 13)),
                             p.drawLine(QPointF(8, 21), QPointF(16, 21)), p.drawLine(QPointF(12, 17), QPointF(12, 21))),
    "open": lambda p: (p.setPen(_pen(INK, 1.4)), p.setBrush(QColor("#fbbc04")),
                       p.drawPolygon(QPolygonF([QPointF(2, 6), QPointF(9, 6), QPointF(11, 8), QPointF(22, 8),
                                                QPointF(22, 20), QPointF(2, 20)]))),
    "undo": lambda p: (p.setPen(_pen(INK, 2)), p.drawArc(QRectF(5, 6, 14, 12), 90 * 16, -200 * 16),
                       p.drawPolyline(QPolygonF([QPointF(9, 3), QPointF(5, 7), QPointF(9, 11)]))),
    "redo": lambda p: (p.setPen(_pen(INK, 2)), p.drawArc(QRectF(5, 6, 14, 12), 90 * 16, 200 * 16),
                       p.drawPolyline(QPolygonF([QPointF(15, 3), QPointF(19, 7), QPointF(15, 11)]))),
    "flatten": lambda p: (p.setPen(_pen(INK, 1.4)), p.setBrush(QColor("#e8f0fe")),
                          p.drawPolygon(QPolygonF([QPointF(2, 16), QPointF(12, 12), QPointF(22, 16), QPointF(12, 20)])),
                          _arrow(p, QPointF(12, 2), QPointF(12, 11), BLUE)),
    "copy": lambda p: (p.setPen(_pen(INK, 1.5)), p.setBrush(QColor("white")), p.drawRect(QRectF(8, 3, 12, 14)),
                       p.drawRect(QRectF(4, 7, 12, 14))),
    "save": lambda p: (p.setPen(_pen(INK, 1.5)), p.setBrush(BLUE), p.drawRect(QRectF(3, 3, 18, 18)),
                       p.fillRect(QRectF(7, 3, 10, 7), QColor("white")), p.fillRect(QRectF(6, 13, 12, 8), QColor("white"))),
    "zoom_in": lambda p: (p.setPen(_pen(INK, 2)), p.drawEllipse(QRectF(3, 3, 13, 13)), p.drawLine(QPointF(14, 14), QPointF(21, 21)),
                          p.drawLine(QPointF(6.5, 9.5), QPointF(12.5, 9.5)), p.drawLine(QPointF(9.5, 6.5), QPointF(9.5, 12.5))),
    "zoom_out": lambda p: (p.setPen(_pen(INK, 2)), p.drawEllipse(QRectF(3, 3, 13, 13)), p.drawLine(QPointF(14, 14), QPointF(21, 21)),
                           p.drawLine(QPointF(6.5, 9.5), QPointF(12.5, 9.5))),
    "fit": lambda p: (p.setPen(_pen(INK, 2)), p.drawPolyline(QPolygonF([QPointF(3, 9), QPointF(3, 3), QPointF(9, 3)])),
                      p.drawPolyline(QPolygonF([QPointF(15, 3), QPointF(21, 3), QPointF(21, 9)])),
                      p.drawPolyline(QPolygonF([QPointF(21, 15), QPointF(21, 21), QPointF(15, 21)])),
                      p.drawPolyline(QPolygonF([QPointF(9, 21), QPointF(3, 21), QPointF(3, 15)]))),
    "delete": lambda p: (p.setPen(_pen(RED, 2.4)), p.drawLine(QPointF(6, 6), QPointF(18, 18)), p.drawLine(QPointF(18, 6), QPointF(6, 18))),
    "raise": lambda p: (p.setPen(_pen(INK, 1.3)), p.setBrush(QColor("#dadce0")), p.drawRect(QRectF(3, 9, 12, 12)),
                        p.setBrush(BLUE), p.drawRect(QRectF(9, 3, 12, 12))),
    "lower": lambda p: (p.setPen(_pen(INK, 1.3)), p.setBrush(BLUE), p.drawRect(QRectF(9, 3, 12, 12)),
                        p.setBrush(QColor("#dadce0")), p.drawRect(QRectF(3, 9, 12, 12))),
    "library": lambda p: [p.fillRect(QRectF(3 + 10 * (i % 2), 3 + 10 * (i // 2), 8, 8), BLUE if i == 0 else INK) for i in range(4)],
    "editor": lambda p: (p.setPen(_pen(INK, 1.4)), p.setBrush(QColor("white")), p.drawRect(QRectF(3, 4, 18, 16)),
                         _arrow(p, QPointF(7, 17), QPointF(17, 8))),
    "settings": lambda p: (p.setPen(_pen(INK, 3)), [p.drawLine(QPointF(12, 2), QPointF(12, 22)) for _ in [0]],
                           p.drawLine(QPointF(2, 12), QPointF(22, 12)), p.drawLine(QPointF(5, 5), QPointF(19, 19)),
                           p.drawLine(QPointF(19, 5), QPointF(5, 19)), p.setBrush(QColor("white")), p.setPen(_pen(INK, 2)),
                           p.drawEllipse(QRectF(6, 6, 12, 12))),
    "timer": lambda p: (p.setPen(_pen(INK, 1.8)), p.drawEllipse(QRectF(4, 5, 16, 16)), p.drawLine(QPointF(12, 13), QPointF(12, 8)),
                        p.drawLine(QPointF(12, 13), QPointF(15, 15)), p.drawLine(QPointF(9, 2), QPointF(15, 2))),
    "folder": lambda p: (p.setPen(_pen(INK, 1.2)), p.setBrush(QColor("#fbbc04")),
                         p.drawPolygon(QPolygonF([QPointF(2, 6), QPointF(9, 6), QPointF(11, 8), QPointF(22, 8),
                                                  QPointF(22, 20), QPointF(2, 20)]))),
    "tag": lambda p: (p.setPen(_pen(INK, 1.2)), p.setBrush(QColor("#34a853")),
                      p.drawPolygon(QPolygonF([QPointF(3, 3), QPointF(12, 3), QPointF(21, 12), QPointF(12, 21), QPointF(3, 12)])),
                      p.setBrush(QColor("white")), p.drawEllipse(QRectF(6, 6, 4, 4))),
    "calendar": lambda p: (p.setPen(_pen(INK, 1.3)), p.setBrush(QColor("white")), p.drawRect(QRectF(3, 5, 18, 16)),
                           p.fillRect(QRectF(3, 5, 18, 5), RED)),
}


@lru_cache(maxsize=None)
def icon(name: str) -> QIcon:
    return _pm(DRAW[name])


def color_icon(color: QColor, size: int = 18) -> QIcon:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    if color.alpha() < 255:
        p.fillRect(0, 0, size, size, QColor("white"))
        p.fillRect(0, 0, size // 2, size // 2, QColor("#ccc"))
        p.fillRect(size // 2, size // 2, size // 2, size // 2, QColor("#ccc"))
    p.fillRect(0, 0, size, size, color)
    p.setPen(QColor("#5f6368"))
    p.drawRect(0, 0, size - 1, size - 1)
    if color.alpha() == 0:
        p.setPen(QPen(RED, 2))
        p.drawLine(2, size - 2, size - 2, 2)
    p.end()
    return QIcon(pm)


# SnapTray app logo: dark navy rounded square, cyan viewfinder corner brackets and a
# cyan lightning bolt. Kept in sync with assets/snaptray.svg (desktop / package icons).
APP_LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 512 512">
  <rect x="16" y="16" width="480" height="480" rx="94" ry="94" fill="#07101f"/>
  <g fill="none" stroke="#00ccfe" stroke-width="26" stroke-linecap="round" stroke-linejoin="round">
    <path d="M106.5 164 L106.5 116 A15 15 0 0 1 121.5 101 L169.5 101"/>
    <path d="M402.5 164 L402.5 116 A15 15 0 0 0 387.5 101 L339.5 101"/>
    <path d="M106.5 334 L106.5 382 A15 15 0 0 0 121.5 397 L169.5 397"/>
    <path d="M402.5 334 L402.5 382 A15 15 0 0 1 387.5 397 L339.5 397"/>
  </g>
  <path fill="#00ccfe" d="M294.5 122.2 L271.9 221.5 L333.6 221.5 L219.8 375.8 L239.8 275.1 L179.8 275.1 Z"/>
</svg>
"""

APP_ICON_SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)

# Bracket centre-lines in the 512 logo space: (start, corner entry, arc end, end, arc sweep).
_BRACKETS = (
    ((106.5, 164.0), (106.5, 116.0), (121.5, 101.0), (169.5, 101.0)),
    ((405.5, 164.0), (405.5, 116.0), (390.5, 101.0), (339.5, 101.0)),
    ((106.5, 334.0), (106.5, 382.0), (121.5, 397.0), (169.5, 397.0)),
    ((405.5, 334.0), (405.5, 382.0), (390.5, 397.0), (339.5, 397.0)),
)
_BOLT = ((294.5, 122.2), (271.9, 221.5), (333.6, 221.5), (219.8, 375.8), (239.8, 275.1), (179.8, 275.1))


def _paint_app_logo_fallback(pm: QPixmap, size: int) -> None:
    """QPainter drawing of the same logo, used only if QtSvg is unavailable."""
    k = size / 512.0
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(k, k)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#07101f"))
    p.drawRoundedRect(QRectF(16, 16, 480, 480), 94, 94)
    pen = QPen(QColor("#00ccfe"), 26)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    for (sx, sy), (cx, cy), (ax, ay), (ex, ey) in _BRACKETS:
        path = QPainterPath(QPointF(sx, sy))
        path.lineTo(cx, cy)
        # quarter-circle corner of radius 15
        r = 15.0
        left = min(cx, ax) if cx != ax else cx - r
        top = min(cy, ay) if cy != ay else cy - r
        rect = QRectF(left, top, 2 * r, 2 * r)
        import math
        start = math.degrees(math.atan2(-(cy - rect.center().y()), cx - rect.center().x()))
        end = math.degrees(math.atan2(-(ay - rect.center().y()), ax - rect.center().x()))
        sweep = end - start
        while sweep <= -180:
            sweep += 360
        while sweep > 180:
            sweep -= 360
        path.arcTo(rect, start, sweep)
        path.lineTo(ex, ey)
        p.drawPath(path)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#00ccfe"))
    p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in _BOLT]))
    p.end()


def app_logo_pixmap(size: int = 256) -> QPixmap:
    """Render the SnapTray logo into a transparent pixmap of *size* x *size* pixels."""
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    try:
        from .qt import QByteArray, QSvgRenderer
        if QSvgRenderer is None:
            raise RuntimeError("QtSvg unavailable")
        renderer = QSvgRenderer(QByteArray(APP_LOGO_SVG.encode("utf-8")))
        if renderer.isValid():
            p = QPainter(pm)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            renderer.render(p)
            p.end()
            return pm
    except Exception:
        pass
    _paint_app_logo_fallback(pm, size)
    return pm


@lru_cache(maxsize=1)
def app_icon() -> QIcon:
    """The SnapTray application icon (window titlebar, taskbar, system tray)."""
    ic = QIcon()
    for s in APP_ICON_SIZES:
        ic.addPixmap(app_logo_pixmap(s))
    return ic
