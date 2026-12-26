"""Phase D tests: #10 Persistent per-image undo history, #11 Single-key tool hotkeys + Settings,
#25 Live text-size preview during inline editing, #26 Font style hover preview."""
from __future__ import annotations

import pytest
from squibild.qt import QApplication, QColor, QImage, QLineEdit, Qt
from squibild.canvas import CanvasScene
from squibild.config import DEFAULT_TOOL_HOTKEYS, Settings
from squibild.editor import EditorWidget
from squibild.library import Library
from squibild.settings_dialog import SettingsDialog


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _img(w=200, h=150) -> QImage:
    im = QImage(w, h, QImage.Format.Format_ARGB32)
    im.fill(QColor("#ffffff"))
    return im


def test_10_persistent_undo_history_survives_restart(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("SQUIBILD_DATA_DIR", str(tmp_path))
    lib = Library(tmp_path / "lib")
    cid = lib.add_capture(_img())

    ed1 = EditorWidget(lib, Settings())
    ed1.open_capture(cid)
    sc1 = ed1.scene
    sc1.add_annotation("rect", 10, 10, rect=[0, 0, 50, 40])
    sc1.add_annotation("ellipse", 80, 20, rect=[0, 0, 40, 40])
    assert len(sc1.annotation_items()) == 2
    ed1.save_current()
    ed1.shutdown()

    lib2 = Library(tmp_path / "lib")
    ed2 = EditorWidget(lib2, Settings())
    ed2.open_capture(cid)
    sc2 = ed2.scene
    assert len(sc2.annotation_items()) == 2
    assert sc2.undo_stack.canUndo()
    sc2.undo_stack.undo()
    assert len(sc2.annotation_items()) == 1
    sc2.undo_stack.undo()
    assert len(sc2.annotation_items()) == 0
    ed2.shutdown()


def test_11_tool_hotkeys_defaults_labels_and_settings(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("SQUIBILD_DATA_DIR", str(tmp_path))
    lib = Library(tmp_path / "lib")
    cid = lib.add_capture(_img())
    s = Settings()
    ed = EditorWidget(lib, s)
    ed.open_capture(cid)

    for k, expected in DEFAULT_TOOL_HOTKEYS.items():
        assert ed._hotkey_badges[k].text() == expected
        if k == "effects":
            assert f"({expected})" in ed.effects_button.toolTip()
            assert "\n" not in ed.effects_button.text()
        else:
            assert f"({expected})" in ed.tool_actions[k].toolTip()
            assert "\n" not in ed.tool_actions[k].text()

    assert ed.handle_single_key_hotkey("D")
    assert ed.scene.tool == "draw"
    assert not ed.handle_single_key_hotkey("K")
    assert ed.handle_single_key_hotkey("T")
    assert ed.scene.tool == "text"
    assert ed.handle_single_key_hotkey("S")
    assert ed.scene.tool == "select"

    dlg = SettingsDialog(s)
    dlg.hotkey_edits["draw"].setText("W")
    dlg._accept()
    ed.apply_tool_hotkeys()
    assert ed.tool_hotkey("draw") == "W"
    assert ed.handle_single_key_hotkey("W")
    assert ed.scene.tool == "draw"
    ed.shutdown()


def test_25_live_text_size_updates_open_inline_editor(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("SQUIBILD_DATA_DIR", str(tmp_path))
    lib = Library(tmp_path / "lib")
    cid = lib.add_capture(_img(400, 300))
    ed = EditorWidget(lib, Settings())
    ed.resize(800, 600)
    ed.open_capture(cid)
    sc = ed.scene
    uid = sc.add_annotation("text", 50, 50, text="Hello", font_size=18)
    it = sc.item_by_uid(uid)
    it.setSelected(True)
    assert ed.view.start_inline_edit(uid)
    inline = ed.view._inline_editor
    assert inline is not None
    small_px = inline.font().pixelSize()

    sc.update_items([it], "Text Size", font_size=60)
    qapp.processEvents()
    assert inline.font().pixelSize() > small_px
    assert inline.font().pixelSize() >= 40
    ed.shutdown()


def test_26_font_hover_preview_and_revert(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("SQUIBILD_DATA_DIR", str(tmp_path))
    lib = Library(tmp_path / "lib")
    cid = lib.add_capture(_img(400, 300))
    ed = EditorWidget(lib, Settings())
    ed.open_capture(cid)
    sc = ed.scene
    uid = sc.add_annotation("text", 50, 50, text="Preview", font_family="Sans Serif")
    it = sc.item_by_uid(uid)
    it.setSelected(True)
    orig_family = it.font_family

    alt_idx = -1
    for i in range(min(30, ed.font_combo.count())):
        if ed.font_combo.itemText(i) != orig_family:
            alt_idx = i
            break
    if alt_idx >= 0:
        alt_fam = ed.font_combo.itemText(alt_idx)
        ed.font_combo.highlighted.emit(alt_idx)
        assert it.font_family == alt_fam
        assert sc.undo_stack.count() == 1
        ed.revert_font_preview()
        assert it.font_family == orig_family
    ed.shutdown()
