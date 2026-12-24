"""Regression tests: inline editor + floating box stay open together, Callout/Step B-I-U,
floating edit box locked to the selected element."""
from __future__ import annotations

import pytest
from snaptray.qt import QPointF, Qt, QTimer
from snaptray.qt import QColor, QImage
from snaptray.qt import QTest
from snaptray.qt import QApplication, QPushButton, QToolButton

from snaptray.config import Settings
from snaptray.editor import EditorWidget
from snaptray.hover_box import ColorSwatchButton
from snaptray.items import CalloutItem, StepItem, item_from_dict
from snaptray.library import Library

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
    # The fresh-launch test leaves deleteLater() windows pending; destroy them now,
    # while no popup menu is open, instead of inside a nested menu event loop.
    from snaptray.qt import QEvent
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.processEvents()
    lib = Library(tmp_path)
    cid = lib.add_capture(img(), "v3.4.2")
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


def click(ed, pt):
    QTest.mouseClick(ed.view.viewport(), L, N, at(ed, pt))
    QApplication.processEvents()


def dblclick(ed, pt):
    QTest.mouseDClick(ed.view.viewport(), L, N, at(ed, pt))
    QApplication.processEvents()


def add_item(sc, kind):
    if kind == "callout":
        return sc.item_by_uid(sc.add_annotation("callout", 200, 200, rect=[0, 0, 160, 90], text="Hello"))
    if kind == "step":
        return sc.item_by_uid(sc.add_annotation("step", 250, 250))
    if kind == "text":
        return sc.item_by_uid(sc.add_annotation("text", 200, 200, text="Hello"))
    raise ValueError(kind)


def open_inline(ed, it):
    dblclick(ed, it.mapToScene(it.content_rect().center()))
    if ed.view._inline_editor is None:
        ed.view.start_inline_edit(it.uid)
    assert ed.view._inline_editor is not None
    assert ed.view.hover_popup.isVisible()


def pick_swatch_from_popup(ed, index=4, before_pick=None):
    """Click the floating box colour button, then a swatch in its menu."""
    pop = ed.view.hover_popup
    btn = pop.findChildren(ColorSwatchButton)[0]
    result = {}

    def pick():
        m = QApplication.activePopupWidget()
        result["menu"] = m is not None
        if m is not None:
            sw = m.findChildren(QToolButton)
            QTest.mouseClick(sw[index], L)
        result["after_menu_closed_inline"] = ed.view._inline_editor is not None

    QTimer.singleShot(200, pick)
    QTest.mouseClick(btn, L)      # opens the menu (nested event loop)
    QApplication.processEvents()
    return result


# ======================================================= 1. inline editor + floating box stay open
@pytest.mark.parametrize("kind", ["callout", "step", "text"])
def test_picking_font_color_keeps_inline_editor_and_floating_box_open(editor, kind):
    ed = editor
    it = add_item(ed.scene, kind)
    open_inline(ed, it)
    before = it.text_color.name()
    res = pick_swatch_from_popup(ed)
    assert res.get("menu")
    assert ed.view._inline_editor is not None, "inline text editor closed after picking a colour"
    assert ed.view.hover_popup.isVisible(), "floating edit box closed after picking a colour"
    assert it.text_color.name() != before
    if kind in ("callout", "step"):
        assert ed.view.hover_popup.mode == "text"
    # picking again (another colour) still works with both open
    pick_swatch_from_popup(ed, index=2)
    assert ed.view._inline_editor is not None and ed.view.hover_popup.isVisible()


@pytest.mark.parametrize("kind", ["callout", "step"])
def test_focus_loss_to_canvas_does_not_close_inline_edit(editor, kind):
    ed = editor
    it = add_item(ed.scene, kind)
    open_inline(ed, it)
    ed.view._inline_editor.clearFocus()
    ed.view.setFocus()
    QApplication.processEvents()
    QApplication.processEvents()
    ed.view._check_inline_focus()
    assert ed.view._inline_editor is not None
    assert ed.view.hover_popup.isVisible()


@pytest.mark.parametrize("kind", ["callout", "step"])
def test_click_on_edited_element_keeps_open_click_outside_closes(editor, kind):
    ed = editor
    sc = ed.scene
    it = add_item(sc, kind)
    open_inline(ed, it)
    corner = it.mapToScene(it.content_rect().topLeft()) + QPointF(3, 3)
    click(ed, corner)
    assert ed.view._inline_editor is not None
    assert ed.view.hover_popup.isVisible()
    ed.view._inline_editor.setText("Changed")
    click(ed, QPointF(700, 540))
    assert ed.view._inline_editor is None
    assert not ed.view.hover_popup.isVisible()
    assert it.text == "Changed"


def test_click_toolbar_closes_inline_edit(editor):
    ed = editor
    it = add_item(ed.scene, "callout")
    open_inline(ed, it)
    QTest.mouseClick(ed.callout_text_edit, L)
    QApplication.processEvents()
    assert ed.view._inline_editor is None


def test_enter_commits_inline_edit_and_keeps_selected_box(editor):
    ed = editor
    it = add_item(ed.scene, "callout")
    open_inline(ed, it)
    ed.view._inline_editor.setText("Done")
    QTest.keyClick(ed.view._inline_editor, Qt.Key.Key_Return)
    QApplication.processEvents()
    assert ed.view._inline_editor is None
    assert it.text == "Done"
    assert it.isSelected() and ed.view.hover_popup.isVisible()


# ======================================================= 2. Bold / Italic / Underline
def style_buttons(pop):
    return {b.text(): b for b in pop.findChildren(QPushButton) if b.text() in ("B", "I", "U")}


@pytest.mark.parametrize("kind,cls,default_bold", [("callout", CalloutItem, False), ("step", StepItem, True)])
def test_biu_defaults_serialization_roundtrip(qapp, kind, cls, default_bold):
    it = cls()
    assert (it.bold, it.italic, it.underline) == (default_bold, False, False)
    it.bold, it.italic, it.underline = (not default_bold), True, True
    d = it.to_dict()
    assert d["italic"] is True and d["underline"] is True and d["bold"] is (not default_bold)
    rt = item_from_dict(d)
    assert (rt.bold, rt.italic, rt.underline) == (not default_bold, True, True)
    f = rt.make_font()
    assert f.bold() is (not default_bold) and f.italic() and f.underline()
    # old files without the keys keep defaults
    old = dict(d)
    old.pop("italic"); old.pop("underline")
    rt2 = item_from_dict(old)
    assert rt2.italic is False and rt2.underline is False


@pytest.mark.parametrize("kind", ["callout", "step"])
def test_biu_render_changes_pixels(qapp, kind):
    it = CalloutItem() if kind == "callout" else StepItem()
    it.text = "Ag"
    base, _ = it._render_to_image()
    it.italic = True
    ital, _ = it._render_to_image()
    it.italic = False
    it.underline = True
    und, _ = it._render_to_image()
    if base == ital:
        from snaptray.qt import QFont, QFontDatabase, QFontInfo
        f = it.make_font(); f.setItalic(True)
        fi = QFontInfo(f)
        fams = QFontDatabase().families()
        raise AssertionError(f"italic render identical: family={f.family()!r} resolved={fi.family()!r} "
                             f"italic={fi.italic()} style={fi.styleName()!r} families={len(fams)} sample={list(fams)[:15]}")
    assert base != und


@pytest.mark.parametrize("kind", ["callout", "step"])
def test_biu_toolbar_and_floating_box_sync_live(editor, kind):
    ed = editor
    sc = ed.scene
    it = add_item(sc, kind)
    tb = {p: getattr(ed, f"{kind}_{n}_btn") for p, n in (("bold", "bold"), ("italic", "italic"), ("underline", "under"))}
    page = ed._ctx_pages[kind]
    for b in tb.values():
        assert page.isAncestorOf(b)

    open_inline(ed, it)
    pop = ed.view.hover_popup
    fb = style_buttons(pop)
    assert set(fb) == {"B", "I", "U"}

    # floating box -> item, inline editor font, toolbar
    fb["I"].click()
    QApplication.processEvents()
    assert it.italic is True
    assert ed.view._inline_editor.font().italic()
    assert tb["italic"].isChecked()
    assert ed.view._inline_editor is not None and pop.isVisible()

    # toolbar -> item, inline editor font, floating box
    tb["underline"].click()
    QApplication.processEvents()
    assert it.underline is True
    assert ed.view._inline_editor.font().underline()
    assert style_buttons(pop)["U"].isChecked()

    was_bold = it.bold
    tb["bold"].click()
    QApplication.processEvents()
    assert it.bold is (not was_bold)
    assert style_buttons(pop)["B"].isChecked() is (not was_bold)
    assert ed.view._inline_editor.font().bold() is (not was_bold)

    # undo updates the item and both sets of buttons
    sc.undo_stack.undo()
    QApplication.processEvents()
    assert it.bold is was_bold
    assert tb["bold"].isChecked() is was_bold
    assert style_buttons(pop)["B"].isChecked() is was_bold


@pytest.mark.parametrize("kind", ["callout", "step"])
def test_biu_copy_paste_preserves_style(editor, kind):
    ed = editor
    sc = ed.scene
    it = add_item(sc, kind)
    sc.update_items([it], "Style", italic=True, underline=True)
    sc.clearSelection()
    it.setSelected(True)
    sc.copy_selected_items_to_clipboard()
    n = len(sc.annotation_items())
    sc.paste_from_clipboard(QPointF(500, 400))
    items = [i for i in sc.annotation_items() if i.kind == kind]
    assert len(sc.annotation_items()) == n + 1
    assert all(i.italic and i.underline for i in items)


@pytest.mark.parametrize("kind", ["callout", "step"])
def test_new_items_use_last_biu_defaults(editor, kind):
    ed = editor
    sc = ed.scene
    it = add_item(sc, kind)
    sc.update_items([it], "Style", italic=True)
    d = sc.new_item_dict(kind, 0, 0)
    assert d["italic"] is True


# ======================================================= 3. floating box locked to selection
def hover(ed, it):
    QTest.mouseMove(ed.view.viewport(), at(ed, it.mapToScene(it.content_rect().center())))
    ed.scene.item_hovered.emit(it)
    QApplication.processEvents()


def test_hover_does_not_switch_box_while_an_item_is_selected(editor):
    ed = editor
    sc = ed.scene
    a = sc.item_by_uid(sc.add_annotation("rect", 100, 400, rect=[0, 0, 100, 60]))
    b = sc.item_by_uid(sc.add_annotation("ellipse", 400, 400, rect=[0, 0, 100, 60]))
    pop = ed.view.hover_popup
    ed.set_tool("select")
    click(ed, a.mapToScene(a.rect.center()))
    assert a.isSelected() and pop.isVisible() and pop.item_uid == a.uid

    hover(ed, b)
    assert pop.isVisible() and pop.item_uid == a.uid, "hovering B switched the box away from selected A"
    sc.item_hovered.emit(None)
    for _ in range(5):
        QApplication.processEvents()
    assert pop.isVisible() and pop.item_uid == a.uid

    click(ed, QPointF(700, 540))
    assert not sc.selected_annotations()
    assert not pop.isVisible()
    hover(ed, b)
    assert pop.isVisible() and pop.item_uid == b.uid


def test_hover_with_nothing_selected_still_opens_box(editor):
    ed = editor
    sc = ed.scene
    b = sc.item_by_uid(sc.add_annotation("callout", 400, 300, rect=[0, 0, 120, 70]))
    sc.clearSelection()
    hover(ed, b)
    assert ed.view.hover_popup.isVisible() and ed.view.hover_popup.item_uid == b.uid


def test_gnome_print_screen_uses_appimage_path(monkeypatch):
    from snaptray import config
    monkeypatch.setenv("APPIMAGE", "/home/joe/Apps/SnapTray-3.4.1-x86_64.AppImage")
    cmds = config.gnome_print_screen_commands()
    assert ["gsettings", "set",
            "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:"
            "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/snaptray/",
            "command", "/home/joe/Apps/SnapTray-3.4.1-x86_64.AppImage --capture region"] in cmds


def test_gnome_print_screen_appimage_explicit_command_wins(monkeypatch):
    from snaptray import config
    monkeypatch.setenv("APPIMAGE", "/home/joe/Apps/SnapTray.AppImage")
    cmds = config.gnome_print_screen_commands("snaptray --capture region")
    assert any(c[-2:] == ["command", "snaptray --capture region"] for c in cmds)


def test_gnome_print_screen_without_appimage_unchanged(monkeypatch):
    import shutil
    from pathlib import Path
    from snaptray import config
    monkeypatch.delenv("APPIMAGE", raising=False)
    expected = shutil.which("snaptray") or str(Path.home() / ".local" / "bin" / "snaptray")
    cmds = config.gnome_print_screen_commands()
    assert any(c[-2:] == ["command", f"{expected} --capture region"] for c in cmds)
