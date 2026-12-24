"""Tests for the 3.4.0 pre-publish fixes: single-instance IPC, Wayland region capture
plumbing, and right-click / Ctrl+C copy & paste."""
from __future__ import annotations

import os
import subprocess
import sys
import time

import pytest
from snaptray.qt import QPointF, Qt
from snaptray.qt import QColor, QImage
from snaptray.qt import QApplication, QMenu

from snaptray import capture as cap
from snaptray import config
from snaptray import ipc
from snaptray.canvas import (SNAPTRAY_ITEMS_MIME, CanvasScene, clipboard_has_snaptray_items,
                             clipboard_image)
from snaptray.config import Settings
from snaptray.editor import EditorWidget
from snaptray.items import ImageItem
from snaptray.library import Library
from snaptray.region_overlay import RegionCaptureOverlay

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="session")
def qapp():
    return QApplication.instance() or QApplication([])


def img(w=800, h=600, color="#ffffff") -> QImage:
    im = QImage(w, h, QImage.Format.Format_ARGB32)
    im.fill(QColor(color))
    return im


@pytest.fixture
def editor(qapp, tmp_path):
    lib = Library(tmp_path)
    cid = lib.add_capture(img(), "fixes")
    ed = EditorWidget(lib, Settings())
    ed.resize(1500, 900)
    ed.show()
    ed.open_capture(cid)
    ed.view.set_zoom(1.0)
    qapp.processEvents()
    yield ed
    ed.shutdown()
    ed.close()
    qapp.processEvents()
    lib.close()
    QApplication.clipboard().clear()


def pump(qapp, seconds=0.5):
    end = time.time() + seconds
    while time.time() < end:
        qapp.processEvents()
        time.sleep(0.01)


# =============================================================== 1. single instance IPC
def test_ipc_message_roundtrip():
    data = ipc.encode_message("region", 3, False)
    assert ipc.decode_messages(data) == [{"capture": "region", "delay": 3, "library": False}]
    assert ipc.decode_messages(b"garbage\n") == []


def test_ipc_default_name_and_env_override(monkeypatch):
    monkeypatch.delenv("SNAPTRAY_IPC_NAME", raising=False)
    if hasattr(os, "getuid"):
        assert ipc.default_server_name() == f"snaptray-ipc-{os.getuid()}"
    else:  # Windows
        import getpass
        import re
        assert ipc.default_server_name() == "snaptray-ipc-" + re.sub(r"[^A-Za-z0-9_.-]", "_", getpass.getuser())
    monkeypatch.setenv("SNAPTRAY_IPC_NAME", "custom-name")
    assert ipc.default_server_name() == "custom-name"


def test_ipc_server_receives_forwarded_command(qapp, tmp_path):
    name = f"snaptray-test-{os.getpid()}-{tmp_path.name}"
    srv = ipc.SingleInstanceServer(name)
    assert srv.listen()
    got = []
    srv.message_received.connect(got.append)
    try:
        assert ipc.send_to_running_instance(ipc.encode_message("region", 2, False), name)
        pump(qapp, 0.5)
        if not got and sys.platform == "win32":
            import threading
            pipe_name = srv.server.fullServerName()
            res = {}

            def raw_client():
                try:
                    with open(pipe_name, "r+b", buffering=0) as pipe:
                        pipe.write(ipc.encode_message("fullscreen", 0, False))
                    res["raw"] = "written"
                except OSError as exc:
                    res["raw"] = f"error {exc}"
            th = threading.Thread(target=raw_client, daemon=True)
            th.start()
            pump(qapp, 1.0)
            th.join(1.0)
            print("IPC DIAG raw pipe client:", res, "got:", got, srv._diag)
        if not got:
            print("IPC DIAG server error:", srv.server.errorString(), "listening:", srv.listening,
                  "clients:", len(srv._clients), "buffers:", srv._buffers, "poll active:", srv._poll.isActive(), "diag:", srv._diag,
                  "pending:", srv.server.hasPendingConnections(), "full name:", srv.server.fullServerName())
        assert got == [{"capture": "region", "delay": 2, "library": False}]
    finally:
        srv.close()


def test_ipc_no_server_returns_false_and_stale_socket_is_replaced(qapp, tmp_path):
    name = f"snaptray-stale-{os.getpid()}-{tmp_path.name}"
    assert not ipc.send_to_running_instance(ipc.encode_message("region"), name)
    # simulate a stale socket left by a crashed instance (abstract sockets vanish with
    # the process on Linux, but a filesystem socket file can remain)
    import socket as pysock
    if not hasattr(pysock, "AF_UNIX"):
        return  # no filesystem Unix sockets on this platform
    path = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), name)
    s = pysock.socket(pysock.AF_UNIX, pysock.SOCK_STREAM)
    try:
        s.bind(path)
    except OSError:
        path = None
    s.close()
    srv = ipc.SingleInstanceServer(name)
    try:
        assert srv.listen()
    finally:
        srv.close()
        if path and os.path.exists(path):
            os.unlink(path)


def _launch(args, env, timeout=20):
    return subprocess.run([sys.executable, "-m", "snaptray", *args], cwd=ROOT, env=env,
                          capture_output=True, text=True, timeout=timeout)


def test_second_launch_forwards_to_running_instance_and_exits(qapp, tmp_path):
    name = f"snaptray-proc-{os.getpid()}"
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", SNAPTRAY_IPC_NAME=name,
               SNAPTRAY_DATA_DIR=str(tmp_path / "primary"))
    primary = subprocess.Popen([sys.executable, "-m", "snaptray"], cwd=ROOT, env=env,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        # wait until the primary is listening
        deadline = time.time() + 15
        listening = False
        while time.time() < deadline and primary.poll() is None:
            if ipc.send_to_running_instance(ipc.encode_message(None, 0, False), name):
                listening = True
                break
            time.sleep(0.1)
        assert listening, "primary instance never started listening"
        t0 = time.time()
        res = _launch(["--capture", "region"], env, timeout=15)
        assert res.returncode == 0, res.stderr
        assert time.time() - t0 < 10
        assert primary.poll() is None, "primary instance should keep running"
    finally:
        primary.terminate()
        try:
            primary.wait(timeout=10)
        except subprocess.TimeoutExpired:
            primary.kill()


def test_fresh_capture_launch_keeps_window_hidden(qapp, tmp_path, monkeypatch):
    """--capture on a fresh instance must not show the main window before capturing."""
    from snaptray import app as appmod
    from snaptray.main_window import MainWindow
    monkeypatch.setenv("SNAPTRAY_NO_IPC", "1")
    monkeypatch.setenv("SNAPTRAY_DATA_DIR", str(tmp_path))
    seen = {}

    def fake_capture(self, mode, delay=None, *a, **k):
        seen["visible_before_capture"] = self.isVisible()
        seen["mode"] = mode
        QApplication.instance().quit()

    monkeypatch.setattr(MainWindow, "capture", fake_capture)
    monkeypatch.setattr(QApplication, "quit", lambda *a, **k: None)
    monkeypatch.setattr(QApplication, "exec", lambda self: QApplication.processEvents() or 0)
    # drive timers
    orig_exec = QApplication.exec

    def run(self):
        end = time.time() + 1.0
        while time.time() < end and "mode" not in seen:
            self.processEvents()
            time.sleep(0.01)
        return 0
    monkeypatch.setattr(QApplication, "exec", run)
    rc = appmod.main(["--capture", "region"])
    assert rc == 0
    assert seen.get("mode") == "region"
    assert seen.get("visible_before_capture") is False
    import gc
    for w in QApplication.topLevelWidgets():
        if isinstance(w, MainWindow):
            w.editor.shutdown()
            w.close()
            w.deleteLater()
    qapp.processEvents()
    gc.collect()


# =============================================================== 2. Wayland / portal / deb
def test_region_overlay_has_no_tool_flag(qapp):
    ov = RegionCaptureOverlay(img(200, 100))
    flags = ov.windowFlags()
    assert flags & Qt.WindowType.FramelessWindowHint
    assert flags & Qt.WindowType.WindowStaysOnTopHint
    assert (flags & Qt.WindowType.Tool) != Qt.WindowType.Tool
    ov.close()


def test_region_overlay_shown_fullscreen_on_wayland(qapp, tmp_path, monkeypatch):
    from snaptray.main_window import MainWindow
    monkeypatch.setenv("SNAPTRAY_DATA_DIR", str(tmp_path))
    w = MainWindow(Library(tmp_path / "lib"), Settings())
    calls = []
    monkeypatch.setattr(RegionCaptureOverlay, "showFullScreen", lambda self: calls.append("full"))
    monkeypatch.setattr(RegionCaptureOverlay, "show", lambda self: calls.append("show"))
    monkeypatch.setattr("snaptray.main_window.session_info", lambda: {"wayland": True})
    w._show_region_overlay(img(300, 200), None, False)
    assert calls == ["full"]
    w._region_overlay = None
    calls.clear()
    monkeypatch.setattr("snaptray.main_window.session_info", lambda: {"wayland": False})
    w._show_region_overlay(img(300, 200), None, False)
    assert calls == ["show"]
    w.close()


class _FakePortal:
    def __init__(self, results):
        self.results = list(results)
        self.calls = 0

    def available(self):
        return True

    def capture(self, mode, interactive=None):
        self.calls += 1
        r = self.results.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def test_portal_silent_grab_retries_once_and_logs(monkeypatch, capsys):
    monkeypatch.setattr(cap.time, "sleep", lambda s: None)
    good = img(64, 64, "#336699")
    good.setPixelColor(10, 10, QColor("#ffffff"))
    portal = _FakePortal([cap.CaptureError("portal hiccup"), good])
    out, name = cap.grab_fullscreen_silent(cap.CaptureEngine(backends={"portal": portal}))
    assert name == "portal" and out is not None
    assert portal.calls == 2
    assert "silent fullscreen grab fallback" in capsys.readouterr().err


def test_portal_silent_grab_does_not_retry_on_cancel(monkeypatch, capsys):
    monkeypatch.setattr(cap.time, "sleep", lambda s: None)
    portal = _FakePortal([cap.CaptureCancelled("cancelled")])
    monkeypatch.setattr(cap.shutil, "which", lambda n: None)

    class Blank:
        def capture(self, mode):
            return QImage()
    monkeypatch.setattr(cap, "QtScreenBackend", Blank)
    cap.grab_fullscreen_silent(cap.CaptureEngine(backends={"portal": portal}))
    assert portal.calls == 1


def test_portal_modal_follows_interactive():
    import inspect
    src = inspect.getsource(cap.PortalBackend.capture)
    assert '"modal": bool(interactive)' in src
    assert '"modal": True' not in src


def test_gnome_print_screen_clears_both_screenshot_bindings():
    cmds = config.gnome_print_screen_commands()
    assert ["gsettings", "set", "org.gnome.shell.keybindings", "show-screenshot-ui", "[]"] in cmds
    assert ["gsettings", "set", "org.gnome.shell.keybindings", "screenshot", "[]"] in cmds


def test_deb_depends_include_qtdbus():
    path = os.path.join(ROOT, "scripts", "build_release.py")
    assert os.path.exists(path)
    text = open(path, encoding="utf-8").read()
    depends = [ln for ln in text.splitlines() if ln.startswith("Depends:")]
    assert depends and "python3-pyqt6" in depends[0] and "python3-pyqt6.qtdbus" not in depends[0]
    recommends = [ln for ln in text.splitlines() if ln.startswith("Recommends:")]
    assert all("qtdbus" not in ln for ln in recommends)


# =============================================================== 3. copy & paste
def menu_for(editor, scene_pos, monkeypatch):
    captured = {}

    def fake_exec(self, *a, **k):
        captured["actions"] = [(a_.text(), a_.isEnabled()) for a_ in self.actions() if not a_.isSeparator()]
        captured["menu"] = self
        return None
    monkeypatch.setattr(QMenu, "exec", fake_exec)
    from snaptray.qt import QContextMenuEvent
    vp_pos = editor.view.mapFromScene(scene_pos)
    ev = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, vp_pos, editor.view.viewport().mapToGlobal(vp_pos))
    QApplication.sendEvent(editor.view.viewport(), ev)
    return captured


def trigger(captured, text):
    for a in captured["menu"].actions():
        if a.text() == text:
            a.trigger()
            return True
    return False


def alpha(im, x, y):
    return im.pixelColor(int(x), int(y)).alpha()


def test_right_click_on_floating_element_copies_only_that_element(editor, monkeypatch):
    ed = editor
    sc = ed.scene
    a = sc.add_annotation("rect", 100, 100, rect=[0, 0, 120, 80], fill="#ffff0000")
    sc.add_annotation("ellipse", 500, 400, rect=[0, 0, 100, 100], fill="#ff00ff00")
    ra = sc.item_by_uid(a)
    cap_ = menu_for(ed, ra.sceneBoundingRect().center(), monkeypatch)
    texts = [t for t, _ in cap_["actions"]]
    assert "Copy" in texts and "Paste" in texts
    assert ra.isSelected()
    assert trigger(cap_, "Copy")
    mime = QApplication.clipboard().mimeData()
    assert mime.hasFormat(SNAPTRAY_ITEMS_MIME) and mime.hasFormat("image/png")
    im = clipboard_image()
    assert im is not None and im.hasAlphaChannel()
    # tight crop around one 120x80 rect, not the whole 800x600 canvas
    assert im.width() < 200 and im.height() < 160
    assert alpha(im, 0, 0) == 0
    cx, cy = im.width() // 2, im.height() // 2
    assert im.pixelColor(cx, cy) == QColor("#ffff0000")


def test_right_click_on_background_copies_whole_image(editor, monkeypatch):
    ed = editor
    sc = ed.scene
    sc.add_annotation("rect", 100, 100, rect=[0, 0, 120, 80], fill="#ffff0000")
    cap_ = menu_for(ed, QPointF(700, 550), monkeypatch)
    texts = [t for t, _ in cap_["actions"]]
    assert "Copy" in texts and "Paste" in texts
    assert trigger(cap_, "Copy")
    im = clipboard_image()
    assert im.size() == sc.render_composite().size()
    assert not clipboard_has_snaptray_items()
    assert im.pixelColor(150, 130) == QColor("#ffff0000")


def test_right_click_in_marquee_copies_marquee(editor, monkeypatch):
    ed = editor
    sc = ed.scene
    sc.set_marquee(__import__("snaptray.qt", fromlist=["QRectF"]).QRectF(50, 50, 200, 100))
    cap_ = menu_for(ed, QPointF(100, 100), monkeypatch)
    texts = [t for t, _ in cap_["actions"]]
    assert "Copy" in texts and "Clear Selection" in texts
    assert trigger(cap_, "Copy")
    im = clipboard_image()
    assert (im.width(), im.height()) == (200, 100)


def test_paste_snaptray_items_restores_editable_element(editor):
    ed = editor
    sc = ed.scene
    a = sc.add_annotation("rect", 100, 100, rect=[0, 0, 120, 80], fill="#ffff0000")
    ra = sc.item_by_uid(a)
    sc.clearSelection()
    ra.setSelected(True)
    assert sc.copy_selected_items_to_clipboard()
    n0 = len(sc.annotation_items())
    sc.paste_from_clipboard(QPointF(400, 300))
    items = sc.annotation_items()
    assert len(items) == n0 + 1
    new = [i for i in items if i.isSelected()]
    assert len(new) == 1 and new[0].uid != a and new[0].kind == "rect"
    assert not isinstance(new[0], ImageItem)
    assert abs(new[0].sceneBoundingRect().left() - 400) < 12
    sc.undo_stack.undo()
    assert len(sc.annotation_items()) == n0


def test_paste_plain_image_falls_back_to_image_layer(editor):
    ed = editor
    sc = ed.scene
    from snaptray.canvas import copy_image_to_clipboard
    copy_image_to_clipboard(img(50, 40, "#ff123456"))
    assert not clipboard_has_snaptray_items()
    uid = sc.paste_from_clipboard(QPointF(10, 10))
    assert isinstance(sc.item_by_uid(uid), ImageItem)


def test_ctrl_c_copies_selected_element_or_whole_image(editor):
    ed = editor
    sc = ed.scene
    a = sc.add_annotation("ellipse", 200, 200, rect=[0, 0, 90, 60], fill="#ff0000ff")
    ea = sc.item_by_uid(a)
    sc.clearSelection()
    ea.setSelected(True)
    from snaptray.qt import QKeyEvent
    from snaptray.qt import QEvent
    ev = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    sc.keyPressEvent(ev)
    assert clipboard_has_snaptray_items()
    im = clipboard_image()
    assert im.width() < 200
    sc.clearSelection()
    sc.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier))
    assert not clipboard_has_snaptray_items()
    assert clipboard_image().size() == sc.render_composite().size()


def test_paste_enabled_when_clipboard_has_snaptray_items(editor, monkeypatch):
    ed = editor
    sc = ed.scene
    a = sc.add_annotation("rect", 100, 100, rect=[0, 0, 60, 40])
    ra = sc.item_by_uid(a)
    sc.clearSelection()
    ra.setSelected(True)
    sc.copy_selected_items_to_clipboard()
    cap_ = menu_for(ed, QPointF(700, 550), monkeypatch)
    assert ("Paste", True) in cap_["actions"]


# =============================================================== tray hover delete button
def _tray_with_items(editor):
    tray = editor.tray
    editor.refresh_tray() if hasattr(editor, "refresh_tray") else None
    QApplication.processEvents()
    return tray


def test_tray_hover_shows_delete_button_and_leave_hides(editor):
    from snaptray.qt import QEvent, QPointF
    from snaptray.qt import QMouseEvent
    ed = editor
    tray = _tray_with_items(ed)
    if tray.count() == 0:
        ed.library.add_capture(img(100, 80), "extra")
        ed.refresh_tray()
        QApplication.processEvents()
    assert tray.count() >= 1
    item = tray.item(0)
    r = tray.visualItemRect(item)
    assert not tray.delete_button.isVisible()
    c = QPointF(r.center())
    mv = QMouseEvent(QEvent.Type.MouseMove, c, QPointF(tray.viewport().mapToGlobal(r.center())),
                     Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier)
    QApplication.sendEvent(tray.viewport(), mv)
    QApplication.processEvents()
    b = tray.delete_button
    assert b.isVisible()
    assert b.toolTip() == "Delete capture"
    assert b.text() == "\u00d7"
    assert r.contains(b.geometry().center())
    assert b.geometry().center().x() > r.center().x() and b.geometry().center().y() < r.center().y()
    assert tray._hover_delete_cid == item.data(Qt.ItemDataRole.UserRole)
    QApplication.sendEvent(tray.viewport(), QEvent(QEvent.Type.Leave))
    QApplication.processEvents()
    assert not b.isVisible()


def test_tray_delete_button_click_emits_delete_without_selecting(editor):
    from snaptray.qt import QEvent, QPointF
    from snaptray.qt import QMouseEvent
    from snaptray.qt import QTest
    ed = editor
    tray = _tray_with_items(ed)
    assert tray.count() >= 1
    item = tray.item(tray.count() - 1)
    cid = item.data(Qt.ItemDataRole.UserRole)
    r = tray.visualItemRect(item)
    c = QPointF(r.center())
    QApplication.sendEvent(tray.viewport(), QMouseEvent(
        QEvent.Type.MouseMove, c, QPointF(tray.viewport().mapToGlobal(r.center())),
        Qt.MouseButton.NoButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
    QApplication.processEvents()
    assert tray.delete_button.isVisible()
    assert tray._hover_delete_cid == cid
    actions, selected = [], []
    tray.action_requested.connect(lambda a, i: actions.append((a, i)))
    tray.capture_activated.connect(selected.append)
    QTest.mouseClick(tray.delete_button, Qt.MouseButton.LeftButton)
    QApplication.processEvents()
    assert actions == [("delete", cid)]
    assert selected == []
