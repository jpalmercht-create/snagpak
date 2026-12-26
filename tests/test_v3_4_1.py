"""Regression tests: Float Draw select/move/resize, Callout Text field, CI desktop-file-utils."""
from __future__ import annotations

from pathlib import Path

import pytest
from squibild.qt import QPointF, QRectF, Qt
from squibild.qt import QColor, QImage
from squibild.qt import QTest
from squibild.qt import QApplication

from squibild.config import Settings
from squibild.editor import EditorWidget
from squibild.items import FreehandItem
from squibild.library import Library

L = Qt.MouseButton.LeftButton
N = Qt.KeyboardModifier.NoModifier
ROOT = Path(__file__).resolve().parents[1]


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
    cid = lib.add_capture(img(), "v3.4.1")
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


def scene_points(it):
    return [it.mapToScene(p) for p in it.points]


def draw_float_stroke(ed):
    ed.set_tool("draw")
    ed.scene.defaults["draw_mode"] = "float"
    v = ed.view.viewport()
    pts = [QPointF(120, 120), QPointF(170, 200), QPointF(220, 130), QPointF(270, 200)]
    QTest.mousePress(v, L, N, at(ed, pts[0]))
    for p in pts[1:]:
        QTest.mouseMove(v, at(ed, p))
    QTest.mouseRelease(v, L, N, at(ed, pts[-1]))
    QApplication.processEvents()
    items = [i for i in ed.scene.annotation_items() if i.kind == "freehand"]
    assert len(items) == 1
    return items[0]


def off_stroke_inside_box(it):
    """A point inside the bounding box but not on the ink."""
    r = it.content_rect()
    return it.mapToScene(QPointF(r.left() + r.width() * 0.25, r.top() + 6))


# ============================================================ Float Draw: select / move / resize
def test_float_draw_is_selected_after_drawing_and_box_interior_is_hittable(editor):
    ed = editor
    f = draw_float_stroke(ed)
    assert f.isSelected()
    assert set(f.handles()) == {"tl", "t", "tr", "r", "br", "b", "bl", "l"}
    local = f.mapFromScene(off_stroke_inside_box(f))
    assert f.shape().contains(local)
    assert ed.scene._annotation_at(off_stroke_inside_box(f)) is f


def test_float_draw_click_selects_unselected_drawing_in_draw_tool(editor):
    ed = editor
    sc = ed.scene
    f = draw_float_stroke(ed)
    click(ed, QPointF(650, 480))             # deselect only
    assert not f.isSelected() and len(sc.annotation_items()) == 1
    click(ed, off_stroke_inside_box(f))      # click inside its box -> select, no new stroke
    assert f.isSelected()
    assert len(sc.annotation_items()) == 1
    assert sc.tool == "draw"


def test_float_draw_can_be_moved_by_dragging_in_draw_tool(editor):
    ed = editor
    sc = ed.scene
    f = draw_float_stroke(ed)
    before = scene_points(f)
    start = off_stroke_inside_box(f)
    drag(ed, start, start + QPointF(40, 30))
    assert len(sc.annotation_items()) == 1, "dragging the drawing must not start a new stroke"
    after = scene_points(f)
    for b, a in zip(before, after):
        assert a.x() == pytest.approx(b.x() + 40, abs=1.5)
        assert a.y() == pytest.approx(b.y() + 30, abs=1.5)
    assert f.isSelected()
    sc.undo_stack.undo()
    for b, a in zip(before, scene_points(f)):
        assert a.x() == pytest.approx(b.x(), abs=0.01) and a.y() == pytest.approx(b.y(), abs=0.01)
    sc.undo_stack.redo()
    for b, a in zip(after, scene_points(f)):
        assert a.x() == pytest.approx(b.x(), abs=0.01) and a.y() == pytest.approx(b.y(), abs=0.01)


def test_float_draw_can_be_moved_by_dragging_on_the_stroke(editor):
    ed = editor
    sc = ed.scene
    f = draw_float_stroke(ed)
    before = scene_points(f)
    start = before[1]
    drag(ed, start, start + QPointF(-30, 25))
    assert len(sc.annotation_items()) == 1
    for b, a in zip(before, scene_points(f)):
        assert a.x() == pytest.approx(b.x() - 30, abs=1.5)
        assert a.y() == pytest.approx(b.y() + 25, abs=1.5)


@pytest.mark.parametrize("key", ["br", "tl", "r", "t"])
def test_float_draw_resize_handles_are_hittable_and_scale_points(editor, key):
    ed = editor
    sc = ed.scene
    f = draw_float_stroke(ed)
    assert f.isSelected()
    hp = f.mapToScene(f.handles()[key])
    assert f.handle_at(f.mapFromScene(hp)) == key
    assert f.shape().contains(f.mapFromScene(hp))
    old_box = f.mapRectToScene(f.content_rect())
    old_pts = scene_points(f)
    delta = {"br": QPointF(60, 40), "tl": QPointF(-60, -40), "r": QPointF(60, 0), "t": QPointF(0, -40)}[key]
    drag(ed, hp, hp + delta)
    assert len(sc.annotation_items()) == 1, "dragging a handle must resize, not draw"
    new_box = f.mapRectToScene(f.content_rect())
    assert new_box.width() > old_box.width() + 20 if delta.x() else new_box.width() == pytest.approx(old_box.width(), abs=1)
    assert new_box.height() > old_box.height() + 15 if delta.y() else new_box.height() == pytest.approx(old_box.height(), abs=1)
    # points scaled proportionally within the new box
    sx = new_box.width() / old_box.width()
    sy = new_box.height() / old_box.height()
    for o, n in zip(old_pts, scene_points(f)):
        assert n.x() == pytest.approx(new_box.left() + (o.x() - old_box.left()) * sx, abs=1.0)
        assert n.y() == pytest.approx(new_box.top() + (o.y() - old_box.top()) * sy, abs=1.0)
    assert f.isSelected()
    sc.undo_stack.undo()
    back = f.mapRectToScene(f.content_rect())
    assert back.width() == pytest.approx(old_box.width(), abs=0.01)
    assert back.height() == pytest.approx(old_box.height(), abs=0.01)


def test_float_draw_deselect_before_draw_rule_still_holds(editor):
    ed = editor
    sc = ed.scene
    f = draw_float_stroke(ed)
    assert f.isSelected()
    drag(ed, QPointF(600, 450), QPointF(700, 500))   # first press on empty canvas only deselects
    assert not f.isSelected()
    assert len(sc.annotation_items()) == 1
    drag(ed, QPointF(600, 450), QPointF(700, 500))   # second drag draws
    assert len(sc.annotation_items()) == 2


def test_float_draw_hover_inside_box_shows_edit_box(editor):
    ed = editor
    f = draw_float_stroke(ed)
    click(ed, QPointF(650, 480))
    assert not f.isSelected()
    QTest.mouseMove(ed.view.viewport(), at(ed, off_stroke_inside_box(f)))
    QApplication.processEvents()
    assert ed.view.hover_popup.isVisible()


@pytest.mark.parametrize("pts", [
    [QPointF(0, 0), QPointF(100, 0)],      # horizontal line: zero height
    [QPointF(0, 0), QPointF(0, 100)],      # vertical line: zero width
    [QPointF(5, 5)],                       # dot
])
def test_freehand_resize_degenerate_strokes_are_safe(qapp, pts):
    it = FreehandItem(pts)
    old = it.content_rect()
    it.move_handle("br", QPointF(old.right() + 50, old.bottom() + 30))
    for p in it.points:
        assert p.x() == p.x() and p.y() == p.y() and abs(p.x()) < 1e6 and abs(p.y()) < 1e6
    new = it.content_rect()
    assert new.width() >= old.width() - 0.01 and new.height() >= old.height() - 0.01


# ============================================================ Callout Text field in the editor bar
def callouts(sc):
    return [i for i in sc.annotation_items() if i.kind == "callout"]


def test_callout_tool_shows_text_field(editor):
    ed = editor
    ed.set_tool("callout")
    QApplication.processEvents()
    assert hasattr(ed, "callout_text_edit")
    assert ed.callout_text_edit.isVisible()
    page = ed._ctx_pages["callout"]
    assert page.isAncestorOf(ed.callout_text_edit)


def test_callout_text_field_sets_default_for_new_callouts(editor):
    ed = editor
    sc = ed.scene
    ed.set_tool("callout")
    ed.callout_text_edit.clear()
    QTest.keyClicks(ed.callout_text_edit, "Note")
    drag(ed, QPointF(300, 300), QPointF(450, 380))
    co = callouts(sc)
    assert len(co) == 1 and co[0].text == "Note"


def test_callout_text_field_two_way_sync_with_selected_callout(editor):
    ed = editor
    sc = ed.scene
    ed.set_tool("callout")
    drag(ed, QPointF(300, 300), QPointF(450, 380))
    co = callouts(sc)[0]
    if ed.view._inline_editor is not None:
        ed.view._finish_inline_edit(commit=False)
    if not co.isSelected():
        click(ed, co.mapToScene(co.rect.center()))
    assert co.isSelected()
    assert ed.callout_text_edit.text() == co.text
    ed.callout_text_edit.selectAll()
    QTest.keyClicks(ed.callout_text_edit, "Hello")
    assert co.text == "Hello"
    # inline edit on the canvas updates the editor bar field live and after commit
    dblclick(ed, co.mapToScene(co.rect.center()))
    ie = ed.view._inline_editor
    assert ie is not None
    ie.selectAll()
    QTest.keyClicks(ed.view.viewport(), "Inline")
    assert ed.callout_text_edit.text() == "Inline"
    QTest.keyClick(ed.view.viewport(), Qt.Key.Key_Return)
    QApplication.processEvents()
    assert co.text == "Inline" and ed.callout_text_edit.text() == "Inline"
    # undo restores and the field follows
    sc.undo_stack.undo()
    QApplication.processEvents()
    assert ed.callout_text_edit.text() == co.text


def test_selecting_callout_with_select_tool_shows_its_text(editor):
    ed = editor
    sc = ed.scene
    uid = sc.add_annotation("callout", 200, 200, rect=[0, 0, 160, 90], text="Pick me")
    co = sc.item_by_uid(uid)
    ed.set_tool("select")
    click(ed, co.mapToScene(co.rect.center()))
    assert co.isSelected()
    assert ed.callout_text_edit.isVisible()
    assert ed.callout_text_edit.text() == "Pick me"


# ============================================================ CI workflow
def test_ci_workflow_installs_desktop_file_utils():
    yml = (ROOT / ".github" / "workflows" / "ci.yml").read_text()
    install = [ln for ln in yml.splitlines() if "apt-get install" in ln]
    assert install and all("desktop-file-utils" in ln for ln in install)
    assert "desktop-file-validate" in yml
