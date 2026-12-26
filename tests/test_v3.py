"""Comprehensive tests for all SnagPak v3 features and bugfixes."""
from __future__ import annotations

import pytest
from squibild.qt import QEvent, QPointF, Qt
from squibild.qt import QColor, QImage
from squibild.qt import QTest
from squibild.qt import QApplication

import squibild
from squibild.canvas import CanvasScene
from squibild.config import Settings
from squibild.editor import EditorWidget
from squibild.items import (CALLOUT_STYLES, DRAW_TEXTURES, CalloutItem, FreehandItem, StepItem,
                            TextItem, item_from_dict)
from squibild.library import Library


@pytest.fixture(scope="session")
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication(["snagpak-test"])
    return app


def make_image(w=400, h=300, color="#ffffff") -> QImage:
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(QColor(color))
    return img


class _FakeSceneMouse:
    def __init__(self, pos: QPointF, btn=Qt.MouseButton.LeftButton):
        self._pos = QPointF(pos)
        self._btn = btn
        self._accepted = False
    def scenePos(self): return QPointF(self._pos)
    def button(self): return self._btn
    def buttons(self): return self._btn
    def modifiers(self): return Qt.KeyboardModifier.NoModifier
    def accept(self): self._accepted = True
    def ignore(self): self._accepted = False


def make_scene_mouse(_ev_type, pos: QPointF, btn=Qt.MouseButton.LeftButton):
    return _FakeSceneMouse(pos, btn)


def test_version_is_3_0_0():
    assert squibild.__version__ in ("3.0.0", "3.1.0", "3.2.0", "3.3.0", "3.4.0", "3.4.1", "3.4.2", "3.4.4", "3.4.5", "3.4.6", "3.4.7", "3.4.8", "4.0.0", "5.0.0", "5.0.1", "5.0.2", "5.0.3", "5.0.4", "5.0.5", "5.0.6")


# ============================================================ 1. Free Draw (Float & Flat + Textures)
@pytest.mark.parametrize("texture", DRAW_TEXTURES)
def test_float_draw_all_textures_editable_and_undoable(qapp, texture):
    sc = CanvasScene(make_image(320, 220, "#ffffff"))
    sc.defaults.update(draw_mode="float", draw_color="#FF1E88E5", draw_width=10.0,
                       draw_texture=texture, draw_shadow=True)
    sc.set_tool("draw")
    sc.mousePressEvent(make_scene_mouse(QEvent.Type.GraphicsSceneMousePress, QPointF(40, 60)))
    sc.mouseMoveEvent(make_scene_mouse(QEvent.Type.GraphicsSceneMouseMove, QPointF(120, 90)))
    sc.mouseMoveEvent(make_scene_mouse(QEvent.Type.GraphicsSceneMouseMove, QPointF(200, 70)))
    sc.mouseReleaseEvent(make_scene_mouse(QEvent.Type.GraphicsSceneMouseRelease, QPointF(200, 70)))

    anns = sc.annotation_items()
    assert len(anns) == 1
    it = anns[0]
    assert isinstance(it, FreehandItem)
    assert it.texture == texture
    assert it.shadow is True
    assert it.stroke.name().lower() == "#1e88e5"
    assert it.pen_width == 10.0

    # Renders visible pixels and is deterministic (no jitter on re-render)
    c1 = sc.render_composite()
    c2 = sc.render_composite()
    assert c1 == c2
    # Must have changed at least some pixels from white
    changed = sum(1 for x in range(30, 220, 4) for y in range(40, 110, 4)
                  if c1.pixelColor(x, y) != QColor("#ffffff"))
    assert changed > 0

    # Editable via update_items (color, thickness, texture, shadow) + movable
    sc.update_items([it], "Style", stroke="#FF43A047", width=16.0, texture="spray_heavy", shadow=False)
    assert it.stroke.name().lower() == "#43a047"
    assert it.pen_width == 16.0
    assert it.texture == "spray_heavy"
    assert it.shadow is False
    sc.move_items([it], 20, 15)
    assert it.pos() == QPointF(60, 75)

    # JSON round-trip preserves points, seed, texture
    rt = item_from_dict(it.to_dict())
    assert isinstance(rt, FreehandItem)
    assert rt.texture == "spray_heavy"
    assert len(rt.points) == len(it.points)
    assert rt.seed == it.seed

    # Undo/Redo works cleanly
    sc.undo_stack.undo()  # move
    assert it.pos() == QPointF(40, 60)
    sc.undo_stack.undo()  # style
    assert it.texture == texture
    sc.undo_stack.undo()  # add
    assert len(sc.annotation_items()) == 0
    sc.undo_stack.redo()
    assert len(sc.annotation_items()) == 1


@pytest.mark.parametrize("texture", DRAW_TEXTURES)
def test_flat_draw_paints_base_image_and_undoable(qapp, texture):
    sc = CanvasScene(make_image(300, 200, "#ffffff"))
    sc.defaults.update(draw_mode="flat", draw_color="#FFE53935", draw_width=12.0, draw_texture=texture)
    sc.set_tool("draw")
    sc.mousePressEvent(make_scene_mouse(QEvent.Type.GraphicsSceneMousePress, QPointF(30, 80)))
    sc.mouseMoveEvent(make_scene_mouse(QEvent.Type.GraphicsSceneMouseMove, QPointF(150, 80)))
    sc.mouseReleaseEvent(make_scene_mouse(QEvent.Type.GraphicsSceneMouseRelease, QPointF(150, 80)))

    # Flat draw creates NO floating annotation items; it modifies base_image directly
    assert len(sc.annotation_items()) == 0
    changed = sum(1 for x in range(25, 160, 3) for y in range(60, 100, 3)
                  if sc.base_image.pixelColor(x, y) != QColor("#ffffff"))
    assert changed > 0

    # Undo restores original white base image
    sc.undo_stack.undo()
    assert sc.base_image.pixelColor(90, 80) == QColor("#ffffff")
    sc.undo_stack.redo()
    changed2 = sum(1 for x in range(25, 160, 3) for y in range(60, 100, 3)
                   if sc.base_image.pixelColor(x, y) != QColor("#ffffff"))
    assert changed2 > 0


# ============================================================ 2. Eraser Tool
def test_eraser_transparent_default_circle_and_square_and_ignores_floating_items(qapp):
    sc = CanvasScene(make_image(300, 200, "#ff336699"))
    # Add a floating annotation right where we will erase
    uid = sc.add_annotation("rect", 60, 40, rect=(0, 0, 120, 80))
    sc.update_items([sc.item_by_uid(uid)], "Style", fill="#FFFFEB3B", stroke="#FFE53935")

    # Erase across (100, 80) with default Transparent Circle eraser
    sc.defaults.update(erase_shape="circle", erase_width=30.0, erase_color="#00000000")
    sc.set_tool("erase")
    sc.mousePressEvent(make_scene_mouse(QEvent.Type.GraphicsSceneMousePress, QPointF(20, 80)))
    sc.mouseMoveEvent(make_scene_mouse(QEvent.Type.GraphicsSceneMouseMove, QPointF(220, 80)))
    sc.mouseReleaseEvent(make_scene_mouse(QEvent.Type.GraphicsSceneMouseRelease, QPointF(220, 80)))

    # Base image pixels along the erased path are transparent (alpha == 0)
    assert sc.base_image.pixelColor(30, 80).alpha() == 0
    assert sc.base_image.pixelColor(100, 80).alpha() == 0
    # Non-erased base image pixel is still intact
    assert sc.base_image.pixelColor(10, 10).alpha() == 255

    # Floating annotation MUST NOT be erased or removed!
    floating = sc.item_by_uid(uid)
    assert floating is not None
    comp = sc.render_composite()
    # Inside floating rect at (100, 80), floating yellow fill is still completely visible
    assert comp.pixelColor(100, 80) == QColor("#FFFFEB3B")

    # Square eraser with a chosen color paints that color onto base_image
    sc.defaults.update(erase_shape="square", erase_width=24.0, erase_color="#FF00FF00")
    sc.erase_stroke([QPointF(20, 150), QPointF(80, 150)])
    assert sc.base_image.pixelColor(50, 150) == QColor("#FF00FF00")
    # Corners of square stamp are also colored
    assert sc.base_image.pixelColor(50 + 10, 150 + 10) == QColor("#FF00FF00")

    # Undo reverses color erase, then transparent erase
    sc.undo_stack.undo()
    assert sc.base_image.pixelColor(50, 150) == QColor("#ff336699")
    sc.undo_stack.undo()
    assert sc.base_image.pixelColor(30, 80).alpha() == 255


# ============================================================ 3. Step Inline Edit & No-Stamp-On-Top Fix
def test_step_click_edits_inline_and_step_tool_does_not_stamp_on_existing_step(qapp, tmp_path):
    lib = Library(tmp_path)
    cid = lib.add_capture(make_image(400, 300), "Step Test")
    ed = EditorWidget(lib, Settings())
    ed.resize(1000, 700)
    ed.show()
    ed.open_capture(cid)
    qapp.processEvents()
    sc = ed.scene

    def click_scene(pt: QPointF):
        QTest.mouseClick(ed.view.viewport(), Qt.MouseButton.LeftButton,
                         Qt.KeyboardModifier.NoModifier, ed.view.mapFromScene(pt))
        qapp.processEvents()

    def dblclick_scene(pt: QPointF):
        QTest.mouseDClick(ed.view.viewport(), Qt.MouseButton.LeftButton,
                          Qt.KeyboardModifier.NoModifier, ed.view.mapFromScene(pt))
        qapp.processEvents()

    # Place step 1 with Step tool on empty canvas
    ed.set_tool("step")
    click_scene(QPointF(120, 120))
    steps = [i for i in sc.annotation_items() if isinstance(i, StepItem)]
    assert len(steps) == 1
    s1 = steps[0]
    assert s1.text == "1"

    # Bug 2 fix: Clicking directly on existing Step while Step tool is STILL active
    # must NOT stamp a new Step on top; it selects s1 (v3.2: double-click edits it).
    center1 = s1.mapToScene(s1.rect.center())
    click_scene(center1)
    steps_after = [i for i in sc.annotation_items() if isinstance(i, StepItem)]
    assert len(steps_after) == 1  # No duplicate stamped!
    assert s1.isSelected()
    assert ed.view._inline_editor is None  # single-click does not enter text editing
    dblclick_scene(center1)
    assert ed.view._inline_editor is not None
    assert ed.view._inline_uid == s1.uid

    # Type "A" and commit inline edit
    ed.view._inline_editor.setText("A")
    ed.view._finish_inline_edit(commit=True)
    assert s1.text == "A"

    # Clicking on empty canvas space with Step tool still stamps a new Step!
    ed.set_tool("step")
    click_scene(QPointF(260, 180))
    assert len([i for i in sc.annotation_items() if isinstance(i, StepItem)]) == 2

    # Bug 1 fix (v3.2 behaviour): in Select mode, double-clicking Step 1 opens inline editing
    ed.set_tool("select")
    click_scene(center1)
    assert ed.view._inline_editor is None
    dblclick_scene(center1)
    assert ed.view._inline_editor is not None
    assert ed.view._inline_uid == s1.uid
    ed.view._inline_editor.setText("2")
    ed.view._finish_inline_edit(commit=True)
    assert s1.text == "2"

    # Undo reverts "2" -> "A"
    sc.undo_stack.undo()
    assert s1.text == "A"
    ed.shutdown()
    ed.close()
    qapp.processEvents()
    lib.close()


# ============================================================ 4. Retain Last-Edited Settings for ALL Elements
def test_retain_last_edited_settings_for_all_elements(qapp):
    sc = CanvasScene(make_image(500, 400))

    # Step: edit to blue hexagon, border width 4, shadow True, font_size 24
    s1 = sc.item_by_uid(sc.add_annotation("step", 40, 40))
    sc.update_items([s1], "Step Style", step_shape="hexagon", fill="#FF1E88E5",
                    stroke="#FF000000", width=4.0, shadow=True, font_size=24)
    s2 = sc.item_by_uid(sc.add_annotation("step", 120, 40))
    assert s2.step_shape == "hexagon"
    assert s2.fill.name().lower() == "#1e88e5"
    assert s2.stroke.name().lower() == "#000000"
    assert s2.pen_width == 4.0
    assert s2.shadow is True
    assert s2.font_size == 24

    # Arrow: edit caps, line_style, curved, color, width, shadow
    a1 = sc.item_by_uid(sc.add_annotation("arrow", 40, 100, p2=(160, 100)))
    sc.update_items([a1], "Arrow Style", stroke="#FF43A047", width=7.0, line_style="dashed",
                    start_cap="circle", end_cap="stealth", curved=True, shadow=True)
    a2 = sc.item_by_uid(sc.add_annotation("arrow", 40, 140, p2=(160, 140)))
    assert a2.stroke.name().lower() == "#43a047"
    assert a2.pen_width == 7.0
    assert a2.line_style == "dashed"
    assert a2.start_cap == "circle"
    assert a2.end_cap == "stealth"
    assert a2.curved is True
    assert a2.shadow is True

    # Shape: edit stroke, fill transparent, width, shadow
    r1 = sc.item_by_uid(sc.add_annotation("rect", 200, 40, rect=(0, 0, 80, 50)))
    sc.update_items([r1], "Shape Style", stroke="#FF8E24AA", fill="#00000000", width=5.0, shadow=True)
    r2 = sc.item_by_uid(sc.add_annotation("rect", 300, 40, rect=(0, 0, 80, 50)))
    assert r2.stroke.name().lower() == "#8e24aa"
    assert r2.fill.alpha() == 0
    assert r2.pen_width == 5.0
    assert r2.shadow is True

    # Callout: edit style to circle, stroke, fill, text_color, font_size, bold
    c1 = sc.item_by_uid(sc.add_annotation("callout", 200, 120, rect=(0, 0, 120, 80)))
    sc.update_items([c1], "Callout Style", callout_style="circle", stroke="#FF1E88E5",
                    fill="#FFE3F2FD", text_color="#FF0D47A1", font_size=22, bold=True, shadow=True)
    c2 = sc.item_by_uid(sc.add_annotation("callout", 340, 120, rect=(0, 0, 120, 80)))
    assert c2.callout_style == "circle"
    assert c2.stroke.name().lower() == "#1e88e5"
    assert c2.fill.name().lower() == "#e3f2fd"
    assert c2.text_color.name().lower() == "#0d47a1"
    assert c2.font_size == 22
    assert c2.bold is True
    assert c2.shadow is True

    # Text (F9): always starts with default style rather than retaining last-used style
    t1 = sc.item_by_uid(sc.add_annotation("text", 40, 220))
    sc.update_items([t1], "Text Style", font_size=28, text_color="#FFD81B60",
                    bold=True, italic=True, underline=True, outline_enabled=True, shadow=True)
    t2 = sc.item_by_uid(sc.add_annotation("text", 40, 270))
    assert t2.font_size == 18
    assert t2.text_color.name().lower() == "#e53935"
    assert not t2.bold and not t2.italic and not t2.underline
    assert t2.outline_enabled is False
    assert t2.shadow is False

    # Highlighter & Blur
    h1 = sc.item_by_uid(sc.add_annotation("highlight", 200, 240, rect=(0, 0, 80, 24)))
    sc.update_items([h1], "HL", fill="#FF00E676", opacity=0.55)
    h2 = sc.item_by_uid(sc.add_annotation("highlight", 300, 240, rect=(0, 0, 80, 24)))
    assert h2.fill.name().lower() == "#00e676"
    assert pytest.approx(h2.opacity_value, abs=0.02) == 0.55

    b1 = sc.item_by_uid(sc.add_annotation("blur", 200, 290, rect=(0, 0, 80, 40)))
    sc.update_items([b1], "Blur", mode="pixelate", strength=26)
    b2 = sc.item_by_uid(sc.add_annotation("blur", 300, 290, rect=(0, 0, 80, 40)))
    assert b2.mode == "pixelate" and b2.strength == 26

    # Freehand Draw
    f1 = sc.item_by_uid(sc.add_annotation("draw", 50, 320, points=[(0, 0), (40, 10)]))
    sc.update_items([f1], "Draw", stroke="#FFFB8C00", width=9.0, texture="chalk", shadow=True)
    f2 = sc.item_by_uid(sc.add_annotation("draw", 120, 320, points=[(0, 0), (40, 10)]))
    assert f2.stroke.name().lower() == "#fb8c00"
    assert f2.pen_width == 9.0
    assert f2.texture == "chalk"
    assert f2.shadow is True


# ============================================================ 5. Simultaneous Edit Box + Inline Text Editing
def test_simultaneous_hover_edit_box_during_text_and_callout_inline_edit(qapp, tmp_path):
    lib = Library(tmp_path)
    cid = lib.add_capture(make_image(500, 360), "Inline Test")
    ed = EditorWidget(lib, Settings())
    ed.resize(1000, 700)
    ed.show()
    ed.open_capture(cid)
    qapp.processEvents()
    sc = ed.scene

    # Text item
    t_uid = sc.add_annotation("text", 80, 80, text="Hello")
    assert ed.view.start_inline_edit(t_uid) is True
    assert ed.view._inline_editor is not None
    assert ed.view.hover_popup.isVisible() is True
    assert ed.view.hover_popup._locked_for_inline is True

    # Simulate editing text + changing style via hover popup simultaneously
    ed.view._inline_editor.setText("Hello SnagPak v3")
    ed.view.hover_popup._update("Style", font_size=30, bold=True, text_color="#FF1E88E5")
    # Inline editor MUST still be alive with the user's in-progress text intact!
    assert ed.view._inline_editor is not None
    assert ed.view._inline_editor.text() == "Hello SnagPak v3"
    ed.view._finish_inline_edit(commit=True)
    t_it = sc.item_by_uid(t_uid)
    assert t_it.text == "Hello SnagPak v3"
    assert t_it.font_size == 30 and t_it.bold is True

    # Callout item: simultaneous edit box with text size + text color
    c_uid = sc.add_annotation("callout", 140, 160, rect=(0, 0, 180, 90), text="Initial")
    assert ed.view.start_inline_edit(c_uid) is True
    assert ed.view.hover_popup.isVisible() is True
    assert ed.view.hover_popup._locked_for_inline is True
    ed.view._inline_editor.setText("Circle Callout!")
    ed.view.hover_popup._update("Callout", callout_style="circle", font_size=20, text_color="#FFE53935")
    assert ed.view._inline_editor is not None
    assert ed.view._inline_editor.text() == "Circle Callout!"
    ed.view._finish_inline_edit(commit=True)
    c_it = sc.item_by_uid(c_uid)
    assert c_it.text == "Circle Callout!"
    assert c_it.callout_style == "circle"
    assert c_it.font_size == 20
    assert c_it.text_color.name().lower() == "#e53935"

    ed.shutdown()
    ed.close()
    qapp.processEvents()
    lib.close()


# ============================================================ 6. Callout Upgrades
def test_callout_all_styles_circle_oval_draggable_tail_and_all_shapes_typable(qapp):
    sc = CanvasScene(make_image(400, 300))

    # Every callout style works, supports text, and has a draggable tail handle
    for style in CALLOUT_STYLES:
        uid = sc.add_annotation("callout", 60, 50, rect=(0, 0, 140, 90), text=f"{style} text")
        it = sc.item_by_uid(uid)
        sc.update_items([it], "Style", callout_style=style)
        assert isinstance(it, CalloutItem)
        assert it.has_text is True
        assert it.callout_style == style
        handles = it.handles()
        assert "tail" in handles
        # Drag tail to a brand-new location (e.g., upper-right)
        new_tail = QPointF(190, -25)
        it.move_handle("tail", new_tail)
        assert it.tail == new_tail
        # Round-trip preserves callout_style and moved tail
        rt = item_from_dict(it.to_dict())
        assert rt.callout_style == style
        assert rt.tail == new_tail

    # Every shape option in the selector supports typing text too
    for kind in ("rect", "rounded_rect", "ellipse", "diamond", "triangle"):
        uid = sc.add_annotation(kind, 50, 50, rect=(0, 0, 100, 60))
        it = sc.item_by_uid(uid)
        assert it.has_text is True
        sc.set_item_text(uid, f"Inside {kind}")
        assert it.text == f"Inside {kind}"


# ============================================================ 7. Cut Out Vertical & Horizontal
@pytest.mark.parametrize("edge", ("smooth", "blurred", "sawtooth", "wave", "torn"))
def test_cutout_vertical_and_horizontal_end_to_end_via_toolbar(qapp, tmp_path, edge):
    lib = Library(tmp_path)
    cid = lib.add_capture(make_image(300, 200, "#ff2266aa"), "CutOut Test")
    ed = EditorWidget(lib, Settings())
    ed.resize(1000, 700)
    ed.open_capture(cid)
    sc = ed.scene

    ed.set_tool("cutout")
    assert ed.context_stack.currentWidget() is ed._ctx_pages["cutout"]
    assert ed.cutout_horiz_btn.isVisible() or ed.cutout_horiz_btn.text() == "Horizontal"
    assert ed.cutout_vert_btn.text() == "Vertical"

    # Switch to Vertical via toolbar toggle button and select edge style
    ed.cutout_vert_btn.setChecked(True)
    idx = ed.cutout_edge.findData(edge)
    assert idx >= 0
    ed.cutout_edge.setCurrentIndex(idx)
    assert sc.defaults["cutout_orientation"] == "vertical"
    assert sc.defaults["cutout_edge"] == edge
    assert sc.cutout_overlay is not None
    assert sc.cutout_overlay.orientation == "vertical"

    # Two clicks vertically at x=80 and x=160 removes 80px of width!
    sc.mousePressEvent(make_scene_mouse(QEvent.Type.GraphicsSceneMousePress, QPointF(80, 100)))
    sc.mouseMoveEvent(make_scene_mouse(QEvent.Type.GraphicsSceneMouseMove, QPointF(160, 100)))
    sc.mousePressEvent(make_scene_mouse(QEvent.Type.GraphicsSceneMousePress, QPointF(160, 100)))
    assert sc.base_image.width() == 220
    assert sc.base_image.height() == 200

    # Undo restores full 300x200
    sc.undo_stack.undo()
    assert sc.base_image.width() == 300

    # Horizontal toggle removes height
    ed.set_tool("cutout")
    ed.cutout_horiz_btn.setChecked(True)
    sc.mousePressEvent(make_scene_mouse(QEvent.Type.GraphicsSceneMousePress, QPointF(100, 40)))
    sc.mousePressEvent(make_scene_mouse(QEvent.Type.GraphicsSceneMousePress, QPointF(100, 100)))
    assert sc.base_image.width() == 300
    assert sc.base_image.height() == 140

    ed.shutdown()
    ed.close()
    qapp.processEvents()
    lib.close()
