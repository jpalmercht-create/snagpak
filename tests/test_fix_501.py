"""Regression tests for Squibild 5.0.1 fix round (F1-F9)."""
from __future__ import annotations

import pytest
from squibild.qt import QColor, QImage, QPointF, QTest, Qt
from squibild.canvas import CanvasScene, CanvasView
from squibild.config import Settings
from squibild.editor import EditorWidget
from squibild.library import Library


def _make_img(w=300, h=200, color="#ff8800") -> QImage:
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(QColor(color))
    return img


def test_f1_manual_canvas_drag_clears_preview_and_selection(qapp):
    """F1: Dragging the canvas right handle or right edge expands the canvas and leaves no blue highlight/selection."""
    sc = CanvasScene(_make_img(300, 200))
    view = CanvasView(sc)
    view.resize(800, 600)
    view.show()
    qapp.processEvents()

    for zoom in (1.0, 0.5, 2.0):
        view.set_zoom(zoom)
        qapp.processEvents()
        w0 = sc.base_image.width()
        vp = view.viewport()
        # Drag right handle
        p1 = view.mapFromScene(QPointF(w0, 100))
        p2 = view.mapFromScene(QPointF(w0 + 80, 100))
        QTest.mousePress(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p1)
        QTest.mouseMove(vp, p2)
        assert sc.preview.isVisible()
        QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p2)
        qapp.processEvents()

        assert sc.base_image.width() > w0
        assert not sc.preview.isVisible()
        assert not sc.preview_label.isVisible()
        assert sc.marquee is None
        assert sc.selectedItems() == []
        assert not sc._edge_highlight.isVisible()
        assert sc._dragging_canvas_handle is None
        assert all(h._start is None and h._current is None for h in sc.handles.values())

    # Drag right edge away from the handle
    view.set_zoom(1.0)
    qapp.processEvents()
    w1 = sc.base_image.width()
    vp = view.viewport()
    p1 = view.mapFromScene(QPointF(w1, 30))
    p2 = view.mapFromScene(QPointF(w1 + 60, 30))
    QTest.mousePress(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p1)
    QTest.mouseMove(vp, p2)
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p2)
    qapp.processEvents()
    assert sc.base_image.width() > w1
    assert not sc.preview.isVisible()
    assert sc.marquee is None
    assert sc.selectedItems() == []
    view.close()


def test_f2_expand_canvas_button_click_adds_100px_each_side(qapp, tmp_path):
    """F2: Clicking the Expand (+100 px) button must expand by 100 px per side (not 0 from clicked(bool))."""
    lib = Library(tmp_path / "lib")
    cid = lib.add_capture(_make_img(200, 150))
    ed = EditorWidget(lib, Settings())
    ed.open_capture(cid)
    ed.show_canvas_bar()
    qapp.processEvents()

    assert ed.scene.base_image.width() == 200
    assert ed.scene.base_image.height() == 150

    ed.canvas_expand_btn.click()
    qapp.processEvents()
    assert ed.scene.base_image.width() == 400
    assert ed.scene.base_image.height() == 350

    ed.canvas_expand_btn.click()
    qapp.processEvents()
    assert ed.scene.base_image.width() == 600
    assert ed.scene.base_image.height() == 550
    ed.shutdown()
    ed.close()


def test_f3_enhance_crash_proof_fallback_and_tile_flag(qapp, tmp_path):
    """F3: Crashing/failing Real-ESRGAN binary falls back safely to Fast mode with clear reason; -t 128 is passed."""
    from squibild import effects

    cmd = effects.build_realesrgan_cmd("/bin/fake-esrgan", "/tmp/in.png", "/tmp/out.png", 4, models_dir="/tmp/m")
    assert "-t" in cmd
    assert cmd[cmd.index("-t") + 1] == "128"

    # Fake crashing binary (exits with non-zero like SIGSEGV)
    import sys
    if sys.platform == "win32":
        bad_bin = tmp_path / "realesrgan-ncnn-vulkan.bat"
        bad_bin.write_text("@echo off\r\necho vkQueueSubmit failed 1>&2\r\nexit /b 139\r\n")
    else:
        bad_bin = tmp_path / "realesrgan-ncnn-vulkan"
        bad_bin.write_text("#!/bin/sh\necho 'vkQueueSubmit failed' >&2\nexit 139\n")
        bad_bin.chmod(0o755)

    img = _make_img(80, 60, "#336699")
    out, _off, info = effects.enhance_upscale_detailed(
        img, scale=2, strength=70, mode="ai", realesrgan_bin=str(bad_bin), timeout=5.0,
    )
    assert not out.isNull()
    assert out.width() == 160 and out.height() == 120
    assert info["used_ai"] is False
    assert "vkQueueSubmit failed" in info["fallback_reason"] or "fell back" in info["fallback_reason"]

    # Output size cap prevents absurd allocations
    tw, th = effects._capped_target_size(4000, 3000, 4)
    assert tw <= effects.MAX_ENHANCE_DIM and th <= effects.MAX_ENHANCE_DIM
    assert tw * th <= effects.MAX_ENHANCE_PIXELS


def test_f3_global_excepthook_logs_without_crashing(tmp_path, monkeypatch):
    """F3: install_excepthook catches uncaught exceptions and writes to crash.log."""
    import sys
    from squibild.app import install_excepthook

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    orig = sys.excepthook
    try:
        install_excepthook()
        try:
            raise RuntimeError("boom-test-501")
        except RuntimeError:
            sys.excepthook(*sys.exc_info())
        log_file = tmp_path / "squibild" / "crash.log"
        assert log_file.is_file()
        assert "boom-test-501" in log_file.read_text(encoding="utf-8")
    finally:
        sys.excepthook = orig


def test_f4_enhance_keep_original_size(qapp):
    """F4: EnhanceDialog exposes Keep original size checkbox; keep_original_size returns original dims."""
    from squibild import effects
    from squibild.editor import EnhanceDialog

    img = _make_img(120, 90, "#228855")
    d = EnhanceDialog(img)
    assert hasattr(d, "keep_size_check")
    assert d.keep_original_size() is False
    d.keep_size_check.setChecked(True)
    assert d.keep_original_size() is True

    out_same, _ = effects.enhance_upscale(img, scale=4, strength=80, mode="lanczos", keep_original_size=True)
    assert out_same.width() == 120 and out_same.height() == 90

    out_big, _ = effects.enhance_upscale(img, scale=2, strength=80, mode="lanczos", keep_original_size=False)
    assert out_big.width() == 240 and out_big.height() == 180


def test_f5_nudge_and_lifted_drag_fast_and_no_top_left_jump(qapp, tmp_path):
    """F5: Arrow-nudging a lifted image is fast (no PNG re-encode per nudge) and autosave mid-drag never jumps to (0,0)."""
    import time
    from squibild.qt import QRectF

    lib = Library(tmp_path / "lib")
    cid = lib.add_capture(_make_img(600, 400, "#4477aa"))
    ed = EditorWidget(lib, Settings())
    ed.open_capture(cid)
    sc = ed.scene
    view = ed.view
    view.resize(800, 600)
    view.show()
    qapp.processEvents()

    sc.set_marquee(QRectF(120, 80, 260, 180))
    vp = view.viewport()
    start_scene = QPointF(200, 150)
    mid_scene = QPointF(300, 210)
    end_scene = QPointF(340, 240)

    p1 = view.mapFromScene(start_scene)
    p2 = view.mapFromScene(mid_scene)
    p3 = view.mapFromScene(end_scene)

    QTest.mousePress(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p1)
    QTest.mouseMove(vp, p2)
    assert sc.is_interacting()
    # Simulate autosave firing mid-drag — must defer, NOT destroy/reset the dragged piece!
    ed.save_current()
    assert sc._lifted_drag_item is not None
    QTest.mouseMove(vp, p3)
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p3)
    qapp.processEvents()

    sel = sc.selected_annotations()
    assert len(sel) == 1
    lifted = sel[0]
    # Moved by ~(+140, +90) from (120, 80) -> ~(260, 170), definitely NOT (0, 0)!
    assert lifted.pos().x() > 200 and lifted.pos().y() > 130

    # Rapid arrow-key nudging (25 nudges) must be fast (< 0.5s) and move exact 25 px
    x0, y0 = lifted.pos().x(), lifted.pos().y()
    t0 = time.monotonic()
    for _ in range(25):
        sc.move_items([lifted], 1, 0)
    elapsed = time.monotonic() - t0
    assert elapsed < 0.5, f"Nudge too slow: {elapsed:.3f}s"
    assert abs(lifted.pos().x() - (x0 + 25)) < 0.01
    assert abs(lifted.pos().y() - y0) < 0.01

    # Undo coalesces the nudges cleanly back to (x0, y0)
    sc.undo_stack.undo()
    assert abs(lifted.pos().x() - x0) < 0.01
    ed.shutdown()
    ed.close()


def test_f6_toolbar_buttons_keep_size_with_corner_hotkey_badges(qapp, tmp_path):
    """F6: Toolbar buttons keep single-line label & full size; hotkeys show as corner badges and tooltips."""
    lib = Library(tmp_path / "lib")
    cid = lib.add_capture(_make_img(200, 150))
    ed = EditorWidget(lib, Settings())
    ed.resize(1200, 800)
    ed.open_capture(cid)
    ed.show()
    qapp.processEvents()

    for key, act in ed.tool_actions.items():
        assert "\n" not in act.text()
        btn = ed.ribbon.widgetForAction(act)
        assert btn is not None
        assert "font-size: 10px" not in btn.styleSheet()
        hk = ed.tool_hotkey(key)
        if hk:
            assert ed._hotkey_badges[key].text() == hk
            assert f"({hk})" in act.toolTip()
    ed.shutdown()
    ed.close()


def test_f7_menu_bar_replaces_upper_capture_toolbar(qapp, tmp_path):
    """F7: Upper CaptureBar toolbar is removed; actions live in QMenuBar + compact Capture button on ribbon."""
    from squibild.main_window import MainWindow
    from squibild.qt import QToolBar

    lib = Library(tmp_path / "lib")
    win = MainWindow(library=lib, settings=Settings())
    win.show()
    qapp.processEvents()

    assert win.capture_bar is None
    top_bars = [tb for tb in win.findChildren(QToolBar) if tb.objectName() == "CaptureBar"]
    assert top_bars == []

    menu_titles = [a.text().replace("&", "") for a in win.menuBar().actions()]
    for expected in ("Capture", "File", "View", "Settings", "Help"):
        assert expected in menu_titles

    assert win.editor.capture_button is not None
    assert win.editor.capture_button.text() == "Capture"
    win.close()


def test_f8_bottom_right_zoom_overlay_controls(qapp):
    """F8: Dedicated zoom widget (-, editable %, +, Fit) sits at bottom-right of CanvasView and works."""
    sc = CanvasScene(_make_img(400, 300))
    view = CanvasView(sc)
    view.resize(800, 600)
    view.show()
    qapp.processEvents()

    ov = view.zoom_overlay
    assert ov.isVisible()
    # Positioned in the bottom-right quadrant of the view
    assert ov.x() > view.width() // 2
    assert ov.y() > view.height() // 2

    z0 = view.zoom()
    ov.zoom_in_btn.click()
    assert view.zoom() > z0
    ov.zoom_out_btn.click()
    assert abs(view.zoom() - z0) < 0.05

    ov.zoom_edit.setText("250")
    ov.zoom_edit.returnPressed.emit()
    assert abs(view.zoom() - 2.5) < 0.01
    assert ov.zoom_edit.text() == "250%"

    ov.fit_btn.click()
    assert view.zoom() <= 1.0
    view.close()


def test_f9_wysiwyg_text_drag_auto_fit_click_outside_and_default_style(qapp, tmp_path):
    """F9: Text tool requires drag, edits WYSIWYG on-canvas, auto-fits box, click-outside deselects without creating new box, and always starts with default style."""
    from squibild.items import DEFAULT_TEXT_STYLE, TextItem
    from squibild.canvas import WysiwygTextEditor

    lib = Library(tmp_path / "lib")
    cid = lib.add_capture(_make_img(600, 400, "#ffffff"))
    ed = EditorWidget(lib, Settings())
    ed.resize(900, 650)
    ed.open_capture(cid)
    ed.show()
    sc = ed.scene
    view = ed.view
    view.set_zoom(1.0)
    qapp.processEvents()

    ed.set_tool("text")
    vp = view.viewport()

    # 1. Plain click (no drag) must NOT create a TextItem
    p_click = view.mapFromScene(QPointF(100, 100))
    QTest.mousePress(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p_click)
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p_click)
    qapp.processEvents()
    assert len(sc.annotation_items()) == 0

    # 2. Click-drag creates a TextItem and immediately enters on-canvas WYSIWYG editing
    p1 = view.mapFromScene(QPointF(60, 60))
    p2 = view.mapFromScene(QPointF(300, 150))
    QTest.mousePress(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p1)
    QTest.mouseMove(vp, p2)
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p2)
    qapp.processEvents()

    items = sc.annotation_items()
    assert len(items) == 1
    ti = items[0]
    assert isinstance(ti, TextItem)
    assert isinstance(view._inline_editor, WysiwygTextEditor)
    assert ti._editing_inline is True

    # Type directly into the WYSIWYG editor
    view._inline_editor.setText("Hello WYSIWYG")
    qapp.processEvents()
    assert ti.text == "Hello WYSIWYG"
    fs_large_box = ti.font_size
    assert fs_large_box >= 14

    # Restyle this text item (bold + blue) to verify next text item does NOT retain it
    sc.update_items([ti], "Style", bold=True, text_color="#FF0000FF")

    # 3. Clicking outside ends editing, deselects, and does NOT create a second text box
    p_out = view.mapFromScene(QPointF(500, 350))
    QTest.mousePress(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p_out)
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p_out)
    qapp.processEvents()
    assert view._inline_editor is None
    assert sc.selected_annotations() == []
    assert len(sc.annotation_items()) == 1
    assert ti.text == "Hello WYSIWYG"

    # 4. Dragging a smaller second text box starts with DEFAULT style (not bold, default color) and auto-fits smaller
    p3 = view.mapFromScene(QPointF(60, 220))
    p4 = view.mapFromScene(QPointF(180, 255))
    QTest.mousePress(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p3)
    QTest.mouseMove(vp, p4)
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p4)
    qapp.processEvents()
    assert len(sc.annotation_items()) == 2
    ti2 = [i for i in sc.annotation_items() if i.uid != ti.uid][0]
    assert ti2.bold == DEFAULT_TEXT_STYLE["bold"]
    assert ti2.text_color.name().lower() == QColor(DEFAULT_TEXT_STYLE["text_color"]).name().lower()
    assert ti2.font_family == DEFAULT_TEXT_STYLE["font_family"]
    assert ti2.font_size < fs_large_box
    ed.shutdown()
    ed.close()
