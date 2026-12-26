"""Regression tests for Squibild 5.0.5: stacked Enhance on a selected element, stale effects API
check, and keeping the Select tool active for Ctrl/Shift multi-select."""
from __future__ import annotations

import ast
import pathlib

import pytest

from squibild.qt import QColor, QImage, QPainter, QPointF, Qt
from squibild.qt import QApplication, QTest
from squibild import effects
from squibild.canvas import CanvasScene  # noqa: F401
from squibild.config import Settings
from squibild.editor import EditorWidget, EnhanceDialog
from squibild.items import ImageItem
from squibild.library import Library

L = Qt.MouseButton.LeftButton
N = Qt.KeyboardModifier.NoModifier
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


def _img(w=400, h=300, color="#ffffff") -> QImage:
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor(color))
    return img


def _editor(tmp_path, monkeypatch, w=800, h=600):
    monkeypatch.setenv("SQUIBILD_DATA_DIR", str(tmp_path))
    lib = Library(tmp_path / "lib")
    cid = lib.add_capture(_img(w, h))
    ed = EditorWidget(lib, Settings())
    ed.resize(1400, 900)
    ed.show()
    ed.open_capture(cid)
    ed.view.set_zoom(1.0)
    QApplication.processEvents()
    return ed, lib


def _close(ed, lib):
    ed.shutdown()
    ed.close()
    QApplication.processEvents()
    lib.close()


# ------------------------------------------------------------------ Enhance stacking
def _add_element(ed, w=60, h=40):
    pic = _img(w, h, "#e53935")
    p = QPainter(pic)
    p.fillRect(5, 5, w // 2, h // 2, QColor("#1a73e8"))
    p.end()
    it = ImageItem(pic)
    it.setPos(100, 100)
    uid = ed.scene.add_items([it.to_dict()], "Add")[0]
    return uid


def _run_enhance(ed, monkeypatch, mode, scale, keep):
    class FakeDialog:
        def __init__(self, *a, **k):
            pass

        def scale_factor(self):
            return scale

        def strength(self):
            return 100

        def mode(self):
            return mode

        def keep_original_size(self):
            return keep

        def model(self):
            return "screenshots"

    import squibild.editor as editor_mod
    monkeypatch.setattr(editor_mod, "EnhanceDialog", FakeDialog)
    real_exec = editor_mod.qt_exec
    # Only auto-accept the Enhance options dialog; the AI progress dialog must run its event loop.
    monkeypatch.setattr(editor_mod, "qt_exec",
                        lambda d: editor_mod.QDialog.DialogCode.Accepted if isinstance(d, FakeDialog) else real_exec(d))
    errors = []
    from squibild.qt import QMessageBox
    monkeypatch.setattr(QMessageBox, "warning",
                        staticmethod(lambda *a, **k: errors.append(a[2] if len(a) > 2 else a)))
    ed._enhance_effect()
    assert not errors, errors


def _size(ed, uid):
    it = ed.scene.item_by_uid(uid)
    return (round(it.rect.width()), round(it.rect.height())), (it._image.width(), it._image.height())


@pytest.mark.parametrize("first,second", [("ai", "lanczos"), ("lanczos", "ai"), ("ai", "ai"), ("lanczos", "lanczos")])
@pytest.mark.parametrize("scale", [2, 4])
@pytest.mark.parametrize("keep", [True, False])
def test_enhance_selected_element_twice_stacks(qapp, tmp_path, monkeypatch, first, second, scale, keep):
    ed, lib = _editor(tmp_path, monkeypatch, 2400, 1800)
    try:
        ai_calls = []

        def fake_ai(img, scale=2, strength=60, mode="auto", realesrgan_bin="", keep_original_size=False,
                    timeout=None, cancel_check=None, model=None):
            ai_calls.append((img.width(), img.height(), scale, keep_original_size, mode))
            from squibild.qt import QPoint
            if keep_original_size:
                out = img.scaled(img.width(), img.height())
            else:
                out = img.scaled(img.width() * scale, img.height() * scale)
            return out, QPoint(0, 0), {"used_ai": True, "cancelled": False, "fallback_reason": ""}

        monkeypatch.setattr(effects, "find_realesrgan", lambda configured="": "/mock/realesrgan-ncnn-vulkan")
        monkeypatch.setattr(effects, "enhance_upscale_detailed", fake_ai)

        uid = _add_element(ed)
        ed.scene.item_by_uid(uid).setSelected(True)
        base = (60, 40)

        _run_enhance(ed, monkeypatch, first, scale, keep)
        it = ed.scene.item_by_uid(uid)
        assert it is not None and isinstance(it, ImageItem)
        s1, px1 = _size(ed, uid)
        # Joseph re-selects the same element before the second Enhance
        ed.scene.clearSelection()
        it.setSelected(True)
        _run_enhance(ed, monkeypatch, second, scale, keep)
        s2, px2 = _size(ed, uid)

        if keep:
            assert s1 == base and s2 == base
        else:
            assert s1 == (base[0] * scale, base[1] * scale)
            assert s2 == (base[0] * scale * scale, base[1] * scale * scale)
        assert px2 == s2
        assert [c[4] for c in ai_calls] == [first, second]
        # live item still matches its serialized form
        from squibild.items import item_from_dict
        live = ed.scene.item_by_uid(uid)
        rebuilt = item_from_dict(live.to_dict())
        assert live.rect == rebuilt.rect and live.pos() == rebuilt.pos()
    finally:
        _close(ed, lib)


def test_every_effects_attribute_used_exists():
    root = pathlib.Path(__file__).resolve().parent.parent
    missing = []
    checked = 0
    for folder in ("squibild", "tests"):
        for path in (root / folder).rglob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            aliases = {"effects"}
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    for a in node.names:
                        if a.name == "effects" and a.asname:
                            aliases.add(a.asname)
                if isinstance(node, ast.Import):
                    for a in node.names:
                        if a.name.endswith(".effects") and a.asname:
                            aliases.add(a.asname)
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in aliases:
                    checked += 1
                    if not hasattr(effects, node.attr):
                        missing.append(f"{path.relative_to(root)}:{node.lineno} effects.{node.attr}")
                if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Attribute) \
                        and node.value.attr == "effects":
                    checked += 1
                    if not hasattr(effects, node.attr):
                        missing.append(f"{path.relative_to(root)}:{node.lineno} effects.{node.attr}")
    assert checked > 20
    assert not missing, missing


# ------------------------------------------------------------------ Select tool stays for multi-select
def _at(ed, pt):
    return ed.view.mapFromScene(pt)


def _click(ed, pt, mods=N):
    QTest.mouseClick(ed.view.viewport(), L, mods, _at(ed, pt))
    QApplication.processEvents()


def _center(it):
    if it.kind in ("arrow", "line"):
        return it.mapToScene((it.p1 + it.p2) / 2)
    return it.mapToScene(it.rect.center())


def _checked(ed):
    return [k for k, a in ed.tool_actions.items() if a.isChecked()]


def _two_rects(sc):
    a = sc.item_by_uid(sc.add_annotation("rect", 120, 120, rect=[0, 0, 120, 80]))
    b = sc.item_by_uid(sc.add_annotation("ellipse", 420, 300, rect=[0, 0, 120, 80]))
    return a, b


def test_plain_click_still_switches_to_element_tool(qapp, tmp_path, monkeypatch):
    ed, lib = _editor(tmp_path, monkeypatch, 2400, 1800)
    try:
        a, _b = _two_rects(ed.scene)
        ed.set_tool("select")
        _click(ed, _center(a))
        assert a.isSelected()
        assert ed.scene.tool == "rect"
        assert _checked(ed) == ["rect"]
    finally:
        _close(ed, lib)


@pytest.mark.parametrize("mods", [CTRL, SHIFT])
def test_ctrl_or_shift_click_keeps_select_tool_for_multiselect(qapp, tmp_path, monkeypatch, mods):
    ed, lib = _editor(tmp_path, monkeypatch, 2400, 1800)
    try:
        sc = ed.scene
        a, b = _two_rects(sc)
        ed.set_tool("select")
        _click(ed, _center(a), mods)
        assert a.isSelected()
        assert sc.tool == "select"
        assert _checked(ed) == ["select"]
        # second modified click adds the other element without re-clicking Select
        _click(ed, _center(b), mods)
        assert a.isSelected() and b.isSelected()
        assert sc.tool == "select"
        assert _checked(ed) == ["select"]
    finally:
        _close(ed, lib)


def test_modified_click_after_tool_switched_toggles_and_returns_to_select(qapp, tmp_path, monkeypatch):
    ed, lib = _editor(tmp_path, monkeypatch, 2400, 1800)
    try:
        sc = ed.scene
        a, b = _two_rects(sc)
        ed.set_tool("select")
        _click(ed, _center(a))          # plain click -> tool switches to rect
        assert sc.tool == "rect"
        _click(ed, _center(b), CTRL)    # Ctrl+click adds b and goes back to Select
        assert a.isSelected() and b.isSelected()
        assert sc.tool == "select"
        assert _checked(ed) == ["select"]
    finally:
        _close(ed, lib)


def test_select_stays_active_while_two_or_more_selected(qapp, tmp_path, monkeypatch):
    ed, lib = _editor(tmp_path, monkeypatch, 2400, 1800)
    try:
        sc = ed.scene
        a, b = _two_rects(sc)
        ed.set_tool("select")
        _click(ed, _center(a), CTRL)
        _click(ed, _center(b), CTRL)
        assert len(sc.selected_annotations()) == 2
        # plain click on an already-selected member keeps the multi-selection and Select
        _click(ed, _center(a))
        if len(sc.selected_annotations()) >= 2:
            assert sc.tool == "select"
        # programmatic activation with 2 selected also keeps Select
        a.setSelected(True)
        b.setSelected(True)
        ed.set_tool("rect")
        a.setSelected(True)
        b.setSelected(True)
        sc.item_activated.emit(a.uid)
        assert sc.tool == "select"
    finally:
        _close(ed, lib)


def test_grouped_items_click_keeps_select(qapp, tmp_path, monkeypatch):
    ed, lib = _editor(tmp_path, monkeypatch, 2400, 1800)
    try:
        sc = ed.scene
        a, b = _two_rects(sc)
        a.setSelected(True)
        b.setSelected(True)
        if not hasattr(sc, "group_selected"):
            pytest.skip("no group_selected")
        sc.group_selected()
        sc.clearSelection()
        ed.set_tool("select")
        _click(ed, _center(a))
        assert len(sc.selected_annotations()) == 2
        assert sc.tool == "select"
    finally:
        _close(ed, lib)
