"""Phase B tests: #6 Higher zoom (6400%) + pixel grid, #7 High-contrast scrollbars,
#8 Brush/eraser size preview, #12 Edit Canvas (Crop to content, Expand +100px, Custom size),
#14 Cutout With gap / No gap, #23 Paste larger than canvas popup."""
from __future__ import annotations

import pytest
from squibild.qt import QApplication, QColor, QImage, QPainter, QPointF, Qt
from squibild.canvas import CanvasScene, CanvasView, copy_image_to_clipboard
from squibild.config import Settings
from squibild.editor import EditorWidget
from squibild.library import Library


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def _img(w=100, h=80, color="#1E88E5") -> QImage:
    im = QImage(w, h, QImage.Format.Format_ARGB32)
    im.fill(QColor(color))
    return im


def test_6_zoom_up_to_6400_and_fast_transform(qapp):
    sc = CanvasScene(_img(64, 64))
    view = CanvasView(sc)
    view.set_zoom(32.0)
    assert view.zoom() == pytest.approx(32.0)
    assert sc.pixmap_item.transformationMode() == Qt.TransformationMode.FastTransformation
    view.set_zoom(64.0)
    assert view.zoom() == pytest.approx(64.0)
    view.set_zoom(100.0)
    assert view.zoom() == pytest.approx(64.0)
    view.set_zoom(1.0)
    assert sc.pixmap_item.transformationMode() == Qt.TransformationMode.SmoothTransformation


def test_7_high_contrast_scrollbars_styled(qapp):
    view = CanvasView(CanvasScene(_img()))
    ss = view.verticalScrollBar().styleSheet() + view.horizontalScrollBar().styleSheet()
    assert "QScrollBar::handle" in ss and "#4fc3f7" in ss


def test_8_brush_and_eraser_cursor_preview_renders(qapp):
    sc = CanvasScene(_img(100, 100))
    view = CanvasView(sc)
    view.resize(200, 200)
    sc.set_tool("draw")
    view._cursor_scene_pos = QPointF(50, 50)
    buf = QImage(200, 200, QImage.Format.Format_ARGB32)
    buf.fill(QColor("white"))
    p = QPainter(buf)
    view.drawForeground(p, sc.doc_rect())
    p.end()
    sc.set_tool("erase")
    p2 = QPainter(buf)
    view.drawForeground(p2, sc.doc_rect())
    p2.end()


def test_12_edit_canvas_crop_to_content_and_expand_100px(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("SQUIBILD_DATA_DIR", str(tmp_path))
    lib = Library(tmp_path / "lib")
    im = QImage(160, 120, QImage.Format.Format_ARGB32)
    im.fill(QColor(0, 0, 0, 0))
    p = QPainter(im)
    p.fillRect(50, 40, 60, 40, QColor("#E53935"))
    p.end()
    cid = lib.add_capture(im)
    ed = EditorWidget(lib, Settings())
    ed.open_capture(cid)
    sc = ed.scene

    ed.crop_canvas_to_content()
    assert sc.base_image.width() == 60 and sc.base_image.height() == 40

    ed.expand_canvas_preset()
    assert sc.base_image.width() == 260 and sc.base_image.height() == 240
    ed.expand_canvas_preset()
    assert sc.base_image.width() == 460 and sc.base_image.height() == 440
    ed.shutdown()


def test_14_cutout_with_gap_vs_no_gap(qapp):
    sc1 = CanvasScene(_img(200, 100, "#43A047"))
    sc1.apply_cut_out("horizontal", 30, 60, "smooth", gap=False)
    assert sc1.base_image.height() == 70

    sc2 = CanvasScene(_img(200, 100, "#43A047"))
    sc2.apply_cut_out("horizontal", 30, 60, "smooth", gap=True, gap_px=12)
    assert sc2.base_image.height() == 82
    assert sc2.base_image.pixelColor(100, 35).alpha() == 0
    assert sc2.base_image.pixelColor(100, 10).alpha() == 255
    assert sc2.base_image.pixelColor(100, 60).alpha() == 255


def test_23_paste_larger_than_canvas_yes_and_no(qapp, monkeypatch):
    sc = CanvasScene(_img(100, 100, "#ffffff"))
    big = _img(250, 180, "#E53935")
    copy_image_to_clipboard(big)
    asked = []
    monkeypatch.setattr(sc, "confirm_expand_on_paste", lambda iw, ih, cw, ch: (asked.append((iw, ih, cw, ch)) or True))
    uid = sc.paste_from_clipboard()
    assert uid is not None
    assert asked == [(250, 180, 100, 100)]
    assert sc.base_image.width() == 250 and sc.base_image.height() == 180

    sc2 = CanvasScene(_img(100, 100, "#ffffff"))
    copy_image_to_clipboard(big)
    monkeypatch.setattr(sc2, "confirm_expand_on_paste", lambda iw, ih, cw, ch: False)
    uid2 = sc2.paste_from_clipboard()
    assert uid2 is not None
    assert sc2.base_image.width() == 100 and sc2.base_image.height() == 100
