"""Phase A tests: #1 Delete marquee, #2 Select persists, #3 Open after capture,
#5 Arrow-key nudge, #9 Move vs resize cursors & handle highlight, #13 Canvas edge grab,
#24 Stale canvas selection after resize."""
from __future__ import annotations

import pytest
from squibild.qt import QApplication, QColor, QImage, QKeyEvent, QPointF, QRect, QRectF, Qt, QTimer
from squibild.canvas import CanvasScene, CanvasView, copy_image_to_clipboard
from squibild.config import Settings
from squibild.editor import EditorWidget
from squibild.library import Library
from squibild.main_window import MainWindow


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _red_image(w=200, h=150) -> QImage:
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(QColor("#E53935"))
    return img


def test_1_delete_selected_marquee_clears_pixels_and_undoes(qapp):
    sc = CanvasScene(_red_image(200, 150))
    sc.set_marquee(QRectF(20, 20, 60, 50))
    assert sc.marquee is not None
    sc.delete_selected()
    assert sc.marquee is None
    # Inside cleared area is transparent; outside remains red
    assert sc.base_image.pixelColor(40, 40).alpha() == 0
    assert sc.base_image.pixelColor(150, 100) == QColor("#E53935")
    sc.undo_stack.undo()
    assert sc.base_image.pixelColor(40, 40) == QColor("#E53935")


def test_2_select_persists_through_copy_paste_delete_and_click_off(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("SQUIBILD_DATA_DIR", str(tmp_path))
    lib = Library(tmp_path / "lib")
    cid = lib.add_capture(_red_image(300, 200))
    ed = EditorWidget(lib, Settings())
    ed.open_capture(cid)
    sc = ed.scene
    assert sc.tool == "select"

    # Highlight marquee, copy, delete, paste
    sc.set_marquee(QRectF(10, 10, 50, 50))
    assert sc.copy_marquee_to_clipboard()
    assert sc.tool == "select"
    sc.delete_selected()
    assert sc.tool == "select"
    uid = sc.paste_from_clipboard(QPointF(80, 80))
    assert uid is not None
    assert sc.tool == "select"

    # Activating the pasted image keeps Select active
    sc.item_activated.emit(uid)
    assert sc.tool == "select"

    # Clicking off (deselecting) keeps Select active
    sc.clearSelection()
    sc.deselect_requested.emit()
    assert sc.tool == "select"

    # Selecting a floating shape switches to that shape's tool
    rect_uid = sc.add_annotation("rect", 10, 10, rect=[0, 0, 50, 40])
    sc.item_activated.emit(rect_uid)
    assert sc.tool == "rect"
    ed.shutdown()


def test_3_wayland_minimized_remaps_window_on_capture_success(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("SQUIBILD_DATA_DIR", str(tmp_path))
    w = MainWindow(Library(tmp_path / "lib"), Settings())
    monkeypatch.setattr("squibild.main_window.grab_fullscreen_silent", lambda eng: (_red_image(), "portal"))
    w.show()
    qapp.processEvents()
    monkeypatch.setattr(w, "_on_wayland", lambda: True)
    monkeypatch.setattr(w, "isActiveWindow", lambda: False)
    calls = []
    for name in ("hide", "showNormal", "raise_", "activateWindow"):
        orig = getattr(w, name)
        def _wrap(n, o):
            def f(*a, **k):
                calls.append(n)
                return o(*a, **k)
            return f
        monkeypatch.setattr(w, name, _wrap(name, orig))
    monkeypatch.setattr(QTimer, "singleShot", staticmethod(lambda ms, fn: fn() if callable(fn) and ms >= 300 else None))
    w.capture("region", 0)
    qapp.processEvents()
    assert "hide" not in calls  # left alone before capture so Esc won't remap
    w._region_overlay.region_selected.emit(_red_image())
    qapp.processEvents()
    # On success, must hide() then showNormal() to remap Wayland surface, then raise & activate
    assert "hide" in calls and "showNormal" in calls
    assert calls.index("hide") < calls.index("showNormal")
    assert "raise_" in calls and "activateWindow" in calls
    w.editor.shutdown()
    w.close()


def test_5_arrow_key_nudge_1px_and_shift_10px(qapp):
    sc = CanvasScene(_red_image(300, 200))
    view = CanvasView(sc)
    view.resize(400, 300)
    uid = sc.add_annotation("rect", 50, 60, rect=[0, 0, 40, 30])
    it = sc.item_by_uid(uid)
    it.setSelected(True)

    ev = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier)
    view.keyPressEvent(ev)
    assert it.pos() == QPointF(51, 60)

    ev2 = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.ShiftModifier)
    view.keyPressEvent(ev2)
    assert it.pos() == QPointF(51, 70)


def test_9_hovered_handle_tracked(qapp):
    sc = CanvasScene(_red_image(300, 200))
    uid = sc.add_annotation("rect", 50, 50, rect=[0, 0, 80, 60])
    it = sc.item_by_uid(uid)
    it.setSelected(True)
    assert it.handle_at(QPointF(0, 0)) == "tl"
    assert it.handle_at(QPointF(40, 30)) is None


def test_13_canvas_edge_grab_zoom_independent(qapp):
    sc = CanvasScene(_red_image(200, 150))
    view = CanvasView(sc)
    view.resize(600, 500)
    view.set_zoom(2.0)
    # At 2x zoom, 10 screen px = 5 scene px. 4 scene px off the right edge should hit 'r'
    assert sc.canvas_edge_at(QPointF(204, 75)) == "r"
    assert sc.canvas_edge_at(QPointF(220, 75)) is None
    # At 0.5x zoom, 10 screen px = 20 scene px. 15 scene px off the bottom edge should hit 'b'
    view.set_zoom(0.5)
    assert sc.canvas_edge_at(QPointF(100, 165)) == "b"
    sc.set_hovered_canvas_edge("r")
    assert sc._edge_highlight.isVisible()
    sc.set_hovered_canvas_edge(None)
    assert not sc._edge_highlight.isVisible()


def test_24_resize_canvas_clears_stale_marquee(qapp):
    sc = CanvasScene(_red_image(200, 150))
    sc.set_marquee(QRectF(0, 0, 200, 150))
    assert sc.marquee is not None
    sc.pad_canvas(left=50, top=50, right=50, bottom=50)
    assert sc.marquee is None
    assert sc.base_image.width() == 300 and sc.base_image.height() == 250


def test_27_drag_marquee_lifts_pixels_clears_vacated_and_nudges(qapp):
    sc = CanvasScene(_red_image(200, 150))
    view = CanvasView(sc)
    view.resize(400, 300)
    sc.set_marquee(QRectF(20, 20, 50, 40))
    lifted = sc.lift_marquee_to_floating()
    assert lifted is not None
    assert sc.marquee is None
    assert lifted.isSelected()
    # Vacated area on base_image is cleared to transparent
    assert sc.base_image.pixelColor(40, 40).alpha() == 0
    # Outside remains red
    assert sc.base_image.pixelColor(150, 100) == QColor("#E53935")
    # Lifted piece has the red pixels
    assert lifted.source_image.pixelColor(10, 10) == QColor("#E53935")
    # Arrow-key nudging works on the lifted piece
    orig_pos = QPointF(lifted.pos())
    ev = QKeyEvent(QKeyEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier)
    view.keyPressEvent(ev)
    assert lifted.pos() == orig_pos + QPointF(1, 0)


def test_28_hover_popup_hides_during_drag_and_reappears_on_drop(qapp):
    sc = CanvasScene(_red_image(300, 200))
    view = CanvasView(sc)
    view.resize(500, 400)
    view.show()
    qapp.processEvents()
    uid = sc.add_annotation("rect", 50, 50, rect=[0, 0, 80, 60])
    it = sc.item_by_uid(uid)
    it.setSelected(True)
    sc.item_activated.emit(uid)
    qapp.processEvents()
    assert view.hover_popup.isVisible()

    # Start dragging -> popup hides
    sc.item_drag_state.emit(True)
    qapp.processEvents()
    assert not view.hover_popup.isVisible()

    # Drop while still selected -> popup reappears
    sc.item_drag_state.emit(False)
    qapp.processEvents()
    assert view.hover_popup.isVisible()
    view.close()
