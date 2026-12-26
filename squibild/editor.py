"""The editor: tool ribbon, properties bar, contextual tool options bar, canvas and capture tray."""
from __future__ import annotations

import os

from .qt import qt_exec, event_point, QEvent, QPoint, QRect, QSize, Qt, QTimer, pyqtSignal
from .qt import QAction, QActionGroup, QColor, QIcon, QImage, QKeySequence, QPixmap
from .qt import (QApplication, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QSlider,
                             QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFontComboBox,
                             QFormLayout, QFrame, QGridLayout, QGroupBox, QHBoxLayout, QInputDialog,
                             QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem, QMenu, QPushButton, QScrollArea,
                             QRadioButton, QSizePolicy, QSpinBox, QStackedWidget, QToolBar, QToolButton,
                             QVBoxLayout, QWidget)

from . import effects
from .canvas import CanvasScene, CanvasView, copy_image_to_clipboard
from .hover_box import (BLUR_LABELS, CALLOUT_STYLE_LABELS, CAP_LABELS, FontSizeCombo, STEP_SHAPE_LABELS,
                        TEXTURE_LABELS, ColorSwatchButton)
from .icons import icon
from .items import BlurItem, ImageItem, TextItem, color_to_str, STEP_STYLE_LABELS, format_step_label
from . import stamps
from .insert_dialog import StampLibraryDialog

TOOL_SPECS = [
    ("select", "Select", "S"),
    ("draw", "Draw", "D"),
    ("erase", "Erase", "E"),
    ("arrow", "Arrow", "A"),
    ("line", "Line", "L"),
    ("rect", "Shape", "R"),
    ("ellipse", "Ellipse", "O"),
    ("callout", "Callout", "C"),
    ("text", "Text", "T"),
    ("highlight", "Highlight", "H"),
    ("blur", "Blur", "B"),
    ("step", "Step", "N"),
    ("fill", "Fill", "F"),
    ("cutout", "Cut Out", "X"),
    ("insert", "Insert", "I"),
]


def load_image_with_alpha(path: str) -> QImage | None:
    """Load PNG / SVG / WebP / JPG etc. preserving transparency (SVG rendered at 512px)."""
    p = str(path)
    if p.lower().endswith(".svg"):
        try:
            from .qt import QSvgRenderer
        except (ImportError, AttributeError):
            QSvgRenderer = None
        if QSvgRenderer is None:
            return None
        r = QSvgRenderer(p)
        if not r.isValid():
            return None
        sz = r.defaultSize()
        w, h = max(1, sz.width()), max(1, sz.height())
        k = 512.0 / max(w, h)
        img = QImage(max(1, int(round(w * k))), max(1, int(round(h * k))), QImage.Format.Format_ARGB32)
        img.fill(Qt.GlobalColor.transparent)
        from .qt import QPainter
        pt = QPainter(img)
        r.render(pt)
        pt.end()
        return img
    img = QImage(p)
    if img.isNull():
        try:
            from PIL import Image as PILImage
            import io
            pim = PILImage.open(p).convert("RGBA")
            buf = io.BytesIO()
            pim.save(buf, "PNG")
            img = QImage()
            img.loadFromData(buf.getvalue(), "PNG")
        except Exception:
            return None
    if img.isNull():
        return None
    return effects.to_argb(img)


class LiveSliderEffectDialog(QDialog):
    """#15-#20: Reusable live-preview slider dialog with Apply and Cancel."""

    def __init__(self, title: str, sliders: list[dict], on_preview=None, parent=None, note: str = ""):
        super().__init__(parent)
        self.setWindowTitle(title)
        self._on_preview = on_preview
        self._sliders: dict[str, QSlider] = {}
        self._labels: dict[str, QLabel] = {}
        self._specs = {s["key"]: s for s in sliders}

        lay = QVBoxLayout(self)
        grid = QGridLayout()
        for row, spec in enumerate(sliders):
            key = spec["key"]
            sl = QSlider(Qt.Orientation.Horizontal)
            sl.setRange(spec["min"], spec["max"])
            sl.setSingleStep(spec.get("step", 1))
            sl.setPageStep(spec.get("page", 10))
            sl.setValue(spec["default"])
            sl.setMinimumWidth(240)
            lbl = QLabel()
            lbl.setMinimumWidth(60)
            lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._sliders[key] = sl
            self._labels[key] = lbl
            grid.addWidget(QLabel(spec["label"]), row, 0)
            grid.addWidget(sl, row, 1)
            grid.addWidget(lbl, row, 2)
            sl.valueChanged.connect(lambda _v, k=key: self._updated())
        lay.addLayout(grid)
        if note:
            nl = QLabel(note)
            nl.setWordWrap(True)
            nl.setStyleSheet("color: #5f6368; font-size: 11px;")
            lay.addWidget(nl)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.apply_btn = btns.addButton("Apply", QDialogButtonBox.ButtonRole.AcceptRole)
        self.apply_btn.setDefault(True)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)
        self._updated()

    def values(self) -> dict[str, float | int]:
        out = {}
        for key, sl in self._sliders.items():
            div = self._specs[key].get("div", 1)
            out[key] = (sl.value() / div) if div != 1 else sl.value()
        return out

    def _updated(self):
        vals = self.values()
        for key, lbl in self._labels.items():
            fmt = self._specs[key].get("fmt")
            v = vals[key]
            lbl.setText(fmt(v) if callable(fmt) else str(v))
        if callable(self._on_preview):
            self._on_preview(vals)


class EnhanceDialog(QDialog):
    """#19: Enhance (Upscale) dialog with 2x/4x scale, strength slider, live before/after preview,
    built-in Lanczos + detail sharpening, and optional local Real-ESRGAN AI mode."""

    def __init__(self, source_img: QImage, realesrgan_path: str = "", parent=None, default_keep_original: bool = False):
        super().__init__(parent)
        self.setWindowTitle("Enhance / Upscale")
        self._src = effects.to_argb(source_img)
        self._realesrgan_path = realesrgan_path
        self._ai_bin = effects.find_realesrgan(realesrgan_path)
        self._gpu_probe = (
            effects.probe_vulkan_devices(self._ai_bin)
            if self._ai_bin else {"gpu_id": None, "gpu_name": "", "is_cpu_only": False, "devices": []}
        )

        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Scale:"))
        self.scale_combo = QComboBox()
        self.scale_combo.addItem("2×", 2)
        self.scale_combo.addItem("4×", 4)
        top.addWidget(self.scale_combo)
        top.addSpacing(12)
        top.addWidget(QLabel("Method:"))
        self.mode_combo = QComboBox()
        if self._ai_bin:
            self.mode_combo.addItem("AI Super-Resolution (Real-ESRGAN)", "ai")
        self.mode_combo.addItem("Fast Resampling (Lanczos + Detail)", "lanczos")
        if self._ai_bin and self._gpu_probe.get("is_cpu_only"):
            # Only a CPU/software Vulkan driver exists; default to Fast mode to avoid freezing
            idx = self.mode_combo.findData("lanczos")
            if idx >= 0:
                self.mode_combo.setCurrentIndex(idx)
        top.addWidget(self.mode_combo)
        top.addStretch(1)
        lay.addLayout(top)

        model_row = QHBoxLayout()
        model_row.addWidget(QLabel("Model:"))
        self.model_combo = QComboBox()
        self.model_combo.addItem("Screenshots & graphics (fast)", effects.AI_MODEL_SCREENSHOTS)
        self.model_combo.addItem("Photos (high detail, slow)", effects.AI_MODEL_PHOTOS)
        self.model_combo.setCurrentIndex(0)
        model_row.addWidget(self.model_combo)
        model_row.addStretch(1)
        lay.addLayout(model_row)
        self._model_row_enabled = bool(self._ai_bin)

        sr = QHBoxLayout()
        sr.addWidget(QLabel("Strength:"))
        self.strength_slider = QSlider(Qt.Orientation.Horizontal)
        self.strength_slider.setRange(0, 100)
        self.strength_slider.setValue(60)
        self.strength_slider.setMinimumWidth(220)
        self.strength_label = QLabel("60%")
        self.strength_label.setMinimumWidth(42)
        sr.addWidget(self.strength_slider, 1)
        sr.addWidget(self.strength_label)
        lay.addLayout(sr)

        self.keep_size_check = QCheckBox("Keep original size (upscale then downscale for cleaner detail)")
        self.keep_size_check.setChecked(bool(default_keep_original))
        lay.addWidget(self.keep_size_check)

        # Live Before / After preview
        prev_row = QHBoxLayout()
        self.before_lbl = QLabel()
        self.after_lbl = QLabel()
        for lbl, title in ((self.before_lbl, "Before"), (self.after_lbl, "After (Preview)")):
            box_w = QVBoxLayout()
            t = QLabel(f"<b>{title}</b>")
            t.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setFixedSize(200, 150)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.setStyleSheet("border: 1px solid #9aa0a6; background: #2b2d30;")
            box_w.addWidget(t)
            box_w.addWidget(lbl)
            prev_row.addLayout(box_w)
        lay.addLayout(prev_row)

        if self._ai_bin:
            if self._gpu_probe.get("is_cpu_only"):
                cpu_name = self._gpu_probe.get("gpu_name") or "llvmpipe"
                ai_note = (
                    f"Warning: Only a CPU/software Vulkan driver ({cpu_name}) was detected — "
                    "AI Enhance would be very slow, so Fast mode is selected."
                )
            elif self._gpu_probe.get("gpu_name"):
                ai_note = (
                    f"Offline AI super-resolution ready — GPU: {self._gpu_probe['gpu_name']} "
                    f"(device {self._gpu_probe['gpu_id']}). "
                    "Live preview uses fast mode; full AI runs on Apply."
                )
            else:
                ai_note = (
                    f"Offline AI super-resolution ready ({self._ai_bin}). "
                    "Live preview uses fast mode; full AI runs on Apply and falls back to Lanczos if no Vulkan GPU is available."
                )
        else:
            ai_note = ("Using built-in Lanczos + detail sharpening (no bundled/system Vulkan AI upscaler found). "
                       "Works completely offline.")
        self.info_label = QLabel(ai_note)
        self.info_label.setWordWrap(True)
        self.info_label.setStyleSheet("color: #5f6368; font-size: 11px;")
        lay.addWidget(self.info_label)

        self.estimate_label = QLabel("")
        self.estimate_label.setWordWrap(True)
        lay.addWidget(self.estimate_label)
        self.slow_warning_label = QLabel("")
        self.slow_warning_label.setWordWrap(True)
        self.slow_warning_label.setStyleSheet("color: #b06000; font-weight: bold;")
        self.slow_warning_label.setVisible(False)
        lay.addWidget(self.slow_warning_label)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.apply_btn = btns.addButton("Apply", QDialogButtonBox.ButtonRole.AcceptRole)
        self.apply_btn.setDefault(True)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        lay.addWidget(btns)

        self.strength_slider.valueChanged.connect(self._update_preview)
        self.scale_combo.currentIndexChanged.connect(self._update_preview)
        self.mode_combo.currentIndexChanged.connect(self._update_preview)
        self.keep_size_check.toggled.connect(self._update_preview)
        self.model_combo.currentIndexChanged.connect(self._update_preview)
        self._update_preview()

    def scale_factor(self) -> int:
        return int(self.scale_combo.currentData() or 2)

    def strength(self) -> int:
        return int(self.strength_slider.value())

    def mode(self) -> str:
        return str(self.mode_combo.currentData() or "lanczos")

    def keep_original_size(self) -> bool:
        return bool(self.keep_size_check.isChecked())

    def model(self) -> str:
        return effects.normalize_ai_model(self.model_combo.currentData())

    def estimated_seconds(self) -> float | None:
        """Size-based AI time estimate for the current choices, or None when AI won't run."""
        if not self._ai_bin or self.mode() not in ("ai", "auto") or self._gpu_probe.get("is_cpu_only"):
            return None
        return effects.estimate_ai_enhance_seconds(
            self._src.width(), self._src.height(), self.scale_factor(), self.model(),
        )

    def _update_estimate(self):
        ai_selected = self.mode() in ("ai", "auto")
        self.model_combo.setEnabled(bool(self._ai_bin) and ai_selected)
        est = self.estimated_seconds()
        if est is None:
            self.estimate_label.setText("")
            self.slow_warning_label.setVisible(False)
            return
        w, h = self._src.width(), self._src.height()
        self.estimate_label.setText(
            f"Estimated AI time for this {w}×{h} image: {effects.format_enhance_estimate(est)}."
        )
        if est > effects.AI_SLOW_WARNING_SECONDS:
            if self.model() == effects.AI_MODEL_PHOTOS:
                msg = (
                    f"Warning: the Photos model is slow on large images and may take "
                    f"{effects.format_enhance_estimate(est)}. You can keep working or cancel while it runs. "
                    "For screenshots, \"Screenshots & graphics (fast)\" is much quicker."
                )
            else:
                msg = (
                    f"Warning: this large image may take {effects.format_enhance_estimate(est)} to enhance. "
                    "You can keep working or cancel while it runs."
                )
            self.slow_warning_label.setText(msg)
            self.slow_warning_label.setVisible(True)
        else:
            self.slow_warning_label.setVisible(False)

    def _update_preview(self):
        st = self.strength()
        self.strength_label.setText(f"{st}%")
        # Preview on a small center crop (max 100x75) so dragging stays instant
        w, h = self._src.width(), self._src.height()
        cw, ch = min(w, 100), min(h, 75)
        crop = self._src.copy((w - cw) // 2, (h - ch) // 2, cw, ch)
        before_pm = QPixmap.fromImage(crop).scaled(
            200, 150, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation)
        self.before_lbl.setPixmap(before_pm)
        # Always preview fast Lanczos live while dragging; AI runs on Apply if chosen
        out, _ = effects.enhance_upscale(
            crop, scale=self.scale_factor(), strength=st, mode="lanczos",
            keep_original_size=self.keep_original_size(),
        )
        after_pm = QPixmap.fromImage(out).scaled(
            200, 150, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self.after_lbl.setPixmap(after_pm)
        self._update_estimate()


class SharpenDialog(QDialog):
    """Effects > Sharpen...: Unsharp Mask strength and radius sliders with live value labels."""

    STRENGTH_MIN, STRENGTH_MAX, STRENGTH_DEFAULT = 25, 400, 150
    RADIUS_MIN, RADIUS_MAX, RADIUS_DEFAULT = 5, 50, 20  # slider units are tenths of a pixel

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Sharpen")
        lay = QVBoxLayout(self)
        grid = QGridLayout()

        self.strength_slider = QSlider(Qt.Orientation.Horizontal)
        self.strength_slider.setRange(self.STRENGTH_MIN, self.STRENGTH_MAX)
        self.strength_slider.setSingleStep(5)
        self.strength_slider.setPageStep(25)
        self.strength_slider.setValue(self.STRENGTH_DEFAULT)
        self.strength_label = QLabel()
        self.strength_label.setMinimumWidth(48)

        self.radius_slider = QSlider(Qt.Orientation.Horizontal)
        self.radius_slider.setRange(self.RADIUS_MIN, self.RADIUS_MAX)
        self.radius_slider.setSingleStep(1)
        self.radius_slider.setPageStep(5)
        self.radius_slider.setValue(self.RADIUS_DEFAULT)
        self.radius_label = QLabel()
        self.radius_label.setMinimumWidth(48)

        grid.addWidget(QLabel("Strength"), 0, 0)
        grid.addWidget(self.strength_slider, 0, 1)
        grid.addWidget(self.strength_label, 0, 2)
        grid.addWidget(QLabel("Radius"), 1, 0)
        grid.addWidget(self.radius_slider, 1, 1)
        grid.addWidget(self.radius_label, 1, 2)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)

        self.strength_slider.valueChanged.connect(self._update_labels)
        self.radius_slider.valueChanged.connect(self._update_labels)
        self._update_labels()

        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.setMinimumWidth(340)

    def _update_labels(self, *_):
        self.strength_label.setText(f"{self.strength()}%")
        self.radius_label.setText(f"{self.radius():.1f} px")

    def strength(self) -> int:
        return int(self.strength_slider.value())

    def radius(self) -> float:
        return self.radius_slider.value() / 10.0


class CanvasSizeDialog(QDialog):
    """Exact size or directional padding, 9-point anchor and fill colour (Transparent default)."""

    def __init__(self, w: int, h: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Canvas Size")
        self.w0, self.h0 = w, h
        self.fill = QColor(0, 0, 0, 0)
        lay = QVBoxLayout(self)
        size = QGroupBox("Size (pixels)")
        sf = QFormLayout(size)
        self.width_spin = QSpinBox(); self.width_spin.setRange(1, 20000); self.width_spin.setValue(w)
        self.height_spin = QSpinBox(); self.height_spin.setRange(1, 20000); self.height_spin.setValue(h)
        sf.addRow("Width", self.width_spin)
        sf.addRow("Height", self.height_spin)
        lay.addWidget(size)
        pad = QGroupBox("Or add padding (negative trims)")
        pf = QGridLayout(pad)
        self.pads = {}
        for i, side in enumerate(("left", "top", "right", "bottom")):
            s = QSpinBox(); s.setRange(-10000, 10000)
            s.valueChanged.connect(self._pad_changed)
            self.pads[side] = s
            pf.addWidget(QLabel(side.title()), i // 2, (i % 2) * 2)
            pf.addWidget(s, i // 2, (i % 2) * 2 + 1)
        lay.addWidget(pad)
        anc = QGroupBox("Anchor")
        ag = QGridLayout(anc)
        self.anchor_group = QButtonGroup(self)
        for r in range(3):
            for c in range(3):
                b = QRadioButton()
                self.anchor_group.addButton(b, r * 3 + c)
                ag.addWidget(b, r, c, Qt.AlignmentFlag.AlignCenter)
        self.anchor_group.button(4).setChecked(True)
        lay.addWidget(anc)
        row = QHBoxLayout()
        row.addWidget(QLabel("Fill"))
        self.fill_combo = QComboBox()
        self.fill_combo.addItems(["Transparent", "White", "Black", "Custom..."])
        self.fill_combo.currentIndexChanged.connect(self._fill_changed)
        row.addWidget(self.fill_combo)
        lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _pad_changed(self):
        p = {k: s.value() for k, s in self.pads.items()}
        self.width_spin.setValue(self.w0 + p["left"] + p["right"])
        self.height_spin.setValue(self.h0 + p["top"] + p["bottom"])

    def _fill_changed(self, i):
        if i == 0:
            self.fill = QColor(0, 0, 0, 0)
        elif i == 1:
            self.fill = QColor("white")
        elif i == 2:
            self.fill = QColor("black")
        else:
            c = QColorDialog.getColor(self.fill, self, "Canvas fill",
                                      QColorDialog.ColorDialogOption.ShowAlphaChannel)
            if c.isValid():
                self.fill = c

    def uses_padding(self) -> bool:
        return any(s.value() for s in self.pads.values())

    def anchor(self) -> tuple[float, float]:
        i = self.anchor_group.checkedId()
        return ((i % 3) / 2.0, (i // 3) / 2.0)

    def apply_to(self, scene: CanvasScene):
        if self.uses_padding():
            p = {k: s.value() for k, s in self.pads.items()}
            return scene.pad_canvas(p["left"], p["top"], p["right"], p["bottom"], self.fill)
        return scene.resize_canvas(self.width_spin.value(), self.height_spin.value(), self.anchor(), self.fill)


TRAY_COLUMNS = 12
TRAY_LIMIT = 24          # 2 rows x 12 columns
TRAY_CELL_H = 104        # one thumbnail cell (icon + title), same as the old grid size
TRAY_PEEK = 30           # how much of the older (second) row peeks into view
TRAY_CARD_MAX_W = 168    # widest a thumbnail card gets (large screens); never wider than fits 12 across
TRAY_CARD_MIN_W = 24     # floor only for degenerate widths


class TrayThumb:
    """Lightweight stand-in for a QListWidgetItem: one thumbnail cell in the tray grid."""

    def __init__(self, tray: "CaptureTray", cid: int, title: str):
        self.tray, self.cid, self.title = tray, cid, title
        self.widget = QFrame(tray.container)
        self.widget.setObjectName("TrayThumb")
        self.widget.setProperty("cid", cid)
        self.widget.setProperty("active", False)
        self.widget.setCursor(Qt.CursorShape.PointingHandCursor)
        # The card must never impose a minimum width: the 240px stored thumbnail and the
        # full title would otherwise make each column ~150-170px wide, so 12 columns
        # overflow the tray and the right-hand columns get clipped (no horizontal scroll).
        self.widget.setMinimumWidth(0)
        self.widget.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        lay = QVBoxLayout(self.widget)
        lay.setContentsMargins(4, 4, 4, 2)
        lay.setSpacing(2)
        self.icon_label = QLabel(self.widget)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.text_label = QLabel(title, self.widget)
        self.text_label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        for lab in (self.icon_label, self.text_label):
            lab.setMinimumWidth(0)
            lab.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        lay.addWidget(self.icon_label, 1)
        lay.addWidget(self.text_label, 0)
        for w in (self.widget, self.icon_label, self.text_label):
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.widget.setStyleSheet(
            "QFrame#TrayThumb { background: transparent; border: 1px solid transparent; border-radius: 4px; }"
            "QFrame#TrayThumb[active=\"true\"] { background: #1a73e8; border: 1px solid #8ab4f8; }"
            "QFrame#TrayThumb QLabel { color: #e8eaed; background: transparent; border: 0; }"
        )
        self.pixmap = QPixmap()

    def data(self, role):
        if role == Qt.ItemDataRole.UserRole:
            return self.cid
        if role == Qt.ItemDataRole.DisplayRole:
            return self.title
        return None

    def setToolTip(self, tip: str):
        self.widget.setToolTip(tip)
        for w in (self.icon_label, self.text_label):
            w.setToolTip(tip)

    def toolTip(self) -> str:
        return self.widget.toolTip()

    def isSelected(self) -> bool:
        return bool(self.widget.property("active"))

    def setSelected(self, on: bool):
        self.widget.setProperty("active", bool(on))
        self.widget.style().unpolish(self.widget)
        self.widget.style().polish(self.widget)
        self.widget.update()

    def set_pixmap(self, pm: QPixmap):
        self.pixmap = pm
        self.rescale()

    def rescale(self):
        if self.pixmap.isNull():
            return
        w = max(16, self.widget.width() - 10)
        h = max(12, self.widget.height() - 26)
        self.icon_label.setPixmap(self.pixmap.scaled(QSize(w, h), Qt.AspectRatioMode.KeepAspectRatio,
                                                     Qt.TransformationMode.SmoothTransformation))
        self.elide_title()

    def elide_title(self):
        """Show the title on one line, shortened with an ellipsis when the card is narrow."""
        avail = max(8, self.widget.width() - 8)
        fm = self.text_label.fontMetrics()
        self.text_label.setText(fm.elidedText(self.title, Qt.TextElideMode.ElideRight, avail))


class CaptureTray(QScrollArea):
    """Bottom Quick Access strip: the 24 most recent captures in 2 stacked rows of 12.

    Horizontal scrolling is disabled; the second (older) row is reached with a slight
    vertical scroll. Older captures stay available in the Library sidebar / folders.
    Keeps the QListWidget-style helpers (count/item/visualItemRect) used elsewhere.
    """

    capture_activated = pyqtSignal(int)
    action_requested = pyqtSignal(str, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("CaptureTray")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setFixedHeight(TRAY_CELL_H + TRAY_PEEK + 2)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setStyleSheet(
            "QScrollArea#CaptureTray { background: #2b2f33; border: 0; border-top: 1px solid #444; }"
            "QScrollArea#CaptureTray > QWidget > QWidget { background: #2b2f33; }"
        )
        self.container = QWidget()
        self.container.setObjectName("CaptureTrayContents")
        self.container.setMinimumWidth(0)
        self.container.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        self.container.setStyleSheet("QWidget#CaptureTrayContents { background: #2b2f33; }")
        self.grid = QGridLayout(self.container)
        self.grid.setContentsMargins(4, 4, 4, 4)
        self.grid.setSpacing(4)
        for c in range(TRAY_COLUMNS):
            self.grid.setColumnStretch(c, 0)
        self.grid.setColumnStretch(TRAY_COLUMNS, 1)   # spare space (wide screens) stays on the right
        self._card_w = 0
        self.setWidget(self.container)
        self._items: list[TrayThumb] = []
        self._current: TrayThumb | None = None
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._menu)

        # Hover "x" delete button (top-right of the hovered thumbnail)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.container.setMouseTracking(True)
        self._hover_delete_cid: int | None = None
        self.delete_button = QToolButton(self.viewport())
        self.delete_button.setObjectName("TrayDeleteButton")
        self.delete_button.setText("\u00d7")
        self.delete_button.setToolTip("Delete capture")
        self.delete_button.setFixedSize(18, 18)
        self.delete_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.delete_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.delete_button.setStyleSheet(
            "QToolButton#TrayDeleteButton { background: rgba(40,40,40,215); color: white;"
            " border: 1px solid rgba(255,255,255,200); border-radius: 9px;"
            " font-weight: bold; font-size: 13px; padding: 0px; }"
            "QToolButton#TrayDeleteButton:hover { background: #d93025; border-color: white; }"
        )
        self.delete_button.clicked.connect(self._on_hover_delete_clicked)
        self.delete_button.hide()
        self.viewport().installEventFilter(self)
        self.container.installEventFilter(self)
        self.horizontalScrollBar().valueChanged.connect(lambda _v: self._hide_hover_delete())
        self.verticalScrollBar().valueChanged.connect(lambda _v: self._hide_hover_delete())

    # ---------------------------------------------------------- list-style helpers
    def count(self) -> int:
        return len(self._items)

    def item(self, i: int):
        return self._items[i] if 0 <= i < len(self._items) else None

    def items(self) -> list:
        return list(self._items)

    def currentItem(self):
        return self._current

    def setCurrentItem(self, it):
        self._current = it

    def selectedItems(self) -> list:
        return [i for i in self._items if i.isSelected()]

    def clearSelection(self):
        for i in self._items:
            i.setSelected(False)

    def visualItemRect(self, it) -> QRect:
        if it is None:
            return QRect()
        w = it.widget
        top_left = w.mapTo(self.viewport(), QPoint(0, 0))
        return QRect(top_left, w.size())

    def itemAt(self, pos: QPoint):
        """Item under a viewport position (like QListWidget.itemAt)."""
        for it in self._items:
            if self.visualItemRect(it).contains(pos):
                return it
        return None

    def grid_position(self, it) -> tuple[int, int]:
        idx = self.grid.indexOf(it.widget)
        if idx < 0:
            return (-1, -1)
        row, col, _rs, _cs = self.grid.getItemPosition(idx)
        return (row, col)

    # ---------------------------------------------------------- hover delete button
    def _hide_hover_delete(self):
        self._hover_delete_cid = None
        self.delete_button.hide()

    def _show_hover_delete_for(self, item):
        if item is None:
            self._hide_hover_delete()
            return
        cid = item.data(Qt.ItemDataRole.UserRole)
        r = self.visualItemRect(item)
        if cid is None or not r.isValid():
            self._hide_hover_delete()
            return
        b = self.delete_button
        x = min(r.right() - b.width() - 3, self.viewport().width() - b.width() - 1)
        y = max(1, r.top() + 3)
        b.move(int(x), int(y))
        self._hover_delete_cid = int(cid)
        b.show()
        b.raise_()

    def _update_hover_delete(self, pos):
        self._show_hover_delete_for(self.itemAt(pos))

    def _on_hover_delete_clicked(self):
        cid = self._hover_delete_cid
        self._hide_hover_delete()
        if cid is not None:
            # Same instant delete as right-click > Delete (no confirmation popup).
            self.action_requested.emit("delete", int(cid))

    def _viewport_pos(self, obj, ev) -> QPoint:
        pos = event_point(ev)
        if obj is self.container:
            pos = self.container.mapTo(self.viewport(), pos)
        return pos

    def eventFilter(self, obj, ev):
        if hasattr(self, "container") and obj in (self.viewport(), self.container):
            t = ev.type()
            if t == QEvent.Type.MouseMove:
                self._update_hover_delete(self._viewport_pos(obj, ev))
            elif t in (QEvent.Type.Leave, QEvent.Type.Hide):
                if obj is self.viewport():
                    self._hide_hover_delete()
            elif t in (QEvent.Type.Wheel, QEvent.Type.Resize):
                self._hide_hover_delete()
            elif t == QEvent.Type.MouseButtonRelease and ev.button() == Qt.MouseButton.LeftButton:
                it = self.itemAt(self._viewport_pos(obj, ev))
                if it is not None:
                    self.setFocus(Qt.FocusReason.MouseFocusReason)
                    self._set_current(it)
                    self.capture_activated.emit(int(it.cid))
                    return True
            elif t == QEvent.Type.ContextMenu and obj is self.container:
                self._menu(self.container.mapTo(self.viewport(), ev.pos()))
                return True
        return super().eventFilter(obj, ev)

    def leaveEvent(self, e):
        self._hide_hover_delete()
        super().leaveEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._rescale_all()

    def showEvent(self, e):
        super().showEvent(e)
        self._rescale_all()

    def column_width(self) -> int:
        """Width for one thumbnail card so that all 12 columns fit in the visible viewport."""
        vw = self.viewport().width()
        m = self.grid.contentsMargins()
        spacing = max(0, self.grid.horizontalSpacing())
        avail = vw - m.left() - m.right() - (TRAY_COLUMNS - 1) * spacing
        sb = self.verticalScrollBar()
        if len(self._items) > TRAY_COLUMNS and not sb.isVisible():
            # Reserve the vertical scrollbar before it appears so it never squeezes column 12.
            avail -= sb.sizeHint().width()
        w = avail // TRAY_COLUMNS
        return max(TRAY_CARD_MIN_W, min(TRAY_CARD_MAX_W, w))

    def _rescale_all(self):
        if not hasattr(self, "_items"):
            return
        cw = self.column_width()
        self._card_w = cw
        for it in self._items:
            it.widget.setFixedSize(cw, TRAY_CELL_H)
        if getattr(self, "container", None) is None or self.container.layout() is None:
            return
        self.container.layout().activate()
        for it in self._items:
            it.rescale()

    # ---------------------------------------------------------- keyboard
    def _set_current(self, it):
        for i in self._items:
            i.setSelected(i is it)
        self._current = it

    def keyPressEvent(self, e):
        key = e.key()
        if not self._items:
            return super().keyPressEvent(e)
        idx = self._items.index(self._current) if self._current in self._items else -1
        new = None
        if key in (Qt.Key.Key_Right,):
            new = min(len(self._items) - 1, idx + 1)
        elif key == Qt.Key.Key_Left:
            new = max(0, idx - 1)
        elif key == Qt.Key.Key_Down:
            new = min(len(self._items) - 1, (idx if idx >= 0 else -TRAY_COLUMNS) + TRAY_COLUMNS)
        elif key == Qt.Key.Key_Up:
            new = max(0, (idx if idx >= 0 else 0) - TRAY_COLUMNS)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            if self._current is not None:
                self.capture_activated.emit(int(self._current.cid))
            return
        elif key == Qt.Key.Key_Delete:
            if self._current is not None:
                self.action_requested.emit("delete", int(self._current.cid))
            return
        if new is None:
            return super().keyPressEvent(e)
        it = self._items[new]
        self._set_current(it)
        self.ensureWidgetVisible(it.widget)
        self.capture_activated.emit(int(it.cid))

    # ---------------------------------------------------------- content
    def clear(self):
        self._hide_hover_delete()
        for it in self._items:
            self.grid.removeWidget(it.widget)
            it.widget.hide()
            it.widget.setParent(None)
            it.widget.deleteLater()
        self._items = []
        self._current = None

    def populate(self, rows: list[dict], thumbs: dict, active: int | None):
        self._hide_hover_delete()
        self.clear()
        rows = list(rows)[:TRAY_LIMIT]   # only the 24 most recent captures
        for n, r in enumerate(rows):
            it = TrayThumb(self, int(r["id"]), r["title"])
            it.setToolTip(f"{r['title']}\n{r['created_at']}\nTags: {', '.join(r['tags']) or '-'}")
            pm = QPixmap.fromImage(thumbs[r["id"]]) if thumbs.get(r["id"]) is not None else QPixmap()
            row, col = divmod(n, TRAY_COLUMNS)
            self.grid.addWidget(it.widget, row, col)
            it.widget.setFixedSize(self.column_width(), TRAY_CELL_H)
            it.widget.show()
            it.set_pixmap(pm)
            self._items.append(it)
            if r["id"] == active:
                it.setSelected(True)
                self._current = it
        self._rescale_all()

    def _menu(self, pos):
        it = self.itemAt(pos)
        if it is None:
            return
        cid = it.data(Qt.ItemDataRole.UserRole)
        m = QMenu(self)
        for key, label in (("rename", "Rename..."), ("tag", "Add Tag..."), ("folder", "Move to Folder..."),
                           ("copy", "Copy to Clipboard"), ("export", "Export..."), ("delete", "Delete")):
            m.addAction(label, lambda k=key: self.action_requested.emit(k, cid))
        qt_exec(m, self.viewport().mapToGlobal(pos))


def _toggle_btn(text: str, checked: bool = False) -> QPushButton:
    b = QPushButton(text)
    b.setCheckable(True)
    b.setChecked(checked)
    b.setStyleSheet(
        "QPushButton { padding: 3px 10px; border: 1px solid #b0b8c1; border-radius: 4px; background: white; }"
        "QPushButton:checked { background: #1a73e8; color: white; border-color: #1557b0; font-weight: bold; }"
    )
    return b


def empty_editor_hint(settings=None) -> str:
    """5.0.6: hint under the faded squirrel when no image is open, naming the capture shortcut."""
    sc = (getattr(settings, "capture_shortcut", "") or "Print").strip()
    if sc.lower() in ("print", "printscreen", "print screen"):
        sc = "Print Screen"
    return f"Press {sc} to capture, or open an image"


ANCHOR_NAMES = ("top-left", "top-center", "top-right",
                "middle-left", "center", "middle-right",
                "bottom-left", "bottom-center", "bottom-right")


class EditorWidget(QWidget):
    """Annotation editor surface with Draw (Float/Flat), Erase, Cut Out (H/V),
    Fill, hover edit popup, simultaneous inline text editing and retained settings."""

    document_saved = pyqtSignal(int)
    status = pyqtSignal(str)
    blank_canvas_requested = pyqtSignal(QImage)   # New Blank Canvas -> MainWindow.add_blank_canvas
    blank_canvas_created = pyqtSignal(int)

    def __init__(self, library, settings, parent=None):
        super().__init__(parent)
        self.library = library
        self.settings = settings
        self.scenes: dict[int, CanvasScene] = {}
        self.current_id: int | None = None
        self.scene: CanvasScene | None = None
        from concurrent.futures import ThreadPoolExecutor
        self._save_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="squibild-save")
        self._last_save_future = None
        self._in_memory_thumbs: dict[int, QImage] = {}
        self._autosave = QTimer(self)
        self._autosave.setSingleShot(True)
        self._autosave.setInterval(1200)
        self._autosave.timeout.connect(self.save_current)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.ribbon = QToolBar("Tools")
        self.ribbon.setObjectName("Ribbon")
        self.ribbon.setIconSize(QSize(20, 20))
        self.ribbon.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.props = QToolBar("Properties")
        self.props.setObjectName("PropsBar")
        self.props.setIconSize(QSize(18, 18))
        self.props.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)

        self.context_frame = QFrame()
        self.context_frame.setObjectName("ContextFrame")
        self.context_frame.setStyleSheet("QFrame#ContextFrame { background: #f7f9fb; border-bottom: 1px solid #d0d7de; }")
        cfl = QHBoxLayout(self.context_frame)
        cfl.setContentsMargins(8, 3, 8, 3)
        self.context_stack = QStackedWidget()
        cfl.addWidget(self.context_stack)

        lay.addWidget(self.ribbon)
        lay.addWidget(self.props)
        lay.addWidget(self.context_frame)
        self.view = CanvasView()
        lay.addWidget(self.view, 1)
        self.view.empty_state.set_hint(empty_editor_hint(settings))
        self.tray = CaptureTray()
        lay.addWidget(self.tray)
        self._build_ribbon()
        self._build_props()
        self._build_context_pages()
        self.tray.capture_activated.connect(self.open_capture)
        self._font_preview_backup: dict[str, str] = {}
        self.apply_tool_hotkeys()
        self.view.installEventFilter(self)
        self._sync_enabled()

    # ---------------------------------------------------------------- UI
    def _build_ribbon(self):
        self._hotkey_badges: dict[str, QLabel] = {}
        self.capture_button = QToolButton()
        self.capture_button.setObjectName("RibbonCaptureBtn")
        self.capture_button.setText("Capture")
        self.capture_button.setIcon(icon("region"))
        self.capture_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.capture_button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.capture_button.setToolTip("Capture screen region (click arrow for Window, Full Screen, or Profile)")
        self.capture_button.setStyleSheet(
            "QToolButton#RibbonCaptureBtn { background: #1f3b57; color: white; border-radius: 4px; padding: 3px 6px; font-weight: bold; }"
            "QToolButton#RibbonCaptureBtn:hover { background: #2d5277; }"
        )
        self.capture_menu = QMenu(self.capture_button)
        self.capture_button.setMenu(self.capture_menu)
        self.ribbon.addWidget(self.capture_button)
        self.ribbon.addSeparator()

        self.tool_actions: dict[str, QAction] = {}
        grp = QActionGroup(self)
        grp.setExclusive(True)
        self._tool_labels: dict[str, str] = {}
        for key, label, sc in TOOL_SPECS:
            self._tool_labels[key] = label
            a = QAction(icon(key), label, self)
            a.setCheckable(True)
            a.triggered.connect(lambda _c=False, k=key: self.set_tool(k))
            grp.addAction(a)
            self.ribbon.addAction(a)
            self.tool_actions[key] = a
            if key in ("select", "erase", "step"):
                self.ribbon.addSeparator()
        self.tool_actions["select"].setChecked(True)
        self.act_canvas = QAction(icon("canvas"), "Canvas", self)
        self.act_canvas.setCheckable(True)
        self.act_canvas.setToolTip("Canvas: edit the current canvas, or create a New Blank Canvas "
                                   "(drag the white handles on the canvas border to resize)")
        self.act_canvas.triggered.connect(self.show_canvas_bar)
        self.ribbon.addAction(self.act_canvas)

        eff = QToolButton()
        eff.setText("Effects")
        eff.setIcon(icon("effects"))
        eff.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        eff.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        m = QMenu(eff)

        def _add_eff(menu: QMenu, label: str, name: str, **kw):
            act = menu.addAction(label, lambda n=name, k=kw: self.apply_effect(n, **k))
            act.setData(("preview", name, kw))
            return act

        def _wire_hover(menu: QMenu):
            menu.hovered.connect(self._on_effect_menu_hovered)
            menu.aboutToHide.connect(self._on_effect_menu_hidden)

        _add_eff(m, "Drop Shadow", "drop_shadow")
        _add_eff(m, "Border", "border")
        _add_eff(m, "Torn Edge", "torn_edge")
        m.addSeparator()
        cf = m.addMenu("Color Filters")
        _add_eff(cf, "Warm / Sepia", "color_filter", preset="warm")
        _add_eff(cf, "Cool", "color_filter", preset="cool")
        _add_eff(cf, "Vivid", "color_filter", preset="vivid")
        _add_eff(cf, "Vintage", "color_filter", preset="vintage")
        cf.addAction("Color Tint...", self._tint_effect)
        _wire_hover(cf)
        _add_eff(m, "Greyscale", "greyscale")
        _add_eff(m, "Invert Colors", "invert_colors")
        m.addSeparator()
        m.addAction("Brightness...", self._brightness_effect)
        m.addAction("Contrast...", self._contrast_effect)
        m.addAction("Clarity (Soften / Sharpen)...", self._clarity_effect)
        m.addAction("Opacity...", self._opacity_effect)
        m.addAction("Enhance (Upscale)...", self._enhance_effect)
        m.addSeparator()
        flip = m.addMenu("Flip")
        _add_eff(flip, "Flip Horizontal", "flip_horizontal")
        _add_eff(flip, "Flip Vertical", "flip_vertical")
        _wire_hover(flip)
        rot = m.addMenu("Rotate")
        _add_eff(rot, "90\u00b0 Clockwise", "rotate", angle=90)
        _add_eff(rot, "90\u00b0 Counter-Clockwise", "rotate", angle=-90)
        _add_eff(rot, "180\u00b0", "rotate", angle=180)
        rot.addAction("Custom Angle...", self._rotate_custom)
        _wire_hover(rot)
        _wire_hover(m)
        eff.setMenu(m)
        self.effects_button = eff
        self.ribbon.addWidget(eff)

    def tool_hotkey(self, key: str) -> str:
        from .config import DEFAULT_TOOL_HOTKEYS
        hks = getattr(self.settings, "tool_hotkeys", None) or {}
        v = str(hks.get(key, DEFAULT_TOOL_HOTKEYS.get(key, ""))).strip().upper()
        return v[:1] if v else ""

    def _set_button_hotkey_badge(self, key: str, btn: QWidget | None, hk: str) -> None:
        """F6: Overlay a small corner hotkey badge without changing the toolbar button's size."""
        if btn is None:
            return
        badge = self._hotkey_badges.get(key)
        if badge is None:
            badge = QLabel(btn)
            badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            badge.setStyleSheet(
                "QLabel { background: rgba(31, 59, 87, 36); color: #1f3b57; "
                "font-size: 8.5px; font-weight: 700; border-radius: 3px; padding: 0px 3px; }"
            )
            self._hotkey_badges[key] = badge

            from .qt import QEvent, QObject

            class _BadgePos(QObject):
                def eventFilter(self, obj, ev):
                    if ev.type() in (QEvent.Type.Resize, QEvent.Type.Show):
                        badge.adjustSize()
                        badge.move(max(1, obj.width() - badge.width() - 2), 1)
                        badge.raise_()
                    return False

            flt = _BadgePos(btn)
            btn.installEventFilter(flt)
            badge._pos_filter = flt
        badge.setText(hk)
        badge.setVisible(bool(hk))
        badge.adjustSize()
        badge.move(max(1, btn.width() - badge.width() - 2), 1)
        badge.raise_()

    def apply_tool_hotkeys(self) -> None:
        """#11/F6: Keep full toolbar button size; show hotkey in tooltip and corner badge."""
        for key, act in self.tool_actions.items():
            label = self._tool_labels.get(key, key.title())
            hk = self.tool_hotkey(key)
            act.setText(label)
            act.setToolTip(f"{label} ({hk})" if hk else label)
            btn = self.ribbon.widgetForAction(act)
            if btn is not None:
                btn.setStyleSheet("")
                self._set_button_hotkey_badge(key, btn, hk)
        if hasattr(self, "effects_button"):
            hk = self.tool_hotkey("effects")
            self.effects_button.setText("Effects")
            self.effects_button.setToolTip(f"Effects ({hk})" if hk else "Effects")
            self.effects_button.setStyleSheet("")
            self._set_button_hotkey_badge("effects", self.effects_button, hk)

    @staticmethod
    def _is_typing_widget(w: QWidget | None) -> bool:
        if w is None:
            return False
        from .qt import QAbstractSpinBox, QKeySequenceEdit, QPlainTextEdit, QTextEdit
        if isinstance(w, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox, QKeySequenceEdit)):
            return True
        if isinstance(w, QComboBox) and w.isEditable():
            return True
        return False

    def handle_single_key_hotkey(self, key_text: str) -> bool:
        """Trigger a tool hotkey if *key_text* matches a configured single-key tool shortcut."""
        if not key_text or len(key_text) != 1 or not self.scene:
            return False
        ch = key_text.upper()
        if ch == self.tool_hotkey("effects"):
            if hasattr(self, "effects_button") and self.effects_button.isEnabled():
                self.effects_button.showMenu()
                return True
        for key in self.tool_actions:
            if ch == self.tool_hotkey(key):
                self.set_tool(key)
                return True
        return False

    def _maybe_handle_key_event(self, ev) -> bool:
        mods = ev.modifiers()
        if mods & (Qt.KeyboardModifier.ControlModifier
                   | Qt.KeyboardModifier.AltModifier
                   | Qt.KeyboardModifier.MetaModifier):
            return False
        if getattr(self.view, "_inline_editor", None) is not None:
            return False
        fw = QApplication.focusWidget()
        if self._is_typing_widget(fw):
            return False
        txt = ev.text()
        if txt and len(txt) == 1 and txt.isalpha():
            return self.handle_single_key_hotkey(txt)
        return False

    def keyPressEvent(self, e):
        if self._maybe_handle_key_event(e):
            e.accept()
            return
        super().keyPressEvent(e)

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.Type.KeyPress and self.isVisible():
            if self._maybe_handle_key_event(ev):
                ev.accept()
                return True
        return super().eventFilter(obj, ev)

    def revert_font_preview(self) -> None:
        if not self._font_preview_backup or not self.scene:
            self._font_preview_backup.clear()
            return
        for uid, orig_fam in list(self._font_preview_backup.items()):
            it = self.scene.item_by_uid(uid)
            if it is not None:
                it.prepareGeometryChange()
                it.font_family = orig_fam
                it.update()
        self._font_preview_backup.clear()
        self.view._refresh_inline_editor_style()

    def _install_font_hover_preview(self, combo: QFontComboBox, item_kinds: tuple[str, ...]):
        """#26: Preview font family live while hovering options in the font dropdown; revert on leave/cancel."""
        from .qt import QObject

        class _RevertOnHide(QObject):
            def __init__(self, cb, parent=None):
                super().__init__(parent)
                self._cb = cb

            def eventFilter(self, _obj, ev):
                if ev.type() in (QEvent.Type.Hide, QEvent.Type.Leave):
                    self._cb()
                return False

        def _on_highlighted(idx: int):
            if not self.scene or idx < 0:
                return
            fam = combo.itemText(idx)
            if not fam:
                return
            items = [i for i in self.scene.selected_annotations() if i.kind in item_kinds]
            if not items:
                return
            for it in items:
                if it.uid not in self._font_preview_backup:
                    self._font_preview_backup[it.uid] = it.font_family
                it.prepareGeometryChange()
                it.font_family = fam
                it.update()
            self.view._refresh_inline_editor_style()

        def _commit_preview(_idx: int):
            self._font_preview_backup.clear()

        combo.highlighted.connect(_on_highlighted)
        combo.activated.connect(_commit_preview)
        v = combo.view()
        if v is not None:
            flt = _RevertOnHide(self.revert_font_preview, combo)
            v.installEventFilter(flt)

    def _label(self, t):
        l = QLabel(t)
        l.setContentsMargins(6, 0, 2, 0)
        return l

    def _build_props(self):
        s = self.settings
        p = self.props
        self.act_reset_steps = p.addAction(icon("step"), "Reset step counter", self.reset_steps)
        p.addSeparator()
        self.act_raise = p.addAction(icon("raise"), "Bring to front", lambda: self.scene and self.scene.raise_selected())
        self.act_lower = p.addAction(icon("lower"), "Send to back", lambda: self.scene and self.scene.lower_selected())
        self.act_delete = p.addAction(icon("delete"), "Delete selected (Del)", lambda: self.scene and self.scene.delete_selected())
        p.addSeparator()
        self.act_flatten_sel = p.addAction(icon("flatten"), "Flatten Selected", self.flatten_selected)
        self.act_flatten_all = p.addAction(icon("flatten"), "Flatten All", self.flatten_all)
        for a in (self.act_flatten_sel, self.act_flatten_all):
            w = p.widgetForAction(a)
            w.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        p.addSeparator()
        self.act_undo = p.addAction(icon("undo"), "Undo (Ctrl+Z)", self.undo)
        self.act_undo.setShortcut(QKeySequence.StandardKey.Undo)
        self.act_redo = p.addAction(icon("redo"), "Redo (Ctrl+Shift+Z)", self.redo)
        self.act_redo.setShortcut(QKeySequence.StandardKey.Redo)

        p.addSeparator()
        self.act_copy = p.addAction(icon("copy"), "Copy to clipboard (Ctrl+Shift+C)", self.copy_to_clipboard)
        self.act_copy.setShortcut(QKeySequence("Ctrl+Shift+C"))
        self.act_save = p.addAction(icon("save"), "Save / Export (Ctrl+S)", self.export_dialog)
        self.act_save.setShortcut(QKeySequence.StandardKey.Save)

    # ---------------------------------------------------------------- v3.2 contextual options bar
    def _page(self, title: str):
        w = QWidget()
        lay = QHBoxLayout(w); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(6)
        lay.addWidget(QLabel(f"<b>{title}</b>"))
        return w, lay

    def _add_page(self, key: str, w: QWidget, lay):
        lay.addStretch(1)
        self._ctx_pages[key] = w
        self.context_stack.addWidget(w)

    def _combo(self, items, current, cb, tip=None):
        c = QComboBox()
        for k, lab in items:
            c.addItem(lab, k)
        c.setCurrentIndex(max(0, c.findData(current)))
        c.currentIndexChanged.connect(lambda _i, cc=c: cb(cc.currentData()))
        if tip:
            c.setToolTip(tip)
        return c

    def _spin(self, lo, hi, val, cb, tip=None, decimals=0):
        sp = QDoubleSpinBox()
        sp.setRange(lo, hi); sp.setDecimals(decimals); sp.setValue(float(val))
        sp.valueChanged.connect(lambda v: cb(float(v)))
        if tip:
            sp.setToolTip(tip)
        return sp

    def _fill_controls(self, lay, color, on_color, tip):
        """Fill swatch + Transparent checkbox."""
        btn = ColorSwatchButton(color, tip, allow_transparent=True)
        cb = QCheckBox("Transparent")
        cb.setChecked(QColor(color).alpha() == 0)
        last = {"c": color if QColor(color).alpha() > 0 else "#FFFFFFFF"}
        def changed(c: QColor):
            if c.alpha() > 0:
                last["c"] = color_to_str(c)
            cb.blockSignals(True); cb.setChecked(c.alpha() == 0); cb.blockSignals(False)
            on_color(color_to_str(c))
        def toggled(on: bool):
            col = "#00000000" if on else last["c"]
            btn.set_color(QColor(col))
            on_color(col)
        btn.color_changed.connect(changed)
        cb.toggled.connect(toggled)
        lay.addWidget(btn); lay.addWidget(cb)
        return btn, cb

    def _set_opt(self, defaults: dict, kinds=(), props: dict | None = None):
        """Update sticky defaults and, when matching items are selected, update them too."""
        if self._ctx_syncing:
            return
        for k, v in defaults.items():
            self._broadcast_default(k, v)
        if self.scene is None:
            return
        items = [i for i in self.scene.selected_annotations() if not kinds or i.kind in kinds]
        if items:
            if props is None:
                props = {}
            self.scene.update_items(items, "Options", **props)

    def _build_context_pages(self):
        """Dedicated contextual options page for EVERY tool."""
        s = self.settings
        self._ctx_pages: dict[str, QWidget] = {}
        self._ctx_syncing = False
        LS = [("solid", "Solid"), ("dashed", "Dashed"), ("dotted", "Dotted")]
        SHAPES = ("rect", "rounded_rect", "ellipse", "diamond", "triangle")

        # ---- Select
        w, l = self._page("Select")
        l.addWidget(QLabel("Hover or click a floating object to select it and open its edit box; "
                           "double-click a Callout, Step or Text to edit its text; drag empty canvas for a selection box."))
        for text, fn in (("Flatten Selected", self.flatten_selected), ("Flatten All", self.flatten_all),
                         ("Delete Selected", lambda: self.scene and self.scene.delete_selected())):
            b = QPushButton(text); b.clicked.connect(lambda _c=False, f=fn: f())
            l.addWidget(b)
        self._add_page("select", w, l)

        # ---- Draw
        w, l = self._page("Draw Mode:")
        self.draw_mode_grp = QButtonGroup(self); self.draw_mode_grp.setExclusive(True)
        self.draw_float_btn = _toggle_btn("Float Draw (Editable)", s.draw_mode == "float")
        self.draw_flat_btn = _toggle_btn("Flat Draw (Paint)", s.draw_mode == "flat")
        for b in (self.draw_float_btn, self.draw_flat_btn):
            self.draw_mode_grp.addButton(b); l.addWidget(b)
        self.draw_float_btn.toggled.connect(lambda c: c and self._set_opt({"draw_mode": "float"}))
        self.draw_flat_btn.toggled.connect(lambda c: c and self._set_opt({"draw_mode": "flat"}))
        l.addWidget(QLabel("Color"))
        self.draw_color_btn = ColorSwatchButton(s.draw_color, "Draw color")
        self.draw_color_btn.color_changed.connect(
            lambda c: self._set_opt({"draw_color": color_to_str(c)}, ("freehand",), {"stroke": color_to_str(c)}))
        l.addWidget(self.draw_color_btn)
        l.addWidget(QLabel("Thickness"))
        self.draw_width_spin = self._spin(1, 50, s.draw_width, lambda v: self._set_opt(
            {"draw_width": v}, ("freehand",), {"width": v}))
        l.addWidget(self.draw_width_spin)
        l.addWidget(QLabel("Texture"))
        self.draw_texture_combo = self._combo(TEXTURE_LABELS, s.draw_texture, lambda v: self._set_opt(
            {"draw_texture": v}, ("freehand",), {"texture": v}))
        l.addWidget(self.draw_texture_combo)
        self.draw_shadow_cb = QCheckBox("Shadow"); self.draw_shadow_cb.setChecked(s.draw_shadow)
        self.draw_shadow_cb.toggled.connect(lambda v: self._set_opt(
            {"draw_shadow": bool(v)}, ("freehand",), {"shadow": bool(v)}))
        l.addWidget(self.draw_shadow_cb)
        self._add_page("draw", w, l)

        # ---- Erase
        w, l = self._page("Eraser Shape:")
        self.erase_shape_grp = QButtonGroup(self); self.erase_shape_grp.setExclusive(True)
        self.erase_circle_btn = _toggle_btn("Circle", s.erase_shape == "circle")
        self.erase_square_btn = _toggle_btn("Square", s.erase_shape == "square")
        for b in (self.erase_circle_btn, self.erase_square_btn):
            self.erase_shape_grp.addButton(b); l.addWidget(b)
        self.erase_circle_btn.toggled.connect(lambda c: c and self._set_opt({"erase_shape": "circle"}))
        self.erase_square_btn.toggled.connect(lambda c: c and self._set_opt({"erase_shape": "square"}))
        l.addWidget(QLabel("Thickness"))
        self.erase_width_spin = self._spin(2, 120, s.erase_width, lambda v: self._set_opt({"erase_width": v}))
        l.addWidget(self.erase_width_spin)
        self.erase_trans_cb = QCheckBox("Transparent")
        self.erase_trans_cb.setChecked(QColor(s.erase_color).alpha() == 0)
        self.erase_color_btn = ColorSwatchButton(s.erase_color, "Eraser color (or check Transparent)", allow_transparent=True)
        def on_erase_color(c: QColor):
            self.erase_trans_cb.blockSignals(True)
            self.erase_trans_cb.setChecked(c.alpha() == 0)
            self.erase_trans_cb.blockSignals(False)
            self._set_opt({"erase_color": color_to_str(c)})
        def on_erase_trans(checked: bool):
            col = "#00000000" if checked else "#FFFFFFFF"
            self.erase_color_btn.set_color(QColor(col))
            self._set_opt({"erase_color": col})
        self.erase_color_btn.color_changed.connect(on_erase_color)
        self.erase_trans_cb.toggled.connect(on_erase_trans)
        l.addWidget(self.erase_trans_cb)
        l.addWidget(QLabel("Color"))
        l.addWidget(self.erase_color_btn)
        l.addWidget(QLabel("<i>(Erases flattened image only)</i>"))
        self._add_page("erase", w, l)

        # ---- Arrow
        w, l = self._page("Arrow")
        l.addWidget(QLabel("Color"))
        self.arrow_color_btn = ColorSwatchButton(s.arrow_color, "Arrow color")
        self.arrow_color_btn.color_changed.connect(
            lambda c: self._set_opt({"arrow_color": color_to_str(c)}, ("arrow",), {"stroke": color_to_str(c)}))
        l.addWidget(self.arrow_color_btn)
        l.addWidget(QLabel("Thickness"))
        self.arrow_width_spin = self._spin(1, 30, s.arrow_width, lambda v: self._set_opt(
            {"arrow_width": v}, ("arrow",), {"width": v}))
        l.addWidget(self.arrow_width_spin)
        l.addWidget(QLabel("Line"))
        self.arrow_line_combo = self._combo(LS, s.arrow_line_style, lambda v: self._set_opt(
            {"arrow_line_style": v}, ("arrow",), {"line_style": v}))
        l.addWidget(self.arrow_line_combo)
        l.addWidget(QLabel("Start Cap"))
        self.arrow_start_combo = self._combo(CAP_LABELS, s.arrow_start_cap, lambda v: self._set_opt(
            {"arrow_start_cap": v}, ("arrow",), {"start_cap": v}))
        l.addWidget(self.arrow_start_combo)
        l.addWidget(QLabel("End Cap"))
        self.arrow_end_combo = self._combo(CAP_LABELS, s.arrow_end_cap, lambda v: self._set_opt(
            {"arrow_end_cap": v}, ("arrow",), {"end_cap": v}))
        l.addWidget(self.arrow_end_combo)
        self.arrow_curved_btn = _toggle_btn("Curved", s.arrow_curved)
        self.arrow_curved_btn.toggled.connect(self._arrow_curved_toggled)
        l.addWidget(self.arrow_curved_btn)
        self.arrow_shadow_cb = QCheckBox("Shadow"); self.arrow_shadow_cb.setChecked(s.arrow_shadow)
        self.arrow_shadow_cb.toggled.connect(lambda v: self._set_opt(
            {"arrow_shadow": bool(v)}, ("arrow",), {"shadow": bool(v)}))
        l.addWidget(self.arrow_shadow_cb)
        self._add_page("arrow", w, l)

        # ---- Line
        w, l = self._page("Line")
        l.addWidget(QLabel("Color"))
        self.line_color_btn = ColorSwatchButton(s.line_color, "Line color")
        self.line_color_btn.color_changed.connect(
            lambda c: self._set_opt({"line_color": color_to_str(c)}, ("line",), {"stroke": color_to_str(c)}))
        l.addWidget(self.line_color_btn)
        l.addWidget(QLabel("Thickness"))
        self.line_width_spin = self._spin(1, 30, s.line_width, lambda v: self._set_opt(
            {"line_width": v}, ("line",), {"width": v}))
        l.addWidget(self.line_width_spin)
        l.addWidget(QLabel("Line Style"))
        self.line_style_combo = self._combo(LS, s.line_style, lambda v: self._set_opt(
            {"line_style": v}, ("line",), {"line_style": v}))
        l.addWidget(self.line_style_combo)
        self.line_shadow_cb = QCheckBox("Shadow"); self.line_shadow_cb.setChecked(s.line_shadow)
        self.line_shadow_cb.toggled.connect(lambda v: self._set_opt(
            {"line_shadow": bool(v)}, ("line",), {"shadow": bool(v)}))
        l.addWidget(self.line_shadow_cb)
        self._add_page("line", w, l)

        # ---- Shape & Ellipse (shared controls, separate pages)
        def shape_border_color(c):
            self._set_opt({"shape_stroke": color_to_str(c)}, SHAPES, {"stroke": color_to_str(c)})
        def shape_fill(v):
            self._set_opt({"shape_fill": v}, SHAPES, {"fill": v})
        def shape_width(v):
            self._set_opt({"shape_width": v}, SHAPES, {"width": v})
        def shape_ls(v):
            self._set_opt({"shape_line_style": v}, SHAPES, {"line_style": v})
        def shape_shadow(v):
            self._set_opt({"shape_shadow": bool(v)}, SHAPES, {"shadow": bool(v)})

        w, l = self._page("Shape")
        l.addWidget(QLabel("Kind"))
        self.shape_kind_combo = self._combo([("rect", "Rectangle"), ("rounded_rect", "Rounded Rect"),
                                             ("diamond", "Diamond"), ("triangle", "Triangle")],
                                            s.shape_kind if s.shape_kind != "ellipse" else "rect",
                                            self._shape_kind_changed)
        l.addWidget(self.shape_kind_combo)
        l.addWidget(QLabel("Border Color"))
        self.shape_border_btn = ColorSwatchButton(s.shape_stroke, "Shape border color")
        self.shape_border_btn.color_changed.connect(shape_border_color)
        l.addWidget(self.shape_border_btn)
        l.addWidget(QLabel("Fill"))
        self.shape_fill_btn, self.shape_trans_cb = self._fill_controls(l, s.shape_fill, shape_fill, "Shape fill color")
        l.addWidget(QLabel("Thickness"))
        self.shape_width_spin = self._spin(0, 30, s.shape_width, shape_width)
        l.addWidget(self.shape_width_spin)
        l.addWidget(QLabel("Border Style"))
        self.shape_border_style = self._combo(LS, s.shape_line_style, shape_ls, "Solid / Dashed / Dotted border")
        l.addWidget(self.shape_border_style)
        self.shape_shadow_cb = QCheckBox("Shadow"); self.shape_shadow_cb.setChecked(s.shape_shadow)
        self.shape_shadow_cb.toggled.connect(shape_shadow)
        l.addWidget(self.shape_shadow_cb)
        self._add_page("rect", w, l)

        w, l = self._page("Ellipse")
        l.addWidget(QLabel("Border Color"))
        self.ellipse_border_btn = ColorSwatchButton(s.shape_stroke, "Ellipse border color")
        self.ellipse_border_btn.color_changed.connect(shape_border_color)
        l.addWidget(self.ellipse_border_btn)
        l.addWidget(QLabel("Fill"))
        self.ellipse_fill_btn, self.ellipse_trans_cb = self._fill_controls(l, s.shape_fill, shape_fill, "Ellipse fill color")
        l.addWidget(QLabel("Thickness"))
        self.ellipse_width_spin = self._spin(0, 30, s.shape_width, shape_width)
        l.addWidget(self.ellipse_width_spin)
        l.addWidget(QLabel("Border Style"))
        self.ellipse_border_style = self._combo(LS, s.shape_line_style, shape_ls, "Solid / Dashed / Dotted border")
        l.addWidget(self.ellipse_border_style)
        self.ellipse_shadow_cb = QCheckBox("Shadow"); self.ellipse_shadow_cb.setChecked(s.shape_shadow)
        self.ellipse_shadow_cb.toggled.connect(shape_shadow)
        l.addWidget(self.ellipse_shadow_cb)
        self._add_page("ellipse", w, l)

        # ---- Callout
        w, l = self._page("Callout")
        l.addWidget(QLabel("Style"))
        self.callout_style_combo = self._combo(CALLOUT_STYLE_LABELS, s.callout_style, lambda v: self._set_opt(
            {"callout_style": v}, ("callout",), {"callout_style": v}))
        l.addWidget(self.callout_style_combo)
        l.addWidget(QLabel("Border"))
        self.callout_border_btn = ColorSwatchButton(s.callout_stroke, "Callout border color")
        self.callout_border_btn.color_changed.connect(
            lambda c: self._set_opt({"callout_stroke": color_to_str(c)}, ("callout",), {"stroke": color_to_str(c)}))
        l.addWidget(self.callout_border_btn)
        l.addWidget(QLabel("Fill"))
        self.callout_fill_btn, self.callout_trans_cb = self._fill_controls(
            l, s.callout_fill, lambda v: self._set_opt({"callout_fill": v}, ("callout",), {"fill": v}), "Callout fill color")
        l.addWidget(QLabel("Thickness"))
        self.callout_width_spin = self._spin(0, 24, s.callout_width, lambda v: self._set_opt(
            {"callout_width": v}, ("callout",), {"width": v}))
        l.addWidget(self.callout_width_spin)
        self.callout_shadow_cb = QCheckBox("Shadow"); self.callout_shadow_cb.setChecked(s.callout_shadow)
        self.callout_shadow_cb.toggled.connect(lambda v: self._set_opt(
            {"callout_shadow": bool(v)}, ("callout",), {"shadow": bool(v)}))
        l.addWidget(self.callout_shadow_cb)
        l.addWidget(QLabel("Size W"))
        self.callout_w_spin = self._spin(20, 5000, s.callout_w, lambda v: self._callout_size(w=v))
        l.addWidget(self.callout_w_spin)
        l.addWidget(QLabel("H"))
        self.callout_h_spin = self._spin(20, 5000, s.callout_h, lambda v: self._callout_size(h=v))
        l.addWidget(self.callout_h_spin)
        l.addWidget(QLabel("Font"))
        self.callout_font_combo = QFontComboBox(); self.callout_font_combo.setMaximumWidth(140)
        self.callout_font_combo.setCurrentText(s.callout_font_family)
        self._install_font_hover_preview(self.callout_font_combo, ("callout",))
        self.callout_font_combo.currentTextChanged.connect(lambda v: self._set_opt(
            {"callout_font_family": v}, ("callout",), {"font_family": v}))
        l.addWidget(self.callout_font_combo)
        self.callout_font_spin = self._spin(8, 120, s.callout_font_size, lambda v: self._set_opt(
            {"callout_font_size": int(v)}, ("callout",), {"font_size": int(v)}), "Default text size")
        l.addWidget(self.callout_font_spin)
        self.callout_text_btn = ColorSwatchButton(s.callout_text_color, "Default callout text color")
        self.callout_text_btn.color_changed.connect(
            lambda c: self._set_opt({"callout_text_color": color_to_str(c)}, ("callout",), {"text_color": color_to_str(c)}))
        l.addWidget(self.callout_text_btn)
        self.callout_bold_btn = _toggle_btn("B", s.callout_bold)
        self.callout_bold_btn.setToolTip("Bold")
        self.callout_bold_btn.toggled.connect(lambda v: self._set_opt({"callout_bold": bool(v)}, ("callout",), {"bold": bool(v)}))
        l.addWidget(self.callout_bold_btn)
        self.callout_italic_btn = _toggle_btn("I", s.callout_italic)
        self.callout_italic_btn.setToolTip("Italic")
        self.callout_italic_btn.toggled.connect(lambda v: self._set_opt({"callout_italic": bool(v)}, ("callout",), {"italic": bool(v)}))
        l.addWidget(self.callout_italic_btn)
        self.callout_under_btn = _toggle_btn("U", s.callout_underline)
        self.callout_under_btn.setToolTip("Underline")
        self.callout_under_btn.toggled.connect(lambda v: self._set_opt({"callout_underline": bool(v)}, ("callout",), {"underline": bool(v)}))
        l.addWidget(self.callout_under_btn)
        l.addWidget(QLabel("Text"))
        self.callout_text_edit = QLineEdit()
        self.callout_text_edit.setMinimumWidth(120)
        self.callout_text_edit.setMaximumWidth(200)
        self.callout_text_edit.setToolTip(
            "Text inside the selected Callout; with no Callout selected, the default text for new Callouts")
        self.callout_text_edit.textEdited.connect(self._on_callout_text_edited)
        l.addWidget(self.callout_text_edit)
        self._sync_callout_text_field()
        self._add_page("callout", w, l)

        # ---- Text
        w, l = self._page("Text")
        l.addWidget(QLabel("Font:"))
        self.font_combo = QFontComboBox(); self.font_combo.setMaximumWidth(150); self.font_combo.setCurrentText(s.font_family)
        self._install_font_hover_preview(self.font_combo, ("text",))
        self.font_combo.currentTextChanged.connect(lambda v: self._set_opt({"font_family": v}, ("text",), {"font_family": v}))
        l.addWidget(self.font_combo)
        l.addWidget(QLabel("Size:"))
        self.font_spin = FontSizeCombo()
        self.font_spin.set_auto()
        self.font_size_combo = self.font_spin
        self.font_spin.size_chosen.connect(self._on_text_font_size_chosen)
        l.addWidget(self.font_spin)
        l.addWidget(QLabel("Color"))
        self.text_color_btn = ColorSwatchButton(s.text_color, "Text color")
        self.text_color_btn.color_changed.connect(
            lambda c: self._set_opt({"text_color": color_to_str(c)}, ("text",), {"text_color": color_to_str(c)}))
        l.addWidget(self.text_color_btn)
        self.text_bold_btn = _toggle_btn("B", s.text_bold)
        self.text_bold_btn.toggled.connect(lambda v: self._set_opt({"text_bold": bool(v)}, ("text",), {"bold": bool(v)}))
        l.addWidget(self.text_bold_btn)
        self.text_italic_btn = _toggle_btn("I", s.text_italic)
        self.text_italic_btn.toggled.connect(lambda v: self._set_opt({"text_italic": bool(v)}, ("text",), {"italic": bool(v)}))
        l.addWidget(self.text_italic_btn)
        self.text_under_btn = _toggle_btn("U", s.text_underline)
        self.text_under_btn.toggled.connect(lambda v: self._set_opt({"text_underline": bool(v)}, ("text",), {"underline": bool(v)}))
        l.addWidget(self.text_under_btn)
        self.text_outline_cb = QCheckBox("Outline"); self.text_outline_cb.setChecked(s.text_outline_enabled)
        self.text_outline_cb.toggled.connect(lambda v: self._set_opt(
            {"text_outline_enabled": bool(v)}, ("text",), {"outline_enabled": bool(v)}))
        l.addWidget(self.text_outline_cb)
        l.addWidget(QLabel("Outline Color"))
        self.text_outline_btn = ColorSwatchButton(s.text_outline_color, "Outline color")
        self.text_outline_btn.color_changed.connect(
            lambda c: self._set_opt({"text_outline_color": color_to_str(c)}, ("text",), {"outline_color": color_to_str(c)}))
        l.addWidget(self.text_outline_btn)
        l.addWidget(QLabel("Outline Thickness"))
        self.text_outline_width_spin = self._spin(1, 12, s.text_outline_width, lambda v: self._set_opt(
            {"text_outline_width": v}, ("text",), {"outline_width": v}), "Outline thickness (px)")
        l.addWidget(self.text_outline_width_spin)
        self.text_shadow_cb = QCheckBox("Text Shadow"); self.text_shadow_cb.setChecked(s.text_shadow)
        self.text_shadow_cb.toggled.connect(lambda v: self._set_opt(
            {"text_shadow": bool(v)}, ("text",), {"shadow": bool(v)}))
        l.addWidget(self.text_shadow_cb)
        # v3.4.4: Curved text + character size Taper
        self.text_curved_btn = _toggle_btn("Curved", getattr(s, "text_curved", False))
        self.text_curved_btn.setToolTip("Curve the text along a bendable curve (drag the orange handles)")
        self.text_curved_btn.toggled.connect(self._text_curved_toggled)
        l.addWidget(self.text_curved_btn)
        l.addWidget(QLabel("Taper"))
        self.text_taper_spin = QSpinBox()
        self.text_taper_spin.setRange(-100, 100)
        self.text_taper_spin.setSingleStep(10)
        self.text_taper_spin.setSuffix("%")
        self.text_taper_spin.setValue(int(getattr(s, "text_taper", 0)))
        self.text_taper_spin.setToolTip("Character size taper: + shrinks large -> small, - grows small -> large, 0 = uniform")
        self.text_taper_spin.valueChanged.connect(lambda v: self._text_taper_changed(int(v)))
        l.addWidget(self.text_taper_spin)
        self._add_page("text", w, l)

        # ---- Highlight
        w, l = self._page("Highlight")
        l.addWidget(QLabel("Color"))
        self.highlight_color_btn = ColorSwatchButton(s.highlight, "Highlight color")
        self.highlight_color_btn.color_changed.connect(
            lambda c: self._set_opt({"highlight": color_to_str(c)}, ("highlight",), {"fill": color_to_str(c)}))
        l.addWidget(self.highlight_color_btn)
        l.addWidget(QLabel("Opacity"))
        self.highlight_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.highlight_opacity_slider.setRange(10, 100); self.highlight_opacity_slider.setFixedWidth(120)
        self.highlight_opacity_slider.setValue(int(round(s.highlight_opacity * 100)))
        self.highlight_opacity_lbl = QLabel(f"{self.highlight_opacity_slider.value()}%")
        def on_hl_op(v):
            self.highlight_opacity_lbl.setText(f"{int(v)}%")
            self._set_opt({"highlight_opacity": int(v) / 100.0}, ("highlight",), {"opacity": int(v) / 100.0})
        self.highlight_opacity_slider.valueChanged.connect(on_hl_op)
        l.addWidget(self.highlight_opacity_slider); l.addWidget(self.highlight_opacity_lbl)
        self._add_page("highlight", w, l)

        # ---- Blur
        w, l = self._page("Blur")
        l.addWidget(QLabel("Style"))
        self.blur_style_combo = self._combo(BLUR_LABELS, s.blur_mode, lambda v: self._set_opt(
            {"blur_mode": v}, ("blur",), {"mode": v}))
        l.addWidget(self.blur_style_combo)
        l.addWidget(QLabel("Amount"))
        self.blur_amount_slider = QSlider(Qt.Orientation.Horizontal)
        self.blur_amount_slider.setRange(2, 60); self.blur_amount_slider.setFixedWidth(120)
        self.blur_amount_slider.setValue(int(s.blur_strength))
        self.blur_amount_lbl = QLabel(str(self.blur_amount_slider.value()))
        def on_blur_amt(v):
            self.blur_amount_lbl.setText(str(int(v)))
            self._set_opt({"blur_strength": int(v)}, ("blur",), {"strength": int(v)})
        self.blur_amount_slider.valueChanged.connect(on_blur_amt)
        l.addWidget(self.blur_amount_slider); l.addWidget(self.blur_amount_lbl)
        self._add_page("blur", w, l)

        # ---- Step
        w, l = self._page("Step")
        l.addWidget(QLabel("Numbering"))
        self.step_style_combo = self._combo(
            STEP_STYLE_LABELS, getattr(s, "step_number_style", "numbers"), self._step_style_changed,
            "Numbering style for new Steps: 1, 2, 3 / A, B, C / a, b, c / I, II, III / i, ii, iii")
        l.addWidget(self.step_style_combo)
        l.addWidget(QLabel("Shape"))
        self.step_shape_combo = self._combo(STEP_SHAPE_LABELS, s.step_shape, lambda v: self._set_opt(
            {"step_shape": v}, ("step",), {"step_shape": v}))
        l.addWidget(self.step_shape_combo)
        l.addWidget(QLabel("Size"))
        self.step_size_spin = self._spin(16, 600, s.step_size, self._step_size_changed, "Step badge size")
        l.addWidget(self.step_size_spin)
        l.addWidget(QLabel("Fill"))
        self.step_fill_btn = ColorSwatchButton(s.step_fill, "Step fill color")
        self.step_fill_btn.color_changed.connect(
            lambda c: self._set_opt({"step_fill": color_to_str(c)}, ("step",), {"fill": color_to_str(c)}))
        l.addWidget(self.step_fill_btn)
        l.addWidget(QLabel("Border"))
        self.step_border_btn = ColorSwatchButton(s.step_border_color, "Step border color")
        self.step_border_btn.color_changed.connect(
            lambda c: self._set_opt({"step_border_color": color_to_str(c)}, ("step",), {"stroke": color_to_str(c)}))
        l.addWidget(self.step_border_btn)
        self.step_border_width_spin = self._spin(0, 12, s.step_border_width, lambda v: self._set_opt(
            {"step_border_width": v}, ("step",), {"width": v}), "Border thickness")
        l.addWidget(self.step_border_width_spin)
        self.step_shadow_cb = QCheckBox("Shadow"); self.step_shadow_cb.setChecked(s.step_shadow)
        self.step_shadow_cb.toggled.connect(lambda v: self._set_opt(
            {"step_shadow": bool(v)}, ("step",), {"shadow": bool(v)}))
        l.addWidget(self.step_shadow_cb)
        l.addWidget(QLabel("Font"))
        self.step_font_combo = QFontComboBox(); self.step_font_combo.setMaximumWidth(140)
        self.step_font_combo.setCurrentText(s.step_font_family)
        self._install_font_hover_preview(self.step_font_combo, ("step",))
        self.step_font_combo.currentTextChanged.connect(lambda v: self._set_opt(
            {"step_font_family": v}, ("step",), {"font_family": v}))
        l.addWidget(self.step_font_combo)
        self.step_font_spin = self._spin(8, 120, s.step_font_size, lambda v: self._set_opt(
            {"step_font_size": int(v)}, ("step",), {"font_size": int(v)}), "Font size")
        l.addWidget(self.step_font_spin)
        self.step_text_btn = ColorSwatchButton(s.step_text_color, "Step font / text color")
        self.step_text_btn.color_changed.connect(
            lambda c: self._set_opt({"step_text_color": color_to_str(c)}, ("step",), {"text_color": color_to_str(c)}))
        l.addWidget(self.step_text_btn)
        self.step_bold_btn = _toggle_btn("B", s.step_bold)
        self.step_bold_btn.setToolTip("Bold")
        self.step_bold_btn.toggled.connect(lambda v: self._set_opt({"step_bold": bool(v)}, ("step",), {"bold": bool(v)}))
        l.addWidget(self.step_bold_btn)
        self.step_italic_btn = _toggle_btn("I", s.step_italic)
        self.step_italic_btn.setToolTip("Italic")
        self.step_italic_btn.toggled.connect(lambda v: self._set_opt({"step_italic": bool(v)}, ("step",), {"italic": bool(v)}))
        l.addWidget(self.step_italic_btn)
        self.step_under_btn = _toggle_btn("U", s.step_underline)
        self.step_under_btn.setToolTip("Underline")
        self.step_under_btn.toggled.connect(lambda v: self._set_opt({"step_underline": bool(v)}, ("step",), {"underline": bool(v)}))
        l.addWidget(self.step_under_btn)
        l.addWidget(QLabel("Text"))
        self.step_text_edit = QLineEdit()
        self.step_text_edit.setMaximumWidth(90)
        self.step_text_edit.setToolTip("Text shown inside the selected Step (e.g. 8, A)")
        self.step_text_edit.textEdited.connect(self._on_step_text_edited)
        l.addWidget(self.step_text_edit)
        self._sync_step_text_field()
        self._add_page("step", w, l)

        # ---- Insert (v3.4)
        w, l = self._page("Insert")
        self.insert_browse_btn = QPushButton("Browse Library...")
        self.insert_browse_btn.setToolTip("Browse the built-in transparent stamp / clipart library")
        self.insert_browse_btn.clicked.connect(self.browse_stamp_library)
        l.addWidget(self.insert_browse_btn)
        self.insert_import_btn = QPushButton("Import Image...")
        self.insert_import_btn.setToolTip("Insert a PNG / SVG / WebP / JPG image as a floating layer")
        self.insert_import_btn.clicked.connect(self.import_image_dialog)
        l.addWidget(self.insert_import_btn)
        l.addWidget(QLabel("Quick:"))
        self.insert_quick_buttons = []
        for sid in stamps.POPULAR[:8]:
            b = QToolButton()
            b.setIcon(QIcon(QPixmap.fromImage(stamps.render_stamp(sid, 64))))
            b.setIconSize(QSize(26, 26))
            b.setToolTip(f"Insert {stamps.stamp_name(sid)}")
            b.setAutoRaise(True)
            b.clicked.connect(lambda _c=False, s_=sid: self.insert_stamp(s_))
            l.addWidget(b)
            self.insert_quick_buttons.append((sid, b))
        sep = QFrame(); sep.setFrameShape(QFrame.Shape.VLine); sep.setFrameShadow(QFrame.Shadow.Sunken)
        l.addWidget(sep)
        l.addWidget(QLabel("W"))
        self.insert_w_spin = self._spin(4, 20000, 128, lambda v: self._insert_size_changed("w", v), "Width of selected image")
        l.addWidget(self.insert_w_spin)
        l.addWidget(QLabel("H"))
        self.insert_h_spin = self._spin(4, 20000, 128, lambda v: self._insert_size_changed("h", v), "Height of selected image")
        l.addWidget(self.insert_h_spin)
        self.insert_lock_btn = QToolButton()
        self.insert_lock_btn.setText("Lock Ratio")
        self.insert_lock_btn.setCheckable(True)
        self.insert_lock_btn.setChecked(True)
        self.insert_lock_btn.setToolTip("Keep aspect ratio when changing W / H or dragging handles")
        self.insert_lock_btn.toggled.connect(self._insert_lock_changed)
        l.addWidget(self.insert_lock_btn)
        l.addWidget(QLabel("Color"))
        self.insert_color_btn = ColorSwatchButton("#FF1E88E5", "Recolor / tint selected image (transparency preserved)")
        self.insert_color_btn.color_changed.connect(self._insert_color_changed)
        l.addWidget(self.insert_color_btn)
        self.insert_reset_btn = QPushButton("Reset Color")
        self.insert_reset_btn.setToolTip("Restore the original image colors")
        self.insert_reset_btn.clicked.connect(self._insert_reset_color)
        l.addWidget(self.insert_reset_btn)
        l.addWidget(QLabel("Opacity"))
        self.insert_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.insert_opacity_slider.setRange(0, 100)
        self.insert_opacity_slider.setValue(100)
        self.insert_opacity_slider.setFixedWidth(90)
        self.insert_opacity_slider.valueChanged.connect(self._insert_opacity_changed)
        l.addWidget(self.insert_opacity_slider)
        self.insert_opacity_spin = QSpinBox()
        self.insert_opacity_spin.setRange(0, 100)
        self.insert_opacity_spin.setSuffix("%")
        self.insert_opacity_spin.setValue(100)
        self.insert_opacity_spin.valueChanged.connect(self._insert_opacity_changed)
        l.addWidget(self.insert_opacity_spin)
        self.insert_shadow_cb = QCheckBox("Shadow")
        self.insert_shadow_cb.toggled.connect(self._insert_shadow_changed)
        l.addWidget(self.insert_shadow_cb)
        self._insert_syncing = False
        self._add_page("insert", w, l)

        # ---- Fill
        w, l = self._page("Flood Fill Color:")
        self.fill_tool_btn = ColorSwatchButton(s.fill_tool_color, "Flood Fill color (works on transparent areas)", allow_transparent=True)
        self.fill_tool_btn.color_changed.connect(self._set_fill_tool_color)
        l.addWidget(self.fill_tool_btn)
        l.addWidget(QLabel("<i>Click any area including transparent regions to flood-fill</i>"))
        self._add_page("fill", w, l)

        # ---- Cut Out
        w, l = self._page("Cut Out Direction:")
        self.cutout_dir_grp = QButtonGroup(self); self.cutout_dir_grp.setExclusive(True)
        self.cutout_horiz_btn = _toggle_btn("Horizontal", s.cutout_orientation == "horizontal")
        self.cutout_vert_btn = _toggle_btn("Vertical", s.cutout_orientation == "vertical")
        for b in (self.cutout_horiz_btn, self.cutout_vert_btn):
            self.cutout_dir_grp.addButton(b); l.addWidget(b)
        self.cutout_horiz_btn.toggled.connect(lambda c: c and self._set_cutout_opts(orient="horizontal"))
        self.cutout_vert_btn.toggled.connect(lambda c: c and self._set_cutout_opts(orient="vertical"))
        l.addWidget(QLabel("Edge Style:"))
        self.cutout_edge = self._combo([("smooth", "Smooth"), ("blurred", "Blurred Edges"), ("sawtooth", "Saw Tooth"),
                                        ("wave", "Wave Edge"), ("torn", "Torn Paper")], s.cutout_edge,
                                       lambda _v: self._set_cutout_opts())
        l.addWidget(self.cutout_edge)
        l.addWidget(QLabel("Gap:"))
        self.cutout_gap_grp = QButtonGroup(self); self.cutout_gap_grp.setExclusive(True)
        self.cutout_no_gap_btn = _toggle_btn("No gap", not s.cutout_gap)
        self.cutout_with_gap_btn = _toggle_btn("With gap", s.cutout_gap)
        self.cutout_no_gap_btn.setToolTip("Join the remaining pieces flush with no gap")
        self.cutout_with_gap_btn.setToolTip("Leave a small transparent gap between the remaining pieces")
        for b in (self.cutout_no_gap_btn, self.cutout_with_gap_btn):
            self.cutout_gap_grp.addButton(b); l.addWidget(b)
        self.cutout_no_gap_btn.toggled.connect(lambda c: c and self._set_cutout_opts(gap=False))
        self.cutout_with_gap_btn.toggled.connect(lambda c: c and self._set_cutout_opts(gap=True))
        l.addWidget(QLabel("<i>Click 1st cut line, move, click 2nd cut line to remove & stitch</i>"))
        self._add_page("cutout", w, l)

        self._build_canvas_page()
        self.context_stack.setCurrentWidget(self._ctx_pages["select"])

    # ---------------------------------------------------------------- Canvas bar: Edit Canvas | New Blank Canvas
    BLANK_MIN, BLANK_MAX = 16, 10000
    BLANK_PRESETS = ((1280, 720), (1920, 1080), (1080, 1080), (800, 600))

    def _build_canvas_page(self):
        w = QWidget()
        outer = QHBoxLayout(w); outer.setContentsMargins(0, 0, 0, 0); outer.setSpacing(6)

        # left end: segmented mode toggle (Edit Canvas is the default)
        self.canvas_mode_edit_btn = _toggle_btn("Edit Canvas", True)
        self.canvas_mode_new_btn = _toggle_btn("New Blank Canvas", False)
        self.canvas_mode_grp = QButtonGroup(self); self.canvas_mode_grp.setExclusive(True)
        self.canvas_mode_edit_btn.setToolTip("Resize, pad or trim the current canvas")
        self.canvas_mode_new_btn.setToolTip("Create a new blank canvas (saved like a screenshot)")
        for b in (self.canvas_mode_edit_btn, self.canvas_mode_new_btn):
            self.canvas_mode_grp.addButton(b); outer.addWidget(b)
        self.canvas_mode_edit_btn.clicked.connect(lambda: self.set_canvas_mode("edit"))
        self.canvas_mode_new_btn.clicked.connect(lambda: self.set_canvas_mode("new"))
        sep = QFrame(); sep.setFrameShape(QFrame.Shape.VLine); sep.setFrameShadow(QFrame.Shadow.Sunken)
        outer.addWidget(sep)

        self.canvas_mode_stack = QStackedWidget()
        outer.addWidget(self.canvas_mode_stack, 1)

        # ---- Edit Canvas: Crop to content, Expand (+100 px), and Custom canvas size
        ew = QWidget(); el = QHBoxLayout(ew); el.setContentsMargins(0, 0, 0, 0); el.setSpacing(4)
        self.canvas_crop_content_btn = QPushButton("Crop to Content")
        self.canvas_crop_content_btn.setToolTip("Trim all empty or transparent margins so only the image remains")
        self.canvas_crop_content_btn.clicked.connect(self.crop_canvas_to_content)
        el.addWidget(self.canvas_crop_content_btn)
        self.canvas_expand_btn = QPushButton("Expand (+100 px)")
        self.canvas_expand_btn.setToolTip("Add 100 px of empty space on every side (click repeatedly to expand further)")
        self.canvas_expand_btn.clicked.connect(lambda _checked=False: self.expand_canvas_preset(100))
        el.addWidget(self.canvas_expand_btn)
        el.addSpacing(6)
        el.addWidget(QLabel("<b>Custom Size:</b>"))
        el.addWidget(QLabel("W"))
        self.canvas_edit_w = QSpinBox(); self.canvas_edit_w.setRange(1, 20000)
        self.canvas_edit_w.setToolTip("Canvas width (pixels)")
        el.addWidget(self.canvas_edit_w)
        el.addWidget(QLabel("H"))
        self.canvas_edit_h = QSpinBox(); self.canvas_edit_h.setRange(1, 20000)
        self.canvas_edit_h.setToolTip("Canvas height (pixels)")
        el.addWidget(self.canvas_edit_h)
        el.addSpacing(6)
        el.addWidget(QLabel("Pad"))
        self.canvas_edit_pads = {}
        for side in ("left", "top", "right", "bottom"):
            sp = QSpinBox(); sp.setRange(-10000, 10000); sp.setFixedWidth(58)
            sp.setToolTip(f"{side.title()} padding (negative trims)")
            sp.setPrefix({"left": "L ", "top": "T ", "right": "R ", "bottom": "B "}[side])
            sp.valueChanged.connect(self._canvas_edit_pad_changed)
            self.canvas_edit_pads[side] = sp
            el.addWidget(sp)
        el.addSpacing(6)
        el.addWidget(QLabel("Anchor"))
        anchor = QWidget(); ag = QGridLayout(anchor)
        ag.setContentsMargins(0, 0, 0, 0); ag.setHorizontalSpacing(2); ag.setVerticalSpacing(0)
        self.canvas_edit_anchor = QButtonGroup(self)
        for r in range(3):
            for c in range(3):
                rb = QRadioButton(); rb.setToolTip("Where the existing image sits when resizing")
                self.canvas_edit_anchor.addButton(rb, r * 3 + c)
                ag.addWidget(rb, r, c, Qt.AlignmentFlag.AlignCenter)
        self.canvas_edit_anchor.button(4).setChecked(True)
        self.canvas_edit_anchor.idClicked.connect(self._on_canvas_anchor_clicked)
        el.addWidget(anchor)
        el.addSpacing(6)
        el.addWidget(QLabel("Fill"))
        self.canvas_edit_fill_combo = QComboBox()
        self.canvas_edit_fill_combo.addItems(["Transparent", "White", "Black", "Custom..."])
        self.canvas_edit_fill_combo.setToolTip("Color for newly added canvas area")
        self.canvas_edit_fill_combo.currentIndexChanged.connect(self._canvas_edit_fill_changed)
        el.addWidget(self.canvas_edit_fill_combo)
        self.canvas_edit_apply_btn = QPushButton("Apply")
        self.canvas_edit_apply_btn.setToolTip("Apply the new canvas size / padding")
        self.canvas_edit_apply_btn.clicked.connect(self.apply_canvas_edit)
        el.addWidget(self.canvas_edit_apply_btn)
        self.canvas_edit_dialog_btn = QPushButton("More...")
        self.canvas_edit_dialog_btn.setToolTip("Open the Canvas Size dialog")
        self.canvas_edit_dialog_btn.clicked.connect(self.canvas_size_dialog)
        el.addWidget(self.canvas_edit_dialog_btn)
        el.addStretch(1)
        self.canvas_edit_panel = ew
        self.canvas_mode_stack.addWidget(ew)
        self._canvas_edit_fill = QColor(0, 0, 0, 0)
        self._canvas_edit_w0 = self._canvas_edit_h0 = 0
        self._canvas_edit_syncing = False

        # ---- New Blank Canvas
        nw = QWidget(); nl = QHBoxLayout(nw); nl.setContentsMargins(0, 0, 0, 0); nl.setSpacing(4)
        nl.addWidget(QLabel("<b>New Blank Canvas:</b>"))
        nl.addWidget(QLabel("W"))
        lw, lh = self._blank_last_size()
        self.blank_w_spin = QSpinBox(); self.blank_w_spin.setRange(self.BLANK_MIN, self.BLANK_MAX)
        self.blank_w_spin.setValue(lw); self.blank_w_spin.setToolTip("New canvas width (pixels)")
        nl.addWidget(self.blank_w_spin)
        nl.addWidget(QLabel("\u00d7 H"))
        self.blank_h_spin = QSpinBox(); self.blank_h_spin.setRange(self.BLANK_MIN, self.BLANK_MAX)
        self.blank_h_spin.setValue(lh); self.blank_h_spin.setToolTip("New canvas height (pixels)")
        nl.addWidget(self.blank_h_spin)
        nl.addWidget(QLabel("Preset"))
        self.blank_preset_combo = QComboBox()
        for pw, ph in self.BLANK_PRESETS:
            self.blank_preset_combo.addItem(f"{pw}\u00d7{ph}", (pw, ph))
        self.blank_preset_combo.addItem("Custom", None)
        self.blank_preset_combo.setToolTip("Pick a preset size")
        nl.addWidget(self.blank_preset_combo)
        self.blank_preset_combo.activated.connect(self._blank_preset_picked)
        self.blank_w_spin.valueChanged.connect(self._blank_size_edited)
        self.blank_h_spin.valueChanged.connect(self._blank_size_edited)
        self._blank_sync_preset()
        nl.addSpacing(10)
        nl.addWidget(QLabel("Background"))
        self._blank_color = QColor("#FFFFFF")
        self.blank_color_btn = QToolButton()
        self.blank_color_btn.setToolTip("Background color (click to choose a custom color)")
        self.blank_color_btn.setFixedSize(34, 24)
        self.blank_color_btn.clicked.connect(self._blank_pick_color)
        nl.addWidget(self.blank_color_btn)
        self.blank_transparent_cb = QCheckBox("Transparent")
        self.blank_transparent_cb.setToolTip("Create a fully transparent canvas instead of a colored background")
        self.blank_transparent_cb.toggled.connect(lambda _on: self._blank_update_swatch())
        nl.addWidget(self.blank_transparent_cb)
        self._blank_update_swatch()
        nl.addSpacing(10)
        self.blank_create_btn = QPushButton("Create Canvas")
        self.blank_create_btn.setToolTip("Create the blank canvas, save it like a screenshot and open it in the Editor")
        self.blank_create_btn.setStyleSheet("QPushButton { font-weight: bold; }")
        self.blank_create_btn.clicked.connect(self.create_blank_canvas)
        nl.addWidget(self.blank_create_btn)
        nl.addStretch(1)
        self.canvas_new_panel = nw
        self.canvas_mode_stack.addWidget(nw)

        self.canvas_mode = "edit"
        self._add_page("canvas", w, outer)
        self.set_canvas_mode("edit")

    def _blank_last_size(self) -> tuple[int, int]:
        def clamp(v, d):
            try:
                v = int(v)
            except (TypeError, ValueError):
                return d
            return max(self.BLANK_MIN, min(self.BLANK_MAX, v))
        return (clamp(getattr(self.settings, "blank_canvas_width", 1280), 1280),
                clamp(getattr(self.settings, "blank_canvas_height", 720), 720))

    def show_canvas_bar(self):
        """Ribbon Canvas button: show the Canvas bar, always starting in Edit Canvas mode."""
        self.set_canvas_mode("edit")
        self._sync_canvas_edit_controls()
        self.context_stack.setCurrentWidget(self._ctx_pages["canvas"])
        self.act_canvas.setChecked(True)
        if self.scene is None:
            self.status.emit("Canvas: choose New Blank Canvas to create a fresh canvas")
        else:
            self.status.emit("Canvas: edit the current canvas size, or switch to New Blank Canvas")

    def set_canvas_mode(self, mode: str):
        self.canvas_mode = "new" if mode == "new" else "edit"
        new = self.canvas_mode == "new"
        self.canvas_mode_edit_btn.setChecked(not new)
        self.canvas_mode_new_btn.setChecked(new)
        self.canvas_mode_stack.setCurrentWidget(self.canvas_new_panel if new else self.canvas_edit_panel)
        if not new:
            self._sync_canvas_edit_controls()

    def _sync_canvas_edit_controls(self):
        has = self.scene is not None
        for wdg in [self.canvas_crop_content_btn, self.canvas_expand_btn,
                    self.canvas_edit_w, self.canvas_edit_h, self.canvas_edit_fill_combo,
                    self.canvas_edit_apply_btn, self.canvas_edit_dialog_btn, *self.canvas_edit_pads.values(),
                    *self.canvas_edit_anchor.buttons()]:
            wdg.setEnabled(has)
        if not has:
            return
        self._canvas_edit_syncing = True
        try:
            self._canvas_edit_w0 = self.scene.base_image.width()
            self._canvas_edit_h0 = self.scene.base_image.height()
            self.canvas_edit_w.setValue(self._canvas_edit_w0)
            self.canvas_edit_h.setValue(self._canvas_edit_h0)
            for sp in self.canvas_edit_pads.values():
                sp.setValue(0)
            # 5.0.6: keep the chosen anchor across Expand / Apply (it used to snap back to center)
            self._canvas_edit_fill = QColor(0, 0, 0, 0)
            self.canvas_edit_fill_combo.setCurrentIndex(0)
        finally:
            self._canvas_edit_syncing = False

    def _canvas_edit_pad_changed(self):
        if self._canvas_edit_syncing:
            return
        p = {k: s.value() for k, s in self.canvas_edit_pads.items()}
        self._canvas_edit_syncing = True
        self.canvas_edit_w.setValue(max(1, self._canvas_edit_w0 + p["left"] + p["right"]))
        self.canvas_edit_h.setValue(max(1, self._canvas_edit_h0 + p["top"] + p["bottom"]))
        self._canvas_edit_syncing = False

    def _canvas_edit_fill_changed(self, i):
        if i == 0:
            self._canvas_edit_fill = QColor(0, 0, 0, 0)
        elif i == 1:
            self._canvas_edit_fill = QColor("white")
        elif i == 2:
            self._canvas_edit_fill = QColor("black")
        else:
            c = QColorDialog.getColor(self._canvas_edit_fill, self, "Canvas fill",
                                      QColorDialog.ColorDialogOption.ShowAlphaChannel)
            if c.isValid():
                self._canvas_edit_fill = c

    def canvas_edit_uses_padding(self) -> bool:
        return any(s.value() for s in self.canvas_edit_pads.values())

    def _on_canvas_anchor_clicked(self, idx: int):
        """5.0.6: brief preview of where the image will sit after Expand, plus a status hint."""
        if self.scene is None:
            return
        idx = max(0, int(idx))
        pads = self.expand_pads_for_anchor(100)
        self.view.show_anchor_preview(pads, idx, 1500)
        name = ANCHOR_NAMES[idx]
        if idx == 4:
            where = "evenly on all sides"
        elif idx in (0, 2, 6, 8):
            where = "away from this corner"
        else:
            where = "away from this edge"
        msg = f"Anchor: {name}. Expand and Custom Size will grow the canvas {where}"
        if self.canvas_edit_uses_padding():
            msg += " (padding values are applied exactly as entered)"
        self.status.emit(msg)

    def canvas_edit_anchor_point(self) -> tuple[float, float]:
        i = max(0, self.canvas_edit_anchor.checkedId())
        return ((i % 3) / 2.0, (i // 3) / 2.0)

    def crop_canvas_to_content(self):
        sc = self.scene
        if sc is None:
            return
        if sc.crop_to_content():
            self.view.fit()
            self._sync_canvas_edit_controls()

    def expand_pads_for_anchor(self, amount: int = 100) -> tuple[int, int, int, int]:
        """5.0.6: (left, top, right, bottom) padding for Expand, keeping the image pinned to the
        anchor. Total growth is 2 * amount in each dimension (same as the old even padding)."""
        ax, ay = self.canvas_edit_anchor_point()
        total = 2 * int(amount)
        left = int(round(total * ax))
        top = int(round(total * ay))
        return left, top, total - left, total - top

    def expand_canvas_preset(self, amount: int = 100):
        sc = self.scene
        if sc is None:
            return
        if isinstance(amount, bool) or int(amount) <= 0:
            amount = 100
        amount = int(amount)
        fill = QColor(self._canvas_edit_fill)
        left, top, right, bottom = self.expand_pads_for_anchor(amount)
        self.view.clear_anchor_preview()
        sc.pad_canvas(left, top, right, bottom, fill)
        self.view.fit()
        name = ANCHOR_NAMES[max(0, self.canvas_edit_anchor.checkedId())]
        self.status.emit(f"Expanded canvas to {sc.base_image.width()} x {sc.base_image.height()} "
                         f"(anchor: {name}; added L {left}, T {top}, R {right}, B {bottom})")
        self._sync_canvas_edit_controls()

    def apply_canvas_edit(self):
        sc = self.scene
        if sc is None:
            return
        fill = QColor(self._canvas_edit_fill)
        if self.canvas_edit_uses_padding():
            p = {k: s.value() for k, s in self.canvas_edit_pads.items()}
            sc.pad_canvas(p["left"], p["top"], p["right"], p["bottom"], fill)
        else:
            sc.resize_canvas(self.canvas_edit_w.value(), self.canvas_edit_h.value(),
                             self.canvas_edit_anchor_point(), fill)
        self.view.fit()
        self.status.emit(f"Canvas resized to {sc.base_image.width()} x {sc.base_image.height()}")
        self._sync_canvas_edit_controls()

    # ---- New Blank Canvas controls
    def _blank_sync_preset(self):
        size = (self.blank_w_spin.value(), self.blank_h_spin.value())
        idx = custom = -1
        for i in range(self.blank_preset_combo.count()):
            d = self.blank_preset_combo.itemData(i)
            if d is None:
                custom = i
            elif tuple(d) == size:
                idx = i
        self.blank_preset_combo.blockSignals(True)
        self.blank_preset_combo.setCurrentIndex(idx if idx >= 0 else custom)
        self.blank_preset_combo.blockSignals(False)

    def _blank_preset_picked(self, i):
        data = self.blank_preset_combo.itemData(i)
        if data is None:
            return
        for sp, v in ((self.blank_w_spin, data[0]), (self.blank_h_spin, data[1])):
            sp.blockSignals(True); sp.setValue(int(v)); sp.blockSignals(False)
        self._blank_sync_preset()

    def _blank_size_edited(self, _v=None):
        self._blank_sync_preset()

    def _blank_update_swatch(self):
        if self.blank_transparent_cb.isChecked():
            self.blank_color_btn.setStyleSheet(
                "QToolButton { border: 1px dashed #888; border-radius: 3px; background: white; }")
            self.blank_color_btn.setText("\u2205")
        else:
            self.blank_color_btn.setText("")
            self.blank_color_btn.setStyleSheet(
                f"QToolButton {{ border: 1px solid #888; border-radius: 3px; background: {self._blank_color.name()}; }}")

    def _blank_pick_color(self):
        c = QColorDialog.getColor(self._blank_color, self, "Canvas Background Color")
        if c.isValid():
            self.set_blank_canvas_color(c)

    def set_blank_canvas_color(self, c: QColor):
        c = QColor(c)
        c.setAlpha(255)
        self._blank_color = c
        self.blank_transparent_cb.setChecked(False)
        self._blank_update_swatch()

    def blank_canvas_background(self) -> QColor:
        return QColor(0, 0, 0, 0) if self.blank_transparent_cb.isChecked() else QColor(self._blank_color)

    def create_blank_canvas(self) -> int:
        """Create a fresh blank canvas image, save it like a screenshot and open it in the Editor."""
        w, h = self.blank_w_spin.value(), self.blank_h_spin.value()
        img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(self.blank_canvas_background())
        self.settings.blank_canvas_width = int(w)
        self.settings.blank_canvas_height = int(h)
        try:
            self.settings.save()
        except Exception:
            pass
        self.save_current()
        win = self.window()
        if hasattr(win, "add_blank_canvas") and getattr(win, "editor", None) is self:
            cid = int(win.add_blank_canvas(img))
        else:
            cid = self.library.add_capture(img, title="Blank Canvas", source="canvas")
            self.document_saved.emit(cid)
            self.refresh_tray()
            self.open_capture(cid)
        # switch back to Edit Canvas mode (for the next Canvas click) and the Select tool
        self.set_canvas_mode("edit")
        self.set_tool("select")
        self.act_canvas.setChecked(False)
        self.status.emit(f"Created blank canvas {w} x {h}")
        self.blank_canvas_created.emit(cid)
        return cid

    def _arrow_curved_toggled(self, checked: bool):
        if self._ctx_syncing:
            return
        self._broadcast_default("arrow_curved", bool(checked))
        if self.scene is None:
            return
        for it in self.scene.selected_annotations():
            if it.kind == "arrow":
                props = {"curved": bool(checked)}
                if checked:
                    c1, c2 = it._default_controls()
                    props["ctrl1"] = [c1.x(), c1.y()]
                    props["ctrl2"] = [c2.x(), c2.y()]
                self.scene.update_items([it], "Curve", **props)

    def _on_text_font_size_chosen(self, val):
        if val is None:
            self._set_opt({}, ("text",), {"auto_fit": True})
        else:
            n = int(val)
            self._set_opt({"font_size": n}, ("text",), {"font_size": n, "auto_fit": False})
        if self.view._inline_editor is not None and self.scene is not None:
            it = self.scene.item_by_uid(self.view._inline_uid)
            if it is not None:
                self.view._style_inline_editor(self.view._inline_editor, it)

    def _text_curved_toggled(self, checked: bool):
        if self._ctx_syncing:
            return
        self._broadcast_default("text_curved", bool(checked))
        if self.scene is None:
            return
        items = [it for it in self.scene.selected_annotations() if isinstance(it, TextItem)]
        if items:
            self.scene.update_items(items, "Curved Text", curved=bool(checked))
        self._sync_text_style_views()

    def _text_taper_changed(self, value: int):
        if self._ctx_syncing:
            return
        value = max(-100, min(100, int(value)))
        self._broadcast_default("text_taper", value)
        if self.scene is None:
            return
        items = [it for it in self.scene.selected_annotations() if isinstance(it, TextItem)]
        if items:
            self.scene.update_items(items, "Text Taper", taper=value)
        self._sync_text_style_views()

    def _shape_kind_changed(self, kind: str):
        if self._ctx_syncing:
            return
        self._broadcast_default("shape_kind", kind)
        if self.scene is None:
            return
        for it in list(self.scene.selected_annotations()):
            if it.kind in ("rect", "rounded_rect", "ellipse", "diamond", "triangle") and it.kind != kind:
                self.scene.change_item_shape(it, kind)

    def _callout_size(self, w: float | None = None, h: float | None = None):
        if self._ctx_syncing:
            return
        if w is not None:
            self._broadcast_default("callout_w", float(w))
        if h is not None:
            self._broadcast_default("callout_h", float(h))
        if self.scene is None:
            return
        for it in self.scene.selected_annotations():
            if it.kind == "callout":
                r = it.rect
                self.scene.update_items([it], "Callout Size", rect=[
                    r.x(), r.y(), float(w) if w is not None else r.width(),
                    float(h) if h is not None else r.height()])

    def _step_size_changed(self, v: float):
        if self._ctx_syncing:
            return
        self._broadcast_default("step_size", float(v))
        if self.scene is None:
            return
        for it in self.scene.selected_annotations():
            if it.kind == "step":
                c = it.rect.center()
                self.scene.update_items([it], "Step Size", rect=[c.x() - v / 2.0, c.y() - v / 2.0, float(v), float(v)])

    def _sync_context_controls(self):
        """Refresh contextual bar widgets from sticky defaults (after hover-box edits etc.)."""
        s = self.settings
        self._ctx_syncing = True
        try:
            def combo(c, val):
                c.blockSignals(True); c.setCurrentIndex(max(0, c.findData(val))); c.blockSignals(False)
            def spin(sp, val):
                sp.blockSignals(True); sp.setValue(float(val)); sp.blockSignals(False)
            def check(cb, val):
                cb.blockSignals(True); cb.setChecked(bool(val)); cb.blockSignals(False)
            def color(btn, val):
                btn.set_color(QColor(val))
            # Draw
            check(self.draw_float_btn, s.draw_mode == "float"); check(self.draw_flat_btn, s.draw_mode == "flat")
            color(self.draw_color_btn, s.draw_color); spin(self.draw_width_spin, s.draw_width)
            combo(self.draw_texture_combo, s.draw_texture); check(self.draw_shadow_cb, s.draw_shadow)
            # Erase
            check(self.erase_circle_btn, s.erase_shape == "circle"); check(self.erase_square_btn, s.erase_shape == "square")
            spin(self.erase_width_spin, s.erase_width); color(self.erase_color_btn, s.erase_color)
            check(self.erase_trans_cb, QColor(s.erase_color).alpha() == 0)
            # Arrow / Line
            color(self.arrow_color_btn, s.arrow_color); spin(self.arrow_width_spin, s.arrow_width)
            combo(self.arrow_line_combo, s.arrow_line_style); combo(self.arrow_start_combo, s.arrow_start_cap)
            combo(self.arrow_end_combo, s.arrow_end_cap); check(self.arrow_curved_btn, s.arrow_curved)
            check(self.arrow_shadow_cb, s.arrow_shadow)
            color(self.line_color_btn, s.line_color); spin(self.line_width_spin, s.line_width)
            combo(self.line_style_combo, s.line_style); check(self.line_shadow_cb, s.line_shadow)
            # Shape / Ellipse
            if s.shape_kind != "ellipse":
                combo(self.shape_kind_combo, s.shape_kind)
            for b in (self.shape_border_btn, self.ellipse_border_btn):
                color(b, s.shape_stroke)
            for b in (self.shape_fill_btn, self.ellipse_fill_btn):
                color(b, s.shape_fill)
            for cb in (self.shape_trans_cb, self.ellipse_trans_cb):
                check(cb, QColor(s.shape_fill).alpha() == 0)
            for sp in (self.shape_width_spin, self.ellipse_width_spin):
                spin(sp, s.shape_width)
            for c in (self.shape_border_style, self.ellipse_border_style):
                combo(c, s.shape_line_style)
            check(self.shape_shadow_cb, s.shape_shadow); check(self.ellipse_shadow_cb, s.shape_shadow)
            # Callout
            combo(self.callout_style_combo, s.callout_style); color(self.callout_border_btn, s.callout_stroke)
            color(self.callout_fill_btn, s.callout_fill); check(self.callout_trans_cb, QColor(s.callout_fill).alpha() == 0)
            spin(self.callout_width_spin, s.callout_width); check(self.callout_shadow_cb, s.callout_shadow)
            spin(self.callout_w_spin, s.callout_w); spin(self.callout_h_spin, s.callout_h)
            self.callout_font_combo.blockSignals(True); self.callout_font_combo.setCurrentText(s.callout_font_family)
            self.callout_font_combo.blockSignals(False)
            spin(self.callout_font_spin, s.callout_font_size); color(self.callout_text_btn, s.callout_text_color)
            check(self.callout_bold_btn, s.callout_bold); check(self.callout_italic_btn, s.callout_italic)
            check(self.callout_under_btn, s.callout_underline)
            # Step numbering style
            combo(self.step_style_combo, self._step_style())
            # Text
            self.font_combo.blockSignals(True); self.font_combo.setCurrentText(s.font_family); self.font_combo.blockSignals(False)
            sel_txt = [i for i in (self.scene.selected_annotations() if self.scene else []) if i.kind == "text"]
            if len(sel_txt) == 1 and not getattr(sel_txt[0], "auto_fit", False):
                self.font_spin.set_manual_size(sel_txt[0].font_size)
            else:
                self.font_spin.set_auto()
            color(self.text_color_btn, s.text_color)
            check(self.text_bold_btn, s.text_bold); check(self.text_italic_btn, s.text_italic)
            check(self.text_under_btn, s.text_underline); check(self.text_outline_cb, s.text_outline_enabled)
            color(self.text_outline_btn, s.text_outline_color); spin(self.text_outline_width_spin, s.text_outline_width)
            check(self.text_shadow_cb, s.text_shadow)
            check(self.text_curved_btn, getattr(s, "text_curved", False))
            self.text_taper_spin.blockSignals(True)
            self.text_taper_spin.setValue(int(getattr(s, "text_taper", 0)))
            self.text_taper_spin.blockSignals(False)
            # Highlight / Blur
            color(self.highlight_color_btn, s.highlight)
            self.highlight_opacity_slider.blockSignals(True)
            self.highlight_opacity_slider.setValue(int(round(s.highlight_opacity * 100)))
            self.highlight_opacity_slider.blockSignals(False)
            self.highlight_opacity_lbl.setText(f"{self.highlight_opacity_slider.value()}%")
            combo(self.blur_style_combo, s.blur_mode)
            self.blur_amount_slider.blockSignals(True); self.blur_amount_slider.setValue(int(s.blur_strength))
            self.blur_amount_slider.blockSignals(False)
            self.blur_amount_lbl.setText(str(int(s.blur_strength)))
            # Step
            combo(self.step_shape_combo, s.step_shape); spin(self.step_size_spin, s.step_size)
            color(self.step_fill_btn, s.step_fill); color(self.step_border_btn, s.step_border_color)
            spin(self.step_border_width_spin, s.step_border_width); check(self.step_shadow_cb, s.step_shadow)
            self.step_font_combo.blockSignals(True); self.step_font_combo.setCurrentText(s.step_font_family)
            self.step_font_combo.blockSignals(False)
            spin(self.step_font_spin, s.step_font_size); color(self.step_text_btn, s.step_text_color)
            check(self.step_bold_btn, s.step_bold); check(self.step_italic_btn, s.step_italic)
            check(self.step_under_btn, s.step_underline)
        finally:
            self._ctx_syncing = False

    # ---------------------------------------------------------------- props
    def _broadcast_default(self, key: str, value):
        setattr(self.settings, key, value)
        for sc in self.scenes.values():
            sc.defaults[key] = value

    def _on_scene_defaults_changed(self, d: dict):
        self.settings.apply_canvas_defaults(d)
        self._sync_context_controls()
        for sc in self.scenes.values():
            if sc is not self.scene:
                sc.defaults.update(d)

    def _set_stroke(self, c: QColor):
        val = color_to_str(c)
        self._broadcast_default("stroke", val)
        if self.scene:
            sel = self.scene.selected_annotations()
            for it in sel:
                key = "text_color" if it.kind == "text" else "stroke"
                self.scene.update_items([it], "Color", **{key: val})

    def _set_fill(self, c: QColor):
        val = color_to_str(c)
        self._broadcast_default("fill", val)
        if self.scene:
            self.scene.update_items(self.scene.selected_annotations(), "Fill", fill=val)

    def _set_fill_tool_color(self, c: QColor):
        self._broadcast_default("fill_tool_color", color_to_str(c))

    def _set_draw_opt(self, key: str, val):
        self._broadcast_default(key, val)

    def _set_erase_opt(self, key: str, val):
        self._broadcast_default(key, val)

    def _set_cutout_opts(self, orient: str | None = None, gap: bool | None = None):
        if orient is None:
            orient = "vertical" if self.cutout_vert_btn.isChecked() else "horizontal"
        if gap is None:
            gap = self.cutout_with_gap_btn.isChecked() if hasattr(self, "cutout_with_gap_btn") else False
        edge = self.cutout_edge.currentData()
        self._broadcast_default("cutout_orientation", orient)
        self._broadcast_default("cutout_edge", edge)
        self._broadcast_default("cutout_gap", bool(gap))
        if self.scene and self.scene.cutout_overlay is not None:
            self.scene.cutout_overlay.orientation = orient
            self.scene.cutout_overlay.edge_style = edge
            self.scene.cutout_overlay.pos1 = None
            self.scene.cutout_overlay.pos2 = None
            self.scene.cutout_overlay.update()

    def _apply_prop(self, key, value, blur_only=False):
        if not self.scene:
            return
        dkey = {"mode": "blur_mode", "strength": "blur_strength"}.get(key, key)
        self._broadcast_default(dkey, value)
        items = self.scene.selected_annotations()
        if blur_only:
            items = [i for i in items if isinstance(i, BlurItem)]
        if items:
            self.scene.update_items(items, "Properties", **{key: value})

    def _apply_text_prop(self, item_key: str, value, settings_key: str | None = None):
        skey = settings_key or item_key
        self._broadcast_default(skey, value)
        if not self.scene:
            return
        items = self.scene.selected_annotations()
        if item_key in ("bold", "italic", "underline", "outline_enabled", "outline_color", "outline_width"):
            items = [i for i in items if isinstance(i, TextItem)]
        if items:
            self.scene.update_items(items, "Text Style", **{item_key: value})

    # ---------------------------------------------------------------- v3.4 Insert
    def _selected_image(self):
        sc = self.scene
        if sc is None:
            return None
        try:
            sel = [i for i in sc.selected_annotations() if isinstance(i, ImageItem)]
        except RuntimeError:
            return None
        return sel[0] if len(sel) == 1 else None

    def _activate_inserted(self, uid):
        """Switch to Insert while keeping the new image selected, pinned and synced."""
        sc = self.scene
        if sc is not None and sc.tool != "insert":
            sc.set_tool("insert", keep_selection=True)
        self.tool_actions["insert"].setChecked(True)
        self._switch_context_page("insert")
        it = sc.item_by_uid(uid) if sc is not None and uid else None
        if it is not None:
            if not it.isSelected():
                sc.clearSelection(); it.setSelected(True)
            self.view.hover_popup.pin_for_item(it)
        self._sync_insert_controls()

    def visible_center(self):
        v = self.view
        return v.mapToScene(v.viewport().rect().center())

    def insert_stamp(self, stamp_id: str) -> str | None:
        if self.scene is None:
            return None
        uid = self.scene.insert_image(stamps.render_stamp(stamp_id, 256), self.visible_center(), 128.0,
                                      stamp_id=stamp_id, label=f"Insert {stamps.stamp_name(stamp_id)}")
        self._activate_inserted(uid)
        self.status.emit(f"Inserted {stamps.stamp_name(stamp_id)} - edit Size, Color, Opacity in the Insert bar or floating edit box")
        return uid

    def insert_image_file(self, path: str) -> str | None:
        if self.scene is None or not path:
            return None
        img = load_image_with_alpha(path)
        if img is None:
            self.status.emit(f"Could not load image: {path}")
            return None
        uid = self.scene.insert_image(img, self.visible_center(), label="Import Image")
        self._activate_inserted(uid)
        self.status.emit(f"Imported {os.path.basename(str(path))} as a floating image")
        return uid

    def browse_stamp_library(self):
        dlg = StampLibraryDialog(self)
        if qt_exec(dlg) == QDialog.DialogCode.Accepted and dlg.chosen:
            self.insert_stamp(dlg.chosen)

    def import_image_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import Image", "", "Images (*.png *.svg *.webp *.jpg *.jpeg *.bmp *.gif);;All files (*)")
        if path:
            self.insert_image_file(path)

    def _sync_insert_controls(self):
        if not hasattr(self, "insert_w_spin"):
            return
        it = self._selected_image()
        self._insert_syncing = True
        try:
            widgets = (self.insert_w_spin, self.insert_h_spin, self.insert_lock_btn, self.insert_color_btn,
                       self.insert_reset_btn, self.insert_opacity_slider, self.insert_opacity_spin,
                       self.insert_shadow_cb)
            for wdg in widgets:
                wdg.setEnabled(it is not None)
            if it is None:
                return
            r = it.rect
            for sp, val in ((self.insert_w_spin, r.width()), (self.insert_h_spin, r.height())):
                sp.blockSignals(True); sp.setValue(float(round(val))); sp.blockSignals(False)
            self.insert_lock_btn.blockSignals(True); self.insert_lock_btn.setChecked(bool(it.lock_aspect))
            self.insert_lock_btn.blockSignals(False)
            if it.tint_color:
                self.insert_color_btn.set_color(QColor(it.tint_color))
            self.insert_reset_btn.setEnabled(bool(it.tint_color))
            pct = int(round(it.opacity_value * 100))
            for wdg in (self.insert_opacity_slider, self.insert_opacity_spin):
                wdg.blockSignals(True); wdg.setValue(pct); wdg.blockSignals(False)
            self.insert_shadow_cb.blockSignals(True); self.insert_shadow_cb.setChecked(bool(it.shadow))
            self.insert_shadow_cb.blockSignals(False)
        finally:
            self._insert_syncing = False

    def _insert_size_changed(self, which: str, v: float):
        if self._insert_syncing or self.scene is None:
            return
        it = self._selected_image()
        if it is None:
            return
        r = it.rect
        ratio = r.width() / max(1e-6, r.height())
        w, h = r.width(), r.height()
        if which == "w":
            w = float(v)
            if it.lock_aspect:
                h = w / ratio
        else:
            h = float(v)
            if it.lock_aspect:
                w = h * ratio
        self.scene.update_items([it], "Resize Image", rect=[r.x(), r.y(), max(4.0, w), max(4.0, h)])
        self._sync_insert_controls()

    def _insert_lock_changed(self, v: bool):
        if self._insert_syncing or self.scene is None:
            return
        it = self._selected_image()
        if it is not None:
            self.scene.update_items([it], "Lock Ratio", lock_aspect=bool(v))

    def _insert_color_changed(self, c: QColor):
        if self._insert_syncing or self.scene is None:
            return
        it = self._selected_image()
        if it is not None:
            self.scene.update_items([it], "Recolor Image", tint_color=color_to_str(c))
            self._sync_insert_controls()

    def _insert_reset_color(self):
        if self.scene is None:
            return
        it = self._selected_image()
        if it is not None:
            self.scene.update_items([it], "Reset Image Color", tint_color=None)
            self._sync_insert_controls()

    def _insert_opacity_changed(self, v: int):
        if self._insert_syncing or self.scene is None:
            return
        it = self._selected_image()
        if it is not None:
            self.scene.update_items([it], "Image Opacity", opacity=max(0, min(100, int(v))) / 100.0)
            self._sync_insert_controls()

    def _insert_shadow_changed(self, v: bool):
        if self._insert_syncing or self.scene is None:
            return
        it = self._selected_image()
        if it is not None:
            self.scene.update_items([it], "Image Shadow", shadow=bool(v))

    # ---------------------------------------------------------------- docs
    def set_tool(self, tool: str):
        if hasattr(self, "act_canvas"):
            self.act_canvas.setChecked(False)
        if self.scene:
            self.scene.set_tool(tool)
        if tool in self.tool_actions:
            self.tool_actions[tool].setChecked(True)
        self._switch_context_page(tool)

    def _switch_context_page(self, tool: str):
        page = self._ctx_pages.get(tool, self._ctx_pages["select"])
        self._sync_context_controls()
        self.context_stack.setCurrentWidget(page)

    def _on_tool_changed(self, tool):
        self.act_canvas.setChecked(False)
        if tool in self.tool_actions:
            self.tool_actions[tool].setChecked(True)
        self._switch_context_page(tool)
        if tool == "cutout":
            self.status.emit("Cut Out: choose Horizontal or Vertical, click 1st cut line, move, click 2nd cut line (Esc cancels)")
        elif tool == "draw":
            self.status.emit("Draw: choose Float Draw (editable object) or Flat Draw (paint on base image), color, thickness & texture")
        elif tool == "erase":
            self.status.emit("Erase: erases flattened base image only (transparent by default; leaves floating objects untouched)")
        elif tool == "fill":
            self.status.emit("Fill: click any colored or transparent area on the canvas to flood-fill")
        elif tool == "select":
            self.status.emit("Select: hover an object to edit it, click a Step to edit its text, or drag empty canvas for a selection box")

    def open_capture(self, cid: int):
        if cid == self.current_id:
            return
        self.save_current()
        if cid not in self.scenes:
            rec = self.library.get(cid)
            sc = CanvasScene(self.library.load_image(cid), self.settings.canvas_defaults(), self)
            sc.load_elements(rec["elements"])
            hist = self.library.load_history(cid)
            if hist is not None:
                sc.load_undo_history(*hist)
            else:
                sc.undo_stack.setClean()
            sc.undo_stack.indexChanged.connect(lambda _i: self._on_changed())
            sc.document_changed.connect(lambda: self._sync_step_text_field())
            sc.document_changed.connect(lambda: self._sync_callout_text_field())
            sc.document_changed.connect(lambda: self._sync_insert_controls())
            sc.document_changed.connect(lambda: self._sync_text_style_views())
            sc.document_changed.connect(lambda: self._on_selection_for_bar())
            sc.defaults_changed.connect(self._on_scene_defaults_changed)
            sc.tool_changed.connect(self._on_tool_changed)
            sc.selectionChanged.connect(self._sync_enabled)
            sc.text_edit_requested.connect(self.edit_text)
            sc.item_created.connect(self._on_item_created)
            sc.item_activated.connect(self._on_item_activated)
            sc.selectionChanged.connect(self._on_selection_for_bar)
            sc.status_message.connect(self.status.emit)
            self.scenes[cid] = sc
        self.current_id = cid
        self.scene = self.scenes[cid]
        self.view.setScene(self.scene)
        self.set_tool("select")
        QTimer.singleShot(0, self.view.fit)
        self.view.fit()
        self.refresh_tray()
        self._sync_enabled()

    def shutdown(self):
        """Detach all open documents (called when the window closes)."""
        self.view._finish_inline_edit(commit=False)
        if getattr(self.view, "_app_filter_installed", False):
            app = QApplication.instance()
            from .canvas import _APP_CLICK_DISPATCHER
            if _APP_CLICK_DISPATCHER is not None:
                _APP_CLICK_DISPATCHER._views = [
                    r for r in _APP_CLICK_DISPATCHER._views if r() is not None and r() is not self.view]
            self.view._app_filter_installed = False

        self.view.hover_popup.hide_now()
        self._autosave.stop()
        self.save_current(sync=True)
        self.wait_for_saves()
        self._save_pool.shutdown(wait=True)
        self.view.setScene(None)
        for sc in self.scenes.values():
            sc.blockSignals(True)
            sc.undo_stack.blockSignals(True)

    def close_capture(self, cid: int):
        sc = self.scenes.pop(cid, None)
        if cid == self.current_id:
            self.current_id, self.scene = None, None
            self.view.setScene(None)
        if sc is not None:
            sc.deleteLater()

    # ---------------------------------------------------------- v3.3 selection -> tool + editor bar
    KIND_TOOL = {
        "freehand": "draw", "arrow": "arrow", "line": "line",
        "rect": "rect", "rounded_rect": "rect", "diamond": "rect", "triangle": "rect",
        "ellipse": "ellipse", "callout": "callout", "text": "text", "highlight": "highlight",
        "blur": "blur", "step": "step", "image": "insert",
    }

    def _on_item_activated(self, uid):
        sc = self.scene
        it = sc.item_by_uid(uid) if sc is not None else None
        if it is None:
            return
        # 5.0.5: Ctrl/Shift+click keeps the Select tool active so multi-select needs no
        # re-click of Select, and Select stays active while 2+ items are selected.
        keep_select = bool(getattr(sc, "_activation_keep_select", False))
        sc._activation_keep_select = False
        if keep_select or len(sc.selected_annotations()) >= 2:
            if sc.tool != "select":
                sc.set_tool("select", keep_selection=True)
            if "select" in self.tool_actions:
                self.tool_actions["select"].setChecked(True)
            self._switch_context_page("select")
            self._sync_bar_from_item(it)
            return
        # Pasted images stay in Select so Select persists through copy/paste/click-off.
        if sc.tool == "select" and it.kind == "image" and getattr(it, "pasted", False):
            self._sync_bar_from_item(it)
            return
        tool = self.KIND_TOOL.get(it.kind)
        if tool is None:
            return
        if sc.tool != tool and sc.tool not in ("crop",):
            sc.set_tool(tool, keep_selection=True)
        if tool in self.tool_actions:
            self.tool_actions[tool].setChecked(True)
        self._switch_context_page(tool)
        self._sync_bar_from_item(it)

    def _on_selection_for_bar(self):
        sc = self.scene
        if sc is None:
            return
        try:
            sel = sc.selected_annotations()
        except RuntimeError:
            return
        if len(sel) == 1:
            self._sync_bar_from_item(sel[0])
        else:
            self._sync_step_text_field()
            self._sync_callout_text_field()

    def _sync_bar_from_item(self, it):
        """Show the selected element's current settings in the editor bar."""
        k = it.kind
        if k == "image":
            self._sync_insert_controls()
            return
        d = it.to_dict()
        df = {}
        if k == "step":
            df = {"step_shape": it.step_shape, "step_fill": d["fill"], "step_border_color": d["stroke"],
                  "step_border_width": d["width"], "step_font_family": d["font_family"],
                  "step_font_size": d["font_size"], "step_text_color": d["text_color"],
                  "step_bold": bool(it.bold), "step_italic": bool(it.italic),
                  "step_underline": bool(it.underline),
                  "step_shadow": d["shadow"], "step_size": float(max(it.rect.width(), it.rect.height()))}
        elif k == "arrow":
            df = {"arrow_color": d["stroke"], "arrow_width": d["width"], "arrow_line_style": it.line_style,
                  "arrow_start_cap": it.start_cap, "arrow_end_cap": it.end_cap, "arrow_curved": bool(it.curved),
                  "arrow_shadow": d["shadow"]}
        elif k == "line":
            df = {"line_color": d["stroke"], "line_width": d["width"], "line_style": it.line_style,
                  "line_shadow": d["shadow"]}
        elif k in ("rect", "rounded_rect", "ellipse", "diamond", "triangle"):
            df = {"shape_stroke": d["stroke"], "shape_fill": d["fill"], "shape_width": d["width"],
                  "shape_shadow": d["shadow"], "shape_line_style": it.line_style}
            if k != "ellipse":
                df["shape_kind"] = k
        elif k == "callout":
            df = {"callout_style": it.callout_style, "callout_stroke": d["stroke"], "callout_fill": d["fill"],
                  "callout_width": d["width"], "callout_shadow": d["shadow"], "callout_text_color": d["text_color"],
                  "callout_font_family": d["font_family"], "callout_font_size": d["font_size"],
                  "callout_bold": bool(it.bold), "callout_italic": bool(it.italic),
                  "callout_underline": bool(it.underline), "callout_w": float(it.rect.width()),
                  "callout_h": float(it.rect.height())}
        elif k == "text":
            df = {"font_family": d["font_family"], "font_size": d["font_size"], "text_color": d["text_color"],
                  "text_bold": bool(it.bold), "text_italic": bool(it.italic), "text_underline": bool(it.underline),
                  "text_outline_enabled": bool(it.outline_enabled), "text_outline_color": d.get("outline_color", self.settings.text_outline_color),
                  "text_outline_width": float(it.outline_width), "text_shadow": d["shadow"],
                  "text_curved": bool(it.curved), "text_taper": int(it.taper)}
        elif k == "highlight":
            df = {"highlight": d["fill"], "highlight_opacity": float(it.opacity_value)}
        elif k == "blur":
            df = {"blur_mode": it.mode, "blur_strength": int(it.strength)}
        elif k == "freehand":
            df = {"draw_color": d["stroke"], "draw_width": d["width"], "draw_texture": it.texture,
                  "draw_shadow": d["shadow"]}
        for key, v in df.items():
            setattr(self.settings, key, v)
        self._sync_context_controls()
        self._sync_step_text_field()
        self._sync_callout_text_field()
        self._sync_insert_controls()

    def _selected_step(self):
        sc = self.scene
        if sc is None:
            return None
        sel = [i for i in sc.selected_annotations() if i.kind == "step"]
        return sel[0] if len(sel) == 1 else None

    def _sync_step_text_field(self):
        if not hasattr(self, "step_text_edit"):
            return
        st = self._selected_step()
        self.step_text_edit.blockSignals(True)
        self.step_text_edit.setText(st.text if st is not None else "")
        self.step_text_edit.setPlaceholderText("" if st is not None else "select a Step")
        self.step_text_edit.setEnabled(st is not None)
        self.step_text_edit.blockSignals(False)

    def _on_step_text_edited(self, text: str):
        st = self._selected_step()
        if st is not None and self.scene is not None:
            self.scene.set_item_text(st.uid, text)

    # ---- Callout "Text" field in the editor bar (two-way sync, like Step)
    def _selected_callout(self):
        sc = self.scene
        if sc is None:
            return None
        sel = [i for i in sc.selected_annotations() if i.kind == "callout"]
        return sel[0] if len(sel) == 1 else None

    def _sync_callout_text_field(self):
        if not hasattr(self, "callout_text_edit"):
            return
        co = self._selected_callout()
        if co is not None:
            text = co.text
        elif self.scene is not None:
            text = str(self.scene.defaults.get("callout_text", "Callout"))
        else:
            text = "Callout"
        self.callout_text_edit.blockSignals(True)
        if self.callout_text_edit.text() != text:
            self.callout_text_edit.setText(text)
        self.callout_text_edit.setPlaceholderText("Callout text")
        self.callout_text_edit.blockSignals(False)

    def _on_callout_text_edited(self, text: str):
        if self.scene is None:
            return
        co = self._selected_callout()
        if co is not None:
            self.scene.set_item_text(co.uid, text)
        else:
            self.scene.defaults["callout_text"] = text

    def _sync_text_style_views(self):
        """Keep the inline text editor font and the floating box B/I/U buttons in sync."""
        v = self.view
        try:
            if v._inline_editor is not None and self.scene is not None:
                it = self.scene.item_by_uid(v._inline_uid)
                if it is not None:
                    v._style_inline_editor(v._inline_editor, it)
            v.hover_popup.sync_style_buttons()
            v.hover_popup.sync_text_curve_controls()
        except RuntimeError:
            pass

    def sync_inline_text(self, uid: str, text: str):
        """Live text typed in the inline canvas editor -> editor bar Text fields."""
        it = self.scene.item_by_uid(uid) if self.scene is not None else None
        if it is None:
            return
        field = self.step_text_edit if it.kind == "step" else self.callout_text_edit if it.kind == "callout" else None
        if field is not None:
            field.blockSignals(True)
            field.setText(text)
            field.blockSignals(False)

    def _on_item_created(self, uid):
        it = self.scene.item_by_uid(uid) if self.scene else None
        if it is None:
            return
        if it.kind == "text":
            self.edit_text(uid)
        elif it.kind == "callout" and self.isVisible() and QApplication.platformName() != "offscreen":
            self.edit_text(uid)

    def edit_text(self, uid: str):
        if self.scene is None:
            return
        if not self.view.start_inline_edit(uid):
            it = self.scene.item_by_uid(uid)
            if it is not None:
                text, ok = QInputDialog.getMultiLineText(self, f"Edit {it.label}", "Text:", it.text)
                if ok:
                    self.scene.set_item_text(uid, text)

    def _on_changed(self):
        self._sync_enabled()
        self._autosave.start()

    def _sync_enabled(self):
        try:
            self._sync_enabled_impl()
        except RuntimeError:
            pass

    def _sync_enabled_impl(self):
        sc = self.scene
        has = sc is not None
        self.act_canvas.setEnabled(True)   # New Blank Canvas works even with an empty library
        for a in list(self.tool_actions.values()) + [self.act_copy, self.act_save,
                                                     self.act_flatten_all, self.act_reset_steps]:
            a.setEnabled(has)
        self.effects_button.setEnabled(has)
        sel = bool(has and sc.selected_annotations())
        for a in (self.act_flatten_sel, self.act_raise, self.act_lower):
            a.setEnabled(sel)
        self.act_delete.setEnabled(sel or bool(has and sc.marquee is not None))
        self.act_undo.setEnabled(has and sc.undo_stack.canUndo())
        self.act_redo.setEnabled(has and sc.undo_stack.canRedo())
        if has:
            self.act_undo.setToolTip(f"Undo {sc.undo_stack.undoText()}")
            self.act_redo.setToolTip(f"Redo {sc.undo_stack.redoText()}")

    def wait_for_saves(self, timeout: float = 5.0) -> None:
        """F5: Wait for any queued background save to finish."""
        fut = self._last_save_future
        if fut is not None:
            try:
                fut.result(timeout=timeout)
            except Exception:
                pass

    def save_current(self, sync: bool = False):
        sc, cid = self.scene, self.current_id
        if sc is None or cid is None or sc.undo_stack.isClean() or not self.library.exists(cid):
            return
        if sc.is_interacting():
            self._autosave.start()
            return
        img_copy = QImage(sc.base_image)
        thumb_copy = sc.render_composite()
        elements = sc.elements()
        snaps, hidx = sc.export_undo_history(max_steps=15)
        img_path, thumb_path = self.library.update_capture_metadata(
            cid, width=img_copy.width(), height=img_copy.height(), elements=elements,
        )
        self._in_memory_thumbs[cid] = thumb_copy
        sc.undo_stack.setClean()

        lib = self.library
        def _disk_write():
            lib.write_capture_files(img_path, thumb_path, image=img_copy, thumbnail=thumb_copy)
            lib.save_history(cid, snaps, hidx)

        if sync:
            self.wait_for_saves()
            _disk_write()
        else:
            self._last_save_future = self._save_pool.submit(_disk_write)
        self.document_saved.emit(cid)
        self.refresh_tray()

    def refresh_tray(self, rows: list[dict] | None = None):
        rows = self.library.recent(40) if rows is None else rows
        thumbs = {
            r["id"]: (self._in_memory_thumbs.get(r["id"]) or self.library.load_thumbnail(r["id"]))
            for r in rows
        }
        self.tray.populate(rows, thumbs, self.current_id)

    # ---------------------------------------------------------------- actions
    def undo(self):
        if self.scene:
            self.scene.undo_stack.undo()

    def redo(self):
        if self.scene:
            self.scene.undo_stack.redo()

    def flatten_selected(self):
        if self.scene and self.scene.flatten_selected():
            self.status.emit("Flattened selected annotations onto the image")

    def flatten_all(self):
        if self.scene and self.scene.flatten():
            self.status.emit("Flattened all annotations onto the image")

    def _step_style(self) -> str:
        style = getattr(self.settings, "step_number_style", "numbers")
        return style if style in dict(STEP_STYLE_LABELS) else "numbers"

    def _step_style_changed(self, style):
        style = style if style in dict(STEP_STYLE_LABELS) else "numbers"
        self._broadcast_default("step_number_style", style)
        try:
            self.settings.save()
        except Exception:
            pass
        nxt = self.scene.step_counter if self.scene else 1
        self.status.emit(f"Step numbering: {dict(STEP_STYLE_LABELS)[style]} (next step: {format_step_label(nxt, style)})")

    def reset_steps(self):
        if self.scene:
            self.scene.reset_steps(1)
            first = format_step_label(1, self._step_style())
            self.status.emit(f"Step counter reset to {first}")

    def apply_effect(self, name, **kw):
        if not self.scene:
            return
        scope = "selected item" if len(self.scene.selected_annotations()) == 1 else "whole image"
        self.scene.apply_effect(name, **kw)
        if scope == "whole image":
            self.view.fit()
        self.status.emit(f"Applied {name.replace('_', ' ')} to {scope}")

    def _tint_effect(self):
        c = QColorDialog.getColor(QColor("#1a73e8"), self, "Tint Color")
        if c.isValid():
            self.apply_effect("color_filter", preset="tint", tint_color=c.name())

    def _on_effect_menu_hovered(self, act: QAction):
        if not self.scene:
            return
        data = act.data() if act is not None else None
        if isinstance(data, tuple) and len(data) == 3 and data[0] == "preview":
            self.scene.preview_effect(data[1], **data[2])
        else:
            self.scene.clear_effect_preview()

    def _on_effect_menu_hidden(self):
        if self.scene:
            self.scene.clear_effect_preview()

    def _run_live_slider(self, title: str, sliders: list[dict], effect_name: str,
                         map_values, note: str = ""):
        if not self.scene:
            return
        sc = self.scene
        d = LiveSliderEffectDialog(
            title, sliders,
            on_preview=lambda vals: sc.preview_effect(effect_name, **map_values(vals)),
            parent=self, note=note,
        )
        res = qt_exec(d)
        sc.clear_effect_preview()
        if res == QDialog.DialogCode.Accepted:
            self.apply_effect(effect_name, **map_values(d.values()))

    def _brightness_effect(self):
        self._run_live_slider(
            "Brightness",
            [{"key": "amount", "label": "Brightness:", "min": -100, "max": 100, "default": 0,
              "step": 2, "page": 10, "fmt": lambda v: f"{int(v):+d}%"}],
            "brightness",
            lambda v: {"amount": int(v["amount"])},
        )

    def _contrast_effect(self):
        self._run_live_slider(
            "Contrast",
            [{"key": "amount", "label": "Contrast:", "min": -100, "max": 100, "default": 0,
              "step": 2, "page": 10, "fmt": lambda v: f"{int(v):+d}%"}],
            "contrast",
            lambda v: {"amount": int(v["amount"])},
        )

    def _clarity_effect(self):
        self._run_live_slider(
            "Clarity (Soften \u2194 Sharpen)",
            [
                {"key": "amount", "label": "Clarity:", "min": -100, "max": 100, "default": 0,
                 "step": 2, "page": 10, "fmt": lambda v: f"{int(v):+d}"},
                {"key": "radius", "label": "Radius:", "min": 5, "max": 50, "default": 20,
                 "step": 1, "page": 5, "div": 10.0, "fmt": lambda v: f"{v:.1f} px"},
            ],
            "clarity",
            lambda v: {"amount": int(v["amount"]), "radius": float(v["radius"])},
            note="Slide left to soften/blur, 0 for no change, right for strong sharpening.",
        )

    def _bc_effect(self):
        self._brightness_effect()

    def _rotate_custom(self):
        self._run_live_slider(
            "Rotate",
            [{"key": "angle", "label": "Angle:", "min": -180, "max": 180, "default": 0,
              "step": 1, "page": 15, "fmt": lambda v: f"{int(v)}\u00b0"}],
            "rotate",
            lambda v: {"angle": float(v["angle"])},
        )

    def _sharpen_effect(self):
        if not self.scene:
            return
        d = SharpenDialog(self)
        if qt_exec(d) == QDialog.DialogCode.Accepted:
            self.apply_effect("sharpen", percent=d.strength(), radius=d.radius())

    def _opacity_effect(self):
        self._run_live_slider(
            "Opacity",
            [{"key": "pct", "label": "Opacity:", "min": 0, "max": 100, "default": 100,
              "step": 1, "page": 10, "fmt": lambda v: f"{int(v)}%"}],
            "opacity",
            lambda v: {"opacity": v["pct"] / 100.0},
        )

    def _run_enhance_async(self, src: QImage, *, scale: int, strength: int,
                           mode: str, realesrgan_bin: str, keep_original_size: bool,
                           model: str = "screenshots"):
        """F3: Run Enhance off the GUI thread with cancelable progress and crash-proof fallback.

        No short processing timeout: the worker only applies a generous hang guard."""
        from .qt import QProgressDialog, QThread, pyqtSignal

        class _EnhanceWorker(QThread):
            finished_result = pyqtSignal(object, object)

            def __init__(self, image, parent=None):
                super().__init__(parent)
                self._img = QImage(image)
                self._cancelled = False

            def request_cancel(self):
                self._cancelled = True

            def run(self):
                try:
                    out, _off, info = effects.enhance_upscale_detailed(
                        self._img,
                        scale=scale,
                        strength=strength,
                        mode=mode,
                        realesrgan_bin=realesrgan_bin,
                        keep_original_size=keep_original_size,
                        timeout=None,
                        cancel_check=lambda: self._cancelled,
                        model=model,
                    )
                    self.finished_result.emit(out, info)
                except Exception as exc:
                    self.finished_result.emit(
                        None,
                        {"used_ai": False, "cancelled": False,
                         "fallback_reason": f"Enhance failed safely: {exc}"},
                    )

        prog_text = "Enhancing image..."
        if mode in ("ai", "auto"):
            est = effects.estimate_ai_enhance_seconds(src.width(), src.height(), scale, model)
            prog_text = f"Enhancing image with AI ({effects.format_enhance_estimate(est)})..."
        prog = QProgressDialog(prog_text, "Cancel", 0, 0, self)
        prog.setWindowTitle("Enhance / Upscale")
        prog.setWindowModality(Qt.WindowModality.WindowModal)
        prog.setMinimumDuration(0)

        holder: dict = {"img": None, "info": {"cancelled": True}}
        worker = _EnhanceWorker(src, self)

        def _done(out_img, info):
            holder["img"] = out_img
            holder["info"] = info or {}
            prog.accept()

        worker.finished_result.connect(_done)
        prog.canceled.connect(worker.request_cancel)
        worker.start()
        qt_exec(prog)
        worker.wait(5000)
        return holder["img"], holder["info"]

    @staticmethod
    def _extract_tight_element_source(item) -> tuple[QImage, "QRectF"]:
        """G8: Crop a selected element to its tight non-transparent alpha bbox before enhancing."""
        from .qt import QRectF
        if isinstance(item, ImageItem) and not item._image.isNull() and not item.item_effects:
            raw = effects.to_argb(item._image)
            bb = effects.content_bbox(raw)
            r = item.rect.normalized()
            if bb is not None and bb != raw.rect():
                tight = raw.copy(bb)
                iw = max(1.0, float(raw.width()))
                ih = max(1.0, float(raw.height()))
                sx = r.width() / iw
                sy = r.height() / ih
                local_bb = QRectF(r.left() + bb.left() * sx, r.top() + bb.top() * sy,
                                  bb.width() * sx, bb.height() * sy)
                return tight, item.mapRectToScene(local_bb)
            return raw, item.mapRectToScene(r)
        raw, local_r = item._render_to_image()
        bb = effects.content_bbox(raw)
        if bb is not None:
            tight = raw.copy(bb)
            local_bb = QRectF(local_r.left() + bb.left(), local_r.top() + bb.top(),
                              float(bb.width()), float(bb.height()))
            return tight, item.mapRectToScene(local_bb)
        return raw, item.mapRectToScene(local_r)

    def _apply_enhanced_to_image_item(self, item: ImageItem, out_img: QImage,
                                      tight_scene, keep_orig: bool) -> None:
        """G8: Place tight enhanced pixels on *item* with no transparent padding; prompt to expand if needed."""
        import base64, math
        from .qt import QBuffer, QByteArray, QIODevice
        sc = self.scene
        if sc is None:
            return
        # Trim any residual transparent border unless keeping original size
        if not keep_orig:
            ob = effects.content_bbox(out_img)
            if ob is not None and ob != out_img.rect():
                out_img = out_img.copy(ob)
        target_w = float(tight_scene.width()) if keep_orig else float(out_img.width())
        target_h = float(tight_scene.height()) if keep_orig else float(out_img.height())
        if keep_orig:
            new_x = float(tight_scene.left())
            new_y = float(tight_scene.top())
        else:
            cx, cy = float(tight_scene.center().x()), float(tight_scene.center().y())
            new_x = cx - target_w / 2.0
            new_y = cy - target_h / 2.0

        uid = item.uid
        doc = sc.doc_rect()
        if target_w > doc.width() or target_h > doc.height():
            if sc.confirm_expand_canvas(int(round(target_w)), int(round(target_h)),
                                        int(doc.width()), int(doc.height()),
                                        what="The enhanced element"):
                new_w = max(int(doc.width()), int(math.ceil(target_w)))
                new_h = max(int(doc.height()), int(math.ceil(target_h)))
                sc.resize_canvas(new_w, new_h, anchor=(0.5, 0.5))
                item = sc.item_by_uid(uid) or item
                doc2 = sc.doc_rect()
                new_x = max(0.0, (doc2.width() - target_w) / 2.0)
                new_y = max(0.0, (doc2.height() - target_h) / 2.0)

        ba = QByteArray()
        buf = QBuffer(ba)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        out_img.save(buf, "PNG")
        b64 = base64.b64encode(bytes(ba)).decode("ascii")
        after = item.to_dict()
        after["image_b64"] = b64
        after["x"] = new_x
        after["y"] = new_y
        after["rect"] = [0.0, 0.0, target_w, target_h]
        after["item_effects"] = []
        sc.replace_item_from_dict(item, after, "Enhance")

    def _enhance_effect(self):
        if not self.scene:
            return
        self.scene.clear_effect_preview()
        sel = self.scene.selected_annotations()
        single_item = sel[0] if len(sel) == 1 else None
        tight_scene = None
        if single_item is not None:
            src, tight_scene = self._extract_tight_element_source(single_item)
        else:
            src = self.scene.base_image
        esrgan = getattr(self.settings, "realesrgan_path", "")
        d = EnhanceDialog(src, realesrgan_path=esrgan, parent=self,
                          default_keep_original=(single_item is not None))
        if qt_exec(d) != QDialog.DialogCode.Accepted:
            return
        scale = d.scale_factor()
        strength = d.strength()
        mode = d.mode()
        keep_orig = d.keep_original_size()
        model = d.model()

        if mode in ("ai", "auto") and effects.find_realesrgan(esrgan):
            out_img, info = self._run_enhance_async(
                src, scale=scale, strength=strength, mode=mode,
                realesrgan_bin=esrgan, keep_original_size=keep_orig, model=model,
            )
            if info.get("cancelled"):
                self.status.emit("Enhance cancelled")
                return
            if out_img is None or out_img.isNull():
                QMessageBox.warning(self, "Enhance", info.get("fallback_reason") or "Enhance failed.")
                return
            sc = self.scene
            if single_item is not None:
                if isinstance(single_item, ImageItem):
                    self._apply_enhanced_to_image_item(single_item, out_img, tight_scene, keep_orig)
                else:
                    self.apply_effect("enhance", scale=scale, strength=strength,
                                      mode="lanczos", keep_original_size=keep_orig)
            else:
                before = sc.snapshot()
                sc._push_shifted(before, out_img, 0, 0, "Enhance")
                self.view.fit()
            note = info.get("fallback_reason")
            if note:
                self.status.emit(note)
                QMessageBox.information(self, "Enhance", note)
            else:
                self.status.emit(
                    f"Enhanced ({'AI' if info.get('used_ai') else 'Fast'} {scale}x"
                    f"{', kept original size' if keep_orig else ''})"
                )
        else:
            if single_item is not None and isinstance(single_item, ImageItem):
                out_img, _shift = effects.enhance_upscale(
                    src, scale=scale, strength=strength, mode="lanczos",
                    realesrgan_bin=esrgan, keep_original_size=keep_orig, model=model,
                )
                self._apply_enhanced_to_image_item(single_item, out_img, tight_scene, keep_orig)
                self.status.emit(
                    f"Enhanced selected item (Fast {scale}x"
                    f"{', kept original size' if keep_orig else ''})"
                )
            else:
                self.apply_effect("enhance", scale=scale, strength=strength,
                                  mode="lanczos", realesrgan_bin=esrgan,
                                  keep_original_size=keep_orig, model=model)

    def canvas_size_dialog(self):
        if not self.scene:
            return
        d = CanvasSizeDialog(self.scene.base_image.width(), self.scene.base_image.height(), self)
        if qt_exec(d) == QDialog.DialogCode.Accepted:
            d.apply_to(self.scene)
            self.view.fit()

    def composite(self) -> QImage | None:
        return self.scene.render_composite() if self.scene else None

    def copy_to_clipboard(self):
        if self.scene is not None and self.scene.marquee is not None:
            if self.scene.copy_marquee_to_clipboard():
                return
        img = self.composite()
        if img is not None:
            copy_image_to_clipboard(img)
            self.status.emit("Copied to clipboard (alpha transparency preserved)")

    def export_dialog(self):
        img = self.composite()
        if img is None:
            return
        from pathlib import Path
        folder = Path(self.settings.save_folder).expanduser()
        folder.mkdir(parents=True, exist_ok=True)
        ext = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}.get(self.settings.default_format, "png")
        title = self.library.get(self.current_id)["title"] if self.current_id else "capture"
        safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in title).strip() or "capture"
        path, _ = QFileDialog.getSaveFileName(self, "Export", str(folder / f"{safe}.{ext}"),
                                              "PNG (*.png);;JPEG (*.jpg *.jpeg);;WebP (*.webp)")
        if path:
            export_image(img, path)
            self.status.emit(f"Saved {path}")


def _safe_disconnect(scene):
    try:
        scene.selectionChanged.disconnect()
    except (RuntimeError, TypeError):
        pass


def export_image(img: QImage, path: str) -> bool:
    """Save composite to PNG (full alpha), JPEG (white bg), or WebP (full alpha)."""
    low = path.lower()
    if low.endswith((".jpg", ".jpeg")):
        flat = QImage(img.size(), QImage.Format.Format_RGB32)
        flat.fill(QColor("white"))
        from .qt import QPainter
        p = QPainter(flat); p.drawImage(0, 0, img); p.end()
        return flat.save(path, "JPEG", 92)
    if low.endswith(".webp"):
        if img.save(path, "WEBP", 90):
            return True
        try:
            effects.qimage_to_pil(img).save(path, "WEBP", quality=90)
            return True
        except Exception:
            return False
    return img.convertToFormat(QImage.Format.Format_ARGB32).save(path, "PNG")
