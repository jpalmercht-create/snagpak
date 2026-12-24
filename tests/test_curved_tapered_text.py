"""v3.4.4: Curved text (draggable Bezier handles like arrows) and character size Taper."""
from __future__ import annotations

import pytest
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QPushButton, QSpinBox

from snaptray.config import Settings
from snaptray.editor import EditorWidget
from snaptray.items import TextItem, item_from_dict
from snaptray.library import Library

L = Qt.MouseButton.LeftButton
N = Qt.KeyboardModifier.NoModifier


def img(w=900, h=600) -> QImage:
    im = QImage(w, h, QImage.Format.Format_ARGB32)
    im.fill(QColor("#ffffff"))
    return im


@pytest.fixture
def editor(qapp, tmp_path):
    lib = Library(tmp_path)
    cid = lib.add_capture(img(), "curve")
    ed = EditorWidget(lib, Settings())
    ed.resize(1500, 900)
    ed.show()
    ed.open_capture(cid)
    ed.view.set_zoom(1.0)
    qapp.processEvents()
    yield ed
    ed.shutdown()
    ed.close()
    qapp.processEvents()
    lib.close()


def at(ed, pt):
    return ed.view.mapFromScene(pt)


def drag(ed, a, b):
    v = ed.view.viewport()
    QTest.mousePress(v, L, N, at(ed, a))
    QTest.mouseMove(v, at(ed, (a + b) / 2))
    QTest.mouseMove(v, at(ed, b))
    QTest.mouseRelease(v, L, N, at(ed, b))
    QApplication.processEvents()


def add_text(ed, text="Curved Text", x=150, y=200, **props) -> TextItem:
    sc = ed.scene
    d = TextItem(QRectF(0, 0, 300, 80)).to_dict()
    d.update({"x": x, "y": y, "text": text, "font_size": 40})
    d.update(props)
    uid = sc.add_items([d], "Add Text")[0]
    it = sc.item_by_uid(uid)
    ed.set_tool("text")
    sc.clearSelection()
    it.setSelected(True)
    QApplication.processEvents()
    return it


def render(it: TextItem) -> QImage:
    im, _r = it._render_to_image()
    return im


def ink_columns(im: QImage):
    cols = []
    for x in range(im.width()):
        ys = [y for y in range(im.height()) if QColor(im.pixel(x, y)).alpha() > 40
              and QColor(im.pixel(x, y)).lightness() < 200]
        cols.append(ys)
    return cols


def ink_pixels(im: QImage) -> int:
    n = 0
    for x in range(im.width()):
        for y in range(im.height()):
            c = QColor(im.pixel(x, y))
            if c.alpha() > 40 and c.lightness() < 230:
                n += 1
    return n


def glyph_heights(it: TextItem) -> list[float]:
    """Height of each laid-out glyph path (proxy for character size)."""
    from PyQt6.QtGui import QFont, QPainterPath, QTransform
    f = it.make_font()
    f.setUnderline(False)
    out = []
    for g in it.glyph_layout():
        if not g["ch"].strip():
            out.append(0.0)
            continue
        gp = QPainterPath()
        gp.addText(QPointF(0, 0), f, g["ch"])
        out.append(gp.boundingRect().height() * g["scale"])
    return out


# ------------------------------------------------------------------ defaults / compatibility
def test_defaults_are_straight_and_uniform():
    it = TextItem()
    assert it.curved is False and it.taper == 0
    assert not it._special_text()
    d = it.to_dict()
    assert d["curved"] is False and d["taper"] == 0


def test_straight_uniform_render_matches_legacy_path():
    a = TextItem(QRectF(0, 0, 220, 52)); a.text = "Hello World"
    b = TextItem(QRectF(0, 0, 220, 52)); b.text = "Hello World"
    b.apply_dict({"curved": False, "taper": 0})
    assert render(a) == render(b)
    c = TextItem(QRectF(0, 0, 220, 52)); c.text = "Hello World"; c.outline_enabled = True
    d = TextItem(QRectF(0, 0, 220, 52)); d.text = "Hello World"; d.outline_enabled = True
    d.apply_dict({"taper": 0, "curved": False})
    assert render(c) == render(d)


# ------------------------------------------------------------------ taper scales
def test_taper_scales_positive_negative_zero():
    it = TextItem(); it.text = "ABCDE"
    assert it.taper_scales(5) == [1.0] * 5
    it.taper = 80
    s = it.taper_scales(5)
    assert s[0] == pytest.approx(1.0)
    assert s[-1] == pytest.approx(max(0.25, 1 - 0.75 * 0.8))
    assert all(s[i] > s[i + 1] for i in range(4))
    it.taper = -80
    s = it.taper_scales(5)
    assert s[-1] == pytest.approx(1.0)
    assert s[0] == pytest.approx(0.4)
    assert all(s[i] < s[i + 1] for i in range(4))
    it.taper = 100
    assert it.taper_scales(3)[-1] == pytest.approx(0.25)
    it.taper = 500
    d = it.to_dict(); d["taper"] = 500
    it.apply_dict(d)
    assert it.taper == 100


@pytest.mark.parametrize("curved", [False, True])
def test_glyph_sizes_follow_taper_on_straight_and_curved(curved):
    it = TextItem(QRectF(0, 0, 320, 80)); it.text = "TAPER"; it.font_size = 40
    if curved:
        it.set_curved(True)
    it.taper = 80
    h = glyph_heights(it)
    assert h[0] > h[-1] * 1.8
    it.taper = -80
    h = glyph_heights(it)
    assert h[-1] > h[0] * 1.8
    it.taper = 0
    h = glyph_heights(it)
    assert h[0] == pytest.approx(h[-1])


@pytest.mark.parametrize("curved", [False, True])
def test_tapered_render_has_pixels_and_baseline(curved):
    it = TextItem(QRectF(0, 0, 320, 80)); it.text = "TAPER"; it.font_size = 40
    if curved:
        it.set_curved(True)
    base = ink_pixels(render(it))
    it.taper = 70
    im = render(it)
    assert ink_pixels(im) > 50
    it.taper = -70
    assert ink_pixels(render(it)) > 50
    assert base > 50


def test_straight_taper_shares_baseline():
    it = TextItem(QRectF(0, 0, 320, 80)); it.text = "TAPER"; it.font_size = 40; it.taper = 90
    layout = it.glyph_layout()
    ys = {round(g["y"], 3) for g in layout}
    assert len(ys) == 1
    # glyphs sit on the baseline: bottom of each glyph path is at (or near) the baseline
    assert all(g["angle"] == 0 for g in layout)


# ------------------------------------------------------------------ curved geometry
def test_curved_toggle_creates_gentle_upward_arch_and_handles():
    it = TextItem(QRectF(0, 0, 300, 80)); it.text = "Arch"; it.font_size = 40
    assert "c1" not in it.handles()
    it.apply_dict({"curved": True})
    assert it.curved and it.curve_ready
    assert it.ctrl1.y() < it.curve_p1.y() and it.ctrl2.y() < it.curve_p2.y()
    hs = it.handles()
    assert {"c1", "c2", "tp1", "tp2"} <= set(hs)
    mid = it.curve_path().pointAtPercent(0.5)
    assert mid.y() < it.curve_p1.y() - 5


def test_curved_characters_follow_arch_upright():
    it = TextItem(QRectF(0, 0, 300, 80)); it.text = "ARCHED"; it.font_size = 40
    it.set_curved(True)
    lay = it.glyph_layout()
    ys = [g["y"] for g in lay]
    # middle characters are higher (smaller y) than the ends on an upward arch
    assert min(ys[2:4]) < ys[0] - 3 and min(ys[2:4]) < ys[-1] - 3
    # upright: left side tilts up to the right (positive Qt angle), right side tilts down
    def signed(a):
        return (a + 180.0) % 360.0 - 180.0
    # upright: letters tilt up toward the crest, then down after it
    assert signed(lay[0]["angle"]) * signed(lay[-1]["angle"]) < 0
    assert abs(signed(lay[0]["angle"])) > 1
    angs = [signed(g["angle"]) for g in lay]
    assert abs(angs[0]) < 60 and abs(angs[-1]) < 60


def test_curved_text_bounds_include_glyphs_and_handles():
    it = TextItem(QRectF(0, 0, 300, 80)); it.text = "Bounding"; it.font_size = 40
    it.set_curved(True)
    it.ctrl1 = QPointF(it.ctrl1.x(), -120)
    br = it.boundingRect()
    g, _ = it._glyph_paths()
    assert br.contains(g.boundingRect())
    assert br.contains(it.ctrl1)


def test_outline_preserved_on_curved_and_tapered():
    for props in ({"curved": True}, {"taper": 60}, {"curved": True, "taper": -60}):
        plain = TextItem(QRectF(0, 0, 300, 80)); plain.text = "Outline"; plain.font_size = 40
        plain.apply_dict(props)
        out = TextItem(QRectF(0, 0, 300, 80)); out.text = "Outline"; out.font_size = 40
        out.apply_dict(dict(props, outline_enabled=True, outline_color="#FF0000FF", outline_width=4))
        def blue(im):
            return sum(1 for x in range(im.width()) for y in range(im.height())
                       if QColor(im.pixel(x, y)).blue() > 180 and QColor(im.pixel(x, y)).red() < 80)
        assert blue(render(out)) > blue(render(plain)) + 20
        im = render(out)
        blue = sum(1 for x in range(im.width()) for y in range(im.height())
                   if QColor(im.pixel(x, y)).blue() > 180 and QColor(im.pixel(x, y)).red() < 80)
        assert blue > 20


def test_multiline_curved_text_renders():
    it = TextItem(QRectF(0, 0, 300, 120)); it.text = "First line\nSecond"; it.font_size = 30
    it.set_curved(True)
    lay = it.glyph_layout()
    assert {g["line"] for g in lay} == {0, 1}
    l0 = [g["y"] for g in lay if g["line"] == 0]
    l1 = [g["y"] for g in lay if g["line"] == 1]
    assert sum(l1) / len(l1) > sum(l0) / len(l0) + 10
    assert ink_pixels(render(it)) > 50


# ------------------------------------------------------------------ serialization / copy / flatten
def test_serialization_round_trip():
    it = TextItem(QRectF(0, 0, 300, 80)); it.text = "Round trip"; it.font_size = 36
    it.set_curved(True)
    it.ctrl1 = QPointF(50, -70); it.ctrl2 = QPointF(200, 40); it.taper = -45
    d = it.to_dict()
    clone = item_from_dict(d)
    assert clone.curved and clone.taper == -45
    assert clone.ctrl1 == it.ctrl1 and clone.ctrl2 == it.ctrl2
    assert clone.curve_p1 == it.curve_p1 and clone.curve_p2 == it.curve_p2
    assert render(clone) == render(it)


def test_copy_paste_and_flatten_keep_curve_and_taper(editor):
    ed = editor
    sc = ed.scene
    it = add_text(ed, "Copy me", curved=True, taper=50)
    c1 = QPointF(it.ctrl1)
    assert sc.copy_selected_items_to_clipboard()
    before = len(sc.annotation_items())
    sc.paste_from_clipboard(QPointF(500, 400))
    QApplication.processEvents()
    items = [i for i in sc.annotation_items() if isinstance(i, TextItem)]
    assert len(items) == before + 1
    pasted = [i for i in items if i is not it][0]
    assert pasted.curved and pasted.taper == 50 and pasted.ctrl1 == c1
    comp_before = sc.render_composite()
    assert sc.flatten(items)
    assert not [i for i in sc.annotation_items() if isinstance(i, TextItem)]
    assert sc.render_composite() == comp_before


# ------------------------------------------------------------------ UI: toolbar + floating box
def hover_controls(ed):
    hb = ed.view.hover_popup
    return hb.findChild(QPushButton, "text_curved_btn"), hb.findChild(QSpinBox, "text_taper_spin")


def test_toolbar_curved_and_taper_controls(editor):
    ed = editor
    it = add_text(ed)
    ed.view.hover_popup.show_for_item(it, force_rebuild=True)
    QApplication.processEvents()
    assert ed.text_curved_btn.text() == "Curved"
    assert ed.text_taper_spin.minimum() == -100 and ed.text_taper_spin.maximum() == 100
    assert ed.text_taper_spin.singleStep() == 10 and ed.text_taper_spin.suffix() == "%"
    ed.text_curved_btn.setChecked(True)
    QApplication.processEvents()
    assert it.curved and "c1" in it.handles()
    hb_curve, hb_taper = hover_controls(ed)
    assert hb_curve is not None and hb_taper is not None
    assert hb_curve.isChecked()
    ed.text_taper_spin.setValue(60)
    QApplication.processEvents()
    assert it.taper == 60
    assert hb_taper.value() == 60
    ed.scene.undo_stack.undo()
    QApplication.processEvents()
    assert it.taper == 0 and ed.text_taper_spin.value() == 0 and hb_taper.value() == 0
    ed.scene.undo_stack.undo()
    QApplication.processEvents()
    assert not it.curved and not ed.text_curved_btn.isChecked() and not hb_curve.isChecked()
    ed.scene.undo_stack.redo()
    QApplication.processEvents()
    assert it.curved and hb_curve.isChecked()


def test_floating_box_curved_and_taper_sync_to_toolbar(editor):
    ed = editor
    it = add_text(ed, "Float")
    ed.view.hover_popup.show_for_item(it, force_rebuild=True)
    QApplication.processEvents()
    hb_curve, hb_taper = hover_controls(ed)
    assert hb_curve is not None and hb_taper is not None
    assert hb_taper.minimum() == -100 and hb_taper.maximum() == 100 and hb_taper.singleStep() == 10
    hb_curve.setChecked(True)
    QApplication.processEvents()
    assert it.curved and ed.text_curved_btn.isChecked()
    hb_taper.setValue(-40)
    QApplication.processEvents()
    assert it.taper == -40 and ed.text_taper_spin.value() == -40
    ed.scene.undo_stack.undo()
    QApplication.processEvents()
    assert it.taper == 0 and hb_taper.value() == 0 and ed.text_taper_spin.value() == 0


def test_drag_curve_handle_changes_curve_with_undo_redo(editor):
    ed = editor
    sc = ed.scene
    it = add_text(ed, "Drag me", curved=True)
    ed.set_tool("select")
    sc.clearSelection(); it.setSelected(True)
    QApplication.processEvents()
    h = it.mapToScene(it.handles()["c1"])
    before_c1 = QPointF(it.ctrl1)
    before_img = render(it)
    target = h + QPointF(10, -60)
    drag(ed, h, target)
    assert it.ctrl1 != before_c1
    assert it.ctrl1.y() < before_c1.y() - 30
    assert render(it) != before_img
    moved = QPointF(it.ctrl1)
    sc.undo_stack.undo()
    QApplication.processEvents()
    assert it.ctrl1 == before_c1
    sc.undo_stack.redo()
    QApplication.processEvents()
    assert it.ctrl1 == moved


def test_drag_curve_endpoint_handle(editor):
    ed = editor
    sc = ed.scene
    it = add_text(ed, "Ends", curved=True)
    ed.set_tool("select")
    sc.clearSelection(); it.setSelected(True)
    QApplication.processEvents()
    h = it.mapToScene(it.handles()["tp2"])
    before = QPointF(it.curve_p2)
    drag(ed, h, h + QPointF(40, 30))
    assert it.curve_p2.x() > before.x() + 20
    sc.undo_stack.undo()
    assert it.curve_p2 == before


def test_double_click_inline_edit_on_curved_text(editor):
    ed = editor
    it = add_text(ed, "Edit me", curved=True, taper=30)
    c = it.mapToScene(it.rect.center())
    v = ed.view.viewport()
    QTest.mouseDClick(v, L, N, at(ed, c))
    QApplication.processEvents()
    inl = ed.view._inline_editor
    assert inl is not None
    inl.setText("Edited!")
    ed.view._finish_inline_edit(commit=True)
    QApplication.processEvents()
    assert it.text == "Edited!"
    assert it.curved and it.taper == 30
