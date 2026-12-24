"""Unit tests for Qt5/Qt6 compatibility layer and Windows 8.1/10/11 support."""
from __future__ import annotations

import ctypes
import importlib.util
import sys
import types
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from snaptray import capture as cap
from snaptray import config as cfg
from snaptray import qt
from snaptray import win_hotkey
from snaptray.qt import (QAction, QActionGroup, QColor, QImage, QPoint, QPointF,
                         QUndoCommand, QUndoStack, Qt, enable_high_dpi_scaling,
                         event_global_pos, event_point, event_pos, qt_exec,
                         set_desktop_file_name)

ROOT = Path(__file__).resolve().parents[1]


# ============================================================ 1. Qt5/Qt6 compat
def test_qt_compat_exports_and_helpers(qapp):
    assert qt.QT_API in ("pyqt5", "pyqt6")
    assert qt.IS_PYQT5 != qt.IS_PYQT6
    assert QAction is not None and QActionGroup is not None
    assert QUndoCommand is not None and QUndoStack is not None

    # qt_exec works on objects exposing exec or exec_
    assert qt_exec(SimpleNamespace(exec=lambda x=1: x + 10), 5) == 15
    assert qt_exec(SimpleNamespace(exec_=lambda: 42)) == 42

    # event_pos / event_point / event_global_pos across Qt6 & Qt5 shapes
    ev6 = SimpleNamespace(position=lambda: QPointF(12.4, 34.6), globalPosition=lambda: QPointF(100.0, 200.0))
    assert event_pos(ev6) == QPointF(12.4, 34.6)
    assert event_point(ev6) == QPoint(12, 35)
    assert event_global_pos(ev6) == QPointF(100.0, 200.0)

    ev5 = SimpleNamespace(localPos=lambda: QPointF(7.0, 9.0), globalPos=lambda: QPoint(50, 60))
    assert event_pos(ev5) == QPointF(7.0, 9.0)
    assert event_point(ev5) == QPoint(7, 9)
    assert event_global_pos(ev5) == QPointF(50.0, 60.0)

    # Scoped enums exist on both PyQt5 and PyQt6
    assert Qt.AlignmentFlag.AlignCenter is not None
    assert QImage.Format.Format_ARGB32_Premultiplied is not None

    # Safe no-op/helper calls
    enable_high_dpi_scaling()
    set_desktop_file_name(qapp, "snaptray")


# ============================================================ 2. Windows capture
class _FakeWin32GDI:
    """Mock user32 / gdi32 / dwmapi for WindowsCaptureBackend unit tests."""

    def __init__(self, vx=-100, vy=0, vw=40, vh=30, win_rect=(10, 5, 30, 20), dwm_ok=True):
        self.vx, self.vy, self.vw, self.vh = vx, vy, vw, vh
        self.win_rect = win_rect
        self.dwm_ok = dwm_ok
        self.released = False
        self.deleted_bmp = False
        self.deleted_dc = False

    def GetSystemMetrics(self, idx):
        return {76: self.vx, 77: self.vy, 78: self.vw, 79: self.vh}[idx]

    def GetDC(self, hwnd):
        return 101

    def ReleaseDC(self, hwnd, hdc):
        self.released = True
        return 1

    def CreateCompatibleDC(self, hdc):
        return 202

    def CreateCompatibleBitmap(self, hdc, w, h):
        return 303

    def SelectObject(self, hdc, obj):
        return 404

    def BitBlt(self, dst, dx, dy, w, h, src, sx, sy, rop):
        assert (w, h) == (self.vw, self.vh)
        assert (sx, sy) == (self.vx, self.vy)
        return 1

    def GetDIBits(self, hdc, hbmp, start, lines, buf, bmi_ptr, usage):
        # Fill top-down BGRA pixels: red in left half, blue in right half
        raw = bytearray(self.vw * self.vh * 4)
        for y in range(self.vh):
            for x in range(self.vw):
                off = (y * self.vw + x) * 4
                if x < self.vw // 2:
                    raw[off:off + 4] = bytes([0, 0, 255, 255])    # B=0, G=0, R=255
                else:
                    raw[off:off + 4] = bytes([255, 0, 0, 255])    # B=255, G=0, R=0
        ctypes.memmove(buf, bytes(raw), len(raw))
        return self.vh

    def DeleteObject(self, obj):
        self.deleted_bmp = True
        return 1

    def DeleteDC(self, hdc):
        self.deleted_dc = True
        return 1

    def GetForegroundWindow(self):
        return 999

    def DwmGetWindowAttribute(self, hwnd, attr, rect_ptr, size):
        if not self.dwm_ok:
            return 1  # non-zero HRESULT failure
        l, t, r, b = self.win_rect
        vals = (ctypes.c_long * 4)(l, t, r, b)
        ctypes.memmove(rect_ptr, vals, ctypes.sizeof(vals))
        return 0

    def GetWindowRect(self, hwnd, rect_ptr):
        l, t, r, b = self.win_rect
        vals = (ctypes.c_long * 4)(l, t, r, b)
        ctypes.memmove(rect_ptr, vals, ctypes.sizeof(vals))
        return 1


def test_windows_capture_fullscreen_gdi(qapp):
    fake = _FakeWin32GDI(vx=-100, vy=10, vw=40, vh=30)
    backend = cap.WindowsCaptureBackend(user32=fake, gdi32=fake, dwmapi=fake)
    assert backend.available()
    img = backend.capture("fullscreen")
    assert not img.isNull()
    assert (img.width(), img.height()) == (40, 30)
    assert img.pixelColor(5, 5) == QColor(255, 0, 0)
    assert img.pixelColor(35, 5) == QColor(0, 0, 255)
    assert fake.released and fake.deleted_bmp and fake.deleted_dc


def test_windows_capture_window_dwm_and_fallback(qapp):
    # Virtual screen starts at (-100, 10), window at (-90, 15, -70, 30) -> local (10, 5, 20x15)
    fake = _FakeWin32GDI(vx=-100, vy=10, vw=40, vh=30, win_rect=(-90, 15, -70, 30), dwm_ok=True)
    backend = cap.WindowsCaptureBackend(user32=fake, gdi32=fake, dwmapi=fake)
    win_img = backend.capture("window")
    assert (win_img.width(), win_img.height()) == (20, 15)

    # DWM fails -> falls back to GetWindowRect
    fake2 = _FakeWin32GDI(vx=0, vy=0, vw=40, vh=30, win_rect=(5, 5, 25, 20), dwm_ok=False)
    backend2 = cap.WindowsCaptureBackend(user32=fake2, gdi32=fake2, dwmapi=fake2)
    win_img2 = backend2.capture("window")
    assert (win_img2.width(), win_img2.height()) == (20, 15)


def test_windows_backend_order_and_silent_grab(qapp):
    assert cap.backend_order(platform="win32") == ["windows", "qt"]
    fake = _FakeWin32GDI(vx=0, vy=0, vw=32, vh=24)
    wb = cap.WindowsCaptureBackend(user32=fake, gdi32=fake, dwmapi=fake)
    eng = cap.CaptureEngine(backends={"windows": wb})
    img, name = cap.grab_fullscreen_silent(eng)
    assert name == "windows"
    assert img is not None and (img.width(), img.height()) == (32, 24)


# ============================================================ 3. Windows hotkey & DPI
def test_parse_shortcut_to_win32():
    assert win_hotkey.parse_shortcut_to_win32("Print") == (win_hotkey.MOD_NOREPEAT, win_hotkey.VK_SNAPSHOT)
    assert win_hotkey.parse_shortcut_to_win32("Ctrl+Shift+Print") == (
        win_hotkey.MOD_NOREPEAT | win_hotkey.MOD_CONTROL | win_hotkey.MOD_SHIFT,
        win_hotkey.VK_SNAPSHOT,
    )
    assert win_hotkey.parse_shortcut_to_win32("Alt+F9") == (
        win_hotkey.MOD_NOREPEAT | win_hotkey.MOD_ALT,
        0x78,
    )
    assert win_hotkey.parse_shortcut_to_win32("Ctrl+Alt+S") == (
        win_hotkey.MOD_NOREPEAT | win_hotkey.MOD_CONTROL | win_hotkey.MOD_ALT,
        ord("S"),
    )


def test_win_hotkey_register_fallback_and_dispatch(qapp):
    class FakeUser32:
        def __init__(self, fail_bare_print=False, fail_all=False):
            self.fail_bare_print = fail_bare_print
            self.fail_all = fail_all
            self.calls = []
            self.unregistered = []

        def RegisterHotKey(self, hwnd, hid, mods, vk):
            self.calls.append((hid, mods, vk))
            if self.fail_all:
                return 0
            if self.fail_bare_print and mods == win_hotkey.MOD_NOREPEAT and vk == win_hotkey.VK_SNAPSHOT:
                return 0
            return 1

        def UnregisterHotKey(self, hwnd, hid):
            self.unregistered.append(hid)
            return 1

    # Direct Print Screen registration
    u1 = FakeUser32()
    mgr1 = win_hotkey.WinHotkeyManager(user32=u1, hotkey_id=77)
    ok, active, msg = mgr1.register("Print")
    assert ok and active == "Print" and not mgr1.used_fallback

    # Dispatch WM_HOTKEY through nativeEventFilter
    fired = []
    mgr1.triggered.connect(lambda: fired.append(True))
    win_msg = win_hotkey._WIN_MSG(None, win_hotkey.WM_HOTKEY, 77, 0, 0, win_hotkey._WIN_POINT(0, 0))
    handled, _ = mgr1._filter.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(win_msg))
    assert handled and len(fired) == 1

    # Ignore non-matching message
    other_msg = win_hotkey._WIN_MSG(None, 0x0100, 77, 0, 0, win_hotkey._WIN_POINT(0, 0))
    handled2, _ = mgr1._filter.nativeEventFilter(b"windows_generic_MSG", ctypes.addressof(other_msg))
    assert not handled2 and len(fired) == 1

    mgr1.unregister()
    assert u1.unregistered == [77]

    # Automatic fallback when Windows 11 Snipping Tool claims bare Print Screen
    u2 = FakeUser32(fail_bare_print=True)
    mgr2 = win_hotkey.WinHotkeyManager(user32=u2, hotkey_id=88)
    ok2, active2, msg2 = mgr2.register("Print", allow_fallback=True)
    assert ok2 and active2 == "Ctrl+Shift+Print" and mgr2.used_fallback
    assert "Snipping Tool" in msg2
    mgr2.unregister()

    # Both fail
    u3 = FakeUser32(fail_all=True)
    mgr3 = win_hotkey.WinHotkeyManager(user32=u3, hotkey_id=99)
    ok3, active3, _ = mgr3.register("Print", allow_fallback=True)
    assert not ok3 and active3 == ""


def test_enable_windows_dpi_awareness(monkeypatch):
    calls = []
    fake_shcore = SimpleNamespace(SetProcessDpiAwareness=lambda level: (calls.append(("shcore", level)) or 0))
    fake_user32 = SimpleNamespace(SetProcessDPIAware=lambda: (calls.append(("user32",)) or 1))
    fake_windll = SimpleNamespace(shcore=fake_shcore, user32=fake_user32)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(ctypes, "windll", fake_windll, raising=False)
    assert win_hotkey.enable_windows_dpi_awareness() is True
    assert calls == [("shcore", 2)]


# ============================================================ 4. Windows config & settings UI
def test_windows_config_paths_and_gnome_guard(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.delenv("SNAPTRAY_DATA_DIR", raising=False)
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert cfg.Settings.config_dir() == tmp_path / "SnapTray"
    assert cfg.Settings.path() == tmp_path / "SnapTray" / "settings.json"
    ok, msg = cfg.configure_gnome_print_screen()
    assert not ok and "Linux" in msg


def test_settings_dialog_windows_layout(qapp, monkeypatch):
    from snaptray.settings_dialog import SettingsDialog
    monkeypatch.setattr(sys, "platform", "win32")
    dlg = SettingsDialog(cfg.Settings(), hotkey_status="Global hotkey active: Print")
    items = [dlg.backend.itemText(i) for i in range(dlg.backend.count())]
    assert items == ["auto", "windows", "qt"]
    assert hasattr(dlg, "win_hotkey_label")
    assert "Print" in dlg.win_hotkey_label.text()
    dlg.close()


# ============================================================ 5. Windows packaging script
def test_build_windows_icon_version_and_zip(tmp_path):
    spec = importlib.util.spec_from_file_location("build_windows", ROOT / "scripts" / "build_windows.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    ico_path = mod.generate_ico(dst_ico=tmp_path / "snaptray.ico")
    assert ico_path.exists() and ico_path.stat().st_size > 1000
    with Image.open(ico_path) as im:
        assert im.format == "ICO"
        sizes = set(im.info.get("sizes", set()))
        assert (16, 16) in sizes and (32, 32) in sizes and (256, 256) in sizes

    ver_file = mod.write_version_info("3.4.7", tmp_path / "ver.txt")
    txt = ver_file.read_text(encoding="utf-8")
    assert "(3, 4, 7, 0)" in txt and "SnapTray.exe" in txt

    fake_bundle = tmp_path / "bundle"
    fake_bundle.mkdir()
    (fake_bundle / "SnapTray.exe").write_bytes(b"MZ-fake")
    (fake_bundle / "Qt5Core.dll").write_bytes(b"dll")
    zp = mod.build_portable_zip(fake_bundle, "3.4.7", tmp_path)
    assert zp.name == "SnapTray-3.4.7-windows-x64-portable.zip"
    with zipfile.ZipFile(zp) as zf:
        assert sorted(zf.namelist()) == ["SnapTray/Qt5Core.dll", "SnapTray/SnapTray.exe"]
