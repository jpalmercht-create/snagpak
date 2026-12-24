from snaptray import editor as ed_mod_qt_exec
"""v3.4.8: Unsharp Mask sharpening and the Effects > Sharpen... slider dialog."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PIL import Image, ImageEnhance, ImageFilter

from snaptray import effects
from snaptray.qt import QImage, QColor, Qt


def _soft_image(w=96, h=64, alpha=True):
    """A soft (blurred) two-tone image with a vertical edge and a transparent band."""
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    for y in range(h):
        for x in range(w):
            v = 70 if x < w // 2 else 190
            a = 0 if (alpha and y >= h - 8) else (128 if (alpha and y < 8) else 255)
            img.setPixelColor(x, y, QColor(v, v // 2 + 40, 255 - v, a))
    pil = effects.qimage_to_pil(img).filter(ImageFilter.GaussianBlur(2.0))
    return effects.pil_to_qimage(pil)


def _edge_contrast(img: QImage) -> float:
    """Sum of absolute horizontal luminance differences along the middle row."""
    y = img.height() // 2
    vals = [img.pixelColor(x, y) for x in range(img.width())]
    lum = [0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue() for c in vals]
    return sum(abs(lum[i + 1] - lum[i]) for i in range(len(lum) - 1))


def _alpha(img: QImage):
    return [[img.pixelColor(x, y).alpha() for x in range(img.width())] for y in range(img.height())]


def test_sharpen_default_increases_edge_contrast_and_preserves_alpha(qapp):
    soft = _soft_image()
    out, shift = effects.sharpen(soft)
    assert (shift.x(), shift.y()) == (0, 0)
    assert out.size() == soft.size()
    before, after = _edge_contrast(soft), _edge_contrast(out)
    assert after > before * 1.25, (before, after)
    assert _alpha(out) == _alpha(soft)
    # clearly stronger than the old subtle ImageEnhance.Sharpness(2.0)
    pil = effects.qimage_to_pil(soft)
    r, g, b, a = pil.split()
    old = ImageEnhance.Sharpness(Image.merge("RGB", (r, g, b))).enhance(2.0)
    old_q = effects.pil_to_qimage(Image.merge("RGBA", (*old.split(), a)))
    assert after > _edge_contrast(old_q)


def test_sharpen_strength_and_radius_scale(qapp):
    soft = _soft_image()
    weak, _ = effects.sharpen(soft, percent=50)
    strong, _ = effects.sharpen(soft, percent=350)
    assert _edge_contrast(soft) < _edge_contrast(weak) < _edge_contrast(strong)
    none, _ = effects.sharpen(soft, percent=0)
    assert _edge_contrast(none) == pytest.approx(_edge_contrast(soft))


def test_sharpen_backward_compatible_factor(qapp):
    soft = _soft_image()
    default, _ = effects.sharpen(soft)
    legacy_kw, _ = effects.sharpen(soft, factor=2.0)
    legacy_pos, _ = effects.sharpen(soft, 2.0)
    assert legacy_kw == default
    assert legacy_pos == default
    unchanged, _ = effects.sharpen(soft, factor=1.0)
    assert _edge_contrast(unchanged) == pytest.approx(_edge_contrast(soft))
    # explicit percent wins over factor
    a, _ = effects.sharpen(soft, factor=2.0, percent=300)
    b, _ = effects.sharpen(soft, percent=300)
    assert a == b


def test_sharpen_dialog_controls_and_apply(qapp, library, monkeypatch):
    from snaptray import editor as ed
    from snaptray.editor import SharpenDialog
    from snaptray.qt import QDialog

    d = SharpenDialog()
    assert (d.strength_slider.minimum(), d.strength_slider.maximum()) == (25, 400)
    assert (d.radius_slider.minimum(), d.radius_slider.maximum()) == (5, 50)
    assert d.strength() == 150 and d.radius() == 2.0
    assert d.strength_label.text() == "150%" and d.radius_label.text() == "2.0 px"
    d.strength_slider.setValue(260)
    d.radius_slider.setValue(35)
    assert d.strength_label.text() == "260%" and d.radius_label.text() == "3.5 px"

    ed = _make_editor(library)
    soft = _soft_image()
    cid = ed.library.add_capture(soft, title="soft")
    ed.open_capture(cid)
    assert ed.scene is not None
    before = QImage(ed.scene.base_image)

    labels = [a.text() for a in ed.effects_button.menu().actions()]
    assert "Sharpen..." in labels and "Sharpen" not in labels

    # Cancel leaves the image untouched
    monkeypatch.setattr(ed_mod_qt_exec, "qt_exec", lambda *a, **k: QDialog.DialogCode.Rejected)
    ed._sharpen_effect()
    assert ed.scene.base_image == before

    # Apply uses the slider values
    def fake_exec(dlg, *a, **k):
        assert isinstance(dlg, SharpenDialog)
        dlg.strength_slider.setValue(250)
        dlg.radius_slider.setValue(30)
        return QDialog.DialogCode.Accepted
    monkeypatch.setattr(ed_mod_qt_exec, "qt_exec", fake_exec)
    ed._sharpen_effect()
    expected, _ = effects.sharpen(before, percent=250, radius=3.0)
    assert ed.scene.base_image == expected
    assert _edge_contrast(ed.scene.base_image) > _edge_contrast(before)
    assert _alpha(ed.scene.base_image) == _alpha(before)
    ed.scene.undo_stack.undo()
    assert ed.scene.base_image == before
    d.deleteLater()
    ed.shutdown()
    ed.deleteLater()
    qapp.processEvents()


def _make_editor(library):
    from snaptray.config import Settings
    from snaptray.editor import EditorWidget
    return EditorWidget(library, Settings())
