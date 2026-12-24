"""Branding tests: the SnapTray app logo is used for windows and the system tray."""
from pathlib import Path

from snaptray.icons import app_icon, app_logo_pixmap
from snaptray.qt import QColor

ROOT = Path(__file__).resolve().parents[1]


def _is_cyan(c: QColor) -> bool:
    return c.blue() > 200 and c.green() > 150 and c.red() < 90 and c.alpha() > 200


def test_app_logo_pixmap_matches_new_branding(qapp):
    pm = app_logo_pixmap(256)
    img = pm.toImage()
    assert (img.width(), img.height()) == (256, 256)
    assert img.pixelColor(0, 0).alpha() == 0  # transparent outside the rounded square
    bg = img.pixelColor(40, 40)
    assert bg.alpha() == 255 and bg.blue() > bg.red() and bg.red() < 30  # dark navy
    # cyan lightning bolt near the centre and cyan bracket strokes
    assert any(_is_cyan(img.pixelColor(x, y)) for x in range(110, 150) for y in range(120, 140))
    assert _is_cyan(img.pixelColor(48, 70)) or _is_cyan(img.pixelColor(49, 70))
    # bottom-right corner area has no watermark: matches the bottom-left corner area
    br = img.pixelColor(215, 215)
    bl = img.pixelColor(40, 215)
    assert abs(br.red() - bl.red()) <= 3 and abs(br.blue() - bl.blue()) <= 3


def test_app_icon_has_multiple_sizes(qapp):
    ic = app_icon()
    assert not ic.isNull()
    sizes = {(s.width(), s.height()) for s in ic.availableSizes()}
    assert (16, 16) in sizes and (256, 256) in sizes


def test_main_window_and_tray_use_app_icon(qapp, library):
    from snaptray.main_window import MainWindow
    w = MainWindow(library=library)
    try:
        assert not w.windowIcon().isNull()
        if w.tray_icon is not None:
            assert w.tray_icon.icon().cacheKey() == app_icon().cacheKey()
    finally:
        w.editor.shutdown()
        w.close()


def test_packaged_logo_assets_are_new_branding():
    from snaptray.qt import QImage
    svg = (ROOT / "assets" / "snaptray.svg").read_text()
    assert "#07101f" in svg and "#00ccfe" in svg
    assert (ROOT / "data" / "snaptray.svg").read_text() == svg
    for name in ("assets/snaptray-256.png", "assets/snaptray-128.png"):
        img = QImage(str(ROOT / name))
        assert not img.isNull()
        assert img.pixelColor(0, 0).alpha() == 0
        c = img.pixelColor(img.width() // 2, int(img.height() * 0.56))
        assert _is_cyan(c), (name, c.name())
