"""Screen capture backends.

On Ubuntu (GNOME) Wayland, applications may not read the screen directly; the
supported route is the XDG Desktop Portal (org.freedesktop.portal.Screenshot).
The portal answers asynchronously: Screenshot() returns a Request object path,
and the result arrives later as a Response(u, a{sv}) signal on that path whose
"uri" entry is a file:// URI of the saved screenshot.

Fallbacks: gnome-screenshot, grim+slurp (wlroots), spectacle (KDE) and Qt
QScreen.grabWindow (X11 / headless).
"""
from __future__ import annotations

import os
import re
import shutil
import sys
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

from .qt import qt_exec, QEventLoop, QObject, QTimer, pyqtSlot
from .qt import QGuiApplication, QImage
from .qt import QDBusConnection, QDBusMessage

PORTAL_SERVICE = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"
PORTAL_IFACE = "org.freedesktop.portal.Screenshot"
REQUEST_IFACE = "org.freedesktop.portal.Request"


def is_flatpak() -> bool:
    """True when Squibild runs inside a Flatpak sandbox."""
    return os.path.exists("/.flatpak-info")


def is_snap() -> bool:
    """True when Squibild runs inside a snap sandbox."""
    return bool(os.environ.get("SNAP")) and bool(os.environ.get("SNAP_NAME"))


def is_sandboxed() -> bool:
    """True inside a Flatpak or snap sandbox.

    Sandboxed builds cannot write the portal PermissionStore directly, so silent
    portal screenshots may need GNOME's one-time permission dialog, which is only
    shown while the Squibild window is focused (see MainWindow).
    """
    return is_flatpak() or is_snap()


class CaptureError(RuntimeError):
    pass


class CaptureCancelled(CaptureError):
    pass


def session_info(env=None) -> dict:
    if env is None and sys.platform == "win32":
        return {"wayland": False, "desktop": "windows", "wlroots": False}
    env = os.environ if env is None else env
    stype = (env.get("XDG_SESSION_TYPE") or "").lower()
    wayland = stype == "wayland" or bool(env.get("WAYLAND_DISPLAY"))
    desktop = (env.get("XDG_CURRENT_DESKTOP") or "").lower()
    return {"wayland": wayland, "desktop": desktop,
            "wlroots": any(d in desktop for d in ("sway", "hyprland", "wlroots", "river", "wayfire"))}


def uri_to_path(uri: str) -> str:
    u = urlparse(uri)
    if u.scheme not in ("file", ""):
        raise CaptureError(f"unsupported uri {uri}")
    if sys.platform == "win32":
        # Windows drive paths: file:///C:/dir/a.png -> C:\dir\a.png (also accept the
        # non-standard file://C:/dir/a.png form); file://server/share/a.png -> UNC path.
        # Other paths (e.g. file:///tmp/a.png in tests) are returned unchanged.
        from urllib.request import url2pathname
        drive = re.compile(r"^/?[A-Za-z]:[\\/]")
        if u.netloc and len(u.netloc) == 2 and u.netloc[1] == ":":
            return url2pathname("/" + u.netloc + u.path)
        if drive.match(u.path):
            return url2pathname(u.path)
        if u.netloc and u.netloc.lower() != "localhost":
            return "\\\\" + u.netloc + url2pathname(u.path)
    return unquote(u.path)


def request_path(unique_name: str, token: str) -> str:
    """Object path the portal will use for a request (per the portal spec)."""
    sender = unique_name.lstrip(":").replace(".", "_")
    return f"/org/freedesktop/portal/desktop/request/{sender}/{token}"


# ------------------------------------------------------------------ portal
class QtDBusTransport(QObject):
    """Talks to the portal over the session bus using PyQt6.QtDBus."""

    def __init__(self, bus=None):
        super().__init__()
        if QDBusConnection is None and bus is None:
            raise CaptureError("PyQt6.QtDBus is not installed; using fallback capture backends")
        self.bus = bus or QDBusConnection.sessionBus()
        self._cb = None
        self._path = None

    def available(self) -> bool:
        if not self.bus.isConnected():
            return False
        iface = self.bus.interface()
        if iface is None:
            return False
        reply = iface.isServiceRegistered(PORTAL_SERVICE)
        try:
            if reply.value():
                return True
        except Exception:
            pass
        try:
            names = iface.activatableServiceNames().value() or []
            return PORTAL_SERVICE in names
        except Exception:
            return False

    def unique_name(self) -> str:
        return self.bus.baseService()

    def _on_response(self, msg):
        args = msg.arguments()
        code = int(args[0]) if args else 2
        results = args[1] if len(args) > 1 else {}
        if self._cb:
            self._cb(code, _plain(results))

    if QDBusMessage is not None:
        # PyQt requires D-Bus signal receivers to be declared slots; skip when QtDBus is absent.
        _on_response = pyqtSlot(QDBusMessage)(_on_response)

    def subscribe(self, path: str, callback) -> None:
        self.unsubscribe()
        self._cb, self._path = callback, path
        ok = self.bus.connect("", path, REQUEST_IFACE, "Response", self._on_response)
        if not ok:
            raise CaptureError(f"could not subscribe to {path}")

    def unsubscribe(self) -> None:
        if self._path:
            self.bus.disconnect("", self._path, REQUEST_IFACE, "Response", self._on_response)
        self._path = None

    def call_screenshot(self, options: dict) -> str:
        msg = QDBusMessage.createMethodCall(PORTAL_SERVICE, PORTAL_PATH, PORTAL_IFACE, "Screenshot")
        msg.setArguments(["", options])
        reply = self.bus.call(msg, timeout=30000)
        if reply.type() == QDBusMessage.MessageType.ErrorMessage:
            raise CaptureError(f"portal error: {reply.errorName()}: {reply.errorMessage()}")
        out = reply.arguments()
        handle = out[0] if out else None
        path = handle.path() if hasattr(handle, "path") else str(handle)
        return path


def _plain(v):
    """Convert QDBusVariant / QVariant wrappers to plain python values."""
    if hasattr(v, "variant"):
        v = v.variant()
    if hasattr(v, "value") and not isinstance(v, (str, bytes, dict, list, int, float)):
        try:
            v = v.value()
        except Exception:
            pass
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    return v


class PortalBackend:
    name = "portal"

    def __init__(self, transport=None, timeout_ms: int = 120_000):
        self._transport = transport
        self.timeout_ms = timeout_ms

    @property
    def transport(self):
        if self._transport is None:
            self._transport = QtDBusTransport()
        return self._transport

    def available(self) -> bool:
        try:
            return self.transport.available()
        except Exception:
            return False

    def capture(self, mode: str, interactive: bool | None = None,
                timeout_ms: int | None = None) -> QImage:
        """timeout_ms overrides how long to wait for a non-interactive response."""
        token = f"squibild{int(time.time() * 1000)}{os.getpid()}"
        if interactive is None:
            interactive = mode in ("region", "window")
        options = {"handle_token": token, "interactive": interactive, "modal": bool(interactive)}
        result: dict = {}
        loop = QEventLoop()

        def on_response(code, results):
            result["code"], result["results"] = code, results
            loop.quit()

        t = self.transport
        expected = request_path(t.unique_name(), token)
        t.subscribe(expected, on_response)       # subscribe first: avoids the race
        handle = t.call_screenshot(options)
        if handle and handle != expected and "code" not in result:
            t.subscribe(handle, on_response)     # older portals return another path
        if "code" not in result:
            wait_ms = self.timeout_ms if interactive else min(self.timeout_ms, 8_000)
            if not interactive and timeout_ms is not None:
                wait_ms = int(timeout_ms)
            QTimer.singleShot(wait_ms, loop.quit)
            qt_exec(loop)
        t.unsubscribe()
        if "code" not in result:
            raise CaptureError("portal did not answer (timeout)")
        if result["code"] == 1:
            raise CaptureCancelled("screenshot cancelled")
        if result["code"] != 0:
            raise CaptureError(f"portal response code {result['code']}")
        uri = result["results"].get("uri")
        if not uri:
            raise CaptureError("portal response had no uri")
        path = uri_to_path(str(uri))
        img = QImage(path)
        if img.isNull():
            raise CaptureError(f"could not read {path}")
        # Remove the portal temporary file so screenshots are not duplicated in ~/Pictures.
        try:
            p = Path(path)
            if p.is_file() and p.name.lower().startswith("screenshot"):
                p.unlink(missing_ok=True)
        except OSError:
            pass
        return img


# ------------------------------------------------------------------ CLI tools
class CommandBackend:
    name = "command"
    binaries: tuple[str, ...] = ()

    def available(self) -> bool:
        return all(shutil.which(b) for b in self.binaries)

    def command(self, mode: str, out: str) -> list[list[str]]:
        raise NotImplementedError

    def capture(self, mode: str) -> QImage:
        fd, out = tempfile.mkstemp(suffix=".png", prefix="squibild-")
        os.close(fd)
        os.unlink(out)
        try:
            for cmd in self.command(mode, out):
                r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
                if r.returncode != 0:
                    raise CaptureCancelled(r.stderr.strip() or f"{cmd[0]} exited {r.returncode}")
            if not Path(out).exists():
                raise CaptureCancelled("no image produced")
            img = QImage(out)
            if img.isNull():
                raise CaptureError("unreadable image")
            return img
        finally:
            Path(out).unlink(missing_ok=True)


class GnomeScreenshotBackend(CommandBackend):
    name = "gnome-screenshot"
    binaries = ("gnome-screenshot",)

    def command(self, mode, out):
        flag = {"region": ["-a"], "window": ["-w"], "fullscreen": []}[mode]
        return [["gnome-screenshot", *flag, "-f", out]]


class GrimBackend(CommandBackend):
    name = "grim"
    binaries = ("grim", "slurp")

    def command(self, mode, out):
        if mode == "fullscreen":
            return [["grim", out]]
        # slurp gives a region; for window mode slurp can snap to windows with -o/-r
        sh = f'grim -g "$(slurp{" -o" if mode == "window" else ""})" {out!r}'
        return [["sh", "-c", sh]]


class SpectacleBackend(CommandBackend):
    name = "spectacle"
    binaries = ("spectacle",)

    def command(self, mode, out):
        flag = {"region": "-r", "window": "-a", "fullscreen": "-f"}[mode]
        return [["spectacle", "-b", "-n", flag, "-o", out]]



class WindowsCaptureBackend:
    """Native Windows 8.1 / 10 / 11 screen and window capture using Win32 GDI + DWM."""
    name = "windows"

    SM_XVIRTUALSCREEN = 76
    SM_YVIRTUALSCREEN = 77
    SM_CXVIRTUALSCREEN = 78
    SM_CYVIRTUALSCREEN = 79
    SRCCOPY = 0x00CC0020
    CAPTUREBLT = 0x40000000
    BI_RGB = 0
    DIB_RGB_COLORS = 0
    DWMWA_EXTENDED_FRAME_BOUNDS = 9

    def __init__(self, user32=None, gdi32=None, dwmapi=None):
        self._user32 = user32
        self._gdi32 = gdi32
        self._dwmapi = dwmapi

    def _libs(self):
        if self._user32 is not None and self._gdi32 is not None:
            return self._user32, self._gdi32, self._dwmapi
        if sys.platform != "win32":
            return None, None, None
        import ctypes
        u32 = ctypes.windll.user32
        g32 = ctypes.windll.gdi32
        try:
            dwm = ctypes.windll.dwmapi
        except Exception:
            dwm = None
        return u32, g32, dwm

    def available(self) -> bool:
        if self._user32 is not None and self._gdi32 is not None:
            return True
        return sys.platform == "win32"

    def virtual_screen_rect(self) -> tuple[int, int, int, int]:
        u32, _g32, _dwm = self._libs()
        if u32 is None:
            raise CaptureError("Windows GDI not available")
        vx = int(u32.GetSystemMetrics(self.SM_XVIRTUALSCREEN))
        vy = int(u32.GetSystemMetrics(self.SM_YVIRTUALSCREEN))
        vw = int(u32.GetSystemMetrics(self.SM_CXVIRTUALSCREEN))
        vh = int(u32.GetSystemMetrics(self.SM_CYVIRTUALSCREEN))
        if vw <= 0 or vh <= 0:
            raise CaptureError(f"invalid virtual screen size {vw}x{vh}")
        return vx, vy, vw, vh

    def _grab_virtual_desktop_gdi(self) -> tuple[QImage, int, int]:
        import ctypes
        u32, g32, _dwm = self._libs()
        if u32 is None or g32 is None:
            raise CaptureError("Windows GDI not available")
        vx, vy, vw, vh = self.virtual_screen_rect()

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [
                ("biSize", ctypes.c_uint32),
                ("biWidth", ctypes.c_int32),
                ("biHeight", ctypes.c_int32),
                ("biPlanes", ctypes.c_uint16),
                ("biBitCount", ctypes.c_uint16),
                ("biCompression", ctypes.c_uint32),
                ("biSizeImage", ctypes.c_uint32),
                ("biXPelsPerMeter", ctypes.c_int32),
                ("biYPelsPerMeter", ctypes.c_int32),
                ("biClrUsed", ctypes.c_uint32),
                ("biClrImportant", ctypes.c_uint32),
            ]

        class BITMAPINFO(ctypes.Structure):
            _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", ctypes.c_uint32 * 3)]

        hdc_screen = u32.GetDC(0)
        if not hdc_screen:
            raise CaptureError("GetDC(0) failed")
        hdc_mem = None
        hbmp = None
        old_obj = None
        try:
            hdc_mem = g32.CreateCompatibleDC(hdc_screen)
            if not hdc_mem:
                raise CaptureError("CreateCompatibleDC failed")
            hbmp = g32.CreateCompatibleBitmap(hdc_screen, vw, vh)
            if not hbmp:
                raise CaptureError("CreateCompatibleBitmap failed")
            old_obj = g32.SelectObject(hdc_mem, hbmp)
            ok = g32.BitBlt(hdc_mem, 0, 0, vw, vh, hdc_screen, vx, vy, self.SRCCOPY | self.CAPTUREBLT)
            if not ok:
                raise CaptureError("BitBlt failed")
            bmi = BITMAPINFO()
            bmi.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            bmi.bmiHeader.biWidth = vw
            bmi.bmiHeader.biHeight = -vh  # top-down DIB
            bmi.bmiHeader.biPlanes = 1
            bmi.bmiHeader.biBitCount = 32
            bmi.bmiHeader.biCompression = self.BI_RGB
            buf = ctypes.create_string_buffer(vw * vh * 4)
            lines = g32.GetDIBits(hdc_mem, hbmp, 0, vh, buf, ctypes.byref(bmi), self.DIB_RGB_COLORS)
            if not lines:
                raise CaptureError("GetDIBits failed")
            raw = buf.raw
            img = QImage(raw, vw, vh, vw * 4, QImage.Format.Format_RGB32).copy()
            if img.isNull():
                raise CaptureError("could not construct QImage from GDI buffer")
            return img, vx, vy
        finally:
            if old_obj and hdc_mem:
                try:
                    g32.SelectObject(hdc_mem, old_obj)
                except Exception:
                    pass
            if hbmp:
                try:
                    g32.DeleteObject(hbmp)
                except Exception:
                    pass
            if hdc_mem:
                try:
                    g32.DeleteDC(hdc_mem)
                except Exception:
                    pass
            try:
                u32.ReleaseDC(0, hdc_screen)
            except Exception:
                pass

    def _grab_virtual_desktop_qt(self) -> tuple[QImage, int, int]:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            raise CaptureError("no screen")
        geo = screen.virtualGeometry()
        img = screen.grabWindow(0, geo.x(), geo.y(), geo.width(), geo.height()).toImage()
        if img.isNull():
            img = screen.grabWindow(0).toImage()
        if img.isNull():
            raise CaptureError("Qt screen grab returned null image")
        return img, geo.x(), geo.y()

    def _grab_virtual_desktop(self) -> tuple[QImage, int, int]:
        try:
            return self._grab_virtual_desktop_gdi()
        except Exception:
            return self._grab_virtual_desktop_qt()

    def _foreground_window_rect(self) -> tuple[int, int, int, int] | None:
        import ctypes
        u32, _g32, dwm = self._libs()
        if u32 is None:
            return None
        hwnd = u32.GetForegroundWindow()
        if not hwnd:
            return None

        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                        ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        rect = RECT()
        got = False
        if dwm is not None:
            try:
                hr = dwm.DwmGetWindowAttribute(
                    hwnd, self.DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rect), ctypes.sizeof(rect)
                )
                if hr == 0 and rect.right > rect.left and rect.bottom > rect.top:
                    got = True
            except Exception:
                pass
        if not got:
            try:
                if u32.GetWindowRect(hwnd, ctypes.byref(rect)):
                    if rect.right > rect.left and rect.bottom > rect.top:
                        got = True
            except Exception:
                pass
        if not got:
            return None
        return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)

    def capture(self, mode: str) -> QImage:
        img, vx, vy = self._grab_virtual_desktop()
        if mode == "window":
            wrect = self._foreground_window_rect()
            if wrect is not None:
                l, t, r, b = wrect
                x = max(0, l - vx)
                y = max(0, t - vy)
                w = min(img.width() - x, max(0, r - vx - x))
                h = min(img.height() - y, max(0, b - vy - y))
                if w >= 2 and h >= 2:
                    return img.copy(x, y, w, h)
        return img


class QtScreenBackend:
    """QScreen.grabWindow(0): works on X11 and offscreen; blank on Wayland."""
    name = "qt"

    def available(self) -> bool:
        return QGuiApplication.primaryScreen() is not None

    def capture(self, mode: str) -> QImage:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            raise CaptureError("no screen")
        return screen.grabWindow(0).toImage()


BACKENDS = {cls.name: cls for cls in (WindowsCaptureBackend, PortalBackend, GnomeScreenshotBackend,
                                      GrimBackend, SpectacleBackend, QtScreenBackend)}


def backend_order(env=None, platform: str | None = None) -> list[str]:
    plat = sys.platform if platform is None else platform
    if plat == "win32" and env is None:
        return ["windows", "qt"]
    s = session_info(env)
    if s["wayland"]:
        if s["wlroots"]:
            return ["portal", "grim", "gnome-screenshot", "spectacle", "qt"]
        if "kde" in s["desktop"]:
            return ["portal", "spectacle", "gnome-screenshot", "grim", "qt"]
        return ["portal", "gnome-screenshot", "grim", "spectacle", "qt"]
    return ["portal", "gnome-screenshot", "spectacle", "qt", "grim"]


class CaptureEngine:
    def __init__(self, preferred: str = "auto", env=None, backends: dict | None = None):
        self.preferred = preferred
        self.env = env
        self.backends = backends or {n: cls() for n, cls in BACKENDS.items()}

    def candidates(self) -> list:
        order = backend_order(self.env)
        if self.preferred != "auto" and self.preferred in self.backends:
            order = [self.preferred] + [n for n in order if n != self.preferred]
        return [self.backends[n] for n in order if n in self.backends]

    def select(self):
        for b in self.candidates():
            if b.available():
                return b
        raise CaptureError("no screenshot backend available")

    def capture(self, mode: str) -> QImage:
        if mode not in ("region", "window", "fullscreen"):
            raise ValueError(mode)
        last = None
        for b in self.candidates():
            if not b.available():
                continue
            try:
                img = b.capture(mode)
                self.last_backend = b.name
                return img
            except CaptureCancelled:
                raise
            except CaptureError as e:
                last = e
                continue
        raise last or CaptureError("no screenshot backend available")


def crop_region(img: QImage, rect) -> QImage:
    return img.copy(rect)


# ------------------------------------------------- v3.1 silent full-screen grab
def _looks_blank(img: QImage) -> bool:
    """True if the image is empty or a single flat colour (e.g. Qt grabWindow on Wayland)."""
    if img is None or img.isNull() or img.width() < 2 or img.height() < 2:
        return True
    first = img.pixel(0, 0)
    step_x = max(1, img.width() // 24)
    step_y = max(1, img.height() // 24)
    for y in range(0, img.height(), step_y):
        for x in range(0, img.width(), step_x):
            if img.pixel(x, y) != first:
                return False
    return True


def _command_fullscreen(binary_cmd: list[str]) -> QImage:
    fd, out = tempfile.mkstemp(suffix=".png", prefix="squibild-full-")
    os.close(fd)
    os.unlink(out)
    try:
        r = subprocess.run([*binary_cmd, out], capture_output=True, text=True, timeout=30)
        if r.returncode != 0 or not Path(out).exists():
            raise CaptureError(f"{binary_cmd[0]} failed")
        img = QImage(out)
        if img.isNull():
            raise CaptureError(f"{binary_cmd[0]} produced an unreadable image")
        return img
    finally:
        Path(out).unlink(missing_ok=True)


# ------------------------------------------------- portal screenshot permission
PERMISSION_STORE_SERVICE = "org.freedesktop.impl.portal.PermissionStore"
PERMISSION_STORE_PATH = "/org/freedesktop/impl/portal/PermissionStore"
PERMISSION_STORE_IFACE = "org.freedesktop.impl.portal.PermissionStore"


def _permission_via_qtdbus(app_id: str, timeout_ms: int) -> bool | None:
    """Return True/False if QtDBus handled the call, None if QtDBus is unavailable."""
    if QDBusConnection is None or QDBusMessage is None:
        return None
    try:
        bus = QDBusConnection.sessionBus()
        if not bus.isConnected():
            return None
        msg = QDBusMessage.createMethodCall(PERMISSION_STORE_SERVICE, PERMISSION_STORE_PATH,
                                            PERMISSION_STORE_IFACE, "SetPermission")
        msg.setArguments(["screenshot", True, "screenshot", app_id, ["yes"]])
        reply = bus.call(msg, timeout=timeout_ms)
        return reply.type() != QDBusMessage.MessageType.ErrorMessage
    except Exception:
        return None


def _permission_via_gdbus(app_id: str, timeout_s: float) -> bool:
    exe = shutil.which("gdbus")
    if not exe:
        return False
    try:
        res = subprocess.run(
            [exe, "call", "--session", "--dest", PERMISSION_STORE_SERVICE,
             "--object-path", PERMISSION_STORE_PATH,
             "--method", PERMISSION_STORE_IFACE + ".SetPermission",
             "screenshot", "true", "screenshot", app_id, "['yes']"],
            capture_output=True, text=True, timeout=timeout_s,
        )
        return res.returncode == 0
    except Exception:
        return False


def ensure_portal_screenshot_permission(app_id: str = "squibild", timeout_s: float = 2.0) -> bool:
    """Grant Squibild permission for non-interactive portal screenshots.

    When launched from the app menu or a GNOME shortcut, the portal knows Squibild
    by its desktop app ID ("snagpak"). Without a stored permission, a silent
    Screenshot(interactive=False) needs an access dialog, which fails while the
    Squibild window is hidden ("Only the focused app is allowed to show a system
    access dialog", portal response code 2). Storing 'yes' for the app ID in the
    portal PermissionStore lets the silent grab succeed.

    Returns True if the permission was set, False if unavailable or denied
    (e.g. inside a Flatpak sandbox). Never raises.
    """
    try:
        ok = _permission_via_qtdbus(app_id, int(timeout_s * 1000))
        if ok:
            return True
        ok2 = _permission_via_gdbus(app_id, timeout_s)
        if not ok2:
            print(f"[squibild] could not set portal screenshot permission for {app_id!r}",
                  file=sys.stderr, flush=True)
        return bool(ok2)
    except Exception:
        return False


def grab_fullscreen_silent(engine: "CaptureEngine | None" = None, env=None) -> tuple[QImage | None, str | None]:
    """Grab the whole desktop without any UI.

    Order: XDG portal Screenshot(interactive=False) -> gnome-screenshot -f -> grim ->
    Qt primaryScreen().grabWindow(0). Returns (image, backend_name) or (None, None)
    when every method fails, so the caller can fall back to the interactive portal.
    """
    env = (engine.env if engine is not None and engine.env is not None else env)
    backends = engine.backends if engine is not None else None
    tried: list[str] = []
    if engine is not None:
        # Reset diagnostics read by MainWindow's sandboxed permission fallback.
        engine.last_silent_portal_errors = []
        engine.last_silent_permission_result = None

    failures: list[str] = []

    def attempt(name, fn):
        try:
            img = fn()
        except CaptureCancelled:
            failures.append(f"{name}: cancelled")
            return None
        except Exception as e:
            failures.append(f"{name}: {type(e).__name__}: {e}")
            return None
        if img is None or _looks_blank(img):
            failures.append(f"{name}: blank or empty image")
            return None
        tried.append(name)
        return img

    def log_failures():
        for f in failures:
            print(f"[squibild] silent fullscreen grab fallback: {f}", file=sys.stderr, flush=True)
        failures.clear()

    win_backend = backends.get("windows") if backends else (WindowsCaptureBackend() if sys.platform == "win32" else None)
    if win_backend is not None and win_backend.available():
        img = attempt("windows", lambda: win_backend.capture("fullscreen"))
        if img is not None:
            log_failures()
            return img, "windows"
        img = attempt("qt", lambda: QtScreenBackend().capture("fullscreen"))
        if img is not None:
            log_failures()
            return img, "qt"
        log_failures()
        return None, None

    portal = backends.get("portal") if backends else PortalBackend()
    if portal is not None and portal.available():
        def p():
            try:
                return portal.capture("fullscreen", interactive=False)
            except TypeError:
                return portal.capture("fullscreen")
        img = attempt("portal", p)
        if img is None and failures and not failures[-1].endswith(": cancelled"):
            log_failures()
            # Launched from the app menu / shortcut: the portal may refuse the silent
            # grab because no screenshot permission is stored for app ID "snagpak".
            if engine is not None:
                engine.last_silent_portal_errors = list(failures)
            granted = ensure_portal_screenshot_permission()
            if engine is not None:
                engine.last_silent_permission_result = bool(granted)
            if granted:
                print("[squibild] granted portal screenshot permission for 'snagpak'; retrying",
                      file=sys.stderr, flush=True)
            time.sleep(0.15)
            img = attempt("portal-retry", p)
            if img is None and engine is not None:
                engine.last_silent_portal_errors = list(failures)
        if img is not None:
            log_failures()
            return img, "portal"
        log_failures()
    if shutil.which("gnome-screenshot"):
        img = attempt("gnome-screenshot", lambda: _command_fullscreen(["gnome-screenshot", "-f"]))
        if img is not None:
            log_failures()
            return img, "gnome-screenshot"
    if shutil.which("grim"):
        img = attempt("grim", lambda: _command_fullscreen(["grim"]))
        if img is not None:
            log_failures()
            return img, "grim"
    img = attempt("qt", lambda: QtScreenBackend().capture("fullscreen"))
    if img is not None:
        log_failures()
        return img, "qt"
    log_failures()
    return None, None
