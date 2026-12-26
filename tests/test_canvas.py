from squibild.qt import QPoint, QPointF, QRect, QRectF, Qt
from squibild.qt import QColor
from squibild.qt import QTest

from conftest import make_image
from squibild import effects
from squibild.canvas import CanvasScene, CanvasView
from squibild.items import KINDS, item_from_dict


def px(img, x, y):
    return img.pixelColor(x, y)


def test_all_items_roundtrip(scene):
    for kind in KINDS:
        uid = scene.add_annotation(kind, 20, 20)
        it = scene.item_by_uid(uid)
        clone = item_from_dict(it.to_dict())
        assert clone.to_dict() == it.to_dict()
    assert len(scene.annotation_items()) == len(KINDS)


def test_add_move_undo_redo(scene):
    uid = scene.add_annotation("rect", 10, 10, rect=[0, 0, 40, 30])
    it = scene.item_by_uid(uid)
    scene.move_items([it], 25, 5)
    assert (it.pos().x(), it.pos().y()) == (35, 15)
    scene.undo_stack.undo()
    assert (it.pos().x(), it.pos().y()) == (10, 10)
    scene.undo_stack.undo()
    assert scene.item_by_uid(uid) is None
    scene.undo_stack.redo(); scene.undo_stack.redo()
    assert scene.item_by_uid(uid).pos().x() == 35


def drag(qapp, view, a, b):
    from squibild.qt import QEvent, QPointF
    from squibild.qt import QMouseEvent
    vp = view.viewport()
    L, N = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    mods = Qt.KeyboardModifier.NoModifier
    for typ, pt, btn, btns in ((QEvent.Type.MouseButtonPress, a, L, L),
                               (QEvent.Type.MouseMove, (a + b) / 2, N, L),
                               (QEvent.Type.MouseMove, b, N, L),
                               (QEvent.Type.MouseButtonRelease, b, L, N)):
        p = QPointF(pt)
        qapp.sendEvent(vp, QMouseEvent(typ, p, QPointF(vp.mapToGlobal(p.toPoint())), btn, btns, mods))
    qapp.processEvents()


def test_mouse_drag_creates_and_moves(qapp, scene):
    view = CanvasView(scene)
    view.resize(600, 400)
    view.show()
    view.set_zoom(1.0)
    view.centerOn(100, 60)
    qapp.processEvents()
    scene.set_tool("rect")
    a = view.mapFromScene(QPointF(20, 20)); b = view.mapFromScene(QPointF(80, 70))
    drag(qapp, view, a, b)
    items = scene.annotation_items()
    assert len(items) == 1 and items[0].kind == "rect"
    assert abs(items[0].rect.width() - 60) <= 2
    scene.set_tool("select")
    it = items[0]
    it.setSelected(True)
    start = view.mapFromScene(QPointF(35, 45))   # inside the shape
    end = view.mapFromScene(QPointF(55, 65))
    drag(qapp, view, start, end)
    assert abs(it.pos().x() - 40) <= 2
    scene.undo_stack.undo()
    assert abs(it.pos().x() - 20) <= 2
    view.close()


def test_step_numbers_increment_and_reset(scene):
    scene.set_tool("step")
    for i in range(3):
        scene.add_annotation("step", 10 + i * 40, 10)
    nums = sorted(i.number for i in scene.annotation_items())
    assert nums == [1, 2, 3]
    scene.undo_stack.undo()
    assert scene.step_counter == 3
    scene.reset_steps()
    assert scene.add_annotation("step", 0, 0) and scene.step_counter == 2


def test_flatten_selected_and_undo(scene):
    before = px(scene.base_image, 22, 60)
    keep = scene.add_annotation("ellipse", 120, 10, rect=[0, 0, 40, 40])
    uid = scene.add_annotation("rect", 10, 50, rect=[0, 0, 60, 40], fill="#FF00FF00", width=0.0)
    scene.item_by_uid(uid).setSelected(True)
    assert scene.flatten_selected()
    assert scene.item_by_uid(uid) is None
    assert scene.item_by_uid(keep) is not None
    assert px(scene.base_image, 22, 60) == QColor("#00ff00")
    scene.undo_stack.undo()
    assert scene.item_by_uid(uid) is not None
    assert px(scene.base_image, 22, 60) == before
    scene.undo_stack.redo()
    assert scene.item_by_uid(uid) is None


def test_flatten_all(scene):
    scene.add_annotation("highlight", 0, 0, rect=[0, 0, 50, 50])
    scene.add_annotation("arrow", 0, 0, p1=[60, 60], p2=[150, 100])
    assert scene.flatten()
    assert scene.annotation_items() == []
    c = px(scene.base_image, 2, 5)   # white stripe * yellow highlight
    assert c.red() > 240 and c.green() > 220 and c.blue() < 200
    scene.undo_stack.undo()
    assert len(scene.annotation_items()) == 2


def test_crop_overlay_apply_and_undo(scene):
    uid = scene.add_annotation("rect", 50, 50, rect=[0, 0, 10, 10])
    scene.set_tool("crop")
    scene.crop_overlay.set_scene_rect(QRectF(40, 20, 100, 60))
    assert scene.apply_crop()
    assert (scene.base_image.width(), scene.base_image.height()) == (100, 60)
    assert scene.item_by_uid(uid).pos() == QPointF(10, 30)
    assert scene.tool == "select" and scene.crop_overlay is None
    scene.undo_stack.undo()
    assert scene.base_image.width() == 200
    assert scene.item_by_uid(uid).pos() == QPointF(50, 50)


def test_crop_escape_cancels(scene):
    from squibild.qt import QKeyEvent
    from squibild.qt import QEvent
    scene.set_tool("crop")
    scene.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
    assert scene.tool == "select" and scene.base_image.width() == 200


def test_canvas_drag_handles_expand_and_reduce(scene):
    uid = scene.add_annotation("rect", 10, 10)
    h = scene.handles["br"]
    h.begin_drag(); h.drag_to(QPointF(300, 220))
    assert scene.preview.isVisible()
    h.finish()
    assert (scene.base_image.width(), scene.base_image.height()) == (300, 220)
    assert px(scene.base_image, 290, 210).alpha() == 0
    h = scene.handles["tl"]
    h.begin_drag(); h.drag_to(QPointF(-40, -30)); h.finish()   # expand up-left
    assert (scene.base_image.width(), scene.base_image.height()) == (340, 250)
    assert scene.item_by_uid(uid).pos() == QPointF(50, 40)
    h = scene.handles["r"]
    h.begin_drag(); h.drag_to(QPointF(200, 10)); h.finish()    # reduce from the right
    assert scene.base_image.width() == 200
    for _ in range(3):
        scene.undo_stack.undo()
    assert (scene.base_image.width(), scene.base_image.height()) == (200, 120)
    assert scene.item_by_uid(uid).pos() == QPointF(10, 10)


def test_canvas_handle_real_mouse_drag(qapp, scene):
    view = CanvasView(scene)
    view.resize(700, 500); view.show(); view.set_zoom(1.0); view.centerOn(100, 60)
    qapp.processEvents()
    a = view.mapFromScene(QPointF(200, 120))
    b = view.mapFromScene(QPointF(260, 150))
    drag(qapp, view, a, b)
    assert (scene.base_image.width(), scene.base_image.height()) == (260, 150)
    view.close()


def test_canvas_size_dialog_api(qapp, scene):
    from squibild.editor import CanvasSizeDialog
    scene.resize_canvas(400, 200, anchor=(0, 0), fill=QColor("black"))
    assert scene.base_image.size().width() == 400
    assert px(scene.base_image, 399, 199) == QColor("black")
    assert px(scene.base_image, 0, 0) == px(make_image(), 0, 0)
    scene.undo_stack.undo()
    scene.resize_canvas(100, 60, anchor=(0.5, 0.5))   # reduce, centred
    assert px(scene.base_image, 0, 0) == px(make_image(), 50, 30)
    scene.undo_stack.undo()
    d = CanvasSizeDialog(200, 120)
    d.pads["left"].setValue(20); d.pads["bottom"].setValue(30)
    d.fill_combo.setCurrentIndex(0)  # transparent (v2 default)
    assert d.width_spin.value() == 220 and d.height_spin.value() == 150
    d.apply_to(scene)
    assert (scene.base_image.width(), scene.base_image.height()) == (220, 150)
    assert px(scene.base_image, 5, 5).alpha() == 0


def test_blur_and_pixelate_live_and_flattened(scene):
    orig = scene.base_image.copy()
    uid = scene.add_annotation("blur", 20, 20, rect=[0, 0, 80, 60], mode="pixelate", strength=12)
    it = scene.item_by_uid(uid)
    srect, img = it.processed_region()
    assert srect == QRect(20, 20, 80, 60)
    region = orig.copy(srect)
    assert img.size() == region.size() and img != region
    comp = scene.render_composite()
    assert comp.pixelColor(30, 30) == img.pixelColor(10, 10)
    assert scene.base_image == orig                 # non destructive until flatten
    scene.update_items([it], mode="blur", strength=8)
    _, blurred = it.processed_region()
    assert blurred != img
    scene.flatten()
    assert scene.base_image.copy(srect) == blurred


def test_effects(scene):
    uid = scene.add_annotation("rect", 10, 10)
    scene.apply_effect("border", width=5, color=QColor("red"))
    assert (scene.base_image.width(), scene.base_image.height()) == (210, 130)
    assert px(scene.base_image, 1, 1) == QColor("red")
    assert scene.item_by_uid(uid).pos() == QPointF(15, 15)
    scene.undo_stack.undo()
    scene.apply_effect("drop_shadow", offset=8, radius=6)
    w, h = scene.base_image.width(), scene.base_image.height()
    assert w > 200 and h > 120
    assert px(scene.base_image, 0, 0).alpha() == 0
    assert px(scene.base_image, w - 14, h - 14).alpha() > 0      # shadow present
    scene.undo_stack.undo()
    img, shift = effects.torn_edge(make_image(), depth=10, shadow=False)
    assert img.size() == make_image().size() and shift == QPoint(0, 0)
    bottom_alpha = [img.pixelColor(x, 119).alpha() for x in range(200)]
    assert 0 in bottom_alpha and img.pixelColor(100, 50).alpha() == 255
    scene.apply_effect("torn_edge")
    assert scene.undo_stack.count() == 2


def test_delete_raise_lower_and_text(scene):
    a = scene.add_annotation("rect", 0, 0)
    b = scene.add_annotation("text", 0, 0)
    ia, ib = scene.item_by_uid(a), scene.item_by_uid(b)
    ia.setSelected(True)
    scene.raise_selected()
    assert ia.zValue() > ib.zValue()
    scene.lower_selected()
    assert ia.zValue() < ib.zValue()
    scene.set_item_text(b, "Hello")
    assert scene.item_by_uid(b).text == "Hello"
    scene.undo_stack.undo()
    assert scene.item_by_uid(b).text == "Text"
    scene.clearSelection(); scene.item_by_uid(a).setSelected(True)
    scene.delete_selected()
    assert scene.item_by_uid(a) is None
    scene.undo_stack.undo()
    assert scene.item_by_uid(a) is not None


def test_item_resize_handle(scene):
    uid = scene.add_annotation("rect", 0, 0, rect=[0, 0, 50, 50])
    it = scene.item_by_uid(uid)
    it.move_handle("br", QPointF(90, 70))
    assert it.rect == QRectF(0, 0, 90, 70)
    step = scene.item_by_uid(scene.add_annotation("step", 0, 0))
    step.move_handle("br", QPointF(80, 50))
    assert step.rect.width() == step.rect.height()
    call = scene.item_by_uid(scene.add_annotation("callout", 0, 0))
    call.move_handle("tail", QPointF(-30, 200))
    assert call.tail == QPointF(-30, 200)
    assert call.bubble_path().contains(QPointF(-29, 198)) or call.content_rect().contains(QPointF(-30, 200))


def test_export_formats(scene, tmp_path):
    from squibild.editor import export_image
    from squibild.qt import QImage
    img = scene.render_composite()
    for ext in ("png", "jpg", "webp"):
        p = tmp_path / f"out.{ext}"
        assert export_image(img, str(p)), ext
        assert p.exists() and p.stat().st_size > 0
    assert QImage(str(tmp_path / "out.png")).size() == img.size()
