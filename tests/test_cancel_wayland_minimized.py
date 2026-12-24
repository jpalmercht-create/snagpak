"""Esc during a capture must not reopen a minimized / background SnapTray on GNOME Wayland.

On GNOME Wayland a minimized window still reports isVisible() == True,
isMinimized() == False and isExposed() == True; only isActiveWindow() is False.
"""
from __future__ import annotations

import pytest
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication

from snaptray.config import Settings
from snaptray.library import Library
from snaptray.main_window import MainWindow

from test_cancel_window import picture, spy_focus_calls


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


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


def wayland(w, monkeypatch, active: bool):
    monkeypatch.setattr(w, "_on_wayland", lambda: True)
    monkeypatch.setattr(w, "isActiveWindow", lambda: active)


def spy_hide_show(w, monkeypatch):
    calls = []
    for name in ("hide", "show", "showMinimized"):
        orig = getattr(w, name)
        def make(n, o):
            def f(*a, **k):
                calls.append(n)
                return o(*a, **k)
            return f
        monkeypatch.setattr(w, name, make(name, orig))
    return calls


def run_capture_now(w, monkeypatch, mode="region"):
    monkeypatch.setattr(QTimer, "singleShot", staticmethod(lambda ms, fn: fn() if callable(fn) and ms >= 300 else None))
    w.capture(mode, 0)
    QApplication.processEvents()


def test_wayland_minimized_window_is_not_hidden_and_not_reshown_on_escape(win, qapp, monkeypatch):
    w = win
    w.show()
    qapp.processEvents()
    # GNOME Wayland minimized: visible, not minimized, not active.
    wayland(w, monkeypatch, active=False)
    calls = spy_hide_show(w, monkeypatch)
    run_capture_now(w, monkeypatch)
    ov = w._region_overlay
    assert ov is not None
    assert "hide" not in calls            # surface kept, so it stays minimized
    assert w.isVisible()
    ov.cancel()                           # Esc
    qapp.processEvents()
    assert "show" not in calls and "showMinimized" not in calls
    assert w.isVisible()


def test_wayland_background_window_not_brought_forward_on_escape(win, qapp, monkeypatch):
    w = win
    w.show()
    qapp.processEvents()
    wayland(w, monkeypatch, active=False)
    focus = spy_focus_calls(w, monkeypatch)
    calls = spy_hide_show(w, monkeypatch)
    run_capture_now(w, monkeypatch)
    w._region_overlay.cancel()
    qapp.processEvents()
    assert "show" not in calls
    assert focus == []


def test_wayland_active_window_still_hidden_and_restored_on_escape(win, qapp, monkeypatch):
    w = win
    w.show()
    qapp.processEvents()
    wayland(w, monkeypatch, active=True)
    run_capture_now(w, monkeypatch)
    assert not w.isVisible()              # hidden so it is not in the screenshot
    w._region_overlay.cancel()
    qapp.processEvents()
    assert w.isVisible()


def test_wayland_hidden_window_stays_hidden_on_escape(win, qapp, monkeypatch):
    w = win
    assert not w.isVisible()
    wayland(w, monkeypatch, active=False)
    run_capture_now(w, monkeypatch)
    w._region_overlay.cancel()
    qapp.processEvents()
    assert not w.isVisible()


def test_wayland_inactive_interactive_cancel_does_not_show(win, qapp, monkeypatch):
    from snaptray.capture import CaptureCancelled
    w = win
    w.show()
    qapp.processEvents()
    wayland(w, monkeypatch, active=False)
    monkeypatch.setattr("snaptray.main_window.grab_fullscreen_silent", lambda eng: (None, None))

    def cancelled(mode):
        raise CaptureCancelled("cancelled")
    monkeypatch.setattr(w.engine, "capture", cancelled)
    calls = spy_hide_show(w, monkeypatch)
    run_capture_now(w, monkeypatch)
    qapp.processEvents()
    assert "hide" not in calls and "show" not in calls
    assert w.isVisible()


def test_wayland_success_after_minimized_still_opens_window(win, qapp, monkeypatch):
    w = win
    w.show()
    qapp.processEvents()
    wayland(w, monkeypatch, active=False)
    run_capture_now(w, monkeypatch)
    w._region_overlay.region_selected.emit(picture())
    qapp.processEvents()
    assert w.isVisible()


def test_x11_background_window_behaviour_unchanged(win, qapp, monkeypatch):
    w = win
    w.show()
    qapp.processEvents()
    monkeypatch.setattr(w, "_on_wayland", lambda: False)
    monkeypatch.setattr(w, "isActiveWindow", lambda: False)
    run_capture_now(w, monkeypatch)
    assert not w.isVisible()              # hidden for the grab, as before
    w._region_overlay.cancel()
    qapp.processEvents()
    assert w.isVisible()                  # restored without raising, as before
