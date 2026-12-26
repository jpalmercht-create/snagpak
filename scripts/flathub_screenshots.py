"""Render the Flathub listing screenshots (1280x800) with Squibild itself, offscreen.

    QT_QPA_PLATFORM=offscreen python scripts/flathub_screenshots.py

Writes docs/screenshots/editor-annotations.png and docs/screenshots/callout-editing.png.
All content is generated sample UI (no real user data).
"""
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# The editor's contextual toolbar gives the window a 1605 px minimum width, so render
# at a 1280/1605 scale factor: the layout stays identical and the grab is exactly 1280x800.
SCALE = 1280 / 1605
os.environ.setdefault("QT_SCALE_FACTOR", repr(SCALE))
os.environ["SQUIBILD_DATA_DIR"] = tempfile.mkdtemp(prefix="squibild-flathub-shots-")

from PyQt6.QtCore import QPointF, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

app = QApplication(sys.argv)
from headless_demo import sample_chart, sample_login  # noqa: E402
from squibild.config import Settings  # noqa: E402
from squibild.library import Library  # noqa: E402
from squibild.main_window import MainWindow  # noqa: E402

OUT = ROOT / "docs" / "screenshots"


def build_library(lib):
    now = datetime.now().replace(microsecond=0)
    docs = lib.create_folder("Training Docs")
    bugs = lib.create_folder("Bug Reports")
    lib.add_capture(sample_chart(960, 600, "Sales Dashboard - Q4", "#188038", 1),
                    title="Q4 sales dashboard", created_at=now - timedelta(days=2),
                    folder_id=docs, tags=["dashboard"], source="region")
    lib.add_capture(sample_chart(960, 600, "Server Health - Monitor", "#d93025", 3),
                    title="Server error spike", created_at=now - timedelta(days=9),
                    folder_id=bugs, tags=["bug"], source="region")
    return lib.add_capture(sample_login(), title="Users & Access page",
                           created_at=now - timedelta(minutes=5), folder_id=docs,
                           tags=["training"], source="window")


def click_item(ed, it):
    c = it.sceneBoundingRect().center()
    QTest.mouseClick(ed.view.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, ed.view.mapFromScene(c))
    app.processEvents()


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    lib = Library()
    cid = build_library(lib)
    w = MainWindow(lib, Settings())
    w.setMinimumSize(0, 0)
    w.resize(1605, round(800 / SCALE))
    w.show()
    w.open_in_editor(cid)
    ed = w.editor
    sc = ed.scene
    ed.view.fit()
    app.processEvents()

    # Screenshot 1: editor with arrow, numbered steps, callout and the library sidebar.
    sc.add_annotation("rect", 244, 244, rect=[0, 0, 300, 36],
                      stroke="#FFE53935", fill="#00000000", width=3.0)
    sc.add_annotation("step", 214, 262)
    sc.add_annotation("step", 214, 354)
    sc.add_annotation("arrow", 0, 0, p1=[640, 120], p2=[520, 250],
                      stroke="#FF1E88E5", width=5.0, curved=True)
    sc.add_annotation("callout", 640, 60, rect=[0, 0, 250, 96], tail=[-60, 70],
                      callout_style="rounded", stroke="#FF1E88E5", fill="#FFE3F2FD",
                      width=3.0, text="Find a user here", text_color="#FF0D47A1",
                      font_size=20, bold=True)
    sc.add_annotation("highlight", 776, 250, rect=[0, 0, 220, 170], fill="#66FFEB3B")
    sc.add_annotation("callout", 560, 470, rect=[0, 0, 280, 100], tail=[260, -40],
                      callout_style="rounded", stroke="#FFE53935", fill="#FFFFF8E1",
                      width=3.0, text="Never share API tokens!", text_color="#FFB71C1C",
                      font_size=20, bold=True)
    sc.clearSelection()
    ed.set_tool("select")
    ed.view.fit()
    w.statusBar().showMessage("Annotated with arrows, numbered steps and callouts")
    app.processEvents()
    app.processEvents()
    img = w.grab()
    img.setDevicePixelRatio(1.0)
    if (img.width(), img.height()) != (1280, 800):
        # The toolbar grew with the hotkey labels, so scale the grab to the listing size.
        img = img.scaled(1280, 800, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    assert img.save(str(OUT / "editor-annotations.png"))

    # Screenshot 2: a selected callout with its floating edit box.
    callouts = [i for i in sc.annotation_items() if i.kind == "callout"]
    target = callouts[-1]
    ed.set_tool("callout")
    click_item(ed, target)
    QTest.mouseMove(ed.view.viewport(), ed.view.mapFromScene(QPointF(300, 560)))
    app.processEvents()
    app.processEvents()
    w.statusBar().showMessage("Callout selected: edit text, colors, font and style in the floating edit box")
    app.processEvents()
    img = w.grab()
    img.setDevicePixelRatio(1.0)
    if (img.width(), img.height()) != (1280, 800):
        # The toolbar grew with the hotkey labels, so scale the grab to the listing size.
        img = img.scaled(1280, 800, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    assert img.save(str(OUT / "callout-editing.png"))
    print("selected:", [i.kind for i in sc.selected_annotations()],
          "popup visible:", ed.view.hover_popup.isVisible())
    ed.shutdown()
    w.close()


if __name__ == "__main__":
    main()
