"""Headless v3.3 screenshot: double-clicked Step showing inline text box + floating
font edit box, and the Step editor bar with the Text field.

    QT_QPA_PLATFORM=offscreen python scripts/headless_demo_v33.py
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["SNAPTRAY_DATA_DIR"] = tempfile.mkdtemp(prefix="snaptray-demo-v33-")

from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

app = QApplication(sys.argv)
from headless_demo import build_library  # noqa: E402
from snaptray.config import Settings  # noqa: E402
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
    sc.add_annotation("rect", 250, 250, rect=[0, 0, 160, 60], line_style="dashed")
    steps = []
    for i, (x, y) in enumerate([(225, 130), (225, 290), (225, 380)]):
        steps.append(sc.add_annotation("step", x, y, step_shape="circle", fill="#FF1E88E5", font_size=24))
    st = sc.item_by_uid(steps[2])
    sc.set_item_text(st.uid, "8")
    app.processEvents()
    ed.view.fit()
    app.processEvents()
    c = st.mapToScene(st.rect.center())
    QTest.mouseDClick(ed.view.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                      ed.view.mapFromScene(c))
    app.processEvents()
    w.statusBar().showMessage("SnapTray v3.3: Step '8' double-clicked - inline text box + floating font edit box, Step editor bar with Text field")
    app.processEvents()
    out = ROOT / "screenshots" / "editor_v3_3_step_edit.png"
    assert w.grab().save(str(out))
    hb = ed.view.hover_popup
    print("inline:", ed.view._inline_editor is not None, "popup visible:", hb.isVisible(), "mode:", hb.mode,
          "tool:", sc.tool, "bar text:", ed.step_text_edit.text())
    ed.shutdown()
    w.close()


if __name__ == "__main__":
    main()
