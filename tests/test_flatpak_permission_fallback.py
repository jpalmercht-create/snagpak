"""Sandbox-safe (Flatpak) fallback: when the portal screenshot permission cannot be
stored and the portal refuses the silent grab (response code 2), SnapTray briefly
shows its window so GNOME's one-time permission dialog can appear, then retries."""
from __future__ import annotations

import pytest
from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from snaptray import capture as cap
from snaptray.capture import CaptureCancelled, CaptureError
from snaptray.config import Settings
from snaptray.library import Library
from snaptray.main_window import MainWindow


def picture():
    im = QImage(80, 60, QImage.Format.Format_ARGB32)
    im.fill(QColor("#336699"))
    for y in range(0, 30):
        for x in range(0, 80):
            im.setPixelColor(x, y, QColor("#ffffff"))
    return im


class SandboxPortal:
    """Portal that refuses silent grabs until the permission dialog is answered.

    While the window is hidden the dialog cannot be shown (code 2). Once the window
    is focused, the user answers it (``answer``: 'allow', 'deny', 'cancel')."""
    def __init__(self, win, answer="allow"):
        self.win = win
        self.answer = answer
        self.granted = False
        self.calls = []

    def available(self):
        return True

    def capture(self, mode, interactive=None, timeout_ms=None):
        visible = self.win.isVisible()
        self.calls.append((mode, interactive, timeout_ms, visible))
        if self.granted:
            return picture()
        if not visible:
            raise CaptureError("portal response code 2")
        if self.answer == "allow":
            self.granted = True
            return picture()
        if self.answer == "cancel":
            raise CaptureCancelled("cancelled")
        raise CaptureError("portal response code 2")


class NoQt:
    def capture(self, mode):
        return QImage()


@pytest.fixture
def win(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("SNAPTRAY_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cap.time, "sleep", lambda s: None)
    monkeypatch.setattr(cap.shutil, "which", lambda n: None)
    monkeypatch.setattr(cap, "QtScreenBackend", NoQt)
    monkeypatch.setattr(QTimer, "singleShot",
                        staticmethod(lambda ms, fn: fn() if callable(fn) and ms >= 300 else None))
    w = MainWindow(Library(tmp_path / "lib"), Settings())
    w.resize(900, 600)
    yield w
    w.editor.shutdown()
    w.close()
    w.deleteLater()
    qapp.processEvents()


def attach(w, portal):
    w.engine = cap.CaptureEngine(backends={"portal": portal})
    interactive = []
    w.engine.capture = lambda mode: interactive.append(mode) or picture()
    return interactive


def run(w):
    w.capture("region", 0)
    QApplication.processEvents()


def test_sandboxed_first_capture_shows_window_and_retries_once(win, monkeypatch):
    w = win
    monkeypatch.setattr(cap, "ensure_portal_screenshot_permission", lambda app_id="snaptray": False)
    portal = SandboxPortal(w, "allow")
    interactive = attach(w, portal)
    run(w)
    assert len(portal.calls) == 3
    assert portal.calls[0][:3] == ("fullscreen", False, None) and portal.calls[0][3] is False
    mode, interactive_flag, timeout, visible = portal.calls[2]
    assert (mode, interactive_flag, timeout, visible) == ("fullscreen", False, 30_000, True)
    assert interactive == []                       # GNOME's interactive UI never opened
    ov = w._region_overlay
    assert ov is not None and not w.isVisible()    # window hidden again for the overlay
    ov.region_selected.emit(picture())
    QApplication.processEvents()
    assert w.editor.current_id is not None


def test_sandboxed_after_grant_needs_no_window(win, monkeypatch):
    w = win
    monkeypatch.setattr(cap, "ensure_portal_screenshot_permission", lambda app_id="snaptray": False)
    portal = SandboxPortal(w, "allow")
    portal.granted = True
    attach(w, portal)
    run(w)
    assert len(portal.calls) == 1
    assert w._region_overlay is not None
    w._region_overlay.cancelled.emit()
    QApplication.processEvents()


def test_sandboxed_user_denies_falls_back_with_window_hidden(win, monkeypatch):
    w = win
    monkeypatch.setattr(cap, "ensure_portal_screenshot_permission", lambda app_id="snaptray": False)
    portal = SandboxPortal(w, "deny")
    interactive = attach(w, portal)
    run(w)
    assert len(portal.calls) == 3                 # retried exactly once
    assert interactive == ["region"]
    assert w.isVisible()


def test_sandboxed_user_cancels_dialog_does_not_crash(win, monkeypatch):
    w = win
    monkeypatch.setattr(cap, "ensure_portal_screenshot_permission", lambda app_id="snaptray": False)
    portal = SandboxPortal(w, "cancel")
    interactive = attach(w, portal)
    run(w)
    assert len(portal.calls) == 3
    assert interactive == ["region"]


def test_sandboxed_cancel_of_overlay_keeps_hidden_window_hidden(win, monkeypatch):
    w = win
    monkeypatch.setattr(cap, "ensure_portal_screenshot_permission", lambda app_id="snaptray": False)
    portal = SandboxPortal(w, "allow")
    attach(w, portal)
    run(w)
    w._region_overlay.cancelled.emit()
    QApplication.processEvents()
    assert not w.isVisible()


def test_non_sandboxed_permission_grant_unchanged(win, monkeypatch):
    """Outside the sandbox the permission store works: no extra retry, window stays hidden."""
    w = win
    flag = {"granted": False}

    def grant(app_id="snaptray"):
        flag["granted"] = True
        return True
    monkeypatch.setattr(cap, "ensure_portal_screenshot_permission", grant)

    class Portal(SandboxPortal):
        def capture(self, mode, interactive=None, timeout_ms=None):
            self.calls.append((mode, interactive, timeout_ms, self.win.isVisible()))
            if not flag["granted"]:
                raise CaptureError("portal response code 2")
            return picture()
    portal = Portal(w)
    attach(w, portal)
    run(w)
    assert len(portal.calls) == 2
    assert all(c[3] is False for c in portal.calls)
    assert w._region_overlay is not None
    w._region_overlay.cancelled.emit()
    QApplication.processEvents()


def test_other_portal_errors_do_not_trigger_prompt(win, monkeypatch):
    w = win
    monkeypatch.setattr(cap, "ensure_portal_screenshot_permission", lambda app_id="snaptray": False)

    class Portal(SandboxPortal):
        def capture(self, mode, interactive=None, timeout_ms=None):
            self.calls.append((mode, interactive, timeout_ms, self.win.isVisible()))
            raise CaptureError("portal did not answer (timeout)")
    portal = Portal(w)
    interactive = attach(w, portal)
    run(w)
    assert len(portal.calls) == 2
    assert interactive == ["region"]
