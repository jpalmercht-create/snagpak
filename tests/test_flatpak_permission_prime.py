"""Flatpak first-capture permission prime: inside Flatpak, GNOME only shows its
one-time "Allow SnapTray to take screenshots?" dialog while SnapTray is the focused
app. So the very first silent capture asks the portal BEFORE the window is hidden,
while SnapTray is still visible and focused, then discards that frame, hides, and
grabs cleanly. Later captures skip the prime."""
from __future__ import annotations

import json

import pytest
from PyQt6.QtCore import QTimer
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from snaptray import capture as cap
from snaptray import main_window as mw
from snaptray.capture import CaptureCancelled, CaptureError
from snaptray.config import Settings
from snaptray.library import Library
from snaptray.main_window import MainWindow


def picture(color="#336699"):
    im = QImage(80, 60, QImage.Format.Format_ARGB32)
    im.fill(QColor(color))
    for y in range(0, 30):
        for x in range(0, 80):
            im.setPixelColor(x, y, QColor("#ffffff"))
    return im


def same(a, b):
    return a.size() == b.size() and all(
        a.pixelColor(x, y) == b.pixelColor(x, y) for x in range(a.width()) for y in range(a.height()))


class FlatpakPortal:
    """Portal that refuses silent grabs while hidden until the user allows the dialog.

    events records ("portal", timeout, visible) for portal calls and "hide"
    when the window is hidden, so tests can check ordering."""
    def __init__(self, win, answer="allow", events=None):
        self.win = win
        self.answer = answer
        self.granted = False
        self.calls = []
        self.events = events if events is not None else []

    def available(self):
        return True

    def capture(self, mode, interactive=None, timeout_ms=None):
        visible = self.win.isVisible()
        self.calls.append((mode, interactive, timeout_ms, visible))
        self.events.append(("portal", timeout_ms, visible))
        if self.granted:
            return picture("#336699")          # clean frame, window hidden
        if not visible:
            raise CaptureError("portal response code 2")
        if self.answer == "allow":
            self.granted = True
            return picture("#aa2200")          # priming frame (SnapTray visible in it)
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
    # Inside the sandbox the PermissionStore cannot be written.
    monkeypatch.setattr(cap, "ensure_portal_screenshot_permission", lambda app_id="snaptray": False)
    monkeypatch.setattr(QTimer, "singleShot",
                        staticmethod(lambda ms, fn: fn() if callable(fn) and ms >= 300 else None))
    w = MainWindow(Library(tmp_path / "lib"), Settings())
    w.resize(900, 600)
    w.show()
    qapp.processEvents()
    yield w
    w.editor.shutdown()
    w.close()
    w.deleteLater()
    qapp.processEvents()


def as_flatpak(monkeypatch, value=True):
    monkeypatch.setattr(mw, "is_flatpak", lambda: value)


def attach(w, portal):
    w.engine = cap.CaptureEngine(backends={"portal": portal})
    interactive = []

    def engine_capture(mode):
        interactive.append(mode)
        return picture()
    w.engine.capture = engine_capture
    return interactive


def spy_hide(w, events):
    orig = w.hide

    def hide():
        events.append("hide")
        return orig()
    w.hide = hide


def run(w, mode="region"):
    w.capture(mode, 0)
    QApplication.processEvents()


def saved_flag(tmp_path):
    return json.loads((tmp_path / "settings.json").read_text()).get("flatpak_portal_granted")


def test_is_flatpak_checks_flatpak_info(monkeypatch):
    monkeypatch.setattr(cap.os.path, "exists", lambda p: p == "/.flatpak-info")
    assert cap.is_flatpak() is True
    monkeypatch.setattr(cap.os.path, "exists", lambda p: False)
    assert cap.is_flatpak() is False


def test_flatpak_first_capture_primes_before_hide(win, monkeypatch, tmp_path):
    w = win
    as_flatpak(monkeypatch)
    events = []
    portal = FlatpakPortal(w, "allow", events)
    interactive = attach(w, portal)
    spy_hide(w, events)
    assert w.isVisible()
    run(w)
    # Prime happened first, while visible, with the long timeout.
    assert events[0] == ("portal", 30_000, True)
    assert events[1] == "hide"
    assert portal.calls[0] == ("fullscreen", False, 30_000, True)
    # Then the clean silent grab while hidden.
    assert len(portal.calls) == 2
    assert portal.calls[1][3] is False
    assert interactive == []
    assert w.settings.flatpak_portal_granted is True
    assert saved_flag(tmp_path) is True
    ov = w._region_overlay
    assert ov is not None and not w.isVisible()
    # The priming frame (with SnapTray in it) was discarded; the overlay uses the clean frame.
    assert same(ov.image, picture("#336699"))
    assert not same(ov.image, picture("#aa2200"))
    ov.region_selected.emit(picture())
    QApplication.processEvents()
    assert w.editor.current_id is not None


def test_flatpak_subsequent_capture_skips_prime(win, monkeypatch):
    w = win
    as_flatpak(monkeypatch)
    w.settings.flatpak_portal_granted = True
    events = []
    portal = FlatpakPortal(w, "allow", events)
    portal.granted = True
    attach(w, portal)
    spy_hide(w, events)
    run(w)
    assert events[0] == "hide"
    assert len(portal.calls) == 1
    assert portal.calls[0][3] is False
    assert all(e[1] != 30_000 for e in events if isinstance(e, tuple))
    assert w._region_overlay is not None
    w._region_overlay.cancelled.emit()
    QApplication.processEvents()


def test_flatpak_after_first_capture_second_capture_skips_prime(win, monkeypatch):
    w = win
    as_flatpak(monkeypatch)
    portal = FlatpakPortal(w, "allow")
    attach(w, portal)
    run(w)
    assert len(portal.calls) == 2
    w._region_overlay.cancelled.emit()
    QApplication.processEvents()
    w.show()
    QApplication.processEvents()
    run(w)
    assert len(portal.calls) == 3
    assert portal.calls[2][3] is False
    assert w._region_overlay is not None
    w._region_overlay.cancelled.emit()
    QApplication.processEvents()


def test_flatpak_cancel_of_allow_dialog_cancels_cleanly(win, monkeypatch, tmp_path):
    w = win
    as_flatpak(monkeypatch)
    events = []
    portal = FlatpakPortal(w, "cancel", events)
    interactive = attach(w, portal)
    spy_hide(w, events)
    run(w)
    assert len(portal.calls) == 1                    # no grab after the cancel
    assert interactive == []                         # GNOME's interactive tool never opened
    assert getattr(w, "_region_overlay", None) is None
    assert w.settings.flatpak_portal_granted is False
    assert w.isVisible()                             # window restored as before the capture


def test_flatpak_hidden_window_does_not_prime(win, monkeypatch):
    """Fresh --capture launch: window never shown, so there is no focused window to prime with."""
    w = win
    as_flatpak(monkeypatch)
    w.hide()
    portal = FlatpakPortal(w, "allow")
    events = []
    attach(w, portal)
    spy_hide(w, events)
    run(w)
    # No permission request while the window is visible before it is hidden.
    before_hide = events[:events.index("hide")] if "hide" in events else events
    assert before_hide == []
    ov = getattr(w, "_region_overlay", None)
    if ov is not None:
        ov.cancelled.emit()
        QApplication.processEvents()


def test_flatpak_revoked_permission_clears_flag(win, monkeypatch, tmp_path):
    w = win
    as_flatpak(monkeypatch)
    w.settings.flatpak_portal_granted = True
    w.settings.save()
    portal = FlatpakPortal(w, "deny")               # permission revoked: portal refuses
    attach(w, portal)
    run(w)
    assert w.settings.flatpak_portal_granted is False
    assert saved_flag(tmp_path) is False


def test_non_flatpak_does_not_prime(win, monkeypatch, tmp_path):
    w = win
    as_flatpak(monkeypatch, False)
    events = []
    portal = FlatpakPortal(w, "allow", events)
    attach(w, portal)
    spy_hide(w, events)
    run(w)
    assert events[0] == "hide"
    # The pre-existing post-hide fallback may still run; what matters is no prime before hide.
    assert "hide" in events
    assert events[:events.index("hide")] == []
    ov = getattr(w, "_region_overlay", None)
    if ov is not None:
        ov.cancelled.emit()
        QApplication.processEvents()
    assert w.settings.flatpak_portal_granted is False
    ov = getattr(w, "_region_overlay", None)
    if ov is not None:
        ov.cancelled.emit()
        QApplication.processEvents()


def test_non_flatpak_real_detection_does_not_prime(win, monkeypatch):
    """Without patching is_flatpak: the test host is not a Flatpak, so no prime."""
    w = win
    assert cap.is_flatpak() is False
    events = []
    portal = FlatpakPortal(w, "allow", events)
    attach(w, portal)
    spy_hide(w, events)
    run(w)
    assert events[0] == "hide"
    ov = getattr(w, "_region_overlay", None)
    if ov is not None:
        ov.cancelled.emit()
        QApplication.processEvents()
