"""Squibild 5.0.6: Edit Canvas anchor is respected by Expand (+100 px), gives visual feedback,
and survives Expand / Apply; Custom Size Apply keeps using the anchor."""
from __future__ import annotations

import pytest

from squibild.qt import QColor, QImage, Qt
from squibild.library import Library
from squibild.main_window import MainWindow

W, H = 240, 160

# anchor id -> expected (left, top, right, bottom) padding for Expand (+100 px)
EXPECTED = {
    0: (0, 0, 200, 200),      # top-left
    1: (100, 0, 100, 200),    # top-center
    2: (200, 0, 0, 200),      # top-right
    3: (0, 100, 200, 100),    # middle-left
    4: (100, 100, 100, 100),  # center
    5: (200, 100, 0, 100),    # middle-right
    6: (0, 200, 200, 0),      # bottom-left
    7: (100, 200, 100, 0),    # bottom-center
    8: (200, 200, 0, 0),      # bottom-right
}


def _img(w=W, h=H, color="#28599f") -> QImage:
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(QColor(color))
    return img


def _setup():
    lib = Library()
    cid = lib.add_capture(_img())
    w = MainWindow(lib, None)
    w.resize(1200, 800)
    w.show()
    ed = w.editor
    ed.open_capture(cid)
    ed.set_canvas_mode("edit") if hasattr(ed, "set_canvas_mode") else None
    return lib, w, ed


def _content_offset(img: QImage) -> tuple[int, int]:
    """Top-left of the original (blue) image inside the expanded canvas."""
    target = QColor("#28599f").rgb()
    for y in range(img.height()):
        for x in range(img.width()):
            if img.pixel(x, y) == target:
                return x, y
    raise AssertionError("original image not found")


@pytest.mark.parametrize("idx", sorted(EXPECTED))
def test_expand_respects_each_anchor(qapp, data_dir, idx):
    lib, w, ed = _setup()
    try:
        ed.canvas_edit_fill_combo.setCurrentIndex(1)   # white fill
        ed.canvas_edit_anchor.button(idx).click()
        assert ed.canvas_edit_anchor.checkedId() == idx
        left, top, right, bottom = EXPECTED[idx]
        assert ed.expand_pads_for_anchor(100) == (left, top, right, bottom)
        ed.canvas_expand_btn.click()
        img = ed.scene.base_image
        assert (img.width(), img.height()) == (W + 200, H + 200)
        assert _content_offset(img) == (left, top)
        # Anchor choice is kept for the next Expand
        assert ed.canvas_edit_anchor.checkedId() == idx
    finally:
        w.close()
        lib.close()


def test_repeated_expand_keeps_anchor(qapp, data_dir):
    lib, w, ed = _setup()
    try:
        ed.canvas_edit_fill_combo.setCurrentIndex(1)
        ed.canvas_edit_anchor.button(2).click()
        ed.expand_canvas_preset()
        ed.expand_canvas_preset()
        img = ed.scene.base_image
        assert (img.width(), img.height()) == (W + 400, H + 400)
        assert _content_offset(img) == (400, 0)
    finally:
        w.close()
        lib.close()


def test_anchor_click_shows_preview_and_status_hint(qapp, data_dir):
    lib, w, ed = _setup()
    msgs = []
    ed.status.connect(msgs.append)
    try:
        assert not ed.view.anchor_preview_active()
        ed.canvas_edit_anchor.button(2).click()
        assert ed.view.anchor_preview_active()
        assert ed.view._anchor_preview == ((200, 0, 0, 200), 2)
        assert msgs[-1] == ("Anchor: top-right. Expand and Custom Size will grow the canvas "
                            "away from this corner")
        assert ed.view._anchor_preview_timer.interval() == 1500
        ed.view._anchor_preview_timer.timeout.emit()
        assert not ed.view.anchor_preview_active()
        ed.canvas_edit_anchor.button(4).click()
        assert msgs[-1].startswith("Anchor: center.")
        # Preview disappears once Expand is applied
        ed.expand_canvas_preset()
        assert not ed.view.anchor_preview_active()
    finally:
        w.close()
        lib.close()


def test_custom_size_apply_uses_anchor(qapp, data_dir):
    lib, w, ed = _setup()
    try:
        ed.canvas_edit_fill_combo.setCurrentIndex(1)
        ed.canvas_edit_anchor.button(2).click()
        ed.canvas_edit_w.setValue(W + 60)
        ed.canvas_edit_h.setValue(H + 40)
        ed.canvas_edit_apply_btn.click()
        img = ed.scene.base_image
        assert (img.width(), img.height()) == (W + 60, H + 40)
        assert _content_offset(img) == (60, 0)
        assert ed.canvas_edit_anchor.checkedId() == 2
    finally:
        w.close()
        lib.close()


def test_padding_mode_applies_pads_exactly_and_anchor_hint_says_so(qapp, data_dir):
    lib, w, ed = _setup()
    msgs = []
    ed.status.connect(msgs.append)
    try:
        ed.canvas_edit_fill_combo.setCurrentIndex(1)
        ed.canvas_edit_pads["left"].setValue(30)
        ed.canvas_edit_pads["bottom"].setValue(10)
        ed.canvas_edit_anchor.button(8).click()
        assert "padding values are applied exactly as entered" in msgs[-1]
        ed.canvas_edit_apply_btn.click()
        img = ed.scene.base_image
        assert (img.width(), img.height()) == (W + 30, H + 10)
        assert _content_offset(img) == (30, 0)
    finally:
        w.close()
        lib.close()
