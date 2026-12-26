"""Editor canvas: base image + editable annotations, undo, Draw (Float/Flat),
Eraser, Cut Out, Fill, persistent selection marquee, transparent clipboard,
simultaneous inline text edit + floating hover edit box."""
from __future__ import annotations

import json
import math
import uuid
import random

from .qt import (qt_exec, QBuffer, QByteArray, QEvent, QIODevice, QMimeData, QObject, QPointF, QRect,
                          QRectF, Qt, QTimer, pyqtSignal)
from .qt import (QBrush, QColor, QImage, QKeySequence, QPainter, QPainterPath, QPen,
                         QPixmap, QUndoCommand, QUndoStack)
from .qt import (QApplication, QGraphicsItem, QGraphicsPixmapItem, QGraphicsPathItem, QGraphicsRectItem,
                             QFrame, QGraphicsScene, QGraphicsSimpleTextItem, QGraphicsTextItem, QGraphicsView, QHBoxLayout, QLineEdit, QToolButton,
                             QLabel, QMenu, QMessageBox, QStyleOptionGraphicsItem, QVBoxLayout, QWidget)

from . import effects
from .hover_box import HoverEditPopup
from .items import (DEFAULT_TEXT_STYLE, HANDLE_CURSORS, KINDS, AnnotationItem, CalloutItem, FreehandItem, ImageItem,
                    StepItem, TextItem, item_from_dict, move_rect_handle, paint_freehand_stroke,
                    rect_handle_points, format_step_label)

DRAW_TOOLS = ("draw", "arrow", "line", "rect", "ellipse", "callout", "text", "highlight", "blur", "step", "insert")
TOOLS = ("select",) + DRAW_TOOLS + ("erase", "fill", "cutout", "crop")


# ---------------------------------------------------------------- clipboard
def copy_image_to_clipboard(img: QImage) -> None:
    """Put both ARGB32 QImage and PNG bytes on the clipboard to preserve alpha."""
    argb = img.convertToFormat(QImage.Format.Format_ARGB32)
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    argb.save(buf, "PNG")
    mime = QMimeData()
    mime.setImageData(argb)
    mime.setData("image/png", ba)
    QApplication.clipboard().setMimeData(mime)


SNAGPAK_ITEMS_MIME = "application/x-snagpak-items"


def clipboard_has_snagpak_items() -> bool:
    mime = QApplication.clipboard().mimeData()
    return bool(mime is not None and mime.hasFormat(SNAGPAK_ITEMS_MIME))


def clipboard_snagpak_items() -> list[dict]:
    mime = QApplication.clipboard().mimeData()
    if mime is None or not mime.hasFormat(SNAGPAK_ITEMS_MIME):
        return []
    try:
        data = json.loads(bytes(mime.data(SNAGPAK_ITEMS_MIME)).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return []
    items = data.get("items", []) if isinstance(data, dict) else data
    return [dict(d) for d in items if isinstance(d, dict) and "kind" in d]


def clipboard_image() -> QImage | None:
    """Read an image from the clipboard, preferring PNG bytes to keep alpha."""
    cb = QApplication.clipboard()
    mime = cb.mimeData()
    if mime is not None and mime.hasFormat("image/png"):
        raw = mime.data("image/png")
        img = QImage()
        if img.loadFromData(raw, "PNG") and not img.isNull():
            return effects.to_argb(img)
    img = cb.image()
    if not img.isNull():
        return effects.to_argb(img)
    return None


# ---------------------------------------------------------------- commands
class SnapshotCommand(QUndoCommand):
    """Swaps the whole document state (image + items). Used for Flat Draw, Erase,
    Cut Out, Fill, canvas resize, whole-image effects and flatten."""

    def __init__(self, scene, before, after, text):
        super().__init__(text)
        self.scene, self.before, self.after = scene, before, after

    def redo(self):
        self.scene.restore(self.after)

    def undo(self):
        self.scene.restore(self.before)


class AddItemsCommand(QUndoCommand):
    def __init__(self, scene, dicts, text="Add", step_before=None, step_after=None):
        super().__init__(text)
        self.scene, self.dicts = scene, [dict(d) for d in dicts]
        self.step_before, self.step_after = step_before, step_after

    def redo(self):
        for d in self.dicts:
            if self.scene.item_by_uid(d["uid"]) is None:
                self.scene.addItem(item_from_dict(d))
        if self.step_after is not None:
            self.scene.step_counter = self.step_after
        self.scene.document_changed.emit()

    def undo(self):
        for d in self.dicts:
            it = self.scene.item_by_uid(d["uid"])
            if it is not None:
                self.scene.removeItem(it)
        if self.step_before is not None:
            self.scene.step_counter = self.step_before
        self.scene.document_changed.emit()


class RemoveItemsCommand(AddItemsCommand):
    def redo(self):
        AddItemsCommand.undo(self)

    def undo(self):
        AddItemsCommand.redo(self)


class MoveItemsCommand(QUndoCommand):
    """F5: Lightweight position-only undo command (no PNG/dict re-encoding, coalesces nudges)."""

    MERGE_ID = 1001

    def __init__(self, scene, moves: list[tuple[str, tuple[float, float], tuple[float, float]]],
                 text: str = "Move", already_applied: bool = False, mergeable: bool = False):
        super().__init__(text)
        self.scene = scene
        self.moves = list(moves)  # [(uid, (old_x, old_y), (new_x, new_y)), ...]
        self._skip = already_applied
        self._mergeable = mergeable

    def id(self) -> int:
        return self.MERGE_ID if self._mergeable else -1

    def mergeWith(self, other: QUndoCommand) -> bool:
        if not self._mergeable or not isinstance(other, MoveItemsCommand) or not other._mergeable:
            return False
        if [m[0] for m in self.moves] != [m[0] for m in other.moves]:
            return False
        self.moves = [(m1[0], m1[1], m2[2]) for m1, m2 in zip(self.moves, other.moves)]
        self.scene._update_current_history_snapshot()
        return True

    def redo(self):
        if self._skip:
            self._skip = False
            return
        for uid, _old, (nx, ny) in self.moves:
            it = self.scene.item_by_uid(uid)
            if it is not None:
                it.setPos(nx, ny)
        self.scene.document_changed.emit()

    def undo(self):
        for uid, (ox, oy), _new in self.moves:
            it = self.scene.item_by_uid(uid)
            if it is not None:
                it.setPos(ox, oy)
        self.scene.document_changed.emit()


class ItemsStateCommand(QUndoCommand):
    """Move / resize / restyle / text edit / per-item effects (by uid)."""

    def __init__(self, scene, changes, text="Edit", already_applied=False):
        super().__init__(text)
        self.scene, self.changes = scene, changes  # list of (before, after)
        self._skip = already_applied

    def redo(self):
        if self._skip:
            self._skip = False
            return
        for _b, a in self.changes:
            it = self.scene.item_by_uid(a["uid"])
            if it is not None:
                it.apply_dict(a)
        self.scene.document_changed.emit()

    def undo(self):
        for b, _a in self.changes:
            it = self.scene.item_by_uid(b["uid"])
            if it is not None:
                it.apply_dict(b)
        self.scene.document_changed.emit()


class ReplaceItemCommand(QUndoCommand):
    """Replaces one item with another of the same uid (e.g. Change Shape)."""

    def __init__(self, scene, before_dict: dict, after_dict: dict, text="Change Shape"):
        super().__init__(text)
        self.scene, self.before, self.after = scene, dict(before_dict), dict(after_dict)

    def _swap(self, target: dict):
        old = self.scene.item_by_uid(target["uid"])
        was_sel = old.isSelected() if old is not None else False
        if old is not None:
            # Clear any transient scene references to *old* before removing it (prevents stale C++ ref crashes)
            if getattr(self.scene, "_inline_handle_item", None) is old:
                self.scene._inline_handle_item = None
            if getattr(self.scene, "_lifted_drag_item", None) is old:
                self.scene._lifted_drag_item = None
            self.scene.clear_effect_preview()
            self.scene.removeItem(old)
        new = item_from_dict(target)
        self.scene.addItem(new)
        new.setSelected(was_sel)
        self.scene.document_changed.emit()

    def redo(self):
        self._swap(self.after)

    def undo(self):
        self._swap(self.before)


# ---------------------------------------------------------------- helpers
class CanvasHandle(QGraphicsRectItem):
    """Drag handle on the drawing board border: expand or reduce the canvas."""

    def __init__(self, canvas: "CanvasScene", key: str):
        # 18x18 screen-px hit area (zoom-independent via ItemIgnoresTransformations)
        super().__init__(-9, -9, 18, 18)
        self.canvas, self.key = canvas, key
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
        self.setAcceptHoverEvents(True)
        self.setBrush(QColor("#ffffff"))
        self.setPen(QPen(QColor("#3c4043"), 1.4))
        self.setZValue(1_000_000)
        self.setCursor(HANDLE_CURSORS[key])
        self.setToolTip("Drag outward to expand the canvas (transparent), inward to reduce it")
        self._start = None
        self._current = None
        self._hovered = False

    def paint(self, p: QPainter, option=None, widget=None):
        p.save()
        if self._hovered or self._start is not None:
            p.setBrush(QColor("#1a73e8"))
            p.setPen(QPen(QColor("#ffffff"), 1.6))
            p.drawRect(QRectF(-7, -7, 14, 14))
        else:
            p.setBrush(QColor("#ffffff"))
            p.setPen(QPen(QColor("#3c4043"), 1.4))
            p.drawRect(QRectF(-6, -6, 12, 12))
        p.restore()

    def hoverEnterEvent(self, e):
        self._hovered = True
        self.update()
        self.canvas.set_hovered_canvas_edge(self.key)
        super().hoverEnterEvent(e)

    def hoverLeaveEvent(self, e):
        self._hovered = False
        self.update()
        self.canvas.set_hovered_canvas_edge(None)
        super().hoverLeaveEvent(e)

    def begin_drag(self):
        self._start = QRectF(self.canvas.doc_rect())
        self._current = QRectF(self._start)

    def drag_to(self, scene_pt: QPointF):
        if self._start is None:
            self.begin_drag()
        pt = QPointF(round(scene_pt.x()), round(scene_pt.y()))
        self._current = move_rect_handle(self._start, self.key, pt, min_size=16)
        self.canvas.show_resize_preview(self._current)

    def finish(self):
        self.canvas.hide_resize_preview()
        r = self._current
        self._start = None
        self._current = None
        self._hovered = False
        self.update()
        if r is not None and r.toRect() != self.canvas.doc_rect().toRect():
            self.canvas.set_canvas_rect(r.toRect(), text="Resize Canvas")

    def mousePressEvent(self, e):
        self.begin_drag()
        e.accept()

    def mouseMoveEvent(self, e):
        self.drag_to(e.scenePos())

    def mouseReleaseEvent(self, e):
        self.finish()


class SelectionMarquee(QGraphicsItem):
    """Persistent, resizable 8-handle selection rectangle on the canvas."""

    def __init__(self, rect: QRectF):
        super().__init__()
        self.rect = QRectF(rect).normalized()
        self.setZValue(950_000)
        self.setAcceptHoverEvents(True)
        self._handle: str | None = None
        self._move_offset: QPointF | None = None

    def scene_rect(self) -> QRectF:
        return self.mapRectToScene(self.rect).normalized()

    def set_scene_rect(self, r: QRectF):
        self.prepareGeometryChange()
        self.setPos(0, 0)
        self.rect = QRectF(r).normalized()
        self.update()

    def _hs(self) -> float:
        v = self.scene().views() if self.scene() else []
        return 10.0 / (v[0].transform().m11() if v else 1.0)

    def boundingRect(self) -> QRectF:
        hs = self._hs() + 4
        return self.rect.adjusted(-hs, -hs - 20, hs, hs)

    def shape(self) -> QPainterPath:
        hs = self._hs()
        path = QPainterPath()
        path.addRect(self.rect.adjusted(-hs, -hs, hs, hs))
        return path

    def handle_at(self, pos: QPointF) -> str | None:
        hs = self._hs() * 1.3
        for k, pt in rect_handle_points(self.rect).items():
            if abs(pos.x() - pt.x()) <= hs and abs(pos.y() - pt.y()) <= hs:
                return k
        return None

    def contains_scene(self, scene_pt: QPointF) -> bool:
        local = self.mapFromScene(scene_pt)
        return self.handle_at(local) is not None or self.rect.contains(local)

    def paint(self, p: QPainter, option=None, widget=None):
        sc = self.scene()
        if sc is not None and getattr(sc, "exporting", False):
            return
        p.save()
        p.fillRect(self.rect, QColor(26, 115, 232, 28))
        p.setPen(QPen(QColor("#ffffff"), 0, Qt.PenStyle.SolidLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(self.rect)
        p.setPen(QPen(QColor("#1a73e8"), 0, Qt.PenStyle.DashLine))
        p.drawRect(self.rect)
        hs = self._hs()
        p.setPen(QPen(QColor("#1a73e8"), 0))
        p.setBrush(QColor("#ffffff"))
        for pt in rect_handle_points(self.rect).values():
            p.drawRect(QRectF(pt.x() - hs / 2, pt.y() - hs / 2, hs, hs))
        r = self.scene_rect().toRect()
        p.setPen(QColor("#1a73e8"))
        p.drawText(self.rect.topLeft() + QPointF(4, -5), f"{r.width()} x {r.height()}")
        p.restore()

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            e.ignore()
            return
        self._handle = self.handle_at(e.pos())
        if self._handle:
            e.accept()
            return
        if self.rect.contains(e.pos()):
            self._move_offset = e.scenePos() - self.pos()
            e.accept()
            return
        e.ignore()

    def mouseMoveEvent(self, e):
        if self._handle:
            self.prepareGeometryChange()
            self.rect = move_rect_handle(self.rect, self._handle, e.pos(), min_size=4)
            self.update()
            e.accept()
            return
        if self._move_offset is not None:
            self.setPos(e.scenePos() - self._move_offset)
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._handle = None
        self._move_offset = None
        e.accept()

    def hoverMoveEvent(self, e):
        k = self.handle_at(e.pos())
        self.setCursor(HANDLE_CURSORS[k] if k else Qt.CursorShape.SizeAllCursor)


class CutOutOverlay(QGraphicsItem):
    """Two-click horizontal or vertical Cut Out preview overlay."""

    def __init__(self, canvas: "CanvasScene"):
        super().__init__()
        self.canvas = canvas
        self.orientation = canvas.defaults.get("cutout_orientation", "horizontal")
        self.edge_style = canvas.defaults.get("cutout_edge", "smooth")
        self.pos1: float | None = None
        self.pos2: float | None = None
        self.setZValue(920_000)

    def boundingRect(self) -> QRectF:
        return self.canvas.doc_rect().adjusted(-10, -24, 10, 10)

    def paint(self, p: QPainter, option=None, widget=None):
        sc = self.scene()
        if sc is not None and getattr(sc, "exporting", False):
            return
        d = self.canvas.doc_rect()
        if self.pos1 is None:
            return
        p.save()
        c1 = self.pos1
        c2 = self.pos2 if self.pos2 is not None else c1
        lo, hi = min(c1, c2), max(c1, c2)
        if self.orientation == "horizontal":
            band = QRectF(d.left(), lo, d.width(), max(1.0, hi - lo))
            p.fillRect(band, QColor(229, 57, 53, 75))
            p.setPen(QPen(QColor("#E53935"), 0, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(d.left(), lo), QPointF(d.right(), lo))
            p.drawLine(QPointF(d.left(), hi), QPointF(d.right(), hi))
            p.drawText(QPointF(d.left() + 8, max(d.top() + 16, lo - 6)),
                       f"Horizontal Cut Out {int(hi - lo)} px ({self.edge_style}) - click to cut, Esc to cancel")
        else:
            band = QRectF(lo, d.top(), max(1.0, hi - lo), d.height())
            p.fillRect(band, QColor(229, 57, 53, 75))
            p.setPen(QPen(QColor("#E53935"), 0, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(lo, d.top()), QPointF(lo, d.bottom()))
            p.drawLine(QPointF(hi, d.top()), QPointF(hi, d.bottom()))
            p.drawText(QPointF(lo + 8, d.top() + 18),
                       f"Vertical Cut Out {int(hi - lo)} px ({self.edge_style}) - click to cut, Esc to cancel")
        p.restore()


class CropOverlay(QGraphicsItem):
    """Kept for programmatic compatibility with v1 crop tests."""

    def __init__(self, canvas, rect: QRectF):
        super().__init__()
        self.canvas = canvas
        self.rect = QRectF(rect)
        self.setZValue(900_000)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        self.setAcceptHoverEvents(True)
        self._handle = None

    def scene_rect(self) -> QRectF:
        return self.mapRectToScene(self.rect)

    def set_scene_rect(self, r: QRectF):
        self.prepareGeometryChange()
        self.setPos(0, 0)
        self.rect = QRectF(r).normalized()
        self.update()

    def _hs(self):
        v = self.scene().views() if self.scene() else []
        return 10.0 / (v[0].transform().m11() if v else 1.0)

    def boundingRect(self):
        d = self.canvas.doc_rect().united(self.scene_rect())
        r = self.mapRectFromScene(d)
        return r.adjusted(-20, -40, 20, 20)

    def shape(self):
        path = QPainterPath()
        hs = self._hs()
        path.addRect(self.rect.adjusted(-hs, -hs, hs, hs))
        return path

    def handle_at(self, pos):
        hs = self._hs() * 1.2
        for k, pt in rect_handle_points(self.rect).items():
            if abs(pos.x() - pt.x()) <= hs and abs(pos.y() - pt.y()) <= hs:
                return k
        return None

    def contains_scene(self, p: QPointF) -> bool:
        return self.shape().contains(self.mapFromScene(p))

    def paint(self, p, option=None, widget=None):
        doc = self.mapRectFromScene(self.canvas.doc_rect())
        outside = QPainterPath(); outside.addRect(doc)
        inner = QPainterPath(); inner.addRect(self.rect)
        p.fillPath(outside.subtracted(inner), QColor(0, 0, 0, 120))
        p.setPen(QPen(QColor("white"), 0, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(self.rect)
        hs = self._hs()
        p.setPen(QPen(QColor("#1a73e8"), 0))
        p.setBrush(QColor("white"))
        for pt in rect_handle_points(self.rect).values():
            p.drawRect(QRectF(pt.x() - hs / 2, pt.y() - hs / 2, hs, hs))

    def mousePressEvent(self, e):
        self._handle = self.handle_at(e.pos())
        if self._handle:
            e.accept()
            return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._handle:
            self.prepareGeometryChange()
            self.rect = move_rect_handle(self.rect, self._handle, e.pos(), 4)
            self.update()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self._handle = None
        super().mouseReleaseEvent(e)

    def hoverMoveEvent(self, e):
        k = self.handle_at(e.pos())
        self.setCursor(HANDLE_CURSORS[k] if k else Qt.CursorShape.SizeAllCursor)


def checker_brush() -> QBrush:
    """Subtle light checkerboard shown behind transparent canvas pixels."""
    pm = QPixmap(20, 20)
    pm.fill(QColor("#ffffff"))
    p = QPainter(pm)
    p.fillRect(0, 0, 10, 10, QColor("#e6e6e6"))
    p.fillRect(10, 10, 10, 10, QColor("#e6e6e6"))
    p.end()
    return QBrush(pm)


def _erase_segment(img: QImage, a: QPointF, b: QPointF, shape: str, size: float, color: QColor) -> None:
    """Erase along segment a -> b onto *img* (transparent if color alpha == 0)."""
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, shape == "circle")
    transparent = (color.alpha() == 0)
    p.setCompositionMode(
        QPainter.CompositionMode.CompositionMode_Clear if transparent
        else QPainter.CompositionMode.CompositionMode_Source
    )
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(0, 0, 0, 0) if transparent else color)
    dist = math.hypot(b.x() - a.x(), b.y() - a.y())
    step = max(1.0, size * 0.2)
    n = max(1, int(dist / step))
    r = max(1.0, size / 2.0)
    for i in range(n + 1):
        t = i / n
        cx = a.x() + (b.x() - a.x()) * t
        cy = a.y() + (b.y() - a.y()) * t
        if shape == "square":
            p.drawRect(QRectF(cx - r, cy - r, size, size))
        else:
            p.drawEllipse(QPointF(cx, cy), r, r)
    p.end()


# ---------------------------------------------------------------- scene
class CanvasScene(QGraphicsScene):
    document_changed = pyqtSignal()
    defaults_changed = pyqtSignal(dict)
    tool_changed = pyqtSignal(str)
    text_edit_requested = pyqtSignal(str)
    item_created = pyqtSignal(str)
    item_activated = pyqtSignal(str)     # v3.3: floating item clicked / newly drawn -> pin edit box
    item_drag_state = pyqtSignal(bool)   # #28: True while dragging/resizing a floating object, False on drop
    deselect_requested = pyqtSignal()    # v3.3: first click on empty canvas while something is selected
    item_hovered = pyqtSignal(object)         # AnnotationItem | None
    status_message = pyqtSignal(str)

    def __init__(self, image: QImage, defaults: dict | None = None, parent=None):
        super().__init__(parent)
        self.undo_stack = QUndoStack(self)
        self.base_image = effects.to_argb(QImage(image))
        self.defaults = {
            "stroke": "#FFE53935", "fill": "#00000000", "fill_tool_color": "#FFE53935",
            "text_color": "#FFE53935", "callout_fill": "#FFFFFFFF", "highlight": "#FFFFEB3B",
            "highlight_opacity": 0.45, "width": 4.0, "font_size": 18, "font_family": "Sans Serif",
            "text_bold": False, "text_italic": False, "text_underline": False,
            "text_outline_enabled": False, "text_outline_color": "#FFFFFFFF",
            "text_outline_width": 2.0, "text_shadow": False,
            "text_curved": False, "text_taper": 0,
            # Per-element remembered defaults
            "arrow_color": "#FFE53935", "arrow_width": 4.0, "arrow_line_style": "solid",
            "arrow_start_cap": "none", "arrow_end_cap": "filled", "arrow_curved": False, "arrow_shadow": False,
            "line_color": "#FFE53935", "line_width": 4.0, "line_style": "solid", "line_shadow": False,
            "shape_kind": "rect", "shape_stroke": "#FFE53935", "shape_fill": "#00000000",
            "shape_width": 4.0, "shape_shadow": False, "shape_line_style": "solid",
            "callout_style": "rounded", "callout_stroke": "#FFE53935", "callout_width": 3.0,
            "callout_shadow": False, "callout_text_color": "#FF202124",
            "callout_font_family": "Sans Serif", "callout_font_size": 18, "callout_bold": False, "callout_italic": False, "callout_underline": False,
            "step_shape": "circle", "step_fill": "#FFE53935", "step_border_color": "#FFFFFFFF",
            "step_border_width": 2.0, "step_font_family": "Sans Serif", "step_font_size": 20,
            "step_shadow": False, "step_text_color": "#FFFFFFFF", "step_size": 38.0,
            "callout_w": 200.0, "callout_h": 88.0,
            "draw_mode": "float", "draw_color": "#FFE53935", "draw_width": 6.0,
            "draw_texture": "smooth", "draw_shadow": False,
            "erase_shape": "circle", "erase_width": 24.0, "erase_color": "#00000000",
            "canvas_bg": "#00000000",
            "blur_mode": "gaussian", "blur_strength": 10,
            "cutout_orientation": "horizontal", "cutout_edge": "smooth", "cutout_gap": False,
        }
        if defaults:
            self.defaults.update(defaults)
        self.step_counter = 1
        self.exporting = False
        self.tool = "select"
        self.crop_overlay: CropOverlay | None = None
        self.cutout_overlay: CutOutOverlay | None = None
        self.marquee: SelectionMarquee | None = None
        self._marquee_start: QPointF | None = None
        self._creating: AnnotationItem | None = None
        self._create_start = QPointF()
        self._crop_start = None
        self._press_state: dict = {}
        self._press_index = -1
        self._select_like_press = False   # press on a floating item while another tool is active
        # Flat Draw / Erase active stroke state
        self._raster_before: dict | None = None
        self._flat_points: list[QPointF] = []
        self._flat_seed: int = 1
        self._erase_last: QPointF | None = None

        self.bg_item = QGraphicsRectItem()
        self.bg_item.setBrush(checker_brush())
        self.bg_item.setPen(QPen(QColor(0, 0, 0, 70), 0))
        self.bg_item.setZValue(-2000)
        self.addItem(self.bg_item)
        self.pixmap_item = QGraphicsPixmapItem()
        self.pixmap_item.setZValue(-1000)
        self.pixmap_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self.addItem(self.pixmap_item)
        self.preview = QGraphicsRectItem()
        pen = QPen(QColor("#1a73e8"), 0, Qt.PenStyle.DashLine)
        self.preview.setPen(pen)
        self.preview.setBrush(QColor(26, 115, 232, 30))
        self.preview.setZValue(999_000)
        self.preview.hide()
        self.addItem(self.preview)
        self.preview_label = QGraphicsSimpleTextItem()
        self.preview_label.setBrush(QColor("#1a73e8"))
        self.preview_label.setZValue(999_001)
        self.preview_label.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
        self.preview_label.hide()
        self.addItem(self.preview_label)
        self._hovered_edge: str | None = None
        self._dragging_canvas_handle: CanvasHandle | None = None
        self._lifted_drag_item: ImageItem | None = None
        self._lifted_drag_offset: QPointF = QPointF()
        self._lifted_drag_start_pos: tuple[float, float] | None = None
        self._dragging_item: bool = False
        self._inline_handle_item: AnnotationItem | None = None
        self._edge_highlight = QGraphicsPathItem()
        ep = QPen(QColor("#1a73e8"), 3.0)
        ep.setCosmetic(True)
        self._edge_highlight.setPen(ep)
        self._edge_highlight.setBrush(QBrush(Qt.BrushStyle.NoBrush))
        self._edge_highlight.setZValue(999_500)
        self._edge_highlight.hide()
        self.addItem(self._edge_highlight)
        self.handles = {k: CanvasHandle(self, k) for k in ("tl", "t", "tr", "r", "br", "b", "bl", "l")}
        for h in self.handles.values():
            self.addItem(h)
        self._refresh_base()
        # F5: Incremental undo history snapshots (never replays undo_stack.setIndex)
        self._history_max_steps = 15
        self._history_snaps: list[dict] = [self.snapshot()]
        self._history_cmds: list[object] = [None]
        self._history_idx: int = 0
        self._last_undo_index: int = 0
        self.undo_stack.indexChanged.connect(self._on_undo_index_changed)
        self._expanding_group_sel = False
        self.selectionChanged.connect(self._expand_selection_to_groups)

    # ---------------------------------------------------------- hover hooks
    def on_item_hover_enter(self, item: AnnotationItem):
        if self._creating is not None or self._marquee_start is not None or self._raster_before is not None:
            return
        if self.tool in ("cutout", "crop"):
            return
        self.item_hovered.emit(item)

    def on_item_hover_leave(self, item: AnnotationItem):
        self.item_hovered.emit(None)

    def on_item_handle_moved(self, item: AnnotationItem):
        """G3/G7: Keep inline editor and hover popup synced live while dragging resize/curve handles."""
        view = self.views()[0] if self.views() else None
        if view is None:
            return
        ed = getattr(view, "_inline_editor", None)
        if ed is not None and getattr(view, "_inline_uid", None) == item.uid:
            if isinstance(item, TextItem) and not item.curved and not getattr(item, "auto_fit", False):
                ed._min_box_rect = QRectF(item.rect)
            ed.sync_from_item(item, set_text=False)
        hp = getattr(view, "hover_popup", None)
        if hp is not None and hp.isVisible() and hp.item_uid == item.uid:
            hp._position_near(item)

    def is_interacting(self) -> bool:
        """F5: True while a drag, resize, draw, or marquee gesture is in progress."""
        return bool(
            self._dragging_item
            or self._lifted_drag_item is not None
            or self._dragging_canvas_handle is not None
            or self._creating is not None
            or self._marquee_start is not None
            or self._raster_before is not None
        )

    # ---------------------------------------------------------- queries
    def doc_rect(self) -> QRectF:
        return QRectF(0, 0, self.base_image.width(), self.base_image.height())

    def annotation_items(self) -> list[AnnotationItem]:
        items = [i for i in self.items() if isinstance(i, AnnotationItem)]
        return sorted(items, key=lambda i: i.zValue())

    def selected_annotations(self) -> list[AnnotationItem]:
        return [i for i in self.annotation_items() if i.isSelected()]

    def item_by_uid(self, uid: str):
        for i in self.items():
            if isinstance(i, AnnotationItem) and i.uid == uid:
                return i
        return None

    def elements(self) -> list[dict]:
        return [i.to_dict() for i in self.annotation_items()]

    def next_z(self) -> float:
        zs = [i.zValue() for i in self.annotation_items()]
        return (max(zs) + 1) if zs else 1.0

    # ---------------------------------------------------------- state
    def _refresh_base(self):
        self.pixmap_item.setPixmap(QPixmap.fromImage(self.base_image))
        d = self.doc_rect()
        self.bg_item.setRect(d)
        for k, pt in rect_handle_points(d).items():
            self.handles[k].setPos(pt)
        if self.crop_overlay is not None:
            self.crop_overlay.set_scene_rect(d)
        self.hide_resize_preview()
        self.set_hovered_canvas_edge(None)
        self._dragging_canvas_handle = None
        for h in self.handles.values():
            h._start = None
            h._current = None
            h._hovered = False
            h.update()
        m = max(400.0, max(d.width(), d.height()) * 0.5)
        self.setSceneRect(d.adjusted(-m, -m, m, m))
        for it in self.annotation_items():
            it.update()
        self.update()
        for v in self.views():
            v.viewport().update()

    def canvas_edge_at(self, pos: QPointF) -> str | None:
        """Return the canvas border handle key ('tl','t','tr','r','br','b','bl','l')
        when *pos* is within ~10 screen pixels of the canvas edge/corner (zoom-independent)."""
        if self.tool != "select":
            return None
        d = self.doc_rect()
        scale = 1.0
        if self.views():
            scale = max(0.05, self.views()[0].transform().m11())
        tol = 10.0 / scale
        ctol = tol * 1.25
        # Check corners first
        for key, pt in (("tl", d.topLeft()), ("tr", d.topRight()),
                        ("bl", d.bottomLeft()), ("br", d.bottomRight())):
            if abs(pos.x() - pt.x()) <= ctol and abs(pos.y() - pt.y()) <= ctol:
                return key
        # Check edges
        if abs(pos.x() - d.left()) <= tol and (d.top() - tol) <= pos.y() <= (d.bottom() + tol):
            return "l"
        if abs(pos.x() - d.right()) <= tol and (d.top() - tol) <= pos.y() <= (d.bottom() + tol):
            return "r"
        if abs(pos.y() - d.top()) <= tol and (d.left() - tol) <= pos.x() <= (d.right() + tol):
            return "t"
        if abs(pos.y() - d.bottom()) <= tol and (d.left() - tol) <= pos.x() <= (d.right() + tol):
            return "b"
        return None

    def set_hovered_canvas_edge(self, key: str | None) -> None:
        if key == self._hovered_edge:
            return
        self._hovered_edge = key
        if not key or self.tool != "select":
            self._edge_highlight.hide()
            return
        d = self.doc_rect()
        path = QPainterPath()
        if "l" in key:
            path.moveTo(d.topLeft()); path.lineTo(d.bottomLeft())
        if "r" in key:
            path.moveTo(d.topRight()); path.lineTo(d.bottomRight())
        if "t" in key:
            path.moveTo(d.topLeft()); path.lineTo(d.topRight())
        if "b" in key:
            path.moveTo(d.bottomLeft()); path.lineTo(d.bottomRight())
        self._edge_highlight.setPath(path)
        self._edge_highlight.show()

    def snapshot(self) -> dict:
        return {"image": QImage(self.base_image), "items": self.elements(), "step": self.step_counter}

    def _on_undo_index_changed(self, new_idx: int) -> None:
        """F5: Record incremental snapshots as commands are pushed/undone/redone (no setIndex replay)."""
        delta = int(new_idx) - self._last_undo_index
        self._last_undo_index = int(new_idx)
        if delta == 0:
            return
        if delta < 0:
            self._history_idx = max(0, self._history_idx + delta)
            return
        # delta > 0: distinguish Redo of an existing recorded command vs Push of a new command
        next_pos = self._history_idx + delta
        cmd = self.undo_stack.command(new_idx - 1) if new_idx > 0 else None
        if 0 <= next_pos < len(self._history_cmds) and self._history_cmds[next_pos] is cmd:
            self._history_idx = next_pos
            return
        # New command pushed: discard any redo tail and append the new post-action snapshot
        self._history_snaps = self._history_snaps[:self._history_idx + 1]
        self._history_cmds = self._history_cmds[:self._history_idx + 1]
        self._history_snaps.append(self.snapshot())
        self._history_cmds.append(cmd)
        cap = self._history_max_steps + 1
        if len(self._history_snaps) > cap:
            trim = len(self._history_snaps) - cap
            self._history_snaps = self._history_snaps[trim:]
            self._history_cmds = self._history_cmds[trim:]
        self._history_idx = len(self._history_snaps) - 1

    def _update_current_history_snapshot(self) -> None:
        """F5: Update the latest recorded snapshot in place when a command merges (e.g. nudges)."""
        if 0 <= self._history_idx < len(self._history_snaps):
            self._history_snaps[self._history_idx] = self.snapshot()

    def export_undo_history(self, max_steps: int = 15) -> tuple[list[dict], int]:
        """#10/F5: Return incrementally recorded undo snapshots without ever calling setIndex()."""
        if not self._history_snaps:
            return [self.snapshot()], 0
        snaps = list(self._history_snaps)
        idx = max(0, min(len(snaps) - 1, self._history_idx))
        cap = max(1, int(max_steps)) + 1
        if len(snaps) > cap:
            trim = len(snaps) - cap
            snaps = snaps[trim:]
            idx = max(0, idx - trim)
        return snaps, idx

    def load_undo_history(self, snapshots: list[dict], index: int) -> None:
        """#10/F5: Populate the undo stack from persisted snapshots so Ctrl+Z undoes across restarts."""
        if not snapshots or len(snapshots) < 2:
            return
        self.blockSignals(True)
        self.undo_stack.blockSignals(True)
        try:
            self.undo_stack.clear()
            self.restore(snapshots[0])
            for i in range(len(snapshots) - 1):
                self.undo_stack.push(SnapshotCommand(self, snapshots[i], snapshots[i + 1], f"Edit {i + 1}"))
            target = max(0, min(len(snapshots) - 1, int(index)))
            self.undo_stack.setIndex(target)
            self.undo_stack.setClean()
            self._history_snaps = list(snapshots)
            self._history_cmds = [None] + [self.undo_stack.command(i) for i in range(self.undo_stack.count())]
            self._history_idx = target
            self._last_undo_index = target
        finally:
            self.undo_stack.blockSignals(False)
            self.blockSignals(False)
        self._refresh_base()

    def restore(self, state: dict):
        self.hide_resize_preview()
        self.clear_marquee()
        self._marquee_start = None
        self._dragging_canvas_handle = None
        self.clearSelection()
        for it in self.annotation_items():
            self.removeItem(it)
        self.base_image = state["image"]
        for d in state["items"]:
            self.addItem(item_from_dict(d))
        self.step_counter = state["step"]
        self._refresh_base()
        self.document_changed.emit()

    def load_elements(self, elements: list[dict]):
        for d in elements or []:
            self.addItem(item_from_dict(d))
        steps = [d.get("number", 0) for d in elements or [] if d.get("kind") == "step"]
        self.step_counter = (max(steps) + 1) if steps else 1
        if self.undo_stack.count() == 0:
            self._history_snaps = [self.snapshot()]
            self._history_cmds = [None]
            self._history_idx = 0
            self._last_undo_index = 0

    # ---------------------------------------------------------- remember settings
    def _remember_item_settings(self, d: dict) -> None:
        """Retain the last-edited settings for every drawing element type."""
        k = d.get("kind")
        df = self.defaults
        if k == "step":
            df["step_shape"] = d.get("step_shape", df["step_shape"])
            df["step_fill"] = d.get("fill", df["step_fill"])
            df["step_border_color"] = d.get("stroke", df["step_border_color"])
            df["step_border_width"] = float(d.get("width", df["step_border_width"]))
            df["step_font_family"] = d.get("font_family", df["step_font_family"])
            df["step_font_size"] = int(d.get("font_size", df["step_font_size"]))
            df["step_text_color"] = d.get("text_color", df.get("step_text_color", "#FFFFFFFF"))
            df["step_shadow"] = bool(d.get("shadow", df["step_shadow"]))
            df["step_bold"] = bool(d.get("bold", df.get("step_bold", True)))
            df["step_italic"] = bool(d.get("italic", df.get("step_italic", False)))
            df["step_underline"] = bool(d.get("underline", df.get("step_underline", False)))
            if d.get("rect"):
                df["step_size"] = float(max(d["rect"][2], d["rect"][3]))
        elif k == "arrow":
            df["arrow_color"] = d.get("stroke", df["arrow_color"])
            df["arrow_width"] = float(d.get("width", df["arrow_width"]))
            df["arrow_line_style"] = d.get("line_style", df["arrow_line_style"])
            df["arrow_start_cap"] = d.get("start_cap", df["arrow_start_cap"])
            df["arrow_end_cap"] = d.get("end_cap", df["arrow_end_cap"])
            df["arrow_curved"] = bool(d.get("curved", df["arrow_curved"]))
            df["arrow_shadow"] = bool(d.get("shadow", df["arrow_shadow"]))
        elif k == "line":
            df["line_color"] = d.get("stroke", df["line_color"])
            df["line_width"] = float(d.get("width", df["line_width"]))
            df["line_style"] = d.get("line_style", df["line_style"])
            df["line_shadow"] = bool(d.get("shadow", df["line_shadow"]))
        elif k == "callout":
            df["callout_style"] = d.get("callout_style", df["callout_style"])
            df["callout_stroke"] = d.get("stroke", df["callout_stroke"])
            df["callout_fill"] = d.get("fill", df["callout_fill"])
            df["callout_width"] = float(d.get("width", df["callout_width"]))
            df["callout_shadow"] = bool(d.get("shadow", df["callout_shadow"]))
            df["callout_text_color"] = d.get("text_color", df["callout_text_color"])
            df["callout_font_family"] = d.get("font_family", df["callout_font_family"])
            df["callout_font_size"] = int(d.get("font_size", df["callout_font_size"]))
            df["callout_bold"] = bool(d.get("bold", df["callout_bold"]))
            df["callout_italic"] = bool(d.get("italic", df.get("callout_italic", False)))
            df["callout_underline"] = bool(d.get("underline", df.get("callout_underline", False)))
            if d.get("rect"):
                df["callout_w"] = float(d["rect"][2])
                df["callout_h"] = float(d["rect"][3])
        elif k in ("rect", "rounded_rect", "ellipse", "diamond", "triangle"):
            df["shape_kind"] = k
            df["shape_stroke"] = d.get("stroke", df["shape_stroke"])
            df["shape_fill"] = d.get("fill", df["shape_fill"])
            df["shape_width"] = float(d.get("width", df["shape_width"]))
            df["shape_shadow"] = bool(d.get("shadow", df["shape_shadow"]))
            df["shape_line_style"] = d.get("line_style", df.get("shape_line_style", "solid"))
        elif k == "text":
            df["text_color"] = d.get("text_color", df["text_color"])
            df["font_family"] = d.get("font_family", df["font_family"])
            df["font_size"] = int(d.get("font_size", df["font_size"]))
            df["text_bold"] = bool(d.get("bold", df["text_bold"]))
            df["text_italic"] = bool(d.get("italic", df["text_italic"]))
            df["text_underline"] = bool(d.get("underline", df["text_underline"]))
            df["text_outline_enabled"] = bool(d.get("outline_enabled", df["text_outline_enabled"]))
            df["text_outline_color"] = d.get("outline_color", df["text_outline_color"])
            df["text_outline_width"] = float(d.get("outline_width", df["text_outline_width"]))
            df["text_shadow"] = bool(d.get("shadow", df["text_shadow"]))
            df["text_curved"] = bool(d.get("curved", df.get("text_curved", False)))
            df["text_taper"] = int(d.get("taper", df.get("text_taper", 0)))
        elif k == "highlight":
            df["highlight"] = d.get("fill", df["highlight"])
            df["highlight_opacity"] = float(d.get("opacity", df["highlight_opacity"]))
        elif k == "blur":
            df["blur_mode"] = d.get("mode", df["blur_mode"])
            df["blur_strength"] = int(d.get("strength", df["blur_strength"]))
        elif k == "freehand":
            df["draw_color"] = d.get("stroke", df["draw_color"])
            df["draw_width"] = float(d.get("width", df["draw_width"]))
            df["draw_texture"] = d.get("texture", df["draw_texture"])
            df["draw_shadow"] = bool(d.get("shadow", df["draw_shadow"]))
        self.defaults_changed.emit(dict(df))

    # ---------------------------------------------------------- marquee
    def set_marquee(self, rect: QRectF):
        self.clear_marquee()
        self.marquee = SelectionMarquee(rect)
        self.addItem(self.marquee)

    def clear_marquee(self):
        if self.marquee is not None:
            self.removeItem(self.marquee)
            self.marquee = None
            self.selectionChanged.emit()

    def clear_marquee_area(self) -> bool:
        """Clear the pixels inside the active selection marquee on the base image."""
        if self.marquee is None:
            return False
        r = self.marquee.scene_rect().toAlignedRect().intersected(self.doc_rect().toRect())
        if r.isEmpty():
            self.clear_marquee()
            return False
        before = self.snapshot()
        img = effects.to_argb(self.base_image)
        p = QPainter(img)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        p.fillRect(r, Qt.GlobalColor.transparent)
        p.end()
        after = {"image": img, "items": before["items"], "step": before["step"]}
        self.clear_marquee()
        self.undo_stack.push(SnapshotCommand(self, before, after, "Clear Selection"))
        self.status_message.emit(f"Cleared selection ({r.width()} x {r.height()})")
        return True

    def lift_marquee_to_floating(self) -> ImageItem | None:
        """#27: Lift the pixels inside the active marquee as a floating ImageItem and clear the vacated area."""
        if self.marquee is None:
            return None
        r = self.marquee.scene_rect().toAlignedRect().intersected(self.doc_rect().toRect())
        if r.isEmpty():
            self.clear_marquee()
            return None
        before = self.snapshot()
        piece = effects.to_argb(self.base_image.copy(r))
        cleared = effects.to_argb(self.base_image)
        p = QPainter(cleared)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        p.fillRect(r, Qt.GlobalColor.transparent)
        p.end()
        it = ImageItem(piece)
        it.pasted = True
        it.setPos(float(r.left()), float(r.top()))
        it.setZValue(self.next_z())
        d = it.to_dict()
        after = {"image": cleared, "items": before["items"] + [d], "step": before["step"]}
        self.clear_marquee()
        self.undo_stack.push(SnapshotCommand(self, before, after, "Lift Selection"))
        self.clearSelection()
        lifted = self.item_by_uid(d["uid"])
        if lifted is not None:
            lifted.setSelected(True)
        self.status_message.emit(f"Lifted selection ({r.width()} x {r.height()})")
        return lifted

    def copy_marquee_to_clipboard(self) -> bool:
        if self.marquee is None:
            return False
        r = self.marquee.scene_rect().toAlignedRect().intersected(self.doc_rect().toRect())
        if r.isEmpty():
            return False
        comp = self.render_composite()
        sub = comp.copy(r)
        copy_image_to_clipboard(sub)
        self.status_message.emit(f"Copied selection ({r.width()} x {r.height()}) to clipboard")
        return True

    def render_items_only(self, items) -> tuple[QImage, QRectF]:
        """Render *items* alone onto a tight transparent image (padding for stroke/shadow)."""
        items = list(items)
        bounds = QRectF()
        for it in items:
            r = it.sceneBoundingRect()
            bounds = QRectF(r) if bounds.isNull() else bounds.united(r)
        bounds = bounds.adjusted(-4, -4, 4, 4)
        w = max(1, int(math.ceil(bounds.width())))
        h = max(1, int(math.ceil(bounds.height())))
        img = effects.new_image(w, h)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.translate(-bounds.left(), -bounds.top())
        self.exporting = True
        try:
            for it in sorted(items, key=lambda i: i.zValue()):
                p.save()
                p.setTransform(it.sceneTransform(), True)
                it.paint(p, QStyleOptionGraphicsItem(), None)
                p.restore()
        finally:
            self.exporting = False
            p.end()
        return img, bounds

    def copy_selected_items_to_clipboard(self) -> bool:
        """Copy only the selected floating element(s) (transparent PNG + Squibild item data)."""
        sel = self.selected_annotations()
        if not sel:
            return False
        img, bounds = self.render_items_only(sel)
        dicts = []
        for it in sorted(sel, key=lambda i: i.zValue()):
            d = it.to_dict()
            d["x"] = float(d["x"]) - bounds.left()
            d["y"] = float(d["y"]) - bounds.top()
            dicts.append(d)
        argb = img.convertToFormat(QImage.Format.Format_ARGB32)
        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        argb.save(buf, "PNG")
        mime = QMimeData()
        mime.setImageData(argb)
        mime.setData("image/png", ba)
        mime.setData(SNAGPAK_ITEMS_MIME, QByteArray(json.dumps({"items": dicts}).encode("utf-8")))
        QApplication.clipboard().setMimeData(mime)
        self.status_message.emit(
            f"Copied {len(sel)} floating element{'s' if len(sel) != 1 else ''} to clipboard")
        return True

    def paste_snagpak_items(self, dicts: list[dict], pos: QPointF | None = None) -> list[str]:
        """Insert serialized floating elements with fresh UIDs; select them."""
        if not dicts:
            return []
        new_dicts = []
        z = self.next_z()
        group_map: dict[str, str] = {}
        for n, src in enumerate(sorted(dicts, key=lambda d: float(d.get("z", 0.0)))):
            d = dict(src)
            d["uid"] = uuid.uuid4().hex
            d["z"] = z + n
            old_gid = d.get("group_id")
            if old_gid:
                if old_gid not in group_map:
                    group_map[old_gid] = uuid.uuid4().hex[:12]
                d["group_id"] = group_map[old_gid]
            new_dicts.append(d)
        if pos is not None:
            dx, dy = pos.x(), pos.y()
        else:
            dx = dy = 16.0
        for d in new_dicts:
            d["x"] = float(d.get("x", 0.0)) + dx
            d["y"] = float(d.get("y", 0.0)) + dy
        uids = self.add_items(new_dicts, "Paste Elements")
        self.clear_marquee()
        self.clearSelection()
        for u in uids:
            it = self.item_by_uid(u)
            if it is not None:
                it.setSelected(True)
        if uids and self.tool != "select":
            self._activation_keep_select = False
            self.item_activated.emit(uids[-1])
        self.status_message.emit(f"Pasted {len(uids)} floating element{'s' if len(uids) != 1 else ''}")
        return uids

    def confirm_expand_canvas(self, img_w: int, img_h: int, canvas_w: int, canvas_h: int,
                              what: str = "The pasted image") -> bool:
        """Ask the user whether to expand the canvas when an image/element is larger than the canvas."""
        parent = self.views()[0] if self.views() else None
        if parent is None:
            return False
        ans = QMessageBox.question(
            parent,
            "Expand Canvas?",
            f"{what} ({img_w} × {img_h}) is larger than the current canvas "
            f"({canvas_w} × {canvas_h}).\n\nExpand the canvas to fit?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        return ans == QMessageBox.StandardButton.Yes

    def confirm_expand_on_paste(self, img_w: int, img_h: int, canvas_w: int, canvas_h: int) -> bool:
        """Ask the user whether to expand the canvas when a pasted image is larger than the canvas."""
        return self.confirm_expand_canvas(img_w, img_h, canvas_w, canvas_h, what="The pasted image")

    def paste_from_clipboard(self, pos: QPointF | None = None, ask_expand: bool = True) -> str | None:
        items = clipboard_snagpak_items()
        if items:
            uids = self.paste_snagpak_items(items, pos)
            return uids[0] if uids else None
        img = clipboard_image()
        if img is None:
            return None
        d = self.doc_rect()
        expanded = False
        if ask_expand and (img.width() > d.width() or img.height() > d.height()):
            if self.confirm_expand_on_paste(img.width(), img.height(), int(d.width()), int(d.height())):
                new_w = max(int(d.width()), img.width())
                new_h = max(int(d.height()), img.height())
                self.resize_canvas(new_w, new_h, anchor=(0.5, 0.5))
                d = self.doc_rect()
                expanded = True
        it = ImageItem(img)
        it.pasted = True
        if pos is None or expanded:
            if not expanded and self.marquee is not None:
                pos = self.marquee.scene_rect().topLeft() + QPointF(16, 16)
            else:
                pos = QPointF(max(0.0, (d.width() - img.width()) / 2.0),
                              max(0.0, (d.height() - img.height()) / 2.0))
        it.setPos(pos)
        it.setZValue(self.next_z())
        d = it.to_dict()
        uid = self.add_items([d], "Paste Image")[0]
        self.clear_marquee()
        self.clearSelection()
        added = self.item_by_uid(uid)
        if added is not None:
            added.setSelected(True)
        self.status_message.emit(f"Pasted image ({img.width()} x {img.height()}) as editable layer")
        return uid

    def insert_image(self, image: QImage, center: QPointF | None = None, max_side: float = 128.0,
                     stamp_id: str | None = None, label: str = "Insert Image") -> str | None:
        """v3.4: add *image* as a floating ImageItem centered at *center* (scene coords).

        Large images are scaled down to fit the document; stamps start at *max_side*.
        """
        if image is None or image.isNull():
            return None
        img = effects.to_argb(image)
        it = ImageItem(img)
        d = self.doc_rect()
        w, h = float(img.width()), float(img.height())
        if stamp_id:
            k = max_side / max(w, h)
        else:
            k = min(1.0, (d.width() * 0.8) / max(1.0, w), (d.height() * 0.8) / max(1.0, h))
        w, h = max(8.0, w * k), max(8.0, h * k)
        if center is None:
            center = d.center()
        it.rect = QRectF(0, 0, w, h)
        it.setPos(center.x() - w / 2.0, center.y() - h / 2.0)
        it.setZValue(self.next_z())
        it.stamp_id = stamp_id
        it.lock_aspect = True
        dd = it.to_dict()
        uid = self.add_items([dd], label)[0]
        self._activate_created(uid)
        return uid

    # ---------------------------------------------------------- editing API
    def new_item_dict(self, kind: str, x: float, y: float, **geom) -> dict:
        df = self.defaults
        if kind == "draw":
            kind = "freehand"
        actual_kind = df.get("shape_kind", "rect") if kind == "rect" and not geom.get("_exact_kind") else kind
        if actual_kind not in KINDS:
            actual_kind = kind
        it = KINDS[actual_kind]()
        it.stroke = QColor(df["stroke"])
        it.pen_width = float(df["width"])
        it.font_size = int(df["font_size"])
        it.font_family = df["font_family"]

        if actual_kind == "arrow":
            it.stroke = QColor(df.get("arrow_color", df["stroke"]))
            it.pen_width = float(df.get("arrow_width", df["width"]))
            it.line_style = df.get("arrow_line_style", "solid")
            it.start_cap = df.get("arrow_start_cap", "none")
            it.end_cap = df.get("arrow_end_cap", "filled")
            it.curved = bool(df.get("arrow_curved", False))
            it.shadow = bool(df.get("arrow_shadow", False))
        elif actual_kind == "line":
            it.stroke = QColor(df.get("line_color", df["stroke"]))
            it.pen_width = float(df.get("line_width", df["width"]))
            it.line_style = df.get("line_style", "solid")
            it.shadow = bool(df.get("line_shadow", False))
        elif actual_kind == "freehand":
            it.stroke = QColor(df.get("draw_color", df["stroke"]))
            it.pen_width = float(df.get("draw_width", 6.0))
            it.texture = df.get("draw_texture", "smooth")
            it.shadow = bool(df.get("draw_shadow", False))
        elif actual_kind == "callout":
            it.callout_style = df.get("callout_style", "rounded")
            it.stroke = QColor(df.get("callout_stroke", df["stroke"]))
            it.fill = QColor(df.get("callout_fill", "#FFFFFFFF"))
            it.pen_width = float(df.get("callout_width", 3.0))
            it.shadow = bool(df.get("callout_shadow", False))
            it.text_color = QColor(df.get("callout_text_color", "#FF202124"))
            it.font_family = df.get("callout_font_family", df["font_family"])
            it.font_size = int(df.get("callout_font_size", df["font_size"]))
            it.bold = bool(df.get("callout_bold", False))
            it.italic = bool(df.get("callout_italic", False))
            it.underline = bool(df.get("callout_underline", False))
            it.rect = QRectF(0, 0, float(df.get("callout_w", 200.0)), float(df.get("callout_h", 88.0)))
            if "callout_text" in df:
                it.text = str(df["callout_text"])
        elif it.is_shape:
            it.stroke = QColor(df.get("shape_stroke", df["stroke"]))
            it.fill = QColor(df.get("shape_fill", df["fill"]))
            it.pen_width = float(df.get("shape_width", df["width"]))
            it.shadow = bool(df.get("shape_shadow", False))
            it.line_style = df.get("shape_line_style", "solid")
        elif actual_kind == "text":
            # F9: Always start new Text items with the default style + auto_fit (never retain last style)
            it.font_family = DEFAULT_TEXT_STYLE["font_family"]
            it.font_size = int(DEFAULT_TEXT_STYLE["font_size"])
            it.text_color = QColor(DEFAULT_TEXT_STYLE["text_color"])
            it.pen_width = 0
            it.bold = bool(DEFAULT_TEXT_STYLE["bold"])
            it.italic = bool(DEFAULT_TEXT_STYLE["italic"])
            it.underline = bool(DEFAULT_TEXT_STYLE["underline"])
            it.outline_enabled = bool(DEFAULT_TEXT_STYLE["outline_enabled"])
            it.outline_color = QColor(DEFAULT_TEXT_STYLE["outline_color"])
            it.outline_width = float(DEFAULT_TEXT_STYLE["outline_width"])
            it.shadow = bool(DEFAULT_TEXT_STYLE["shadow"])
            it.taper = int(DEFAULT_TEXT_STYLE["taper"])
            it.curved = bool(DEFAULT_TEXT_STYLE["curved"])
            it.auto_fit = True
        elif actual_kind == "highlight":
            it.fill = QColor(df["highlight"])
            it.opacity_value = float(df.get("highlight_opacity", 0.45))
            it.pen_width = 0
        elif actual_kind == "blur":
            it.mode = df["blur_mode"]
            it.strength = int(df["blur_strength"])
            it.pen_width = 0
        elif actual_kind == "step":
            it.number = self.step_counter
            it.text = format_step_label(self.step_counter, df.get("step_number_style", "numbers"))
            it.step_shape = df.get("step_shape", "circle")
            it.fill = QColor(df.get("step_fill", df["stroke"]))
            it.stroke = QColor(df.get("step_border_color", "#FFFFFFFF"))
            it.text_color = QColor(df.get("step_text_color", "#FFFFFFFF"))
            it.pen_width = float(df.get("step_border_width", 2.0))
            it.font_family = df.get("step_font_family", df["font_family"])
            it.font_size = int(df.get("step_font_size", 20))
            it.shadow = bool(df.get("step_shadow", False))
            dia = float(df.get("step_size") or max(34.0, float(it.font_size) * 1.9))
            it.rect = QRectF(0, 0, dia, dia)
            it.bold = bool(df.get("step_bold", True))
            it.italic = bool(df.get("step_italic", False))
            it.underline = bool(df.get("step_underline", False))

        it.setPos(x, y)
        it.setZValue(self.next_z())
        d = it.to_dict()
        geom = {k: v for k, v in geom.items() if k != "_exact_kind"}
        d.update(geom)
        return d

    def add_items(self, dicts: list[dict], text="Add Annotation") -> list[str]:
        steps = [d for d in dicts if d["kind"] == "step"]
        sb = self.step_counter
        sa = max([sb] + [int(d.get("number", 0)) + 1 for d in steps]) if steps else None
        self.undo_stack.push(AddItemsCommand(self, dicts, text, sb if steps else None, sa))
        return [d["uid"] for d in dicts]

    def add_annotation(self, kind: str, x: float, y: float, **geom) -> str:
        d = self.new_item_dict(kind, x, y, _exact_kind=True, **geom)
        return self.add_items([d], f"Add {KINDS[d['kind']].label}")[0]

    def replace_item_from_dict(self, item: AnnotationItem, after: dict, label: str = "Edit"):
        """G8: Replace *item* with a freshly deserialized instance from *after* so live state == persisted state."""
        self.clear_effect_preview()
        before = item.to_dict()
        if after == before:
            return item
        self.undo_stack.push(ReplaceItemCommand(self, before, after, label))
        self._remember_item_settings(after)
        return self.item_by_uid(after["uid"])

    def change_item_shape(self, item: AnnotationItem, new_kind: str, **extra) -> bool:
        if new_kind not in KINDS:
            return False
        before = item.to_dict()
        after = dict(before)
        after["kind"] = new_kind
        after.update(extra)
        if new_kind == "callout" and "tail" not in after:
            r = after.get("rect", [0, 0, 120, 80])
            after["tail"] = [r[0] + r[2] * 0.25, r[1] + r[3] + max(30.0, r[3] * 0.5)]
            if not after.get("text"):
                after["text"] = "Callout"
        if after == before:
            return False
        self.undo_stack.push(ReplaceItemCommand(self, before, after, f"Change Shape to {KINDS[new_kind].label}"))
        self._remember_item_settings(after)
        return True

    def delete_items(self, items):
        dicts = [i.to_dict() for i in items]
        if dicts:
            self.undo_stack.push(RemoveItemsCommand(self, dicts, "Delete"))

    def delete_selected(self):
        sel = self.selected_annotations()
        if sel:
            self.delete_items(sel)
        elif self.marquee is not None:
            self.clear_marquee_area()

    # ---------------------------------------------------------- G9: Group / Ungroup
    def group_members(self, group_id: str | None) -> list[AnnotationItem]:
        if not group_id:
            return []
        return [i for i in self.annotation_items() if getattr(i, "group_id", None) == group_id]

    def _expand_selection_to_groups(self) -> None:
        if getattr(self, "_expanding_group_sel", False):
            return
        sel = self.selected_annotations()
        gids = {i.group_id for i in sel if getattr(i, "group_id", None)}
        if not gids:
            return
        missing = [i for i in self.annotation_items() if i.group_id in gids and not i.isSelected()]
        if not missing:
            return
        self._expanding_group_sel = True
        try:
            for it in missing:
                it.setSelected(True)
        finally:
            self._expanding_group_sel = False

    def group_selected(self) -> str | None:
        """G9: Lock 2+ selected floating elements together as a single group (1 undo step)."""
        sel = self.selected_annotations()
        if len(sel) < 2:
            return None
        gid = uuid.uuid4().hex[:12]
        self.update_items(sel, "Group", group_id=gid)
        self.status_message.emit(f"Grouped {len(sel)} elements")
        return gid

    def ungroup_selected(self) -> bool:
        """G9: Dissolve the group(s) of the currently selected elements (1 undo step)."""
        sel = self.selected_annotations()
        gids = {i.group_id for i in sel if getattr(i, "group_id", None)}
        if not gids:
            return False
        members = [i for i in self.annotation_items() if i.group_id in gids]
        if not members:
            return False
        self.update_items(members, "Ungroup", group_id=None)
        self.status_message.emit(f"Ungrouped {len(members)} elements")
        return True

    def update_items(self, items, _label="Edit", **props):
        changes = []
        for it in items:
            before = it.to_dict()
            after = dict(before)
            after.update(props)
            if it.kind == "text":
                if props.get("auto_fit") is True and not getattr(it, "curved", False):
                    after["auto_fit"] = True
                    r_vals = after.get("rect")
                    r_box = QRectF(*r_vals) if r_vals and len(r_vals) == 4 else it.rect
                    after["font_size"] = it.compute_auto_fit_size(r_box, after.get("text", it.text))
                elif "font_size" in props and "auto_fit" not in props:
                    after["auto_fit"] = False
            if after != before:
                changes.append((before, after))
        if changes:
            self.undo_stack.push(ItemsStateCommand(self, changes, _label))
            self._remember_item_settings(changes[-1][1])
        return bool(changes)

    def move_items(self, items, dx: float, dy: float):
        moves = []
        for it in items:
            ox, oy = float(it.pos().x()), float(it.pos().y())
            nx, ny = ox + dx, oy + dy
            it.setPos(nx, ny)
            moves.append((it.uid, (ox, oy), (nx, ny)))
        if moves:
            self.undo_stack.push(MoveItemsCommand(self, moves, "Move", already_applied=True, mergeable=True))
            self.document_changed.emit()

    def set_item_text(self, uid: str, text: str):
        it = self.item_by_uid(uid)
        if it is not None:
            self.update_items([it], "Edit Text", text=text)

    # Floating elements always stay strictly above the base image (z -1000) and
    # the checker background (z -2000), and below overlays/handles (>= 900_000).
    BASE_Z = -1000.0
    OVERLAY_Z = 900_000.0

    def _reorder_selected(self, to_front: bool, text: str) -> bool:
        """Move the selected floating elements to the front (above every other
        floating element) or to the back (below every other floating element, but
        still above the base image), keeping their relative order. All floating
        z-values are renormalised to 1..N so they stay unique, positive and far
        from the base image / overlay z-values however often the user reorders."""
        items = self.annotation_items()  # ascending z
        sel = [i for i in items if i.isSelected()]
        if not sel:
            return False
        sel_ids = {id(i) for i in sel}
        others = [i for i in items if id(i) not in sel_ids]
        order = (others + sel) if to_front else (sel + others)
        if [id(i) for i in order] == [id(i) for i in items] and \
                all(i.zValue() == float(n + 1) for n, i in enumerate(items)):
            return False  # already there: no-op, no undo step
        changes = [(i.to_dict(), dict(i.to_dict(), z=float(n + 1))) for n, i in enumerate(order)]
        changes = [(b, a) for b, a in changes if b["z"] != a["z"]]
        if not changes:
            return False
        self.undo_stack.push(ItemsStateCommand(self, changes, text))
        return True

    def raise_selected(self) -> bool:
        return self._reorder_selected(True, "Bring to Front")

    def lower_selected(self) -> bool:
        return self._reorder_selected(False, "Send to Back")

    def reset_steps(self, value: int = 1):
        self.step_counter = value

    # ---------------------------------------------------------- canvas ops
    def canvas_fill(self) -> QColor:
        return QColor(self.defaults.get("canvas_bg", "#00000000"))

    def set_canvas_rect(self, rect: QRect, fill: QColor | None = None, text="Resize Canvas"):
        rect = QRect(rect).normalized()
        if rect.width() < 1 or rect.height() < 1:
            return False
        before = self.snapshot()
        img = effects.expand_canvas(self.base_image, rect, QColor(fill) if fill is not None else self.canvas_fill())
        return self._push_shifted(before, img, -rect.left(), -rect.top(), text)

    def _push_shifted(self, before, img, dx, dy, text):
        items = []
        for d in before["items"]:
            d = dict(d)
            d["x"] += dx
            d["y"] += dy
            items.append(d)
        after = {"image": img, "items": items, "step": before["step"]}
        self.undo_stack.push(SnapshotCommand(self, before, after, text))
        return True

    def resize_canvas(self, w: int, h: int, anchor=(0.5, 0.5), fill: QColor | None = None):
        r = effects.anchored_rect(self.base_image.width(), self.base_image.height(), w, h, anchor)
        return self.set_canvas_rect(r, fill, "Canvas Size")

    def pad_canvas(self, left=0, top=0, right=0, bottom=0, fill: QColor | None = None):
        W, H = self.base_image.width(), self.base_image.height()
        r = QRect(-left, -top, W + left + right, H + top + bottom)
        return self.set_canvas_rect(r, fill, "Canvas Padding")

    def crop(self, rect: QRect):
        r = QRect(rect).normalized().intersected(self.doc_rect().toRect())
        if r.isEmpty():
            return False
        return self.set_canvas_rect(r, text="Crop")

    def crop_to_selection(self) -> bool:
        """G1: Crop canvas to the active marquee rect (1 undo step), keeping visible elements in place."""
        if self.marquee is None:
            return False
        r = self.marquee.scene_rect().toAlignedRect().intersected(self.doc_rect().toRect())
        if r.isEmpty():
            self.clear_marquee()
            return False
        before = self.snapshot()
        img = effects.expand_canvas(self.base_image, r, self.canvas_fill())
        dx, dy = -r.left(), -r.top()
        new_canvas = QRectF(0.0, 0.0, float(r.width()), float(r.height()))
        kept_items = []
        for d in before["items"]:
            d2 = dict(d)
            d2["x"] = float(d2.get("x", 0.0)) + dx
            d2["y"] = float(d2.get("y", 0.0)) + dy
            try:
                tmp = item_from_dict(d2)
                srect = tmp.mapRectToScene(tmp.content_rect().normalized())
            except Exception:
                srect = QRectF(d2["x"], d2["y"], 1.0, 1.0)
            if srect.intersects(new_canvas):
                kept_items.append(d2)
        after = {"image": img, "items": kept_items, "step": before["step"]}
        self.clear_marquee()
        self.undo_stack.push(SnapshotCommand(self, before, after, "Crop to Selection"))
        self.status_message.emit(f"Cropped to selection ({r.width()} × {r.height()})")
        return True

    def _item_non_transparent_scene_bbox(self, it: AnnotationItem) -> QRect | None:
        """G8: Tight scene-coordinate bbox of actual non-transparent pixels for a floating item."""
        if not it.isVisible():
            return None
        if isinstance(it, ImageItem) and not it._image.isNull() and not it.item_effects:
            ib = effects.content_bbox(it._image)
            if ib is None:
                return None
            iw = max(1.0, float(it._image.width()))
            ih = max(1.0, float(it._image.height()))
            r = it.rect.normalized()
            sx = r.width() / iw
            sy = r.height() / ih
            local_r = QRectF(r.left() + ib.left() * sx, r.top() + ib.top() * sy,
                             ib.width() * sx, ib.height() * sy)
            return it.mapRectToScene(local_r).toAlignedRect()
        img, local_r = it._render_to_image()
        ib = effects.content_bbox(img)
        if ib is None:
            return None
        tight_local = QRectF(local_r.left() + ib.left(), local_r.top() + ib.top(),
                             float(ib.width()), float(ib.height()))
        return it.mapRectToScene(tight_local).toAlignedRect()

    def crop_to_content(self) -> bool:
        """#12 / G8: Trim empty/transparent margins around actual non-transparent base + visible item pixels."""
        bb = effects.content_bbox(self.base_image)
        for it in self.annotation_items():
            ib = self._item_non_transparent_scene_bbox(it)
            if ib is not None and not ib.isEmpty():
                bb = ib if bb is None else bb.united(ib)
        if bb is None:
            self.status_message.emit("Canvas is completely empty")
            return False
        doc = self.doc_rect().toRect()
        bb = bb.intersected(doc)
        if bb.isEmpty():
            self.status_message.emit("Canvas is completely empty")
            return False
        if bb == doc:
            self.status_message.emit("No empty or transparent space to trim")
            return False
        ok = self.set_canvas_rect(bb, text="Crop to Content")
        if ok:
            self.status_message.emit(f"Cropped to content ({bb.width()} × {bb.height()})")
        return ok

    def flood_fill_at(self, x: int, y: int, color: QColor | None = None, tolerance: int = 24) -> bool:
        if not (0 <= x < self.base_image.width() and 0 <= y < self.base_image.height()):
            return False
        c = QColor(color) if color is not None else QColor(self.defaults.get("fill_tool_color", "#FFE53935"))
        before = self.snapshot()
        filled = effects.flood_fill(self.base_image, int(x), int(y), c, tolerance=tolerance)
        after = {"image": filled, "items": before["items"], "step": before["step"]}
        self.undo_stack.push(SnapshotCommand(self, before, after, "Flood Fill"))
        return True

    def flat_draw_stroke(self, points: list[QPointF], color: QColor | None = None,
                         width: float | None = None, texture: str | None = None, seed: int = 42) -> bool:
        """Paint a freehand stroke directly onto the flattened base image (undoable)."""
        if not points:
            return False
        before = self.snapshot()
        img = QImage(self.base_image).copy()
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_freehand_stroke(
            p, points,
            QColor(color) if color is not None else QColor(self.defaults.get("draw_color", "#FFE53935")),
            float(width) if width is not None else float(self.defaults.get("draw_width", 6.0)),
            texture or self.defaults.get("draw_texture", "smooth"),
            seed,
        )
        p.end()
        after = {"image": img, "items": before["items"], "step": before["step"]}
        self.undo_stack.push(SnapshotCommand(self, before, after, "Flat Draw"))
        return True

    def erase_stroke(self, points: list[QPointF], shape: str | None = None,
                     size: float | None = None, color: QColor | None = None) -> bool:
        """Erase along *points* on the flattened base image ONLY (leaves floating items untouched)."""
        if not points:
            return False
        before = self.snapshot()
        img = QImage(self.base_image).copy()
        sh = shape or self.defaults.get("erase_shape", "circle")
        sz = float(size) if size is not None else float(self.defaults.get("erase_width", 24.0))
        col = QColor(color) if color is not None else QColor(self.defaults.get("erase_color", "#00000000"))
        if len(points) == 1:
            _erase_segment(img, points[0], points[0], sh, sz, col)
        else:
            for i in range(1, len(points)):
                _erase_segment(img, points[i - 1], points[i], sh, sz, col)
        after = {"image": img, "items": before["items"], "step": before["step"]}
        self.undo_stack.push(SnapshotCommand(self, before, after, "Erase"))
        return True

    def apply_cut_out(self, orientation: str, pos1: int, pos2: int, edge_style: str = "smooth",
                      gap: bool | None = None, gap_px: int = 12) -> bool:
        c1, c2 = sorted((int(pos1), int(pos2)))
        if c2 - c1 < 1:
            return False
        use_gap = bool(self.defaults.get("cutout_gap", False)) if gap is None else bool(gap)
        before = self.snapshot()
        img = effects.cut_out(self.base_image, orientation, c1, c2, edge_style, gap=use_gap, gap_px=gap_px)
        limit = self.base_image.height() if orientation == "horizontal" else self.base_image.width()
        eff_gap = max(1, int(gap_px)) if (use_gap and c1 > 0 and c2 < limit) else 0
        delta = (c2 - c1) - eff_gap
        new_items = []
        for d in before["items"]:
            d = dict(d)
            if orientation == "horizontal":
                if d["y"] >= c2:
                    d["y"] -= delta
                elif d["y"] > c1:
                    continue
            else:
                if d["x"] >= c2:
                    d["x"] -= delta
                elif d["x"] > c1:
                    continue
            new_items.append(d)
        after = {"image": img, "items": new_items, "step": before["step"]}
        self.undo_stack.push(SnapshotCommand(self, before, after, f"Cut Out ({orientation})"))
        return True

    def preview_effect(self, name: str, **kw) -> None:
        """#15: Non-destructive live preview of an effect on the selected item or base image."""
        self.clear_effect_preview()
        sel = self.selected_annotations()
        if len(sel) == 1:
            it = sel[0]
            self._effect_preview_state = ("item", it.uid, [dict(e) for e in it.item_effects])
            spec = {"name": name}
            for k, v in kw.items():
                spec[k] = v.name(QColor.NameFormat.HexArgb) if isinstance(v, QColor) else v
            it.prepareGeometryChange()
            it.item_effects = list(it.item_effects) + [spec]
            it.update()
            return
        fn = effects.EFFECTS.get(name)
        if fn is None:
            return
        self._effect_preview_state = ("base", QImage(self.base_image))
        out, _shift = fn(self.base_image, **kw)
        self.pixmap_item.setPixmap(QPixmap.fromImage(out))

    def clear_effect_preview(self) -> None:
        """Restore the canvas after a live effect preview."""
        st = getattr(self, "_effect_preview_state", None)
        if st is None:
            return
        self._effect_preview_state = None
        if st[0] == "item":
            _, uid, old_effs = st
            it = self.item_by_uid(uid)
            if it is not None:
                it.prepareGeometryChange()
                it.item_effects = old_effs
                it.update()
        elif st[0] == "base":
            self.pixmap_item.setPixmap(QPixmap.fromImage(self.base_image))

    def apply_effect(self, name: str, **kw):
        self.clear_effect_preview()
        """Apply effect to the single selected item if one is selected, else whole image."""
        sel = self.selected_annotations()
        if len(sel) == 1:
            it = sel[0]
            if name == "opacity":
                op = max(0.0, min(1.0, float(kw.get("opacity", 0.5))))
                return self.update_items([it], "Item Opacity", opacity=op)
            spec = {"name": name}
            for k, v in kw.items():
                spec[k] = v.name(QColor.NameFormat.HexArgb) if isinstance(v, QColor) else v
            new_fx = [dict(e) for e in it.item_effects] + [spec]
            return self.update_items([it], f"Item {name.replace('_', ' ').title()}", item_effects=new_fx)
        fn = effects.EFFECTS[name]
        before = self.snapshot()
        img, shift = fn(self.base_image, **kw)
        return self._push_shifted(before, img, shift.x(), shift.y(), name.replace("_", " ").title())

    def render_items_onto(self, img: QImage, items):
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.exporting = True
        try:
            for it in sorted(items, key=lambda i: i.zValue()):
                p.save()
                p.setTransform(it.sceneTransform())
                it.paint(p, QStyleOptionGraphicsItem(), None)
                p.restore()
        finally:
            self.exporting = False
            p.end()

    def render_composite(self) -> QImage:
        img = QImage(self.base_image).copy()
        self.render_items_onto(img, self.annotation_items())
        return img

    def flatten(self, items=None) -> bool:
        targets = list(items) if items is not None else self.annotation_items()
        if not targets:
            return False
        before = self.snapshot()
        img = QImage(self.base_image).copy()
        self.render_items_onto(img, targets)
        uids = {t.uid for t in targets}
        after = {"image": img, "items": [d for d in before["items"] if d["uid"] not in uids],
                 "step": before["step"]}
        text = "Flatten All" if items is None else "Flatten Selected"
        self.undo_stack.push(SnapshotCommand(self, before, after, text))
        return True

    def flatten_selected(self) -> bool:
        sel = self.selected_annotations()
        return self.flatten(sel) if sel else False

    # ---------------------------------------------------------- previews
    def show_resize_preview(self, r: QRectF):
        self.preview.setRect(r)
        self.preview.show()
        self.preview_label.setText(f"{int(r.width())} x {int(r.height())}")
        self.preview_label.setPos(r.topLeft() + QPointF(4, 4))
        self.preview_label.show()

    def hide_resize_preview(self):
        self.preview.hide()
        self.preview.setRect(QRectF())
        self.preview_label.hide()
        self.preview_label.setText("")

    # ---------------------------------------------------------- tools
    def set_tool(self, tool: str, keep_selection: bool = False):
        if tool not in TOOLS:
            raise ValueError(tool)
        self._keep_selection_tool_change = bool(keep_selection)
        if self.tool == "crop" and tool != "crop":
            self._remove_crop_overlay()
        if self.tool == "cutout" and tool != "cutout":
            self._remove_cutout_overlay()
        if tool != "select":
            self.clear_marquee()
            if not keep_selection:
                self.clearSelection()
        self.tool = tool
        for h in self.handles.values():
            h.setVisible(tool == "select")
        if tool == "crop":
            self.crop_overlay = CropOverlay(self, self.doc_rect())
            self.addItem(self.crop_overlay)
        elif tool == "cutout":
            self.cutout_overlay = CutOutOverlay(self)
            self.addItem(self.cutout_overlay)
        self.tool_changed.emit(tool)

    def _remove_crop_overlay(self):
        if self.crop_overlay is not None:
            self.removeItem(self.crop_overlay)
            self.crop_overlay = None

    def _remove_cutout_overlay(self):
        if self.cutout_overlay is not None:
            self.removeItem(self.cutout_overlay)
            self.cutout_overlay = None

    def apply_crop(self):
        if self.crop_overlay is None:
            return False
        r = self.crop_overlay.scene_rect().toRect()
        self._remove_crop_overlay()
        ok = self.crop(r)
        self.set_tool("select")
        return ok

    def cancel_crop(self):
        self.set_tool("select")

    def _annotation_at(self, pos: QPointF) -> AnnotationItem | None:
        for it in self.items(pos):
            if isinstance(it, AnnotationItem):
                return it
        return None

    def _handle_at(self, pos: QPointF) -> CanvasHandle | None:
        views = self.views()
        items = (
            self.items(
                pos,
                Qt.ItemSelectionMode.IntersectsItemShape,
                Qt.SortOrder.DescendingOrder,
                views[0].viewportTransform(),
            )
            if views
            else self.items(pos)
        )
        for it in items:
            if isinstance(it, CanvasHandle) and it.isVisible():
                return it
        return None

    def _inline_click_on_edited_item(self, pos: QPointF) -> bool:
        view = self.views()[0] if self.views() else None
        uid = getattr(view, "_inline_uid", None)
        ed = getattr(view, "_inline_editor", None)
        if uid is None:
            return False
        for it in self.items(pos):
            if it is ed:
                return True
            if isinstance(it, AnnotationItem) and it.uid == uid:
                return True
        it = self.item_by_uid(uid)
        return it is not None and it.isSelected() and any(
            h is it for h in self.items(pos))

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(e)
        pos = e.scenePos()
        view = self.views()[0] if self.views() else None
        if view is not None and getattr(view, "_inline_editor", None) is not None:
            ed = view._inline_editor
            ed_item = self.item_by_uid(getattr(view, "_inline_uid", None))
            if ed_item is not None:
                hkey = ed_item.handle_at(ed_item.mapFromScene(pos))
                if hkey is not None:
                    # G3/G7: Dragging a resize or curve handle while inline-editing stays in edit mode
                    ed_item._active_handle = hkey
                    self._inline_handle_item = ed_item
                    e.accept()
                    return
                if isinstance(ed_item, TextItem) and ed_item.curved:
                    sbr = ed_item.mapRectToScene(ed_item.boundingRect())
                    if sbr.contains(pos):
                        idx = ed_item.curved_char_index_at(ed_item.mapFromScene(pos))
                        cur = ed.textCursor()
                        cur.setPosition(idx)
                        ed.setTextCursor(cur)
                        ed.setFocus()
                        ed._sync_curved_cursor()
                        e.accept()
                        return
            if self._inline_click_on_edited_item(pos):
                # F9: Clicking inside the on-canvas WYSIWYG editor moves the caret directly.
                return super().mousePressEvent(e)
            # F9: Clicking outside ends inline editing and deselects WITHOUT creating a new text box.
            view._finish_inline_edit(commit=True)
            self.clearSelection()
            self.deselect_requested.emit()
            e.accept()
            return
        self._select_like_press = False
        if self.tool not in ("erase", "cutout", "crop", "fill"):
            # v3.3 rule 2: if something is selected, the first click on empty canvas only
            # deselects (never draws / stamps). The active tool stays as it is.
            if self._handle_at(pos) is None and self._annotation_at(pos) is None \
                    and (self.selected_annotations() or getattr(self, "inline_editing", False)):
                self.clearSelection()
                self.deselect_requested.emit()
                e.accept()
                return
        if self.tool == "select":
            if self.marquee is not None and self.marquee.contains_scene(pos):
                local = self.marquee.mapFromScene(pos)
                if self.marquee.handle_at(local) is not None:
                    return super().mousePressEvent(e)
                lifted = self.lift_marquee_to_floating()
                if lifted is not None:
                    self._lifted_drag_item = lifted
                    self._lifted_drag_offset = pos - lifted.pos()
                    self._lifted_drag_start_pos = (float(lifted.pos().x()), float(lifted.pos().y()))
                    self._press_index = self.undo_stack.index()
                    self._press_state = {}
                    e.accept()
                    return
                return super().mousePressEvent(e)
            if self.marquee is not None:
                self.clear_marquee()
            ch = self._handle_at(pos)
            if ch is not None:
                self._dragging_canvas_handle = ch
                ch.begin_drag()
                self.set_hovered_canvas_edge(ch.key)
                e.accept()
                return
            ann = self._annotation_at(pos)
            if ann is None:
                edge = self.canvas_edge_at(pos)
                if edge is not None:
                    self._dragging_canvas_handle = self.handles[edge]
                    self._dragging_canvas_handle.begin_drag()
                    self.set_hovered_canvas_edge(edge)
                    e.accept()
                    return
            if ann is not None:
                # G9: Shift+click / Ctrl+click toggles item (or its whole group) in multi-selection
                multi = bool(e.modifiers() & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier))
                if multi:
                    members = self.group_members(ann.group_id) if ann.group_id else [ann]
                    target_sel = not ann.isSelected()
                    self._expanding_group_sel = True
                    try:
                        for m in members:
                            m.setSelected(target_sel)
                    finally:
                        self._expanding_group_sel = False
                    self._press_index = self.undo_stack.index()
                    self._press_state = {i.uid: i.to_dict() for i in self.selected_annotations()}
                    if target_sel:
                        self._activation_keep_select = bool(e.modifiers() & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier))
                        self.item_activated.emit(ann.uid)
                    e.accept()
                    return
                if ann.group_id and not ann.isSelected():
                    self.clearSelection()
                    for m in self.group_members(ann.group_id):
                        m.setSelected(True)
                # v3.2: single-click only selects / moves; double-click edits text
                super().mousePressEvent(e)
                self._expand_selection_to_groups()
                self._press_index = self.undo_stack.index()
                self._press_state = {i.uid: i.to_dict() for i in self.selected_annotations()}
                self._activation_keep_select = bool(e.modifiers() & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier))
                self.item_activated.emit(ann.uid)
                return
            self.clearSelection()
            self._marquee_start = pos
            self.set_marquee(QRectF(pos, pos))
            e.accept()
            return

        if self.tool == "draw":
            mode = self.defaults.get("draw_mode", "float")
            if mode == "flat":
                self._raster_before = self.snapshot()
                self._flat_points = [pos]
                self._flat_seed = random.randint(1, 10_000_000)
                self._preview_flat_draw()
                e.accept()
                return
            # Float Draw: pressing on an existing floating element (or one of its
            # resize handles) selects / moves / resizes it, like every other tool,
            # instead of starting a new stroke on top of it.
            existing = self._annotation_at(pos)
            if existing is not None:
                self._select_like_press = True
                multi = bool(e.modifiers() & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier))
                if multi:
                    members = self.group_members(existing.group_id) if existing.group_id else [existing]
                    target_sel = not existing.isSelected()
                    self._expanding_group_sel = True
                    try:
                        for m in members:
                            m.setSelected(target_sel)
                    finally:
                        self._expanding_group_sel = False
                    self._press_index = self.undo_stack.index()
                    self._press_state = {i.uid: i.to_dict() for i in self.selected_annotations()}
                    # 5.0.5: Ctrl/Shift+click keeps the Select tool active for multi-select.
                    self._activation_keep_select = True
                    sel_now = self.selected_annotations()
                    if sel_now:
                        self.item_activated.emit((existing if existing in sel_now else sel_now[0]).uid)
                    elif self.tool != "select":
                        self.set_tool("select", keep_selection=True)
                    e.accept()
                    return
                if not existing.isSelected():
                    self.clearSelection()
                    if existing.group_id:
                        for m in self.group_members(existing.group_id):
                            m.setSelected(True)
                    else:
                        existing.setSelected(True)
                self.item_hovered.emit(existing)
                super().mousePressEvent(e)
                self._expand_selection_to_groups()
                self._press_index = self.undo_stack.index()
                self._press_state = {i.uid: i.to_dict() for i in self.selected_annotations()}
                self._activation_keep_select = bool(e.modifiers() & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier))
                self.item_activated.emit(existing.uid)
                e.accept()
                return
            d = self.new_item_dict("freehand", pos.x(), pos.y(), points=[[0.0, 0.0]])
            self._creating = item_from_dict(d)
            self._create_start = pos
            self.addItem(self._creating)
            e.accept()
            return

        if self.tool == "erase":
            # Only erases the flattened base image; never interacts with floating items!
            self._raster_before = self.snapshot()
            self._erase_last = pos
            _erase_segment(
                self.base_image, pos, pos,
                self.defaults.get("erase_shape", "circle"),
                float(self.defaults.get("erase_width", 24.0)),
                QColor(self.defaults.get("erase_color", "#00000000")),
            )
            self._refresh_base()
            e.accept()
            return

        if self.tool == "fill":
            if self.doc_rect().contains(pos):
                self.flood_fill_at(int(pos.x()), int(pos.y()))
            return

        if self.tool == "cutout":
            if self.cutout_overlay is None:
                self.cutout_overlay = CutOutOverlay(self)
                self.addItem(self.cutout_overlay)
            ov = self.cutout_overlay
            ov.orientation = self.defaults.get("cutout_orientation", "horizontal")
            ov.edge_style = self.defaults.get("cutout_edge", "smooth")
            coord = pos.y() if ov.orientation == "horizontal" else pos.x()
            if ov.pos1 is None:
                ov.pos1 = coord
                ov.pos2 = coord
                ov.update()
            else:
                p1, p2 = ov.pos1, coord
                ov.pos1 = None
                ov.pos2 = None
                ov.update()
                if abs(p2 - p1) >= 2:
                    self.apply_cut_out(ov.orientation, int(round(p1)), int(round(p2)), ov.edge_style)
            return

        if self.tool == "crop":
            if self.crop_overlay is not None and self.crop_overlay.contains_scene(pos):
                return super().mousePressEvent(e)
            self._crop_start = pos
            if self.crop_overlay is None:
                self.crop_overlay = CropOverlay(self, QRectF(pos, pos))
                self.addItem(self.crop_overlay)
            self.crop_overlay.set_scene_rect(QRectF(pos, pos))
            return

        if self.tool not in ("erase", "cutout", "crop"):
            # v3.2: pressing on any floating element behaves like Select (select / move,
            # show its shape edit box) instead of stamping a new item on top.
            existing = self._annotation_at(pos)
            if existing is not None:
                self._select_like_press = True
                # 5.0.5: Ctrl/Shift+click on an element toggles it in the multi-selection
                # (and keeps Select active), even if the active tool switched earlier.
                multi = bool(e.modifiers() & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier))
                if multi:
                    members = self.group_members(existing.group_id) if existing.group_id else [existing]
                    target_sel = not existing.isSelected()
                    self._expanding_group_sel = True
                    try:
                        for m in members:
                            m.setSelected(target_sel)
                    finally:
                        self._expanding_group_sel = False
                    self._press_index = self.undo_stack.index()
                    self._press_state = {i.uid: i.to_dict() for i in self.selected_annotations()}
                    self._activation_keep_select = True
                    if target_sel:
                        self.item_activated.emit(existing.uid)
                    elif len(self.selected_annotations()) >= 2:
                        self.item_activated.emit(self.selected_annotations()[0].uid)
                    elif self.tool != "select":
                        self.set_tool("select", keep_selection=True)
                    e.accept()
                    return
                if not existing.isSelected():
                    self.clearSelection()
                    existing.setSelected(True)
                self.item_hovered.emit(existing)
                super().mousePressEvent(e)
                self._press_index = self.undo_stack.index()
                self._press_state = {i.uid: i.to_dict() for i in self.selected_annotations()}
                self._activation_keep_select = bool(e.modifiers() & (Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.ControlModifier))
                self.item_activated.emit(existing.uid)
                e.accept()
                return

        if self.tool == "insert":
            # v3.4: the Insert tool never creates anything by clicking the canvas;
            # images are inserted from the editor bar (library / import).
            e.accept()
            return

        if self.tool == "step":
            d = self.new_item_dict("step", 0, 0)
            r = d["rect"][2] / 2
            d["x"], d["y"] = pos.x() - r, pos.y() - r
            uid = self.add_items([d], "Add Step")[0]
            self._activate_created(uid)
            return

        d = self.new_item_dict(self.tool, pos.x(), pos.y())
        if self.tool == "text":
            d["text"] = ""
        self._creating = item_from_dict(d)
        if self.tool == "text":
            self._creating._creating_preview = True
        self._create_start = pos
        self._creating.set_drag_geometry(QPointF(0, 0), QPointF(0, 0))
        self.addItem(self._creating)

    def _preview_flat_draw(self):
        if self._raster_before is None:
            return
        img = QImage(self._raster_before["image"]).copy()
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        paint_freehand_stroke(
            p, self._flat_points,
            QColor(self.defaults.get("draw_color", "#FFE53935")),
            float(self.defaults.get("draw_width", 6.0)),
            self.defaults.get("draw_texture", "smooth"),
            self._flat_seed,
        )
        p.end()
        self.base_image = img
        self._refresh_base()

    def mouseMoveEvent(self, e):
        if self._inline_handle_item is not None:
            it = self._inline_handle_item
            if it._active_handle:
                it.prepareGeometryChange()
                it.move_handle(it._active_handle, it.mapFromScene(e.scenePos()),
                               bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier))
                it.update()
                self.on_item_handle_moved(it)
            e.accept()
            return
        if self._dragging_canvas_handle is not None:
            self._dragging_canvas_handle.drag_to(e.scenePos())
            e.accept()
            return
        if self._lifted_drag_item is not None:
            lifted = self._lifted_drag_item
            if lifted.scene() is not self:
                self._lifted_drag_item = None
                self._lifted_drag_start_pos = None
                return
            if not self._dragging_item:
                self._dragging_item = True
                self.item_drag_state.emit(True)
            lifted.setPos(e.scenePos() - self._lifted_drag_offset)
            e.accept()
            return
        if self._press_state and (e.buttons() & Qt.MouseButton.LeftButton) and not self._dragging_item:
            self._dragging_item = True
            self.item_drag_state.emit(True)
        if self.tool == "draw" and self._raster_before is not None:
            self._flat_points.append(e.scenePos())
            self._preview_flat_draw()
            e.accept()
            return
        if self.tool == "erase" and self._raster_before is not None and self._erase_last is not None:
            cur = e.scenePos()
            _erase_segment(
                self.base_image, self._erase_last, cur,
                self.defaults.get("erase_shape", "circle"),
                float(self.defaults.get("erase_width", 24.0)),
                QColor(self.defaults.get("erase_color", "#00000000")),
            )
            self._erase_last = cur
            self._refresh_base()
            e.accept()
            return
        if self._marquee_start is not None and self.marquee is not None:
            self.marquee.set_scene_rect(QRectF(self._marquee_start, e.scenePos()))
            e.accept()
            return
        if self.tool == "cutout" and self.cutout_overlay is not None and self.cutout_overlay.pos1 is not None:
            ov = self.cutout_overlay
            ov.pos2 = e.scenePos().y() if ov.orientation == "horizontal" else e.scenePos().x()
            ov.update()
            return
        if self._creating is not None:
            local = e.scenePos() - self._create_start
            if isinstance(self._creating, FreehandItem):
                self._creating.prepareGeometryChange()
                self._creating.points.append(local)
                self._creating.update()
                e.accept()
                return
            self._creating.prepareGeometryChange()
            self._creating.set_drag_geometry(QPointF(0, 0), local,
                                             bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier))
            self._creating.update()
            return
        if self.tool == "crop" and self._crop_start is not None:
            self.crop_overlay.set_scene_rect(QRectF(self._crop_start, e.scenePos()))
            return
        super().mouseMoveEvent(e)

    def _activate_created(self, uid: str):
        created = self.item_by_uid(uid)
        if created is not None:
            self.clearSelection()
            created.setSelected(True)
        self.item_created.emit(uid)
        self._activation_keep_select = False
        self.item_activated.emit(uid)

    def mouseReleaseEvent(self, e):
        if self._inline_handle_item is not None:
            it = self._inline_handle_item
            it._active_handle = None
            self._inline_handle_item = None
            view = self.views()[0] if self.views() else None
            if view is not None and getattr(view, "_inline_editor", None) is not None:
                view._inline_editor.setFocus()
            e.accept()
            return
        if self._dragging_canvas_handle is not None:
            h = self._dragging_canvas_handle
            self._dragging_canvas_handle = None
            h.finish()
            self.set_hovered_canvas_edge(None)
            e.accept()
            return
        if self._lifted_drag_item is not None:
            lifted = self._lifted_drag_item
            start_pos = self._lifted_drag_start_pos
            self._lifted_drag_item = None
            self._lifted_drag_start_pos = None
            if lifted.scene() is self and start_pos is not None and self.undo_stack.index() == self._press_index:
                end_pos = (float(lifted.pos().x()), float(lifted.pos().y()))
                if end_pos != start_pos:
                    self.undo_stack.push(
                        MoveItemsCommand(self, [(lifted.uid, start_pos, end_pos)],
                                         "Move Lifted Selection", already_applied=True)
                    )
                    self.document_changed.emit()
            self._press_state = {}
            if self._dragging_item:
                self._dragging_item = False
                self.item_drag_state.emit(False)
            e.accept()
            return
        if self.tool == "draw" and self._raster_before is not None:
            before, self._raster_before = self._raster_before, None
            self._flat_points = []
            after = self.snapshot()
            self.undo_stack.push(SnapshotCommand(self, before, after, "Flat Draw"))
            e.accept()
            return
        if self.tool == "erase" and self._raster_before is not None:
            before, self._raster_before = self._raster_before, None
            self._erase_last = None
            after = self.snapshot()
            self.undo_stack.push(SnapshotCommand(self, before, after, "Erase"))
            e.accept()
            return
        if self._marquee_start is not None:
            self._marquee_start = None
            if self.marquee is not None:
                r = self.marquee.scene_rect()
                if r.width() < 4 or r.height() < 4:
                    self.clear_marquee()
            e.accept()
            return
        if self._creating is not None:
            it, self._creating = self._creating, None
            if isinstance(it, FreehandItem):
                d = it.to_dict()
                self.removeItem(it)
                uid = self.add_items([d], "Add Drawing")[0]
                self._activate_created(uid)
                e.accept()
                return
            d = it.to_dict()
            r = it.content_rect()
            self.removeItem(it)
            if r.width() < 4 and r.height() < 4:
                if it.kind == "callout":
                    default = KINDS[it.kind]()
                    d.update(default.geometry())
                else:
                    # F9: Text (and other shapes) require a drag to create; a click does nothing.
                    return
            elif it.kind == "text":
                d["text"] = ""
                d["auto_fit"] = True
                d["font_size"] = it.compute_auto_fit_size(r, "")
            uid = self.add_items([d], f"Add {it.label}")[0]
            # v3.3: keep the drawing tool active; select the new element and pin its edit box
            self._activate_created(uid)
            return
        if self.tool == "crop" and self._crop_start is not None:
            self._crop_start = None
            if self.crop_overlay.rect.width() < 4 or self.crop_overlay.rect.height() < 4:
                self.crop_overlay.set_scene_rect(self.doc_rect())
            return
        super().mouseReleaseEvent(e)
        # v3.4.4: a press that recorded _press_state is a select/move/resize/handle drag even
        # if selecting the element switched the active tool (e.g. to Text / Arrow) before release.
        if self._press_state and self.undo_stack.index() == self._press_index:
            changes = []
            for uid, before in self._press_state.items():
                it = self.item_by_uid(uid)
                if it is not None:
                    after = it.to_dict()
                    if after != before:
                        changes.append((before, after))
            if changes:
                pos_only = all(
                    {k for k in set(b) | set(a) if b.get(k) != a.get(k)}.issubset({"x", "y"})
                    for b, a in changes
                )
                if pos_only:
                    moves = [
                        (a["uid"], (float(b.get("x", 0.0)), float(b.get("y", 0.0))), (float(a.get("x", 0.0)), float(a.get("y", 0.0))))
                        for b, a in changes
                    ]
                    self.undo_stack.push(MoveItemsCommand(self, moves, "Move", already_applied=True, mergeable=False))
                else:
                    self.undo_stack.push(ItemsStateCommand(self, changes, "Move/Resize", already_applied=True))
                self.document_changed.emit()
        self._press_state = {}
        self._select_like_press = False
        if self._dragging_item:
            self._dragging_item = False
            self.item_drag_state.emit(False)

    def mouseDoubleClickEvent(self, e):
        if self.tool not in ("erase", "cutout", "crop"):
            for it in self.items(e.scenePos()):
                if isinstance(it, AnnotationItem) and it.has_text:
                    # v3.3: double-click selects the item and activates its tool so the
                    # toolbar and editor bar stay in sync while inline editing.
                    if not it.isSelected():
                        self.clearSelection()
                        it.setSelected(True)
                    self._activation_keep_select = False
                    self.item_activated.emit(it.uid)
                    self.text_edit_requested.emit(it.uid)
                    return
        super().mouseDoubleClickEvent(e)

    def keyPressEvent(self, e):
        if getattr(self, "inline_editing", False):
            super().keyPressEvent(e)
            return
        k = e.key()
        if e.matches(QKeySequence.StandardKey.Copy):
            if self.marquee is not None:
                self.copy_marquee_to_clipboard()
            elif self.selected_annotations():
                self.copy_selected_items_to_clipboard()
            else:
                copy_image_to_clipboard(self.render_composite())
                self.status_message.emit("Copied image to clipboard (transparent alpha preserved)")
            return
        if e.matches(QKeySequence.StandardKey.Paste):
            self.paste_from_clipboard()
            return
        if k == Qt.Key.Key_G and (e.modifiers() & Qt.KeyboardModifier.ControlModifier):
            if e.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                if self.ungroup_selected():
                    e.accept()
                    return
            else:
                if self.group_selected() is not None:
                    e.accept()
                    return
        if self.tool == "crop" and k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.apply_crop()
            return
        if k == Qt.Key.Key_Escape:
            if self.tool == "crop":
                self.cancel_crop()
            elif self.tool == "cutout" and self.cutout_overlay is not None and self.cutout_overlay.pos1 is not None:
                self.cutout_overlay.pos1 = None
                self.cutout_overlay.pos2 = None
                self.cutout_overlay.update()
            elif self.marquee is not None:
                self.clear_marquee()
            else:
                self.clearSelection()
            return
        if k in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_selected()
            e.accept()
            return
        step = 10 if e.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
        moves = {Qt.Key.Key_Left: (-step, 0), Qt.Key.Key_Right: (step, 0),
                 Qt.Key.Key_Up: (0, -step), Qt.Key.Key_Down: (0, step)}
        if k in moves and self.selected_annotations():
            self.move_items(self.selected_annotations(), *moves[k])
            e.accept()
            return
        super().keyPressEvent(e)


class _AppClickDispatcher(QObject):
    """Routes application mouse presses to live CanvasViews that are inline-editing."""

    def __init__(self):
        super().__init__()
        self._views: list = []

    def register(self, view):
        import weakref
        self._views = [r for r in self._views if r() is not None]
        if not any(r() is view for r in self._views):
            self._views.append(weakref.ref(view))

    def eventFilter(self, obj, ev):
        try:
            if ev.type() == QEvent.Type.MouseButtonPress:
                for r in list(self._views):
                    v = r()
                    if v is None:
                        continue
                    try:
                        v.handle_app_mouse_press(obj, ev)
                    except (RuntimeError, AttributeError):
                        pass
        except Exception:
            pass
        return False


_APP_CLICK_DISPATCHER = None


def _app_click_dispatcher():
    global _APP_CLICK_DISPATCHER
    if _APP_CLICK_DISPATCHER is None:
        _APP_CLICK_DISPATCHER = _AppClickDispatcher()
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(_APP_CLICK_DISPATCHER)
    return _APP_CLICK_DISPATCHER


class WysiwygTextEditor(QGraphicsTextItem):
    """F9 / G3 / G7: True on-canvas WYSIWYG text editor (QGraphicsTextItem with TextEditorInteraction).

    Rendered directly in scene coordinates over the edited Text/Callout/Step item with ONE box
    (the item's own selection frame, no second editor rect). For curved TextItem, keyboard input
    and cursor state are driven here while the curved text + caret render directly on the curve.
    """

    def __init__(self, view: "CanvasView", item: AnnotationItem):
        super().__init__()
        self._view = view
        self._item = item
        self._uid = item.uid
        self._box_rect = QRectF(item.rect if hasattr(item, "rect") else item.content_rect())
        self._min_box_rect = QRectF(self._box_rect)
        self._updating = False
        self._stylesheet = ""
        self._caret_timer = QTimer(self)
        self._caret_timer.setInterval(530)
        self._caret_timer.timeout.connect(self._toggle_curved_caret)
        self.setZValue(990_000)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextEditorInteraction)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsFocusable, True)
        self.document().setDocumentMargin(0.0)
        self.sync_from_item(item, set_text=True)
        self.document().contentsChanged.connect(self._on_contents_changed)

    def _is_curved_text(self) -> bool:
        return isinstance(self._item, TextItem) and bool(self._item.curved)

    def _toggle_curved_caret(self) -> None:
        if not self._is_curved_text():
            self._caret_timer.stop()
            return
        self._item._inline_caret_visible = not getattr(self._item, "_inline_caret_visible", True)
        self._item.update()

    def _sync_curved_cursor(self) -> None:
        if not self._is_curved_text():
            return
        cur = self.textCursor()
        self._item._inline_cursor_pos = cur.position()
        self._item._inline_sel_start = cur.selectionStart()
        self._item._inline_sel_end = cur.selectionEnd()
        self._item._inline_caret_visible = True
        self._item.update()

    def stop_timers(self) -> None:
        if self._caret_timer.isActive():
            self._caret_timer.stop()

    def text(self) -> str:
        return self.toPlainText()

    def setText(self, s: str) -> None:
        self.setPlainText(s)

    def selectAll(self) -> None:
        cur = self.textCursor()
        cur.select(getattr(cur, 'SelectionType', cur).Document)
        self.setTextCursor(cur)
        self._sync_curved_cursor()

    def styleSheet(self) -> str:
        return self._stylesheet

    def setStyleSheet(self, s: str) -> None:
        self._stylesheet = s

    def sync_from_item(self, item: AnnotationItem, set_text: bool = False) -> None:
        self._updating = True
        try:
            self._item = item
            self._box_rect = QRectF(item.rect if hasattr(item, "rect") else item.content_rect())
            pad = getattr(item, "PAD", 6)
            if isinstance(item, CalloutItem):
                br = item._body_rect()
                inner = br.adjusted(pad, pad, -pad, -pad)
            elif isinstance(item, StepItem):
                inner = self._box_rect.adjusted(2, 2, -2, -2)
            else:
                inner = self._box_rect.adjusted(pad, pad, -pad, -pad)
            inner_w = max(20.0, inner.width())
            f = item.make_font()
            self.setFont(f)
            self.setDefaultTextColor(QColor(item.text_color))
            self._stylesheet = f"color: {QColor(item.text_color).name()};"
            self.setTextWidth(inner_w)
            if set_text:
                self.setPlainText(item.text)
            opt = self.document().defaultTextOption()
            if isinstance(item, (StepItem, CalloutItem)):
                opt.setAlignment(Qt.AlignmentFlag.AlignCenter)
            else:
                opt.setAlignment(Qt.AlignmentFlag.AlignLeft)
            self.document().setDefaultTextOption(opt)
            doc_h = self.document().size().height()
            top_y = inner.top() + max(0.0, (inner.height() - doc_h) / 2.0)
            scene_pos = item.mapToScene(QPointF(inner.left(), top_y))
            self.setPos(scene_pos)
            if isinstance(item, TextItem) and item.curved:
                item._editing_inline = True
                item._editing_inline_curved = True
                self._sync_curved_cursor()
                if not self._caret_timer.isActive():
                    self._caret_timer.start()
            else:
                if isinstance(item, TextItem):
                    item._editing_inline_curved = False
                if self._caret_timer.isActive():
                    self._caret_timer.stop()
        finally:
            self._updating = False

    def _on_contents_changed(self) -> None:
        if self._updating:
            return
        sc = self._view.scene()
        if sc is None:
            return
        it = sc.item_by_uid(self._uid)
        if it is None:
            return
        txt = self.toPlainText()
        it.text = txt
        if isinstance(it, TextItem) and it.curved:
            it.prepareGeometryChange()
            self._sync_curved_cursor()
            it.update()
        elif isinstance(it, TextItem) and not it.curved:
            if getattr(it, "auto_fit", False):
                new_sz = it.compute_auto_fit_size(it.rect, txt)
                if new_sz != it.font_size:
                    it.font_size = new_sz
                    self.sync_from_item(it, set_text=False)
            else:
                new_rect = it.compute_manual_box_rect(txt, base_rect=self._min_box_rect)
                if new_rect != it.rect:
                    it.prepareGeometryChange()
                    it.rect = new_rect
                    it.update()
                self.sync_from_item(it, set_text=False)
        else:
            self.sync_from_item(it, set_text=False)
        parent_editor = self._view.parent()
        if hasattr(parent_editor, "sync_inline_text"):
            parent_editor.sync_inline_text(self._uid, txt)

    def paint(self, painter, option, widget=None):
        # G7: Curved text renders directly on the curve (with its own caret/selection)
        if self._is_curved_text():
            return
        # G3: Do NOT paint a second editor rect — TextItem's own selection frame is the ONE box.
        opt = QStyleOptionGraphicsItem(option)
        from .qt import QStyle
        sf = getattr(QStyle, 'StateFlag', QStyle)
        opt.state &= ~sf.State_HasFocus
        opt.state &= ~sf.State_Selected
        super().paint(painter, opt, widget)

    def keyPressEvent(self, e):
        k = e.key()
        if k == Qt.Key.Key_Escape:
            self._view._finish_inline_edit(commit=False)
            e.accept()
            return
        if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            mods = e.modifiers()
            if isinstance(self._item, StepItem):
                self._view._finish_inline_edit(commit=True)
                e.accept()
                return
            if isinstance(self._item, CalloutItem) and not (mods & Qt.KeyboardModifier.ShiftModifier):
                self._view._finish_inline_edit(commit=True)
                e.accept()
                return
            if isinstance(self._item, TextItem) and (mods & Qt.KeyboardModifier.ControlModifier):
                self._view._finish_inline_edit(commit=True)
                e.accept()
                return
        super().keyPressEvent(e)
        if self._is_curved_text():
            self._sync_curved_cursor()


class ZoomOverlayWidget(QFrame):
    """F8: Compact dedicated zoom controls (-, editable %, +, Fit) anchored at bottom-right of CanvasView."""

    def __init__(self, view: "CanvasView"):
        super().__init__(view)
        self._view = view
        self.setObjectName("ZoomOverlay")
        self.setStyleSheet("""
            QFrame#ZoomOverlay {
                background: rgba(32, 33, 36, 220);
                border: 1px solid rgba(255, 255, 255, 45);
                border-radius: 6px;
            }
            QFrame#ZoomOverlay QToolButton {
                color: #f1f3f4;
                background: transparent;
                border: none;
                border-radius: 4px;
                padding: 2px 6px;
                font-weight: bold;
                font-size: 11px;
                min-width: 22px;
                min-height: 22px;
            }
            QFrame#ZoomOverlay QToolButton:hover {
                background: rgba(255, 255, 255, 38);
            }
            QFrame#ZoomOverlay QLineEdit {
                color: #ffffff;
                background: rgba(255, 255, 255, 22);
                border: 1px solid rgba(255, 255, 255, 50);
                border-radius: 4px;
                padding: 1px 3px;
                font-size: 11px;
                font-weight: bold;
            }
        """)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 3, 4, 3)
        lay.setSpacing(2)

        self.zoom_out_btn = QToolButton(self)
        self.zoom_out_btn.setText("−")
        self.zoom_out_btn.setToolTip("Zoom out")
        self.zoom_out_btn.clicked.connect(lambda: self._view.zoom_by(1 / 1.25))
        lay.addWidget(self.zoom_out_btn)

        self.zoom_edit = QLineEdit("100%", self)
        self.zoom_edit.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.zoom_edit.setFixedWidth(54)
        self.zoom_edit.setToolTip("Type a zoom percentage (e.g. 200) and press Enter")
        self.zoom_edit.returnPressed.connect(self._apply_typed_zoom)
        lay.addWidget(self.zoom_edit)

        self.zoom_in_btn = QToolButton(self)
        self.zoom_in_btn.setText("+")
        self.zoom_in_btn.setToolTip("Zoom in")
        self.zoom_in_btn.clicked.connect(lambda: self._view.zoom_by(1.25))
        lay.addWidget(self.zoom_in_btn)

        self.fit_btn = QToolButton(self)
        self.fit_btn.setText("Fit")
        self.fit_btn.setToolTip("Fit canvas to window")
        self.fit_btn.clicked.connect(self._view.fit)
        lay.addWidget(self.fit_btn)

        self.adjustSize()

    def set_zoom_value(self, z: float) -> None:
        if not self.zoom_edit.hasFocus():
            self.zoom_edit.setText(f"{z * 100:.0f}%")

    def _apply_typed_zoom(self) -> None:
        txt = self.zoom_edit.text().strip().rstrip("%").strip()
        try:
            pct = float(txt)
        except ValueError:
            self.zoom_edit.setText(f"{self._view.zoom() * 100:.0f}%")
            return
        pct = max(5.0, min(6400.0, pct))
        self._view.set_zoom(pct / 100.0)
        self.zoom_edit.clearFocus()
        self.zoom_edit.setText(f"{self._view.zoom() * 100:.0f}%")


class EmptyEditorState(QWidget):
    """5.0.6: faded squirrel logo + hint shown over the canvas area while no image is open.

    Mouse-transparent, so clicks and drag-and-drop reach the view underneath unchanged."""

    LOGO_SIZE = 180          # logical px
    LOGO_OPACITY = 0.30
    DEFAULT_HINT = "Press Print Screen to capture, or open an image"

    def __init__(self, parent=None, hint: str | None = None):
        super().__init__(parent)
        self.setObjectName("EmptyEditorState")
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAcceptDrops(False)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(14)
        lay.addStretch(1)
        self.logo_label = QLabel()
        self.logo_label.setObjectName("EmptyEditorLogo")
        self.logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.logo_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.logo_label.setStyleSheet("background: transparent;")
        self._dpr = 0.0
        self._refresh_logo()
        lay.addWidget(self.logo_label, 0, Qt.AlignmentFlag.AlignHCenter)
        self.hint_label = QLabel(hint or self.DEFAULT_HINT)
        self.hint_label.setObjectName("EmptyEditorHint")
        self.hint_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint_label.setWordWrap(True)
        self.hint_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.hint_label.setStyleSheet(
            "QLabel#EmptyEditorHint { background: transparent; color: #5f6b7a;"
            " font-size: 12pt; }")
        lay.addWidget(self.hint_label)
        lay.addStretch(1)

    def _refresh_logo(self) -> None:
        from .icons import app_logo_pixmap
        dpr = float(self.devicePixelRatioF() or 1.0)
        if dpr == self._dpr:
            return
        self._dpr = dpr
        src = app_logo_pixmap(int(round(self.LOGO_SIZE * dpr)))
        pm = QPixmap(src.size())
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setOpacity(self.LOGO_OPACITY)
        p.drawPixmap(0, 0, src)
        p.end()
        pm.setDevicePixelRatio(dpr)
        self.logo_label.setPixmap(pm)

    def set_hint(self, text: str) -> None:
        self.hint_label.setText(text or self.DEFAULT_HINT)

    def paintEvent(self, e):   # re-check DPR (e.g. moved to another screen)
        self._refresh_logo()
        super().paintEvent(e)


class CanvasView(QGraphicsView):
    zoom_changed = pyqtSignal(float)

    def __init__(self, scene: CanvasScene | None = None, parent=None):
        super().__init__(parent)
        self._inline_editor: QLineEdit | None = None
        self._inline_uid: str | None = None
        self._popup_hidden_for_drag: bool = False
        self._cursor_scene_pos: QPointF | None = None
        self.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        self.setBackgroundBrush(QColor("#5f6368"))
        # #7: High-contrast scrollbars so they are easy to see and drag when zoomed in
        self.verticalScrollBar().setStyleSheet("""
            QScrollBar:vertical {
                background: #2b2d30; width: 14px; margin: 0; border-left: 1px solid #44474c;
            }
            QScrollBar::handle:vertical {
                background: #4fc3f7; min-height: 36px; border-radius: 5px; margin: 2px;
            }
            QScrollBar::handle:vertical:hover { background: #81d4fa; }
            QScrollBar::handle:vertical:pressed { background: #0288d1; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
        """)
        self.horizontalScrollBar().setStyleSheet("""
            QScrollBar:horizontal {
                background: #2b2d30; height: 14px; margin: 0; border-top: 1px solid #44474c;
            }
            QScrollBar::handle:horizontal {
                background: #4fc3f7; min-width: 36px; border-radius: 5px; margin: 2px;
            }
            QScrollBar::handle:horizontal:hover { background: #81d4fa; }
            QScrollBar::handle:horizontal:pressed { background: #0288d1; }
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
        """)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.FullViewportUpdate)
        self.setMouseTracking(True)
        self.hover_popup = HoverEditPopup(self)
        self.hover_popup.item_modified.connect(self._on_hover_item_modified)
        self._inline_editor: QLineEdit | None = None
        self._inline_uid: str | None = None
        self._popup_hidden_for_drag: bool = False
        self._cursor_scene_pos: QPointF | None = None
        self.zoom_overlay = ZoomOverlayWidget(self)
        self.zoom_changed.connect(self.zoom_overlay.set_zoom_value)
        self.zoom_overlay.show()
        self._position_zoom_overlay()
        # 5.0.6: empty-state brand hint (visible only while no image is open)
        self.empty_state = EmptyEditorState(self.viewport())
        self._sync_empty_state()
        if scene is not None:
            self.setScene(scene)

    def _position_zoom_overlay(self) -> None:
        ov = getattr(self, "zoom_overlay", None)
        if ov is None:
            return
        ov.adjustSize()
        vbar = self.verticalScrollBar()
        hbar = self.horizontalScrollBar()
        vw = vbar.width() if vbar is not None and vbar.isVisible() else 0
        hh = hbar.height() if hbar is not None and hbar.isVisible() else 0
        margin = 10
        x = max(margin, self.width() - ov.width() - vw - margin)
        y = max(margin, self.height() - ov.height() - hh - margin)
        ov.move(x, y)
        ov.raise_()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._position_zoom_overlay()
        self._sync_empty_state()

    def _sync_empty_state(self) -> None:
        es = getattr(self, "empty_state", None)
        if es is None:
            return
        es.setGeometry(self.viewport().rect())
        if self.scene() is None:
            es.show()
            es.raise_()
        else:
            es.hide()

    def showEvent(self, e):
        super().showEvent(e)
        self._position_zoom_overlay()

    def zoom(self) -> float:
        return self.transform().m11()

    def set_zoom(self, z: float):
        z = min(64.0, max(0.05, z))
        self.resetTransform()
        self.scale(z, z)
        sc = self.scene()
        if sc is not None and hasattr(sc, "pixmap_item"):
            mode = (Qt.TransformationMode.FastTransformation if z >= 2.0
                    else Qt.TransformationMode.SmoothTransformation)
            sc.pixmap_item.setTransformationMode(mode)
        self.zoom_changed.emit(z)

    # ---- 5.0.6: anchor preview (Edit Canvas anchor feedback)
    def show_anchor_preview(self, pads: tuple[int, int, int, int], anchor_index: int,
                            duration_ms: int = 1500) -> None:
        """Flash a dashed outline of the hypothetical expanded canvas (pads = left, top, right,
        bottom) plus arrows showing which way the canvas grows, for *duration_ms*."""
        if self.scene() is None:
            return
        self._anchor_preview = (tuple(int(v) for v in pads), int(anchor_index))
        t = getattr(self, "_anchor_preview_timer", None)
        if t is None:
            t = QTimer(self)
            t.setSingleShot(True)
            t.timeout.connect(self.clear_anchor_preview)
            self._anchor_preview_timer = t
        t.start(int(duration_ms))
        self.viewport().update()

    def clear_anchor_preview(self) -> None:
        self._anchor_preview = None
        t = getattr(self, "_anchor_preview_timer", None)
        if t is not None:
            t.stop()
        self.viewport().update()

    def anchor_preview_active(self) -> bool:
        return getattr(self, "_anchor_preview", None) is not None

    def _draw_anchor_preview(self, painter: QPainter, sc) -> None:
        prev = getattr(self, "_anchor_preview", None)
        if prev is None:
            return
        (left, top, right, bottom), idx = prev
        doc = sc.doc_rect()
        if doc.isEmpty():
            return
        hyp = QRectF(doc.left() - left, doc.top() - top,
                     doc.width() + left + right, doc.height() + top + bottom)
        z = max(0.01, self.zoom())
        painter.save()
        accent = QColor("#ff8f00")
        pen = QPen(accent, 2.0, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(QBrush(Qt.BrushStyle.NoBrush))
        painter.drawRect(hyp)
        # Arrows inside the current image, pointing toward each side that grows
        m = 14.0 / z            # margin from the edge
        ln = 34.0 / z           # arrow length
        hd = 9.0 / z            # arrow head
        apen = QPen(accent, 3.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        apen.setCosmetic(True)
        painter.setPen(apen)
        cx, cy = doc.center().x(), doc.center().y()

        def arrow(x1, y1, x2, y2):
            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))
            import math as _m
            a = _m.atan2(y2 - y1, x2 - x1)
            for da in (2.6, -2.6):
                painter.drawLine(QPointF(x2, y2),
                                 QPointF(x2 + hd * _m.cos(a + da), y2 + hd * _m.sin(a + da)))

        if left > 0:
            arrow(doc.left() + m + ln, cy, doc.left() + m, cy)
        if right > 0:
            arrow(doc.right() - m - ln, cy, doc.right() - m, cy)
        if top > 0:
            arrow(cx, doc.top() + m + ln, cx, doc.top() + m)
        if bottom > 0:
            arrow(cx, doc.bottom() - m - ln, cx, doc.bottom() - m)
        # Pin marker at the anchor point
        col, row = idx % 3, idx // 3
        px = doc.left() + doc.width() * col / 2.0
        py = doc.top() + doc.height() * row / 2.0
        inset = 8.0 / z
        px = min(max(px, doc.left() + inset), doc.right() - inset)
        py = min(max(py, doc.top() + inset), doc.bottom() - inset)
        painter.setPen(QPen(QColor("#ffffff"), 2.0))
        painter.setBrush(QBrush(accent))
        rr = 6.0 / z
        painter.drawEllipse(QPointF(px, py), rr, rr)
        painter.restore()

    def drawForeground(self, painter: QPainter, rect: QRectF):
        super().drawForeground(painter, rect)
        sc = self.scene()
        if sc is None:
            return
        self._draw_anchor_preview(painter, sc)
        # G8: Clear, visible canvas perimeter border so out-of-canvas regions read clearly
        doc = sc.doc_rect()
        if not doc.isEmpty():
            painter.save()
            bpen = QPen(QColor(130, 140, 155, 190), 1.0)
            bpen.setCosmetic(True)
            painter.setPen(bpen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(doc)
            painter.restore()
        z = self.zoom()
        # #6: Crisp pixel grid at extreme zoom (>= 800%)
        if z >= 8.0:
            doc = sc.doc_rect()
            vis = rect.intersected(doc)
            if not vis.isEmpty():
                painter.save()
                pen = QPen(QColor(128, 128, 128, 95), 0)
                pen.setCosmetic(True)
                painter.setPen(pen)
                x0 = max(int(doc.left()), int(vis.left()))
                x1 = min(int(doc.right()), int(vis.right()) + 1)
                y0 = max(int(doc.top()), int(vis.top()))
                y1 = min(int(doc.bottom()), int(vis.bottom()) + 1)
                for x in range(x0, x1 + 1):
                    painter.drawLine(QPointF(x, y0), QPointF(x, y1))
                for y in range(y0, y1 + 1):
                    painter.drawLine(QPointF(x0, y), QPointF(x1, y))
                painter.restore()
        # #8: Brush / eraser size preview outline at current size & zoom
        if sc.tool in ("draw", "erase") and self._cursor_scene_pos is not None:
            pt = self._cursor_scene_pos
            if sc.tool == "draw":
                size = max(1.0, float(sc.defaults.get("draw_width", 6.0)))
                shape = "circle"
            else:
                size = max(1.0, float(sc.defaults.get("erase_width", 24.0)))
                shape = sc.defaults.get("erase_shape", "circle")
            r = size / 2.0
            box = QRectF(pt.x() - r, pt.y() - r, size, size)
            painter.save()
            painter.setBrush(QBrush(Qt.BrushStyle.NoBrush))
            p_dark = QPen(QColor(0, 0, 0, 200), 2.0)
            p_dark.setCosmetic(True)
            painter.setPen(p_dark)
            if shape == "square":
                painter.drawRect(box)
            else:
                painter.drawEllipse(box)
            p_light = QPen(QColor(255, 255, 255, 230), 1.0)
            p_light.setCosmetic(True)
            painter.setPen(p_light)
            if shape == "square":
                painter.drawRect(box)
            else:
                painter.drawEllipse(box)
            painter.restore()

    def leaveEvent(self, e):
        if self._cursor_scene_pos is not None:
            self._cursor_scene_pos = None
            self.viewport().update()
        super().leaveEvent(e)

    def zoom_by(self, f: float):
        self.set_zoom(self.zoom() * f)

    def fit(self):
        sc = self.scene()
        if sc is None:
            return
        d = sc.doc_rect().adjusted(-30, -30, 30, 30)
        vw, vh = max(1, self.viewport().width()), max(1, self.viewport().height())
        z = min(1.0, vw / d.width(), vh / d.height())
        self.set_zoom(z)
        self.centerOn(sc.doc_rect().center())

    def wheelEvent(self, e):
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_by(1.15 if e.angleDelta().y() > 0 else 1 / 1.15)
            return
        super().wheelEvent(e)

    def keyPressEvent(self, e):
        sc = self.scene()
        if sc is not None and self._inline_editor is None:
            k = e.key()
            if k in (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down):
                sel = sc.selected_annotations()
                if sel:
                    step = 10 if (e.modifiers() & Qt.KeyboardModifier.ShiftModifier) else 1
                    dx, dy = {
                        Qt.Key.Key_Left: (-step, 0), Qt.Key.Key_Right: (step, 0),
                        Qt.Key.Key_Up: (0, -step), Qt.Key.Key_Down: (0, step),
                    }[k]
                    sc.move_items(sel, dx, dy)
                    e.accept()
                    return
        super().keyPressEvent(e)

    def mouseMoveEvent(self, e):
        sc = self.scene()
        pos = self.mapToScene(e.position().toPoint() if hasattr(e, "position") else e.pos())
        if sc is not None and sc.tool in ("draw", "erase"):
            self._cursor_scene_pos = pos
            self.viewport().update()
        elif self._cursor_scene_pos is not None:
            self._cursor_scene_pos = None
            self.viewport().update()
        if sc is not None and sc.tool == "select" and not (e.buttons() & Qt.MouseButton.LeftButton):
            if sc._annotation_at(pos) is None and (sc.marquee is None or not sc.marquee.contains_scene(pos)):
                edge = sc.canvas_edge_at(pos)
                sc.set_hovered_canvas_edge(edge)
                if edge is not None:
                    self.viewport().setCursor(HANDLE_CURSORS[edge])
                else:
                    self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
            else:
                sc.set_hovered_canvas_edge(None)
        super().mouseMoveEvent(e)

    def setScene(self, scene):
        old = self.scene()
        if old is not None:
            try:
                old.tool_changed.disconnect(self._on_tool)
                old.item_hovered.disconnect(self._on_item_hovered)
                old.item_activated.disconnect(self._on_item_activated)
                old.item_drag_state.disconnect(self._on_item_drag_state)
                old.deselect_requested.disconnect(self._on_deselect_requested)
                old.selectionChanged.disconnect(self._on_selection_changed)
                old.document_changed.disconnect(self._refresh_inline_editor_style)
            except (RuntimeError, TypeError):
                pass
        self._finish_inline_edit(commit=False)
        super().setScene(scene)
        self.hover_popup.set_scene(scene)
        self._sync_empty_state()
        if scene is not None:
            scene.tool_changed.connect(self._on_tool)
            scene.item_hovered.connect(self._on_item_hovered)
            scene.item_activated.connect(self._on_item_activated)
            scene.item_drag_state.connect(self._on_item_drag_state)
            scene.deselect_requested.connect(self._on_deselect_requested)
            scene.selectionChanged.connect(self._on_selection_changed)
            scene.document_changed.connect(self._refresh_inline_editor_style)
            self._on_tool(scene.tool)

    def _on_tool(self, tool):
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        sc = self.scene()
        if sc is not None and getattr(sc, "_keep_selection_tool_change", False):
            # v3.3: tool switched because an item was selected -> keep edit box / inline editor
            sc._keep_selection_tool_change = False
            self.viewport().setCursor(Qt.CursorShape.ArrowCursor if tool == "select" else Qt.CursorShape.CrossCursor)
            return
        self._finish_inline_edit(commit=True)
        self.hover_popup.unpin()
        self.hover_popup.hide_now()
        self.viewport().setCursor(Qt.CursorShape.ArrowCursor if tool == "select" else Qt.CursorShape.CrossCursor)

    def _on_item_drag_state(self, dragging: bool):
        if dragging:
            self._popup_hidden_for_drag = self.hover_popup.isVisible() or bool(
                self.scene() and self.scene().selected_annotations())
            self.hover_popup.hide()
            return
        if self._popup_hidden_for_drag:
            self._popup_hidden_for_drag = False
            sc = self.scene()
            sel = sc.selected_annotations() if sc is not None else []
            if sel:
                self.hover_popup.pin_for_item(sel[0])

    def _on_item_hovered(self, item):
        sc = self.scene()
        if sc is not None and getattr(sc, "_dragging_item", False):
            return
        sel = []
        if sc is not None:
            try:
                sel = sc.selected_annotations()
            except RuntimeError:
                sel = []
        if sel:
            # Something is selected: keep ITS edit box open; hovering other items
            # (or leaving) never switches or hides it until the selection is cleared.
            keep = sel[0]
            pop = self.hover_popup
            if pop.item_uid != keep.uid or not pop.isVisible():
                pop.pin_for_item(keep)
            return
        if item is None:
            self.hover_popup.schedule_hide()
        else:
            self.hover_popup.show_for_item(item)

    # ---------------------------------------------------------- v3.3 selection persistence
    def _on_item_activated(self, uid: str):
        sc = self.scene()
        it = sc.item_by_uid(uid) if sc is not None else None
        if it is None:
            return
        if self._inline_editor is not None and self._inline_uid == uid:
            return
        self.hover_popup.pin_for_item(it)

    def _on_selection_changed(self):
        sc = self.scene()
        if sc is None:
            return
        try:
            sel = sc.selected_annotations()
        except RuntimeError:
            return
        if not sel and self._inline_editor is None:
            self.hover_popup.unpin()
            self.hover_popup.hide_now()

    def _on_deselect_requested(self):
        self._finish_inline_edit(commit=True)
        sc = self.scene()
        if sc is not None:
            sc.clearSelection()
        self.hover_popup.unpin()
        self.hover_popup.hide_now()

    def _refresh_inline_editor_style(self):
        """#25: Keep the open inline text editor synced live with font size / family / style changes."""
        if self._inline_editor is not None and self._inline_uid is not None and self.scene() is not None:
            it = self.scene().item_by_uid(self._inline_uid)
            if it is not None:
                self._style_inline_editor(self._inline_editor, it)

    def _on_hover_item_modified(self, uid: str):
        """When styling changes in the floating edit box while inline-editing, refresh the editor live."""
        if self._inline_editor is not None and self._inline_uid == uid and self.scene() is not None:
            it = self.scene().item_by_uid(uid)
            if it is not None:
                self._style_inline_editor(self._inline_editor, it)

    def _style_inline_editor(self, ed, it: AnnotationItem):
        if isinstance(ed, WysiwygTextEditor):
            ed.sync_from_item(it, set_text=False)

    # ---------------------------------------------------------- F9: WYSIWYG on-canvas inline text editing
    def start_inline_edit(self, uid: str) -> bool:
        sc = self.scene()
        if sc is None:
            return False
        it = sc.item_by_uid(uid)
        if it is None or not it.has_text:
            return False
        self._finish_inline_edit(commit=True)
        self._inline_orig_text = it.text
        self._inline_orig_font_size = it.font_size
        self._inline_orig_rect = QRectF(it.rect) if hasattr(it, "rect") else None
        it._editing_inline = True
        it.update()

        ed = WysiwygTextEditor(self, it)
        sc.addItem(ed)
        ed.setFocus()
        if it.text:
            ed.selectAll()
        app = QApplication.instance()
        if app is not None and not getattr(self, "_app_filter_installed", False):
            disp = _app_click_dispatcher()
            disp.register(self)
            app.removeEventFilter(disp)
            app.installEventFilter(disp)
            self._app_filter_installed = True
        self._inline_editor = ed
        self._inline_uid = uid
        self.hover_popup.pin_for_item(it, show=False)
        self.hover_popup.lock_for_item(it)
        self.hover_popup.show()
        self.hover_popup.raise_()
        sc.inline_editing = True
        return True

    def eventFilter(self, obj, ev):
        return super().eventFilter(obj, ev)

    def _belongs_to_edit_ui(self, w) -> bool:
        if w is None:
            return False
        if self.hover_popup.contains_widget(w) or w is self.hover_popup or self.hover_popup.isAncestorOf(w):
            return True
        if w is self or w is self.viewport() or self.isAncestorOf(w):
            return False
        top = w.window()
        if top is None:
            return False
        if top.windowType() in (Qt.WindowType.Popup, Qt.WindowType.ToolTip):
            return True
        parent = top.parentWidget()
        while parent is not None:
            if parent is self.hover_popup or self.hover_popup.isAncestorOf(parent) \
                    or parent is self or self.isAncestorOf(parent):
                return True
            parent = parent.parentWidget()
        return bool(top.isModal())

    def _check_inline_focus(self) -> None:
        pass

    def _app_click_outside(self, w) -> None:
        if self._inline_editor is None or w is None:
            return
        if self._belongs_to_edit_ui(w):
            return
        if w is self.viewport() or w is self:
            return
        top = w.window()
        if top is not None and top is not self.window() and not self.window().isAncestorOf(w):
            return
        self._finish_inline_edit(commit=True)

    def handle_app_mouse_press(self, obj, ev):
        if self._inline_editor is not None and ev.type() == QEvent.Type.MouseButtonPress \
                and isinstance(obj, QWidget):
            self._app_click_outside(obj)
        return super().eventFilter(obj, ev)

    def _finish_inline_edit(self, commit: bool = True):
        ed, uid = self._inline_editor, self._inline_uid
        if ed is None:
            return
        orig_text = getattr(self, "_inline_orig_text", "")
        orig_fs = getattr(self, "_inline_orig_font_size", None)
        orig_rect = getattr(self, "_inline_orig_rect", None)
        self._inline_editor = None
        self._inline_uid = None
        if hasattr(ed, "stop_timers"):
            ed.stop_timers()
        text = ed.text()
        min_box_rect = getattr(ed, "_min_box_rect", orig_rect)
        sc = self.scene()
        if ed.scene() is not None:
            ed.scene().removeItem(ed)
        if sc is not None:
            sc.inline_editing = False
        it = sc.item_by_uid(uid) if sc is not None and uid is not None else None
        cur_rect = QRectF(it.rect) if (it is not None and hasattr(it, "rect")) else orig_rect
        if it is not None:
            it._editing_inline = False
            if isinstance(it, TextItem):
                it._editing_inline_curved = False
            it.text = orig_text
            if orig_fs is not None and (not commit or getattr(it, "auto_fit", False)):
                it.font_size = orig_fs
            if orig_rect is not None and hasattr(it, "rect"):
                it.prepareGeometryChange()
                it.rect = QRectF(orig_rect)
            it.update()
        if commit and sc is not None and uid is not None and it is not None:
            if it.kind == "text" and not text.strip():
                sc.delete_items([it])
                it = None
            else:
                props = {"text": text}
                if isinstance(it, TextItem) and not it.curved:
                    target_rect = cur_rect if cur_rect is not None else it.rect
                    if getattr(it, "auto_fit", False):
                        props["rect"] = [target_rect.x(), target_rect.y(), target_rect.width(), target_rect.height()]
                        props["font_size"] = it.compute_auto_fit_size(target_rect, text)
                        props["auto_fit"] = True
                    else:
                        final_rect = it.compute_manual_box_rect(text, base_rect=min_box_rect)
                        props["rect"] = [final_rect.x(), final_rect.y(), final_rect.width(), final_rect.height()]
                sc.update_items([it], "Edit Text", **props)
        self.hover_popup.unlock()
        parent_editor = self.parent()
        if hasattr(parent_editor, "_sync_callout_text_field"):
            parent_editor._sync_callout_text_field()
            parent_editor._sync_step_text_field()
        it = sc.item_by_uid(uid) if sc is not None and uid is not None else None
        if it is not None and it.scene() is sc and it.isSelected():
            self.hover_popup.pin_for_item(it)
        elif it is None or not it.isSelected():
            self.hover_popup.unpin()

    # ---------------------------------------------------------- right-click menu
    def contextMenuEvent(self, e):
        sc = self.scene()
        if sc is None:
            return
        scene_pos = self.mapToScene(e.pos())
        menu = QMenu(self)
        has_cb = clipboard_has_snagpak_items() or clipboard_image() is not None
        if sc.marquee is not None and sc.marquee.contains_scene(scene_pos):
            # Case A: active marquee selection -> flattened marquee region
            menu.addAction("Copy", sc.copy_marquee_to_clipboard)
            paste_act = menu.addAction("Paste", lambda: sc.paste_from_clipboard(scene_pos))
            paste_act.setEnabled(has_cb)
            menu.addAction("Crop to Selection", sc.crop_to_selection)
            menu.addSeparator()
            menu.addAction("Clear Selection", sc.clear_marquee)
        else:
            ann = sc._annotation_at(scene_pos)
            if ann is not None:
                # Case B: floating element -> only the selected floating element(s)
                if not ann.isSelected():
                    sc.clearSelection()
                    if ann.group_id:
                        for m in sc.group_members(ann.group_id):
                            m.setSelected(True)
                    else:
                        ann.setSelected(True)
                menu.addAction("Copy", sc.copy_selected_items_to_clipboard)
                paste_act = menu.addAction("Paste", lambda: sc.paste_from_clipboard(scene_pos))
                paste_act.setEnabled(has_cb)
                sel = sc.selected_annotations()
                sel_gids = {i.group_id for i in sel}
                can_group = len(sel) >= 2 and not (len(sel_gids) == 1 and None not in sel_gids)
                can_ungroup = any(getattr(i, "group_id", None) for i in sel)
                if can_group or can_ungroup:
                    menu.addSeparator()
                    if can_group:
                        menu.addAction("Group", sc.group_selected)
                    if can_ungroup:
                        menu.addAction("Ungroup", sc.ungroup_selected)
                menu.addSeparator()
                if ann.has_text:
                    menu.addAction("Edit Text", lambda u=ann.uid: self.start_inline_edit(u))
                menu.addAction("Flatten Selected", sc.flatten_selected)
                menu.addSeparator()
                # Z-order: applies to the whole current floating selection
                # (the right-clicked element, or every selected element if it is part of one).
                menu.addAction("Bring to Front", sc.raise_selected)
                menu.addAction("Send to Back", sc.lower_selected)
                menu.addSeparator()
                menu.addAction("Delete", sc.delete_selected)
            else:
                # Case C: image background -> whole image with all floating elements
                menu.addAction("Copy", lambda: (copy_image_to_clipboard(sc.render_composite()),
                                                sc.status_message.emit(
                                                    "Copied image to clipboard (transparent alpha preserved)")))
                paste_act = menu.addAction("Paste", lambda: sc.paste_from_clipboard(scene_pos))
                paste_act.setEnabled(has_cb)
        qt_exec(menu, e.globalPos())
