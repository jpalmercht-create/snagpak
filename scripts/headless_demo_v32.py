"""Headless v3.2 screenshots.

    QT_QPA_PLATFORM=offscreen python scripts/headless_demo_v32.py
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["SQUIBILD_DATA_DIR"] = tempfile.mkdtemp(prefix="squibild-demo-v32-")

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

app = QApplication(sys.argv)
from headless_demo import build_library  # noqa: E402
from squibild.config import Settings  # noqa: E402
from squibild.library import Library  # noqa: E402
from squibild.main_window import MainWindow  # noqa: E402


def main():
    lib = Library()
    cid = build_library(lib)
    w = MainWindow(lib, Settings())
    w.resize(1560, 940)
    w.show()
    w.open_in_editor(cid)
    ed = w.editor
    sc = ed.scene
    out = ROOT / "screenshots"

    # dashed rectangle + dotted ellipse + arrow + hexagon step + callout
    r = sc.add_annotation("rect", 250, 250, rect=[0, 0, 160, 60])
    sc.update_items([sc.item_by_uid(r)], "Border Style", line_style="dashed", width=4.0,
                    stroke="#FFE53935", fill="#00000000")
    e = sc.add_annotation("ellipse", 620, 170, rect=[0, 0, 170, 70])
    sc.update_items([sc.item_by_uid(e)], "Border Style", line_style="dotted", width=5.0,
                    stroke="#FF1E88E5", fill="#00000000")
    sc.add_annotation("arrow", 300, 600, p2=(190, -70), end_cap="filled", width=5.0)
    s = sc.add_annotation("step", 225, 130, step_shape="hexagon", fill="#FF1E88E5", font_size=24)
    c = sc.add_annotation("callout", 720, 380, rect=[0, 0, 230, 110], text="Mask API tokens!",
                          callout_style="rounded", font_size=20, bold=True)

    # Screenshot 1: Arrow tool -> Arrow contextual bar; Step hovered -> shape-only edit box
    ed.set_tool("arrow")
    app.processEvents()
    ed.view.fit()
    app.processEvents()
    step = sc.item_by_uid(s)
    sc.on_item_hover_enter(step)
    app.processEvents()
    w.statusBar().showMessage("Squibild v3.2: Arrow options bar, dashed rectangle + dotted ellipse, Step hover edit box (shape + Size, no font controls)")
    app.processEvents()
    assert w.grab().save(str(out / "editor_v3_2_arrow_bar.png"))

    # Screenshot 2: Text tool -> Text bar with outline colour & thickness; Callout double-clicked
    ed.view.hover_popup.hide_now()
    ed.set_tool("text")
    ed.text_outline_cb.setChecked(True)
    ed.text_outline_width_spin.setValue(4)
    t = sc.add_annotation("text", 300, 520, text="Outlined text", font_size=34, text_color="#FF1E88E5", outline_enabled=True,
                    outline_color="#FFFFC107", outline_width=4.0)
    app.processEvents()
    ed.view.fit()
    app.processEvents()
    co = sc.item_by_uid(c)
    center = co.mapToScene(co.rect.center())
    QTest.mouseDClick(ed.view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                      ed.view.mapFromScene(center))
    app.processEvents()
    w.statusBar().showMessage("Squibild v3.2: Text options bar with Outline color & thickness; Callout double-clicked -> inline text edit + font-only edit box")
    app.processEvents()
    assert w.grab().save(str(out / "editor_v3_2_text_edit.png"))
    print("inline editor:", ed.view._inline_editor is not None, "mode:", ed.view.hover_popup.mode)
    ed.shutdown()
    w.close()


if __name__ == "__main__":
    main()
