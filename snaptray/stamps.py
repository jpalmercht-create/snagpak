"""SnapTray built-in stamp / clipart library (v3.4).

100% original artwork drawn with QPainter vector paths on a 256x256 canvas,
released under the MIT license together with SnapTray. No third-party or
stock imagery is used. Every stamp renders onto a fully transparent background.
"""
from __future__ import annotations

import math
from functools import lru_cache

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (QBrush, QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath,
                         QPen, QPolygonF, QRadialGradient)

SIZE = 256

CATEGORIES = (
    "Cursors & Pointers",
    "Status & Alerts",
    "Arrows & Flow",
    "UI & Training",
    "Tech & Devices",
    "Business & Reactions",
)

# palette
INK = "#263238"
WHITE = "#ffffff"
BLUE = "#1e88e5"
DBLUE = "#1565c0"
LBLUE = "#90caf9"
RED = "#e53935"
DRED = "#b71c1c"
GREEN = "#43a047"
DGREEN = "#2e7d32"
YELLOW = "#fdd835"
ORANGE = "#fb8c00"
PURPLE = "#8e24aa"
GREY = "#90a4ae"
DGREY = "#546e7a"
LGREY = "#eceff1"
PINK = "#ec407a"


def _c(v) -> QColor:
    return v if isinstance(v, QColor) else QColor(v)


def fill(p: QPainter, path, color) -> None:
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(_c(color))
    if isinstance(path, QRectF):
        p.drawRect(path)
    else:
        p.drawPath(path)


def stroke(p: QPainter, path, color, w=14, cap=Qt.PenCapStyle.RoundCap) -> None:
    pen = QPen(_c(color), w, Qt.PenStyle.SolidLine, cap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawPath(path)


def outlined(p: QPainter, path, color, outline=INK, w=10) -> None:
    pen = QPen(_c(outline), w, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(_c(color))
    p.drawPath(path)


def rect(x, y, w, h) -> QPainterPath:
    pa = QPainterPath(); pa.addRect(QRectF(x, y, w, h)); return pa


def rrect(x, y, w, h, r) -> QPainterPath:
    pa = QPainterPath(); pa.addRoundedRect(QRectF(x, y, w, h), r, r); return pa


def ell(cx, cy, rx, ry=None) -> QPainterPath:
    ry = rx if ry is None else ry
    pa = QPainterPath(); pa.addEllipse(QPointF(cx, cy), rx, ry); return pa


def poly(pts) -> QPainterPath:
    pa = QPainterPath(); pa.addPolygon(QPolygonF([QPointF(*pt) for pt in pts])); pa.closeSubpath(); return pa


def line(pts) -> QPainterPath:
    pa = QPainterPath(); pa.moveTo(*pts[0])
    for pt in pts[1:]:
        pa.lineTo(*pt)
    return pa


def star(cx, cy, ro, ri, n=5, rot=-90) -> QPainterPath:
    pts = []
    for i in range(n * 2):
        a = math.radians(rot + i * 180.0 / n)
        r = ro if i % 2 == 0 else ri
        pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return poly(pts)


def sparkle(cx, cy, r) -> QPainterPath:
    pa = QPainterPath()
    k = r * 0.22
    pa.moveTo(cx, cy - r)
    pa.quadTo(cx + k, cy - k, cx + r, cy)
    pa.quadTo(cx + k, cy + k, cx, cy + r)
    pa.quadTo(cx - k, cy + k, cx - r, cy)
    pa.quadTo(cx - k, cy - k, cx, cy - r)
    return pa


def text(p: QPainter, s: str, cx, cy, size, color=WHITE, bold=True) -> None:
    f = QFont("Sans Serif")
    f.setPixelSize(int(size))
    f.setBold(bold)
    p.setFont(f)
    p.setPen(_c(color))
    p.drawText(QRectF(cx - size, cy - size, size * 2, size * 2), Qt.AlignmentFlag.AlignCenter, s)


def arrow_poly(x1, y1, x2, y2, shaft=36, head=92) -> QPainterPath:
    """Straight block arrow from (x1,y1) to tip (x2,y2)."""
    ang = math.atan2(y2 - y1, x2 - x1)
    L = math.hypot(x2 - x1, y2 - y1)
    hl = min(L * 0.5, head * 0.8)
    pts = [(0, -shaft / 2), (L - hl, -shaft / 2), (L - hl, -head / 2), (L, 0),
           (L - hl, head / 2), (L - hl, shaft / 2), (0, shaft / 2)]
    out = []
    for px, py in pts:
        out.append((x1 + px * math.cos(ang) - py * math.sin(ang),
                    y1 + px * math.sin(ang) + py * math.cos(ang)))
    return poly(out)


def ring_arrow(cx, cy, r, a0, a1, w=26, head=60) -> QPainterPath:
    """Arc arrow (degrees, Qt convention) for refresh icons."""
    pa = QPainterPath()
    path = QPainterPath()
    path.arcMoveTo(QRectF(cx - r, cy - r, 2 * r, 2 * r), a0)
    path.arcTo(QRectF(cx - r, cy - r, 2 * r, 2 * r), a0, a1 - a0)
    stroker_pts = []
    n = 40
    for i in range(n + 1):
        a = math.radians(a0 + (a1 - a0) * i / n)
        stroker_pts.append((cx + r * math.cos(a), cy - r * math.sin(a)))
    outer = [(cx + (r + w / 2) * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
              cy - (r + w / 2) * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]
    inner = [(cx + (r - w / 2) * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
              cy - (r - w / 2) * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]
    end = stroker_pts[-1]
    a = math.radians(a1)
    # tangent direction at end (increasing angle)
    sgn = 1 if a1 > a0 else -1
    tx, ty = -math.sin(a) * sgn, -math.cos(a) * sgn
    nx, ny = math.cos(a), -math.sin(a)
    tip = (end[0] + tx * head * 0.9, end[1] + ty * head * 0.9)
    h1 = (end[0] + nx * head / 2, end[1] + ny * head / 2)
    h2 = (end[0] - nx * head / 2, end[1] - ny * head / 2)
    pts = outer + [h1, tip, h2] + inner[::-1]
    return poly(pts)


# ============================================================ Cursors & Pointers
def s_mouse_cursor(p):
    pa = poly([(52, 22), (52, 206), (98, 164), (128, 232), (160, 218), (130, 152), (196, 146)])
    outlined(p, pa, WHITE, INK, 12)


def s_pointer_hand(p):
    pa = QPainterPath()
    pa.addRoundedRect(QRectF(92, 24, 40, 130), 20, 20)
    body = rrect(58, 100, 150, 120, 40)
    for x in (132, 168):
        body = body.united(rrect(x, 96, 38, 80, 19))
    body = body.united(rrect(26, 130, 60, 40, 20))
    pa = pa.united(body)
    outlined(p, pa.simplified(), "#ffe0b2", "#6d4c41", 10)


def s_click_burst(p):
    for a in (-150, -115, -80, -45, -10):
        r = math.radians(a)
        x1, y1 = 128 + 78 * math.cos(r), 128 + 78 * math.sin(r)
        x2, y2 = 128 + 112 * math.cos(r), 128 + 112 * math.sin(r)
        stroke(p, line([(x1, y1), (x2, y2)]), ORANGE, 16)
    pa = poly([(70, 60), (70, 214), (110, 178), (136, 234), (162, 222), (136, 168), (190, 162)])
    outlined(p, pa, WHITE, INK, 11)


def s_crosshair(p):
    stroke(p, ell(128, 128, 78), RED, 14)
    for a, b in (((128, 14), (128, 80)), ((128, 176), (128, 242)), ((14, 128), (80, 128)), ((176, 128), (242, 128))):
        stroke(p, line([a, b]), RED, 14)
    fill(p, ell(128, 128, 12), RED)


def s_magnifier(p):
    stroke(p, line([(160, 160), (226, 226)]), DGREY, 30)
    fill(p, ell(106, 106, 84), LBLUE)
    stroke(p, ell(106, 106, 84), INK, 14)
    stroke(p, line([(70, 92), (92, 66)]), WHITE, 10)


def s_drag_move(p):
    pa = QPainterPath()
    pa.addPath(poly([(128, 10), (96, 50), (160, 50)]))
    pa.addPath(poly([(128, 246), (96, 206), (160, 206)]))
    pa.addPath(poly([(10, 128), (50, 96), (50, 160)]))
    pa.addPath(poly([(246, 128), (206, 96), (206, 160)]))
    pa.addPath(rect(112, 40, 32, 176))
    pa.addPath(rect(40, 112, 176, 32))
    fill(p, pa, BLUE)
    fill(p, ell(128, 128, 22), DBLUE)


# ============================================================ Status & Alerts
def s_check_badge(p):
    fill(p, ell(128, 128, 112), GREEN)
    stroke(p, line([(70, 132), (112, 174), (188, 86)]), WHITE, 26)


def s_green_check(p):
    stroke(p, line([(36, 134), (100, 198), (222, 58)]), GREEN, 34)


def s_red_x(p):
    stroke(p, line([(52, 52), (204, 204)]), RED, 34)
    stroke(p, line([(204, 52), (52, 204)]), RED, 34)


def s_warning(p):
    pa = QPainterPath()
    pa.moveTo(128, 18); pa.lineTo(246, 226); pa.lineTo(10, 226); pa.closeSubpath()
    outlined(p, pa, YELLOW, "#5d4037", 12)
    fill(p, rrect(116, 84, 24, 78, 10), INK)
    fill(p, ell(128, 192, 14), INK)


def s_info(p):
    fill(p, ell(128, 128, 112), BLUE)
    fill(p, ell(128, 70, 16), WHITE)
    fill(p, rrect(114, 104, 28, 92, 12), WHITE)


def s_question(p):
    fill(p, ell(128, 128, 112), PURPLE)
    pa = QPainterPath()
    pa.moveTo(92, 96)
    pa.cubicTo(92, 56, 164, 56, 164, 98)
    pa.cubicTo(164, 124, 128, 126, 128, 156)
    stroke(p, pa, WHITE, 22)
    fill(p, ell(128, 196, 15), WHITE)


def s_stop(p):
    pts = []
    for i in range(8):
        a = math.radians(22.5 + i * 45)
        pts.append((128 + 116 * math.cos(a), 128 + 116 * math.sin(a)))
    fill(p, poly(pts), RED)
    f = QFont("Sans Serif"); f.setPixelSize(58); f.setBold(True)
    p.setFont(f); p.setPen(_c(WHITE))
    p.drawText(QRectF(0, 0, 256, 256), Qt.AlignmentFlag.AlignCenter, "STOP")


def s_no_entry(p):
    fill(p, ell(128, 128, 112), RED)
    fill(p, rrect(48, 108, 160, 40, 10), WHITE)


def s_star(p):
    outlined(p, star(128, 132, 116, 50), YELLOW, ORANGE, 10)


def s_sparkle(p):
    fill(p, sparkle(112, 132, 100), YELLOW)
    fill(p, sparkle(206, 52, 36), ORANGE)
    fill(p, sparkle(210, 206, 26), ORANGE)


# ============================================================ Arrows & Flow
def s_bold_right(p):
    outlined(p, arrow_poly(18, 128, 240, 128, 64, 170), ORANGE, "#e65100", 8)


def s_curved_turn(p):
    pa = QPainterPath()
    pa.moveTo(40, 230)
    pa.lineTo(40, 140)
    pa.cubicTo(40, 90, 80, 70, 130, 70)
    pa.lineTo(160, 70)
    stroker_body = QPainterPath()
    # build thick L with arrow head using polygon approximation
    body = poly([(22, 236), (22, 140), (40, 92), (84, 52), (150, 52), (150, 20), (236, 80),
                 (150, 140), (150, 100), (100, 100), (78, 124), (70, 146), (70, 236)])
    outlined(p, body, GREEN, DGREEN, 8)


def s_refresh(p):
    fill(p, ring_arrow(128, 128, 82, 40, 200), BLUE)
    fill(p, ring_arrow(128, 128, 82, 220, 380), BLUE)


def s_download(p):
    fill(p, rrect(112, 20, 32, 110, 8), BLUE)
    fill(p, poly([(64, 110), (192, 110), (128, 182)]), BLUE)
    fill(p, rrect(36, 206, 184, 28, 10), DBLUE)


def s_upload(p):
    fill(p, poly([(64, 96), (192, 96), (128, 24)]), GREEN)
    fill(p, rrect(112, 80, 32, 110, 8), GREEN)
    fill(p, rrect(36, 206, 184, 28, 10), DGREEN)


def s_share(p):
    stroke(p, line([(70, 128), (186, 64)]), DGREY, 14)
    stroke(p, line([(70, 128), (186, 192)]), DGREY, 14)
    for cx, cy in ((64, 128), (192, 60), (192, 196)):
        fill(p, ell(cx, cy, 36), BLUE)
        stroke(p, ell(cx, cy, 36), DBLUE, 6)


def s_target(p):
    fill(p, ell(128, 128, 114), RED)
    fill(p, ell(128, 128, 84), WHITE)
    fill(p, ell(128, 128, 54), RED)
    fill(p, ell(128, 128, 24), WHITE)


# ============================================================ UI & Training
def s_click_here(p):
    fill(p, rrect(10, 50, 236, 110, 55), ORANGE)
    f = QFont("Sans Serif"); f.setPixelSize(44); f.setBold(True)
    p.setFont(f); p.setPen(_c(WHITE))
    p.drawText(QRectF(10, 50, 236, 110), Qt.AlignmentFlag.AlignCenter, "CLICK")
    fill(p, poly([(96, 150), (150, 150), (124, 196)]), ORANGE)
    pa = poly([(150, 176), (150, 246), (168, 228), (180, 252), (194, 246), (182, 222), (206, 220)])
    outlined(p, pa, WHITE, INK, 6)


def s_new_badge(p):
    fill(p, star(128, 128, 122, 98, 12, -90), RED)
    f = QFont("Sans Serif"); f.setPixelSize(56); f.setBold(True)
    p.setFont(f); p.setPen(_c(WHITE))
    p.drawText(QRectF(0, 0, 256, 256), Qt.AlignmentFlag.AlignCenter, "NEW")


def s_lightbulb(p):
    pa = QPainterPath()
    pa.addEllipse(QRectF(58, 18, 140, 140))
    pa = pa.united(poly([(84, 130), (172, 130), (160, 190), (96, 190)]))
    fill(p, pa, YELLOW)
    stroke(p, line([(128, 70), (112, 110), (144, 110), (128, 150)]), ORANGE, 8)
    fill(p, rrect(94, 192, 68, 18, 6), GREY)
    fill(p, rrect(100, 212, 56, 16, 6), GREY)
    fill(p, rrect(110, 228, 36, 14, 7), DGREY)


def s_keycap(p):
    fill(p, rrect(24, 36, 208, 200, 36), DGREY)
    fill(p, rrect(24, 22, 208, 196, 36), LGREY)
    stroke(p, rrect(24, 22, 208, 196, 36), GREY, 6)
    f = QFont("Sans Serif"); f.setPixelSize(84); f.setBold(True)
    p.setFont(f); p.setPen(_c(INK))
    p.drawText(QRectF(24, 22, 208, 196), Qt.AlignmentFlag.AlignCenter, "Ctrl")


def s_pin(p):
    fill(p, poly([(116, 140), (140, 140), (132, 244), (128, 250), (124, 244)]), DGREY)
    fill(p, rrect(70, 18, 116, 40, 10), RED)
    fill(p, poly([(84, 58), (172, 58), (184, 130), (200, 140), (200, 158), (56, 158), (56, 140), (72, 130)]), RED)
    fill(p, ell(108, 78, 12, 16), "#ff8a80")


def s_bookmark(p):
    pa = poly([(60, 14), (196, 14), (196, 242), (128, 184), (60, 242)])
    outlined(p, pa, BLUE, DBLUE, 8)


def s_flag(p):
    fill(p, rrect(40, 14, 18, 232, 8), DGREY)
    pa = QPainterPath()
    pa.moveTo(58, 26)
    pa.cubicTo(100, 4, 140, 50, 226, 26)
    pa.lineTo(226, 140)
    pa.cubicTo(140, 164, 100, 118, 58, 140)
    pa.closeSubpath()
    fill(p, pa, RED)


def _lock(p, open_: bool):
    pa = QPainterPath()
    if open_:
        pa.moveTo(84, 112); pa.lineTo(84, 80)
        pa.arcTo(QRectF(84, 24, 100, 100), 180, -180)
        pa.lineTo(184, 70)
    else:
        pa.moveTo(80, 112); pa.lineTo(80, 84)
        pa.arcTo(QRectF(80, 28, 96, 100), 180, -180)
        pa.lineTo(176, 112)
    stroke(p, pa, DGREY, 22)
    fill(p, rrect(40, 108, 176, 130, 22), YELLOW if not open_ else GREEN)
    fill(p, ell(128, 160, 16), INK)
    fill(p, poly([(120, 166), (136, 166), (142, 206), (114, 206)]), INK)


def s_lock(p):
    _lock(p, False)


def s_unlock(p):
    _lock(p, True)


def s_shield(p):
    pa = QPainterPath()
    pa.moveTo(128, 12)
    pa.lineTo(228, 48)
    pa.lineTo(228, 120)
    pa.cubicTo(228, 186, 184, 226, 128, 246)
    pa.cubicTo(72, 226, 28, 186, 28, 120)
    pa.lineTo(28, 48)
    pa.closeSubpath()
    outlined(p, pa, BLUE, DBLUE, 8)
    stroke(p, line([(76, 128), (114, 166), (182, 90)]), WHITE, 22)


# ============================================================ Tech & Devices
def s_laptop(p):
    fill(p, rrect(40, 34, 176, 130, 12), INK)
    fill(p, rect(54, 48, 148, 102), LBLUE)
    fill(p, poly([(16, 170), (240, 170), (252, 206), (4, 206)]), GREY)
    fill(p, rrect(104, 172, 48, 10, 5), DGREY)


def s_monitor(p):
    fill(p, rrect(18, 28, 220, 150, 12), INK)
    fill(p, rect(32, 42, 192, 122), LBLUE)
    fill(p, rrect(108, 178, 40, 36, 4), DGREY)
    fill(p, rrect(70, 210, 116, 22, 10), GREY)


def s_phone(p):
    fill(p, rrect(66, 10, 124, 236, 26), INK)
    fill(p, rrect(78, 36, 100, 180, 8), LBLUE)
    fill(p, ell(128, 230, 8), GREY)
    fill(p, rrect(110, 20, 36, 8, 4), DGREY)


def s_cloud(p):
    pa = ell(84, 150, 58)
    pa = pa.united(ell(128, 108, 66)).united(ell(180, 146, 54)).united(rrect(60, 150, 146, 58, 26))
    fill(p, pa.simplified(), "#4fc3f7")


def s_database(p):
    fill(p, rect(40, 60, 176, 140), BLUE)
    fill(p, ell(128, 200, 88, 32), DBLUE)
    fill(p, rect(40, 60, 176, 140), BLUE)
    p.setPen(QPen(_c(LBLUE), 6)); p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawArc(QRectF(40, 108, 176, 64), 180 * 16, 180 * 16)
    p.drawArc(QRectF(40, 156, 176, 64), 180 * 16, 180 * 16)
    fill(p, ell(128, 60, 88, 32), LBLUE)
    stroke(p, ell(128, 60, 88, 32), DBLUE, 6)


def s_server(p):
    for i, y in enumerate((26, 102, 178)):
        fill(p, rrect(30, y, 196, 60, 12), DGREY if i % 2 == 0 else GREY)
        fill(p, ell(62, y + 30, 10), "#76ff03")
        fill(p, rrect(92, y + 22, 110, 16, 6), LGREY)


def s_gear(p):
    pa = ell(128, 128, 84)
    for i in range(8):
        a = math.radians(i * 45)
        t = QPainterPath()
        t.addRoundedRect(QRectF(-20, -118, 40, 50), 8, 8)
        tr_pts = []
        for x, y in ((-20, -118), (20, -118), (20, -68), (-20, -68)):
            tr_pts.append((128 + x * math.cos(a) - y * math.sin(a), 128 + x * math.sin(a) + y * math.cos(a)))
        pa = pa.united(poly(tr_pts))
    pa = pa.subtracted(ell(128, 128, 36))
    fill(p, pa, DGREY)


def s_bug(p):
    for y in (90, 128, 166):
        stroke(p, line([(56, y - 14 if y == 90 else y), (20, y - 30 if y == 90 else (y + 30 if y == 166 else y))]), INK, 10)
        stroke(p, line([(200, y - 14 if y == 90 else y), (236, y - 30 if y == 90 else (y + 30 if y == 166 else y))]), INK, 10)
    stroke(p, line([(104, 50), (88, 24)]), INK, 8)
    stroke(p, line([(152, 50), (168, 24)]), INK, 8)
    fill(p, ell(128, 62, 34, 26), INK)
    fill(p, ell(128, 140, 70, 86), RED)
    stroke(p, line([(128, 60), (128, 224)]), INK, 8)
    for cx, cy in ((100, 110), (156, 110), (94, 160), (162, 160), (128, 190)):
        fill(p, ell(cx, cy, 12), INK)


def s_wifi(p):
    for r, col in ((120, BLUE), (84, BLUE), (48, BLUE)):
        pa = QPainterPath()
        pa.arcMoveTo(QRectF(128 - r, 190 - r, 2 * r, 2 * r), 40)
        pa.arcTo(QRectF(128 - r, 190 - r, 2 * r, 2 * r), 40, 100)
        stroke(p, pa, col, 22)
    fill(p, ell(128, 196, 18), BLUE)


def s_folder(p):
    fill(p, rrect(18, 44, 100, 40, 12), "#f9a825")
    fill(p, rrect(18, 64, 220, 160, 14), "#fbc02d")
    fill(p, rrect(18, 92, 220, 132, 14), YELLOW)


def s_document(p):
    pa = poly([(56, 14), (160, 14), (204, 58), (204, 242), (56, 242)])
    outlined(p, pa, WHITE, GREY, 8)
    fill(p, poly([(160, 14), (204, 58), (160, 58)]), LGREY)
    for i, y in enumerate((96, 126, 156, 186)):
        fill(p, rrect(80, y, 100 if i % 2 == 0 else 76, 12, 6), GREY)


def s_envelope(p):
    fill(p, rrect(16, 50, 224, 156, 14), BLUE)
    pa = QPainterPath(); pa.moveTo(20, 60); pa.lineTo(128, 146); pa.lineTo(236, 60)
    stroke(p, pa, WHITE, 10)
    pa = QPainterPath(); pa.moveTo(22, 200); pa.lineTo(100, 124); pa.moveTo(234, 200); pa.lineTo(156, 124)
    stroke(p, pa, LBLUE, 8)


# ============================================================ Business & Reactions
def _thumb(p, down: bool):
    p.save()
    if down:
        p.translate(256, 256); p.rotate(180)
    body = rrect(76, 100, 150, 110, 26)
    body = body.united(poly([(76, 112), (116, 100), (140, 30), (160, 20), (176, 34), (166, 100), (200, 100)]))
    body = body.united(rrect(30, 100, 44, 112, 12))
    fill(p, body.simplified(), "#ffcc80")
    stroke(p, body.simplified(), "#8d6e63", 8)
    stroke(p, line([(74, 108), (74, 206)]), "#8d6e63", 6)
    p.restore()


def s_thumbs_up(p):
    _thumb(p, False)


def s_thumbs_down(p):
    _thumb(p, True)


def s_heart(p):
    pa = QPainterPath()
    pa.moveTo(128, 228)
    pa.cubicTo(20, 150, 20, 40, 90, 40)
    pa.cubicTo(112, 40, 124, 56, 128, 72)
    pa.cubicTo(132, 56, 144, 40, 166, 40)
    pa.cubicTo(236, 40, 236, 150, 128, 228)
    fill(p, pa, PINK)


def s_trophy(p):
    stroke(p, ell(62, 80, 40, 36), "#f9a825", 12)
    stroke(p, ell(194, 80, 40, 36), "#f9a825", 12)
    pa = QPainterPath()
    pa.moveTo(62, 24); pa.lineTo(194, 24); pa.lineTo(188, 100)
    pa.cubicTo(184, 150, 150, 166, 128, 168)
    pa.cubicTo(106, 166, 72, 150, 68, 100)
    pa.closeSubpath()
    fill(p, pa, YELLOW)
    fill(p, rect(116, 164, 24, 40), "#f9a825")
    fill(p, rrect(76, 202, 104, 30, 8), ORANGE)
    fill(p, star(128, 86, 34, 15), ORANGE)


def s_calendar(p):
    fill(p, rrect(22, 40, 212, 196, 18), WHITE)
    stroke(p, rrect(22, 40, 212, 196, 18), GREY, 8)
    pa = QPainterPath(); pa.addRoundedRect(QRectF(22, 40, 212, 60), 18, 18)
    fill(p, pa, RED)
    fill(p, rect(22, 80, 212, 20), RED)
    for x in (76, 180):
        fill(p, rrect(x - 10, 16, 20, 50, 10), DGREY)
    f = QFont("Sans Serif"); f.setPixelSize(84); f.setBold(True)
    p.setFont(f); p.setPen(_c(INK))
    p.drawText(QRectF(22, 100, 212, 136), Qt.AlignmentFlag.AlignCenter, "15")


def s_clock(p):
    fill(p, ell(128, 128, 112), WHITE)
    stroke(p, ell(128, 128, 112), BLUE, 14)
    stroke(p, line([(128, 128), (128, 62)]), INK, 14)
    stroke(p, line([(128, 128), (176, 150)]), INK, 12)
    fill(p, ell(128, 128, 10), RED)


def s_chart_up(p):
    stroke(p, line([(24, 20), (24, 232), (240, 232)]), DGREY, 10)
    for x, h, col in ((52, 70, LBLUE), (112, 110, BLUE), (172, 160, DBLUE)):
        fill(p, rect(x, 226 - h, 44, h), col)
    stroke(p, line([(50, 150), (120, 110), (160, 126), (226, 50)]), ORANGE, 10)
    fill(p, poly([(236, 36), (200, 40), (228, 70)]), ORANGE)


def s_megaphone(p):
    fill(p, poly([(30, 100), (150, 40), (150, 216), (30, 156)]), RED)
    fill(p, rrect(16, 96, 30, 64, 8), DRED)
    fill(p, poly([(150, 40), (196, 20), (196, 236), (150, 216)]), "#ef5350")
    fill(p, poly([(64, 170), (100, 184), (110, 236), (76, 236)]), DGREY)
    for a in (-30, 0, 30):
        r = math.radians(a)
        stroke(p, line([(212, 128 + 30 * math.sin(r) * 0.3), (212 + 30 * math.cos(r), 128 + 60 * math.sin(r))]), ORANGE, 8)


def s_speech(p):
    pa = rrect(16, 30, 224, 150, 36)
    pa = pa.united(poly([(64, 170), (110, 170), (60, 236)]))
    fill(p, pa.simplified(), BLUE)
    for x in (80, 128, 176):
        fill(p, ell(x, 105, 14), WHITE)


def s_user(p):
    fill(p, ell(128, 128, 114), LGREY)
    p.save()
    clip = ell(128, 128, 114)
    p.setClipPath(clip)
    fill(p, ell(128, 100, 44), DGREY)
    fill(p, ell(128, 236, 84, 76), DGREY)
    p.restore()
    stroke(p, ell(128, 128, 114), GREY, 8)


STAMPS: list[tuple[str, str, str, object]] = [
    # (id, name, category, draw)
    ("mouse_cursor", "Mouse Cursor", CATEGORIES[0], s_mouse_cursor),
    ("pointer_hand", "Pointer Hand", CATEGORIES[0], s_pointer_hand),
    ("click_burst", "Click Burst", CATEGORIES[0], s_click_burst),
    ("crosshair", "Crosshair", CATEGORIES[0], s_crosshair),
    ("magnifier", "Magnifying Glass", CATEGORIES[0], s_magnifier),
    ("drag_move", "Drag Move", CATEGORIES[0], s_drag_move),

    ("check_badge", "Checkmark Badge", CATEGORIES[1], s_check_badge),
    ("green_check", "Green Check", CATEGORIES[1], s_green_check),
    ("red_x", "Red X", CATEGORIES[1], s_red_x),
    ("warning", "Warning Triangle", CATEGORIES[1], s_warning),
    ("info", "Info Circle", CATEGORIES[1], s_info),
    ("question", "Question Badge", CATEGORIES[1], s_question),
    ("stop", "Stop Sign", CATEGORIES[1], s_stop),
    ("no_entry", "No Entry", CATEGORIES[1], s_no_entry),
    ("star", "Star", CATEGORIES[1], s_star),
    ("sparkle", "Sparkle", CATEGORIES[1], s_sparkle),

    ("bold_right", "Bold Right Arrow", CATEGORIES[2], s_bold_right),
    ("curved_turn", "Curved Turn Arrow", CATEGORIES[2], s_curved_turn),
    ("refresh", "Refresh / Loop", CATEGORIES[2], s_refresh),
    ("download", "Download", CATEGORIES[2], s_download),
    ("upload", "Upload", CATEGORIES[2], s_upload),
    ("share", "Share", CATEGORIES[2], s_share),
    ("target", "Target / Bullseye", CATEGORIES[2], s_target),

    ("click_here", "Click Here Pill", CATEGORIES[3], s_click_here),
    ("new_badge", "New Badge", CATEGORIES[3], s_new_badge),
    ("lightbulb", "Tip Lightbulb", CATEGORIES[3], s_lightbulb),
    ("keycap", "Keycap / Shortcut", CATEGORIES[3], s_keycap),
    ("pin", "Pin / Pushpin", CATEGORIES[3], s_pin),
    ("bookmark", "Bookmark", CATEGORIES[3], s_bookmark),
    ("flag", "Flag", CATEGORIES[3], s_flag),
    ("lock", "Lock", CATEGORIES[3], s_lock),
    ("unlock", "Unlock", CATEGORIES[3], s_unlock),
    ("shield", "Shield Check", CATEGORIES[3], s_shield),

    ("laptop", "Laptop", CATEGORIES[4], s_laptop),
    ("monitor", "Monitor", CATEGORIES[4], s_monitor),
    ("phone", "Smartphone", CATEGORIES[4], s_phone),
    ("cloud", "Cloud", CATEGORIES[4], s_cloud),
    ("database", "Database", CATEGORIES[4], s_database),
    ("server", "Server", CATEGORIES[4], s_server),
    ("gear", "Gear / Settings", CATEGORIES[4], s_gear),
    ("bug", "Bug", CATEGORIES[4], s_bug),
    ("wifi", "Wi-Fi", CATEGORIES[4], s_wifi),
    ("folder", "Folder", CATEGORIES[4], s_folder),
    ("document", "Document", CATEGORIES[4], s_document),
    ("envelope", "Envelope / Mail", CATEGORIES[4], s_envelope),

    ("thumbs_up", "Thumbs Up", CATEGORIES[5], s_thumbs_up),
    ("thumbs_down", "Thumbs Down", CATEGORIES[5], s_thumbs_down),
    ("heart", "Heart", CATEGORIES[5], s_heart),
    ("trophy", "Trophy", CATEGORIES[5], s_trophy),
    ("calendar", "Calendar", CATEGORIES[5], s_calendar),
    ("clock", "Clock", CATEGORIES[5], s_clock),
    ("chart_up", "Chart Up", CATEGORIES[5], s_chart_up),
    ("megaphone", "Megaphone", CATEGORIES[5], s_megaphone),
    ("speech", "Speech Bubble", CATEGORIES[5], s_speech),
    ("user", "User / Person", CATEGORIES[5], s_user),
]

_BY_ID = {s[0]: s for s in STAMPS}
POPULAR = ("check_badge", "warning", "pointer_hand", "lightbulb", "mouse_cursor", "red_x",
           "bold_right", "star", "info", "click_here")


def stamp_ids() -> list[str]:
    return [s[0] for s in STAMPS]


def stamp_name(stamp_id: str) -> str:
    return _BY_ID[stamp_id][1]


def stamp_category(stamp_id: str) -> str:
    return _BY_ID[stamp_id][2]


def stamps_in(category: str) -> list[str]:
    return [s[0] for s in STAMPS if s[2] == category]


def search_stamps(query: str, category: str | None = None) -> list[str]:
    q = (query or "").strip().lower()
    out = []
    for sid, name, cat, _ in STAMPS:
        if category and category != "All" and cat != category:
            continue
        if q and q not in name.lower() and q not in cat.lower() and q not in sid:
            continue
        out.append(sid)
    return out


@lru_cache(maxsize=256)
def _render_cached(stamp_id: str, size: int) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.scale(size / SIZE, size / SIZE)
    _BY_ID[stamp_id][3](p)
    p.end()
    return img.convertToFormat(QImage.Format.Format_ARGB32)


def render_stamp(stamp_id: str, size: int = SIZE) -> QImage:
    """Render a built-in stamp to a transparent ARGB image (copy)."""
    if stamp_id not in _BY_ID:
        raise KeyError(stamp_id)
    return QImage(_render_cached(stamp_id, int(size)))


# ------------------------------------------------------------------ recoloring
def tint_image(src: QImage, color) -> QImage:
    """Recolor *src* with *color* while preserving the exact alpha channel.

    Luminance-preserving tint: the tint colour is modulated by each pixel's
    brightness, so multi-colour artwork keeps its shading and outlines, while
    flat monochrome icons become a clean solid colour. Fully transparent
    pixels stay fully transparent.
    """
    col = _c(color)
    img = src.convertToFormat(QImage.Format.Format_ARGB32)
    w, h = img.width(), img.height()
    tr, tg, tb = col.red(), col.green(), col.blue()
    # sample average luminance of visible pixels to normalise shading
    ptr = img.bits()
    ptr.setsize(img.sizeInBytes())
    buf = bytearray(ptr.asstring() if hasattr(ptr, "asstring") else bytes(ptr))
    stride = img.bytesPerLine()
    total = 0.0
    count = 0
    for y in range(h):
        row = y * stride
        for x in range(w):
            i = row + x * 4
            a = buf[i + 3]
            if a > 24:
                b_, g_, r_ = buf[i], buf[i + 1], buf[i + 2]
                # unpremultiply-safe: ARGB32 is not premultiplied
                total += (0.299 * r_ + 0.587 * g_ + 0.114 * b_)
                count += 1
    avg = (total / count) if count else 128.0
    avg = max(40.0, min(215.0, avg))
    for y in range(h):
        row = y * stride
        for x in range(w):
            i = row + x * 4
            a = buf[i + 3]
            if a == 0:
                continue
            b_, g_, r_ = buf[i], buf[i + 1], buf[i + 2]
            lum = 0.299 * r_ + 0.587 * g_ + 0.114 * b_
            f = lum / avg
            if f <= 1.0:
                nr, ng, nb = tr * f, tg * f, tb * f
            else:
                k = min(1.0, (f - 1.0) * 0.9)
                nr, ng, nb = tr + (255 - tr) * k, tg + (255 - tg) * k, tb + (255 - tb) * k
            buf[i] = int(max(0, min(255, round(nb))))
            buf[i + 1] = int(max(0, min(255, round(ng))))
            buf[i + 2] = int(max(0, min(255, round(nr))))
    out = QImage(bytes(buf), w, h, stride, QImage.Format.Format_ARGB32).copy()
    return out
