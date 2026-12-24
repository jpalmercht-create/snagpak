"""Comprehensive test suite for all SnapTray v2 features."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from snaptray.qt import QEvent, QPointF, QRect, QRectF, Qt
from snaptray.qt import QColor, QImage, QKeyEvent, QKeySequence, QMouseEvent, QPainter
from snaptray.qt import QApplication

from conftest import make_image
from snaptray import config, effects
from snaptray.canvas import (CanvasScene, CanvasView, clipboard_image,
                             copy_image_to_clipboard)
from snaptray.editor import CanvasSizeDialog, export_image
from snaptray.items import (ARROW_CAPS, BLUR_MODES, LINE_STYLES, SHAPE_KINDS,
                            STEP_SHAPES, ArrowItem, BlurItem, HighlightItem,
                            ImageItem, StepItem, TextItem)
from snaptray.library import Library
from snaptray.main_window import MainWindow


def drag(qapp, view, a, b):
    vp = view.viewport()
    L, N = Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton
    mods = Qt.KeyboardModifier.NoModifier
    for typ, pt, btn, btns in ((QEvent.Type.MouseButtonPress, a, L, L),
                               (QEvent.Type.MouseMove, (a + b) / 2, N, L),
                               (QEvent.Type.MouseMove, b, N, L),
                               (QEvent.Type.MouseButtonRelease, b, L, N)):
        p = QPointF(pt)
        qapp.sendEvent(vp, QMouseEvent(typ, p, QPointF(vp.mapToGlobal(p.toPoint())), btn, btns, mods))
    qapp.processEvents()


# ------------------------------------------------------------------ 1. Transparency & clipboard
def test_transparent_canvas_expansion_and_clipboard_alpha(qapp, tmp_path):
    sc = CanvasScene(make_image(120, 80, "#2244aa"))
    # Default drag-handle expansion fills newly added area with alpha == 0
    h = sc.handles["br"]
    h.begin_drag(); h.drag_to(QPointF(180, 120)); h.finish()
    assert (sc.base_image.width(), sc.base_image.height()) == (180, 120)
    assert sc.base_image.pixelColor(160, 100).alpha() == 0
    assert sc.base_image.pixelColor(10, 10).alpha() == 255

    # CanvasSizeDialog defaults to Transparent
    dlg = CanvasSizeDialog(180, 120)
    assert dlg.fill.alpha() == 0
    assert dlg.fill_combo.currentText() == "Transparent"

    # Clipboard preserves alpha via both QImage and image/png MIME data
    comp = sc.render_composite()
    copy_image_to_clipboard(comp)
    mime = QApplication.clipboard().mimeData()
    assert mime.hasFormat("image/png")
    restored = clipboard_image()
    assert restored is not None
    assert restored.pixelColor(160, 100).alpha() == 0
    assert restored.pixelColor(10, 10).alpha() == 255

    # PNG export preserves alpha
    out_png = tmp_path / "alpha.png"
    assert export_image(comp, str(out_png))
    reloaded = QImage(str(out_png))
    assert reloaded.pixelColor(160, 100).alpha() == 0


# ------------------------------------------------------------------ 2. Hover-to-select & HoverEditPopup
def test_hover_popup_and_curved_arrow(qapp):
    sc = CanvasScene(make_image(400, 300))
    view = CanvasView(sc)
    view.resize(600, 450); view.show(); view.set_zoom(1.0); view.centerOn(200, 150)
    qapp.processEvents()

    # Drawing an arrow auto-switches back to Select
    sc.set_tool("arrow")
    drag(qapp, view, view.mapFromScene(QPointF(40, 60)), view.mapFromScene(QPointF(260, 160)))
    assert sc.tool == "arrow"
    arrows = [i for i in sc.annotation_items() if isinstance(i, ArrowItem)]
    assert len(arrows) == 1
    arr = arrows[0]
    assert arr.isSelected()

    # Show hover popup for arrow
    sc.on_item_hover_enter(arr)
    qapp.processEvents()
    assert view.hover_popup.isVisible()
    assert view.hover_popup.item_uid == arr.uid

    # Test curve + 2 draggable control points + cap styles + line styles + shadow
    sc.update_items([arr], "Curve", curved=True, start_cap="circle", end_cap="stealth",
                    line_style="dashed", shadow=True)
    assert arr.curved is True
    assert set(arr.handles().keys()) == {"p1", "p2", "c1", "c2"}
    arr.move_handle("c1", QPointF(80, -40))
    arr.move_handle("c2", QPointF(180, 140))
    assert arr.ctrl1 == QPointF(80, -40) and arr.ctrl2 == QPointF(180, 140)
    # Render composite to verify curved path + caps + shadow paint cleanly
    for cap in ARROW_CAPS:
        sc.update_items([arr], "Cap", start_cap=cap, end_cap=cap)
        assert not sc.render_composite().isNull()
    for ls in LINE_STYLES:
        sc.update_items([arr], "LS", line_style=ls)
        assert arr.line_style == ls
    view.close()


def test_shape_change_in_place_and_transparent_fill(qapp):
    sc = CanvasScene(make_image(300, 200))
    uid = sc.add_annotation("rect", 30, 40, rect=[0, 0, 100, 70], fill="#FF00AAFF", width=3.0, shadow=True)
    for new_kind in ("rounded_rect", "ellipse", "diamond", "triangle", "callout"):
        it = sc.item_by_uid(uid)
        assert sc.change_item_shape(it, new_kind)
        updated = sc.item_by_uid(uid)
        assert updated.kind == new_kind
        assert updated.pos() == QPointF(30, 40)
        assert updated.shadow is True
        assert not sc.render_composite().isNull()
    # Undo restores previous shape
    sc.undo_stack.undo()
    assert sc.item_by_uid(uid).kind == "triangle"


def test_step_shapes_and_inline_edit(qapp):
    sc = CanvasScene(make_image(300, 200))
    view = CanvasView(sc)
    view.resize(500, 400); view.show(); view.set_zoom(1.0)
    qapp.processEvents()
    uid = sc.add_annotation("step", 50, 50)
    st = sc.item_by_uid(uid)
    assert isinstance(st, StepItem) and st.text == "1"
    for shape in STEP_SHAPES:
        sc.update_items([st], "Shape", step_shape=shape, stroke="#FF000000", fill="#FF1E88E5",
                        width=3.0, font_size=22, font_family="DejaVu Sans", shadow=True)
        assert st.step_shape == shape
        assert not sc.render_composite().isNull()
    # Inline editing directly on the Step badge
    assert view.start_inline_edit(uid)
    assert view._inline_editor is not None
    view._inline_editor.setText("A1")
    view._finish_inline_edit(commit=True)
    assert sc.item_by_uid(uid).text == "A1"
    sc.undo_stack.undo()
    assert sc.item_by_uid(uid).text == "1"
    view.close()


def test_highlight_opacity_blur_styles_and_rich_text(qapp):
    sc = CanvasScene(make_image(300, 200))
    # Highlighter opacity
    huid = sc.add_annotation("highlight", 10, 10, rect=[0, 0, 80, 40], opacity=0.25)
    hit = sc.item_by_uid(huid)
    assert isinstance(hit, HighlightItem) and abs(hit.opacity_value - 0.25) < 1e-6
    comp_low = sc.render_composite()
    sc.update_items([hit], "Op", opacity=0.9)
    comp_high = sc.render_composite()
    assert comp_low.pixelColor(22, 20) != comp_high.pixelColor(22, 20)

    # Blur styles (gaussian, pixelate, box)
    buid = sc.add_annotation("blur", 100, 20, rect=[0, 0, 80, 60], mode="gaussian", strength=10)
    bit = sc.item_by_uid(buid)
    imgs = {}
    for m in BLUR_MODES:
        sc.update_items([bit], "Blur", mode=m, strength=12)
        _, imgs[m] = bit.processed_region()
        assert imgs[m] is not None
    assert imgs["gaussian"] != imgs["pixelate"]

    # Rich text: bold, italic, underline, outline, shadow
    tuid = sc.add_annotation("text", 20, 100, rect=[0, 0, 200, 60], text="Hello v2",
                             bold=True, italic=True, underline=True,
                             outline_enabled=True, outline_color="#FF000000", outline_width=2.0, shadow=True)
    tit = sc.item_by_uid(tuid)
    assert isinstance(tit, TextItem) and tit.bold and tit.italic and tit.underline and tit.outline_enabled
    d = tit.to_dict()
    assert d["bold"] and d["italic"] and d["underline"] and d["outline_enabled"] and d["shadow"]
    assert not sc.render_composite().isNull()

    # Hover popup builds cleanly for highlight, blur, text
    view = CanvasView(sc)
    view.resize(500, 400); view.show()
    for it in (hit, bit, tit):
        sc.on_item_hover_enter(it)
        qapp.processEvents()
        assert view.hover_popup.isVisible()
    view.close()


# ------------------------------------------------------------------ 3. Persistent Marquee + Copy/Paste
def test_persistent_selection_marquee_resize_and_copy_paste(qapp):
    sc = CanvasScene(make_image(300, 200, "#2266cc"))
    sc.add_annotation("rect", 40, 40, rect=[0, 0, 50, 50], fill="#FFFF0000", width=0.0)
    base_before = sc.base_image.copy()
    view = CanvasView(sc)
    view.resize(600, 450); view.show(); view.set_zoom(1.0); view.centerOn(150, 100)
    qapp.processEvents()

    # Drag on empty canvas creates persistent marquee
    sc.set_tool("select")
    drag(qapp, view, view.mapFromScene(QPointF(20, 20)), view.mapFromScene(QPointF(120, 110)))
    assert sc.marquee is not None
    r1 = sc.marquee.scene_rect().toRect()
    assert abs(r1.width() - 100) <= 3 and abs(r1.height() - 90) <= 3

    # Resize marquee via handle -> does NOT affect underlying image
    sc.marquee.rect = QRectF(20, 20, 140, 120)
    assert sc.base_image == base_before

    # Copy marquee -> includes base image + flattened annotation
    assert sc.copy_marquee_to_clipboard()
    cb = clipboard_image()
    assert cb is not None and cb.width() == 140 and cb.height() == 120
    # Red rectangle at scene (40..90, 40..90) is at (20..70, 20..70) in copied clip
    assert cb.pixelColor(45, 45) == QColor("#ff0000")

    # Paste -> adds movable ImageItem layer
    puid = sc.paste_from_clipboard(QPointF(150, 50))
    assert puid is not None
    pit = sc.item_by_uid(puid)
    assert isinstance(pit, ImageItem)
    assert sc.marquee is None

    # Escape clears marquee
    sc.set_marquee(QRectF(10, 10, 50, 50))
    sc.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))
    assert sc.marquee is None
    view.close()


# ------------------------------------------------------------------ 4. Fill tool (colored & transparent)
def test_flood_fill_colored_and_transparent(qapp):
    img = effects.new_image(120, 100, QColor(0, 0, 0, 0))   # transparent canvas
    p = QPainter(img)
    p.fillRect(0, 0, 60, 100, QColor("#3366cc"))           # left half blue, right half transparent
    p.end()
    sc = CanvasScene(img)
    # Fill transparent right half with green
    assert sc.flood_fill_at(90, 50, QColor("#00cc44"))
    assert sc.base_image.pixelColor(90, 50) == QColor("#00cc44")
    assert sc.base_image.pixelColor(10, 50) == QColor("#3366cc")
    # Fill blue left half with red
    assert sc.flood_fill_at(10, 50, QColor("#e53935"))
    assert sc.base_image.pixelColor(10, 50) == QColor("#e53935")
    assert sc.base_image.pixelColor(90, 50) == QColor("#00cc44")
    # Undo twice restores transparent right half
    sc.undo_stack.undo(); sc.undo_stack.undo()
    assert sc.base_image.pixelColor(90, 50).alpha() == 0


# ------------------------------------------------------------------ 5. Cut Out tool
def test_cut_out_horizontal_vertical_and_all_edge_styles(qapp):
    for edge in effects.CUTOUT_EDGES:
        sc = CanvasScene(make_image(200, 160, "#225599"))
        above = sc.add_annotation("rect", 10, 10, rect=[0, 0, 20, 20])
        below = sc.add_annotation("rect", 10, 120, rect=[0, 0, 20, 20])
        assert sc.apply_cut_out("horizontal", 40, 100, edge)
        assert (sc.base_image.width(), sc.base_image.height()) == (200, 100)
        assert sc.item_by_uid(above).pos().y() == 10
        assert sc.item_by_uid(below).pos().y() == 60
        sc.undo_stack.undo()
        assert sc.base_image.height() == 160
        assert sc.item_by_uid(below).pos().y() == 120

        # Vertical cut
        assert sc.apply_cut_out("vertical", 50, 110, edge)
        assert (sc.base_image.width(), sc.base_image.height()) == (140, 160)
        sc.undo_stack.undo()
        assert sc.base_image.width() == 200


# ------------------------------------------------------------------ 6. Expanded Effects (whole vs single item)
def test_expanded_effects_whole_image_and_single_item(qapp):
    sc = CanvasScene(make_image(120, 80, "#cc3344"))
    # Whole image effects when nothing selected
    sc.apply_effect("greyscale")
    c = sc.base_image.pixelColor(7, 10)
    assert abs(c.red() - c.green()) <= 1 and abs(c.green() - c.blue()) <= 1
    sc.undo_stack.undo()

    orig_c = sc.base_image.pixelColor(7, 10)
    sc.apply_effect("invert_colors")
    inv_c = sc.base_image.pixelColor(7, 10)
    assert abs(inv_c.red() - (255 - orig_c.red())) <= 1
    sc.undo_stack.undo()

    sc.apply_effect("sharpen")
    sc.undo_stack.undo()

    for preset in ("warm", "cool", "vivid", "vintage"):
        sc.apply_effect("color_filter", preset=preset)
        sc.undo_stack.undo()
    sc.apply_effect("color_filter", preset="tint", tint_color="#00ff00")
    sc.undo_stack.undo()
    sc.apply_effect("color_filter", preset="brightness_contrast", brightness=1.2, contrast=1.2)
    sc.undo_stack.undo()

    sc.apply_effect("rotate", angle=90)
    assert (sc.base_image.width(), sc.base_image.height()) == (80, 120)
    sc.undo_stack.undo()

    sc.apply_effect("opacity", opacity=0.5)
    assert 120 <= sc.base_image.pixelColor(7, 10).alpha() <= 135
    sc.undo_stack.undo()

    # Single selected item scope: base image MUST remain untouched!
    base_before = sc.base_image.copy()
    uid = sc.add_annotation("rect", 10, 10, rect=[0, 0, 50, 40], fill="#FFFF0000")
    it = sc.item_by_uid(uid)
    it.setSelected(True)
    sc.apply_effect("greyscale")
    sc.apply_effect("invert_colors")
    sc.apply_effect("opacity", opacity=0.5)
    assert sc.base_image == base_before
    assert len(it.item_effects) == 2
    assert abs(it.opacity_value - 0.5) < 1e-6
    assert not sc.render_composite().isNull()
    sc.undo_stack.undo()
    assert abs(it.opacity_value - 1.0) < 1e-6


# ------------------------------------------------------------------ 7. Disk Mirroring & Default Open Sidebar
def test_disk_mirroring_and_subfolder_queries(qapp, tmp_path):
    root = tmp_path / "SnapTray"
    lib = Library(root)
    f_year = lib.create_folder("2026")
    f_dec = lib.create_folder("December", parent_id=f_year)
    f_nov = lib.create_folder("November", parent_id=f_year)

    assert (root / "2026" / "December").is_dir()
    assert (root / "2026" / "November").is_dir()

    c1 = lib.add_capture(make_image(), title="Dec Shot", folder_id=f_dec)
    c2 = lib.add_capture(make_image(), title="Nov Shot", folder_id=f_nov)
    assert Path(lib.get(c1)["image_path"]).parent == root / "2026" / "December"
    assert Path(lib.get(c2)["image_path"]).parent == root / "2026" / "November"

    # Clicking parent folder "2026" shows all images in 2026 AND its subfolders!
    assert {r["id"] for r in lib.query(folder=f_year)} == {c1, c2}
    assert {r["id"] for r in lib.query(folder=f_dec)} == {c1}

    # Moving a capture moves the real file on disk
    lib.set_folder([c2], f_dec)
    assert Path(lib.get(c2)["image_path"]).parent == root / "2026" / "December"

    # Renaming a folder renames the directory on disk
    lib.rename_folder(f_dec, "Dec-Archive")
    assert (root / "2026" / "Dec-Archive").is_dir()
    assert not (root / "2026" / "December").exists()
    assert Path(lib.get(c1)["image_path"]).exists()

    # External image dropped on disk is discovered by sync_from_disk()
    ext_dir = root / "ExternalFolder"
    ext_dir.mkdir()
    make_image(150, 90).save(str(ext_dir / "dropped.png"), "PNG")
    assert lib.sync_from_disk() == 1
    assert any(r["title"] == "dropped" and r["folder"] == "ExternalFolder" for r in lib.query())
    lib.close()


def test_default_storage_dir_is_pictures_snaptray(monkeypatch):
    monkeypatch.delenv("SNAPTRAY_DATA_DIR", raising=False)
    assert config.default_storage_dir() == Path.home() / "Pictures" / "SnapTray"


def test_sidebar_default_open_and_print_screen_shortcut(qapp, data_dir):
    lib = Library()
    s = config.Settings()
    w = MainWindow(lib, s)
    w.show()
    qapp.processEvents()
    # Left Library sidebar is open by default on launch
    assert w.sidebar_panel.isVisible()
    assert w.sidebar_panel.tree.topLevelItemCount() == 3   # Dates, Folders, Tags
    # Print Screen is default capture shortcut
    assert w.act_region.shortcut() == QKeySequence("Print")
    cmds = config.gnome_print_screen_commands()
    assert any("Print" in c for c in cmds)
    w.close()
    lib.close()
