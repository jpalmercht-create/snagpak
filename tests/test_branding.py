"""Tests for the SnagPak vibrant electric-blue double-screen app logo & branding assets."""
from pathlib import Path

from snagpak.icons import app_icon, app_logo_pixmap

ROOT = Path(__file__).resolve().parents[1]


def _is_electric_blue(c) -> bool:
    return c.alpha() == 255 and c.blue() >= 150 and c.blue() > c.red() + 80


def _is_neon_mint(c) -> bool:
    return c.alpha() == 255 and c.green() >= 180 and c.green() > c.red() + 100


def _is_pure_black_squircle(c) -> bool:
    return c.alpha() == 255 and c.red() <= 20 and c.green() <= 20 and c.blue() <= 25


def test_app_logo_pixmap_matches_new_branding(qapp):
    pm = app_logo_pixmap(256)
    img = pm.toImage()
    assert (img.width(), img.height()) == (256, 256)
    assert img.pixelColor(0, 0).alpha() == 0
    bg = img.pixelColor(32, 32)
    assert _is_pure_black_squircle(bg), bg.name()
    assert any(_is_electric_blue(img.pixelColor(x, y)) for x in range(80, 180, 4) for y in range(100, 180, 4))
    assert any(_is_neon_mint(img.pixelColor(x, y)) for x in range(60, 180, 2) for y in range(90, 200, 2))


def test_app_icon_has_multiple_sizes(qapp):
    ic = app_icon()
    assert not ic.isNull()
    sizes = {(s.width(), s.height()) for s in ic.availableSizes()}
    assert (16, 16) in sizes and (256, 256) in sizes


def test_main_window_and_tray_use_app_icon(qapp, library):
    from snagpak.main_window import MainWindow
    w = MainWindow(library=library)
    try:
        assert not w.windowIcon().isNull()
        if w.tray_icon is not None:
            assert w.tray_icon.icon().cacheKey() == app_icon().cacheKey()
    finally:
        w.editor.shutdown()
        w.close()


def test_packaged_logo_assets_are_new_branding():
    from snagpak.qt import QImage
    svg = (ROOT / "assets" / "snagpak.svg").read_text(encoding="utf-8")
    assert "data:image/png;base64," in svg
    assert (ROOT / "data" / "snagpak.svg").read_text(encoding="utf-8") == svg
    assert (ROOT / "assets" / "snagpak.ico").is_file()
    assert (ROOT / "snagpak" / "logo.png").is_file()
    for sz in (16, 24, 32, 48, 64, 128, 256, 512):
        name = f"assets/snagpak-{sz}.png"
        img = QImage(str(ROOT / name))
        assert not img.isNull(), name
        assert (img.width(), img.height()) == (sz, sz)
        # Corner outside rounded squircle is transparent (allow tiny LANCZOS filter bleed at 16px)
        assert img.pixelColor(0, 0).alpha() <= 4, (name, img.pixelColor(0, 0).alpha())
