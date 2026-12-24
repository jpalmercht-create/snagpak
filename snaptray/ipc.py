"""Single-instance IPC over QLocalServer / QLocalSocket.

When SnapTray is launched (e.g. by the Print Screen binding) while another
SnapTray is already running, the new process forwards its command to the
running instance and exits, so captures open inside the existing window.
"""
from __future__ import annotations

import json
import os
import sys
import time

from .qt import QObject, QTimer, pyqtSignal
from .qt import QLocalServer, QLocalSocket

CONNECT_TIMEOUT_MS = 400
WRITE_TIMEOUT_MS = 1000


def default_server_name() -> str:
    override = os.environ.get("SNAPTRAY_IPC_NAME")
    if override:
        return override
    try:
        uid = os.getuid()
    except AttributeError:  # Windows: no uid; use the user name
        import getpass
        import re
        try:
            user = getpass.getuser()
        except Exception:
            user = os.environ.get("USERNAME") or "user"
        uid = re.sub(r"[^A-Za-z0-9_.-]", "_", user)
    return f"snaptray-ipc-{uid}"


def encode_message(capture: str | None = None, delay: int = 0, library: bool = False) -> bytes:
    payload = {"capture": capture, "delay": int(delay or 0), "library": bool(library)}
    return (json.dumps(payload) + "\n").encode("utf-8")


def decode_messages(data: bytes) -> list[dict]:
    out = []
    for line in data.decode("utf-8", "replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if isinstance(msg, dict):
            out.append(msg)
    return out


def send_to_running_instance(payload: bytes, name: str | None = None) -> bool:
    """Try to deliver *payload* to a running instance. True if delivered."""
    name = name or default_server_name()
    sock = QLocalSocket()
    sock.connectToServer(name)
    if not sock.waitForConnected(CONNECT_TIMEOUT_MS):
        return False
    sock.write(payload)
    sock.flush()
    sock.waitForBytesWritten(WRITE_TIMEOUT_MS)
    if sys.platform == "win32":
        # Windows named pipes can discard unread data when the client closes right
        # away, so keep the connection open briefly while the running instance reads.
        from .qt import QCoreApplication
        deadline = time.monotonic() + 0.3
        while time.monotonic() < deadline and sock.bytesToWrite() > 0:
            sock.waitForBytesWritten(25)
        # Let the running instance's event loop accept the connection and read the
        # command while this client is still connected.
        while time.monotonic() < deadline and sock.state() == QLocalSocket.LocalSocketState.ConnectedState:
            QCoreApplication.processEvents()
            sock.waitForReadyRead(20)
    sock.disconnectFromServer()
    if sock.state() != QLocalSocket.LocalSocketState.UnconnectedState:
        sock.waitForDisconnected(WRITE_TIMEOUT_MS)
    return True


class SingleInstanceServer(QObject):
    """Listens for commands forwarded by later SnapTray launches."""

    message_received = pyqtSignal(dict)

    def __init__(self, name: str | None = None, parent=None):
        super().__init__(parent)
        self.name = name or default_server_name()
        self.server = QLocalServer(self)
        self._clients: list[QLocalSocket] = []
        self._diag = {"new_connection": 0, "accepted": 0, "ready": 0, "disconnected": 0, "errors": []}
        self._buffers: dict[int, bytes] = {}
        self.listening = False
        # Some platforms (seen with Qt 5 on Windows named pipes) do not always deliver
        # readyRead/disconnected for a client that writes and disconnects right away.
        # Poll connected clients so forwarded commands are never lost.
        self._poll = QTimer(self)
        self._poll.setInterval(40)
        self._poll.timeout.connect(self._poll_clients)

    def _poll_clients(self):
        for sock in list(self._clients):
            try:
                if sock.bytesAvailable():
                    self._on_ready_read(sock)
                if sock.state() == QLocalSocket.LocalSocketState.UnconnectedState and sock in self._clients:
                    self._on_disconnected(sock)
            except RuntimeError:
                if sock in self._clients:
                    self._clients.remove(sock)
        if not self._clients:
            self._poll.stop()

    def listen(self) -> bool:
        if self.server.listen(self.name):
            self.listening = True
        else:
            # Nobody answered when we probed, so a leftover socket is stale.
            QLocalServer.removeServer(self.name)
            self.listening = self.server.listen(self.name)
        if self.listening:
            self.server.newConnection.connect(self._on_new_connection)
        return self.listening

    def close(self):
        if self.listening:
            self.server.close()
            QLocalServer.removeServer(self.name)
            self.listening = False

    def _on_new_connection(self):
        self._diag["new_connection"] += 1
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            if sock is None:
                continue
            self._diag["accepted"] += 1
            self._clients.append(sock)
            if not self._poll.isActive():
                self._poll.start()
            self._buffers[id(sock)] = b""
            sock.readyRead.connect(lambda s=sock: self._on_ready_read(s))
            sock.disconnected.connect(lambda s=sock: self._on_disconnected(s))
            if sock.bytesAvailable():
                self._on_ready_read(sock)

    def _on_ready_read(self, sock: QLocalSocket):
        self._diag["ready"] += 1
        buf = self._buffers.get(id(sock), b"") + bytes(sock.readAll())
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            for msg in decode_messages(line):
                self.message_received.emit(msg)
        self._buffers[id(sock)] = buf

    def _on_disconnected(self, sock: QLocalSocket):
        self._diag["disconnected"] += 1
        try:
            avail = sock.bytesAvailable()
        except RuntimeError:
            avail = -1
        raw = bytes(sock.readAll())
        self._diag["disc_avail"] = avail
        self._diag["disc_read"] = len(raw)
        self._diag["disc_buf"] = len(self._buffers.get(id(sock), b""))
        buf = self._buffers.pop(id(sock), b"") + raw
        for msg in decode_messages(buf):
            self.message_received.emit(msg)
        if sock in self._clients:
            self._clients.remove(sock)
        sock.deleteLater()
