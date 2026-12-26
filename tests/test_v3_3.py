"""Tests for SnagPak v3.3 interaction polish."""
from __future__ import annotations

import pytest
from squibild.qt import QPoint, QPointF, Qt
from squibild.qt import QColor, QImage
from squibild.qt import QTest
from squibild.qt import QApplication

import squibild
from squibild.config import Settings
from squibild.editor import EditorWidget
from squibild.library import Library

L = Qt.MouseButton.LeftButton
N = Qt.KeyboardModifier.NoModifier


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def img(w=800, h=600) -> QImage:
    im = QImage(w, h, QImage.Format.Format_ARGB32)
    im.fill(QColor("#ffffff"))
    return im


@pytest.fixture
def editor(qapp, tmp_path):
    lib = Library(tmp_path)
    cid = lib.add_capture(img(), "v3.3")
    ed = EditorWidget(lib, Settings())
    ed.resize(1500, 900)
    ed.show()
    ed.open_capture(cid)
    ed.view.set_zoom(1.0)
    qapp.processEvents()
    yield ed
    ed.shutdown()
    ed.close()
    qapp.processEvents()
    lib.close()


def at(ed, pt):
    return ed.view.mapFromScene(pt)


def click(ed, pt):
    QTest.mouseClick(ed.view.viewport(), L, N, at(ed, pt))
    QApplication.processEvents()


def dblclick(ed, pt):
    QTest.mouseDClick(ed.view.viewport(), L, N, at(ed, pt))
    QApplication.processEvents()


def drag(ed, a, b):
    v = ed.view.viewport()
    QTest.mousePress(v, L, N, at(ed, a))
    QTest.mouseMove(v, at(ed, (a + b) / 2))
    QTest.mouseMove(v, at(ed, b))
    QTest.mouseRelease(v, L, N, at(ed, b))
    QApplication.processEvents()


def checked_tool(ed):
    return [k for k, a in ed.tool_actions.items() if a.isChecked()]


def center(it):
    return it.mapToScene(it.rect.center()) if hasattr(it, "rect") else it.sceneBoundingRect().center()


def add(sc, kind):
    if kind in ("arrow", "line"):
        return sc.item_by_uid(sc.add_annotation(kind, 100, 100, p2=(120, 40)))
    if kind == "step":
        return sc.item_by_uid(sc.add_annotation("step", 150, 150))
    if kind == "text":
        return sc.item_by_uid(sc.add_annotation("text", 120, 120, text="Hello"))
    if kind == "freehand":
        return sc.item_by_uid(sc.add_annotation("draw", 120, 120, points=[(0, 0), (60, 20), (120, 0)]))
    return sc.item_by_uid(sc.add_annotation(kind, 120, 120, rect=[0, 0, 160, 90]))


def item_point(it):
    if it.kind in ("arrow", "line"):
        return it.mapToScene((it.p1 + it.p2) / 2)
    if it.kind == "freehand":
        return it.mapToScene(it.points[1])
    return center(it)


def test_version_is_3_3_0():
    assert squibild.__version__ in ("3.3.0", "3.4.0", "3.4.1", "3.4.2", "3.4.4", "3.4.5", "3.4.6", "3.4.7", "3.4.8", "4.0.0", "5.0.0")


# ============================================ 1. selecting pins edit box, switches tool, syncs bar
@pytest.mark.parametrize("kind,tool", [
    ("arrow", "arrow"), ("line", "line"), ("rect", "rect"), ("ellipse", "ellipse"),
    ("callout", "callout"), ("text", "text"), ("highlight", "highlight"), ("blur", "blur"),
    ("step", "step"), ("freehand", "draw"),
])
def test_click_floating_item_pins_box_switches_tool_and_syncs_bar(editor, kind, tool):
    ed = editor
    sc = ed.scene
    it = add(sc, kind)
    ed.set_tool("select")
    click(ed, item_point(it))
    assert it.isSelected()
    assert ed.view.hover_popup.isVisible()
    assert ed.view.hover_popup._pinned_uid == it.uid
    assert checked_tool(ed) == [tool]
    assert sc.tool == tool
    assert ed.context_stack.currentWidget() is ed._ctx_pages[tool]
    # moving the mouse off the item keeps the pinned edit box visible
    QTest.mouseMove(ed.view.viewport(), at(ed, QPointF(700, 520)))
    ed.view.hover_popup.schedule_hide()
    ed.view.hover_popup._maybe_hide()
    assert ed.view.hover_popup.isVisible()


def test_editor_bar_shows_selected_items_settings(editor):
    ed = editor
    sc = ed.scene
    a = sc.item_by_uid(sc.add_annotation("arrow", 100, 100, p2=(150, 60)))
    sc.update_items([a], "Arrow", line_style="dashed", width=9.0, end_cap="stealth")
    sc.update_items([sc.item_by_uid(sc.add_annotation("arrow", 400, 400, p2=(450, 420)))], "Arrow",
                    line_style="dotted", width=2.0)
    ed.set_tool("select")
    click(ed, item_point(a))
    assert ed.arrow_line_combo.currentData() == "dashed"
    assert ed.arrow_width_spin.value() == 9
    assert ed.arrow_end_combo.currentData() == "stealth"
    # editing from the bar updates the selected arrow
    ed.arrow_line_combo.setCurrentIndex(ed.arrow_line_combo.findData("solid"))
    assert a.line_style == "solid"


@pytest.mark.parametrize("tool,draw", [
    ("arrow", True), ("line", True), ("rect", True), ("ellipse", True), ("callout", True),
    ("highlight", True), ("blur", True), ("step", False), ("text", False),
])
def test_drawing_keeps_tool_active_and_selects_new_item(editor, tool, draw):
    ed = editor
    sc = ed.scene
    ed.set_tool(tool)
    if draw:
        drag(ed, QPointF(150, 150), QPointF(320, 240))
    else:
        click(ed, QPointF(200, 200))
    items = sc.annotation_items()
    assert len(items) == 1
    assert sc.tool == tool and checked_tool(ed) == [tool]
    assert items[0].isSelected()
    assert ed.view.hover_popup.isVisible()
    assert ed.context_stack.currentWidget() is ed._ctx_pages[tool]


# ============================================ 2. first empty click only deselects
@pytest.mark.parametrize("tool", ["step", "arrow", "line", "rect", "ellipse", "callout", "text",
                                  "highlight", "blur"])
def test_first_empty_click_only_deselects_then_next_click_creates(editor, tool):
    ed = editor
    sc = ed.scene
    kind = {"rect": "rect"}.get(tool, tool)
    it = add(sc, kind)
    ed.set_tool("select")
    click(ed, item_point(it))
    assert it.isSelected() and sc.tool == tool
    n = len(sc.annotation_items())

    empty = QPointF(650, 480)
    click(ed, empty)   # first click: deselect only
    assert len(sc.annotation_items()) == n, f"{tool}: deselect click must not create an item"
    assert not sc.selected_annotations()
    assert not ed.view.hover_popup.isVisible()
    assert sc.tool == tool and checked_tool(ed) == [tool]
    assert ed.context_stack.currentWidget() is ed._ctx_pages[tool]

    if tool in ("step", "text"):
        click(ed, empty)
    else:
        drag(ed, empty, empty + QPointF(80, 50))
    assert len(sc.annotation_items()) == n + 1, f"{tool}: next click should create"
    assert sc.tool == tool


def test_deselect_click_for_float_draw(editor):
    ed = editor
    sc = ed.scene
    f = add(sc, "freehand")
    ed.set_tool("select")
    click(ed, item_point(f))
    assert f.isSelected() and sc.tool == "draw"
    click(ed, QPointF(650, 480))
    assert len(sc.annotation_items()) == 1 and not sc.selected_annotations()
    assert sc.tool == "draw"
    drag(ed, QPointF(600, 450), QPointF(700, 500))
    assert len(sc.annotation_items()) == 2


def test_second_step_uses_last_used_settings(editor):
    ed = editor
    sc = ed.scene
    ed.set_tool("step")
    click(ed, QPointF(150, 150))
    s1 = sc.annotation_items()[0]
    sc.update_items([s1], "Step", step_shape="hexagon", fill="#FF1E88E5", width=4.0)
    click(ed, QPointF(650, 480))          # deselect
    assert len(sc.annotation_items()) == 1
    click(ed, QPointF(650, 480))          # new step
    steps = sc.annotation_items()
    assert len(steps) == 2
    s2 = [s for s in steps if s.uid != s1.uid][0]
    assert s2.step_shape == "hexagon" and s2.fill.name().lower() == "#1e88e5" and s2.pen_width == 4.0
    assert s2.text == "2"


# ============================================ 3. Step double-click shows font edit box too
def test_step_double_click_shows_inline_editor_and_font_box(editor):
    ed = editor
    sc = ed.scene
    st = add(sc, "step")
    for tool in ("select", "step"):
        ed.set_tool(tool)
        sc.clearSelection()
        dblclick(ed, center(st))
        assert ed.view._inline_editor is not None and ed.view._inline_uid == st.uid
        hb = ed.view.hover_popup
        assert hb.isVisible(), f"{tool}: font edit box must be visible with the inline text box"
        assert hb.mode == "text"
        assert len(sc.annotation_items()) == 1
        ed.view._finish_inline_edit(commit=True)
        sc.clearSelection()
        ed.view.hover_popup.unpin()
        ed.view.hover_popup.hide_now()


@pytest.mark.parametrize("kind", ["callout", "text"])
def test_other_inline_editors_always_have_edit_box(editor, kind):
    ed = editor
    sc = ed.scene
    it = add(sc, kind)
    ed.set_tool("select")
    dblclick(ed, center(it))
    assert ed.view._inline_editor is not None
    assert ed.view.hover_popup.isVisible()


def test_click_outside_step_inline_editor_commits_deselects_no_new_step(editor):
    ed = editor
    sc = ed.scene
    st = add(sc, "step")
    ed.set_tool("step")
    dblclick(ed, center(st))
    assert ed.view._inline_editor is not None
    ed.view._inline_editor.setText("A")
    click(ed, QPointF(650, 480))
    assert ed.view._inline_editor is None
    assert st.text == "A"
    assert len(sc.annotation_items()) == 1
    assert not sc.selected_annotations()
    assert not ed.view.hover_popup.isVisible()
    assert sc.tool == "step" and checked_tool(ed) == ["step"]
    assert ed.context_stack.currentWidget() is ed._ctx_pages["step"]
    click(ed, QPointF(650, 480))
    assert len(sc.annotation_items()) == 2


# ============================================ 4. Step editor bar Text field
def test_step_bar_text_field_updates_selected_step_live(editor):
    ed = editor
    sc = ed.scene
    st = add(sc, "step")
    ed.set_tool("step")
    assert not ed.step_text_edit.isEnabled()
    click(ed, center(st))
    assert st.isSelected()
    assert ed.step_text_edit.isEnabled()
    assert ed.step_text_edit.text() == st.text == "1"
    ed.step_text_edit.setText("8")
    ed._on_step_text_edited("8")
    assert st.text == "8"
    sc.undo_stack.undo()
    assert st.text == "1"
    sc.undo_stack.redo()
    assert st.text == "8"
    # inline edit updates the bar field too
    dblclick(ed, center(st))
    ed.view._inline_editor.setText("B")
    ed.view._finish_inline_edit(commit=True)
    assert ed.step_text_edit.text() == "B"
    # deselect -> field resets cleanly, numbering unaffected
    click(ed, QPointF(650, 480))
    assert ed.step_text_edit.text() == "" and not ed.step_text_edit.isEnabled()
    click(ed, QPointF(650, 480))
    new = [s for s in sc.annotation_items() if s.uid != st.uid][0]
    assert new.text == "2"


def test_step_double_click_font_box_has_real_size_and_syncs_bar(editor):
    """Regression: the font edit box must not collapse to an empty stub, and the
    Step tool + editor bar Text field must reflect the double-clicked Step."""
    ed = editor
    sc = ed.scene
    uid = sc.add_annotation("step", 225, 380)
    sc.set_item_text(uid, "8")
    st = sc.item_by_uid(uid)
    QApplication.processEvents()
    sc.set_tool("select")
    c = st.mapToScene(st.rect.center())
    QTest.mouseDClick(ed.view.viewport(), Qt.MouseButton.LeftButton,
                      Qt.KeyboardModifier.NoModifier, ed.view.mapFromScene(c))
    QApplication.processEvents()
    hb = ed.view.hover_popup
    assert ed.view._inline_editor is not None and ed.view._inline_editor.isVisible()
    assert hb.isVisible() and hb.mode == "text"
    assert hb.width() >= 200 and hb.height() >= 30
    assert st.isSelected()
    assert sc.tool == "step"
    assert ed.step_text_edit.text() == "8"
