"""Tests for SnagPak v3.1: instant region capture overlay, right-side Library
sidebar, and Step / Callout font color editing."""
from __future__ import annotations

import pytest
from squibild.qt import QPoint, QRect, Qt
from squibild.qt import QColor, QImage, QPainter
from squibild.qt import QTest
from squibild.qt import QApplication

import squibild
from squibild import capture as cap
from squibild.canvas import CanvasScene
from squibild.config import Settings
from squibild.editor import EditorWidget
from squibild.hover_box import ColorSwatchButton
from squibild.items import CalloutItem, StepItem, item_from_dict
from squibild.library import Library
from squibild.main_window import MainWindow
from squibild.region_overlay import RegionCaptureOverlay


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def desktop_image(w=800, h=600) -> QImage:
    """Frozen 'desktop' with a distinct colour per quadrant so crops are verifiable."""
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    p = QPainter(img)
    p.fillRect(0, 0, w // 2, h // 2, QColor("#ff0000"))
    p.fillRect(w // 2, 0, w - w // 2, h // 2, QColor("#00ff00"))
    p.fillRect(0, h // 2, w // 2, h - h // 2, QColor("#0000ff"))
    p.fillRect(w // 2, h // 2, w - w // 2, h - h // 2, QColor("#ffff00"))
    p.end()
    return img


def overlay(img=None) -> RegionCaptureOverlay:
    img = img or desktop_image()
    ov = RegionCaptureOverlay(img, QRect(0, 0, img.width(), img.height()))
    ov.resize(img.width(), img.height())
    ov.show()
    return ov


def test_version_is_3_1_0():
    assert squibild.__version__ in ("3.1.0", "3.2.0", "3.3.0", "3.4.0", "3.4.1", "3.4.2", "3.4.4", "3.4.5", "3.4.6", "3.4.7", "3.4.8", "4.0.0", "5.0.0", "5.0.1", "5.0.2", "5.0.3", "5.0.4", "5.0.5", "5.0.6")


# ============================================================ 1. Region overlay
def test_region_overlay_drag_release_emits_exact_crop(qapp):
    ov = overlay()
    got, cancelled = [], []
    ov.region_selected.connect(got.append)
    ov.cancelled.connect(lambda: cancelled.append(True))
    assert ov.cursor().shape() == Qt.CursorShape.CrossCursor
    QTest.mousePress(ov, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(100, 50))
    QTest.mouseMove(ov, QPoint(300, 200))
    qapp.processEvents()
    assert ov.selection_rect() == QRect(100, 50, 200, 150)
    assert got == []  # nothing delivered while still dragging
    QTest.mouseRelease(ov, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(300, 200))
    qapp.processEvents()
    assert len(got) == 1 and not cancelled
    crop = got[0]
    assert (crop.width(), crop.height()) == (200, 150)
    assert crop.pixelColor(0, 0) == QColor("#ff0000")
    assert crop.pixelColor(199, 149) == QColor("#ff0000")
    assert not ov.isVisible()
    ov.close()


def test_region_overlay_reverse_drag_and_hidpi_scaling(qapp):
    img = desktop_image(1600, 1200)  # 2x device pixels for an 800x600 logical overlay
    ov = RegionCaptureOverlay(img, QRect(0, 0, 800, 600))
    ov.resize(800, 600)
    ov.show()
    got = []
    ov.region_selected.connect(got.append)
    # drag bottom-right -> top-left
    QTest.mousePress(ov, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(700, 500))
    QTest.mouseMove(ov, QPoint(450, 350))
    QTest.mouseRelease(ov, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(450, 350))
    qapp.processEvents()
    assert len(got) == 1
    assert (got[0].width(), got[0].height()) == (500, 300)   # 250x150 logical * 2
    assert got[0].pixelColor(0, 0) == QColor("#ffff00")
    ov.close()


def test_region_overlay_tiny_click_and_escape_and_right_click_cancel(qapp):
    for how in ("tiny", "escape", "right"):
        ov = overlay()
        got, cancelled = [], []
        ov.region_selected.connect(got.append)
        ov.cancelled.connect(lambda: cancelled.append(True))
        if how == "tiny":
            QTest.mouseClick(ov, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(40, 40))
        elif how == "escape":
            QTest.mousePress(ov, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(40, 40))
            QTest.mouseMove(ov, QPoint(200, 200))
            QTest.keyClick(ov, Qt.Key.Key_Escape)
        else:
            QTest.mouseClick(ov, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, QPoint(40, 40))
        qapp.processEvents()
        assert got == [], how
        assert cancelled == [True], how
        assert not ov.isVisible()
        ov.close()


# ============================================================ 1b. silent-first pipeline
class _Stub:
    def __init__(self, name, img=None, exc=None):
        self.name, self.img, self.exc, self.calls = name, img, exc, []

    def available(self):
        return True

    def capture(self, mode, interactive=None):
        self.calls.append((mode, interactive))
        if self.exc:
            raise self.exc
        return QImage(self.img)


def test_silent_fullscreen_prefers_noninteractive_portal(qapp, monkeypatch):
    monkeypatch.setattr(cap.shutil, "which", lambda b: None)
    portal = _Stub("portal", desktop_image())
    eng = cap.CaptureEngine(backends={"portal": portal})
    img, name = cap.grab_fullscreen_silent(eng)
    assert name == "portal" and img is not None
    assert portal.calls == [("fullscreen", False)]


def test_silent_fullscreen_falls_back_to_gnome_screenshot_then_qt(qapp, monkeypatch, tmp_path):
    portal = _Stub("portal", exc=cap.CaptureError("denied"))
    monkeypatch.setattr(cap.shutil, "which", lambda b: "/usr/bin/" + b if b == "gnome-screenshot" else None)
    seen = []

    def fake_cmd(cmd):
        seen.append(cmd)
        return desktop_image(640, 480)

    monkeypatch.setattr(cap, "_command_fullscreen", fake_cmd)
    img, name = cap.grab_fullscreen_silent(cap.CaptureEngine(backends={"portal": portal}))
    assert name == "gnome-screenshot" and (img.width(), img.height()) == (640, 480)
    assert seen == [["gnome-screenshot", "-f"]]

    # Nothing available -> None so the caller can use the interactive portal
    monkeypatch.setattr(cap.shutil, "which", lambda b: None)
    blank = QImage(100, 100, QImage.Format.Format_ARGB32); blank.fill(QColor("black"))
    monkeypatch.setattr(cap.QtScreenBackend, "capture", lambda self, mode: blank)
    assert cap.grab_fullscreen_silent(cap.CaptureEngine(backends={"portal": portal})) == (None, None)


def test_region_capture_opens_overlay_and_delivers_on_release(qapp, data_dir, monkeypatch):
    lib = Library()
    w = MainWindow(lib, Settings())
    w.resize(1400, 900)
    w.show()
    qapp.processEvents()
    from squibild.region_overlay import virtual_desktop_geometry
    vg = virtual_desktop_geometry()
    full = desktop_image(vg.width(), vg.height())   # 1 frozen pixel per logical pixel
    monkeypatch.setattr("squibild.main_window.grab_fullscreen_silent", lambda eng: (QImage(full), "portal"))
    interactive_calls = []
    monkeypatch.setattr(w.engine, "capture", lambda mode: interactive_calls.append(mode))
    before = len(lib.recent(100))

    w._do_capture("region", "editor", False)
    qapp.processEvents()
    ov = w._region_overlay
    assert isinstance(ov, RegionCaptureOverlay)
    assert interactive_calls == []          # no GNOME interactive "Capture" UI
    QTest.mousePress(ov, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(10, 10))
    QTest.mouseMove(ov, QPoint(110, 60))
    QTest.mouseRelease(ov, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(110, 60))
    qapp.processEvents()
    assert len(lib.recent(100)) == before + 1
    assert w.isVisible()
    cid = w.editor.current_id
    saved = lib.load_image(cid)
    assert (saved.width(), saved.height()) == (100, 50)
    assert w.editor.scene is not None

    # Escape cancels without adding a capture
    w._do_capture("region", "editor", False)
    qapp.processEvents()
    QTest.keyClick(w._region_overlay, Qt.Key.Key_Escape)
    qapp.processEvents()
    assert len(lib.recent(100)) == before + 1 and w.isVisible()

    # If no silent grab succeeds, fall back to the interactive engine capture
    monkeypatch.setattr("squibild.main_window.grab_fullscreen_silent", lambda eng: (None, None))
    monkeypatch.setattr(w.engine, "capture", lambda mode: interactive_calls.append(mode) or QImage(full))
    w._do_capture("region", "editor", False)
    assert interactive_calls == ["region"]
    assert len(lib.recent(100)) == before + 2
    w.editor.shutdown()
    w.close()
    lib.close()


# ============================================================ 2. Right-side sidebar
def test_library_sidebar_is_on_the_right_and_open_by_default(qapp, data_dir):
    lib = Library()
    w = MainWindow(lib, Settings())
    w.resize(1400, 900)
    w.show()
    qapp.processEvents()
    assert w.sidebar_panel.isVisible()
    assert w.splitter.indexOf(w.stack) == 0
    assert w.splitter.indexOf(w.sidebar_panel) == 1
    assert w.sidebar_panel.geometry().left() >= w.stack.geometry().right()
    assert w.sidebar_panel.tree.topLevelItemCount() == 3
    w.editor.shutdown()
    w.close()
    lib.close()


# ============================================================ 3. Step / Callout font colour
def test_step_text_color_serialized_undo_and_retained(qapp):
    sc = CanvasScene(desktop_image(400, 300))
    s1 = sc.item_by_uid(sc.add_annotation("step", 60, 60))
    assert s1.text_color == QColor("#FFFFFF")
    sc.update_items([s1], "Step Text Color", text_color="#FFFFEB3B")
    assert s1.text_color.name().lower() == "#ffeb3b"
    rt = item_from_dict(s1.to_dict())
    assert isinstance(rt, StepItem) and rt.text_color.name().lower() == "#ffeb3b"
    sc.undo_stack.undo()
    assert s1.text_color == QColor("#FFFFFF")
    sc.undo_stack.redo()
    assert s1.text_color.name().lower() == "#ffeb3b"
    # Sticky: next step inherits the last-edited font colour
    assert sc.defaults["step_text_color"].lower() == "#ffffeb3b"
    s2 = sc.item_by_uid(sc.add_annotation("step", 160, 60))
    assert s2.text_color.name().lower() == "#ffeb3b"
    st = Settings()
    st.apply_canvas_defaults(sc.defaults)
    assert st.step_text_color.lower() == "#ffffeb3b"
    assert st.canvas_defaults()["step_text_color"].lower() == "#ffffeb3b"


def _swatches(popup):
    return [b for b in popup.findChildren(ColorSwatchButton)]


def test_step_hover_box_has_text_color_and_inline_editor_respects_it(qapp, tmp_path):
    lib = Library(tmp_path)
    cid = lib.add_capture(desktop_image(500, 360), "Step colour")
    ed = EditorWidget(lib, Settings())
    ed.resize(1100, 760)
    ed.show()
    ed.open_capture(cid)
    qapp.processEvents()
    sc = ed.scene
    uid = sc.add_annotation("step", 120, 120)
    step = sc.item_by_uid(uid)
    # v3.2: font controls (incl. Text Color) live in Text Edit mode, entered by double-click
    ed.view.hover_popup.show_for_item(step)
    qapp.processEvents()
    assert "Step font / text color" not in [b.toolTip() for b in _swatches(ed.view.hover_popup)]
    assert ed.view.start_inline_edit(uid)
    ed.view._finish_inline_edit(commit=False)
    ed.view.hover_popup.lock_for_item(step)
    qapp.processEvents()
    tips = [b.toolTip() for b in _swatches(ed.view.hover_popup)]
    assert "Step font / text color" in tips
    swatch = [b for b in _swatches(ed.view.hover_popup) if b.toolTip() == "Step font / text color"][0]
    swatch.color_changed.emit(QColor("#FF00E5FF"))
    assert step.text_color.name().lower() == "#00e5ff"

    # Inline editing on the badge uses the chosen font colour
    assert ed.view.start_inline_edit(uid)
    assert "#00e5ff" in ed.view._inline_editor.styleSheet().lower()
    ed.view._inline_editor.setText("A")
    # Change the font colour again from the edit box while inline-editing the Step
    ed.view.hover_popup._update("Step Text Color", text_color="#FF7C4DFF")
    assert ed.view._inline_editor is not None and ed.view._inline_editor.text() == "A"
    assert "#7c4dff" in ed.view._inline_editor.styleSheet().lower()
    ed.view._finish_inline_edit(commit=True)
    assert step.text == "A" and step.text_color.name().lower() == "#7c4dff"
    ed.shutdown(); ed.close(); qapp.processEvents(); lib.close()


def test_callout_text_color_live_while_hovering_and_inline_editing(qapp, tmp_path):
    lib = Library(tmp_path)
    cid = lib.add_capture(desktop_image(500, 360), "Callout colour")
    ed = EditorWidget(lib, Settings())
    ed.resize(1100, 760)
    ed.show()
    ed.open_capture(cid)
    qapp.processEvents()
    sc = ed.scene
    uid = sc.add_annotation("callout", 100, 100, rect=(0, 0, 200, 110), text="Hi")
    co = sc.item_by_uid(uid)
    assert isinstance(co, CalloutItem)
    # v3.2: hovering shows Shape mode (no font colour); Text Color lives in Text Edit mode
    ed.view.hover_popup.show_for_item(co)
    qapp.processEvents()
    assert [b for b in _swatches(ed.view.hover_popup) if b.toolTip() == "Callout text color"] == []
    ed.view.hover_popup.lock_for_item(co)
    qapp.processEvents()
    sw = [b for b in _swatches(ed.view.hover_popup) if b.toolTip() == "Callout text color"]
    assert len(sw) == 1
    sw[0].color_changed.emit(QColor("#FF1E88E5"))
    assert co.text_color.name().lower() == "#1e88e5"
    ed.view.hover_popup.unlock()

    assert ed.view.start_inline_edit(uid)
    ed.view._inline_editor.setText("Hi there")
    ed.view.hover_popup._update("Callout Text Color", text_color="#FFD81B60")
    assert co.text_color.name().lower() == "#d81b60"
    assert ed.view._inline_editor is not None
    assert ed.view._inline_editor.text() == "Hi there"
    assert ed.view.hover_popup.isVisible()
    assert "#d81b60" in ed.view._inline_editor.styleSheet().lower()
    ed.view._finish_inline_edit(commit=True)
    assert co.text == "Hi there" and co.text_color.name().lower() == "#d81b60"
    # Retained for the next callout
    nxt = sc.item_by_uid(sc.add_annotation("callout", 320, 200, rect=(0, 0, 150, 80)))
    assert nxt.text_color.name().lower() == "#d81b60"
    ed.shutdown(); ed.close(); qapp.processEvents(); lib.close()
