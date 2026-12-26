"""Regression tests for Squibild 5.0.6: 'Back to Editor' button in the Library sidebar, and
Cut Out 'With gap' following the selected edge style."""
from __future__ import annotations

import pytest

from squibild.qt import QColor, QImage
from squibild import effects
from squibild.library import Library
from squibild.main_window import MainWindow


def _img(w=240, h=160, color="#28599f") -> QImage:
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(QColor(color))
    return img


# ------------------------------------------------------------------ Back to Editor
def _window(library):
    w = MainWindow(library, None)
    w.resize(1200, 800)
    w.show()
    return w


def test_back_to_editor_button_is_at_top_of_library_sidebar(qapp, data_dir):
    lib = Library()
    w = _window(lib)
    try:
        btn = w.sidebar_panel.back_to_editor_btn
        assert btn.text() == "Back to Editor"
        assert not btn.icon().isNull()
        lay = w.sidebar_panel.layout()
        assert lay.indexOf(w.sidebar_panel.brand_header) == 0   # brand header at the very top
        assert lay.indexOf(btn) == 1                      # directly below the brand header
        assert btn.geometry().bottom() <= w.sidebar_panel.tree.geometry().top()
        # Still visible after opening a folder from the sidebar
        fid = lib.create_folder("Shots")
        w.show_library()
        w.library_view.set_filter(("folder", fid))
        qapp.processEvents()
        assert btn.isVisible()
        # View menu entry is kept
        assert any(a.text() == "Editor" for a in w.menu_view.actions())
    finally:
        w.close()
        lib.close()


def test_back_to_editor_button_returns_from_folder_to_editor(qapp, data_dir):
    lib = Library()
    cid = lib.add_capture(_img())
    fid = lib.create_folder("Shots")
    lib.set_folder([cid], fid)
    w = _window(lib)
    try:
        w._on_sidebar_filter(("folder", fid))
        qapp.processEvents()
        assert w.stack.currentWidget() is w.library_view
        w.sidebar_panel.back_to_editor_btn.click()
        qapp.processEvents()
        assert w.stack.currentWidget() is w.editor
        assert w.act_editor.isChecked()
        assert w.editor.current_id == cid
    finally:
        w.close()
        lib.close()


def test_back_to_editor_with_nothing_open_loads_most_recent_or_empty(qapp, data_dir):
    lib = Library()
    w = _window(lib)
    try:
        # Empty library: still switches to the Editor (empty state)
        w.show_library()
        w.sidebar_panel.back_to_editor_btn.click()
        assert w.stack.currentWidget() is w.editor
        assert w.editor.current_id is None
    finally:
        w.close()
    cid = lib.add_capture(_img())
    w = _window(lib)
    try:
        w.editor.close_capture(w.editor.current_id)
        assert w.editor.current_id is None
        w.show_library()
        w.sidebar_panel.back_to_editor_btn.click()
        assert w.stack.currentWidget() is w.editor
        assert w.editor.current_id == cid
    finally:
        w.close()
        lib.close()


# ------------------------------------------------------------------ Cut Out with gap edge styles
def _alpha_profile_h(img, x):
    """For each row, alpha at column x."""
    return [img.pixelColor(x, y).alpha() for y in range(img.height())]


def _boundaries_h(img, x):
    """Rows where the column x crosses between opaque and transparent (alpha 128)."""
    a = _alpha_profile_h(img, x)
    return [y for y in range(1, len(a)) if (a[y - 1] >= 128) != (a[y] >= 128)]


def _transparent_run_h(img, x):
    a = _alpha_profile_h(img, x)
    return sum(1 for v in a if v < 128)


STYLED = ("sawtooth", "wave", "torn")


@pytest.mark.parametrize("orientation", ["horizontal", "vertical"])
@pytest.mark.parametrize("style", effects.CUTOUT_EDGES)
def test_cutout_gap_edges_follow_edge_style(qapp, orientation, style):
    src = _img(240, 160)
    out = effects.cut_out(src, orientation, 50, 90, style, gap=True, gap_px=12)
    # Lay lines out as alpha lists running across the cut; one list per position along the cut.
    lines = []
    if orientation == "horizontal":
        for x in range(1, out.width() - 1):   # skip the outermost pixels (image border AA)
            lines.append([out.pixelColor(x, y).alpha() for y in range(out.height())])
    else:
        for y in range(1, out.height() - 1):
            lines.append([out.pixelColor(x, y).alpha() for x in range(out.width())])
    tops, bots, widths = [], [], []
    for a in lines:
        b = [i for i in range(1, len(a)) if (a[i - 1] >= 128) != (a[i] >= 128)]
        assert len(b) == 2, (style, orientation, b)
        tops.append(b[0])
        bots.append(b[1])
        # Gap width from partial-alpha coverage, so antialiasing does not skew it
        widths.append(sum(1.0 - v / 255.0 for v in a))
    if style in STYLED:
        # Both edges vary along the cut (not straight), and mirror each other: constant width
        assert max(tops) - min(tops) >= 4, (style, tops)
        assert max(bots) - min(bots) >= 4, (style, bots)
        assert max(widths) - min(widths) <= 1.5, (style, widths)
        # Same shape as the No-gap seam for this style
        nogap = effects.cut_out(src, orientation, 50, 90, style, gap=False)
        assert (nogap.width(), nogap.height()) == ((240, 120) if orientation == "horizontal" else (200, 160))
    else:
        assert max(tops) - min(tops) <= 1
        assert max(bots) - min(bots) <= 1
        if style == "smooth":
            assert all(abs(wd - 12) <= 0.5 for wd in widths), widths


@pytest.mark.parametrize("style", STYLED)
def test_cutout_gap_profile_matches_no_gap_seam(qapp, style):
    """The gap edges use the same profile as the No-gap styled seam, offset by the gap."""
    src = _img(240, 160)
    nogap = effects.cut_out(src, "horizontal", 50, 90, style, gap=False)
    gap = effects.cut_out(src, "horizontal", 50, 90, style, gap=True, gap_px=12)
    assert gap.height() == nogap.height() + 12
    # No-gap seam shows as a darkened line; locate it by darkest pixel per column.
    def seam_rows(img):
        rows = []
        for x in range(0, img.width(), 4):
            best, by = 999, None
            for y in range(30, 72):
                c = img.pixelColor(x, y)
                lum = c.red() + c.green() + c.blue() + (255 - c.alpha())
                if lum < best:
                    best, by = lum, y
            rows.append(by)
        return rows
    seam = seam_rows(nogap)
    tops = []
    for x in range(0, gap.width(), 4):
        b = _boundaries_h(gap, x)
        tops.append(b[0])
    # Both follow the same up/down pattern: correlation of successive differences
    ds = [seam[i + 1] - seam[i] for i in range(len(seam) - 1)]
    dt = [tops[i + 1] - tops[i] for i in range(len(tops) - 1)]
    agree = sum(1 for a, b in zip(ds, dt) if (a > 0) == (b > 0) and (a < 0) == (b < 0))
    assert agree >= 0.8 * len(ds), (style, seam, tops)


def test_cutout_blurred_gap_softens_both_edges(qapp):
    src = _img(240, 160)
    out = effects.cut_out(src, "horizontal", 50, 90, "blurred", gap=True, gap_px=12)
    col = _alpha_profile_h(out, 120)
    partial = [y for y, a in enumerate(col) if 0 < a < 255]
    assert any(y < 56 for y in partial) and any(y > 56 for y in partial)
    smooth = effects.cut_out(src, "horizontal", 50, 90, "smooth", gap=True, gap_px=12)
    assert not [a for a in _alpha_profile_h(smooth, 120) if 0 < a < 255]


def test_cutout_gap_via_canvas_keeps_styled_edges(qapp):
    from squibild.canvas import CanvasScene
    sc = CanvasScene(_img(240, 160))
    sc.defaults["cutout_gap"] = True
    assert sc.apply_cut_out("horizontal", 50, 90, "sawtooth")
    assert sc.base_image.height() == 132
    tops = [_boundaries_h(sc.base_image, x)[0] for x in range(0, 240, 2)]
    assert max(tops) - min(tops) >= 4
