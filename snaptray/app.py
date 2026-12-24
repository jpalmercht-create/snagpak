"""Entry point: snaptray [--capture region|window|fullscreen] [--delay N] [--library]."""
from __future__ import annotations

import argparse
import os
import sys

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication

from . import APP_NAME, __version__


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="snaptray", description="Screen capture + annotation + library")
    ap.add_argument("--capture", choices=["region", "window", "fullscreen"], help="capture immediately")
    ap.add_argument("--delay", type=int, default=0)
    ap.add_argument("--library", action="store_true", help="open in the Library view")
    ap.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    args, qt_args = ap.parse_known_args(argv)
    app = QApplication([sys.argv[0], *qt_args])
    app.setApplicationName("snaptray")
    app.setApplicationDisplayName(APP_NAME)
    # Inside Flatpak the desktop entry is installed as <app-id>.desktop.
    app.setDesktopFileName(os.environ.get("FLATPAK_ID") or "snaptray"
                           if os.path.exists("/.flatpak-info") else "snaptray")

    from .ipc import SingleInstanceServer, default_server_name, encode_message, send_to_running_instance

    ipc_disabled = os.environ.get("SNAPTRAY_NO_IPC") == "1"
    server = None
    if not ipc_disabled:
        name = default_server_name()
        payload = encode_message(args.capture, args.delay, args.library)
        if send_to_running_instance(payload, name):
            # Another SnapTray is running: it handles the command in its own window.
            return 0
        server = SingleInstanceServer(name, app)
        server.listen()

    from .main_window import MainWindow
    w = MainWindow()
    # Keep the app alive while the main window is hidden during a capture/overlay.
    app.setQuitOnLastWindowClosed(False)

    _orig_close = w.closeEvent

    def _close_and_quit(e):
        _orig_close(e)
        if e.isAccepted():
            app.quit()
    w.closeEvent = _close_and_quit

    if server is not None:
        def on_message(msg: dict):
            cap = msg.get("capture")
            if cap in ("region", "window", "fullscreen"):
                try:
                    delay = int(msg.get("delay") or 0)
                except (TypeError, ValueError):
                    delay = 0
                w.capture(cap, delay)
                return
            if msg.get("library"):
                w.show_library()
            w.show()
            w.raise_()
            w.activateWindow()
        server.message_received.connect(on_message)
        app.aboutToQuit.connect(server.close)

    # Fresh --capture launch with no window shown: cancelling quits instead of opening SnapTray.
    w.quit_when_capture_cancelled_hidden = bool(args.capture)

    if args.capture:
        # Fresh primary instance started for a capture: stay hidden while capturing.
        # MainWindow shows itself again when the capture finishes or is cancelled.
        if args.library:
            w.show_library()
        QTimer.singleShot(50, lambda: w.capture(args.capture, args.delay))
    else:
        w.show()
        if args.library:
            w.show_library()
    return app.exec()
