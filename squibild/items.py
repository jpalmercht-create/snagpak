"""Editable, non-destructive annotation items for the editor canvas.

Each annotation is a QGraphicsItem that can be selected, hovered, moved,
resized via handles, styled via the floating hover box, and serialised to/from
a plain dict (stored as JSON in the library).
"""
from __future__ import annotations

import base64
import bisect
import math
import random
import uuid

from .qt import QBuffer, QByteArray, QIODevice, QLineF, QPointF, QRect, QRectF, Qt
from .qt import (QBrush, QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QTransform,
                         QPainterPathStroker, QPen, QPolygonF, QTextOption)
from .qt import QGraphicsItem

from . import effects

HANDLE_PX = 9.0
_C = Qt.CursorShape
HANDLE_CURSORS = {
    "tl": _C.SizeFDiagCursor, "br": _C.SizeFDiagCursor,
    "tr": _C.SizeBDiagCursor, "bl": _C.SizeBDiagCursor,
    "t": _C.SizeVerCursor, "b": _C.SizeVerCursor,
    "l": _C.SizeHorCursor, "r": _C.SizeHorCursor,
    "p1": _C.CrossCursor, "p2": _C.CrossCursor,
    "c1": _C.OpenHandCursor, "c2": _C.OpenHandCursor,
    "tp1": _C.CrossCursor, "tp2": _C.CrossCursor,
    "tail": _C.OpenHandCursor,
}
SELECTION_BLUE = QColor("#1a73e8")
CURVE_HANDLE_ORANGE = QColor("#f57c00")

ARROW_CAPS = ("none", "open", "filled", "stealth", "circle", "diamond", "square")
LINE_STYLES = ("solid", "dashed", "dotted")
SHAPE_KINDS = ("rect", "rounded_rect", "ellipse", "callout", "diamond", "triangle")
CALLOUT_STYLES = ("rounded", "rect", "circle", "oval")
STEP_SHAPES = ("circle", "rounded_square", "square", "diamond", "hexagon")
BLUR_MODES = ("gaussian", "pixelate", "box")
DRAW_TEXTURES = ("smooth", "chalk", "spray_fine", "spray_heavy")


def rect_handle_points(r: QRectF) -> dict[str, QPointF]:
    c = r.center()
    return {
        "tl": r.topLeft(), "t": QPointF(c.x(), r.top()), "tr": r.topRight(),
        "r": QPointF(r.right(), c.y()), "br": r.bottomRight(),
        "b": QPointF(c.x(), r.bottom()), "bl": r.bottomLeft(), "l": QPointF(r.left(), c.y()),
    }


def move_rect_handle(r: QRectF, key: str, p: QPointF, min_size: float = 4.0) -> QRectF:
    r = QRectF(r)
    if key in ("l", "tl", "bl"):
        r.setLeft(min(p.x(), r.right() - min_size))
    if key in ("r", "tr", "br"):
        r.setRight(max(p.x(), r.left() + min_size))
    if key in ("t", "tl", "tr"):
        r.setTop(min(p.y(), r.bottom() - min_size))
    if key in ("b", "bl", "br"):
        r.setBottom(max(p.y(), r.top() + min_size))
    return r


def color_to_str(c: QColor) -> str:
    return QColor(c).name(QColor.NameFormat.HexArgb)


def view_scale(item: QGraphicsItem) -> float:
    sc = item.scene()
    if sc is None or not sc.views():
        return 1.0
    return max(0.05, sc.views()[0].transform().m11())


def snap45(v: QPointF) -> QPointF:
    ang = math.atan2(v.y(), v.x())
    step = math.pi / 4
    ang = round(ang / step) * step
    length = math.hypot(v.x(), v.y())
    return QPointF(math.cos(ang) * length, math.sin(ang) * length)


def qt_line_style(name: str) -> Qt.PenStyle:
    return {
        "solid": Qt.PenStyle.SolidLine,
        "dashed": Qt.PenStyle.DashLine,
        "dotted": Qt.PenStyle.DotLine,
    }.get(name, Qt.PenStyle.SolidLine)


def apply_item_effects_to_image(img: QImage, effect_list: list[dict]) -> QImage:
    out = img
    for spec in effect_list:
        name = spec.get("name")
        if name not in effects.EFFECTS:
            continue
        kw = {k: v for k, v in spec.items() if k != "name"}
        if "color" in kw and isinstance(kw["color"], str):
            kw["color"] = QColor(kw["color"])
        out, _shift = effects.EFFECTS[name](out, **kw)
    return out


# ------------------------------------------------------------------ Freehand painting helper
def _sample_polyline(pts: list[QPointF], step: float) -> list[QPointF]:
    if not pts:
        return []
    if len(pts) == 1:
        return [pts[0]]
    out = [pts[0]]
    step = max(1.5, step)
    for i in range(1, len(pts)):
        a, b = pts[i - 1], pts[i]
        dist = math.hypot(b.x() - a.x(), b.y() - a.y())
        n = max(1, int(dist / step))
        for k in range(1, n + 1):
            t = k / n
            out.append(QPointF(a.x() + (b.x() - a.x()) * t, a.y() + (b.y() - a.y()) * t))
    return out


def paint_freehand_stroke(p: QPainter, pts: list[QPointF], color: QColor, width: float,
                          texture: str = "smooth", seed: int = 1337) -> None:
    """Paint a freehand stroke (Smooth, Chalk/Pencil, Spray Paint Fine or Heavy)."""
    if not pts:
        return
    c = QColor(color)
    w = max(1.0, float(width))
    if texture == "smooth" or texture not in DRAW_TEXTURES:
        pen = QPen(c, w)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if len(pts) == 1:
            p.setBrush(c)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(pts[0], w / 2.0, w / 2.0)
            return
        path = QPainterPath(pts[0])
        for i in range(1, len(pts) - 1):
            mid = (pts[i] + pts[i + 1]) * 0.5
            path.quadTo(pts[i], mid)
        path.lineTo(pts[-1])
        p.drawPath(path)
        return

    rnd = random.Random(seed)
    p.setPen(Qt.PenStyle.NoPen)
    if texture == "chalk":
        samples = _sample_polyline(pts, max(1.5, w * 0.25))
        grains = max(6, int(w * 1.4))
        rad = w * 0.55
        for pt in samples:
            for _ in range(grains):
                ang = rnd.uniform(0, 2 * math.pi)
                dist = rad * math.sqrt(rnd.random())
                gx = pt.x() + math.cos(ang) * dist
                gy = pt.y() + math.sin(ang) * dist
                gc = QColor(c)
                gc.setAlpha(int(c.alpha() * rnd.uniform(0.28, 0.78)))
                p.setBrush(gc)
                gs = rnd.uniform(0.8, max(1.4, w * 0.22))
                p.drawEllipse(QPointF(gx, gy), gs, gs)
        return

    # Spray Paint (Fine or Heavy)
    heavy = (texture == "spray_heavy")
    radius = max(8.0, w * (2.2 if heavy else 1.5))
    dots_per_step = max(14, int(w * (3.2 if heavy else 1.8)))
    step = max(2.5, w * (0.45 if heavy else 0.35))
    samples = _sample_polyline(pts, step)
    for pt in samples:
        for _ in range(dots_per_step):
            ang = rnd.uniform(0, 2 * math.pi)
            # Bias slightly toward center like real aerosol spray
            dist = radius * (rnd.random() ** 0.75)
            dx = pt.x() + math.cos(ang) * dist
            dy = pt.y() + math.sin(ang) * dist
            dc = QColor(c)
            falloff = max(0.2, 1.0 - (dist / radius) * 0.65)
            dc.setAlpha(int(c.alpha() * falloff * rnd.uniform(0.45, 0.95)))
            p.setBrush(dc)
            dr = rnd.uniform(0.8, 2.4) if heavy else rnd.uniform(0.5, 1.35)
            p.drawEllipse(QPointF(dx, dy), dr, dr)


class AnnotationItem(QGraphicsItem):
    """Base class for all editable annotations."""

    kind = "annotation"
    label = "Annotation"
    show_outline = True
    has_text = False
    is_shape = False

    def __init__(self):
        super().__init__()
        self.uid = uuid.uuid4().hex
        self.stroke = QColor("#E53935")
        self.fill = QColor(0, 0, 0, 0)
        self.text_color = QColor("#202124")
        self.pen_width = 4.0
        self.font_size = 18
        self.font_family = "Sans Serif"
        self.text = ""
        self.shadow = False
        self.opacity_value = 1.0
        self.item_effects: list[dict] = []
        self.group_id: str | None = None
        self.setFlags(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable
                      | QGraphicsItem.GraphicsItemFlag.ItemIsMovable
                      | QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)
        self.setAcceptHoverEvents(True)
        self._active_handle: str | None = None
        self._hovered_handle: str | None = None

    # ---- geometry API (overridden) -------------------------------------
    def geometry(self) -> dict:
        raise NotImplementedError

    def set_geometry(self, d: dict) -> None:
        raise NotImplementedError

    def content_rect(self) -> QRectF:
        raise NotImplementedError

    def handles(self) -> dict[str, QPointF]:
        return {}

    def move_handle(self, key: str, p: QPointF, shift: bool = False) -> None:
        pass

    def set_drag_geometry(self, a: QPointF, b: QPointF, shift: bool = False) -> None:
        raise NotImplementedError

    def paint_content(self, p: QPainter) -> None:
        raise NotImplementedError

    def content_shape(self) -> QPainterPath:
        path = QPainterPath()
        m = self.pen_width / 2 + 4
        path.addRect(self.content_rect().adjusted(-m, -m, m, m))
        return path

    def extra_margin(self) -> float:
        m = 10.0 if self.shadow else 0.0
        if self.item_effects:
            m += 32.0
        return m

    # ---- serialisation --------------------------------------------------
    def to_dict(self) -> dict:
        d = {
            "uid": self.uid, "kind": self.kind,
            "x": float(self.pos().x()), "y": float(self.pos().y()), "z": float(self.zValue()),
            "stroke": color_to_str(self.stroke), "fill": color_to_str(self.fill),
            "text_color": color_to_str(self.text_color),
            "width": float(self.pen_width), "font_size": int(self.font_size),
            "font_family": self.font_family, "text": self.text,
            "shadow": bool(self.shadow), "opacity": float(self.opacity_value),
            "item_effects": [dict(e) for e in self.item_effects],
        }
        if self.group_id:
            d["group_id"] = self.group_id
        d.update(self.geometry())
        return d

    def apply_dict(self, d: dict) -> None:
        self.prepareGeometryChange()
        self.uid = d.get("uid", self.uid)
        self.setPos(float(d.get("x", 0.0)), float(d.get("y", 0.0)))
        self.setZValue(float(d.get("z", 0.0)))
        if "stroke" in d:
            self.stroke = QColor(d["stroke"])
        if "fill" in d:
            self.fill = QColor(d["fill"])
        if "text_color" in d:
            self.text_color = QColor(d["text_color"])
        if "width" in d:
            self.pen_width = float(d["width"])
        if "font_size" in d:
            self.font_size = int(d["font_size"])
        if "font_family" in d:
            self.font_family = d["font_family"]
        if "text" in d:
            self.text = d["text"]
        if "shadow" in d:
            self.shadow = bool(d["shadow"])
        if "opacity" in d:
            self.opacity_value = max(0.0, min(1.0, float(d["opacity"])))
        if "item_effects" in d:
            self.item_effects = [dict(e) for e in d["item_effects"]]
        self.group_id = d.get("group_id") or None
        self.set_geometry(d)
        self.update()

    # ---- painting -------------------------------------------------------
    def _hsize(self) -> float:
        return HANDLE_PX / view_scale(self)

    def _exporting(self) -> bool:
        sc = self.scene()
        return bool(sc is not None and getattr(sc, "exporting", False))

    def boundingRect(self) -> QRectF:
        m = self.pen_width / 2 + self._hsize() + 4 + self.extra_margin()
        return self.content_rect().normalized().adjusted(-m, -m, m, m)

    def shape(self) -> QPainterPath:
        path = self.content_shape()
        # v3.4: union semantics, so selection handles that overlap the content are
        # still hittable (odd-even fill would punch them out where they overlap).
        path.setFillRule(Qt.FillRule.WindingFill)
        if self.isSelected():
            hs = self._hsize() * 1.8
            for pt in self.handles().values():
                path.addRect(QRectF(pt.x() - hs / 2, pt.y() - hs / 2, hs, hs))
        return path

    def _render_to_image(self) -> tuple[QImage, QRectF]:
        m = self.pen_width / 2 + (14.0 if self.shadow else 4.0) + 4.0 + self.extra_margin()
        r = self.content_rect().normalized().adjusted(-m, -m, m, m)
        w = max(2, int(math.ceil(r.width())))
        h = max(2, int(math.ceil(r.height())))
        img = effects.new_image(w, h)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.translate(-r.left(), -r.top())
        self._paint_with_optional_shadow(p)
        p.end()
        return img, r

    def _paint_with_optional_shadow(self, p: QPainter) -> None:
        if self.shadow and self.kind not in ("blur", "highlight"):
            m = self.pen_width / 2 + 12.0 + (self.pen_width * 2.5 if self.kind == "freehand" else 0.0)
            r = self.content_rect().normalized().adjusted(-m, -m, m, m)
            w, h = max(2, int(math.ceil(r.width()))), max(2, int(math.ceil(r.height())))
            buf = effects.new_image(w, h)
            bp = QPainter(buf)
            bp.setRenderHint(QPainter.RenderHint.Antialiasing)
            bp.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            bp.translate(-r.left(), -r.top())
            self.paint_content(bp)
            bp.end()
            sh = effects._silhouette(buf, QColor(0, 0, 0, 115))
            sh = effects.gaussian_blur(sh, 5)
            p.drawImage(QPointF(r.left() + 4, r.top() + 5), sh)
            p.drawImage(r.topLeft(), buf)
        else:
            self.paint_content(p)

    def paint(self, painter: QPainter, option=None, widget=None) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        if self.opacity_value < 0.999 and self.kind != "highlight":
            painter.setOpacity(painter.opacity() * self.opacity_value)
        if self.item_effects:
            raw, r = self._render_to_image()
            processed = apply_item_effects_to_image(raw, self.item_effects)
            cx, cy = r.center().x(), r.center().y()
            target = QRectF(cx - processed.width() / 2.0, cy - processed.height() / 2.0,
                            processed.width(), processed.height())
            painter.drawImage(target, processed)
        else:
            self._paint_with_optional_shadow(painter)
        painter.restore()
        if self.isSelected() and not self._exporting():
            self.paint_selection(painter)

    def paint_selection(self, p: QPainter) -> None:
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        hs = self._hsize()
        if self.show_outline:
            pen = QPen(SELECTION_BLUE, 0, Qt.PenStyle.DashLine)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(self.content_rect().normalized())
        p.setPen(QPen(SELECTION_BLUE, 0))
        p.setBrush(QColor("white"))
        for key, pt in self.handles().items():
            is_hot = (key == self._hovered_handle or key == self._active_handle)
            if key in ("c1", "c2", "tp1", "tp2", "tail"):
                p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                r = hs * (0.85 if is_hot else 0.65)
                if is_hot:
                    p.setPen(QPen(QColor("white"), 0))
                    p.setBrush(CURVE_HANDLE_ORANGE)
                    p.drawEllipse(QRectF(pt.x() - r, pt.y() - r, r * 2, r * 2))
                    p.setPen(QPen(CURVE_HANDLE_ORANGE, 0))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawEllipse(QRectF(pt.x() - r * 1.25, pt.y() - r * 1.25, r * 2.5, r * 2.5))
                else:
                    p.setPen(QPen(CURVE_HANDLE_ORANGE, 0))
                    p.setBrush(QColor("#fff3e0"))
                    p.drawEllipse(QRectF(pt.x() - r, pt.y() - r, r * 2, r * 2))
                p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
                p.setPen(QPen(SELECTION_BLUE, 0))
                p.setBrush(QColor("white"))
            else:
                if is_hot:
                    h2 = hs * 1.35
                    p.setPen(QPen(QColor("white"), 0))
                    p.setBrush(SELECTION_BLUE)
                    p.drawRect(QRectF(pt.x() - h2 / 2, pt.y() - h2 / 2, h2, h2))
                    p.setPen(QPen(SELECTION_BLUE, 0))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    h3 = h2 + hs * 0.35
                    p.drawRect(QRectF(pt.x() - h3 / 2, pt.y() - h3 / 2, h3, h3))
                    p.setBrush(QColor("white"))
                else:
                    p.drawRect(QRectF(pt.x() - hs / 2, pt.y() - hs / 2, hs, hs))
        p.restore()

    # ---- interaction ----------------------------------------------------
    def handle_at(self, pos: QPointF) -> str | None:
        if not self.isSelected():
            return None
        hs = self._hsize() * 1.9
        handles = self.handles()
        priority = ("c1", "c2", "tp1", "tp2", "tail")
        ordered = [(k, handles[k]) for k in priority if k in handles] + [
            (k, v) for k, v in handles.items() if k not in priority
        ]
        for key, pt in ordered:
            if abs(pos.x() - pt.x()) <= hs / 2 and abs(pos.y() - pt.y()) <= hs / 2:
                return key
        return None

    def mousePressEvent(self, e):
        key = self.handle_at(e.pos())
        if key and e.button() == Qt.MouseButton.LeftButton:
            self._active_handle = key
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._active_handle:
            self.prepareGeometryChange()
            self.move_handle(self._active_handle, e.pos(),
                             bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier))
            self.update()
            sc = self.scene()
            if sc is not None and hasattr(sc, "on_item_handle_moved"):
                sc.on_item_handle_moved(self)
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._active_handle:
            self._active_handle = None
            e.accept()
            return
        super().mouseReleaseEvent(e)

    def hoverEnterEvent(self, e):
        key = self.handle_at(e.pos())
        if key != self._hovered_handle:
            self._hovered_handle = key
            self.update()
        self.setCursor(HANDLE_CURSORS[key] if key else _C.SizeAllCursor)
        sc = self.scene()
        if sc is not None and hasattr(sc, "on_item_hover_enter"):
            sc.on_item_hover_enter(self)
        super().hoverEnterEvent(e)

    def hoverLeaveEvent(self, e):
        if self._hovered_handle is not None:
            self._hovered_handle = None
            self.update()
        sc = self.scene()
        if sc is not None and hasattr(sc, "on_item_hover_leave"):
            sc.on_item_hover_leave(self)
        super().hoverLeaveEvent(e)

    def hoverMoveEvent(self, e):
        key = self.handle_at(e.pos())
        if key != self._hovered_handle:
            self._hovered_handle = key
            self.update()
        self.setCursor(HANDLE_CURSORS[key] if key else _C.SizeAllCursor)
        super().hoverMoveEvent(e)

    def make_font(self) -> QFont:
        f = QFont(self.font_family)
        f.setPixelSize(max(6, int(self.font_size)))
        return f


# ------------------------------------------------------------------ Freehand (Float Draw)
class FreehandItem(AnnotationItem):
    """Movable, editable freehand drawing stroke (Float Draw)."""

    kind = "freehand"
    label = "Drawing"

    def __init__(self, points: list[QPointF] | None = None):
        super().__init__()
        self.points: list[QPointF] = list(points) if points else [QPointF(0, 0), QPointF(60, 20)]
        self.texture = "smooth"
        self.seed = random.randint(1, 10_000_000)
        self.pen_width = 6.0

    def geometry(self):
        return {
            "points": [[pt.x(), pt.y()] for pt in self.points],
            "texture": self.texture,
            "seed": int(self.seed),
        }

    def set_geometry(self, d):
        if "points" in d:
            self.points = [QPointF(float(p[0]), float(p[1])) for p in d["points"]]
        if "texture" in d and d["texture"] in DRAW_TEXTURES:
            self.texture = d["texture"]
        if "seed" in d:
            self.seed = int(d["seed"])

    def content_rect(self) -> QRectF:
        if not self.points:
            return QRectF(0, 0, 10, 10)
        xs = [pt.x() for pt in self.points]
        ys = [pt.y() for pt in self.points]
        r = QRectF(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
        if r.width() < 6:
            r.adjust(-3, 0, 3, 0)
        if r.height() < 6:
            r.adjust(0, -3, 0, 3)
        return r

    def extra_margin(self) -> float:
        m = super().extra_margin()
        if self.texture in ("spray_fine", "spray_heavy"):
            m += max(12.0, self.pen_width * 2.5)
        elif self.texture == "chalk":
            m += self.pen_width
        return m

    def handles(self):
        return rect_handle_points(self.content_rect())

    def move_handle(self, key, p, shift=False):
        old = self.content_rect().normalized()
        new = move_rect_handle(old, key, p, min_size=8.0).normalized()
        # Degenerate strokes (perfectly straight horizontal / vertical lines, dots)
        # have no extent on one axis; keep that axis unscaled and re-centre it.
        sx = new.width() / old.width() if old.width() > 1e-6 else 1.0
        sy = new.height() / old.height() if old.height() > 1e-6 else 1.0
        ocx, ocy = old.center().x(), old.center().y()
        ncx, ncy = new.center().x(), new.center().y()
        self.points = [
            QPointF(ncx + (pt.x() - ocx) * sx if old.width() <= 1e-6
                    else new.left() + (pt.x() - old.left()) * sx,
                    ncy + (pt.y() - ocy) * sy if old.height() <= 1e-6
                    else new.top() + (pt.y() - old.top()) * sy)
            for pt in self.points
        ]

    def set_drag_geometry(self, a, b, shift=False):
        self.points = [QPointF(a), QPointF(b)]

    def content_shape(self):
        if not self.points:
            return super().content_shape()
        path = QPainterPath(self.points[0])
        for pt in self.points[1:]:
            path.lineTo(pt)
        stroker = QPainterPathStroker()
        pad = self.pen_width * 2.0 if self.texture in ("spray_fine", "spray_heavy") else self.pen_width
        stroker.setWidth(max(14.0, pad + 8.0))
        stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
        stroked = stroker.createStroke(path)
        # The whole bounding box (the selection box) is grabbable, so the drawing can
        # be hovered / clicked / dragged from anywhere inside its box, not only on the ink.
        stroked.setFillRule(Qt.FillRule.WindingFill)
        stroked.addRect(self.content_rect().normalized())
        return stroked

    def paint_content(self, p):
        paint_freehand_stroke(p, self.points, self.stroke, self.pen_width, self.texture, self.seed)


# ------------------------------------------------------------------ Shapes
class RectItem(AnnotationItem):
    kind = "rect"
    label = "Rectangle"
    is_shape = True
    has_text = True
    PAD = 8

    def __init__(self, rect: QRectF | None = None):
        super().__init__()
        self.rect = QRectF(rect) if rect is not None else QRectF(0, 0, 120, 80)
        self.bold = False
        self.line_style = "solid"     # solid | dashed | dotted (v3.2)

    def geometry(self):
        r = self.rect
        return {"rect": [r.x(), r.y(), r.width(), r.height()], "bold": bool(self.bold),
                "line_style": self.line_style}

    def set_geometry(self, d):
        if "rect" in d:
            self.rect = QRectF(*[float(v) for v in d["rect"]])
        if "bold" in d:
            self.bold = bool(d["bold"])
        if d.get("line_style") in LINE_STYLES:
            self.line_style = d["line_style"]

    def content_rect(self):
        return QRectF(self.rect)

    def handles(self):
        return rect_handle_points(self.rect)

    def move_handle(self, key, p, shift=False):
        self.rect = move_rect_handle(self.rect, key, p)

    def set_drag_geometry(self, a, b, shift=False):
        if shift:
            side = max(abs(b.x() - a.x()), abs(b.y() - a.y()))
            b = QPointF(a.x() + math.copysign(side, b.x() - a.x() or 1),
                        a.y() + math.copysign(side, b.y() - a.y() or 1))
        self.rect = QRectF(a, b).normalized()

    def _pen(self):
        pen = QPen(self.stroke, self.pen_width, qt_line_style(self.line_style))
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        if self.line_style == "dotted":
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        return pen

    def make_font(self) -> QFont:
        f = super().make_font()
        f.setBold(self.bold)
        f.setItalic(bool(getattr(self, "italic", False)))
        f.setUnderline(bool(getattr(self, "underline", False)))
        return f

    def _paint_shape_text(self, p: QPainter):
        if not self.text:
            return
        p.setPen(QPen(self.text_color))
        p.setFont(self.make_font())
        opt = QTextOption(Qt.AlignmentFlag.AlignCenter)
        opt.setWrapMode(QTextOption.WrapMode.WordWrap)
        p.drawText(self.rect.adjusted(self.PAD, self.PAD, -self.PAD, -self.PAD), self.text, opt)

    def paint_content(self, p):
        p.setPen(self._pen() if self.pen_width > 0 else Qt.PenStyle.NoPen)
        p.setBrush(QBrush(self.fill))
        p.drawRect(self.rect)
        self._paint_shape_text(p)


class RoundedRectItem(RectItem):
    kind = "rounded_rect"
    label = "Rounded Rectangle"

    def paint_content(self, p):
        p.setPen(self._pen() if self.pen_width > 0 else Qt.PenStyle.NoPen)
        p.setBrush(QBrush(self.fill))
        rad = min(18.0, self.rect.width() / 4.0, self.rect.height() / 4.0)
        p.drawRoundedRect(self.rect, rad, rad)
        self._paint_shape_text(p)


class EllipseItem(RectItem):
    kind = "ellipse"
    label = "Ellipse"

    def content_shape(self):
        path = QPainterPath()
        m = self.pen_width / 2 + 4
        path.addEllipse(self.rect.adjusted(-m, -m, m, m))
        return path

    def paint_content(self, p):
        p.setPen(self._pen() if self.pen_width > 0 else Qt.PenStyle.NoPen)
        p.setBrush(QBrush(self.fill))
        p.drawEllipse(self.rect)
        self._paint_shape_text(p)


class DiamondItem(RectItem):
    kind = "diamond"
    label = "Diamond"

    def _poly(self) -> QPolygonF:
        r = self.rect
        c = r.center()
        return QPolygonF([
            QPointF(c.x(), r.top()), QPointF(r.right(), c.y()),
            QPointF(c.x(), r.bottom()), QPointF(r.left(), c.y()),
        ])

    def content_shape(self):
        path = QPainterPath()
        path.addPolygon(self._poly())
        path.closeSubpath()
        stroker = QPainterPathStroker()
        stroker.setWidth(self.pen_width + 6)
        return path.united(stroker.createStroke(path))

    def paint_content(self, p):
        p.setPen(self._pen() if self.pen_width > 0 else Qt.PenStyle.NoPen)
        p.setBrush(QBrush(self.fill))
        p.drawPolygon(self._poly())
        self._paint_shape_text(p)


class TriangleItem(RectItem):
    kind = "triangle"
    label = "Triangle"

    def _poly(self) -> QPolygonF:
        r = self.rect
        return QPolygonF([
            QPointF(r.center().x(), r.top()),
            r.bottomRight(),
            r.bottomLeft(),
        ])

    def content_shape(self):
        path = QPainterPath()
        path.addPolygon(self._poly())
        path.closeSubpath()
        stroker = QPainterPathStroker()
        stroker.setWidth(self.pen_width + 6)
        return path.united(stroker.createStroke(path))

    def paint_content(self, p):
        p.setPen(self._pen() if self.pen_width > 0 else Qt.PenStyle.NoPen)
        p.setBrush(QBrush(self.fill))
        p.drawPolygon(self._poly())
        self._paint_shape_text(p)


class CalloutItem(RectItem):
    """Speech callout supporting Rounded, Rectangle, Circle & Oval styles + draggable tail."""

    kind = "callout"
    label = "Callout"
    has_text = True
    PAD = 10

    def __init__(self, rect=None):
        super().__init__(rect if rect is not None else QRectF(0, 0, 200, 88))
        self.text = "Callout"
        self.fill = QColor("#FFFFFF")
        self.pen_width = 3.0
        self.callout_style = "rounded"
        self.italic = False
        self.underline = False
        self.tail = QPointF(self.rect.left() + self.rect.width() * 0.25, self.rect.bottom() + 45)

    def geometry(self):
        d = super().geometry()
        d["tail"] = [self.tail.x(), self.tail.y()]
        d["callout_style"] = self.callout_style
        d["italic"] = bool(self.italic)
        d["underline"] = bool(self.underline)
        return d

    def set_geometry(self, d):
        super().set_geometry(d)
        if "callout_style" in d and d["callout_style"] in CALLOUT_STYLES:
            self.callout_style = d["callout_style"]
        if "italic" in d:
            self.italic = bool(d["italic"])
        if "underline" in d:
            self.underline = bool(d["underline"])
        if "tail" in d:
            self.tail = QPointF(float(d["tail"][0]), float(d["tail"][1]))
        else:
            r = self.rect
            self.tail = QPointF(r.left() + r.width() * 0.25, r.bottom() + max(30.0, r.height() * 0.5))

    def set_drag_geometry(self, a, b, shift=False):
        super().set_drag_geometry(a, b, shift)
        r = self.rect
        self.tail = QPointF(r.left() + r.width() * 0.25, r.bottom() + max(30.0, r.height() * 0.6))

    def content_rect(self):
        return QRectF(self.rect).united(QRectF(self.tail, self.tail).adjusted(-1, -1, 1, 1))

    def handles(self):
        h = rect_handle_points(self.rect)
        h["tail"] = QPointF(self.tail)
        return h

    def move_handle(self, key, p, shift=False):
        if key == "tail":
            self.tail = QPointF(p)
        else:
            self.rect = move_rect_handle(self.rect, key, p, min_size=30)

    def _body_rect(self) -> QRectF:
        r = QRectF(self.rect)
        if self.callout_style == "circle":
            side = min(r.width(), r.height())
            c = r.center()
            return QRectF(c.x() - side / 2.0, c.y() - side / 2.0, side, side)
        return r

    def bubble_path(self) -> QPainterPath:
        r = self._body_rect()
        body = QPainterPath()
        if self.callout_style in ("circle", "oval"):
            body.addEllipse(r)
        elif self.callout_style == "rect":
            body.addRect(r)
        else:
            radius = min(14.0, r.width() / 4, r.height() / 4)
            body.addRoundedRect(r, radius, radius)
        t = self.tail
        if body.contains(t):
            return body
        c = r.center()
        dx, dy = t.x() - c.x(), t.y() - c.y()
        if self.callout_style in ("circle", "oval"):
            # Anchor tail base symmetrically inside the ellipse pointing toward t
            ang = math.atan2(dy, dx)
            rx, ry = max(4.0, r.width() * 0.42), max(4.0, r.height() * 0.42)
            spread = 0.24
            a = QPointF(c.x() + math.cos(ang - spread) * rx, c.y() + math.sin(ang - spread) * ry)
            b = QPointF(c.x() + math.cos(ang + spread) * rx, c.y() + math.sin(ang + spread) * ry)
        else:
            if abs(dy) * r.width() >= abs(dx) * r.height():
                bw = min(28.0, r.width() / 3)
                x = min(max(t.x(), r.left() + bw), r.right() - bw)
                y = r.bottom() - 1 if dy > 0 else r.top() + 1
                a, b = QPointF(x - bw / 2, y), QPointF(x + bw / 2, y)
            else:
                bh = min(28.0, r.height() / 3)
                y = min(max(t.y(), r.top() + bh), r.bottom() - bh)
                x = r.right() - 1 if dx > 0 else r.left() + 1
                a, b = QPointF(x, y - bh / 2), QPointF(x, y + bh / 2)
        tri = QPainterPath()
        tri.addPolygon(QPolygonF([a, t, b]))
        tri.closeSubpath()
        return body.united(tri).simplified()

    def content_shape(self):
        stroker = QPainterPathStroker()
        stroker.setWidth(self.pen_width + 6)
        path = self.bubble_path()
        return path.united(stroker.createStroke(path))

    def paint_content(self, p):
        pen = QPen(self.stroke, self.pen_width)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen if self.pen_width > 0 else Qt.PenStyle.NoPen)
        p.setBrush(QBrush(self.fill))
        p.drawPath(self.bubble_path())
        if getattr(self, "_editing_inline", False):
            return
        p.setPen(QPen(self.text_color))
        p.setFont(self.make_font())
        opt = QTextOption(Qt.AlignmentFlag.AlignCenter)
        opt.setWrapMode(QTextOption.WrapMode.WordWrap)
        br = self._body_rect()
        pad = self.PAD + (min(br.width(), br.height()) * 0.08 if self.callout_style in ("circle", "oval") else 0)
        p.drawText(br.adjusted(pad, pad, -pad, -pad), self.text, opt)


# ------------------------------------------------------------------ Highlight
class HighlightItem(RectItem):
    kind = "highlight"
    label = "Highlighter"
    is_shape = False
    has_text = False

    def __init__(self, rect=None):
        super().__init__(rect)
        self.fill = QColor(255, 235, 59, 255)
        self.opacity_value = 0.45
        self.pen_width = 0

    def paint_content(self, p):
        p.save()
        p.setOpacity(p.opacity() * self.opacity_value)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Multiply)
        c = QColor(self.fill)
        c.setAlpha(255)
        p.fillRect(self.rect, c)
        p.restore()


# ------------------------------------------------------------------ Text
DEFAULT_TEXT_STYLE = {
    "font_family": "Sans Serif",
    "font_size": 18,
    "text_color": "#FFE53935",
    "bold": False,
    "italic": False,
    "underline": False,
    "outline_enabled": False,
    "outline_color": "#FFFFFFFF",
    "outline_width": 2.0,
    "shadow": False,
    "curved": False,
    "taper": 0,
}


class TextItem(RectItem):
    kind = "text"
    label = "Text"
    has_text = True
    is_shape = False
    PAD = 6

    def __init__(self, rect=None):
        super().__init__(rect if rect is not None else QRectF(0, 0, 220, 52))
        self.text = "Text"
        self.pen_width = 0
        self.text_color = QColor("#E53935")
        self.bold = False
        self.italic = False
        self.underline = False
        self.outline_enabled = False
        self.outline_color = QColor("#FFFFFF")
        self.outline_width = 2.0
        self.auto_fit = True
        self._editing_inline = False
        self._editing_inline_curved = False
        self._creating_preview = False
        self._inline_cursor_pos = 0
        self._inline_sel_start = 0
        self._inline_sel_end = 0
        self._inline_caret_visible = True
        # v3.4.4: curved text (cubic Bezier, same c1/c2 handles as arrows) + size taper
        self.curved = False
        self.taper = 0
        self.curve_ready = False
        self.curve_p1 = QPointF(0, 0)
        self.curve_p2 = QPointF(100, 0)
        self.ctrl1 = QPointF(33, -30)
        self.ctrl2 = QPointF(66, -30)
        # G7: cached special-text layout/paths/bounds so paint & boundingRect are O(1)
        self._special_cache_key = None
        self._special_cache_val = None
        self._layout_compute_count = 0

    AUTO_FIT_MIN = 8
    AUTO_FIT_MAX = 72

    def compute_auto_fit_size(self, rect: QRectF | None = None, text: str | None = None) -> int:
        """F9: Shrink-to-fit font size (8..72) for Auto mode.

        Starts from box height (~1 line fills the box, capped at 72, floored at 8),
        wraps at the box width, and shrinks only when wrapped text overflows the box.
        """
        r = QRectF(rect if rect is not None else self.rect).normalized()
        inner = r.adjusted(self.PAD, self.PAD, -self.PAD, -self.PAD)
        avail_w = max(12.0, inner.width())
        avail_h = max(12.0, inner.height())
        start_sz = max(self.AUTO_FIT_MIN, min(self.AUTO_FIT_MAX, int(round(avail_h * 0.68))))
        sample = (self.text if text is None else text)
        if not sample.strip():
            return start_sz
        lo, hi, best = self.AUTO_FIT_MIN, start_sz, self.AUTO_FIT_MIN
        tf = getattr(Qt, 'TextFlag', Qt)
        flags = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | tf.TextWordWrap)
        while lo <= hi:
            mid = (lo + hi) // 2
            f = QFont(self.font_family)
            f.setPixelSize(mid)
            f.setBold(bool(self.bold))
            f.setItalic(bool(self.italic))
            fm = QFontMetricsF(f)
            br = fm.boundingRect(QRectF(0.0, 0.0, avail_w, 100000.0), flags, sample)
            if br.width() <= avail_w + 1.0 and br.height() <= avail_h + 1.0:
                best = mid
                lo = mid + 1
            else:
                hi = mid - 1
        return max(self.AUTO_FIT_MIN, min(self.AUTO_FIT_MAX, best))

    def compute_manual_box_rect(self, text: str | None = None, base_rect: QRectF | None = None) -> QRectF:
        """F9: In Manual mode, keep font_size fixed and grow the box as text is typed.

        Wraps at the drawn width, grows taller line by line, and grows wider only if
        a single word is wider than the box.
        """
        base = QRectF(base_rect if base_rect is not None else self.rect).normalized()
        sample = self.text if text is None else text
        f = self.make_font()
        fm = QFontMetricsF(f)
        base_inner_w = max(20.0, base.width() - 2 * self.PAD)
        # Grow width only if a single word exceeds the drawn inner width
        max_word_w = 0.0
        for token in sample.split():
            w = fm.horizontalAdvance(token)
            if w > max_word_w:
                max_word_w = w
        if max_word_w > base_inner_w:
            need_w = float(math.ceil(max_word_w)) + 2 * self.PAD + 4.0
        else:
            need_w = base.width()
        avail_w = max(20.0, need_w - 2 * self.PAD)
        tf = getattr(Qt, 'TextFlag', Qt)
        flags = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | tf.TextWordWrap)
        measure_txt = sample if sample else " "
        if measure_txt.endswith("\n"):
            measure_txt = measure_txt + " "
        br = fm.boundingRect(QRectF(0.0, 0.0, avail_w, 100000.0), flags, measure_txt)
        need_h = max(base.height(), float(math.ceil(br.height())) + 2 * self.PAD + 4.0)
        return QRectF(base.left(), base.top(), need_w, need_h)

    def geometry(self):
        d = super().geometry()
        d.update({
            "curved": bool(self.curved),
            "taper": int(self.taper),
            "curve_ready": bool(self.curve_ready),
            "curve_p1": [self.curve_p1.x(), self.curve_p1.y()],
            "curve_p2": [self.curve_p2.x(), self.curve_p2.y()],
            "ctrl1": [self.ctrl1.x(), self.ctrl1.y()],
            "ctrl2": [self.ctrl2.x(), self.ctrl2.y()],
            "bold": bool(self.bold),
            "italic": bool(self.italic),
            "underline": bool(self.underline),
            "outline_enabled": bool(self.outline_enabled),
            "outline_color": color_to_str(self.outline_color),
            "outline_width": float(self.outline_width),
            "auto_fit": bool(getattr(self, "auto_fit", False)),
        })
        return d

    def set_geometry(self, d):
        super().set_geometry(d)
        if "bold" in d:
            self.bold = bool(d["bold"])
        if "italic" in d:
            self.italic = bool(d["italic"])
        if "underline" in d:
            self.underline = bool(d["underline"])
        if "outline_enabled" in d:
            self.outline_enabled = bool(d["outline_enabled"])
        if "outline_color" in d:
            self.outline_color = QColor(d["outline_color"])
        if "outline_width" in d:
            self.outline_width = float(d["outline_width"])
        if "auto_fit" in d:
            self.auto_fit = bool(d["auto_fit"])
        if "taper" in d:
            try:
                self.taper = max(-100, min(100, int(round(float(d["taper"])))))
            except (TypeError, ValueError):
                self.taper = 0
        for key in ("curve_p1", "curve_p2", "ctrl1", "ctrl2"):
            if key in d:
                setattr(self, key, QPointF(float(d[key][0]), float(d[key][1])))
        if "curve_ready" in d:
            self.curve_ready = bool(d["curve_ready"])
        elif any(k in d for k in ("curve_p1", "curve_p2", "ctrl1", "ctrl2")) and not self.curve_ready:
            if "curve_p1" not in d or "curve_p2" not in d:
                a1, a2 = self.auto_span()
                if "curve_p1" not in d:
                    self.curve_p1 = a1
                if "curve_p2" not in d:
                    self.curve_p2 = a2
            self.curve_ready = True
        if "curved" in d:
            self.set_curved(bool(d["curved"]))
        if "rect" in d and "font_size" not in d and getattr(self, "auto_fit", False) and not self.curved:
            self.font_size = self.compute_auto_fit_size(self.rect)

    def make_font(self) -> QFont:
        f = super().make_font()
        f.setBold(self.bold)
        f.setItalic(self.italic)
        f.setUnderline(self.underline)
        return f

    def _draw_outlined_text(self, p: QPainter, inner: QRectF, f: QFont):
        fm = QFontMetricsF(f)
        lines = self.text.splitlines() or [""]
        lh = fm.lineSpacing()
        total_h = lh * len(lines)
        y = inner.top() + max(0.0, (inner.height() - total_h) / 2.0) + fm.ascent()
        path = QPainterPath()
        for line in lines:
            path.addText(QPointF(inner.left(), y), f, line)
            y += lh
        pen = QPen(self.outline_color, max(1.0, self.outline_width * 2.0))
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self.text_color)
        p.drawPath(path)
        if self.underline:
            p.setPen(QPen(self.text_color, max(1.0, self.font_size / 14.0)))
            uy = inner.top() + max(0.0, (inner.height() - total_h) / 2.0) + fm.ascent() + fm.underlinePos()
            for line in lines:
                w = fm.horizontalAdvance(line)
                p.drawLine(QPointF(inner.left(), uy), QPointF(inner.left() + w, uy))
                uy += lh


    # ------------------------------------------------ v3.4.4 curved / tapered text
    def _special_text(self) -> bool:
        return bool(self.curved) or int(self.taper) != 0

    def taper_scales(self, n: int) -> list[float]:
        """Per-character size multipliers for *n* characters (see module doc above)."""
        t = max(-100, min(100, int(self.taper)))
        if t == 0 or n <= 0:
            return [1.0] * max(0, n)
        end_small = max(0.25, 1.0 - 0.75 * (abs(t) / 100.0))
        out = []
        for i in range(n):
            u = 0.0 if n == 1 else i / (n - 1)
            if t > 0:      # large -> small
                out.append(1.0 + (end_small - 1.0) * u)
            else:          # small -> large
                out.append(end_small + (1.0 - end_small) * u)
        return out

    def _lines(self) -> list[str]:
        return self.text.splitlines() or [""]

    def _base_layout(self):
        """(inner rect, font metrics, line height, first baseline y) of straight text."""
        f = self.make_font()
        f.setUnderline(False)
        fm = QFontMetricsF(f)
        inner = self.rect.adjusted(self.PAD, self.PAD, -self.PAD, -self.PAD)
        lh = fm.lineSpacing()
        total_h = lh * len(self._lines())
        y = inner.top() + max(0.0, (inner.height() - total_h) / 2.0) + fm.ascent()
        return inner, fm, lh, y

    def _line_advances(self, line: str, fm: QFontMetricsF, scales: list[float]) -> list[float]:
        # G7: O(n) per-character advance (avoids O(n^2) prefix slicing & shaping)
        adv = []
        cache: dict[str, float] = {}
        for i, ch in enumerate(line):
            a = cache.get(ch)
            if a is None:
                a = max(0.0, float(fm.horizontalAdvance(ch)))
                cache[ch] = a
            adv.append(a * scales[i])
        return adv

    def auto_span(self) -> tuple[QPointF, QPointF]:
        """Baseline start / end of the (widest) text line in item coordinates."""
        inner, fm, lh, y = self._base_layout()
        lines = self._lines()
        w = 0.0
        for line in lines:
            sc = self.taper_scales(len(line))
            w = max(w, sum(self._line_advances(line, fm, sc)), fm.horizontalAdvance(line))
        w = max(w, 40.0)
        return QPointF(inner.left(), y), QPointF(inner.left() + w, y)

    def _default_text_controls(self, p1: QPointF, p2: QPointF) -> tuple[QPointF, QPointF]:
        dx, dy = p2.x() - p1.x(), p2.y() - p1.y()
        length = max(1.0, math.hypot(dx, dy))
        # upward normal (screen y grows downward)
        nx, ny = dy / length, -dx / length
        if ny > 0:
            nx, ny = -nx, -ny
        arch = min(70.0, max(18.0, length * 0.28))
        c1 = QPointF(p1.x() + dx / 3.0 + nx * arch, p1.y() + dy / 3.0 + ny * arch)
        c2 = QPointF(p1.x() + 2.0 * dx / 3.0 + nx * arch, p1.y() + 2.0 * dy / 3.0 + ny * arch)
        return c1, c2

    def ensure_curve(self) -> None:
        if not self.curve_ready:
            self.curve_p1, self.curve_p2 = self.auto_span()
            self.ctrl1, self.ctrl2 = self._default_text_controls(self.curve_p1, self.curve_p2)
            self.curve_ready = True

    def set_curved(self, on: bool) -> None:
        on = bool(on)
        if on:
            self.ensure_curve()
        self.curved = on

    def curve_path(self) -> QPainterPath:
        self.ensure_curve()
        path = QPainterPath(self.curve_p1)
        path.cubicTo(self.ctrl1, self.ctrl2, self.curve_p2)
        return path

    @staticmethod
    def _build_curve_lut(p0: QPointF, p1: QPointF, p2: QPointF, p3: QPointF, steps: int = 128):
        """G7: Pre-sample cubic Bezier into an arc-length LUT (avoids slow QPainterPath.percentAtLength)."""
        x0, y0 = p0.x(), p0.y()
        x1, y1 = p1.x(), p1.y()
        x2, y2 = p2.x(), p2.y()
        x3, y3 = p3.x(), p3.y()
        xs: list[float] = []
        ys: list[float] = []
        angs: list[float] = []
        ss: list[float] = []
        cum = 0.0
        px, py = x0, y0
        for i in range(steps + 1):
            t = i / steps
            mt = 1.0 - t
            mt2 = mt * mt
            t2 = t * t
            x = mt2 * mt * x0 + 3.0 * mt2 * t * x1 + 3.0 * mt * t2 * x2 + t2 * t * x3
            y = mt2 * mt * y0 + 3.0 * mt2 * t * y1 + 3.0 * mt * t2 * y2 + t2 * t * y3
            dx = 3.0 * mt2 * (x1 - x0) + 6.0 * mt * t * (x2 - x1) + 3.0 * t2 * (x3 - x2)
            dy = 3.0 * mt2 * (y1 - y0) + 6.0 * mt * t * (y2 - y1) + 3.0 * t2 * (y3 - y2)
            if i > 0:
                cum += math.hypot(x - px, y - py)
            px, py = x, y
            if abs(dx) < 1e-9 and abs(dy) < 1e-9:
                ang = angs[-1] if angs else 0.0
            else:
                # Match Qt QPainterPath.angleAtPercent convention (degrees CCW from +X, Y down)
                ang = -math.degrees(math.atan2(dy, dx))
            xs.append(x)
            ys.append(y)
            angs.append(ang)
            ss.append(cum)
        return (ss, xs, ys, angs)

    @staticmethod
    def _sample_curve_lut(lut, s: float) -> tuple[QPointF, float]:
        ss, xs, ys, angs = lut
        L = ss[-1]
        if L <= 1e-6:
            return QPointF(xs[0], ys[0]), 0.0
        if s <= 0.0:
            a0 = angs[0]
            rad = math.radians(-a0)
            return QPointF(xs[0] + math.cos(rad) * s, ys[0] + math.sin(rad) * s), a0
        if s >= L:
            a1 = angs[-1]
            rad = math.radians(-a1)
            e = s - L
            return QPointF(xs[-1] + math.cos(rad) * e, ys[-1] + math.sin(rad) * e), a1
        idx = bisect.bisect_right(ss, s)
        if idx <= 0:
            return QPointF(xs[0], ys[0]), angs[0]
        if idx >= len(ss):
            return QPointF(xs[-1], ys[-1]), angs[-1]
        s0, s1 = ss[idx - 1], ss[idx]
        frac = (s - s0) / (s1 - s0) if s1 > s0 else 0.0
        x = xs[idx - 1] + (xs[idx] - xs[idx - 1]) * frac
        y = ys[idx - 1] + (ys[idx] - ys[idx - 1]) * frac
        # Shortest-arc angle interpolation
        a0, a1 = angs[idx - 1], angs[idx]
        da = ((a1 - a0 + 180.0) % 360.0) - 180.0
        return QPointF(x, y), a0 + da * frac

    def _curve_point(self, path: QPainterPath, s: float) -> tuple[QPointF, float]:
        """Point and tangent angle (degrees, Qt convention) at arc length *s*;
        extrapolates linearly past both ends."""
        self.ensure_curve()
        lut = self._build_curve_lut(self.curve_p1, self.ctrl1, self.ctrl2, self.curve_p2)
        return self._sample_curve_lut(lut, s)

    def _special_cache_key_now(self):
        if self.curved:
            self.ensure_curve()
            cpts = (
                round(self.curve_p1.x(), 2), round(self.curve_p1.y(), 2),
                round(self.ctrl1.x(), 2), round(self.ctrl1.y(), 2),
                round(self.ctrl2.x(), 2), round(self.ctrl2.y(), 2),
                round(self.curve_p2.x(), 2), round(self.curve_p2.y(), 2),
            )
        else:
            cpts = None
        return (
            self.text,
            self.font_family,
            int(self.font_size),
            bool(self.bold),
            bool(self.italic),
            bool(self.underline),
            bool(self.curved),
            int(self.taper),
            round(self.rect.x(), 2),
            round(self.rect.y(), 2),
            round(self.rect.width(), 2),
            round(self.rect.height(), 2),
            cpts,
        )

    def _get_special_cache(self):
        key = self._special_cache_key_now()
        if self._special_cache_key == key and self._special_cache_val is not None:
            return self._special_cache_val
        self._layout_compute_count += 1
        inner, fm, lh, y0 = self._base_layout()
        lines = self._lines()
        out: list[dict] = []
        lut = None
        L = 0.0
        if self.curved:
            self.ensure_curve()
            lut = self._build_curve_lut(self.curve_p1, self.ctrl1, self.ctrl2, self.curve_p2)
            L = lut[0][-1]
        n_lines = len(lines)
        line_meta: list[dict] = []
        for li, line in enumerate(lines):
            scales = self.taper_scales(len(line))
            advs = self._line_advances(line, fm, scales)
            total = sum(advs)
            if lut is None:
                x = inner.left()
                y = y0 + li * lh
                line_meta.append({"s0": x, "off": 0.0, "y": y, "total": total, "advs": advs, "scales": scales, "line": line})
                for i, ch in enumerate(line):
                    out.append({"ch": ch, "x": x + advs[i] / 2.0, "y": y, "angle": 0.0,
                                "scale": scales[i], "adv": advs[i], "line": li,
                                "start": x})
                    x += advs[i]
            else:
                s0 = (L - total) / 2.0
                off = (li - (n_lines - 1) / 2.0) * lh
                line_meta.append({"s0": s0, "off": off, "y": y0, "total": total, "advs": advs, "scales": scales, "line": line})
                s = s0
                for i, ch in enumerate(line):
                    mid = s + advs[i] / 2.0
                    pt, ang = self._sample_curve_lut(lut, mid)
                    rad = math.radians(ang)
                    # downward normal = tangent rotated +90deg in screen coords
                    nx, ny = math.sin(rad), math.cos(rad)
                    out.append({"ch": ch, "x": pt.x() + nx * off, "y": pt.y() + ny * off,
                                "angle": ang, "scale": scales[i], "adv": advs[i], "line": li,
                                "start": s})
                    s += advs[i]

        f = self.make_font()
        f.setUnderline(False)
        fill = QPainterPath()
        unders = []
        for g in out:
            if not g["ch"].strip():
                continue
            base_adv = g["adv"] / g["scale"] if g["scale"] else 0.0
            gp = QPainterPath()
            gp.addText(QPointF(-base_adv / 2.0, 0.0), f, g["ch"])
            tr = QTransform()
            tr.translate(g["x"], g["y"])
            tr.rotate(-g["angle"])
            tr.scale(g["scale"], g["scale"])
            fill.addPath(tr.map(gp))
            if self.underline:
                up = fm.underlinePos() * g["scale"]
                a = QPointF(-g["adv"] / 2.0, up)
                b = QPointF(g["adv"] / 2.0, up)
                tr2 = QTransform()
                tr2.translate(g["x"], g["y"])
                tr2.rotate(-g["angle"])
                unders.append((tr2.map(a), tr2.map(b), g["scale"]))

        gb = fill.boundingRect()
        val = (out, fill, unders, gb, lut, line_meta, fm.ascent(), fm.descent(), lh)
        self._special_cache_key = key
        self._special_cache_val = val
        return val

    def glyph_layout(self) -> list[dict]:
        """Placement of every character: dict(ch, x, y, angle, scale, adv, line, start)."""
        return self._get_special_cache()[0]

    def _glyph_paths(self):
        """(fill path, list of underline segments as (QTransform-free) tuples)."""
        _, fill, unders, *_ = self._get_special_cache()
        return fill, unders

    def curved_caret_pose(self, char_index: int) -> tuple[QPointF, float, float, float]:
        """G7: Return (baseline_pt, angle_deg, ascent, descent) for caret at *char_index* on curved text."""
        _, _, _, _, lut, line_meta, ascent, descent, _lh = self._get_special_cache()
        if lut is None or not line_meta:
            inner = self.rect.adjusted(self.PAD, self.PAD, -self.PAD, -self.PAD)
            return QPointF(inner.left(), inner.center().y()), 0.0, ascent, descent
        idx = max(0, int(char_index))
        rem = idx
        chosen_li = len(line_meta) - 1
        col = len(line_meta[-1]["line"])
        for li, m in enumerate(line_meta):
            ln = len(m["line"])
            if rem <= ln:
                chosen_li = li
                col = rem
                break
            rem -= (ln + 1)  # +1 for newline
        m = line_meta[chosen_li]
        s = m["s0"] + sum(m["advs"][:col])
        sc = m["scales"][min(col, len(m["scales"]) - 1)] if m["scales"] else 1.0
        pt, ang = self._sample_curve_lut(lut, s)
        rad = math.radians(ang)
        nx, ny = math.sin(rad), math.cos(rad)
        off = m["off"]
        return QPointF(pt.x() + nx * off, pt.y() + ny * off), ang, ascent * sc, descent * sc

    def curved_char_index_at(self, local_pt: QPointF) -> int:
        """G7: Map a click in item coordinates to the nearest character index on curved text."""
        total_len = len(self.text)
        best_i = total_len
        best_d2 = float("inf")
        for i in range(total_len + 1):
            pt, _ang, asc, desc = self.curved_caret_pose(i)
            cy = pt.y() - (asc - desc) * 0.5
            d2 = (local_pt.x() - pt.x()) ** 2 + (local_pt.y() - cy) ** 2
            if d2 < best_d2:
                best_d2 = d2
                best_i = i
        return best_i

    def _paint_curved_inline_overlays(self, p: QPainter) -> None:
        """G7: Paint selection highlight and blinking caret directly along the curve."""
        sel_a = min(self._inline_sel_start, self._inline_sel_end)
        sel_b = max(self._inline_sel_start, self._inline_sel_end)
        out, _, _, _, _lut, _meta, ascent, descent, _lh = self._get_special_cache()
        if sel_b > sel_a and out:
            # Map flat char index (skipping newlines) to glyphs
            flat_i = 0
            line_prev = 0
            p.save()
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(26, 115, 232, 75))
            for g in out:
                if g["line"] != line_prev:
                    flat_i += (g["line"] - line_prev)
                    line_prev = g["line"]
                if sel_a <= flat_i < sel_b:
                    p.save()
                    p.translate(g["x"], g["y"])
                    p.rotate(-g["angle"])
                    sc = g["scale"]
                    p.drawRect(QRectF(-g["adv"] / 2.0, -ascent * sc, g["adv"], (ascent + descent) * sc))
                    p.restore()
                flat_i += 1
            p.restore()
        if self._inline_caret_visible:
            pt, ang, asc, desc = self.curved_caret_pose(self._inline_cursor_pos)
            p.save()
            p.translate(pt.x(), pt.y())
            p.rotate(-ang)
            pen = QPen(self.text_color if self.text_color.alpha() > 80 else QColor("#1a73e8"), 2.0)
            pen.setCosmetic(True)
            p.setPen(pen)
            p.drawLine(QPointF(0.0, -asc), QPointF(0.0, desc))
            p.restore()

    def _paint_special_text(self, p: QPainter):
        path, unders = self._glyph_paths()
        if self.outline_enabled:
            pen = QPen(self.outline_color, max(1.0, self.outline_width * 2.0))
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.text_color)
            p.drawPath(path)
        else:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.text_color)
            p.drawPath(path)
        for a, b, sc in unders:
            p.setPen(QPen(self.text_color, max(1.0, self.font_size * sc / 14.0)))
            p.drawLine(a, b)

    def paint_content(self, p):
        if getattr(self, "_creating_preview", False):
            # G5: live rubber-band outline while dragging out a new text box (no placeholder text)
            p.save()
            pen = QPen(SELECTION_BLUE, 1.5, Qt.PenStyle.DashLine)
            pen.setCosmetic(True)
            p.setPen(pen)
            p.setBrush(QColor(26, 115, 232, 18))
            p.drawRect(self.rect.normalized())
            p.restore()
            return
        if self.fill.alpha() > 0:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(self.fill)
            p.drawRoundedRect(self.rect, 6, 6)
        if getattr(self, "_editing_inline", False) and not getattr(self, "_editing_inline_curved", False):
            return
        f = self.make_font()
        inner = self.rect.adjusted(self.PAD, self.PAD, -self.PAD, -self.PAD)
        if self._special_text():
            self._paint_special_text(p)
            if getattr(self, "_editing_inline_curved", False) and not self._exporting():
                self._paint_curved_inline_overlays(p)
        elif self.outline_enabled:
            self._draw_outlined_text(p, inner, f)
        else:
            p.setPen(QPen(self.text_color))
            p.setFont(f)
            opt = QTextOption(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            opt.setWrapMode(QTextOption.WrapMode.WordWrap)
            p.drawText(inner, self.text, opt)


    # ---- curved text geometry / handles --------------------------------
    def content_rect(self):
        r = QRectF(self.rect)
        if self._special_text() and self.text:
            _, _, unders, gb, *_ = self._get_special_cache()
            if self.outline_enabled and not gb.isEmpty():
                m = max(1.0, self.outline_width * 2.0) / 2.0 + 1.0
                gb = gb.adjusted(-m, -m, m, m)
            if not gb.isEmpty():
                r = r.united(gb)
            for a, b, _sc in unders:
                r = r.united(QRectF(a, b).normalized().adjusted(-2, -2, 2, 2))
        if self.curved and self.curve_ready:
            for pt in (self.curve_p1, self.curve_p2, self.ctrl1, self.ctrl2):
                r = r.united(QRectF(pt.x() - 0.5, pt.y() - 0.5, 1.0, 1.0))
        return r

    def handles(self):
        h = rect_handle_points(self.rect)
        if self.curved:
            self.ensure_curve()
            h["tp1"] = QPointF(self.curve_p1)
            h["tp2"] = QPointF(self.curve_p2)
            h["c1"] = QPointF(self.ctrl1)
            h["c2"] = QPointF(self.ctrl2)
        return h

    def move_handle(self, key, p, shift=False):
        if key in ("c1", "c2", "tp1", "tp2"):
            self.ensure_curve()
            if key == "c1":
                self.ctrl1 = QPointF(p)
            elif key == "c2":
                self.ctrl2 = QPointF(p)
            elif key == "tp1":
                self.curve_p1 = QPointF(p)
            else:
                self.curve_p2 = QPointF(p)
            return
        old = QRectF(self.rect)
        super().move_handle(key, p, shift)
        new = QRectF(self.rect)
        if getattr(self, "auto_fit", False) and not self.curved:
            self.font_size = self.compute_auto_fit_size(new)
        if self.curve_ready and old.width() > 0 and old.height() > 0 and old != new:
            sx = new.width() / old.width()
            sy = new.height() / old.height()
            for k in ("curve_p1", "curve_p2", "ctrl1", "ctrl2"):
                pt = getattr(self, k)
                setattr(self, k, QPointF(new.left() + (pt.x() - old.left()) * sx,
                                         new.top() + (pt.y() - old.top()) * sy))

    def paint_selection(self, p: QPainter) -> None:
        if self.curved and not self._exporting():
            self.ensure_curve()
            p.save()
            guide = QPen(CURVE_HANDLE_ORANGE, 0, Qt.PenStyle.DotLine)
            p.setPen(guide)
            p.drawLine(self.curve_p1, self.ctrl1)
            p.drawLine(self.curve_p2, self.ctrl2)
            p.restore()
        super().paint_selection(p)


# ------------------------------------------------------------------ Step numbering styles (v3.4.4)
STEP_STYLE_LABELS = [
    ("numbers", "1, 2, 3"),
    ("upper_alpha", "A, B, C"),
    ("lower_alpha", "a, b, c"),
    ("upper_roman", "I, II, III"),
    ("lower_roman", "i, ii, iii"),
]
STEP_STYLES = tuple(k for k, _ in STEP_STYLE_LABELS)

_ROMAN_TABLE = ((1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
                (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I"))


def _alpha_label(n: int, upper: bool) -> str:
    out = ""
    base = ord("A") if upper else ord("a")
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(base + rem) + out
    return out


def _roman_label(n: int) -> str:
    out = []
    for val, sym in _ROMAN_TABLE:
        while n >= val:
            out.append(sym)
            n -= val
    return "".join(out)


def format_step_label(n: int, style: str = "numbers") -> str:
    """Format step number *n* (1-based) in the chosen numbering style.

    styles: numbers | upper_alpha | lower_alpha | upper_roman | lower_roman
    Alpha styles are spreadsheet-style (bijective base-26: 26 -> Z, 27 -> AA).
    Roman styles cover 1..3999 and fall back to the plain number outside that range.
    """
    try:
        n = int(n)
    except (TypeError, ValueError):
        return str(n)
    if n < 1:
        return str(n)
    if style == "upper_alpha":
        return _alpha_label(n, True)
    if style == "lower_alpha":
        return _alpha_label(n, False)
    if style in ("upper_roman", "lower_roman"):
        if n > 3999:
            return str(n)
        r = _roman_label(n)
        return r.lower() if style == "lower_roman" else r
    return str(n)


# ------------------------------------------------------------------ Step badge
class StepItem(RectItem):
    kind = "step"
    label = "Step"
    has_text = True
    is_shape = False

    def __init__(self, rect=None, number: int = 1):
        super().__init__(rect if rect is not None else QRectF(0, 0, 38, 38))
        self.number = number
        self.text = str(number)
        self.stroke = QColor("#FFFFFF")    # border color
        self.fill = QColor("#E53935")      # badge fill color
        self.text_color = QColor("#FFFFFF")
        self.pen_width = 2.0
        self.step_shape = "circle"
        self.font_size = 20
        self.bold = True
        self.italic = False
        self.underline = False

    def geometry(self):
        d = super().geometry()
        d["number"] = int(self.number)
        d["step_shape"] = self.step_shape
        d["italic"] = bool(self.italic)
        d["underline"] = bool(self.underline)
        return d

    def set_geometry(self, d):
        super().set_geometry(d)
        if "number" in d:
            self.number = int(d["number"])
            if "text" not in d:
                self.text = str(self.number)
        if "step_shape" in d and d["step_shape"] in STEP_SHAPES:
            self.step_shape = d["step_shape"]
        if "italic" in d:
            self.italic = bool(d["italic"])
        if "underline" in d:
            self.underline = bool(d["underline"])

    def move_handle(self, key, p, shift=False):
        r = move_rect_handle(self.rect, key, p, min_size=18)
        side = max(r.width(), r.height()) if key in ("tl", "tr", "bl", "br") else (
            r.width() if key in ("l", "r") else r.height())
        if key in ("tl", "l", "bl"):
            r.setLeft(r.right() - side)
        else:
            r.setRight(r.left() + side)
        if key in ("tl", "t", "tr"):
            r.setTop(r.bottom() - side)
        else:
            r.setBottom(r.top() + side)
        self.rect = r

    def make_font(self) -> QFont:
        f = super().make_font()
        f.setItalic(bool(self.italic))
        f.setUnderline(bool(self.underline))
        return f

    def set_drag_geometry(self, a, b, shift=False):
        super().set_drag_geometry(a, b, True)

    def _shape_path(self) -> QPainterPath:
        r = self.rect
        c = r.center()
        path = QPainterPath()
        if self.step_shape == "square":
            path.addRect(r)
        elif self.step_shape == "rounded_square":
            rad = min(10.0, r.width() * 0.22)
            path.addRoundedRect(r, rad, rad)
        elif self.step_shape == "diamond":
            path.addPolygon(QPolygonF([
                QPointF(c.x(), r.top()), QPointF(r.right(), c.y()),
                QPointF(c.x(), r.bottom()), QPointF(r.left(), c.y()),
            ]))
            path.closeSubpath()
        elif self.step_shape == "hexagon":
            rx, ry = r.width() / 2.0, r.height() / 2.0
            pts = [QPointF(c.x() + rx * math.cos(math.radians(60 * i - 30)),
                           c.y() + ry * math.sin(math.radians(60 * i - 30))) for i in range(6)]
            path.addPolygon(QPolygonF(pts))
            path.closeSubpath()
        else:
            path.addEllipse(r)
        return path

    def content_shape(self):
        path = self._shape_path()
        stroker = QPainterPathStroker()
        stroker.setWidth(max(4.0, self.pen_width + 4.0))
        return path.united(stroker.createStroke(path))

    def paint_content(self, p):
        bg = self.fill if self.fill.alpha() > 0 else QColor("#E53935")
        p.setPen(QPen(self.stroke, self.pen_width) if self.pen_width > 0 else Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawPath(self._shape_path())
        if getattr(self, "_editing_inline", False):
            return
        f = QFont(self.font_family)
        f.setBold(bool(self.bold))
        f.setItalic(bool(self.italic))
        f.setUnderline(bool(self.underline))
        display = self.text
        px = max(8, int(self.font_size))
        f.setPixelSize(px)
        if len(display) > 2:
            # Multi-character labels (Roman III / VIII / XVIII, or AA): shrink to fit inside
            # the usable inner area of the badge shape instead of clipping.
            inner = {"diamond": 0.46, "hexagon": 0.62}.get(self.step_shape, 0.72)
            avail_w = max(6.0, self.rect.width() * inner - self.pen_width * 2.0)
            avail_h = max(6.0, self.rect.height() * (0.5 if self.step_shape == "diamond" else 0.7))
            fm = QFontMetricsF(f)
            tw = fm.horizontalAdvance(display)
            th = fm.tightBoundingRect(display).height() or fm.height()
            scale = min(1.0, avail_w / max(1.0, tw), avail_h / max(1.0, th))
            fitted = max(4, int(px * scale)) if scale < 1.0 else px
            # keep the previous length-based estimate as an upper bound (never grows labels)
            legacy = max(8, int(min(px, self.rect.width() * 0.72 / max(1, len(display) * 0.55))))
            px = max(6, min(fitted, legacy))
            if len(display) > 4:
                # Very long labels (e.g. MMMCMXCIX): allow shrinking below the old floor so the
                # text stays inside the badge with a little padding.
                px = max(4, min(px, fitted))
            f.setPixelSize(px)
        p.setFont(f)
        p.setPen(self.text_color)
        p.drawText(self.rect, int(Qt.AlignmentFlag.AlignCenter), display)


# ------------------------------------------------------------------ Blur
class BlurItem(RectItem):
    """Live Gaussian / Pixelate / Box blur of the underlying base image area."""

    kind = "blur"
    label = "Blur"
    is_shape = False
    has_text = False

    def __init__(self, rect=None):
        super().__init__(rect)
        self.mode = "gaussian"
        self.strength = 10
        self.pen_width = 0
        self._cache_key = None
        self._cache_img = None

    def geometry(self):
        d = super().geometry()
        d["mode"] = self.mode
        d["strength"] = int(self.strength)
        return d

    def set_geometry(self, d):
        super().set_geometry(d)
        if "mode" in d:
            m = d["mode"]
            if m == "blur":
                m = "gaussian"
            self.mode = m if m in BLUR_MODES else "gaussian"
        if "strength" in d:
            self.strength = int(d["strength"])
        self._cache_key = None

    def processed_region(self):
        sc = self.scene()
        base = getattr(sc, "base_image", None) if sc is not None else None
        if base is None:
            return None, None
        srect = self.mapRectToScene(self.rect).toAlignedRect().intersected(
            QRect(0, 0, base.width(), base.height()))
        if srect.isEmpty():
            return None, None
        key = (base.cacheKey(), srect.x(), srect.y(), srect.width(), srect.height(),
               self.mode, self.strength)
        if key != self._cache_key:
            region = base.copy(srect)
            if self.mode == "pixelate":
                self._cache_img = effects.pixelate(region, self.strength)
            elif self.mode == "box":
                self._cache_img = effects.box_blur(region, self.strength)
            else:
                self._cache_img = effects.gaussian_blur(region, self.strength)
            self._cache_key = key
        return srect, self._cache_img

    def paint_content(self, p):
        srect, img = self.processed_region()
        if img is None:
            p.setPen(QPen(QColor(120, 120, 120), 0, Qt.PenStyle.DashLine))
            p.drawRect(self.rect)
            return
        target = self.mapRectFromScene(QRectF(srect))
        p.drawImage(target, img)


# ------------------------------------------------------------------ Pasted Image Layer
class ImageItem(RectItem):
    """Movable, resizable image layer (preserves full alpha).

    Used for pasted marquee regions, built-in stamps and imported images (v3.4).
    Supports non-destructive recoloring (tint_color), opacity and shadow.
    """

    kind = "image"
    label = "Image"
    is_shape = False
    has_text = False

    def __init__(self, image: QImage | None = None):
        self._image = effects.to_argb(image) if image is not None else effects.new_image(64, 64)
        super().__init__(QRectF(0, 0, self._image.width(), self._image.height()))
        self.pen_width = 0
        self.tint_color: str | None = None
        self.stamp_id: str | None = None
        self.lock_aspect = False
        self.pasted = False
        self._tint_cache: tuple[str, QImage] | None = None
        self._b64_cache: tuple[int, str] | None = None

    # ---- v3.4 image properties -----------------------------------------
    @property
    def source_image(self) -> QImage:
        return self._image

    def display_image(self) -> QImage:
        if not self.tint_color:
            return self._image
        if self._tint_cache is None or self._tint_cache[0] != self.tint_color:
            from .stamps import tint_image
            self._tint_cache = (self.tint_color, tint_image(self._image, self.tint_color))
        return self._tint_cache[1]

    def geometry(self):
        d = super().geometry()
        ck = int(self._image.cacheKey())
        if self._b64_cache is not None and self._b64_cache[0] == ck:
            d["image_b64"] = self._b64_cache[1]
        else:
            ba = QByteArray()
            buf = QBuffer(ba)
            buf.open(QIODevice.OpenModeFlag.WriteOnly)
            self._image.save(buf, "PNG")
            b64 = base64.b64encode(bytes(ba)).decode("ascii")
            self._b64_cache = (ck, b64)
            d["image_b64"] = b64
        d["tint_color"] = self.tint_color
        d["opacity_pct"] = int(round(self.opacity_value * 100))
        d["stamp_id"] = self.stamp_id
        d["lock_aspect"] = bool(self.lock_aspect)
        if self.pasted:
            d["pasted"] = True
        return d

    def set_geometry(self, d):
        super().set_geometry(d)
        if "image_b64" in d:
            b64 = d["image_b64"]
            if not (self._b64_cache is not None and self._b64_cache[1] == b64):
                raw = base64.b64decode(b64)
                img = QImage()
                img.loadFromData(raw, "PNG")
                self._image = effects.to_argb(img)
                self._b64_cache = (int(self._image.cacheKey()), b64)
                self._tint_cache = None
        if "tint_color" in d:
            tc = d["tint_color"]
            self.tint_color = str(tc) if tc else None
            self._tint_cache = None
        if "opacity_pct" in d and "opacity" not in d:
            self.opacity_value = max(0.0, min(1.0, float(d["opacity_pct"]) / 100.0))
        if "stamp_id" in d:
            self.stamp_id = d["stamp_id"]
        if "lock_aspect" in d:
            self.lock_aspect = bool(d["lock_aspect"])
        if "pasted" in d:
            self.pasted = bool(d["pasted"])

    def move_handle(self, key, p, shift=False):
        old = QRectF(self.rect)
        new = move_rect_handle(old, key, p)
        if self.lock_aspect or shift:
            ratio = old.width() / max(1e-6, old.height())
            if key in ("l", "r"):
                h = new.width() / ratio
                cy = old.center().y()
                new = QRectF(new.left(), cy - h / 2.0, new.width(), h)
            elif key in ("t", "b"):
                w = new.height() * ratio
                cx = old.center().x()
                new = QRectF(cx - w / 2.0, new.top(), w, new.height())
            else:
                if abs(new.width() / max(1e-6, old.width()) - 1) >= abs(new.height() / max(1e-6, old.height()) - 1):
                    w = new.width(); h = w / ratio
                else:
                    h = new.height(); w = h * ratio
                left = old.right() - w if key in ("tl", "bl") else old.left()
                top = old.bottom() - h if key in ("tl", "tr") else old.top()
                new = QRectF(left, top, w, h)
        self.rect = new

    def paint_content(self, p):
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.drawImage(self.rect, self.display_image())


# ------------------------------------------------------------------ Line & Arrow
class LineItem(AnnotationItem):
    kind = "line"
    label = "Line"
    show_outline = False

    def __init__(self, p1: QPointF | None = None, p2: QPointF | None = None):
        super().__init__()
        self.p1 = QPointF(p1) if p1 is not None else QPointF(0, 0)
        self.p2 = QPointF(p2) if p2 is not None else QPointF(120, 0)
        self.line_style = "solid"
        self.start_cap = "none"
        self.end_cap = "none"
        self.curved = False
        self.ctrl1 = QPointF(40, -30)
        self.ctrl2 = QPointF(80, 30)

    def _default_controls(self) -> tuple[QPointF, QPointF]:
        dx, dy = self.p2.x() - self.p1.x(), self.p2.y() - self.p1.y()
        length = max(1.0, math.hypot(dx, dy))
        nx, ny = -dy / length, dx / length
        off = min(60.0, max(24.0, length * 0.25))
        c1 = QPointF(self.p1.x() + dx / 3.0 + nx * off, self.p1.y() + dy / 3.0 + ny * off)
        c2 = QPointF(self.p1.x() + 2.0 * dx / 3.0 - nx * off, self.p1.y() + 2.0 * dy / 3.0 - ny * off)
        return c1, c2

    def geometry(self):
        return {
            "p1": [self.p1.x(), self.p1.y()],
            "p2": [self.p2.x(), self.p2.y()],
            "line_style": self.line_style,
            "start_cap": self.start_cap,
            "end_cap": self.end_cap,
            "curved": bool(self.curved),
            "ctrl1": [self.ctrl1.x(), self.ctrl1.y()],
            "ctrl2": [self.ctrl2.x(), self.ctrl2.y()],
        }

    def set_geometry(self, d):
        if "p1" in d:
            self.p1 = QPointF(float(d["p1"][0]), float(d["p1"][1]))
        if "p2" in d:
            self.p2 = QPointF(float(d["p2"][0]), float(d["p2"][1]))
        if "line_style" in d and d["line_style"] in LINE_STYLES:
            self.line_style = d["line_style"]
        if "start_cap" in d and d["start_cap"] in ARROW_CAPS:
            self.start_cap = d["start_cap"]
        if "end_cap" in d and d["end_cap"] in ARROW_CAPS:
            self.end_cap = d["end_cap"]
        was_curved = self.curved
        if "curved" in d:
            self.curved = bool(d["curved"])
        if "ctrl1" in d:
            self.ctrl1 = QPointF(float(d["ctrl1"][0]), float(d["ctrl1"][1]))
        if "ctrl2" in d:
            self.ctrl2 = QPointF(float(d["ctrl2"][0]), float(d["ctrl2"][1]))
        if self.curved and not was_curved and "ctrl1" not in d and "ctrl2" not in d:
            self.ctrl1, self.ctrl2 = self._default_controls()

    def curve_path(self) -> QPainterPath:
        path = QPainterPath(self.p1)
        if self.curved:
            path.cubicTo(self.ctrl1, self.ctrl2, self.p2)
        else:
            path.lineTo(self.p2)
        return path

    def content_rect(self):
        r = QRectF(self.p1, self.p2).normalized()
        if self.curved:
            r = r.united(QRectF(self.ctrl1, self.ctrl2).normalized())
        return r

    def handles(self):
        h = {"p1": QPointF(self.p1), "p2": QPointF(self.p2)}
        if self.curved:
            h["c1"] = QPointF(self.ctrl1)
            h["c2"] = QPointF(self.ctrl2)
        return h

    def move_handle(self, key, p, shift=False):
        if key == "c1":
            self.ctrl1 = QPointF(p)
            return
        if key == "c2":
            self.ctrl2 = QPointF(p)
            return
        other = self.p2 if key == "p1" else self.p1
        if shift:
            p = other + snap45(p - other)
        if key == "p1":
            self.p1 = QPointF(p)
        else:
            self.p2 = QPointF(p)

    def set_drag_geometry(self, a, b, shift=False):
        self.p1 = QPointF(a)
        self.p2 = QPointF(a + snap45(b - a)) if shift else QPointF(b)
        self.ctrl1, self.ctrl2 = self._default_controls()

    def content_shape(self):
        stroker = QPainterPathStroker()
        stroker.setWidth(max(14.0, self.pen_width + 10))
        stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
        return stroker.createStroke(self.curve_path())

    def _pen(self):
        pen = QPen(self.stroke, self.pen_width, qt_line_style(self.line_style))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        return pen

    def head_len(self) -> float:
        return max(14.0, self.pen_width * 3.6)

    def extra_margin(self):
        return super().extra_margin() + self.head_len() + 6.0

    def _tangent(self, at_end: bool) -> tuple[float, float]:
        if at_end:
            ref = self.ctrl2 if self.curved else self.p1
            dx, dy = self.p2.x() - ref.x(), self.p2.y() - ref.y()
            if math.hypot(dx, dy) < 1e-3:
                dx, dy = self.p2.x() - self.p1.x(), self.p2.y() - self.p1.y()
        else:
            ref = self.ctrl1 if self.curved else self.p2
            dx, dy = self.p1.x() - ref.x(), self.p1.y() - ref.y()
            if math.hypot(dx, dy) < 1e-3:
                dx, dy = self.p1.x() - self.p2.x(), self.p1.y() - self.p2.y()
        length = math.hypot(dx, dy)
        return (dx / length, dy / length) if length > 1e-3 else (1.0, 0.0)

    def _draw_cap(self, p: QPainter, tip: QPointF, ux: float, uy: float, style: str):
        if style == "none":
            return
        hl = self.head_len()
        hw = hl * 0.55
        base = QPointF(tip.x() - ux * hl, tip.y() - uy * hl)
        left = QPointF(base.x() - uy * hw, base.y() + ux * hw)
        right = QPointF(base.x() + uy * hw, base.y() - ux * hw)
        solid_pen = QPen(self.stroke, max(1.5, self.pen_width * 0.9))
        solid_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        solid_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        if style == "open":
            p.setPen(solid_pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPolyline(QPolygonF([left, tip, right]))
        elif style == "filled":
            p.setPen(QPen(self.stroke, 1))
            p.setBrush(self.stroke)
            p.drawPolygon(QPolygonF([tip, left, right]))
        elif style == "stealth":
            notch = QPointF(tip.x() - ux * hl * 0.65, tip.y() - uy * hl * 0.65)
            p.setPen(QPen(self.stroke, 1))
            p.setBrush(self.stroke)
            p.drawPolygon(QPolygonF([tip, left, notch, right]))
        elif style == "circle":
            r = hl * 0.36
            p.setPen(QPen(self.stroke, 1))
            p.setBrush(self.stroke)
            p.drawEllipse(tip, r, r)
        elif style == "diamond":
            r = hl * 0.45
            mid = QPointF(tip.x() - ux * r, tip.y() - uy * r)
            back = QPointF(tip.x() - ux * 2 * r, tip.y() - uy * 2 * r)
            l = QPointF(mid.x() - uy * r * 0.7, mid.y() + ux * r * 0.7)
            rr = QPointF(mid.x() + uy * r * 0.7, mid.y() - ux * r * 0.7)
            p.setPen(QPen(self.stroke, 1))
            p.setBrush(self.stroke)
            p.drawPolygon(QPolygonF([tip, l, back, rr]))
        elif style == "square":
            r = hl * 0.34
            c = tip
            pts = [
                QPointF(c.x() + ux * r - uy * r, c.y() + uy * r + ux * r),
                QPointF(c.x() + ux * r + uy * r, c.y() + uy * r - ux * r),
                QPointF(c.x() - ux * r + uy * r, c.y() - uy * r - ux * r),
                QPointF(c.x() - ux * r - uy * r, c.y() - uy * r + ux * r),
            ]
            p.setPen(QPen(self.stroke, 1))
            p.setBrush(self.stroke)
            p.drawPolygon(QPolygonF(pts))

    def paint_content(self, p):
        p.setPen(self._pen())
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(self.curve_path())
        if self.start_cap != "none":
            ux, uy = self._tangent(at_end=False)
            self._draw_cap(p, self.p1, ux, uy, self.start_cap)
        if self.end_cap != "none":
            ux, uy = self._tangent(at_end=True)
            self._draw_cap(p, self.p2, ux, uy, self.end_cap)

    def paint_selection(self, p: QPainter) -> None:
        if self.curved:
            p.save()
            guide = QPen(CURVE_HANDLE_ORANGE, 0, Qt.PenStyle.DotLine)
            p.setPen(guide)
            p.drawLine(self.p1, self.ctrl1)
            p.drawLine(self.p2, self.ctrl2)
            p.restore()
        super().paint_selection(p)


class ArrowItem(LineItem):
    kind = "arrow"
    label = "Arrow"

    def __init__(self, p1: QPointF | None = None, p2: QPointF | None = None):
        super().__init__(p1, p2)
        self.end_cap = "filled"


KINDS: dict[str, type[AnnotationItem]] = {
    cls.kind: cls for cls in (
        ArrowItem, LineItem, FreehandItem, RectItem, RoundedRectItem, EllipseItem,
        DiamondItem, TriangleItem, CalloutItem, HighlightItem,
        TextItem, StepItem, BlurItem, ImageItem,
    )
}


def item_from_dict(d: dict) -> AnnotationItem:
    cls = KINDS[d["kind"]]
    item = cls()
    item.apply_dict(d)
    return item
