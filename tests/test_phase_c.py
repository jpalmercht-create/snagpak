"""Phase C tests: #4 Flip H/V, #15 Live hover/slider previews, #16 Separate Brightness,
#17 Stronger ranges (0% opacity, heavy sharpening), #18 Two-way Clarity, #19 Enhance upscale,
#20 Separate Contrast."""
from __future__ import annotations

import pytest
from PIL import ImageFilter
from squibild import effects
from squibild.qt import QApplication, QColor, QImage, QPainter
from squibild.canvas import CanvasScene
from squibild.config import Settings
from squibild.editor import EditorWidget, EnhanceDialog, LiveSliderEffectDialog
from squibild.library import Library


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _split_img(w=80, h=60) -> QImage:
    im = QImage(w, h, QImage.Format.Format_ARGB32)
    im.fill(QColor("#202020"))
    p = QPainter(im)
    p.fillRect(0, 0, w // 2, h // 2, QColor("#E53935"))
    p.fillRect(w // 2, h // 2, w // 2, h // 2, QColor("#1E88E5"))
    p.end()
    return im


def test_4_flip_horizontal_and_vertical(qapp):
    im = _split_img(80, 60)
    fh, _ = effects.flip_horizontal(im)
    assert fh.pixelColor(70, 10) == QColor("#E53935")
    assert fh.pixelColor(10, 50) == QColor("#1E88E5")
    fv, _ = effects.flip_vertical(im)
    assert fv.pixelColor(10, 50) == QColor("#E53935")
    assert fv.pixelColor(70, 10) == QColor("#1E88E5")


def test_15_live_effect_preview_does_not_mutate_base_or_undo(qapp):
    sc = CanvasScene(_split_img(80, 60))
    orig = QImage(sc.base_image)
    assert sc.undo_stack.count() == 0
    sc.preview_effect("invert_colors")
    assert sc.undo_stack.count() == 0
    assert sc.base_image == orig
    assert sc.pixmap_item.pixmap().toImage().pixelColor(10, 10) != QColor("#E53935")
    sc.clear_effect_preview()
    assert sc.pixmap_item.pixmap().toImage().pixelColor(10, 10) == QColor("#E53935")


def test_16_17_18_20_brightness_contrast_clarity_opacity(qapp):
    im = _split_img(60, 40)
    pil = effects.qimage_to_pil(im).filter(ImageFilter.GaussianBlur(1.5))
    soft = effects.pil_to_qimage(pil)

    c0, _ = effects.clarity(soft, 0)
    assert c0 == soft
    c_neg, _ = effects.clarity(soft, -80)
    c_pos, _ = effects.clarity(soft, 100)
    assert c_neg != soft and c_pos != soft

    b_dark, _ = effects.brightness(im, -80)
    b_bright, _ = effects.brightness(im, 80)
    assert b_dark.pixelColor(10, 10).red() < im.pixelColor(10, 10).red()
    assert b_bright.pixelColor(10, 30).red() > im.pixelColor(10, 30).red()

    ct_low, _ = effects.contrast(im, -80)
    ct_hi, _ = effects.contrast(im, 80)
    assert ct_low != im and ct_hi != im

    op0, _ = effects.set_opacity(im, 0.0)
    assert op0.pixelColor(10, 10).alpha() == 0


def test_19_enhance_upscale_2x_and_4x_and_dialog(qapp):
    im = _split_img(40, 30)
    u2, _ = effects.enhance_upscale(im, scale=2, strength=60, mode="lanczos")
    assert u2.width() == 80 and u2.height() == 60
    u4, _ = effects.enhance_upscale(im, scale=4, strength=80, mode="lanczos")
    assert u4.width() == 160 and u4.height() == 120

    dlg = EnhanceDialog(im)
    assert dlg.scale_factor() == 2
    assert dlg.strength() == 60
    info = dlg.info_label.text()
    assert ("realesrgan-ncnn-vulkan" in info or "AI" in info or "Lanczos" in info)
    assert "offline" in info.lower() or "Lanczos" in info


def test_effects_menu_has_all_phase_c_entries(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("SQUIBILD_DATA_DIR", str(tmp_path))
    lib = Library(tmp_path / "lib")
    cid = lib.add_capture(_split_img())
    ed = EditorWidget(lib, Settings())
    ed.open_capture(cid)
    labels = [a.text() for a in ed.effects_button.menu().actions() if a.text()]
    assert "Brightness..." in labels
    assert "Contrast..." in labels
    assert any("Clarity" in l for l in labels)
    assert "Opacity..." in labels
    assert any("Enhance" in l for l in labels)
    assert "Flip" in labels
    ed.shutdown()
