"""Integration test: real QtDBus transport against a fake portal on a private bus."""
import os
import shutil
import subprocess
import sys
import textwrap
import time

import pytest

from conftest import make_image

FAKE = textwrap.dedent('''
    import sys
    from PyQt6.QtCore import QCoreApplication, QTimer, pyqtSlot, pyqtClassInfo, QMetaType
    from PyQt6.QtDBus import QDBusConnection, QDBusAbstractAdaptor, QDBusMessage, QDBusObjectPath, QDBusArgument
    from PyQt6.QtCore import QObject
    URI = sys.argv[1]
    app = QCoreApplication([])
    bus = QDBusConnection.sessionBus()

    @pyqtClassInfo("D-Bus Interface", "org.freedesktop.portal.Screenshot")
    class Adaptor(QDBusAbstractAdaptor):
        def __init__(self, parent):
            super().__init__(parent)
            self.setAutoRelaySignals(False)
        @pyqtSlot(str, "QVariantMap", result=QDBusObjectPath)
        def Screenshot(self, parent_window, options):
            token = options.get("handle_token", "t")
            path = "/org/freedesktop/portal/desktop/request/fake/" + token
            def emit():
                msg = QDBusMessage.createSignal(path, "org.freedesktop.portal.Request", "Response")
                code = QDBusArgument(); code.add(0, QMetaType.Type.UInt.value)
                msg.setArguments([code, {"uri": URI}])
                bus.send(msg)
            QTimer.singleShot(150, emit)
            return QDBusObjectPath(path)

    root = QObject()
    Adaptor(root)
    bus.registerObject("/org/freedesktop/portal/desktop", root)
    if not bus.registerService("org.freedesktop.portal.Desktop"):
        print("register failed", flush=True); sys.exit(1)
    print("ready", flush=True)
    QTimer.singleShot(20000, app.quit)
    app.exec()
''')


@pytest.mark.skipif(not shutil.which("dbus-daemon"), reason="dbus-daemon not installed")
def test_qtdbus_portal_roundtrip(tmp_path):
    shot = tmp_path / "shot.png"
    # The QApplication in this test process is bound to whatever session bus
    # existed at startup, so run the client in a subprocess on the private bus.
    daemon = subprocess.Popen(["dbus-daemon", "--session", "--print-address", "--nofork"],
                              stdout=subprocess.PIPE, text=True)
    try:
        addr = daemon.stdout.readline().strip()
        env = dict(os.environ, DBUS_SESSION_BUS_ADDRESS=addr, QT_QPA_PLATFORM="offscreen")
        fake = tmp_path / "fake_portal.py"
        fake.write_text(FAKE)
        from PyQt6.QtGui import QImage
        make_image(123, 77).save(str(shot))
        srv = subprocess.Popen([sys.executable, str(fake), "file://" + str(shot)], env=env,
                               stdout=subprocess.PIPE, text=True)
        try:
            assert srv.stdout.readline().strip() == "ready"
            client = textwrap.dedent('''
                import sys
                sys.path.insert(0, %r)
                from PyQt6.QtWidgets import QApplication
                app = QApplication([])
                from snaptray.capture import PortalBackend
                b = PortalBackend(timeout_ms=5000)
                assert b.available(), "portal not visible"
                img = b.capture("region")
                print(img.width(), img.height())
            ''' % os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            out = subprocess.run([sys.executable, "-c", client], env=env, capture_output=True,
                                 text=True, timeout=30)
            assert out.returncode == 0, out.stderr
            assert out.stdout.strip().splitlines()[-1] == "123 77"
        finally:
            srv.kill()
    finally:
        daemon.kill()
