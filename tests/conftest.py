import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from squibild.qt import QColor, QImage, QPainter
from squibild.qt import QApplication


_APP = QApplication.instance() or QApplication([])   # lives for the whole session

from squibild.qt import IS_PYQT5, QEvent, QMouseEvent, QPoint, QPointF, QTest, Qt

if IS_PYQT5 and QTest is not None:
    _orig_qtest_press = QTest.mousePress
    _orig_qtest_release = QTest.mouseRelease
    _orig_qtest_move = QTest.mouseMove
    _pressed_buttons = Qt.MouseButton.NoButton

    def _tracked_press(widget, button, modifier=Qt.KeyboardModifier.NoModifier, pos=QPoint(), delay=-1):
        global _pressed_buttons
        _pressed_buttons = button
        return _orig_qtest_press(widget, button, modifier, pos, delay)

    def _tracked_release(widget, button, modifier=Qt.KeyboardModifier.NoModifier, pos=QPoint(), delay=-1):
        global _pressed_buttons
        _pressed_buttons = Qt.MouseButton.NoButton
        return _orig_qtest_release(widget, button, modifier, pos, delay)

    def _compat_move(widget, pos=QPoint(), delay=-1):
        _orig_qtest_move(widget, pos, delay)
        pt = QPoint(pos) if isinstance(pos, QPoint) else pos.toPoint()
        ev = QMouseEvent(
            QEvent.Type.MouseMove,
            QPointF(pt),
            QPointF(widget.mapToGlobal(pt)),
            Qt.MouseButton.NoButton,
            _pressed_buttons,
            QApplication.keyboardModifiers(),
        )
        QApplication.sendEvent(widget, ev)

    QTest.mousePress = staticmethod(_tracked_press)
    QTest.mouseRelease = staticmethod(_tracked_release)
    QTest.mouseMove = staticmethod(_compat_move)



@pytest.fixture(scope="session")
def qapp():
    return _APP


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    path = tmp_path / "data"
    monkeypatch.setenv("SQUIBILD_DATA_DIR", str(path))
    monkeypatch.setenv("SQUIBILD_DATA_DIR", str(path))
    return path


@pytest.fixture
def library(qapp, data_dir):
    from squibild.library import Library
    lib = Library()
    yield lib
    lib.close()


def make_image(w=200, h=120, color="#3366cc"):
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor(color))
    p = QPainter(img)
    for x in range(0, w, 10):    # stripes so blur/pixelate changes pixels
        p.fillRect(x, 0, 5, h, QColor("white"))
    p.end()
    return img


@pytest.fixture
def scene(qapp):
    from squibild.canvas import CanvasScene
    return CanvasScene(make_image())


# Qt's offscreen platform can segfault during interpreter shutdown (garbage collection
# in pytest_unconfigure) after every test has already finished, which makes CI report
# exit code 139. Exit with pytest's real status once the session is done and the
# summary has been printed, before that shutdown crash can happen.
import sys as _sys

_SESSION_EXIT_STATUS = {"code": 0}


def pytest_sessionfinish(session, exitstatus):
    _SESSION_EXIT_STATUS["code"] = int(exitstatus)


@pytest.hookimpl(tryfirst=True)
def pytest_unconfigure(config):
    _sys.stdout.flush()
    _sys.stderr.flush()
    os._exit(_SESSION_EXIT_STATUS["code"])


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_teardown(item, nextitem):
    # Session-scoped fixture teardown after the LAST test (several test modules define
    # their own session "qapp") can segfault under the offscreen Qt platform on Python
    # 3.12, before pytest_unconfigure below is reached. Once the last test has finished,
    # print the summary and exit with pytest's real status instead.
    if nextitem is None:
        try:
            capman = item.config.pluginmanager.get_plugin("capturemanager")
            if capman is not None:
                capman.suspend_global_capture(in_=True)
        except Exception:
            pass
        try:
            tr = item.config.pluginmanager.get_plugin("terminalreporter")
            if tr is not None:
                tr._tw.write("\n")
                if item.session.testsfailed:
                    tr.summary_failures()
                tr.summary_stats()
                tr._tw.flush()
        except Exception:
            pass
        _sys.stdout.flush()
        _sys.stderr.flush()
        os._exit(1 if item.session.testsfailed else 0)
