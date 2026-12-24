"""Regression: SnapTray must start when PyQt6.QtSvg / PyQt5.QtSvg is missing.

Ubuntu's python3-pyqt6 does not include PyQt6.QtSvg (it ships in the separate
python3-pyqt6.qtsvg package), and the .deb only depends on python3-pyqt6.
SnapTray 3.4.7 imported QtSvg as a hard requirement, so the app failed to start
on a stock Ubuntu install.
"""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

_CHILD = r"""
import sys
BLOCKED = {"PyQt6.QtSvg", "PyQt5.QtSvg"}

class Blocker:
    def find_spec(self, name, path=None, target=None):
        if name in BLOCKED:
            raise ImportError("blocked for test: " + name)
        return None

for m in list(sys.modules):
    if m in BLOCKED:
        del sys.modules[m]
sys.meta_path.insert(0, Blocker())

import importlib
for m in BLOCKED:
    try:
        importlib.import_module(m)
    except ImportError:
        pass
    else:
        raise SystemExit("blocker did not work for " + m)

import snaptray.qt as qt
assert qt.QtSvg is None, "QtSvg should be None when the module is missing"
assert qt.QSvgRenderer is None, "QSvgRenderer should be None when QtSvg is missing"
assert qt.QPixmap is not None
try:
    qt.DefinitelyNotAQtName
except AttributeError:
    pass
else:
    raise SystemExit("expected AttributeError")

from snaptray.qt import QApplication
app = QApplication.instance() or QApplication([])

from snaptray.icons import app_icon, app_logo_pixmap
pm = app_logo_pixmap(64)
assert not pm.isNull() and pm.width() == 64
c = pm.toImage().pixelColor(32, 32)
assert c.alpha() > 0, "fallback logo is blank"
ic = app_icon()
assert not ic.isNull()

from snaptray.editor import load_image_with_alpha
assert load_image_with_alpha(sys.argv[1]) is None, "SVG should fall back cleanly without QtSvg"
im = load_image_with_alpha(sys.argv[2])
assert im is not None and not im.isNull()

import snaptray.app  # noqa: F401
print("OK", qt.QT_API)
"""


def _have(mod):
    try:
        return importlib.util.find_spec(mod) is not None
    except (ImportError, ValueError):
        return False


def _run_blocked(tmp_path, api):
    svg = tmp_path / "x.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10">'
                   '<rect width="10" height="10" fill="red"/></svg>')
    png = ROOT / "assets" / "snaptray-128.png"
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", PYTHONPATH=str(ROOT))
    if api:
        env["SNAPTRAY_QT_API"] = api
    else:
        env.pop("SNAPTRAY_QT_API", None)
    return subprocess.run([sys.executable, "-c", _CHILD, str(svg), str(png)],
                          cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=120)


@pytest.mark.parametrize("api,mod", [("pyqt6", "PyQt6"), ("pyqt5", "PyQt5"), (None, None)])
def test_starts_without_qtsvg(tmp_path, api, mod):
    if mod and not _have(mod):
        pytest.skip(mod + " not installed")
    if mod is None and not (_have("PyQt6") or _have("PyQt5")):
        pytest.skip("no Qt binding installed")
    res = _run_blocked(tmp_path, api)
    assert res.returncode == 0, res.stdout + "\n" + res.stderr
    assert "OK" in res.stdout
