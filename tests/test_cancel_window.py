"""Cancelling a capture (Esc) must not open, raise or refocus the SnapTray window."""
from __future__ import annotations

import pytest
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from snaptray.capture import CaptureCancelled
from snaptray.config import Settings
from snaptray.library import Library
from snaptray.main_window import MainWindow


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def picture():
    im = QImage(320, 200, QImage.Format.Format_ARGB32)
    im.fill(QColor("#336699"))
    for y in range(100):
        for x in range(320):
            im.setPixelColor(x, y, QColor("#ffffff"))
    return im


@pytest.fixture
def win(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("SNAPTRAY_DATA_DIR", str(tmp_path))
    w = MainWindow(Library(tmp_path / "lib"), Settings())
    w.resize(1000, 700)
    monkeypatch.setattr("snaptray.main_window.grab_fullscreen_silent", lambda eng: (picture(), "portal"))
    yield w
    w.editor.shutdown()
    w.close()
    w.deleteLater()
    qapp.processEvents()


def run_capture_now(w, monkeypatch):
    """Start capture and run the delayed _do_capture immediately."""
    from PyQt6.QtCore import QTimer
    monkeypatch.setattr(QTimer, "singleShot", staticmethod(lambda ms, fn: fn() if callable(fn) and ms >= 300 else None))
    w.capture("region", 0)
    QApplication.processEvents()


def spy_focus_calls(w, monkeypatch):
    calls = []
    for name in ("raise_", "activateWindow", "showNormal"):
        orig = getattr(w, name)
        def make(n, o):
            def f(*a, **k):
                calls.append(n)
                return o(*a, **k)
            return f
        monkeypatch.setattr(w, name, make(name, orig))
    return calls


def test_fresh_capture_cancel_does_not_show_window(win, qapp, monkeypatch):
    w = win
    w.quit_when_capture_cancelled_hidden = True
    assert not w.isVisible()
    run_capture_now(w, monkeypatch)
    ov = w._region_overlay
    assert ov is not None
    calls = spy_focus_calls(w, monkeypatch)
    ov.cancel()
    qapp.processEvents()
    assert not w.isVisible()
    assert calls == []


def test_background_ipc_cancel_does_not_raise_or_activate(win, qapp, monkeypatch):
    w = win
    w.show()
    qapp.processEvents()
    assert w.isVisible()
    # Simulate SnapTray being in the background (not the active window).
    monkeypatch.setattr(w, "isActiveWindow", lambda: False)
    run_capture_now(w, monkeypatch)
    assert not w.isVisible()  # hidden for the grab
    ov = w._region_overlay
    assert ov is not None
    calls = spy_focus_calls(w, monkeypatch)
    ov.cancel()
    qapp.processEvents()
    assert w.isVisible()          # restored because it was visible before
    assert calls == []            # but never raised / activated


def test_hidden_running_window_stays_hidden_on_cancel(win, qapp, monkeypatch):
    w = win
    assert not w.isVisible()
    run_capture_now(w, monkeypatch)
    ov = w._region_overlay
    ov.cancel()
    qapp.processEvents()
    assert not w.isVisible()


def test_minimized_window_stays_minimized_on_cancel(win, qapp, monkeypatch):
    w = win
    w.showMinimized()
    qapp.processEvents()
    run_capture_now(w, monkeypatch)
    ov = w._region_overlay
    calls = spy_focus_calls(w, monkeypatch)
    ov.cancel()
    qapp.processEvents()
    assert w.isMinimized()
    assert "activateWindow" not in calls and "raise_" not in calls


def test_successful_region_capture_still_shows_window(win, qapp, monkeypatch):
    w = win
    run_capture_now(w, monkeypatch)
    ov = w._region_overlay
    ov.region_selected.emit(picture())
    qapp.processEvents()
    assert w.isVisible()


def test_interactive_cancel_does_not_show_hidden_window(win, qapp, monkeypatch):
    w = win
    monkeypatch.setattr("snaptray.main_window.grab_fullscreen_silent", lambda eng: (None, None))

    def cancelled(mode):
        raise CaptureCancelled("cancelled")
    monkeypatch.setattr(w.engine, "capture", cancelled)
    run_capture_now(w, monkeypatch)
    qapp.processEvents()
    assert not w.isVisible()
