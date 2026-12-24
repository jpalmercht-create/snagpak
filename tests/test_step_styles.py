"""Step numbering styles: 1, 2, 3 / A, B, C / a, b, c / I, II, III / i, ii, iii."""
import pytest
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QImage
from PyQt6.QtWidgets import QComboBox, QLabel, QLayout, QToolBar

from snaptray.config import Settings
from snaptray.items import STEP_STYLE_LABELS, format_step_label
from snaptray.library import Library
from snaptray.main_window import MainWindow

EXPECTED_OPTIONS = ["1, 2, 3", "A, B, C", "a, b, c", "I, II, III", "i, ii, iii"]
STYLE_KEYS = ["numbers", "upper_alpha", "lower_alpha", "upper_roman", "lower_roman"]


@pytest.mark.parametrize("n,expected", list(enumerate(
    ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10"], start=1)))
def test_format_numbers(n, expected):
    assert format_step_label(n, "numbers") == expected
    assert format_step_label(n) == expected


@pytest.mark.parametrize("style,seq", [
    ("upper_alpha", ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J"]),
    ("lower_alpha", ["a", "b", "c", "d", "e", "f", "g", "h", "i", "j"]),
])
def test_format_alpha(style, seq):
    assert [format_step_label(n, style) for n in range(1, 11)] == seq
    assert format_step_label(26, style) == seq[0].replace(seq[0], "Z" if style == "upper_alpha" else "z")
    assert format_step_label(27, style) == ("AA" if style == "upper_alpha" else "aa")
    assert format_step_label(28, style) == ("AB" if style == "upper_alpha" else "ab")
    assert format_step_label(52, style) == ("AZ" if style == "upper_alpha" else "az")
    assert format_step_label(53, style) == ("BA" if style == "upper_alpha" else "ba")
    assert format_step_label(702, style) == ("ZZ" if style == "upper_alpha" else "zz")
    assert format_step_label(703, style) == ("AAA" if style == "upper_alpha" else "aaa")


@pytest.mark.parametrize("style,seq", [
    ("upper_roman", ["I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX", "X"]),
    ("lower_roman", ["i", "ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x"]),
])
def test_format_roman(style, seq):
    assert [format_step_label(n, style) for n in range(1, 11)] == seq
    low = style == "lower_roman"
    for n, exp in [(4, "IV"), (9, "IX"), (14, "XIV"), (40, "XL"), (49, "XLIX"), (90, "XC"),
                   (1994, "MCMXCIV"), (3999, "MMMCMXCIX")]:
        assert format_step_label(n, style) == (exp.lower() if low else exp)
    assert format_step_label(4000, style) == "4000"


def test_format_unknown_style_falls_back_to_numbers():
    assert format_step_label(7, "bogus") == "7"


@pytest.fixture
def win(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("SNAPTRAY_DATA_DIR", str(tmp_path / "data"))
    lib = Library(tmp_path / "lib")
    w = MainWindow(lib, Settings())
    w.resize(1460, 920)
    w.show()
    cid = lib.add_capture(QImage(900, 600, QImage.Format.Format_ARGB32_Premultiplied))
    w.editor.open_capture(cid)
    w.editor.set_tool("step")
    qapp.processEvents()
    yield w
    w.editor.shutdown()
    w.close()
    lib.close()


def _place(win, qapp, x, y):
    # same path as a canvas click with the Step tool (CanvasScene.new_item_dict + add_items)
    win.editor.scene.add_annotation("step", x, y)
    qapp.processEvents()


def _step_texts(scene):
    steps = [i for i in scene.annotation_items() if i.kind == "step"]
    return [s.text for s in sorted(steps, key=lambda s: s.number)]


def _choose_style(win, key):
    combo = win.editor.step_style_combo
    combo.setCurrentIndex(combo.findData(key))


def test_dropdown_is_first_control_on_step_toolbar(win):
    ed = win.editor
    page = ed._ctx_pages["step"]
    assert ed.context_stack.currentWidget() is page
    combo = ed.step_style_combo
    assert isinstance(combo, QComboBox)
    assert [combo.itemText(i) for i in range(combo.count())] == EXPECTED_OPTIONS
    assert [combo.itemData(i) for i in range(combo.count())] == STYLE_KEYS
    assert combo.currentData() == "numbers"
    lay = page.layout()
    widgets = [lay.itemAt(i).widget() for i in range(lay.count()) if lay.itemAt(i).widget() is not None]
    assert isinstance(widgets[0], QLabel) and widgets[0].text() == "<b>Step</b>"
    # very first control after the "Step" label
    assert widgets[2] is combo
    assert combo.x() < ed.step_shape_combo.x()


@pytest.mark.parametrize("style,expected", [
    ("numbers", ["1", "2", "3", "4"]),
    ("upper_alpha", ["A", "B", "C", "D"]),
    ("lower_alpha", ["a", "b", "c", "d"]),
    ("upper_roman", ["I", "II", "III", "IV"]),
    ("lower_roman", ["i", "ii", "iii", "iv"]),
])
def test_placing_steps_uses_selected_style(win, qapp, style, expected):
    sc = win.editor.scene
    _choose_style(win, style)
    for i in range(4):
        _place(win, qapp, 80 + i * 90, 120)
    assert _step_texts(sc) == expected


@pytest.mark.parametrize("style,first,seq", [
    ("numbers", "1", ["1", "2"]),
    ("upper_alpha", "A", ["A", "B"]),
    ("lower_alpha", "a", ["a", "b"]),
    ("upper_roman", "I", ["I", "II"]),
    ("lower_roman", "i", ["i", "ii"]),
])
def test_reset_step_counter_respects_style(win, qapp, style, first, seq):
    ed = win.editor
    sc = ed.scene
    _choose_style(win, style)
    for i in range(3):
        _place(win, qapp, 80 + i * 90, 120)
    assert sc.step_counter == 4
    msgs = []
    ed.status.connect(msgs.append)
    ed.act_reset_steps.trigger()
    assert sc.step_counter == 1
    assert msgs and msgs[-1] == f"Step counter reset to {first}"
    _place(win, qapp, 80, 300)
    _place(win, qapp, 170, 300)
    new = [i.text for i in sorted((i for i in sc.annotation_items() if i.kind == "step"),
                                  key=lambda s: (s.pos().y(), s.pos().x()))][-2:]
    assert new == seq


def test_switching_style_keeps_existing_steps_and_counter(win, qapp):
    sc = win.editor.scene
    _place(win, qapp, 80, 120)
    _place(win, qapp, 170, 120)
    _choose_style(win, "upper_roman")
    _place(win, qapp, 260, 120)
    assert _step_texts(sc) == ["1", "2", "III"]


def test_style_persists_in_settings(win, qapp, tmp_path):
    ed = win.editor
    assert Settings().step_number_style == "numbers"
    _choose_style(win, "lower_roman")
    assert ed.settings.step_number_style == "lower_roman"
    assert Settings.load().step_number_style == "lower_roman"
    assert sc_style(ed) == "lower_roman"


def sc_style(ed):
    return ed.scene.defaults.get("step_number_style")


def test_styled_steps_survive_serialization_undo_and_text_edit(win, qapp):
    ed = win.editor
    sc = ed.scene
    _choose_style(win, "upper_roman")
    for i in range(3):
        _place(win, qapp, 80 + i * 90, 120)
    data = sc.elements()
    assert [d["text"] for d in sorted(data, key=lambda d: d["number"])] == ["I", "II", "III"]
    sc.undo_stack.undo()
    assert _step_texts(sc) == ["I", "II"]
    assert sc.step_counter == 3
    sc.undo_stack.redo()
    assert _step_texts(sc) == ["I", "II", "III"]
    from snaptray.items import item_from_dict
    restored = [item_from_dict(d).text for d in sorted(data, key=lambda d: d["number"])]
    assert restored == ["I", "II", "III"]
    # inline / toolbar text edits still work on styled steps
    st = [i for i in sc.annotation_items() if i.kind == "step" and i.text == "II"][0]
    sc.clearSelection()
    st.setSelected(True)
    ed._sync_step_text_field()
    assert ed.step_text_edit.text() == "II"
    ed.step_text_edit.setText("B2")
    ed._on_step_text_edited("B2")
    assert st.text == "B2"


@pytest.mark.parametrize("shape", ["circle", "square", "rounded_square", "diamond", "hexagon"])
def test_long_roman_labels_fit_inside_badge(qapp, shape):
    from PyQt6.QtGui import QFont, QFontMetricsF, QPainter
    from snaptray.items import StepItem
    from PyQt6.QtCore import QRectF
    for label in ["III", "VIII", "XVIII", "MMMCMXCIX"]:
        it = StepItem(QRectF(0, 0, 38, 38), 1)
        it.step_shape = shape
        it.text = label
        img = QImage(60, 60, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        p = QPainter(img)
        p.translate(11, 11)
        it.paint_content(p)
        p.end()
        # nothing drawn outside the badge rect (+1px tolerance)
        for y in range(60):
            for x in range(60):
                if not (10 <= x <= 50 and 10 <= y <= 50):
                    assert QImage_alpha(img, x, y) == 0, (shape, label, x, y)


def QImage_alpha(img, x, y):
    return img.pixelColor(x, y).alpha()
