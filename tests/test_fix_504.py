"""Regression tests for Squibild 5.0.4 (items G1-G8)."""
from __future__ import annotations

import time
import pytest

from squibild.qt import QColor, QImage, QLabel, QMenu, QPainter, QPointF, QRectF, Qt
from squibild.canvas import CanvasScene, CanvasView, WysiwygTextEditor
from squibild.config import DEFAULT_TOOL_HOTKEYS, Settings
from squibild.editor import EditorWidget, EnhanceDialog, TOOL_SPECS
from squibild.items import ImageItem, RectItem, TextItem
from squibild.library import Library


def _make_img(w=400, h=300, color="#ffffff") -> QImage:
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor(color))
    return img


def _make_editor(tmp_path, monkeypatch, w=600, h=400, color="#ffffff"):
    monkeypatch.setenv("SQUIBILD_DATA_DIR", str(tmp_path))
    lib = Library(tmp_path / "lib")
    cid = lib.add_capture(_make_img(w, h, color))
    ed = EditorWidget(lib, Settings())
    ed.resize(1100, 760)
    ed.open_capture(cid)
    return ed


# ------------------------------------------------------------------ G1
def test_g1_crop_tool_removed_and_marquee_crop_to_selection(qapp, tmp_path, monkeypatch):
    ed = _make_editor(tmp_path, monkeypatch, 400, 300)
    try:
        assert all(k != "crop" for k, _l, _s in TOOL_SPECS)
        assert "crop" not in ed.tool_actions
        assert "crop" not in ed._ctx_pages
        assert "crop" not in DEFAULT_TOOL_HOTKEYS
        assert not ed.handle_single_key_hotkey("K")

        sc = ed.scene
        # Add two items: one inside the marquee, one fully outside
        inside = RectItem(QRectF(0, 0, 40, 30))
        inside.setPos(120, 90)
        outside = RectItem(QRectF(0, 0, 40, 30))
        outside.setPos(10, 10)
        sc.add_items([inside.to_dict(), outside.to_dict()], "Add Rects")
        assert len(sc.annotation_items()) == 2

        # Draw marquee around (100, 80, 150, 100)
        sc.set_marquee(QRectF(100, 80, 150, 100))

        # Verify contextMenuEvent includes "Crop to Selection" next to Copy/Paste
        seen_actions = []
        monkeypatch.setattr(
            "squibild.canvas.qt_exec",
            lambda menu, *a, **kw: seen_actions.extend(
                act.text() for act in menu.actions() if not act.isSeparator()
            ) if isinstance(menu, QMenu) else None,
        )
        from squibild.qt import QContextMenuEvent
        vp_pt = ed.view.mapFromScene(QPointF(150, 120))
        ev = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, vp_pt, ed.view.mapToGlobal(vp_pt))
        ed.view.contextMenuEvent(ev)
        assert "Copy" in seen_actions
        assert "Paste" in seen_actions
        assert "Crop to Selection" in seen_actions

        # Execute Crop to Selection -> 1 undo step, keeps inside shifted, removes outside
        undo_before = sc.undo_stack.index()
        assert sc.crop_to_selection() is True
        assert sc.undo_stack.index() == undo_before + 1
        assert sc.marquee is None
        assert (sc.base_image.width(), sc.base_image.height()) == (150, 100)
        rem = sc.annotation_items()
        assert len(rem) == 1
        assert abs(rem[0].pos().x() - 20.0) < 1.0
        assert abs(rem[0].pos().y() - 10.0) < 1.0

        # Undo restores full canvas and both items
        sc.undo_stack.undo()
        assert (sc.base_image.width(), sc.base_image.height()) == (400, 300)
        assert len(sc.annotation_items()) == 2
    finally:
        ed.shutdown()


# ------------------------------------------------------------------ G2
def test_g2_redundant_zoom_buttons_removed_from_props_bar(qapp, tmp_path, monkeypatch):
    ed = _make_editor(tmp_path, monkeypatch)
    try:
        prop_texts = [a.text() for a in ed.props.actions() if not a.isSeparator()]
        assert "Zoom in" not in prop_texts
        assert "Zoom out" not in prop_texts
        assert not hasattr(ed, "zoom_label")
        # Bottom-right zoom overlay still exists and works
        assert ed.view.zoom_overlay is not None
        z0 = ed.view.zoom()
        ed.view.zoom_overlay.zoom_in_btn.click()
        assert ed.view.zoom() > z0
    finally:
        ed.shutdown()


# ------------------------------------------------------------------ G3
def test_g3_single_text_box_and_resize_refits_auto_and_rewraps_manual(qapp, tmp_path, monkeypatch):
    ed = _make_editor(tmp_path, monkeypatch, 600, 400)
    try:
        sc = ed.scene
        it = TextItem(QRectF(0, 0, 120, 34))
        it.setPos(80, 80)
        it.text = "Hello world"
        it.auto_fit = True
        it.font_size = it.compute_auto_fit_size(it.rect, it.text)
        uid = sc.add_items([it.to_dict()], "Add Text")[0]
        it = sc.item_by_uid(uid)
        it.setSelected(True)

        # Start inline editing -> WysiwygTextEditor must NOT paint its own dashed rect
        assert ed.view.start_inline_edit(uid)
        w = ed.view._inline_editor
        assert isinstance(w, WysiwygTextEditor)

        # Resize DURING inline editing (Auto mode): enlarging box must enlarge font_size & sync editor
        sz_small = it.font_size
        it.move_handle("br", QPointF(320, 110))
        sc.on_item_handle_moved(it)
        assert it.font_size > sz_small
        assert w.font().pixelSize() == it.font_size

        # Finish inline editing -> resized rect and enlarged font_size must persist!
        ed.view._finish_inline_edit(commit=True)
        it = sc.item_by_uid(uid)
        assert it.rect.width() > 250
        assert it.font_size > sz_small

        # Resize AFTER editing (Auto mode): shrinking box shrinks font_size
        sz_big = it.font_size
        it.move_handle("br", QPointF(90, 28))
        assert it.font_size < sz_big

        # Manual mode: resizing box updates _min_box_rect & editor textWidth without changing font_size
        sc.update_items([it], "Manual Size", auto_fit=False, font_size=24)
        it = sc.item_by_uid(uid)
        assert ed.view.start_inline_edit(uid)
        w2 = ed.view._inline_editor
        it.move_handle("br", QPointF(260, 80))
        sc.on_item_handle_moved(it)
        assert it.font_size == 24
        assert abs(w2.textWidth() - (260.0 - 2 * TextItem.PAD)) < 2.0
        ed.view._finish_inline_edit(commit=True)
    finally:
        ed.shutdown()


# ------------------------------------------------------------------ G4
def test_g4_popup_positions_to_right_of_element_with_fallbacks(qapp, tmp_path, monkeypatch):
    ed = _make_editor(tmp_path, monkeypatch, 800, 500)
    try:
        ed.show()
        qapp.processEvents()
        sc = ed.scene
        ed.view.set_zoom(1.0)
        it = TextItem(QRectF(0, 0, 140, 48))
        it.setPos(60, 120)
        it.text = "Preview me"
        uid = sc.add_items([it.to_dict()], "Add Text")[0]
        it = sc.item_by_uid(uid)
        it.setSelected(True)
        ed.view.hover_popup.show_for_item(it, force_rebuild=True)
        qapp.processEvents()

        hp = ed.view.hover_popup
        srect = it.mapRectToScene(it.content_rect())
        el_right = ed.view.mapFromScene(srect.bottomRight()).x()
        # Popup must appear to the RIGHT of the element (not above, not overlapping)
        assert hp.x() >= el_right

        # Move element to far right edge -> popup must fall back to the LEFT of element
        vp_w = ed.view.viewport().width()
        far_right_scene_x = ed.view.mapToScene(vp_w - 160, 120).x()
        it.setPos(far_right_scene_x, 120)
        hp._position_near(it)
        el_left = ed.view.mapFromScene(it.mapRectToScene(it.content_rect()).topLeft()).x()
        assert hp.x() + hp.width() <= el_left
    finally:
        ed.shutdown()


# ------------------------------------------------------------------ G5
def test_g5_text_drag_shows_rubber_band_with_no_placeholder_text(qapp, tmp_path, monkeypatch):
    ed = _make_editor(tmp_path, monkeypatch, 500, 400)
    try:
        sc = ed.scene
        sc.set_tool("text")
        class _Ev:
            def __init__(self, pt):
                self._pt = pt
                self._acc = False
            def scenePos(self): return self._pt
            def button(self): return Qt.MouseButton.LeftButton
            def buttons(self): return Qt.MouseButton.LeftButton
            def modifiers(self): return Qt.KeyboardModifier.NoModifier
            def accept(self): self._acc = True

        p0 = QPointF(50, 60)
        p1 = QPointF(260, 130)
        sc.mousePressEvent(_Ev(p0))

        assert sc._creating is not None
        assert isinstance(sc._creating, TextItem)
        assert sc._creating.text == ""
        assert getattr(sc._creating, "_creating_preview", False) is True

        sc.mouseMoveEvent(_Ev(p1))
        assert sc._creating.rect.normalized().width() > 150
        assert sc._creating.text == ""

        # Paint mid-drag preview -> must draw visible dashed outline pixels
        buf = QImage(350, 220, QImage.Format.Format_ARGB32_Premultiplied)
        buf.fill(Qt.GlobalColor.transparent)
        p = QPainter(buf)
        p.translate(sc._creating.pos())
        sc._creating.paint(p)
        p.end()
        assert buf.pixelColor(50, 60).alpha() > 0 or buf.pixelColor(100, 60).alpha() > 0

        sc.mouseReleaseEvent(_Ev(p1))
        items = sc.annotation_items()
        assert len(items) == 1
        assert items[0].text == ""
    finally:
        ed.shutdown()


# ------------------------------------------------------------------ G6
def test_g6_font_and_size_labels_in_popup_and_option_bar(qapp, tmp_path, monkeypatch):
    ed = _make_editor(tmp_path, monkeypatch)
    try:
        # Option bar Text page has Font: and Size: labels
        text_page = ed._ctx_pages["text"]
        opt_labels = [lbl.text() for lbl in text_page.findChildren(QLabel)]
        assert "Font:" in opt_labels
        assert "Size:" in opt_labels

        # Hover popup for a TextItem has Font: and Size: labels
        it = TextItem(QRectF(0, 0, 180, 50))
        it.text = "Hello"
        uid = ed.scene.add_items([it.to_dict()], "Add Text")[0]
        it = ed.scene.item_by_uid(uid)
        ed.view.hover_popup.show_for_item(it, force_rebuild=True)
        pop_labels = [lbl.text() for lbl in ed.view.hover_popup.findChildren(QLabel)]
        assert "Font:" in pop_labels
        assert "Size:" in pop_labels
    finally:
        ed.shutdown()


# ------------------------------------------------------------------ G7
def test_g7_curved_text_performance_and_wysiwyg_editing_with_handles(qapp, tmp_path, monkeypatch):
    ed = _make_editor(tmp_path, monkeypatch, 800, 500)
    try:
        sc = ed.scene
        it = TextItem(QRectF(0, 0, 420, 60))
        it.setPos(100, 160)
        it.text = "The quick brown fox jumps over the lazy dog on a bright sunny day."
        it.auto_fit = True
        it.font_size = it.compute_auto_fit_size(it.rect, it.text)
        uid = sc.add_items([it.to_dict()], "Add Text")[0]
        it = sc.item_by_uid(uid)

        t0 = time.perf_counter()
        sc.update_items([it], "Curved Text", curved=True)
        it = sc.item_by_uid(uid)
        it.setSelected(True)
        computes_after_curve = it._layout_compute_count

        buf = QImage(800, 500, QImage.Format.Format_ARGB32_Premultiplied)
        for _ in range(20):
            it.setPos(it.pos() + QPointF(3, 1))
            p = QPainter(buf)
            ed.view.render(p)
            p.end()
        elapsed = time.perf_counter() - t0

        # Caching must prevent layout recomputation during moves/paints
        assert it._layout_compute_count - computes_after_curve <= 1
        assert elapsed < 0.75

        # Curve handles must be present while selected
        h = it.handles()
        for k in ("tp1", "tp2", "c1", "c2"):
            assert k in h

        # Start inline editing on curved text -> WYSIWYG on curve (no separate straight box)
        assert ed.view.start_inline_edit(uid)
        w = ed.view._inline_editor
        assert isinstance(w, WysiwygTextEditor)
        assert it._editing_inline_curved is True
        assert w._is_curved_text() is True

        # Typing updates curved text live
        w.setPlainText("Curved live!")
        qapp.processEvents()
        assert it.text == "Curved live!"

        # Dragging a curve handle while editing updates ctrl1 and keeps editing active
        old_c1 = QPointF(it.ctrl1)
        new_c1 = old_c1 + QPointF(0, -40)
        it.move_handle("c1", new_c1)
        sc.on_item_handle_moved(it)
        assert it.ctrl1 == new_c1
        assert ed.view._inline_editor is w

        ed.view._finish_inline_edit(commit=True)
        it = sc.item_by_uid(uid)
        assert it.text == "Curved live!"
        assert it.curved is True
        assert it._editing_inline_curved is False
    finally:
        ed.shutdown()


# ------------------------------------------------------------------ G8
def test_g8_enhance_selected_element_tight_bbox_default_keep_and_expand_prompt(qapp, tmp_path, monkeypatch):
    ed = _make_editor(tmp_path, monkeypatch, 300, 200, "#00000000")
    try:
        # 1. Dialog defaults: selected element -> Keep original size ON; whole image -> OFF
        small = _make_img(40, 30, "#ff0000")
        dlg_sel = EnhanceDialog(small, realesrgan_path="", default_keep_original=True)
        dlg_all = EnhanceDialog(small, realesrgan_path="", default_keep_original=False)
        assert dlg_sel.keep_original_size() is True
        assert dlg_all.keep_original_size() is False

        # 2. ImageItem with huge transparent padding (300x200 image, only 50x40 opaque at (100, 70))
        padded = QImage(300, 200, QImage.Format.Format_ARGB32_Premultiplied)
        padded.fill(Qt.GlobalColor.transparent)
        p = QPainter(padded)
        p.fillRect(100, 70, 50, 40, QColor("#e53935"))
        p.end()
        img_item = ImageItem(padded)
        img_item.setPos(0, 0)
        uid = ed.scene.add_items([img_item.to_dict()], "Add Padded")[0]
        img_item = ed.scene.item_by_uid(uid)
        img_item.setSelected(True)

        # Extract tight source must crop to 50x40 at scene (100, 70)
        tight_src, tight_scene = ed._extract_tight_element_source(img_item)
        assert (tight_src.width(), tight_src.height()) == (50, 40)
        assert (round(tight_scene.left()), round(tight_scene.top())) == (100, 70)

        # Apply keep_original_size=True -> result rect is tight 50x40 at (100, 70), NO transparent padding
        ed._apply_enhanced_to_image_item(img_item, tight_src, tight_scene, keep_orig=True)
        img_item = ed.scene.item_by_uid(uid)
        assert (img_item._image.width(), img_item._image.height()) == (50, 40)
        assert (round(img_item.rect.width()), round(img_item.rect.height())) == (50, 40)
        assert (round(img_item.pos().x()), round(img_item.pos().y())) == (100, 70)

        # Apply enlarged result larger than 300x200 canvas -> triggers confirm_expand_canvas and expands
        big_out = _make_img(400, 320, "#e53935")
        prompted = []
        monkeypatch.setattr(
            ed.scene,
            "confirm_expand_canvas",
            lambda iw, ih, cw, ch, what="": (prompted.append((iw, ih, cw, ch, what)), True)[1],
        )
        ed._apply_enhanced_to_image_item(img_item, big_out, tight_scene, keep_orig=False)
        assert len(prompted) == 1
        assert prompted[0][0] == 400 and prompted[0][1] == 320
        assert ed.scene.base_image.width() >= 400
        assert ed.scene.base_image.height() >= 320
    finally:
        ed.shutdown()


def test_g8_crop_to_content_uses_non_transparent_pixels_ignoring_padding(qapp, tmp_path, monkeypatch):
    ed = _make_editor(tmp_path, monkeypatch, 400, 300, "#00000000")
    try:
        sc = ed.scene
        # Add a 400x300 floating ImageItem whose ONLY opaque pixels are a 60x40 box at (120, 90)
        padded = QImage(400, 300, QImage.Format.Format_ARGB32_Premultiplied)
        padded.fill(Qt.GlobalColor.transparent)
        p = QPainter(padded)
        p.fillRect(120, 90, 60, 40, QColor("#1a73e8"))
        p.end()
        it = ImageItem(padded)
        it.setPos(0, 0)
        sc.add_items([it.to_dict()], "Add Padded")

        assert sc.crop_to_content() is True
        assert (sc.base_image.width(), sc.base_image.height()) == (60, 40)
    finally:
        ed.shutdown()


def test_g8_whole_image_enhance_still_works(qapp, tmp_path, monkeypatch):
    ed = _make_editor(tmp_path, monkeypatch, 120, 80, "#336699")
    try:
        ed.scene.clearSelection()
        ed.apply_effect("enhance", scale=2, strength=60, mode="lanczos", keep_original_size=False)
        assert (ed.scene.base_image.width(), ed.scene.base_image.height()) == (240, 160)
    finally:
        ed.shutdown()


def test_g8_live_enhanced_item_matches_deserialized_and_survives_move_and_crop(qapp, tmp_path, monkeypatch):
    """G8 regression: live item after Enhance must match serialize->deserialize exactly, with no stale state/crash."""
    from squibild.items import item_from_dict
    ed = _make_editor(tmp_path, monkeypatch, 400, 300, "#00000000")
    try:
        sc = ed.scene
        # Padded ImageItem (400x300) with 60x40 opaque patch at (110, 80)
        padded = QImage(400, 300, QImage.Format.Format_ARGB32_Premultiplied)
        padded.fill(Qt.GlobalColor.transparent)
        p = QPainter(padded)
        p.fillRect(110, 80, 60, 40, QColor("#2e7d32"))
        p.end()
        it = ImageItem(padded)
        it.setPos(0, 0)
        uid = sc.add_items([it.to_dict()], "Add Padded")[0]
        it = sc.item_by_uid(uid)
        it.setSelected(True)

        # Simulate hovering an effect preview right before Enhance
        sc.preview_effect("drop_shadow")
        sc.clear_effect_preview()

        tight_src, tight_scene = ed._extract_tight_element_source(it)
        out_2x = _make_img(120, 80, "#2e7d32")
        ed._apply_enhanced_to_image_item(it, out_2x, tight_scene, keep_orig=False)

        live = sc.item_by_uid(uid)
        assert live is not None
        rebuilt = item_from_dict(live.to_dict())
        assert live.pos() == rebuilt.pos()
        assert live.rect == rebuilt.rect
        assert live.content_rect() == rebuilt.content_rect()
        assert live.boundingRect() == rebuilt.boundingRect()
        assert (live._image.width(), live._image.height()) == (rebuilt._image.width(), rebuilt._image.height())
        assert live.item_effects == []

        # Move enhanced item, then Crop to Content, then Undo/Redo -> no crash, tight crop
        sc.move_items([live], 25.0, -15.0)
        assert sc.crop_to_content() is True
        assert (sc.base_image.width(), sc.base_image.height()) == (120, 80)
        sc.undo_stack.undo()
        assert (sc.base_image.width(), sc.base_image.height()) == (400, 300)
        sc.undo_stack.redo()
        assert (sc.base_image.width(), sc.base_image.height()) == (120, 80)
    finally:
        ed.shutdown()


# ------------------------------------------------------------------ G9
def test_g9_group_ungroup_multiselect_move_nudge_delete_undo_and_persistence(qapp, tmp_path, monkeypatch):
    from squibild.qt import QContextMenuEvent
    ed = _make_editor(tmp_path, monkeypatch, 600, 400)
    try:
        sc = ed.scene
        r1 = RectItem(QRectF(0, 0, 50, 40)); r1.setPos(50, 50)
        r2 = RectItem(QRectF(0, 0, 50, 40)); r2.setPos(160, 100)
        r3 = RectItem(QRectF(0, 0, 50, 40)); r3.setPos(300, 100)
        u1, u2, u3 = sc.add_items([r1.to_dict(), r2.to_dict(), r3.to_dict()], "Add 3")
        i1, i2, i3 = sc.item_by_uid(u1), sc.item_by_uid(u2), sc.item_by_uid(u3)

        # Shift+click multi-selection
        class _ClickEv:
            def __init__(self, pt, mods=Qt.KeyboardModifier.NoModifier):
                self._pt, self._mods = pt, mods
            def scenePos(self): return self._pt
            def button(self): return Qt.MouseButton.LeftButton
            def buttons(self): return Qt.MouseButton.LeftButton
            def modifiers(self): return self._mods
            def accept(self): pass

        sc.clearSelection()
        i1.setSelected(True)
        sc.mousePressEvent(_ClickEv(QPointF(180, 120), Qt.KeyboardModifier.ShiftModifier))
        assert i1.isSelected() and i2.isSelected() and not i3.isSelected()

        # Context menu with 2+ selected offers "Group" (and not "Ungroup")
        seen = []
        monkeypatch.setattr(
            "squibild.canvas.qt_exec",
            lambda menu, *a, **kw: seen.extend(
                act.text() for act in menu.actions() if not act.isSeparator()
            ) if isinstance(menu, QMenu) else None,
        )
        vp_pt = ed.view.mapFromScene(QPointF(180, 120))
        ed.view.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, vp_pt, ed.view.mapToGlobal(vp_pt)))
        assert "Group" in seen
        assert "Ungroup" not in seen

        # Group -> 1 undo step
        idx0 = sc.undo_stack.index()
        gid = sc.group_selected()
        assert gid is not None
        assert sc.undo_stack.index() == idx0 + 1
        assert i1.group_id == gid and i2.group_id == gid and i3.group_id is None

        # Clicking/selecting any single member selects the whole group
        sc.clearSelection()
        i1.setSelected(True)
        assert i1.isSelected() and i2.isSelected()

        # Move & nudge act on all group members preserving relative offset
        rel_dx = i2.pos().x() - i1.pos().x()
        rel_dy = i2.pos().y() - i1.pos().y()
        sc.move_items(sc.selected_annotations(), 30.0, 20.0)
        assert abs((i2.pos().x() - i1.pos().x()) - rel_dx) < 1e-6
        assert abs((i2.pos().y() - i1.pos().y()) - rel_dy) < 1e-6
        assert abs(i1.pos().x() - 80.0) < 1e-6 and abs(i2.pos().x() - 190.0) < 1e-6

        # Persistence in elements() and copy/paste (pasted copy gets its own new group_id)
        elems = sc.elements()
        by_uid = {d["uid"]: d for d in elems}
        assert by_uid[u1]["group_id"] == gid and by_uid[u2]["group_id"] == gid
        assert "group_id" not in by_uid[u3]

        pasted_uids = sc.paste_snagpak_items([by_uid[u1], by_uid[u2]])
        assert len(pasted_uids) == 2
        p1, p2 = sc.item_by_uid(pasted_uids[0]), sc.item_by_uid(pasted_uids[1])
        assert p1.group_id is not None and p1.group_id == p2.group_id and p1.group_id != gid

        # Delete acts on whole group (1 undo step)
        sc.clearSelection()
        p1.setSelected(True)
        assert p2.isSelected()
        sc.delete_selected()
        assert sc.item_by_uid(pasted_uids[0]) is None and sc.item_by_uid(pasted_uids[1]) is None

        # Right-clicking a grouped object offers "Ungroup"
        sc.clearSelection()
        i1.setSelected(True)
        seen.clear()
        vp_pt2 = ed.view.mapFromScene(QPointF(95, 85))
        ed.view.contextMenuEvent(QContextMenuEvent(QContextMenuEvent.Reason.Mouse, vp_pt2, ed.view.mapToGlobal(vp_pt2)))
        assert "Ungroup" in seen
        assert "Group" not in seen

        # Ungroup -> 1 undo step, and Undo re-groups
        idx_u = sc.undo_stack.index()
        assert sc.ungroup_selected() is True
        assert sc.undo_stack.index() == idx_u + 1
        assert i1.group_id is None and i2.group_id is None
        sc.undo_stack.undo()
        assert i1.group_id == gid and i2.group_id == gid
    finally:
        ed.shutdown()
