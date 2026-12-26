"""Tests for SnagPak v3.2 polish: hover/single-click vs double-click edit modes,
Size controls, dashed shape borders, text outline colour/thickness, and a dedicated
contextual options bar for every tool."""
from __future__ import annotations

import pytest
from squibild.qt import QPoint, QPointF, Qt
from squibild.qt import QColor, QImage
from squibild.qt import QTest
from squibild.qt import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFontComboBox,
                             QLabel, QPushButton, QSpinBox)

import squibild
from squibild.canvas import CanvasScene
from squibild.config import Settings
from squibild.editor import TOOL_SPECS, EditorWidget
from squibild.hover_box import ColorSwatchButton
from squibild.items import EllipseItem, RectItem, item_from_dict
from squibild.library import Library


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def img(w=600, h=420, color="#ffffff") -> QImage:
    im = QImage(w, h, QImage.Format.Format_ARGB32)
    im.fill(QColor(color))
    return im


@pytest.fixture
def editor(qapp, tmp_path):
    lib = Library(tmp_path)
    cid = lib.add_capture(img(), "v3.2")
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


def vp(ed, pt: QPointF) -> QPoint:
    return ed.view.mapFromScene(pt)


def click(ed, pt):
    QTest.mouseClick(ed.view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, vp(ed, pt))
    QApplication.processEvents()


def dblclick(ed, pt):
    QTest.mouseDClick(ed.view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, vp(ed, pt))
    QApplication.processEvents()


def labels(popup) -> list[str]:
    # deleteLater'd widgets from a previous rebuild are unparented immediately
    return [w.text() for w in popup.findChildren(QLabel) if w.parent() is not None and w.isVisibleTo(popup)]


def tips(popup) -> list[str]:
    out = []
    for cls in (ColorSwatchButton, QSpinBox, QDoubleSpinBox, QPushButton, QComboBox):
        out += [w.toolTip() for w in popup.findChildren(cls)]
    return out


def test_version_is_3_2_0():
    assert squibild.__version__ in ("3.2.0", "3.3.0", "3.4.0", "3.4.1", "3.4.2", "3.4.4", "3.4.5", "3.4.6", "3.4.7", "3.4.8", "4.0.0", "5.0.0", "5.0.1", "5.0.2", "5.0.3", "5.0.4", "5.0.5", "5.0.6")


# ===================================================== 1. single vs double click, two edit modes
@pytest.mark.parametrize("kind", ["step", "callout"])
def test_single_click_selects_shape_mode_double_click_text_mode(editor, kind):
    ed = editor
    sc = ed.scene
    if kind == "step":
        uid = sc.add_annotation("step", 150, 150)
    else:
        uid = sc.add_annotation("callout", 120, 120, rect=[0, 0, 200, 100])
    it = sc.item_by_uid(uid)
    center = it.mapToScene(it.rect.center())
    popup = ed.view.hover_popup

    for tool in ("select", kind, "arrow"):
        ed.set_tool(tool)
        before = len(sc.annotation_items())
        click(ed, center)
        assert len(sc.annotation_items()) == before, f"{tool}: single-click must not stamp a new item"
        assert it.isSelected()
        assert ed.view._inline_editor is None, f"{tool}: single-click must not start text editing"
        sc.on_item_hover_enter(it)
        QApplication.processEvents()
        assert popup.isVisible() and popup.mode == "shape"
        labs = labels(popup)
        assert "Size" in labs
        assert "Font" not in labs
        assert not popup.findChildren(QFontComboBox)
        assert "Step font / text color" not in tips(popup) and "Callout text color" not in tips(popup)
        if kind == "step":
            assert any(t.startswith("Step badge size") for t in tips(popup))
        else:
            assert "W" in labs and "H" in labs

    # Double-click -> inline text edit + Text Edit mode with font controls only
    ed.set_tool("select")
    dblclick(ed, center)
    assert ed.view._inline_editor is not None and ed.view._inline_uid == uid
    assert popup.isVisible() and popup.mode == "text"
    labs = labels(popup)
    assert "Font" in labs and "Size" in labs and "Color" in labs
    assert any(b.text() == "B" for b in popup.findChildren(QPushButton))
    assert "Fill" not in labs and "Border" not in labs and "Shadow" not in labs
    assert "W" not in labs
    ed.view._inline_editor.setText("Z")
    # font change from the text-mode box keeps inline editor + typed text
    popup._update("Font", font_size=26, text_color="#FF00AA00")
    assert ed.view._inline_editor is not None and ed.view._inline_editor.text() == "Z"
    assert it.font_size == 26 and it.text_color.name().lower() == "#00aa00"
    ed.view._finish_inline_edit(commit=True)
    assert it.text == "Z"
    # after finishing, edit box returns to Shape mode
    assert popup.mode == "shape"
    if popup.isVisible():
        assert "Font" not in labels(popup)


def test_step_size_spinbox_and_drag_resize(editor):
    ed = editor
    sc = ed.scene
    uid = sc.add_annotation("step", 200, 200)
    step = sc.item_by_uid(uid)
    step.setSelected(True)
    assert "br" in step.handles() and "r" in step.handles()   # drag handles available
    popup = ed.view.hover_popup
    popup.show_for_item(step)
    sz = [w for w in popup.findChildren(QSpinBox) if w.toolTip().startswith("Step badge size")][0]
    c0 = step.rect.center()
    sz.setValue(80)
    assert step.rect.width() == 80 and step.rect.height() == 80
    assert step.rect.center() == c0
    sc.undo_stack.undo()
    assert step.rect.width() != 80
    # click-and-drag corner handle
    step = sc.item_by_uid(uid)
    step.setSelected(True)
    br = step.mapToScene(step.handles()["br"])
    start_w = step.rect.width()
    QTest.mousePress(ed.view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, vp(ed, br))
    QTest.mouseMove(ed.view.viewport(), vp(ed, br + QPointF(30, 30)))
    QTest.mouseRelease(ed.view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, vp(ed, br + QPointF(30, 30)))
    QApplication.processEvents()
    assert step.rect.width() > start_w + 15
    assert abs(step.rect.width() - step.rect.height()) < 0.01


def test_callout_wh_spinboxes_resize(editor):
    ed = editor
    sc = ed.scene
    uid = sc.add_annotation("callout", 100, 100, rect=[0, 0, 200, 100])
    co = sc.item_by_uid(uid)
    popup = ed.view.hover_popup
    popup.show_for_item(co)
    spins = popup.findChildren(QSpinBox)
    wsb = [w for w in spins if w.toolTip().startswith("Callout width")][0]
    hsb = [w for w in spins if w.toolTip().startswith("Callout height")][0]
    wsb.setValue(300)
    hsb.setValue(140)
    assert co.rect.width() == 300 and co.rect.height() == 140
    sc.undo_stack.undo()
    assert co.rect.height() == 100
    # sticky size for next callout
    co = sc.item_by_uid(uid)
    sc.update_items([co], "Callout Size", rect=[0, 0, 260, 120])
    nxt = sc.item_by_uid(sc.add_annotation("callout", 300, 250))
    assert nxt.rect.width() == 260 and nxt.rect.height() == 120


# ===================================================== 2. dashed / dotted shape borders
@pytest.mark.parametrize("kind", ["rect", "rounded_rect", "ellipse", "diamond", "triangle"])
@pytest.mark.parametrize("style", ["dashed", "dotted"])
def test_shape_border_styles_render_serialize_undo_sticky(qapp, kind, style):
    sc = CanvasScene(img(300, 200))
    uid = sc.add_annotation(kind, 40, 40, rect=[0, 0, 200, 100])
    it = sc.item_by_uid(uid)
    sc.update_items([it], "Style", stroke="#FF000000", fill="#00000000", width=6.0)
    solid = sc.render_composite()
    sc.update_items([it], "Border Style", line_style=style)
    styled = sc.render_composite()
    assert styled != solid
    # dashed/dotted leave gaps along the top edge that solid fills
    def dark(im):
        return sum(1 for x in range(30, 250, 1) for y in range(30, 150, 1)
                   if im.pixelColor(x, y).lightness() < 128)
    assert dark(styled) < dark(solid) * 0.9
    rt = item_from_dict(it.to_dict())
    assert rt.line_style == style
    # sticky default for next shape
    assert sc.defaults["shape_line_style"] == style
    nxt = sc.item_by_uid(sc.add_annotation("rect", 10, 150, rect=[0, 0, 50, 30]))
    assert nxt.line_style == style
    sc.undo_stack.undo()   # add next
    sc.undo_stack.undo()   # style
    assert it.line_style == "solid"


def test_border_style_in_hover_box_and_context_bars(editor):
    ed = editor
    sc = ed.scene
    r = sc.item_by_uid(sc.add_annotation("rect", 50, 50, rect=[0, 0, 120, 80]))
    ed.view.hover_popup.show_for_item(r)
    combos = [c for c in ed.view.hover_popup.findChildren(QComboBox)
              if [c.itemText(i) for i in range(c.count())] == ["Solid", "Dashed", "Dotted"]]
    assert len(combos) == 1
    combos[0].setCurrentIndex(combos[0].findData("dashed"))
    assert r.line_style == "dashed"
    ed.set_tool("rect")
    assert ed.context_stack.currentWidget() is ed._ctx_pages["rect"]
    ed.shape_border_style.setCurrentIndex(ed.shape_border_style.findData("dotted"))
    assert sc.defaults["shape_line_style"] == "dotted"
    ed.set_tool("ellipse")
    assert ed.context_stack.currentWidget() is ed._ctx_pages["ellipse"]
    ed.ellipse_border_style.setCurrentIndex(ed.ellipse_border_style.findData("dashed"))
    assert sc.defaults["shape_line_style"] == "dashed"
    e = sc.item_by_uid(sc.add_annotation("ellipse", 250, 200, rect=[0, 0, 100, 60]))
    assert isinstance(e, EllipseItem) and e.line_style == "dashed"


# ===================================================== 3. text outline colour & thickness
def test_text_outline_color_and_thickness_controls(editor):
    ed = editor
    sc = ed.scene
    uid = sc.add_annotation("text", 80, 80, text="Outline")
    t = sc.item_by_uid(uid)
    ed.set_tool("text")
    assert ed.context_stack.currentWidget() is ed._ctx_pages["text"]
    ed.text_outline_cb.setChecked(True)
    ed.text_outline_btn.color_changed.emit(QColor("#FF1E88E5"))
    ed.text_outline_width_spin.setValue(7)
    assert sc.defaults["text_outline_color"].lower() == "#ff1e88e5"
    assert sc.defaults["text_outline_width"] == 7
    # F9: new Text items always start with default style (do not retain last style);
    # outline controls still apply to selected Text items.
    t.setSelected(True)
    ed.text_outline_cb.setChecked(False)
    ed.text_outline_cb.setChecked(True)
    ed.text_outline_btn.color_changed.emit(QColor("#FF1E88E5"))
    ed.text_outline_width_spin.setValue(7)
    assert t.outline_enabled and t.outline_color.name().lower() == "#1e88e5" and t.outline_width == 7
    nxt = sc.item_by_uid(sc.add_annotation("text", 80, 200, text="Next"))
    assert nxt.outline_enabled is False

    # hover box has outline colour + thickness
    ed.set_tool("select")
    t.setSelected(True)
    ed.view.hover_popup.show_for_item(t)
    hb = ed.view.hover_popup
    assert any(b.toolTip() == "Outline color" for b in hb.findChildren(ColorSwatchButton))
    assert any(w.toolTip() == "Outline width" for w in hb.findChildren(QDoubleSpinBox))
    # live during simultaneous inline editing
    assert ed.view.start_inline_edit(uid)
    ed.view._inline_editor.setText("Outline!")
    hb._update("Outline Color", outline_color="#FFD81B60")
    hb._update("Outline Width", outline_width=10.0)
    assert ed.view._inline_editor is not None and ed.view._inline_editor.text() == "Outline!"
    assert hb.isVisible()
    ed.view._finish_inline_edit(commit=True)
    assert t.text == "Outline!" and t.outline_color.name().lower() == "#d81b60" and t.outline_width == 10
    rt = item_from_dict(t.to_dict())
    assert rt.outline_width == 10 and rt.outline_color.name().lower() == "#d81b60"
    sc.undo_stack.undo()   # text commit "Outline!"
    sc.undo_stack.undo()   # outline width 10
    assert t.outline_width == 7


# ===================================================== 4. contextual bar per tool
EXPECTED = {
    "select": ["Flatten Selected", "Flatten All", "Delete Selected"],
    "draw": ["Float Draw (Editable)", "Flat Draw (Paint)", "Thickness", "Texture", "Shadow"],
    "erase": ["Circle", "Square", "Thickness", "Transparent", "Color"],
    "arrow": ["Color", "Thickness", "Line", "Start Cap", "End Cap", "Curved", "Shadow"],
    "line": ["Color", "Thickness", "Line Style", "Shadow"],
    "rect": ["Shape", "Kind", "Border Color", "Fill", "Transparent", "Thickness", "Border Style", "Shadow"],
    "ellipse": ["Ellipse", "Border Color", "Fill", "Transparent", "Thickness", "Border Style", "Shadow"],
    "callout": ["Callout", "Style", "Border", "Fill", "Transparent", "Thickness", "Shadow", "Size W", "H", "Font"],
    "text": ["Text", "Color", "B", "I", "U", "Outline", "Outline Color", "Outline Thickness", "Text Shadow"],
    "highlight": ["Highlight", "Color", "Opacity"],
    "blur": ["Blur", "Style", "Amount"],
    "step": ["Step", "Shape", "Size", "Fill", "Border", "Shadow", "Font"],
    "fill": ["Flood Fill Color:"],
    "cutout": ["Cut Out Direction:", "Horizontal", "Vertical", "Edge Style:"],
    "crop": ["Apply Crop", "Cancel"],
    "insert": ["Insert", "Browse Library...", "Import Image..."],
}


@pytest.mark.parametrize("tool", [k for k, _l, _s in TOOL_SPECS])
def test_every_tool_has_dedicated_context_page(editor, tool):
    ed = editor
    ed.set_tool(tool)
    page = ed._ctx_pages[tool]
    assert ed.context_stack.currentWidget() is page
    texts = set()
    for cls in (QLabel, QPushButton, QCheckBox):
        for w in page.findChildren(cls):
            texts.add(w.text().replace("<b>", "").replace("</b>", ""))
    for want in EXPECTED[tool]:
        assert want in texts, f"{tool}: missing {want!r} in {sorted(texts)}"


def test_props_row_has_no_redundant_stroke_fill_width_blur(editor):
    texts = [w.text() for w in editor.props.findChildren(QLabel)]
    for bad in ("Stroke", "Fill", "Width", "Blur"):
        assert bad not in texts


def test_context_bar_updates_selected_arrow_and_defaults(editor):
    ed = editor
    sc = ed.scene
    a = sc.item_by_uid(sc.add_annotation("arrow", 50, 50, p2=(150, 90)))
    ed.set_tool("select")
    a.setSelected(True)
    ed.context_stack.setCurrentWidget(ed._ctx_pages["arrow"])
    ed.arrow_line_combo.setCurrentIndex(ed.arrow_line_combo.findData("dashed"))
    ed.arrow_end_combo.setCurrentIndex(ed.arrow_end_combo.findData("stealth"))
    ed.arrow_width_spin.setValue(9)
    ed.arrow_curved_btn.setChecked(True)
    assert a.line_style == "dashed" and a.end_cap == "stealth" and a.pen_width == 9 and a.curved
    assert sc.defaults["arrow_line_style"] == "dashed" and sc.defaults["arrow_end_cap"] == "stealth"
    nxt = sc.item_by_uid(sc.add_annotation("arrow", 50, 200, p2=(150, 240)))
    assert nxt.line_style == "dashed" and nxt.end_cap == "stealth" and nxt.pen_width == 9


def test_context_bar_step_and_shape_defaults(editor):
    ed = editor
    sc = ed.scene
    ed.set_tool("step")
    ed.step_shape_combo.setCurrentIndex(ed.step_shape_combo.findData("hexagon"))
    ed.step_size_spin.setValue(64)
    ed.step_fill_btn.color_changed.emit(QColor("#FF1E88E5"))
    st = sc.item_by_uid(sc.add_annotation("step", 300, 300))
    assert st.step_shape == "hexagon" and st.rect.width() == 64 and st.fill.name().lower() == "#1e88e5"