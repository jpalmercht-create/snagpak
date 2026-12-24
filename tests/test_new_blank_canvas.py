"""New Blank Canvas: Canvas bar mode toggle (Edit Canvas | New Blank Canvas),
1280x720 white default, transparent / custom background, saved like a screenshot."""
import pytest
from PyQt6.QtGui import QColor, QImage

from snaptray.config import Settings
from snaptray.library import Library
from snaptray.main_window import MainWindow


@pytest.fixture
def win(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("SNAPTRAY_DATA_DIR", str(tmp_path / "data"))
    lib = Library(tmp_path / "lib")
    w = MainWindow(lib, Settings())
    w.resize(1460, 920)
    w.show()
    qapp.processEvents()
    yield w
    w.editor.shutdown()
    w.close()
    lib.close()


def _open_canvas_bar(ed):
    ed.act_canvas.trigger()


def _visible(widget, ancestor):
    return widget.isVisibleTo(ancestor)


def test_canvas_button_defaults_to_edit_canvas_mode(win):
    ed = win.editor
    cid = win.library.add_capture(QImage(300, 200, QImage.Format.Format_ARGB32_Premultiplied))
    ed.open_capture(cid)
    _open_canvas_bar(ed)
    win.show()
    assert ed.context_stack.currentWidget() is ed._ctx_pages["canvas"]
    assert ed.canvas_mode == "edit"
    assert ed.canvas_mode_edit_btn.isChecked() and not ed.canvas_mode_new_btn.isChecked()
    # existing edit controls are visible, New Blank Canvas controls hidden
    for wdg in (ed.canvas_edit_w, ed.canvas_edit_h, ed.canvas_edit_apply_btn, ed.canvas_edit_fill_combo,
                *ed.canvas_edit_pads.values()):
        assert _visible(wdg, ed)
    for wdg in (ed.blank_w_spin, ed.blank_h_spin, ed.blank_preset_combo, ed.blank_transparent_cb,
                ed.blank_color_btn, ed.blank_create_btn):
        assert not _visible(wdg, ed)
    assert ed.canvas_edit_w.value() == 300 and ed.canvas_edit_h.value() == 200
    # toggle is at the left end of the bar
    assert ed.canvas_mode_edit_btn.x() < ed.canvas_mode_new_btn.x() < ed.canvas_mode_stack.x()


def test_edit_canvas_apply_resizes_like_dialog(win):
    ed = win.editor
    cid = win.library.add_capture(QImage(300, 200, QImage.Format.Format_ARGB32_Premultiplied))
    ed.open_capture(cid)
    _open_canvas_bar(ed)
    ed.canvas_edit_w.setValue(400)
    ed.canvas_edit_h.setValue(250)
    ed.canvas_edit_apply_btn.click()
    assert (ed.scene.base_image.width(), ed.scene.base_image.height()) == (400, 250)
    ed.canvas_edit_pads["left"].setValue(10)
    assert ed.canvas_edit_w.value() == 410
    ed.canvas_edit_apply_btn.click()
    assert (ed.scene.base_image.width(), ed.scene.base_image.height()) == (410, 250)


def test_toggle_new_blank_canvas_shows_defaults(win):
    ed = win.editor
    _open_canvas_bar(ed)
    ed.canvas_mode_new_btn.click()
    assert ed.canvas_mode == "new"
    for wdg in (ed.blank_w_spin, ed.blank_h_spin, ed.blank_preset_combo, ed.blank_transparent_cb,
                ed.blank_color_btn, ed.blank_create_btn):
        assert _visible(wdg, ed)
    assert not _visible(ed.canvas_edit_w, ed)
    assert ed.blank_w_spin.value() == 1280 and ed.blank_h_spin.value() == 720
    assert ed.blank_w_spin.minimum() >= 1 and ed.blank_w_spin.maximum() <= 20000
    assert not ed.blank_transparent_cb.isChecked()
    assert ed.blank_canvas_background() == QColor("#FFFFFF")
    assert ed.blank_create_btn.text() == "Create Canvas"
    # selecting Canvas again goes back to Edit Canvas default
    ed.set_tool("select")
    _open_canvas_bar(ed)
    assert ed.canvas_mode == "edit"


def test_create_default_white_canvas_saved_like_screenshot(win):
    ed = win.editor
    lib = win.library
    old = lib.add_capture(QImage(300, 200, QImage.Format.Format_ARGB32_Premultiplied))
    ed.open_capture(old)
    ed.refresh_tray()
    _open_canvas_bar(ed)
    ed.canvas_mode_new_btn.click()
    ed.blank_create_btn.click()

    assert lib.count() == 2
    cid = ed.current_id
    assert cid != old
    rec = lib.get(cid)
    assert rec["title"] == "Blank Canvas"
    assert rec["source"] == "canvas"
    img = QImage(rec["image_path"])
    assert (img.width(), img.height()) == (1280, 720)
    for x, y in ((0, 0), (640, 360), (1279, 719)):
        assert img.pixelColor(x, y) == QColor(255, 255, 255, 255)
    # slot 1 of the Quick Access tray, loaded in the editor, Select tool
    assert ed.tray.count() >= 2
    assert ed.tray.item(0).cid == cid
    assert (ed.scene.base_image.width(), ed.scene.base_image.height()) == (1280, 720)
    assert ed.scene.base_image.pixelColor(5, 5) == QColor(255, 255, 255, 255)
    assert win.stack.currentWidget() is ed
    assert ed.tool_actions["select"].isChecked()
    # next Canvas click is back in Edit Canvas mode
    _open_canvas_bar(ed)
    assert ed.canvas_mode == "edit"


def test_create_blank_canvas_with_empty_library(win):
    ed = win.editor
    assert win.library.count() == 0
    assert ed.scene is None
    assert ed.act_canvas.isEnabled()
    _open_canvas_bar(ed)
    assert ed.canvas_mode == "edit"
    ed.canvas_mode_new_btn.click()
    ed.blank_create_btn.click()
    assert win.library.count() == 1
    cid = ed.current_id
    assert cid is not None
    assert ed.tray.item(0).cid == cid
    assert (ed.scene.base_image.width(), ed.scene.base_image.height()) == (1280, 720)


def test_create_transparent_blank_canvas(win):
    ed = win.editor
    _open_canvas_bar(ed)
    ed.canvas_mode_new_btn.click()
    ed.blank_transparent_cb.setChecked(True)
    ed.blank_create_btn.click()
    rec = win.library.get(ed.current_id)
    img = QImage(rec["image_path"])
    assert img.hasAlphaChannel()
    for x, y in ((0, 0), (100, 100), (1279, 719)):
        assert img.pixelColor(x, y).alpha() == 0
    assert ed.scene.base_image.pixelColor(3, 3).alpha() == 0


def test_create_custom_color_blank_canvas(win):
    ed = win.editor
    _open_canvas_bar(ed)
    ed.canvas_mode_new_btn.click()
    ed.blank_transparent_cb.setChecked(True)
    ed.set_blank_canvas_color(QColor("#3366CC"))   # picking a color turns Transparent off
    assert not ed.blank_transparent_cb.isChecked()
    ed.blank_w_spin.setValue(640)
    ed.blank_h_spin.setValue(480)
    ed.blank_create_btn.click()
    img = QImage(win.library.get(ed.current_id)["image_path"])
    assert (img.width(), img.height()) == (640, 480)
    for x, y in ((0, 0), (320, 240), (639, 479)):
        assert img.pixelColor(x, y) == QColor("#3366CC")


def test_presets_update_size_and_last_size_persists(win, tmp_path):
    ed = win.editor
    _open_canvas_bar(ed)
    ed.canvas_mode_new_btn.click()
    labels = [ed.blank_preset_combo.itemText(i) for i in range(ed.blank_preset_combo.count())]
    assert labels == ["1280\u00d7720", "1920\u00d71080", "1080\u00d71080", "800\u00d7600", "Custom"]
    i = labels.index("1920\u00d71080")
    ed.blank_preset_combo.setCurrentIndex(i)
    ed.blank_preset_combo.activated.emit(i)
    assert (ed.blank_w_spin.value(), ed.blank_h_spin.value()) == (1920, 1080)
    ed.blank_w_spin.setValue(1000)
    assert ed.blank_preset_combo.currentText() == "Custom"
    i = labels.index("1080\u00d71080")
    ed.blank_preset_combo.setCurrentIndex(i)
    ed.blank_preset_combo.activated.emit(i)
    assert (ed.blank_w_spin.value(), ed.blank_h_spin.value()) == (1080, 1080)
    ed.blank_create_btn.click()
    assert (win.settings.blank_canvas_width, win.settings.blank_canvas_height) == (1080, 1080)
    loaded = Settings.load()
    assert (loaded.blank_canvas_width, loaded.blank_canvas_height) == (1080, 1080)

    lib2 = Library(tmp_path / "lib2")
    w2 = MainWindow(lib2, loaded)
    try:
        _open_canvas_bar(w2.editor)
        w2.editor.canvas_mode_new_btn.click()
        assert (w2.editor.blank_w_spin.value(), w2.editor.blank_h_spin.value()) == (1080, 1080)
        assert w2.editor.blank_preset_combo.currentText() == "1080\u00d71080"
    finally:
        w2.editor.shutdown()
        w2.close()
        lib2.close()


def test_fresh_settings_default_blank_size():
    s = Settings()
    assert (s.blank_canvas_width, s.blank_canvas_height) == (1280, 720)
