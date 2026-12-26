"""README screenshot: the capture Library view with the sidebar on the right.

    QT_QPA_PLATFORM=offscreen python scripts/readme_library_screenshot.py

Writes screenshots/library_view.png. All content is generated sample UI (no real user data).
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["SQUIBILD_DATA_DIR"] = tempfile.mkdtemp(prefix="squibild-library-shot-")

from PyQt6.QtWidgets import QApplication  # noqa: E402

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
    app.processEvents()
    w.show_library()
    w.library_view.select_ids([cid])
    app.processEvents()
    app.processEvents()
    out = ROOT / "screenshots" / "library_view.png"
    assert w.grab().save(str(out))
    print("saved", out, "current:", w.stack.currentWidget() is w.library_view)
    w.editor.shutdown()
    w.close()


if __name__ == "__main__":
    main()
