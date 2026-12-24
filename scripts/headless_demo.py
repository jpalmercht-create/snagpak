"""Headless verification: boots the real MainWindow with sample data and
saves screenshots of SnapTray v3 features:
  - editor_v3_draw_callout.png: Float Draw (Spray Paint), Flat Draw (Chalk),
    Eraser transparent stroke on base image leaving floating items intact,
    Circle Callout with draggable tail + active inline text editing +
    simultaneous floating Hover Edit Box (text size & text color), and Step "A".
  - cutout_vertical_view.png: Cut Out tool active showing prominent Horizontal |
    Vertical toggle buttons and a Vertical two-click preview band.

    QT_QPA_PLATFORM=offscreen python scripts/headless_demo.py
"""
import math
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["SNAPTRAY_DATA_DIR"] = tempfile.mkdtemp(prefix="snaptray-demo-v3-")

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPen
from PyQt6.QtWidgets import QApplication

app = QApplication(sys.argv)
from snaptray.config import Settings
from snaptray.library import Library
from snaptray.main_window import MainWindow


def font(px, bold=False):
    f = QFont("DejaVu Sans")
    f.setPixelSize(px)
    f.setBold(bold)
    return f


def window_frame(p, w, h, title, accent):
    p.fillRect(0, 0, w, h, QColor("#ffffff"))
    p.fillRect(0, 0, w, 38, QColor("#2d2d2d"))
    for i, c in enumerate(("#ff5f57", "#febc2e", "#28c840")):
        p.setBrush(QColor(c)); p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QRectF(w - 90 + i * 26, 12, 14, 14))
    p.setPen(QColor("#eeeeee")); p.setFont(font(14, True))
    p.drawText(16, 25, title)
    p.fillRect(0, 38, w, 54, QColor(accent))


def sample_login(w=1040, h=640):
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    p = QPainter(img); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    window_frame(p, w, h, "Account Portal - Sign in", "#0b57d0")
    p.setPen(QColor("white")); p.setFont(font(22, True)); p.drawText(24, 74, "Acme Cloud Console")
    p.fillRect(0, 92, 210, h, QColor("#f1f3f4"))
    p.setFont(font(15)); p.setPen(QColor("#3c4043"))
    for i, t in enumerate(["Dashboard", "Projects", "Billing", "Users & Access", "API Keys", "Settings"]):
        if i == 3:
            p.fillRect(8, 112 + i * 44, 194, 36, QColor("#d3e3fd"))
        p.drawText(26, 136 + i * 44, t)
    p.setPen(QColor("#202124")); p.setFont(font(24, True)); p.drawText(250, 146, "Users & Access")
    p.setFont(font(14)); p.setPen(QColor("#5f6368"))
    p.drawText(250, 174, "Manage who can sign in to this workspace.")
    cols = ["Name", "Email", "Role", "API token"]
    rows = [("Dana Whitfield", "dana@example.com", "Owner", "sk_live_8f3a91c2e7d4"),
            ("Marcus Lee", "marcus@example.com", "Admin", "sk_live_44be0c9a1f72"),
            ("Priya Raman", "priya@example.com", "Editor", "sk_live_19d8e6b3a0c5"),
            ("Tom Becker", "tom@example.com", "Viewer", "sk_live_7a2c5f81d9e0")]
    x0 = [250, 440, 670, 780]
    p.fillRect(240, 200, 760, 38, QColor("#f8f9fa"))
    p.setFont(font(14, True)); p.setPen(QColor("#202124"))
    for x, c in zip(x0, cols):
        p.drawText(x, 224, c)
    p.setFont(font(14))
    for r, row in enumerate(rows):
        y = 266 + r * 46
        p.setPen(QColor("#e0e0e0")); p.drawLine(240, y + 16, 1000, y + 16)
        p.setPen(QColor("#3c4043"))
        for x, c in zip(x0, row):
            p.drawText(x, y, c)
    p.setBrush(QColor("#0b57d0")); p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(QRectF(250, 470, 150, 42), 21, 21)
    p.setPen(QColor("white")); p.setFont(font(15, True))
    p.drawText(QRectF(250, 470, 150, 42), int(Qt.AlignmentFlag.AlignCenter), "Invite user")
    p.setPen(QPen(QColor("#dadce0"), 1)); p.setBrush(QColor("white"))
    p.drawRoundedRect(QRectF(420, 470, 165, 42), 21, 21)
    p.setPen(QColor("#0b57d0")); p.drawText(QRectF(420, 470, 165, 42), int(Qt.AlignmentFlag.AlignCenter), "Export CSV")
    p.end()
    return img


def sample_chart(w, h, title, accent, seed):
    import random
    rnd = random.Random(seed)
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    p = QPainter(img); p.setRenderHint(QPainter.RenderHint.Antialiasing)
    window_frame(p, w, h, title, accent)
    p.setPen(QColor("white")); p.setFont(font(20, True)); p.drawText(20, 72, title.split(" - ")[0])
    for i in range(3):
        p.setBrush(QColor("#f8f9fa")); p.setPen(QPen(QColor("#e0e0e0")))
        p.drawRoundedRect(QRectF(20 + i * (w - 40) / 3, 110, (w - 40) / 3 - 14, 90), 8, 8)
        p.setPen(QColor("#202124")); p.setFont(font(26, True))
        p.drawText(QPointF(36 + i * (w - 40) / 3, 168), f"{rnd.randint(12, 98)}.{rnd.randint(0, 9)}k")
    bars = 12
    bw = (w - 80) / bars
    for i in range(bars):
        bh = rnd.randint(40, h - 300)
        p.fillRect(QRectF(40 + i * bw + 6, h - 40 - bh, bw - 12, bh), QColor(accent))
    p.end()
    return img


def build_library(lib: Library):
    now = datetime.now().replace(microsecond=0)
    f_bugs = lib.create_folder("Bug Reports")
    f_sub = lib.create_folder("Security", parent_id=f_bugs)
    f_docs = lib.create_folder("Training Docs")
    samples = [
        (sample_chart(960, 600, "Sales Dashboard - Q4", "#188038", 1), "Q4 sales dashboard", now - timedelta(days=2), f_docs, ["dashboard", "metrics"]),
        (sample_chart(960, 600, "Server Health - Monitor", "#d93025", 3), "Server error spike", now - timedelta(days=9), f_bugs, ["bug", "urgent"]),
        (sample_chart(960, 600, "Traffic Report - Web", "#8430ce", 5), "Web traffic report", now - timedelta(days=40), f_docs, ["metrics"]),
    ]
    for img, title, when, folder, tags in samples:
        lib.add_capture(img, title=title, created_at=when, folder_id=folder, tags=tags, source="region")
    main = lib.add_capture(sample_login(), title="User admin page - v3 demo", created_at=now - timedelta(minutes=5),
                           folder_id=f_sub, tags=["v3", "security", "training"], source="window")
    return main


def annotate_v3(scene):
    # Transparent canvas padding on the right for floating elements
    scene.pad_canvas(24, 24, 180, 24)
    ox, oy = 24, 24

    # 1. Flat Draw (Chalk/Pencil texture) painted directly on base_image
    chalk_pts = [QPointF(ox + 250 + i * 12, oy + 558 + math.sin(i * 0.45) * 14) for i in range(28)]
    scene.flat_draw_stroke(chalk_pts, color="#FF43A047", width=10.0, texture="chalk")

    # 2. Eraser transparent stroke across base_image (shows checkerboard!)
    #    Passing RIGHT underneath a floating Step & Rounded Rect so we visibly prove
    #    floating items stay 100% intact while flattened pixels become transparent!
    erase_pts = [QPointF(ox + 30 + i * 12, oy + 495 + math.sin(i * 0.35) * 12) for i in range(24)]
    scene.erase_stroke(erase_pts, shape="circle", size=28.0, color="#00000000")

    # Floating rounded rect right over the erased base area (stays completely intact!)
    scene.add_annotation("rounded_rect", ox + 242, oy + 464, rect=[0, 0, 166, 54],
                         stroke="#FFE53935", fill="#00000000", width=4.0, shadow=True)

    # 3. Float Draw (Spray Paint Heavy) as an editable movable FreehandItem
    spray_pts = [[i * 9.0, math.sin(i * 0.4) * 18.0] for i in range(26)]
    scene.add_annotation("draw", ox + 760, oy + 125, points=spray_pts,
                         stroke="#FF8E24AA", width=12.0, texture="spray_heavy", shadow=False, seed=4242)

    # 4. Step badge edited to custom letter "A" (Hexagon) + next Step inheriting settings!
    s1 = scene.add_annotation("step", ox + 210, oy + 455, step_shape="hexagon",
                              fill="#FF1E88E5", stroke="#FFFFFFFF", width=3.0, font_size=22, shadow=True)
    scene.set_item_text(s1, "A")
    # Update s1 so Step defaults are retained, then add second step inheriting blue Hexagon!
    scene.update_items([scene.item_by_uid(s1)], "Step Style", step_shape="hexagon",
                       fill="#FF1E88E5", stroke="#FFFFFFFF", width=3.0, font_size=22, shadow=True)
    scene.add_annotation("step", ox + 210, oy + 118)

    # 5. Circle Callout with moved draggable orange tail handle, rich text styling & simultaneous edit box!
    cuid = scene.add_annotation(
        "callout", ox + 740, oy + 310,
        rect=[0, 0, 230, 145], tail=[-55, 40],
        callout_style="circle", stroke="#FFE53935", fill="#FFFFF8E1",
        width=4.0, shadow=True, text="Rotate API keys!",
        text_color="#FFB71C1C", font_size=20, bold=True,
    )
    return cuid


def main():
    lib = Library()
    cid = build_library(lib)
    w = MainWindow(lib, Settings())
    w.resize(1540, 940)
    w.show()
    w.open_in_editor(cid)
    cuid = annotate_v3(w.editor.scene)
    callout = w.editor.scene.item_by_uid(cuid)
    callout.setSelected(True)
    w.editor.set_tool("select")
    app.processEvents()
    w.editor.view.fit()
    app.processEvents()

    # Open simultaneous inline text editing + floating Hover Edit Box on the Circle Callout!
    w.editor.view.start_inline_edit(cuid)
    w.statusBar().showMessage("SnapTray v3: Float/Flat Draw (Spray Paint & Chalk), Transparent Eraser, Step 'A', Circle Callout + simultaneous Edit Box")
    app.processEvents()

    out = ROOT / "screenshots"
    out.mkdir(exist_ok=True)
    assert w.grab().save(str(out / "editor_v3_draw_callout.png"))

    # Screenshot 2: Cut Out Vertical View (prominent Horizontal | Vertical toggle buttons + Vertical 2-click preview band)
    w.editor.view._finish_inline_edit(commit=True)
    w.editor.view.hover_popup.hide_now()
    w.editor.set_tool("cutout")
    w.editor.cutout_vert_btn.setChecked(True)
    idx = w.editor.cutout_edge.findData("wave")
    w.editor.cutout_edge.setCurrentIndex(idx)
    ov = w.editor.scene.cutout_overlay
    ov.orientation = "vertical"
    ov.edge_style = "wave"
    ov.pos1 = 440
    ov.pos2 = 640
    ov.update()
    w.statusBar().showMessage("Cut Out: Vertical mode active (Wave Edge) — click 2nd line to remove band & stitch")
    app.processEvents()
    assert w.grab().save(str(out / "cutout_vertical_view.png"))

    print("v3 screenshots saved:", sorted(p.name for p in out.glob("*.png")))
    w.editor.shutdown()
    w.close()


if __name__ == "__main__":
    main()
