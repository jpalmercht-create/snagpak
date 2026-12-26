"""Regression tests for Squibild 5.0.1 fix round (F1-F9)."""
from __future__ import annotations

import pytest
from PyQt6.QtTest import QTest

from squibild.qt import QColor, QImage, QPointF, Qt
from squibild.canvas import CanvasScene, CanvasView
from squibild.config import Settings
from squibild.editor import EditorWidget
from squibild.library import Library


def _make_img(w=300, h=200, color="#ff8800") -> QImage:
    img = QImage(w, h, QImage.Format.Format_ARGB32)
    img.fill(QColor(color))
    return img


def test_f1_manual_canvas_drag_clears_preview_and_selection(qapp):
    """F1: Dragging the canvas right handle or right edge expands the canvas and leaves no blue highlight/selection."""
    sc = CanvasScene(_make_img(300, 200))
    view = CanvasView(sc)
    view.resize(800, 600)
    view.show()
    qapp.processEvents()

    for zoom in (1.0, 0.5, 2.0):
        view.set_zoom(zoom)
        qapp.processEvents()
        w0 = sc.base_image.width()
        vp = view.viewport()
        # Drag right handle
        p1 = view.mapFromScene(QPointF(w0, 100))
        p2 = view.mapFromScene(QPointF(w0 + 80, 100))
        QTest.mousePress(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p1)
        QTest.mouseMove(vp, p2)
        assert sc.preview.isVisible()
        QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p2)
        qapp.processEvents()

        assert sc.base_image.width() > w0
        assert not sc.preview.isVisible()
        assert not sc.preview_label.isVisible()
        assert sc.marquee is None
        assert sc.selectedItems() == []
        assert not sc._edge_highlight.isVisible()
        assert sc._dragging_canvas_handle is None
        assert all(h._start is None and h._current is None for h in sc.handles.values())

    # Drag right edge away from the handle
    view.set_zoom(1.0)
    qapp.processEvents()
    w1 = sc.base_image.width()
    vp = view.viewport()
    p1 = view.mapFromScene(QPointF(w1, 30))
    p2 = view.mapFromScene(QPointF(w1 + 60, 30))
    QTest.mousePress(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p1)
    QTest.mouseMove(vp, p2)
    QTest.mouseRelease(vp, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p2)
    qapp.processEvents()
    assert sc.base_image.width() > w1
    assert not sc.preview.isVisible()
    assert sc.marquee is None
    assert sc.selectedItems() == []
    view.close()


def test_f2_expand_canvas_button_click_adds_100px_each_side(qapp, tmp_path):
    """F2: Clicking the Expand (+100 px) button must expand by 100 px per side (not 0 from clicked(bool))."""
    lib = Library(tmp_path / "lib")
    cid = lib.add_capture(_make_img(200, 150))
    ed = EditorWidget(lib, Settings())
    ed.open_capture(cid)
    ed.show_canvas_bar()
    qapp.processEvents()

    assert ed.scene.base_image.width() == 200
    assert ed.scene.base_image.height() == 150

    ed.canvas_expand_btn.click()
    qapp.processEvents()
    assert ed.scene.base_image.width() == 400
    assert ed.scene.base_image.height() == 350

    ed.canvas_expand_btn.click()
    qapp.processEvents()
    assert ed.scene.base_image.width() == 600
    assert ed.scene.base_image.height() == 550
    ed.shutdown()
