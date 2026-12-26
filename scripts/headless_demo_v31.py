"""Headless v3.1 screenshot: Library sidebar on the RIGHT, Step badge with a
custom font colour + its hover edit box showing the Text Color swatch, a Callout,
and the instant click-drag-release region overlay composited on top.

    QT_QPA_PLATFORM=offscreen python scripts/headless_demo_v31.py
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["SQUIBILD_DATA_DIR"] = tempfile.mkdtemp(prefix="squibild-demo-v31-")

from PyQt6.QtCore import QPoint, QRect, Qt
from PyQt6.QtGui import QImage, QPainter
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

app = QApplication(sys.argv)
from headless_demo import build_library, sample_login  # noqa: E402
from squibild.config import Settings  # noqa: E402
from squibild.library import Library  # noqa: E402
from squibild.main_window import MainWindow  # noqa: E402
from squibild.region_overlay import RegionCaptureOverlay  # noqa: E402


def main():
    lib = Library()
    cid = build_library(lib)
    w = MainWindow(lib, Settings())
    w.resize(1540, 940)
    w.show()
    w.open_in_editor(cid)
    sc = w.editor.scene
    sc.pad_canvas(24, 24, 24, 24)
    ox, oy = 24, 24
    s1 = sc.add_annotation("step", ox + 214, oy + 118, step_shape="circle", fill="#FF1E88E5",
                           stroke="#FFFFFFFF", width=3.0, font_size=24, shadow=True)
    step = sc.item_by_uid(s1)
    sc.update_items([step], "Step Text Color", text_color="#FFFFEB3B")
    sc.set_item_text(s1, "A")
    sc.add_annotation("step", ox + 214, oy + 462)
    cuid = sc.add_annotation("callout", ox + 700, oy + 330, rect=[0, 0, 230, 120], tail=[-50, 90],
                             callout_style="rounded", text="Mask API tokens!",
                             text_color="#FFB71C1C", font_size=20, bold=True)
    w.editor.set_tool("select")
    app.processEvents()
    w.editor.view.fit()
    app.processEvents()
    sc.on_item_hover_enter(step)
    step.setSelected(True)
    w.statusBar().showMessage("Squibild v3.1: Library sidebar on the right, Step font colour (Text Color swatch), Callout")
    app.processEvents()

    shot = w.grab()
    out = ROOT / "screenshots" / "editor_v3_1.png"
    assert shot.save(str(out))
    print("saved", out)
    w.editor.shutdown()
    w.close()


if __name__ == "__main__":
    main()
