"""Headless v3.4 screenshots: Insert tool + editor bar + floating edit box, and the stamp library dialog.

    QT_QPA_PLATFORM=offscreen python scripts/headless_demo_v34.py
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["SNAPTRAY_DATA_DIR"] = tempfile.mkdtemp(prefix="snaptray-demo-v34-")

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

app = QApplication(sys.argv)
from headless_demo import build_library  # noqa: E402
from snaptray.config import Settings  # noqa: E402
from snaptray.insert_dialog import StampLibraryDialog  # noqa: E402
from snaptray.library import Library  # noqa: E402
from snaptray.main_window import MainWindow  # noqa: E402


def main():
    lib = Library()
    cid = build_library(lib)
    w = MainWindow(lib, Settings())
    w.resize(1560, 940)
    w.show()
    w.open_in_editor(cid)
    ed = w.editor
    sc = ed.scene
    ed.view.fit()
    app.processEvents()
    ed.set_tool("insert")

    placed = []
    for sid, (x, y), props in (
        ("check_badge", (300, 230), {}),
        ("warning", (560, 230), {"tint_color": "#ff8e24aa"}),
        ("pointer_hand", (300, 420), {}),
        ("lightbulb", (560, 420), {"opacity": 0.55}),
    ):
        uid = sc.insert_image(__import__("snaptray.stamps", fromlist=["x"]).render_stamp(sid),
                              QPointF(x, y), 110.0, stamp_id=sid)
        it = sc.item_by_uid(uid)
        if props:
            sc.update_items([it], "style", **props)
        placed.append(uid)
    app.processEvents()

    # select the Checkmark Badge by clicking it so its floating edit box persists
    it = sc.item_by_uid(placed[0])
    c = it.mapToScene(it.rect.center())
    QTest.mouseClick(ed.view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     ed.view.mapFromScene(c))
    # move the mouse away: the edit box must persist while selected
    QTest.mouseMove(ed.view.viewport(), ed.view.mapFromScene(QPointF(760, 520)))
    app.processEvents()
    w.statusBar().showMessage("SnapTray v3.4: Insert - built-in transparent stamps, Size / Color / Opacity editing")
    app.processEvents()
    out = ROOT / "screenshots" / "editor_v3_4_insert.png"
    assert w.grab().save(str(out))
    hb = ed.view.hover_popup
    print("tool:", sc.tool, "selected:", it.isSelected(), "popup visible:", hb.isVisible(),
          "popup size:", hb.width(), hb.height(), "bar W:", ed.insert_w_spin.value(),
          "images:", len([i for i in sc.annotation_items() if i.kind == "image"]))

    dlg = StampLibraryDialog(w)
    dlg.show()
    app.processEvents()
    out2 = ROOT / "screenshots" / "insert_library_dialog.png"
    assert dlg.grab().save(str(out2))
    print("dialog stamps:", len(dlg.visible_stamp_ids()))
    dlg.close()
    ed.shutdown()
    w.close()


if __name__ == "__main__":
    main()
