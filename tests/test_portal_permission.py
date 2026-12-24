"""Portal screenshot permission for app-menu / shortcut launches (app ID 'snaptray')."""
from __future__ import annotations

import subprocess

import pytest
from PyQt6.QtGui import QColor, QImage
from PyQt6.QtWidgets import QApplication

from snaptray import capture as cap


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def picture():
    im = QImage(80, 60, QImage.Format.Format_ARGB32)
    im.fill(QColor("#336699"))
    for y in range(0, 30):
        for x in range(0, 80):
            im.setPixelColor(x, y, QColor("#ffffff"))
    return im


def test_permission_uses_qtdbus_first(monkeypatch):
    calls = []
    monkeypatch.setattr(cap, "_permission_via_qtdbus", lambda app, t: calls.append(("qt", app)) or True)
    monkeypatch.setattr(cap, "_permission_via_gdbus", lambda app, t: calls.append(("gdbus", app)) or True)
    assert cap.ensure_portal_screenshot_permission() is True
    assert calls == [("qt", "snaptray")]


def test_permission_falls_back_to_gdbus(monkeypatch):
    monkeypatch.setattr(cap, "_permission_via_qtdbus", lambda app, t: None)
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        seen["timeout"] = kw.get("timeout")
        return subprocess.CompletedProcess(cmd, 0, "()", "")
    monkeypatch.setattr(cap.shutil, "which", lambda n: "/usr/bin/gdbus" if n == "gdbus" else None)
    monkeypatch.setattr(cap.subprocess, "run", fake_run)
    assert cap.ensure_portal_screenshot_permission("snaptray") is True
    cmd = seen["cmd"]
    assert cmd[-6:] == ["SetPermission", "screenshot", "true", "screenshot", "snaptray", "['yes']"] or \
        cmd[-5:] == ["screenshot", "true", "screenshot", "snaptray", "['yes']"]
    assert "org.freedesktop.impl.portal.PermissionStore" in cmd
    assert seen["timeout"] == 2.0


def test_permission_unavailable_returns_false(monkeypatch, capsys):
    monkeypatch.setattr(cap, "_permission_via_qtdbus", lambda app, t: None)
    monkeypatch.setattr(cap.shutil, "which", lambda n: None)
    assert cap.ensure_portal_screenshot_permission() is False


def test_permission_denied_returns_false(monkeypatch):
    monkeypatch.setattr(cap, "_permission_via_qtdbus", lambda app, t: False)
    monkeypatch.setattr(cap.shutil, "which", lambda n: "/usr/bin/gdbus")
    monkeypatch.setattr(cap.subprocess, "run",
                        lambda cmd, **kw: subprocess.CompletedProcess(cmd, 1, "", "AccessDenied"))
    assert cap.ensure_portal_screenshot_permission() is False


def test_permission_never_raises(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("bus exploded")
    monkeypatch.setattr(cap, "_permission_via_qtdbus", boom)
    assert cap.ensure_portal_screenshot_permission() is False


class Portal:
    def __init__(self, grant_flag):
        self.grant_flag = grant_flag
        self.calls = []

    def available(self):
        return True

    def capture(self, mode, interactive=None):
        self.calls.append((mode, interactive))
        if not self.grant_flag["granted"]:
            raise cap.CaptureError("portal response code 2")
        return picture()


def test_silent_grab_grants_permission_before_retry(qapp, monkeypatch):
    monkeypatch.setattr(cap.time, "sleep", lambda s: None)
    flag = {"granted": False}
    order = []

    def grant(app_id="snaptray"):
        order.append(app_id)
        flag["granted"] = True
        return True
    monkeypatch.setattr(cap, "ensure_portal_screenshot_permission", grant)
    portal = Portal(flag)
    img, name = cap.grab_fullscreen_silent(cap.CaptureEngine(backends={"portal": portal}))
    assert name == "portal" and img is not None and not img.isNull()
    assert order == ["snaptray"]
    assert portal.calls == [("fullscreen", False), ("fullscreen", False)]


def test_silent_grab_permission_failure_keeps_fallbacks(qapp, monkeypatch):
    monkeypatch.setattr(cap.time, "sleep", lambda s: None)
    flag = {"granted": False}
    monkeypatch.setattr(cap, "ensure_portal_screenshot_permission", lambda app_id="snaptray": False)
    monkeypatch.setattr(cap.shutil, "which", lambda n: None)

    class Blank:
        def capture(self, mode):
            return QImage()
    monkeypatch.setattr(cap, "QtScreenBackend", Blank)
    portal = Portal(flag)
    assert cap.grab_fullscreen_silent(cap.CaptureEngine(backends={"portal": portal})) == (None, None)
    assert len(portal.calls) == 2


def test_silent_grab_success_does_not_touch_permission_store(qapp, monkeypatch):
    flag = {"granted": True}
    called = []
    monkeypatch.setattr(cap, "ensure_portal_screenshot_permission", lambda app_id="snaptray": called.append(1) or True)
    img, name = cap.grab_fullscreen_silent(cap.CaptureEngine(backends={"portal": Portal(flag)}))
    assert name == "portal" and called == []
