"""Refresh the README and Flathub/metainfo screenshots from the current Squibild UI.

    xvfb-run -a -s '-screen 0 1920x1200x24' python scripts/refresh_screenshots_505.py

Writes (in place):
  screenshots/squibild_editor_hotkeys.png   main editor with menu bar, toolbar and annotations
  screenshots/library_view.png              capture Library with the sidebar on the right
  screenshots/squibild_text_popup.png       Text tool with the edit popup to the right of the text box
  screenshots/squibild_enhance_dialog.png   Enhance (Upscale) dialog
  screenshots/squibild_clarity_effect.png   Clarity live slider effect dialog
  screenshots/squibild_edit_canvas.png      Edit Canvas options bar
  screenshots/cutout_vertical_view.png      vertical Cut Out preview
  screenshots/squibild_pixel_grid_zoom.png  pixel grid at high zoom
  screenshots/insert_library_dialog.png     built-in stamp library
  screenshots/editor_v4_insert.png          inserted stamps
  docs/screenshots/editor-annotations.png   Flathub: annotated editor
  docs/screenshots/callout-editing.png      Flathub: selected callout with its edit popup
All content is generated sample UI (no real user data).
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
os.environ["SQUIBILD_DATA_DIR"] = tempfile.mkdtemp(prefix="squibild-shots-505-")
os.environ.setdefault("SQUIBILD_NO_UPDATE_CHECK", "1")
# Use the bundled Real-ESRGAN from its normal location so the Enhance dialog shows AI mode.
if (ROOT / "squibild" / "realesrgan" / "realesrgan-ncnn-vulkan").is_file():
    os.environ.setdefault("SQUIBILD_REALESRGAN_DIR", str(ROOT / "squibild" / "realesrgan"))

from PyQt6.QtCore import QPoint, QPointF, QRect, Qt, QTimer  # noqa: E402
from PyQt6.QtGui import QImage, QPainter  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialog, QSlider  # noqa: E402

app = QApplication(sys.argv)
from headless_demo import build_library  # noqa: E402
from squibild.config import Settings  # noqa: E402
from squibild.insert_dialog import StampLibraryDialog  # noqa: E402
from squibild.library import Library  # noqa: E402
from squibild.main_window import MainWindow  # noqa: E402

SHOTS = ROOT / "screenshots"
DOCS = ROOT / "docs" / "screenshots"
WIN_W, WIN_H = 1662, 1039  # 1662x1039 scales evenly to the 1280x800 Flathub size


def settle(n=8):
    for _ in range(n):
        app.processEvents()


def click_item(ed, it):
    c = it.sceneBoundingRect().center()
    QTest.mouseClick(ed.view.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, ed.view.mapFromScene(c))
    settle()


def save(img, path):
    img.setDevicePixelRatio(1.0)
    assert img.save(str(path)), path
    print("saved", path.relative_to(ROOT), img.width(), "x", img.height())


def grab_with_dialogs(w, path, pad_dialogs=True):
    """Grab the main window plus any visible child dialogs drawn on top of it."""
    settle()
    base = w.grab()
    base.setDevicePixelRatio(1.0)
    out = QImage(base.size(), QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.drawPixmap(0, 0, base)
    origin = w.mapToGlobal(QPoint(0, 0))
    for d in app.topLevelWidgets():
        if d is w or not d.isVisible() or not isinstance(d, QDialog):
            continue
        dg = d.grab()
        dg.setDevicePixelRatio(1.0)
        gp = d.mapToGlobal(QPoint(0, 0))
        # include the dialog frame if the window manager draws one
        frame = d.frameGeometry()
        off = QPoint(frame.x() - d.geometry().x(), frame.y() - d.geometry().y())
        p.drawPixmap(gp.x() - origin.x(), gp.y() - origin.y(), dg)
    p.end()
    save(out, path)


def annotate(sc):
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
    sc.add_annotation("callout", 700, 540, rect=[0, 0, 280, 90], tail=[260, -40],
                      callout_style="rounded", stroke="#FFE53935", fill="#FFFFF8E1",
                      width=3.0, text="Never share API tokens!", text_color="#FFB71C1C",
                      font_size=20, bold=True)
    sc.clearSelection()


def center_dialog(w, d):
    d.adjustSize()
    g = w.geometry()
    d.move(g.x() + (g.width() - d.width()) // 2 + 60, g.y() + (g.height() - d.height()) // 2 + 40)


def main():
    SHOTS.mkdir(exist_ok=True)
    DOCS.mkdir(parents=True, exist_ok=True)
    lib = Library()
    cid = build_library(lib)
    w = MainWindow(lib, Settings())
    w.resize(WIN_W, WIN_H)
    w.move(0, 0)
    w.show()
    w.open_in_editor(cid)
    ed = w.editor
    sc = ed.scene
    settle()

    # 1. Main editor, annotated, menu bar + toolbar.
    annotate(sc)
    ed.set_tool("select")
    ed.view.fit()
    settle()
    w.statusBar().showMessage("Annotated with arrows, numbered steps and callouts")
    settle()
    save(w.grab(), SHOTS / "squibild_editor_hotkeys.png")

    # Flathub editor shot: same scene.
    img = w.grab()
    img.setDevicePixelRatio(1.0)
    img = img.scaled(1280, 800, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    save(img, DOCS / "editor-annotations.png")

    # 2. Selected callout with its edit popup (Flathub second shot).
    cuid = sc.add_annotation("callout", 250, 440, rect=[0, 0, 230, 80], tail=[40, -60],
                             callout_style="rounded", stroke="#FF188038", fill="#FFE6F4EA",
                             width=3.0, text="Opens the invite form", text_color="#FF0D652D",
                             font_size=18, bold=True)
    citem = sc.item_by_uid(cuid)
    ed.set_tool("select")
    click_item(ed, citem)
    ed.view.hover_popup.pin_for_item(citem)
    settle()
    hb = ed.view.hover_popup
    print("callout popup x:", hb.x(), "callout right:", ed.view.mapFromScene(citem.sceneBoundingRect().topRight()))
    settle()
    w.statusBar().showMessage("Callout selected: edit text, colors, font and style in the popup to the right")
    settle()
    img = w.grab()
    img.setDevicePixelRatio(1.0)
    img = img.scaled(1280, 800, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
    save(img, DOCS / "callout-editing.png")
    sc.delete_items([citem])
    sc.clearSelection()
    ed.view.hover_popup.hide_now()
    settle()
    print("callout popup visible:", ed.view.hover_popup.isVisible())

    # 3. Text tool with popup to the right.
    sc.clearSelection()
    ed.view.hover_popup.hide_now()
    uid = sc.add_annotation("text", 0, 0, rect=[236, 556, 300, 60],
                            text="Invite a teammate", text_color="#FF0D47A1", bold=True)
    t = sc.item_by_uid(uid)
    ed.set_tool("select")
    click_item(ed, t)
    ed.view.hover_popup.pin_for_item(t)
    settle()
    w.statusBar().showMessage("Text box selected: the edit popup opens to the right")
    settle()
    save(w.grab(), SHOTS / "squibild_text_popup.png")
    print("text popup visible:", ed.view.hover_popup.isVisible(),
          "popup pos:", ed.view.hover_popup.geometry(), "text:", t.sceneBoundingRect())
    sc.delete_items([t])
    sc.clearSelection()
    ed.view.hover_popup.hide_now()
    settle()

    # 4. Edit Canvas options.
    sc.clearSelection()
    ed.view.hover_popup.hide_now()
    ed.show_canvas_bar()
    ed.view.fit()
    settle()
    save(w.grab(), SHOTS / "squibild_edit_canvas.png")

    # 5. Vertical Cut Out preview.
    ed.set_tool("cutout")
    ed.cutout_vert_btn.setChecked(True)
    idx = ed.cutout_edge.findData("wave")
    ed.cutout_edge.setCurrentIndex(idx)
    ov = sc.cutout_overlay
    ov.orientation = "vertical"
    ov.edge_style = "wave"
    ov.pos1 = 440
    ov.pos2 = 640
    ov.update()
    ed.view.fit()
    settle()
    save(w.grab(), SHOTS / "cutout_vertical_view.png")

    # 6. Pixel grid at high zoom.
    ed.set_tool("select")
    ed.view.set_zoom(32.0)
    settle()
    ed.view.centerOn(520, 300)
    ed.view.hover_popup.hide_now()
    settle()
    save(w.grab(), SHOTS / "squibild_pixel_grid_zoom.png")
    ed.view.fit()
    settle()

    # 7. Inserted stamps.
    ed.set_tool("insert")
    settle()
    save(w.grab(), SHOTS / "editor_v4_insert.png")
    ed.set_tool("select")

    # 8. Stamp library dialog.
    dlg = StampLibraryDialog(w)
    dlg.show()
    dlg.resize(760, 560)
    settle()
    print("stamp dlg", dlg.size(), dlg.minimumSize(), dlg.maximumSize())
    g = w.geometry(); dlg.move(g.x() + (g.width() - 760) // 2, g.y() + (g.height() - 560) // 2)
    settle()
    pm = dlg.grab()
    print("stamp grab", pm.size(), pm.devicePixelRatio(), dlg.geometry(), dlg.frameGeometry(), app.primaryScreen().devicePixelRatio())
    save(pm, SHOTS / "insert_library_dialog.png")
    dlg.close()
    settle()

    # 9. Library view.
    w.show_library()
    w.library_view.select_ids([cid])
    settle()
    save(w.grab(), SHOTS / "library_view.png")
    w.show_editor() if hasattr(w, "show_editor") else w.open_in_editor(cid)
    settle()

    # 10/11. Effects dialogs (modal; captured via timers).
    state = {"step": "clarity"}

    def grab_modal():
        d = app.activeModalWidget()
        print("modal:", type(d).__name__ if d else None)
        if state["step"] == "clarity":
            if d:
                for s in d.findChildren(QSlider):
                    if s.minimum() == -100 and s.maximum() == 100:
                        s.setValue(60)
            settle()
            grab_with_dialogs(w, SHOTS / "squibild_clarity_effect.png")
            if d:
                d.reject()
            state["step"] = "enhance"
            # Enhance a selected floating piece (the "Invite user" button) so the
            # Before/After preview shows a meaningful element instead of the page centre.
            # 200x150 region (4:3, same as the preview boxes) around the button.
            piece = sc.base_image.copy(QRect(225, 416, 200, 150))
            uid = sc.insert_image(piece, sc.doc_rect().center())
            it = sc.item_by_uid(uid)
            ed.set_tool("select")
            click_item(ed, it)
            ed.set_tool("select")
            settle()
            state["piece"] = it
            QTimer.singleShot(500, ed._enhance_effect)
            QTimer.singleShot(1500, grab_modal)
        else:
            settle()
            ed.view.hover_popup.hide_now()
            settle()
            grab_with_dialogs(w, SHOTS / "squibild_enhance_dialog.png")
            if d:
                d.reject()
            app.quit()

    QTimer.singleShot(400, ed._clarity_effect)
    QTimer.singleShot(1400, grab_modal)
    app.exec()
    ed.shutdown()
    w.close()


if __name__ == "__main__":
    main()
    sys.stdout.flush()
    os._exit(0)
