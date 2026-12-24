"""Native Windows global hotkey registration and DPI awareness (Windows 8.1/10/11)."""
from __future__ import annotations

import ctypes
import sys
from typing import Any

from .qt import QAbstractNativeEventFilter, QApplication, QObject, pyqtSignal

WM_HOTKEY = 0x0312

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

VK_SNAPSHOT = 0x2C  # Print Screen

DEFAULT_HOTKEY = "Print"
FALLBACK_HOTKEY = "Ctrl+Shift+Print"

_SPECIAL_VK = {
    "print": VK_SNAPSHOT,
    "printscreen": VK_SNAPSHOT,
    "prtsc": VK_SNAPSHOT,
    "prtscn": VK_SNAPSHOT,
    "sysreq": VK_SNAPSHOT,
    "snapshot": VK_SNAPSHOT,
    "space": 0x20,
    "ins": 0x2D,
    "insert": 0x2D,
    "del": 0x2E,
    "delete": 0x2E,
    "home": 0x24,
    "end": 0x23,
    "pgup": 0x21,
    "pageup": 0x21,
    "pgdown": 0x22,
    "pagedown": 0x22,
    "pause": 0x13,
    "scrolllock": 0x91,
}


def enable_windows_dpi_awareness() -> bool:
    """Enable Per-Monitor DPI awareness on Windows 8.1 / 10 / 11 before QApplication.

    Uses shcore.SetProcessDpiAwareness(2) (Windows 8.1+) with fallback to
    user32.SetProcessDPIAware() (Windows Vista+). No Windows-10-only APIs required.
    """
    if sys.platform != "win32":
        return False
    try:
        shcore = ctypes.windll.shcore
        # PROCESS_PER_MONITOR_DPI_AWARE = 2 (supported on Windows 8.1, 10, 11)
        res = shcore.SetProcessDpiAwareness(2)
        # S_OK (0) or E_ACCESSDENIED (0x80070005, already set)
        if res in (0, -2147024891):
            return True
    except Exception:
        pass
    try:
        return bool(ctypes.windll.user32.SetProcessDPIAware())
    except Exception:
        return False


def parse_shortcut_to_win32(shortcut: str) -> tuple[int, int]:
    """Parse a Qt key sequence string (e.g. 'Print', 'Ctrl+Shift+Print') to (mods, vk)."""
    text = (shortcut or DEFAULT_HOTKEY).strip()
    if not text:
        return MOD_NOREPEAT, VK_SNAPSHOT
    parts = [p.strip() for p in text.split("+") if p.strip()]
    mods = MOD_NOREPEAT
    vk = 0
    for part in parts:
        low = part.lower().replace(" ", "")
        if low in ("ctrl", "control"):
            mods |= MOD_CONTROL
        elif low == "shift":
            mods |= MOD_SHIFT
        elif low == "alt":
            mods |= MOD_ALT
        elif low in ("meta", "win", "super"):
            mods |= MOD_WIN
        elif low in _SPECIAL_VK:
            vk = _SPECIAL_VK[low]
        elif low.startswith("f") and low[1:].isdigit():
            n = int(low[1:])
            if 1 <= n <= 24:
                vk = 0x6F + n
        elif len(part) == 1 and part.isalnum():
            vk = ord(part.upper())
    if vk == 0:
        vk = VK_SNAPSHOT
    return mods, vk


class _WIN_POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _WIN_MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("message", ctypes.c_uint),
        ("wParam", ctypes.c_size_t),
        ("lParam", ctypes.c_ssize_t),
        ("time", ctypes.c_uint),
        ("pt", _WIN_POINT),
    ]


class _WinHotkeyEventFilter(QAbstractNativeEventFilter):
    def __init__(self, hotkey_id: int, callback):
        super().__init__()
        self._hotkey_id = hotkey_id
        self._callback = callback

    def nativeEventFilter(self, eventType, message):
        try:
            etype = bytes(eventType)
        except Exception:
            etype = b""
        if etype in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            try:
                msg = ctypes.cast(int(message), ctypes.POINTER(_WIN_MSG)).contents
                if msg.message == WM_HOTKEY and msg.wParam == self._hotkey_id:
                    self._callback()
                    return True, 0
            except Exception:
                pass
        return False, 0


class WinHotkeyManager(QObject):
    """Registers a Win32 global hotkey and emits ``triggered`` on WM_HOTKEY."""

    triggered = pyqtSignal()

    def __init__(self, parent=None, user32: Any = None, hotkey_id: int = 0x5354):
        super().__init__(parent)
        self._user32 = user32
        self._hotkey_id = hotkey_id
        self._registered = False
        self._filter: _WinHotkeyEventFilter | None = None
        self.active_shortcut: str = ""
        self.used_fallback: bool = False
        self.status_message: str = ""

    def _get_user32(self):
        if self._user32 is not None:
            return self._user32
        if sys.platform != "win32":
            return None
        return ctypes.windll.user32

    def register(self, shortcut: str = DEFAULT_HOTKEY, allow_fallback: bool = True) -> tuple[bool, str, str]:
        """Register *shortcut* globally on Windows. Returns (ok, active_shortcut, message)."""
        self.unregister()
        u32 = self._get_user32()
        if u32 is None:
            self.status_message = "Global Win32 hotkeys are only available on Windows."
            return False, "", self.status_message

        requested = (shortcut or DEFAULT_HOTKEY).strip() or DEFAULT_HOTKEY
        mods, vk = parse_shortcut_to_win32(requested)
        if u32.RegisterHotKey(None, self._hotkey_id, mods, vk):
            self._registered = True
            self.active_shortcut = requested
            self.used_fallback = False
            self.status_message = f"Global hotkey active: {requested}"
            self._install_filter()
            return True, requested, self.status_message

        # Windows 11 Snipping Tool often claims bare Print Screen.
        if allow_fallback and mods == MOD_NOREPEAT and vk == VK_SNAPSHOT:
            fb_mods, fb_vk = parse_shortcut_to_win32(FALLBACK_HOTKEY)
            if u32.RegisterHotKey(None, self._hotkey_id, fb_mods, fb_vk):
                self._registered = True
                self.active_shortcut = FALLBACK_HOTKEY
                self.used_fallback = True
                self.status_message = (
                    f"Print Screen is already in use by Windows (e.g. Snipping Tool). "
                    f"Using {FALLBACK_HOTKEY} instead. To use Print Screen directly, disable "
                    "'Use the Print screen key to open screen capture' in Windows Settings > "
                    "Accessibility > Keyboard."
                )
                self._install_filter()
                return True, FALLBACK_HOTKEY, self.status_message

        self.active_shortcut = ""
        self.used_fallback = False
        self.status_message = f"Could not register global hotkey {requested} (already in use by another app)."
        return False, "", self.status_message

    def _install_filter(self) -> None:
        app = QApplication.instance()
        if app is not None and self._filter is None:
            self._filter = _WinHotkeyEventFilter(self._hotkey_id, self.triggered.emit)
            app.installNativeEventFilter(self._filter)

    def unregister(self) -> None:
        if self._filter is not None:
            app = QApplication.instance()
            if app is not None:
                try:
                    app.removeNativeEventFilter(self._filter)
                except Exception:
                    pass
            self._filter = None
        if self._registered:
            u32 = self._get_user32()
            if u32 is not None:
                try:
                    u32.UnregisterHotKey(None, self._hotkey_id)
                except Exception:
                    pass
            self._registered = False
        self.active_shortcut = ""
