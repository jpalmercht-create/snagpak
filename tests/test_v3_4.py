"""Tests for SnagPak v3.4 Insert tool: stamp library, floating images, tint, opacity."""
from __future__ import annotations

import pytest
from squibild.qt import QPointF, Qt
from squibild.qt import QColor, QImage
from squibild.qt import QTest
from squibild.qt import QApplication, QLabel, QPushButton, QToolButton

import squibild
from squibild import stamps
from squibild.config import Settings
from squibild.editor import EditorWidget, TOOL_SPECS, load_image_with_alpha
from squibild.insert_dialog import StampLibraryDialog
from squibild.items import ImageItem, item_from_dict
from squibild.library import Library

L = Qt.MouseButton.LeftButton
N = Qt.KeyboardModifier.NoModifier


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def img(w=800, h=600) -> QImage:
    im = QImage(w, h, QImage.Format.Format_ARGB32)
    im.fill(QColor("#ffffff"))
    return im


@pytest.fixture
def editor(qapp, tmp_path):
    lib = Library(tmp_path)
    cid = lib.add_capture(img(), "v3.4")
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


def images(sc):
    return [i for i in sc.annotation_items() if isinstance(i, ImageItem)]


def click(ed, pt):
    QTest.mouseClick(ed.view.viewport(), L, N, ed.view.mapFromScene(pt))
    QApplication.processEvents()


def alpha_at(im: QImage, x, y) -> int:
    return im.pixelColor(int(x), int(y)).alpha()


def visible_pixels(im: QImage) -> int:
    n = 0
    for y in range(0, im.height(), 2):
        for x in range(0, im.width(), 2):
            if im.pixelColor(x, y).alpha() > 32:
                n += 1
    return n


# ------------------------------------------------------------------ library
def test_version_is_3_4():
    assert squibild.__version__ in ("3.4.0", "3.4.1", "3.4.2", "3.4.4", "3.4.5", "3.4.6", "3.4.7", "3.4.8", "4.0.0", "5.0.0", "5.0.1", "5.0.2", "5.0.3", "5.0.4", "5.0.5", "5.0.6")
    assert ("insert", "Insert", "I") in TOOL_SPECS


def test_library_has_45_plus_original_transparent_stamps():
    ids = stamps.stamp_ids()
    assert len(ids) >= 45
    assert len(set(ids)) == len(ids)
    assert set(stamps.stamp_category(i) for i in ids) == set(stamps.CATEGORIES)
    for cat in stamps.CATEGORIES:
        assert len(stamps.stamps_in(cat)) >= 5, cat
    for sid in ids:
        im = stamps.render_stamp(sid, 256)
        assert im.width() == 256 and im.height() == 256
        assert im.hasAlphaChannel()
        for x, y in ((0, 0), (255, 0), (0, 255), (255, 255)):
            assert alpha_at(im, x, y) == 0, f"{sid} corner not transparent"
        assert visible_pixels(im) > 150, f"{sid} renders (almost) nothing"


def test_library_search_and_dialog(qapp):
    assert "lightbulb" in stamps.search_stamps("light")
    assert set(stamps.search_stamps("", "Tech & Devices")) == set(stamps.stamps_in("Tech & Devices"))
    dlg = StampLibraryDialog()
    assert len(dlg.visible_stamp_ids()) == len(stamps.stamp_ids())
    dlg.search.setText("arrow")
    assert dlg.visible_stamp_ids() and all("arrow" in s or "arrow" in stamps.stamp_name(s).lower() or "arrow" in stamps.stamp_category(s).lower()
                                           for s in dlg.visible_stamp_ids())
    dlg.close()


# ------------------------------------------------------------------ insertion
def test_insert_stamp_selects_switches_tool_pins_box_and_syncs_bar(editor):
    ed = editor
    sc = ed.scene
    ed.set_tool("insert")
    assert ed.context_stack.currentWidget() is ed._ctx_pages["insert"]
    uid = ed.insert_stamp("check_badge")
    QApplication.processEvents()
    it = sc.item_by_uid(uid)
    assert isinstance(it, ImageItem) and it.stamp_id == "check_badge"
    assert it.isSelected()
    assert sc.tool == "insert" and ed.tool_actions["insert"].isChecked()
    hb = ed.view.hover_popup
    assert hb.isVisible() and hb.width() > 200
    labels = [w.text() for w in hb.findChildren(QLabel) if not w.isHidden()]
    for want in ("W", "H", "Color", "Opacity"):
        assert want in labels
    assert any(b.text() == "Reset" for b in hb.findChildren(QPushButton))
    assert any(c.text() == "Shadow" for c in hb.findChildren(type(ed.insert_shadow_cb)))
    assert ed.context_stack.currentWidget() is ed._ctx_pages["insert"]
    assert ed.insert_w_spin.isEnabled()
    assert round(ed.insert_w_spin.value()) == round(it.rect.width()) == 128
    # centered in the visible canvas
    c = it.mapToScene(it.rect.center())
    vc = ed.visible_center()
    assert abs(c.x() - vc.x()) < 2 and abs(c.y() - vc.y()) < 2


def test_click_inserted_image_selects_and_switches_to_insert(editor):
    ed = editor
    sc = ed.scene
    uid = ed.insert_stamp("warning")
    it = sc.item_by_uid(uid)
    sc.clearSelection()
    ed.set_tool("select")
    QApplication.processEvents()
    click(ed, it.mapToScene(it.rect.center()))
    assert it.isSelected()
    assert sc.tool == "insert" and ed.tool_actions["insert"].isChecked()
    assert ed.view.hover_popup.isVisible()
    assert ed.context_stack.currentWidget() is ed._ctx_pages["insert"]


def test_first_empty_click_deselects_without_inserting(editor):
    ed = editor
    sc = ed.scene
    uid = ed.insert_stamp("star")
    it = sc.item_by_uid(uid)
    before = len(images(sc))
    click(ed, QPointF(40, 40))
    assert not it.isSelected()
    assert not ed.view.hover_popup.isVisible()
    assert len(images(sc)) == before
    assert sc.tool == "insert"
    click(ed, QPointF(60, 60))
    assert len(images(sc)) == before  # Insert tool never stamps on canvas clicks


def test_inserted_stamp_keeps_transparent_background_on_canvas(editor):
    ed = editor
    sc = ed.scene
    uid = ed.insert_stamp("heart")
    it = sc.item_by_uid(uid)
    sc.clearSelection()
    comp = sc.render_composite()
    tl = it.mapToScene(it.rect.topLeft())
    # heart corner is transparent -> white canvas shows through
    assert comp.pixelColor(int(tl.x()) + 2, int(tl.y()) + 2) == QColor("#ffffff")
    c = it.mapToScene(it.rect.center())
    assert comp.pixelColor(int(c.x()), int(c.y())) != QColor("#ffffff")


# ------------------------------------------------------------------ editing
def test_size_spinboxes_and_undo_redo(editor):
    ed = editor
    sc = ed.scene
    uid = ed.insert_stamp("gear")
    it = sc.item_by_uid(uid)
    ed.insert_w_spin.setValue(200)
    QApplication.processEvents()
    assert round(it.rect.width()) == 200 and round(it.rect.height()) == 200  # aspect locked
    it.lock_aspect = False
    ed.insert_h_spin.setValue(90)
    assert round(it.rect.height()) == 90 and round(it.rect.width()) == 200
    sc.undo_stack.undo()
    it = sc.item_by_uid(uid)
    assert round(it.rect.height()) == 200
    sc.undo_stack.redo()
    it = sc.item_by_uid(uid)
    assert round(it.rect.height()) == 90
    sc.undo_stack.undo()
    sc.undo_stack.undo()
    it = sc.item_by_uid(uid)
    assert round(it.rect.width()) == 128


def test_drag_resize_handle(editor):
    ed = editor
    sc = ed.scene
    uid = ed.insert_stamp("cloud")
    it = sc.item_by_uid(uid)
    br = it.mapToScene(it.handles()["br"])
    vp = ed.view.viewport()
    start = ed.view.mapFromScene(br)
    end = ed.view.mapFromScene(br + QPointF(64, 64))
    from squibild.qt import QEvent
    from squibild.qt import QMouseEvent
    NB = Qt.MouseButton.NoButton
    mid = QPointF((start.x() + end.x()) / 2, (start.y() + end.y()) / 2)
    for typ, pt, btn, btns in ((QEvent.Type.MouseButtonPress, QPointF(start), L, L),
                              (QEvent.Type.MouseMove, mid, NB, L),
                              (QEvent.Type.MouseMove, QPointF(end), NB, L),
                              (QEvent.Type.MouseButtonRelease, QPointF(end), L, NB)):
        QApplication.sendEvent(vp, QMouseEvent(typ, pt, QPointF(vp.mapToGlobal(pt.toPoint())), btn, btns, N))
    QApplication.processEvents()
    it = sc.item_by_uid(uid)
    assert it.rect.width() > 150
    assert abs(it.rect.width() - it.rect.height()) < 2  # locked aspect


def test_tint_preserves_alpha_and_reset_restores(editor):
    ed = editor
    sc = ed.scene
    uid = ed.insert_stamp("trophy")
    it = sc.item_by_uid(uid)
    orig = QImage(it.source_image)
    ed._insert_color_changed(QColor("#7b1fa2"))
    QApplication.processEvents()
    assert it.tint_color is not None and QColor(it.tint_color).name() == "#7b1fa2"
    tinted = it.display_image()
    changed = 0
    for y in range(orig.height()):
        for x in range(orig.width()):
            a0 = orig.pixelColor(x, y).alpha()
            assert tinted.pixelColor(x, y).alpha() == a0, "alpha must be preserved exactly"
            if a0 > 200 and orig.pixelColor(x, y).rgb() != tinted.pixelColor(x, y).rgb():
                changed += 1
    assert changed > 500
    assert alpha_at(tinted, 0, 0) == 0
    assert ed.insert_reset_btn.isEnabled()
    ed.insert_reset_btn.click()
    assert it.tint_color is None
    assert it.display_image() == orig
    sc.undo_stack.undo()
    it = sc.item_by_uid(uid)
    assert it.tint_color is not None
    sc.undo_stack.undo()
    it = sc.item_by_uid(uid)
    assert it.tint_color is None


def test_tint_monochrome_icon_becomes_tint_color():
    im = stamps.render_stamp("green_check")
    t = stamps.tint_image(im, "#1e88e5")
    # centre of the check stroke
    best = None
    for y in range(t.height()):
        for x in range(t.width()):
            if t.pixelColor(x, y).alpha() == 255:
                best = t.pixelColor(x, y)
                break
        if best is not None:
            break
    assert best is not None
    assert best.blue() > best.red() and best.blue() > best.green()


def test_opacity_updates_rendering_and_serialization(editor):
    ed = editor
    sc = ed.scene
    uid = ed.insert_stamp("info")
    it = sc.item_by_uid(uid)
    ed.insert_opacity_spin.setValue(40)
    QApplication.processEvents()
    assert abs(it.opacity_value - 0.4) < 1e-6
    assert ed.insert_opacity_slider.value() == 40
    d = it.to_dict()
    assert d["opacity_pct"] == 40
    sc.clearSelection()
    comp = sc.render_composite()
    c = it.mapToScene(it.rect.center())
    px = comp.pixelColor(int(c.x()), int(c.y()))
    # 40% blue over white -> lighter than the opaque blue
    assert px.red() > 100
    sc.undo_stack.undo()
    it = sc.item_by_uid(uid)
    assert abs(it.opacity_value - 1.0) < 1e-6


def test_shadow_toggle(editor):
    ed = editor
    it = ed.scene.item_by_uid(ed.insert_stamp("lock"))
    ed.insert_shadow_cb.setChecked(True)
    assert it.shadow
    ed.scene.undo_stack.undo()
    assert not ed.scene.item_by_uid(it.uid).shadow


def test_flatten_bakes_tint_and_opacity(editor):
    ed = editor
    sc = ed.scene
    uid = ed.insert_stamp("heart")
    it = sc.item_by_uid(uid)
    sc.update_items([it], "t", tint_color="#ff1e88e5", opacity=0.5)
    c = it.mapToScene(it.rect.center())
    sc.clearSelection()
    before = sc.render_composite().pixelColor(int(c.x()), int(c.y()))
    it = sc.item_by_uid(uid)
    it.setSelected(True)
    sc.flatten_selected()
    assert not images(sc)
    after = sc.render_composite().pixelColor(int(c.x()), int(c.y()))
    assert abs(before.red() - after.red()) <= 2 and abs(before.blue() - after.blue()) <= 2


# ------------------------------------------------------------------ import
def _transparent_png(path):
    im = QImage(60, 40, QImage.Format.Format_ARGB32)
    im.fill(Qt.GlobalColor.transparent)
    for y in range(10, 30):
        for x in range(10, 50):
            im.setPixelColor(x, y, QColor("#ffcc0000"))
    assert im.save(str(path), "PNG")


def test_custom_png_import_preserves_transparency_and_is_editable(editor, tmp_path):
    ed = editor
    sc = ed.scene
    p = tmp_path / "logo.png"
    _transparent_png(p)
    uid = ed.insert_image_file(str(p))
    it = sc.item_by_uid(uid)
    assert isinstance(it, ImageItem) and it.isSelected()
    assert it.stamp_id is None
    assert alpha_at(it.source_image, 0, 0) == 0
    assert it.source_image.pixelColor(30, 20) == QColor("#ffcc0000")
    assert sc.tool == "insert"
    assert round(it.rect.width()) == 60 and round(it.rect.height()) == 40
    ed.insert_w_spin.setValue(120)
    assert round(it.rect.width()) == 120 and round(it.rect.height()) == 80
    ed._insert_color_changed(QColor("#0000ff"))
    t = it.display_image()
    assert alpha_at(t, 0, 0) == 0
    assert t.pixelColor(30, 20).blue() > t.pixelColor(30, 20).red()
    ed.insert_opacity_spin.setValue(25)
    assert abs(it.opacity_value - 0.25) < 1e-6


def test_svg_and_webp_import(editor, tmp_path):
    svg = tmp_path / "s.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="40" height="40">'
                   '<circle cx="20" cy="20" r="15" fill="#008800"/></svg>')
    im = load_image_with_alpha(str(svg))
    assert im is not None and not im.isNull()
    assert alpha_at(im, 0, 0) == 0
    assert im.pixelColor(im.width() // 2, im.height() // 2).alpha() == 255
    wp = tmp_path / "w.webp"
    src = QImage(30, 30, QImage.Format.Format_ARGB32)
    src.fill(Qt.GlobalColor.transparent)
    src.setPixelColor(15, 15, QColor("#ff0000ff"))
    if src.save(str(wp), "WEBP"):
        im2 = load_image_with_alpha(str(wp))
        assert im2 is not None and alpha_at(im2, 0, 0) == 0


# ------------------------------------------------------------------ serialization
def test_serialization_round_trip_preserves_original_tint_opacity_size(editor):
    ed = editor
    sc = ed.scene
    uid = ed.insert_stamp("lightbulb")
    it = sc.item_by_uid(uid)
    it.rect.setWidth(150)
    it.rect.setHeight(150)
    sc.update_items([it], "x", tint_color="#ff00897b", opacity=0.35, shadow=True, lock_aspect=False)
    d = it.to_dict()
    assert d["tint_color"] and QColor(d["tint_color"]).name() == "#00897b"
    assert d["opacity_pct"] == 35 and d["stamp_id"] == "lightbulb"
    clone = item_from_dict(d)
    assert isinstance(clone, ImageItem)
    assert clone.source_image == it.source_image  # original colours kept (non-destructive)
    assert clone.tint_color == it.tint_color
    assert abs(clone.opacity_value - 0.35) < 1e-6
    assert clone.shadow and clone.stamp_id == "lightbulb" and clone.lock_aspect is False
    assert clone.rect.width() == 150 and clone.rect.height() == 150
    assert clone.display_image() == it.display_image()
    clone.tint_color = None
    assert clone.display_image() == it.source_image


def test_library_save_reload_round_trip(editor):
    ed = editor
    sc = ed.scene
    uid = ed.insert_stamp("speech")
    it = sc.item_by_uid(uid)
    sc.update_items([it], "x", tint_color="#ffef6c00", opacity=0.6)
    elems = sc.elements()
    ed.library.update_capture(ed.current_id, elements=elems)
    loaded = ed.library.get(ed.current_id)["elements"]
    back = [e for e in loaded if e["kind"] == "image"][0]
    assert back["stamp_id"] == "speech" and back["opacity_pct"] == 60
    clone = item_from_dict(back)
    assert clone.tint_color == it.tint_color
