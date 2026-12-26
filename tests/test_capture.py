import pytest
from squibild.qt import QTimer

from conftest import make_image
from squibild import capture as cap


class FakeTransport:
    """Simulates the portal: returns a Request handle and emits Response later."""

    def __init__(self, file_uri, code=0, handle=None, immediate=False):
        self.file_uri, self.code, self.handle, self.immediate = file_uri, code, handle, immediate
        self.subscribed, self.calls = [], []
        self.cb = None

    def available(self):
        return True

    def unique_name(self):
        return ":1.42"

    def subscribe(self, path, cb):
        self.subscribed.append(path)
        self.cb = cb

    def unsubscribe(self):
        pass

    def call_screenshot(self, options):
        self.calls.append(options)
        handle = self.handle or cap.request_path(self.unique_name(), options["handle_token"])
        fire = lambda: self.cb(self.code, {"uri": self.file_uri} if self.code == 0 else {})
        if self.immediate:
            fire()
        else:
            QTimer.singleShot(30, fire)
        return handle


@pytest.fixture
def shot(tmp_path, qapp):
    p = tmp_path / "Screenshot from 2026.png"
    make_image(320, 200).save(str(p))
    return p.as_uri()  # file:///tmp/... on Linux, file:///C:/... on Windows


def test_request_path():
    assert cap.request_path(":1.42", "tok") == "/org/freedesktop/portal/desktop/request/1_42/tok"


def test_uri_to_path():
    assert cap.uri_to_path("file:///tmp/a%20b.png") == "/tmp/a b.png"
    with pytest.raises(cap.CaptureError):
        cap.uri_to_path("https://x/y.png")


def test_portal_success_subscribes_before_call(shot):
    t = FakeTransport(shot)
    img = cap.PortalBackend(t, timeout_ms=3000).capture("region")
    assert (img.width(), img.height()) == (320, 200)
    assert t.calls[0]["interactive"] is True
    assert t.subscribed[0].startswith("/org/freedesktop/portal/desktop/request/1_42/squibild")


def test_portal_fullscreen_noninteractive_and_immediate(shot):
    t = FakeTransport(shot, immediate=True)
    cap.PortalBackend(t, timeout_ms=3000).capture("fullscreen")
    assert t.calls[0]["interactive"] is False


def test_portal_other_handle_resubscribes(shot):
    t = FakeTransport(shot, handle="/org/freedesktop/portal/desktop/request/other/x")
    img = cap.PortalBackend(t, timeout_ms=3000).capture("window")
    assert not img.isNull()
    assert t.subscribed[-1] == "/org/freedesktop/portal/desktop/request/other/x"


def test_portal_cancel_and_errors(shot):
    with pytest.raises(cap.CaptureCancelled):
        cap.PortalBackend(FakeTransport(shot, code=1), timeout_ms=3000).capture("region")
    with pytest.raises(cap.CaptureError):
        cap.PortalBackend(FakeTransport(shot, code=2), timeout_ms=3000).capture("region")
    with pytest.raises(cap.CaptureError):
        cap.PortalBackend(FakeTransport("file:///nonexistent.png"), timeout_ms=3000).capture("region")


def test_portal_timeout(shot):
    class Silent(FakeTransport):
        def call_screenshot(self, options):
            return cap.request_path(self.unique_name(), options["handle_token"])
    with pytest.raises(cap.CaptureError, match="timeout"):
        cap.PortalBackend(Silent(shot), timeout_ms=100).capture("region")


def test_backend_order():
    gnome = {"XDG_SESSION_TYPE": "wayland", "XDG_CURRENT_DESKTOP": "ubuntu:GNOME", "WAYLAND_DISPLAY": "wayland-0"}
    assert cap.backend_order(gnome)[:2] == ["portal", "gnome-screenshot"]
    assert cap.backend_order({"XDG_SESSION_TYPE": "wayland", "XDG_CURRENT_DESKTOP": "sway"})[:2] == ["portal", "grim"]
    assert cap.backend_order({"XDG_SESSION_TYPE": "wayland", "XDG_CURRENT_DESKTOP": "KDE"})[1] == "spectacle"
    assert cap.backend_order({"XDG_SESSION_TYPE": "x11"})[-1] == "grim"


class Stub:
    def __init__(self, name, ok, result=None, exc=None):
        self.name, self.ok, self.result, self.exc = name, ok, result, exc

    def available(self):
        return self.ok

    def capture(self, mode):
        if self.exc:
            raise self.exc
        return self.result


def test_engine_selection_and_fallback(qapp):
    img = make_image()
    env = {"XDG_SESSION_TYPE": "wayland", "XDG_CURRENT_DESKTOP": "GNOME"}
    eng = cap.CaptureEngine(env=env, backends={
        "portal": Stub("portal", False), "gnome-screenshot": Stub("gnome-screenshot", True, exc=cap.CaptureError("x")),
        "grim": Stub("grim", False), "spectacle": Stub("spectacle", False), "qt": Stub("qt", True, img)})
    assert eng.select().name == "gnome-screenshot"
    assert eng.capture("region") is img and eng.last_backend == "qt"
    eng2 = cap.CaptureEngine(env=env, backends={"portal": Stub("portal", True, exc=cap.CaptureCancelled("no")),
                                                "qt": Stub("qt", True, img)})
    with pytest.raises(cap.CaptureCancelled):
        eng2.capture("region")
    eng3 = cap.CaptureEngine("qt", env=env, backends={"portal": Stub("portal", True, img), "qt": Stub("qt", True, img)})
    assert eng3.select().name == "qt"


def test_command_backends_build_commands():
    assert cap.GnomeScreenshotBackend().command("region", "/t.png") == [["gnome-screenshot", "-a", "-f", "/t.png"]]
    assert cap.GnomeScreenshotBackend().command("fullscreen", "/t.png") == [["gnome-screenshot", "-f", "/t.png"]]
    assert cap.SpectacleBackend().command("window", "/t.png")[0][3] == "-a"
    assert cap.GrimBackend().command("fullscreen", "/t.png") == [["grim", "/t.png"]]


def test_qt_backend_offscreen(qapp):
    from squibild.qt import IS_PYQT5
    b = cap.QtScreenBackend()
    assert b.available()
    img = b.capture("fullscreen")
    if IS_PYQT5 and qapp.platformName() == "offscreen":
        assert img is not None
    else:
        assert not img.isNull()
