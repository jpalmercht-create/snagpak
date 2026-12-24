"""Right-click Bring to Front / Send to Back on floating elements, and the
2 rows x 12 columns Quick Access tray (24 most recent captures)."""
import pytest
from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
from PyQt6.QtGui import QColor, QContextMenuEvent, QImage, QMouseEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QMenu

from snaptray.canvas import CanvasView
from snaptray.config import Settings
from snaptray.editor import TRAY_COLUMNS, TRAY_LIMIT, EditorWidget
from snaptray.items import item_from_dict
from snaptray.library import Library


# ------------------------------------------------------------------ helpers
def _solid(scene, kind, x, y, w, h, color):
    uid = scene.add_annotation(kind, x, y, rect=[0, 0, w, h])
    it = scene.item_by_uid(uid)
    scene.update_items([it], "Fill", fill=color, stroke=color)
    return uid


def _three_overlapping(scene):
    """A (bottom) red, B (middle) green, C (top) blue, all overlapping at (60, 60)."""
    a = _solid(scene, "rect", 20, 20, 80, 80, "#ff0000")
    b = _solid(scene, "rect", 40, 40, 80, 80, "#00ff00")
    c = _solid(scene, "ellipse", 60, 60, 80, 80, "#0000ff")
    return a, b, c


def _menu_for(monkeypatch, view, scene_pos):
    captured = {}

    def fake_exec(self, *a, **k):
        captured["actions"] = [act.text() for act in self.actions() if act.text()]
        captured["menu"] = self
        return None

    monkeypatch.setattr(QMenu, "exec", fake_exec)
    vp_pos = view.mapFromScene(scene_pos)
    ev = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, vp_pos, view.viewport().mapToGlobal(vp_pos))
    QApplication.sendEvent(view.viewport(), ev)
    return captured


def _trigger(menu, text):
    for act in menu.actions():
        if act.text() == text:
            act.trigger()
            return
    raise AssertionError(f"{text!r} not in menu")


@pytest.fixture
def view(scene):
    v = CanvasView()
    v.setScene(scene)
    v.resize(600, 400)
    v.show()
    QApplication.processEvents()
    yield v
    v.close()


# ------------------------------------------------------------------ context menu
def test_right_click_floating_item_offers_bring_to_front_and_send_to_back(scene, view, monkeypatch):
    a, b, c = _three_overlapping(scene)
    cap = _menu_for(monkeypatch, view, QPointF(30, 30))   # on A only
    assert "Bring to Front" in cap["actions"]
    assert "Send to Back" in cap["actions"]
    assert scene.item_by_uid(a).isSelected()


@pytest.mark.parametrize("kind", ["arrow", "line", "rect", "ellipse", "callout", "step", "text", "highlight"])
def test_right_click_every_floating_kind_has_zorder_actions(scene, view, monkeypatch, kind):
    uid = scene.add_annotation(kind, 80, 80)
    it = scene.item_by_uid(uid)
    center = it.sceneBoundingRect().center()
    if kind in ("arrow", "line"):
        center = it.mapToScene(it.shape().pointAtPercent(0.5)) if hasattr(it, "shape") else center
    cap = _menu_for(monkeypatch, view, center)
    if "Bring to Front" not in cap.get("actions", []):
        # fall back: probe points inside the item's bounding rect
        r = it.sceneBoundingRect()
        for fx in (0.5, 0.25, 0.75, 0.1, 0.9):
            for fy in (0.5, 0.25, 0.75, 0.1, 0.9):
                cap = _menu_for(monkeypatch, view, QPointF(r.left() + r.width() * fx, r.top() + r.height() * fy))
                if "Bring to Front" in cap.get("actions", []):
                    break
            if "Bring to Front" in cap.get("actions", []):
                break
    assert "Bring to Front" in cap["actions"] and "Send to Back" in cap["actions"]


def test_right_click_empty_canvas_has_no_zorder_actions(scene, view, monkeypatch):
    _three_overlapping(scene)
    cap = _menu_for(monkeypatch, view, QPointF(185, 110))
    assert "Bring to Front" not in cap["actions"]
    assert "Send to Back" not in cap["actions"]
    assert "Copy" in cap["actions"]


def test_menu_bring_to_front_and_send_to_back_change_stacking(scene, view, monkeypatch):
    a, b, c = _three_overlapping(scene)
    ia, ib, ic = (scene.item_by_uid(u) for u in (a, b, c))
    cap = _menu_for(monkeypatch, view, QPointF(30, 30))
    _trigger(cap["menu"], "Bring to Front")
    assert ia.zValue() > ib.zValue() and ia.zValue() > ic.zValue()
    assert ib.zValue() < ic.zValue()            # others keep their relative order
    cap = _menu_for(monkeypatch, view, QPointF(30, 30))   # A is now on top at (30, 30)
    _trigger(cap["menu"], "Send to Back")
    assert ia.zValue() < ib.zValue() and ia.zValue() < ic.zValue()


# ------------------------------------------------------------------ z-order rules
def test_bring_to_front_above_all_and_below_overlays(scene):
    a, b, c = _three_overlapping(scene)
    ia = scene.item_by_uid(a)
    ia.setSelected(True)
    assert scene.raise_selected()
    others = [i for i in scene.annotation_items() if i is not ia]
    assert all(ia.zValue() > o.zValue() for o in others)
    assert ia.zValue() < scene.preview.zValue()
    assert ia.zValue() < min(h.zValue() for h in scene.handles.values())


def test_send_to_back_below_all_floating_but_above_base_image(scene):
    a, b, c = _three_overlapping(scene)
    ic = scene.item_by_uid(c)
    for k in range(50):   # repeated sends must never sink below the screenshot
        target = ic if k % 2 == 0 else scene.item_by_uid(a)
        for it in scene.annotation_items():
            it.setSelected(it is target)
        scene.lower_selected()
    scene.clearSelection()
    ic.setSelected(True)
    scene.lower_selected()
    others = [i for i in scene.annotation_items() if i is not ic]
    assert all(ic.zValue() < o.zValue() for o in others)
    for it in scene.annotation_items():
        assert it.zValue() > scene.pixmap_item.zValue()
        assert it.zValue() > scene.bg_item.zValue()


def test_multi_selection_keeps_relative_order(scene):
    a = _solid(scene, "rect", 0, 0, 20, 20, "#ff0000")
    b = _solid(scene, "rect", 0, 0, 20, 20, "#00ff00")
    c = _solid(scene, "rect", 0, 0, 20, 20, "#0000ff")
    d = _solid(scene, "rect", 0, 0, 20, 20, "#ffff00")
    ia, ib, ic, id_ = (scene.item_by_uid(u) for u in (a, b, c, d))
    # select B and D (B below D); send to back -> B, D, A, C
    ib.setSelected(True); id_.setSelected(True)
    scene.lower_selected()
    assert [i.uid for i in scene.annotation_items()] == [b, d, a, c]
    # bring to front -> A, C, B, D
    scene.raise_selected()
    assert [i.uid for i in scene.annotation_items()] == [a, c, b, d]


def test_undo_redo_bring_to_front_and_send_to_back(scene):
    a, b, c = _three_overlapping(scene)
    ia, ib, ic = (scene.item_by_uid(u) for u in (a, b, c))
    before = [i.uid for i in scene.annotation_items()]
    z_before = {i.uid: i.zValue() for i in scene.annotation_items()}
    ia.setSelected(True)
    scene.raise_selected()
    front = [i.uid for i in scene.annotation_items()]
    assert front == [b, c, a]
    scene.undo_stack.undo()
    assert [i.uid for i in scene.annotation_items()] == before
    assert {i.uid: i.zValue() for i in scene.annotation_items()} == z_before
    scene.undo_stack.redo()
    assert [i.uid for i in scene.annotation_items()] == front

    scene.clearSelection()
    ic = scene.item_by_uid(c)
    ic.setSelected(True)
    scene.lower_selected()
    back = [i.uid for i in scene.annotation_items()]
    assert back == [c, b, a]
    scene.undo_stack.undo()
    assert [i.uid for i in scene.annotation_items()] == front
    scene.undo_stack.redo()
    assert [i.uid for i in scene.annotation_items()] == back


def test_flatten_renders_updated_zorder_and_reload_preserves_it(scene):
    a, b, c = _three_overlapping(scene)
    # overlap of all three at (90, 90): C (blue) on top initially
    assert scene.render_composite().pixelColor(90, 90) == QColor("#0000ff")
    scene.item_by_uid(a).setSelected(True)
    scene.raise_selected()
    assert scene.render_composite().pixelColor(90, 90) == QColor("#ff0000")
    # saving / reloading floating elements keeps the new z-order
    restored = sorted((item_from_dict(d) for d in scene.elements()), key=lambda i: i.zValue())
    assert [i.uid for i in restored] == [b, c, a]
    scene.flatten()
    assert scene.annotation_items() == []
    assert scene.base_image.pixelColor(90, 90) == QColor("#ff0000")
    scene.undo_stack.undo()
    assert len(scene.annotation_items()) == 3


def test_flatten_after_send_to_back(scene):
    a, b, c = _three_overlapping(scene)
    scene.item_by_uid(c).setSelected(True)
    scene.lower_selected()
    # (90, 90) is covered by B and C; C is now below B -> green
    assert scene.render_composite().pixelColor(90, 90) == QColor("#00ff00")
    scene.flatten()
    assert scene.base_image.pixelColor(90, 90) == QColor("#00ff00")


# ------------------------------------------------------------------ quick access tray
def _img(i):
    img = QImage(320, 200, QImage.Format.Format_ARGB32)
    img.fill(QColor.fromHsv((i * 37) % 360, 180, 220))
    return img


@pytest.fixture
def editor30(qapp, tmp_path):
    lib = Library(tmp_path / "lib30")
    ids = [lib.add_capture(_img(i), f"cap {i:02d}") for i in range(30)]
    ed = EditorWidget(lib, Settings())
    ed.resize(1700, 900)
    ed.show()
    ed.open_capture(ids[-1])
    ed.refresh_tray()
    qapp.processEvents()
    yield ed, lib, ids
    ed.shutdown()
    ed.close()
    lib.close()
    qapp.processEvents()


def test_tray_caps_at_24_most_recent_in_two_rows_of_twelve(editor30, qapp):
    ed, lib, ids = editor30
    tray = ed.tray
    recent = [r["id"] for r in lib.recent(100)]
    assert len(recent) == 30                      # full history untouched in the library
    assert tray.count() == TRAY_LIMIT == 24
    assert [tray.item(n).data(Qt.ItemDataRole.UserRole) for n in range(24)] == recent[:24]
    for n in range(24):
        assert tray.grid_position(tray.item(n)) == divmod(n, TRAY_COLUMNS)
    assert TRAY_COLUMNS == 12
    row0 = [tray.visualItemRect(tray.item(n)) for n in range(12)]
    row1 = [tray.visualItemRect(tray.item(n)) for n in range(12, 24)]
    assert len({r.top() for r in row0}) == 1 and len({r.top() for r in row1}) == 1
    assert row1[0].top() > row0[0].top()
    assert [r.left() for r in row0] == sorted(r.left() for r in row0)
    # all 12 columns inside the viewport horizontally, none clipped
    vw = tray.viewport().width()
    assert all(r.left() >= 0 and r.right() < vw for r in row0 + row1)


def test_tray_scrollbars_horizontal_off_vertical_available(editor30, qapp):
    ed, lib, ids = editor30
    tray = ed.tray
    assert tray.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert tray.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded
    assert not tray.horizontalScrollBar().isVisible()
    assert tray.horizontalScrollBar().maximum() == 0
    # first row fully visible, second row reachable by scrolling down
    assert tray.visualItemRect(tray.item(0)).bottom() < tray.viewport().height()
    assert tray.verticalScrollBar().maximum() > 0
    tray.verticalScrollBar().setValue(tray.verticalScrollBar().maximum())
    qapp.processEvents()
    r = tray.visualItemRect(tray.item(23))
    assert r.top() >= 0 and r.bottom() < tray.viewport().height()


def test_tray_hover_delete_removes_and_pulls_25th_into_last_slot(editor30, qapp):
    ed, lib, ids = editor30
    tray = ed.tray
    recent = [r["id"] for r in lib.recent(100)]
    victim = recent[3]
    item = tray.item(3)
    r = tray.visualItemRect(item)
    c = QPointF(r.center())
    QApplication.sendEvent(tray.viewport(), QMouseEvent(
        QEvent.Type.MouseMove, c, QPointF(tray.viewport().mapToGlobal(r.center())),
        Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
    qapp.processEvents()
    assert tray.delete_button.isVisible()
    assert tray._hover_delete_cid == victim
    # Route the tray's delete request the same way MainWindow does (instant, no confirmation).
    def on_action(action, cid):
        if action == "delete":
            ed.close_capture(cid)
            lib.delete([cid])
            ed.refresh_tray()
    tray.action_requested.connect(on_action)
    QTest.mouseClick(tray.delete_button, Qt.MouseButton.LeftButton)
    qapp.processEvents()
    assert victim not in [r["id"] for r in lib.recent(100)]
    assert tray.count() == 24
    after = [tray.item(n).data(Qt.ItemDataRole.UserRole) for n in range(24)]
    assert victim not in after
    assert after[-1] == recent[24]                # 25th capture pulled into slot 24
    assert tray.grid_position(tray.item(23)) == (1, 11)


def test_tray_click_opens_capture_and_marks_active(editor30, qapp):
    ed, lib, ids = editor30
    tray = ed.tray
    target = tray.item(14)
    cid = target.cid
    r = tray.visualItemRect(target)
    tray.verticalScrollBar().setValue(tray.verticalScrollBar().maximum())
    qapp.processEvents()
    r = tray.visualItemRect(target)
    QTest.mouseClick(tray.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, r.center())
    qapp.processEvents()
    assert ed.current_id == cid
    active = [tray.item(n) for n in range(tray.count()) if tray.item(n).isSelected()]
    assert [i.cid for i in active] == [cid]


# ------------------------------------------------------------------ responsive 12-across tray
def _settle(qapp, n=5):
    for _ in range(n):
        qapp.processEvents()


def _assert_twelve_fit(tray):
    vw = tray.viewport().width()
    assert tray.widgetResizable()
    assert tray.horizontalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAlwaysOff
    assert tray.horizontalScrollBar().maximum() == 0
    assert tray.container.width() <= vw, (tray.container.width(), vw)
    row0 = [tray.item(n).widget.geometry() for n in range(12)]
    for n, g in enumerate(row0):
        assert g.left() >= 0 and g.right() < vw, (n, g, vw)
        if n:
            assert g.left() > row0[n - 1].right()      # laid out side by side, not overlapping
    if tray.count() > 12:
        for n in range(12, tray.count()):
            g = tray.item(n).widget.geometry()
            assert g.left() >= 0 and g.right() < vw, (n, g, vw)
    return row0


@pytest.mark.parametrize("tray_w", [900, 1050, 1280])
def test_tray_twelve_columns_fit_at_narrow_tray_widths(editor30, qapp, tray_w):
    ed, lib, ids = editor30
    tray = ed.tray
    tray.setFixedWidth(tray_w)
    _settle(qapp)
    assert abs(tray.width() - tray_w) <= 1
    row0 = _assert_twelve_fit(tray)
    # thumbnails shrink to fit rather than overflowing
    assert row0[0].width() < 110
    # hover x delete stays inside the top-right corner of the (scaled) last card
    last = tray.visualItemRect(tray.item(11))
    tray._show_hover_delete_for(tray.item(11))
    b = tray.delete_button.geometry()
    assert b.right() <= last.right() and b.left() > last.center().x()
    assert b.top() >= last.top() and b.bottom() < last.center().y()


def test_tray_twelve_columns_fit_after_resize_cycles(editor30, qapp):
    ed, lib, ids = editor30
    tray = ed.tray
    widths = []
    for tray_w in (1900, 900, 1280, 700, 1600, 1050):
        tray.setFixedWidth(tray_w)
        _settle(qapp)
        row0 = _assert_twelve_fit(tray)
        widths.append(row0[0].width())
    assert widths[1] < widths[0] and widths[4] > widths[3]   # shrinks and grows with the tray


def test_main_window_tray_twelve_columns_fit_with_library_sidebar(qapp, tmp_path):
    from snaptray.main_window import MainWindow
    lib = Library(tmp_path / "libmw")
    ids = [lib.add_capture(_img(i), f"Screenshot 2026-12-23 {i:02d}") for i in range(30)]
    mw = MainWindow(lib, Settings())
    mw.show()
    mw.editor.open_capture(ids[-1])
    mw.editor.refresh_tray()
    try:
        for W in (1920, 1600, 1366, 1920, 1700):
            mw.resize(W, 900)
            _settle(qapp)
            assert mw.sidebar_panel.isVisible()
            assert mw.editor.tray.count() == 24
            _assert_twelve_fit(mw.editor.tray)
        mw.sidebar_panel.hide()
        _settle(qapp)
        _assert_twelve_fit(mw.editor.tray)
        mw.sidebar_panel.show()
        _settle(qapp)
        _assert_twelve_fit(mw.editor.tray)
    finally:
        mw.editor.shutdown()
        mw.close()
        lib.close()
        qapp.processEvents()


def test_tray_titles_elided_and_thumbnails_scaled_to_card(editor30, qapp):
    ed, lib, ids = editor30
    tray = ed.tray
    tray.setFixedWidth(900)
    _settle(qapp)
    it = tray.item(0)
    assert it.data(Qt.ItemDataRole.DisplayRole) == it.title
    assert it.text_label.width() <= it.widget.width()
    pm = it.icon_label.pixmap()
    assert pm is not None and pm.width() <= it.widget.width()
