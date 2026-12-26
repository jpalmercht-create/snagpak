"""Squibild 5.0.6: squirrel logo in the Library sidebar brand header and the empty Editor state."""
from __future__ import annotations

from squibild.qt import QColor, QImage, QPoint, Qt
from squibild.qt import QApplication
from squibild.library import Library
from squibild.main_window import MainWindow
from squibild.editor import empty_editor_hint


def _img(w=240, h=160, color="#28599f") -> QImage:
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(QColor(color))
    return img


def _window(library):
    w = MainWindow(library, None)
    w.resize(1200, 800)
    w.show()
    return w


def test_sidebar_brand_header_above_back_to_editor(qapp, data_dir):
    lib = Library()
    w = _window(lib)
    try:
        sp = w.sidebar_panel
        lay = sp.layout()
        assert lay.indexOf(sp.brand_header) == 0
        assert lay.indexOf(sp.back_to_editor_btn) == 1
        assert sp.brand_name.text() == "Squibild"
        from squibild.main_window import STYLE as _S
        assert "QLabel#SidebarBrandName" in _S and "font-weight: 700" in _S.split("QLabel#SidebarBrandName")[1].split("}")[0]
        pm = sp.brand_logo.pixmap()
        assert pm is not None and not pm.isNull()
        dpr = pm.devicePixelRatio()
        assert 40 <= pm.width() / dpr <= 48
        assert 40 <= pm.height() / dpr <= 48
        qapp.processEvents()
        assert sp.brand_header.isVisible()
        assert sp.brand_header.geometry().bottom() <= sp.back_to_editor_btn.geometry().top()
        assert sp.brand_header.height() <= 60          # compact
        # Still there inside a folder view
        fid = lib.create_folder("Shots")
        w.show_library()
        w.library_view.set_filter(("folder", fid))
        qapp.processEvents()
        assert sp.brand_header.isVisible()
    finally:
        w.close()
        lib.close()


def test_empty_editor_shows_faded_logo_and_hint(qapp, data_dir):
    lib = Library()
    w = _window(lib)
    try:
        ed = w.editor
        w.show_editor() if hasattr(w, "show_editor") else None
        qapp.processEvents()
        es = ed.view.empty_state
        assert ed.current_id is None
        assert es.isVisible()
        pm = es.logo_label.pixmap()
        assert pm is not None and not pm.isNull()
        assert 160 <= pm.width() / pm.devicePixelRatio() <= 200
        assert es.hint_label.text() == "Press Print Screen to capture, or open an image"
        assert es.parentWidget() is ed.view.viewport()
        assert es.geometry() == ed.view.viewport().rect()
        # Faded: the logo pixels are semi-transparent
        img = pm.toImage()
        alphas = [img.pixelColor(x, y).alpha()
                  for x in range(0, img.width(), 4) for y in range(0, img.height(), 4)]
        assert 0 < max(alphas) <= int(255 * 0.35) + 2
    finally:
        w.close()
        lib.close()


def test_empty_state_hides_when_image_opens_and_returns_when_closed(qapp, data_dir):
    lib = Library()
    cid = lib.add_capture(_img())
    w = _window(lib)
    try:
        ed = w.editor
        es = ed.view.empty_state
        ed.open_capture(cid)
        qapp.processEvents()
        assert ed.current_id == cid
        assert ed.view.scene() is not None
        assert not es.isVisible()
        ed.close_capture(cid)
        qapp.processEvents()
        assert ed.current_id is None
        assert es.isVisible()
    finally:
        w.close()
        lib.close()


def test_empty_state_does_not_intercept_mouse_or_drops(qapp, data_dir):
    lib = Library()
    w = _window(lib)
    try:
        ed = w.editor
        es = ed.view.empty_state
        assert es.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        assert not es.acceptDrops()
        vp = ed.view.viewport()
        center = vp.rect().center()
        hit = vp.childAt(center)
        assert hit is not es and hit is not es.logo_label and hit is not es.hint_label
        # Opening an image while the empty state is showing still works
        cid = lib.add_capture(_img())
        ed.open_capture(cid)
        qapp.processEvents()
        assert ed.current_id == cid and not es.isVisible()
    finally:
        w.close()
        lib.close()


def test_empty_hint_uses_configured_capture_shortcut():
    class S:
        capture_shortcut = "Ctrl+Shift+S"
    assert empty_editor_hint(S()) == "Press Ctrl+Shift+S to capture, or open an image"
    S.capture_shortcut = "Print"
    assert empty_editor_hint(S()) == "Press Print Screen to capture, or open an image"
    assert empty_editor_hint(None) == "Press Print Screen to capture, or open an image"
