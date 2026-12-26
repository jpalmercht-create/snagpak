"""Entry point: squibild [--capture region|window|fullscreen] [--delay N] [--library]."""
from __future__ import annotations

import argparse
import os
import sys

from .qt import QApplication, QTimer, enable_high_dpi_scaling, qt_exec, set_desktop_file_name

from . import APP_NAME, __version__



def install_excepthook() -> None:
    """F3: Log uncaught exceptions and show an error dialog instead of killing the app."""
    import traceback
    from pathlib import Path

    def _hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_tb)
            return
        tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            sys.stderr.write(tb_text)
            sys.stderr.flush()
        except Exception:
            pass
        try:
            log_dir = Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local" / "share"))) / "squibild"
            log_dir.mkdir(parents=True, exist_ok=True)
            with (log_dir / "crash.log").open("a", encoding="utf-8") as fh:
                fh.write("\n--- Uncaught exception ---\n")
                fh.write(tb_text)
        except Exception:
            pass
        try:
            app = QApplication.instance()
            if app is not None and app.platformName() != "offscreen" and "pytest" not in sys.modules:
                from .qt import QMessageBox
                QMessageBox.critical(
                    None,
                    f"{APP_NAME} Error",
                    f"An unexpected error occurred and was logged:\n\n{exc_type.__name__}: {exc_value}",
                )
        except Exception:
            pass

    sys.excepthook = _hook


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="squibild", description="Screen capture + annotation + library")
    ap.add_argument("--capture", choices=["region", "window", "fullscreen"], help="capture immediately")
    ap.add_argument("--delay", type=int, default=0)
    ap.add_argument("--library", action="store_true", help="open in the Library view")
    ap.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    if sys.stdout is None:  # PyInstaller --windowed on Windows has no console streams
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")
    args, qt_args = ap.parse_known_args(argv)
    if sys.platform == "win32":
        from .win_hotkey import enable_windows_dpi_awareness
        enable_windows_dpi_awareness()
        try:
            # Make Windows use Squibild's own icon on the taskbar (not python.exe's).
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("JosephPalmer.Squibild")
        except Exception:
            pass
    install_excepthook()
    enable_high_dpi_scaling()
    app = QApplication.instance() or QApplication([sys.argv[0], *qt_args])
    app.setApplicationName("squibild")
    app.setApplicationDisplayName(APP_NAME)
    from .icons import app_icon
    app.setWindowIcon(app_icon())
    # Inside Flatpak the desktop entry is installed as <app-id>.desktop.
    set_desktop_file_name(app, os.environ.get("FLATPAK_ID") or "squibild"
                          if os.path.exists("/.flatpak-info") else "squibild")

    from .ipc import SingleInstanceServer, default_server_name, encode_message, send_to_running_instance

    ipc_disabled = os.environ.get("SQUIBILD_NO_IPC") == "1" or os.environ.get("SNAGPAK_NO_IPC") == "1"
    server = None
    if not ipc_disabled:
        name = default_server_name()
        payload = encode_message(args.capture, args.delay, args.library)
        if send_to_running_instance(payload, name):
            # Another Squibild is running: it handles the command in its own window.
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

    # Fresh --capture launch with no window shown: cancelling quits instead of opening Squibild.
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
    return qt_exec(app)
