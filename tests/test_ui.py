from PyQt6.QtCore import Qt

from conftest import make_image


def test_main_window_flow(qapp, data_dir):
    from snaptray.config import Settings
    from snaptray.library import Library
    from snaptray.main_window import MainWindow
    lib = Library()
    s = Settings()
    w = MainWindow(lib, s)
    w.resize(1300, 850)
    w.show()
    qapp.processEvents()
    cid = w.add_capture(make_image(400, 300), title="First", action="editor")
    assert w.editor.current_id == cid
    sc = w.editor.scene
    sc.add_annotation("arrow", 10, 10)
    w.editor.save_current()
    assert len(lib.get(cid)["elements"]) == 1
    cid2 = w.add_capture(make_image(), title="Second", action="library")
    assert w.stack.currentWidget() is w.library_view
    assert w.library_view.grid.count() == 2
    assert w.editor.tray.count() == 2
    w.library_view.search.setText("First")
    assert w.library_view.grid.count() == 1
    w.library_view.search.clear()
    fid = lib.create_folder("Docs")
    w.library_view._on_drop([cid2], fid)
    assert lib.get(cid2)["folder"] == "Docs"
    w.library_view.set_filter(("folder", fid))
    assert w.library_view.grid.count() == 1
    w.library_view.select_ids([cid2])
    w.library_view.add_tag_edit.setText("alpha, beta")
    w.library_view._batch_add_tag()
    assert lib.tags_for(cid2) == ["alpha", "beta"]
    w.open_in_editor(cid)
    assert w.editor.scene is sc
    w.editor.set_tool("crop")
    assert sc.tool == "crop"
    w.editor.set_tool("select")
    w.close()


def test_settings_roundtrip(data_dir):
    from snaptray.config import CaptureProfile, Settings
    s = Settings.load()
    assert len(s.profiles) == 4
    s.profiles.append(CaptureProfile("Custom", "window", 5, "library"))
    s.default_format = "WEBP"
    s.save()
    s2 = Settings.load()
    assert s2.profiles[-1].delay == 5 and s2.default_format == "WEBP"
