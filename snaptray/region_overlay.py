"""Fullscreen region selector shown over a frozen desktop screenshot (v3.1).

Press, drag and release: the release immediately crops the selected region and
emits it. Escape or a right-click cancels. There is no separate Capture button.
"""
from __future__ import annotations

from PyQt6.QtCore import QPoint, QRect, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QGuiApplication, QImage, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QWidget

MIN_REGION = 4  # logical pixels; smaller drags are treated as accidental clicks


def virtual_desktop_geometry() -> QRect:
    geo = QRect()
    for s in QGuiApplication.screens():
        geo = geo.united(s.geometry())
    return geo


class RegionCaptureOverlay(QWidget):
    region_selected = pyqtSignal(QImage)
    cancelled = pyqtSignal()

    def __init__(self, image: QImage, geometry: QRect | None = None, parent=None):
        super().__init__(parent)
        self.image = QImage(image)
        self._pixmap = QPixmap.fromImage(self.image)
        # No Qt.WindowType.Tool: on GNOME Wayland Tool windows without a visible
        # parent are not mapped fullscreen reliably.
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        geo = geometry if geometry is not None else virtual_desktop_geometry()
        if geo.isValid() and not geo.isEmpty():
            self.setGeometry(geo)
        self._start: QPoint | None = None
        self._current: QPoint | None = None
        self._cursor: QPoint | None = None
        self._done = False

    # ---------------------------------------------------------- geometry
    def selection_rect(self) -> QRect:
        if self._start is None or self._current is None:
            return QRect()
        # Half-open rectangle: dragging from x=100 to x=300 is exactly 200 px wide.
        a, b = self._start, self._current
        x1, x2 = sorted((a.x(), b.x()))
        y1, y2 = sorted((a.y(), b.y()))
        return QRect(x1, y1, x2 - x1, y2 - y1)

    def image_rect_for(self, logical: QRect) -> QRect:
        """Map a widget (logical) rectangle to frozen-image pixels (HiDPI aware)."""
        sx = self.image.width() / max(1, self.width())
        sy = self.image.height() / max(1, self.height())
        r = QRect(int(round(logical.x() * sx)), int(round(logical.y() * sy)),
                  int(round(logical.width() * sx)), int(round(logical.height() * sy)))
        return r.intersected(QRect(0, 0, self.image.width(), self.image.height()))

    def cropped_selection(self) -> QImage:
        return self.image.copy(self.image_rect_for(self.selection_rect()))

    # ---------------------------------------------------------- input
    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.RightButton:
            self.cancel()
            return
        if e.button() == Qt.MouseButton.LeftButton:
            self._start = e.position().toPoint()
            self._current = QPoint(self._start)
            self.update()

    def mouseMoveEvent(self, e):
        self._cursor = e.position().toPoint()
        if self._start is not None:
            self._current = QPoint(self._cursor)
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton or self._start is None:
            return
        self._current = e.position().toPoint()
        sel = self.selection_rect()
        self._start = None
        if sel.width() < MIN_REGION or sel.height() < MIN_REGION:
            self.cancel()
            return
        if self._done:
            return
        self._done = True
        img = self.image.copy(self.image_rect_for(sel))
        self.hide()
        self.close()
        self.region_selected.emit(img)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            self.cancel()
            return
        super().keyPressEvent(e)

    def cancel(self):
        if self._done:
            return
        self._done = True
        self._start = None
        self.hide()
        self.close()
        self.cancelled.emit()

    # ---------------------------------------------------------- painting
    def paintEvent(self, _e):
        p = QPainter(self)
        p.drawPixmap(self.rect(), self._pixmap)
        dim = QColor(0, 0, 0, 110)
        sel = self.selection_rect()
        if sel.isValid() and not sel.isEmpty():
            full = self.rect()
            p.fillRect(QRect(full.left(), full.top(), full.width(), sel.top() - full.top()), dim)
            p.fillRect(QRect(full.left(), sel.bottom() + 1, full.width(), full.bottom() - sel.bottom()), dim)
            p.fillRect(QRect(full.left(), sel.top(), sel.left() - full.left(), sel.height()), dim)
            p.fillRect(QRect(sel.right() + 1, sel.top(), full.right() - sel.right(), sel.height()), dim)
            p.setPen(QPen(QColor("#1a73e8"), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(sel.adjusted(0, 0, -1, -1))
            ir = self.image_rect_for(sel)
            self._draw_label(p, f"{ir.width()} x {ir.height()}", sel.left(), sel.bottom() + 8)
        else:
            p.fillRect(self.rect(), dim)
            if self._cursor is not None:
                p.setPen(QPen(QColor(255, 255, 255, 170), 1, Qt.PenStyle.DashLine))
                p.drawLine(0, self._cursor.y(), self.width(), self._cursor.y())
                p.drawLine(self._cursor.x(), 0, self._cursor.x(), self.height())
            self._draw_label(p, "Drag to select a region - release to capture - Esc to cancel",
                             24, 24)
        p.end()

    def _draw_label(self, p: QPainter, text: str, x: int, y: int):
        f = QFont("DejaVu Sans")
        f.setPixelSize(13)
        f.setBold(True)
        p.setFont(f)
        fm = p.fontMetrics()
        w, h = fm.horizontalAdvance(text) + 14, fm.height() + 6
        if y + h > self.height():
            y = max(0, y - h - 16)
        x = max(0, min(x, self.width() - w))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(26, 115, 232, 230))
        p.drawRoundedRect(QRect(x, y, w, h), 4, 4)
        p.setPen(QColor("white"))
        p.drawText(QRect(x, y, w, h), int(Qt.AlignmentFlag.AlignCenter), text)
