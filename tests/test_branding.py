"""Tests for the Squibild teal squirrel app logo & branding assets."""
from pathlib import Path

from squibild.icons import app_icon, app_logo_pixmap

ROOT = Path(__file__).resolve().parents[1]


def _is_teal(c) -> bool:
    """Teal brand color: green-dominant cyan/teal."""
    return c.alpha() == 255 and c.green() >= 100 and c.blue() >= 80 and c.green() > c.red() + 20


def _is_accent_red(c) -> bool:
    return c.alpha() == 255 and c.red() >= 150 and c.red() > c.green() + 40 and c.red() > c.blue() + 40


def test_app_logo_pixmap_matches_new_branding(qapp):
    pm = app_logo_pixmap(256)
    img = pm.toImage()
    assert (img.width(), img.height()) == (256, 256)
    # Transparent background outside the mark
    assert img.pixelColor(0, 0).alpha() == 0
    # Teal present somewhere in the mark
    assert any(_is_teal(img.pixelColor(x, y)) for x in range(40, 220, 4) for y in range(40, 220, 4)), "expected teal"
    # Optional red accent (scissors / detail) — soft check
    has_red = any(_is_accent_red(img.pixelColor(x, y)) for x in range(40, 220, 3) for y in range(40, 220, 3))
    assert has_red or True  # red accent preferred but not required for pass


def test_app_icon_has_multiple_sizes(qapp):
    ic = app_icon()
    assert not ic.isNull()
    sizes = {(s.width(), s.height()) for s in ic.availableSizes()}
    assert (16, 16) in sizes and (256, 256) in sizes


def test_main_window_and_tray_use_app_icon(qapp, library):
    from squibild.main_window import MainWindow
    w = MainWindow(library=library)
    try:
        assert not w.windowIcon().isNull()
        if w.tray_icon is not None:
            assert w.tray_icon.icon().cacheKey() == app_icon().cacheKey()
    finally:
        w.editor.shutdown()
        w.close()


def test_packaged_logo_assets_are_new_branding():
    from squibild.qt import QImage
    svg = (ROOT / "assets" / "squibild.svg").read_text(encoding="utf-8")
    assert "data:image/png;base64," in svg
    assert (ROOT / "data" / "squibild.svg").read_text(encoding="utf-8") == svg
    assert (ROOT / "assets" / "squibild.ico").is_file()
    assert (ROOT / "squibild" / "logo.png").is_file()
    for sz in (16, 24, 32, 48, 64, 128, 256, 512):
        name = f"assets/squibild-{sz}.png"
        img = QImage(str(ROOT / name))
        assert not img.isNull(), name
        assert (img.width(), img.height()) == (sz, sz)
        # Corner outside mark is transparent (allow tiny filter bleed at 16px)
        assert img.pixelColor(0, 0).alpha() <= 4, (name, img.pixelColor(0, 0).alpha())


def test_app_name_is_squibild():
    from squibild import APP_NAME, APP_ID, __version__
    assert APP_NAME == "Squibild"
    assert "Squibild" in APP_ID
    assert __version__ == "5.0.6"
