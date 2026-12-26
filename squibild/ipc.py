"""Single-instance IPC over QLocalServer / QLocalSocket.

When Squibild is launched (e.g. by the Print Screen binding) while another
Squibild is already running, the new process forwards its command to the
running instance and exits, so captures open inside the existing window.
"""
from __future__ import annotations

import json
import os
import time

from .qt import QCoreApplication, QObject, QTimer, pyqtSignal
from .qt import QLocalServer, QLocalSocket

CONNECT_TIMEOUT_MS = 400
WRITE_TIMEOUT_MS = 1000


def default_server_name() -> str:
    override = os.environ.get("SQUIBILD_IPC_NAME") or os.environ.get("SNAGPAK_IPC_NAME")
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
    return f"squibild-ipc-{uid}"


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
    # Wait until every byte has left this socket before closing it. On Windows,
    # QLocalServer named pipes are created with a zero-byte buffer, so the
    # overlapped write only completes once the running instance has actually
    # read the data. waitForBytesWritten() alone blocks without letting this
    # thread's event loop run, so when the server lives in the same thread (unit
    # tests) it could never accept/read and the pending write was cancelled when
    # the socket was destroyed, losing the command. Pump events while waiting so
    # a same-thread server (and the client's own completion callbacks) can run;
    # for a separate running instance this simply returns as soon as it reads.
    _wait_until_written(sock, WRITE_TIMEOUT_MS)
    sock.disconnectFromServer()
    deadline = time.monotonic() + WRITE_TIMEOUT_MS / 1000.0
    while (sock.state() != QLocalSocket.LocalSocketState.UnconnectedState
           and time.monotonic() < deadline):
        # ClosingState: Qt closes once the remaining bytes are written.
        _process_events()
        if sock.bytesToWrite() > 0:
            sock.waitForBytesWritten(20)
        elif sock.state() != QLocalSocket.LocalSocketState.UnconnectedState:
            sock.waitForDisconnected(20)
    return True


def _process_events() -> None:
    app = QCoreApplication.instance()
    if app is not None:
        app.processEvents()


def _wait_until_written(sock: QLocalSocket, timeout_ms: int) -> bool:
    deadline = time.monotonic() + timeout_ms / 1000.0
    while sock.bytesToWrite() > 0 and time.monotonic() < deadline:
        _process_events()
        if sock.bytesToWrite() > 0:
            sock.waitForBytesWritten(20)
    return sock.bytesToWrite() == 0


class SingleInstanceServer(QObject):
    """Listens for commands forwarded by later Squibild launches."""

    message_received = pyqtSignal(dict)

    def __init__(self, name: str | None = None, parent=None):
        super().__init__(parent)
        self.name = name or default_server_name()
        self.server = QLocalServer(self)
        self._clients: list[QLocalSocket] = []
        self._buffers: dict[int, bytes] = {}
        self.listening = False
        # Qt 5 on Windows does not always emit readyRead/disconnected for a named-pipe
        # client that writes and disconnects quickly, so poll connected clients too.
        self._poll = QTimer(self)
        self._poll.setInterval(40)
        self._poll.timeout.connect(self._poll_clients)

    def _poll_clients(self):
        for sock in list(self._clients):
            try:
                if sock.bytesAvailable():
                    self._on_ready_read(sock)
                if (sock.state() == QLocalSocket.LocalSocketState.UnconnectedState
                        and sock in self._clients):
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
        while self.server.hasPendingConnections():
            sock = self.server.nextPendingConnection()
            if sock is None:
                continue
            self._clients.append(sock)
            if not self._poll.isActive():
                self._poll.start()
            self._buffers[id(sock)] = b""
            sock.readyRead.connect(lambda s=sock: self._on_ready_read(s))
            sock.disconnected.connect(lambda s=sock: self._on_disconnected(s))
            if sock.bytesAvailable():
                self._on_ready_read(sock)

    def _on_ready_read(self, sock: QLocalSocket):
        buf = self._buffers.get(id(sock), b"") + bytes(sock.readAll())
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            for msg in decode_messages(line):
                self.message_received.emit(msg)
        self._buffers[id(sock)] = buf

    def _on_disconnected(self, sock: QLocalSocket):
        buf = self._buffers.pop(id(sock), b"") + bytes(sock.readAll())
        for msg in decode_messages(buf):
            self.message_received.emit(msg)
        if sock in self._clients:
            self._clients.remove(sock)
        sock.deleteLater()
