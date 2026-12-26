"""Color swatch picker (with custom QColorDialog) and floating Hover Edit Box."""
from __future__ import annotations

from .qt import qt_exec, QPoint, Qt, QTimer, pyqtSignal
from .qt import QColor
from .qt import (QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFontComboBox,
                             QFrame, QGridLayout, QHBoxLayout, QLabel, QMenu, QPushButton,
                             QSlider, QSpinBox, QToolButton, QVBoxLayout, QWidget, QWidgetAction)

from .icons import color_icon
from .items import (ARROW_CAPS, BLUR_MODES, CALLOUT_STYLES, DRAW_TEXTURES, LINE_STYLES,
                    SHAPE_KINDS, STEP_SHAPES, AnnotationItem, BlurItem, CalloutItem,
                    FreehandItem, HighlightItem, ImageItem, LineItem, StepItem, TextItem,
                    color_to_str)

SWATCHES = [
    "#FFE53935", "#FFFF7043", "#FFFFC107", "#FF43A047", "#FF1E88E5", "#FF8E24AA",
    "#FF00ACC1", "#FFD81B60", "#FF202124", "#FF5F6368", "#FFFFFFFF", "#00000000",
]

SHAPE_LABELS = [
    ("rect", "Rectangle"),
    ("rounded_rect", "Rounded Rect"),
    ("ellipse", "Ellipse"),
    ("diamond", "Diamond"),
    ("triangle", "Triangle"),
    ("callout:rounded", "Rounded Callout"),
    ("callout:rect", "Rectangle Callout"),
    ("callout:circle", "Circle Callout"),
    ("callout:oval", "Oval Callout"),
]

CALLOUT_STYLE_LABELS = [
    ("rounded", "Rounded Callout"),
    ("rect", "Rectangle Callout"),
    ("circle", "Circle Callout"),
    ("oval", "Oval Callout"),
]

STEP_SHAPE_LABELS = [
    ("circle", "Circle"),
    ("rounded_square", "Rounded Square"),
    ("square", "Square"),
    ("diamond", "Diamond"),
    ("hexagon", "Hexagon"),
]

CAP_LABELS = [
    ("none", "None"),
    ("open", "Open Arrow"),
    ("filled", "Filled"),
    ("stealth", "Stealth"),
    ("circle", "Circle"),
    ("diamond", "Diamond"),
    ("square", "Square"),
]

BLUR_LABELS = [
    ("gaussian", "Gaussian"),
    ("pixelate", "Pixelate"),
    ("box", "Box Blur"),
]

TEXTURE_LABELS = [
    ("smooth", "Smooth"),
    ("chalk", "Chalk / Pencil"),
    ("spray_fine", "Spray Paint (Fine)"),
    ("spray_heavy", "Spray Paint (Heavy)"),
]


class ColorSwatchButton(QToolButton):
    """Compact color button with preset swatches + Custom Color (QColorDialog)."""

    color_changed = pyqtSignal(QColor)

    def __init__(self, initial: QColor | str = "#FFE53935", tip: str = "Color",
                 allow_transparent: bool = False, parent=None):
        super().__init__(parent)
        self._color = QColor(initial)
        self._allow_transparent = allow_transparent
        self._popup_open = False
        self.setToolTip(tip)
        self.setAutoRaise(True)
        self.setIcon(color_icon(self._color))
        self.clicked.connect(self._show_menu)

    def color(self) -> QColor:
        return QColor(self._color)

    def set_color(self, c: QColor | str):
        self._color = QColor(c)
        self.setIcon(color_icon(self._color))

    def _emit_color(self, c: QColor):
        self.set_color(c)
        self.color_changed.emit(QColor(c))

    def _pick_custom(self):
        self._popup_open = True
        try:
            opts = QColorDialog.ColorDialogOption.ShowAlphaChannel if self._allow_transparent else QColorDialog.ColorDialogOption(0)
            c = QColorDialog.getColor(self._color, self, self.toolTip() or "Custom Color", opts)
            if c.isValid():
                self._emit_color(c)
        finally:
            self._popup_open = False

    def _show_menu(self):
        self._popup_open = True
        menu = QMenu(self)
        holder = QWidget(menu)
        lay = QVBoxLayout(holder)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(6)
        grid = QGridLayout()
        grid.setSpacing(4)
        swatches = SWATCHES if self._allow_transparent else [s for s in SWATCHES if s != "#00000000"]
        for i, hex_c in enumerate(swatches):
            b = QToolButton()
            b.setIcon(color_icon(QColor(hex_c), 20))
            b.setAutoRaise(True)
            b.clicked.connect(lambda _c=False, hc=hex_c, m=menu: (m.close(), self._emit_color(QColor(hc))))
            grid.addWidget(b, i // 6, i % 6)
        lay.addLayout(grid)
        custom = QPushButton("Custom Color...")
        custom.clicked.connect(lambda _c=False, m=menu: (m.close(), self._pick_custom()))
        lay.addWidget(custom)
        wa = QWidgetAction(menu)
        wa.setDefaultWidget(holder)
        menu.addAction(wa)
        try:
            qt_exec(menu, self.mapToGlobal(QPoint(0, self.height())))
        finally:
            self._popup_open = False



FONT_SIZE_PRESETS = ["Auto", "8", "10", "12", "14", "16", "18", "20", "24", "28", "32", "36", "48", "60", "72", "96", "120"]


class FontSizeCombo(QComboBox):
    """F9: Editable font-size selector with 'Auto' as first entry and manual numeric sizes."""

    size_chosen = pyqtSignal(object)  # None for Auto, or int (6..200) for Manual

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setEditable(True)
        self.addItems(FONT_SIZE_PRESETS)
        self.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.setMinimumWidth(68)
        self.setMaximumWidth(86)
        self.setToolTip("Font size (Auto shrinks to fit the box; pick a number for fixed size)")
        self._last_manual = 18
        self._emitting = False
        self.activated.connect(self._on_activated)
        if self.lineEdit() is not None:
            self.lineEdit().editingFinished.connect(self._on_editing_finished)

    def _emit_text(self, txt: str) -> None:
        if self._emitting:
            return
        t = (txt or "").strip()
        if t.lower() == "auto" or not t:
            self._emitting = True
            try:
                self.setCurrentIndex(0)
            finally:
                self._emitting = False
            self.size_chosen.emit(None)
            return
        try:
            n = max(6, min(200, int(round(float(t)))))
        except ValueError:
            return
        self._last_manual = n
        self._emitting = True
        try:
            self.setEditText(str(n))
        finally:
            self._emitting = False
        self.size_chosen.emit(n)

    def _on_activated(self, idx: int) -> None:
        self._emit_text(self.itemText(idx))

    def _on_editing_finished(self) -> None:
        self._emit_text(self.currentText())

    def set_auto(self) -> None:
        self.blockSignals(True)
        self.setCurrentIndex(0)
        self.setEditText("Auto")
        self.blockSignals(False)

    def set_manual_size(self, size: int) -> None:
        n = max(6, min(200, int(round(size))))
        self._last_manual = n
        self.blockSignals(True)
        idx = self.findText(str(n))
        if idx >= 0:
            self.setCurrentIndex(idx)
        else:
            self.setCurrentIndex(-1)
            self.setEditText(str(n))
        self.blockSignals(False)

    def is_auto(self) -> bool:
        return self.currentText().strip().lower() == "auto"

    def current_size(self) -> int | None:
        if self.is_auto():
            return None
        try:
            return max(6, min(200, int(round(float(self.currentText().strip())))))
        except ValueError:
            return self._last_manual

    # Compatibility shims if callers treat this like a QSpinBox
    def value(self) -> int:
        sz = self.current_size()
        return self._last_manual if sz is None else sz

    def setValue(self, v: int) -> None:
        self.set_manual_size(int(v))


class HoverEditPopup(QFrame):
    """Floating edit box shown near a hovered or inline-edited non-flattened annotation."""

    item_modified = pyqtSignal(str)   # uid

    def __init__(self, view):
        super().__init__(view.viewport())
        self.view = view
        self.scene = None
        self.item_uid: str | None = None
        self._last_fill: dict[str, str] = {}
        self._mouse_inside = False
        self._locked_for_inline = False
        self.mode = "shape"          # "shape" (hover / single-click) | "text" (inline text edit)
        self._pinned_uid: str | None = None   # v3.3: selected item keeps its edit box open
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.setInterval(300)
        self._hide_timer.timeout.connect(self._maybe_hide)
        self.setObjectName("HoverEditPopup")
        self.setStyleSheet("""
            QFrame#HoverEditPopup {
                background: #ffffff;
                border: 1px solid #9aa0a6;
                border-radius: 6px;
            }
            QFrame#HoverEditPopup QLabel { font-size: 9pt; color: #3c4043; }
            QFrame#HoverEditPopup QCheckBox { font-size: 9pt; }
            QFrame#HoverEditPopup QComboBox, QFrame#HoverEditPopup QSpinBox,
            QFrame#HoverEditPopup QDoubleSpinBox { font-size: 9pt; min-height: 22px; }
            QFrame#HoverEditPopup QPushButton { font-size: 9pt; padding: 2px 6px; }
        """)
        self.root_layout = QVBoxLayout(self)
        self.root_layout.setContentsMargins(8, 6, 8, 6)
        self.root_layout.setSpacing(4)
        self.hide()

    def set_scene(self, scene):
        self.scene = scene
        self.hide_now()

    def lock_for_item(self, item: AnnotationItem):
        """Keep the floating edit box open & interactive during inline text editing."""
        self._locked_for_inline = True
        # v3.2: double-click inline text editing -> Text Edit mode (font controls only)
        self.mode = "text" if isinstance(item, (CalloutItem, StepItem)) else "shape"
        self.show_for_item(item, force_rebuild=True)

    def unlock(self):
        self._locked_for_inline = False
        if self._pinned_uid is not None:
            self.mode = "shape"
            it = self._current_item()
            if it is not None:
                self.show_for_item(it, force_rebuild=True)
            return
        if self.mode != "shape":
            # Inline editing finished: return to Shape / Object mode
            self.mode = "shape"
            it = self._current_item()
            if it is not None and self.isVisible():
                self.show_for_item(it, force_rebuild=True)
        self.schedule_hide()

    def hide_now(self):
        self._locked_for_inline = False
        self.mode = "shape"
        self._hide_timer.stop()
        self.item_uid = None
        self.hide()

    def pin_for_item(self, item: AnnotationItem, show: bool = True):
        """Keep the edit box visible while *item* stays selected."""
        self._pinned_uid = item.uid
        self._hide_timer.stop()
        if show:
            self.mode = "shape" if not self._locked_for_inline else self.mode
            self.show_for_item(item, force_rebuild=True)
            self.raise_()

    def unpin(self):
        self._pinned_uid = None

    def schedule_hide(self):
        if self._locked_for_inline or self._pinned_uid is not None or self.selection_lock_uid() is not None:
            return
        if not self._mouse_inside and not self._any_child_popup_open():
            self._hide_timer.start()

    def _any_child_popup_open(self) -> bool:
        for cb in self.findChildren(ColorSwatchButton):
            if cb._popup_open:
                return True
        for combo in self.findChildren(QComboBox):
            if combo.view() and combo.view().isVisible():
                return True
        return False

    def contains_widget(self, w: QWidget | None) -> bool:
        if w is None:
            return False
        return w is self or self.isAncestorOf(w) or self._any_child_popup_open()

    def _maybe_hide(self):
        if self._pinned_uid is not None:
            return
        if self._locked_for_inline or self._mouse_inside or self._any_child_popup_open():
            return
        self.item_uid = None
        self.hide()

    def enterEvent(self, e):
        self._mouse_inside = True
        self._hide_timer.stop()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self._mouse_inside = False
        self.schedule_hide()
        super().leaveEvent(e)

    def _clear_layout(self):
        while self.root_layout.count():
            item = self.root_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
            elif item.layout() is not None:
                sub = item.layout()
                while sub.count():
                    si = sub.takeAt(0)
                    sw = si.widget()
                    if sw is not None:
                        sw.hide()
                        sw.setParent(None)
                        sw.deleteLater()

    def _add_italic_underline(self, row, item, label: str):
        for ch, prop in (("I", "italic"), ("U", "underline")):
            b = QPushButton(ch)
            b.setCheckable(True)
            b.setChecked(bool(getattr(item, prop, False)))
            b.setFixedWidth(26)
            b.setToolTip(prop.title())
            b.setObjectName(f"{label.lower()}_{prop}_btn")
            f = b.font()
            if prop == "italic":
                f.setItalic(True)
            else:
                f.setUnderline(True)
            b.setFont(f)
            b.toggled.connect(lambda v, pr=prop, lb=label: self._update(f"{lb} {pr.title()}", **{pr: bool(v)}))
            row.addWidget(b)

    def sync_style_buttons(self):
        """Refresh B / I / U toggle states from the current item (toolbar changed them)."""
        it = self._current_item()
        if it is None or not self.isVisible():
            return
        for b in self.findChildren(QPushButton):
            if not b.isCheckable() or b.text() not in ("B", "I", "U"):
                continue
            prop = {"B": "bold", "I": "italic", "U": "underline"}[b.text()]
            if hasattr(it, prop):
                b.blockSignals(True)
                b.setChecked(bool(getattr(it, prop)))
                b.blockSignals(False)

    def sync_text_curve_controls(self):
        """Refresh Curved / Taper from the current Text item (toolbar or undo changed them)."""
        it = self._current_item()
        if it is None or not isinstance(it, TextItem) or not self.isVisible():
            return
        cb = self.findChild(QPushButton, "text_curved_btn")
        if cb is not None:
            cb.blockSignals(True); cb.setChecked(bool(it.curved)); cb.blockSignals(False)
        tp = self.findChild(QSpinBox, "text_taper_spin")
        if tp is not None:
            tp.blockSignals(True); tp.setValue(int(it.taper)); tp.blockSignals(False)

    def _current_item(self) -> AnnotationItem | None:
        if self.scene is None or self.item_uid is None:
            return None
        return self.scene.item_by_uid(self.item_uid)

    def _update(self, label: str, **props):
        it = self._current_item()
        if it is not None and self.scene is not None:
            self.scene.update_items([it], label, **props)
            self.item_modified.emit(it.uid)

    def selection_lock_uid(self) -> str | None:
        """Uid of the single selected annotation, if exactly one is selected."""
        sc = self.scene
        if sc is None:
            return None
        try:
            sel = sc.selected_annotations()
        except RuntimeError:
            return None
        return sel[0].uid if len(sel) == 1 else (sel[0].uid if sel else None)

    def show_for_item(self, item: AnnotationItem, force_rebuild: bool = False):
        if self.scene is None:
            return
        self._hide_timer.stop()
        lock = self.selection_lock_uid()
        if lock is not None and item.uid != lock and not force_rebuild:
            # While an element is selected, its box stays; hovering others never switches it.
            return
        if self._locked_for_inline and not force_rebuild and self.item_uid != item.uid:
            return
        if not force_rebuild and self.isVisible() and self.item_uid == item.uid:
            return
        self.item_uid = item.uid
        self._build_controls(item)
        # v3.3: when the box is already visible, newly added controls can stay
        # explicitly hidden (hide() survives reparenting), which collapsed the box
        # to an empty 18x14 stub on Step double-click. Show them explicitly.
        for i in range(self.root_layout.count()):
            li = self.root_layout.itemAt(i)
            if li.widget() is not None:
                li.widget().show()
            elif li.layout() is not None:
                sub = li.layout()
                for j in range(sub.count()):
                    sw = sub.itemAt(j).widget()
                    if sw is not None:
                        sw.show()
        self.layout().invalidate()
        self.layout().activate()
        hint = self.layout().totalSizeHint()
        self.resize(max(hint.width(), 1), max(hint.height(), 1))
        self._position_near(item)
        self.show()
        self.raise_()

    def _position_near(self, item: AnnotationItem):
        """G4: Place popup to the RIGHT of the element (so dropdowns never cover it).
        Fallback order: right -> left -> below -> above."""
        srect = item.mapRectToScene(item.content_rect().normalized())
        tl = self.view.mapFromScene(srect.topLeft())
        br = self.view.mapFromScene(srect.bottomRight())
        el_l, el_r = min(tl.x(), br.x()), max(tl.x(), br.x())
        el_t, el_b = min(tl.y(), br.y()), max(tl.y(), br.y())
        vp = self.view.viewport().rect()
        pw, ph = self.width(), self.height()
        margin = 6
        gap = 12

        def _clamp(v: int, lo: int, hi: int) -> int:
            return lo if hi < lo else max(lo, min(v, hi))

        # 1. Right of element
        rx = el_r + gap
        if rx + pw <= vp.width() - margin:
            y = _clamp(el_t, margin, vp.height() - ph - margin)
            self.move(int(rx), int(y))
            return
        # 2. Left of element
        lx = el_l - pw - gap
        if lx >= margin:
            y = _clamp(el_t, margin, vp.height() - ph - margin)
            self.move(int(lx), int(y))
            return
        # 3. Below element
        by = el_b + gap
        if by + ph <= vp.height() - margin:
            x = _clamp(el_l, margin, vp.width() - pw - margin)
            self.move(int(x), int(by))
            return
        # 4. Above element
        ay = el_t - ph - gap
        if ay >= margin:
            x = _clamp(el_l, margin, vp.width() - pw - margin)
            self.move(int(x), int(ay))
            return
        # Fallback if element fills the viewport: side with most room, clamped
        x = _clamp(el_r + gap, margin, vp.width() - pw - margin)
        y = _clamp(el_t, margin, vp.height() - ph - margin)
        self.move(int(x), int(y))

    def _row(self) -> QHBoxLayout:
        r = QHBoxLayout()
        r.setSpacing(6)
        r.setContentsMargins(0, 0, 0, 0)
        self.root_layout.addLayout(r)
        return r

    def _build_controls(self, item: AnnotationItem):
        self._clear_layout()
        if isinstance(item, FreehandItem):
            self._build_freehand_controls(item)
        elif isinstance(item, LineItem):
            self._build_arrow_controls(item)
        elif isinstance(item, CalloutItem):
            self._build_callout_controls(item)
        elif isinstance(item, StepItem):
            self._build_step_controls(item)
        elif isinstance(item, HighlightItem):
            self._build_highlight_controls(item)
        elif isinstance(item, BlurItem):
            self._build_blur_controls(item)
        elif isinstance(item, TextItem):
            self._build_text_controls(item)
        elif isinstance(item, ImageItem):
            self._build_image_controls(item)
        elif item.is_shape:
            self._build_shape_controls(item)

    # ---- Freehand / Float Draw ------------------------------------------
    def _build_freehand_controls(self, item: FreehandItem):
        r1 = self._row()
        r1.addWidget(QLabel("Color"))
        cbtn = ColorSwatchButton(item.stroke, "Draw color")
        cbtn.color_changed.connect(lambda c: self._update("Draw Color", stroke=color_to_str(c)))
        r1.addWidget(cbtn)
        r1.addWidget(QLabel("Width"))
        ws = QDoubleSpinBox()
        ws.setRange(1, 50); ws.setDecimals(0); ws.setValue(item.pen_width)
        ws.valueChanged.connect(lambda v: self._update("Draw Width", width=float(v)))
        r1.addWidget(ws)
        r1.addWidget(QLabel("Texture"))
        tx = QComboBox()
        for k, lab in TEXTURE_LABELS:
            tx.addItem(lab, k)
        tx.setCurrentIndex(max(0, tx.findData(item.texture)))
        tx.currentIndexChanged.connect(lambda _i, c=tx: self._update("Draw Texture", texture=c.currentData()))
        r1.addWidget(tx)
        sh = QCheckBox("Shadow")
        sh.setChecked(item.shadow)
        sh.toggled.connect(lambda v: self._update("Draw Shadow", shadow=bool(v)))
        r1.addWidget(sh)

    # ---- Arrow / Line ---------------------------------------------------
    def _build_arrow_controls(self, item: LineItem):
        r1 = self._row()
        r1.addWidget(QLabel("Color"))
        cbtn = ColorSwatchButton(item.stroke, "Arrow color")
        cbtn.color_changed.connect(lambda c: self._update("Arrow Color", stroke=color_to_str(c)))
        r1.addWidget(cbtn)
        r1.addWidget(QLabel("Width"))
        ws = QDoubleSpinBox()
        ws.setRange(1, 30); ws.setDecimals(0); ws.setValue(item.pen_width)
        ws.valueChanged.connect(lambda v: self._update("Arrow Width", width=float(v)))
        r1.addWidget(ws)
        r1.addWidget(QLabel("Line"))
        ls = QComboBox()
        for k in LINE_STYLES:
            ls.addItem(k.title(), k)
        ls.setCurrentIndex(max(0, ls.findData(item.line_style)))
        ls.currentIndexChanged.connect(lambda _i, c=ls: self._update("Line Style", line_style=c.currentData()))
        r1.addWidget(ls)
        sh = QCheckBox("Shadow")
        sh.setChecked(item.shadow)
        sh.toggled.connect(lambda v: self._update("Shadow", shadow=bool(v)))
        r1.addWidget(sh)

        r2 = self._row()
        r2.addWidget(QLabel("Start"))
        sc = QComboBox()
        for k, lab in CAP_LABELS:
            sc.addItem(lab, k)
        sc.setCurrentIndex(max(0, sc.findData(item.start_cap)))
        sc.currentIndexChanged.connect(lambda _i, c=sc: self._update("Start Cap", start_cap=c.currentData()))
        r2.addWidget(sc)
        r2.addWidget(QLabel("End"))
        ec = QComboBox()
        for k, lab in CAP_LABELS:
            ec.addItem(lab, k)
        ec.setCurrentIndex(max(0, ec.findData(item.end_cap)))
        ec.currentIndexChanged.connect(lambda _i, c=ec: self._update("End Cap", end_cap=c.currentData()))
        r2.addWidget(ec)
        curve_btn = QPushButton("Straighten" if item.curved else "Add Curve")
        curve_btn.setCheckable(True)
        curve_btn.setChecked(item.curved)
        def toggle_curve(checked: bool):
            it = self._current_item()
            if it is None or self.scene is None:
                return
            props = {"curved": bool(checked)}
            if checked and isinstance(it, LineItem):
                c1, c2 = it._default_controls()
                props["ctrl1"] = [c1.x(), c1.y()]
                props["ctrl2"] = [c2.x(), c2.y()]
            self.scene.update_items([it], "Curve", **props)
            it.setSelected(True)
            curve_btn.setText("Straighten" if checked else "Add Curve")
        curve_btn.toggled.connect(toggle_curve)
        r2.addWidget(curve_btn)

    # ---- Callout (dedicated with style + text size + text color!) -------
    def _build_callout_controls(self, item: CalloutItem):
        if self.mode == "text":
            self._build_callout_text_controls(item)
            return
        r1 = self._row()
        r1.addWidget(QLabel("Callout"))
        sh_cb = QComboBox()
        for k, lab in CALLOUT_STYLE_LABELS:
            sh_cb.addItem(lab, f"callout:{k}")
        for k, lab in (("rect", "Rectangle"), ("rounded_rect", "Rounded Rect"),
                       ("ellipse", "Ellipse"), ("diamond", "Diamond"), ("triangle", "Triangle")):
            sh_cb.addItem(lab, k)
        sh_cb.setCurrentIndex(max(0, sh_cb.findData(f"callout:{item.callout_style}")))
        def on_callout_shape(_i):
            val = sh_cb.currentData()
            it = self._current_item()
            if it is None or self.scene is None:
                return
            if val.startswith("callout:"):
                style = val.split(":", 1)[1]
                self._update("Callout Style", callout_style=style)
            else:
                self.scene.change_item_shape(it, val)
                updated = self.scene.item_by_uid(self.item_uid)
                if updated is not None:
                    self._build_controls(updated)
                    self.adjustSize()
        sh_cb.currentIndexChanged.connect(on_callout_shape)
        r1.addWidget(sh_cb)
        r1.addWidget(QLabel("Border"))
        sbtn = ColorSwatchButton(item.stroke, "Callout border color")
        sbtn.color_changed.connect(lambda c: self._update("Border", stroke=color_to_str(c)))
        r1.addWidget(sbtn)
        ws = QDoubleSpinBox()
        ws.setRange(0, 24); ws.setDecimals(0); ws.setValue(item.pen_width)
        ws.valueChanged.connect(lambda v: self._update("Width", width=float(v)))
        r1.addWidget(ws)
        r1.addWidget(QLabel("Fill"))
        fbtn = ColorSwatchButton(item.fill, "Callout fill color", allow_transparent=True)
        trans_cb = QCheckBox("Transparent")
        trans_cb.setChecked(item.fill.alpha() == 0)
        def on_fill(c: QColor):
            if c.alpha() > 0:
                self._last_fill[item.uid] = color_to_str(c)
            trans_cb.blockSignals(True); trans_cb.setChecked(c.alpha() == 0); trans_cb.blockSignals(False)
            self._update("Fill", fill=color_to_str(c))
        fbtn.color_changed.connect(on_fill)
        def on_trans(checked: bool):
            if checked:
                it = self._current_item()
                if it is not None and it.fill.alpha() > 0:
                    self._last_fill[item.uid] = color_to_str(it.fill)
                fbtn.set_color(QColor(0, 0, 0, 0))
                self._update("Transparent Fill", fill="#00000000")
            else:
                restored = self._last_fill.get(item.uid, "#FFFFFFFF")
                fbtn.set_color(QColor(restored))
                self._update("Fill", fill=restored)
        trans_cb.toggled.connect(on_trans)
        r1.addWidget(fbtn); r1.addWidget(trans_cb)
        sh = QCheckBox("Shadow")
        sh.setChecked(item.shadow)
        sh.toggled.connect(lambda v: self._update("Shadow", shadow=bool(v)))
        r1.addWidget(sh)

        if self.mode != "text":
            # Shape / Object mode: Size W x H (drag handles on canvas still work)
            r1.addWidget(QLabel("Size"))
            r1.addWidget(QLabel("W"))
            wsb = QSpinBox(); wsb.setRange(20, 5000); wsb.setValue(int(round(item.rect.width())))
            wsb.setToolTip("Callout width (or drag the resize handles)")
            hsb = QSpinBox(); hsb.setRange(20, 5000); hsb.setValue(int(round(item.rect.height())))
            hsb.setToolTip("Callout height (or drag the resize handles)")
            def on_w(v, h=hsb):
                it = self._current_item()
                if it is not None:
                    r = it.rect
                    self._update("Callout Width", rect=[r.x(), r.y(), float(v), r.height()])
            def on_h(v):
                it = self._current_item()
                if it is not None:
                    r = it.rect
                    self._update("Callout Height", rect=[r.x(), r.y(), r.width(), float(v)])
            wsb.valueChanged.connect(on_w)
            hsb.valueChanged.connect(on_h)
            r1.addWidget(wsb)
            r1.addWidget(QLabel("H"))
            r1.addWidget(hsb)
            return

    def _build_callout_text_controls(self, item: CalloutItem):
        # Text Edit mode (double-click): font style, size, color, bold
        r2 = self._row()
        r2.addWidget(QLabel("Font"))
        fc = QFontComboBox()
        fc.setMaximumWidth(135)
        fc.setCurrentText(item.font_family)
        fc.currentTextChanged.connect(lambda v: self._update("Callout Font", font_family=v))
        r2.addWidget(fc)
        r2.addWidget(QLabel("Size"))
        fs = QSpinBox()
        fs.setRange(8, 120); fs.setValue(item.font_size)
        fs.valueChanged.connect(lambda v: self._update("Callout Text Size", font_size=int(v)))
        r2.addWidget(fs)
        r2.addWidget(QLabel("Color"))
        tcbtn = ColorSwatchButton(item.text_color, "Callout text color")
        tcbtn.color_changed.connect(lambda c: self._update("Callout Text Color", text_color=color_to_str(c)))
        r2.addWidget(tcbtn)
        bb = QPushButton("B")
        bb.setCheckable(True); bb.setChecked(item.bold); bb.setFixedWidth(26)
        bb.toggled.connect(lambda v: self._update("Callout Bold", bold=bool(v)))
        r2.addWidget(bb)
        self._add_italic_underline(r2, item, "Callout")

    # ---- Shapes ---------------------------------------------------------
    def _build_shape_controls(self, item: AnnotationItem):
        r1 = self._row()
        r1.addWidget(QLabel("Shape"))
        sh_cb = QComboBox()
        for k, lab in SHAPE_LABELS:
            sh_cb.addItem(lab, k)
        sh_cb.setCurrentIndex(max(0, sh_cb.findData(item.kind)))
        def change_shape(_i):
            val = sh_cb.currentData()
            it = self._current_item()
            if it is None or self.scene is None:
                return
            if val.startswith("callout:"):
                style = val.split(":", 1)[1]
                self.scene.change_item_shape(it, "callout", callout_style=style)
            elif val != it.kind:
                self.scene.change_item_shape(it, val)
            updated = self.scene.item_by_uid(self.item_uid)
            if updated is not None:
                self._build_controls(updated)
                self.adjustSize()
        sh_cb.currentIndexChanged.connect(change_shape)
        r1.addWidget(sh_cb)
        r1.addWidget(QLabel("Stroke"))
        sbtn = ColorSwatchButton(item.stroke, "Stroke color")
        sbtn.color_changed.connect(lambda c: self._update("Stroke", stroke=color_to_str(c)))
        r1.addWidget(sbtn)
        r1.addWidget(QLabel("Width"))
        ws = QDoubleSpinBox()
        ws.setRange(0, 30); ws.setDecimals(0); ws.setValue(item.pen_width)
        ws.valueChanged.connect(lambda v: self._update("Width", width=float(v)))
        r1.addWidget(ws)

        r2 = self._row()
        r2.addWidget(QLabel("Fill"))
        fbtn = ColorSwatchButton(item.fill, "Fill color", allow_transparent=True)
        trans_cb = QCheckBox("Transparent")
        trans_cb.setChecked(item.fill.alpha() == 0)
        def on_fill(c: QColor):
            if c.alpha() > 0:
                self._last_fill[item.uid] = color_to_str(c)
            trans_cb.blockSignals(True); trans_cb.setChecked(c.alpha() == 0); trans_cb.blockSignals(False)
            self._update("Fill", fill=color_to_str(c))
        fbtn.color_changed.connect(on_fill)
        def on_trans(checked: bool):
            if checked:
                it = self._current_item()
                if it is not None and it.fill.alpha() > 0:
                    self._last_fill[item.uid] = color_to_str(it.fill)
                fbtn.set_color(QColor(0, 0, 0, 0))
                self._update("Transparent Fill", fill="#00000000")
            else:
                restored = self._last_fill.get(item.uid, "#FFFFFFFF")
                fbtn.set_color(QColor(restored))
                self._update("Fill", fill=restored)
        trans_cb.toggled.connect(on_trans)
        r2.addWidget(fbtn)
        r2.addWidget(trans_cb)
        r2.addWidget(QLabel("Border Style"))
        bs = QComboBox()
        for k in LINE_STYLES:
            bs.addItem(k.title(), k)
        bs.setCurrentIndex(max(0, bs.findData(getattr(item, "line_style", "solid"))))
        bs.currentIndexChanged.connect(lambda _i, c=bs: self._update("Border Style", line_style=c.currentData()))
        r2.addWidget(bs)
        sh = QCheckBox("Shadow")
        sh.setChecked(item.shadow)
        sh.toggled.connect(lambda v: self._update("Shadow", shadow=bool(v)))
        r2.addWidget(sh)

    # ---- Step badge -----------------------------------------------------
    def _build_step_controls(self, item: StepItem):
        if self.mode == "text":
            # Text Edit mode (double-click): font style, size, color, bold
            r1 = self._row()
            r1.addWidget(QLabel("Font"))
            fc = QFontComboBox()
            fc.setMaximumWidth(150)
            fc.setCurrentText(item.font_family)
            fc.currentTextChanged.connect(lambda v: self._update("Step Font", font_family=v))
            r1.addWidget(fc)
            r1.addWidget(QLabel("Size"))
            fs = QSpinBox()
            fs.setRange(8, 120); fs.setValue(item.font_size)
            fs.setToolTip("Font size")
            fs.valueChanged.connect(lambda v: self._update("Step Font Size", font_size=int(v)))
            r1.addWidget(fs)
            r1.addWidget(QLabel("Color"))
            tcbtn = ColorSwatchButton(item.text_color, "Step font / text color")
            tcbtn.color_changed.connect(lambda c: self._update("Step Text Color", text_color=color_to_str(c)))
            r1.addWidget(tcbtn)
            bb = QPushButton("B")
            bb.setCheckable(True); bb.setChecked(item.bold); bb.setFixedWidth(26)
            bb.setToolTip("Bold")
            bb.toggled.connect(lambda v: self._update("Step Bold", bold=bool(v)))
            r1.addWidget(bb)
            self._add_italic_underline(r1, item, "Step")
            return

        # Shape / Object mode (hover / single-click): no font controls
        r1 = self._row()
        r1.addWidget(QLabel("Shape"))
        sc = QComboBox()
        for k, lab in STEP_SHAPE_LABELS:
            sc.addItem(lab, k)
        sc.setCurrentIndex(max(0, sc.findData(item.step_shape)))
        sc.currentIndexChanged.connect(lambda _i, c=sc: self._update("Step Shape", step_shape=c.currentData()))
        r1.addWidget(sc)
        r1.addWidget(QLabel("Fill"))
        fbtn = ColorSwatchButton(item.fill, "Step fill color")
        fbtn.color_changed.connect(lambda c: self._update("Step Fill", fill=color_to_str(c)))
        r1.addWidget(fbtn)
        r1.addWidget(QLabel("Border"))
        bbtn = ColorSwatchButton(item.stroke, "Border color")
        bbtn.color_changed.connect(lambda c: self._update("Step Border", stroke=color_to_str(c)))
        r1.addWidget(bbtn)
        bw = QDoubleSpinBox()
        bw.setRange(0, 12); bw.setDecimals(0); bw.setValue(item.pen_width)
        bw.setToolTip("Border thickness")
        bw.valueChanged.connect(lambda v: self._update("Border Width", width=float(v)))
        r1.addWidget(bw)
        r1.addWidget(QLabel("Size"))
        sz = QSpinBox()
        sz.setRange(16, 600); sz.setValue(int(round(max(item.rect.width(), item.rect.height()))))
        sz.setToolTip("Step badge size (or drag the resize handles)")
        def on_size(v):
            it = self._current_item()
            if it is not None:
                r = it.rect
                cx, cy = r.center().x(), r.center().y()
                self._update("Step Size", rect=[cx - v / 2.0, cy - v / 2.0, float(v), float(v)])
        sz.valueChanged.connect(on_size)
        r1.addWidget(sz)
        sh = QCheckBox("Shadow")
        sh.setChecked(item.shadow)
        sh.toggled.connect(lambda v: self._update("Shadow", shadow=bool(v)))
        r1.addWidget(sh)

    # ---- Highlighter ----------------------------------------------------
    def _build_highlight_controls(self, item: HighlightItem):
        r1 = self._row()
        r1.addWidget(QLabel("Color"))
        cbtn = ColorSwatchButton(item.fill, "Highlight color")
        cbtn.color_changed.connect(lambda c: self._update("Highlight Color", fill=color_to_str(c)))
        r1.addWidget(cbtn)
        r1.addWidget(QLabel("Opacity"))
        sl = QSlider(Qt.Orientation.Horizontal)
        sl.setRange(10, 100)
        sl.setFixedWidth(100)
        sl.setValue(int(round(item.opacity_value * 100)))
        val_lbl = QLabel(f"{sl.value()}%")
        def on_op(v: int):
            val_lbl.setText(f"{v}%")
            self._update("Highlight Opacity", opacity=v / 100.0)
        sl.valueChanged.connect(on_op)
        r1.addWidget(sl)
        r1.addWidget(val_lbl)

    # ---- Blur -----------------------------------------------------------
    def _build_blur_controls(self, item: BlurItem):
        r1 = self._row()
        r1.addWidget(QLabel("Style"))
        bc = QComboBox()
        for k, lab in BLUR_LABELS:
            bc.addItem(lab, k)
        bc.setCurrentIndex(max(0, bc.findData(item.mode)))
        bc.currentIndexChanged.connect(lambda _i, c=bc: self._update("Blur Style", mode=c.currentData()))
        r1.addWidget(bc)
        r1.addWidget(QLabel("Amount"))
        sl = QSlider(Qt.Orientation.Horizontal)
        sl.setRange(2, 60)
        sl.setFixedWidth(100)
        sl.setValue(int(item.strength))
        val_lbl = QLabel(str(item.strength))
        def on_str(v: int):
            val_lbl.setText(str(v))
            self._update("Blur Amount", strength=int(v))
        sl.valueChanged.connect(on_str)
        r1.addWidget(sl)
        r1.addWidget(val_lbl)

    # ---- Text -----------------------------------------------------------
    def _build_text_controls(self, item: TextItem):
        r1 = self._row()
        r1.addWidget(QLabel("Font:"))
        fc = QFontComboBox()
        fc.setMaximumWidth(140)
        fc.setCurrentText(item.font_family)
        fc.currentTextChanged.connect(lambda v: self._update("Font", font_family=v))
        r1.addWidget(fc)
        r1.addWidget(QLabel("Size:"))
        fs = FontSizeCombo()
        if getattr(item, "auto_fit", False):
            fs.set_auto()
        else:
            fs.set_manual_size(item.font_size)
        def _on_fs(v):
            if v is None:
                self._update("Auto Font Size", auto_fit=True)
            else:
                self._update("Font Size", font_size=int(v), auto_fit=False)
        fs.size_chosen.connect(_on_fs)
        r1.addWidget(fs)
        cbtn = ColorSwatchButton(item.text_color, "Font color")
        cbtn.color_changed.connect(lambda c: self._update("Text Color", text_color=color_to_str(c)))
        r1.addWidget(cbtn)
        for ch, prop, cur in (("B", "bold", item.bold), ("I", "italic", item.italic), ("U", "underline", item.underline)):
            b = QPushButton(ch)
            b.setCheckable(True); b.setChecked(cur); b.setFixedWidth(26)
            b.toggled.connect(lambda v, p=prop: self._update(p.title(), **{p: bool(v)}))
            r1.addWidget(b)

        r2 = self._row()
        ob = QCheckBox("Outline")
        ob.setChecked(item.outline_enabled)
        ob.toggled.connect(lambda v: self._update("Text Outline", outline_enabled=bool(v)))
        r2.addWidget(ob)
        ocbtn = ColorSwatchButton(item.outline_color, "Outline color")
        ocbtn.color_changed.connect(lambda c: self._update("Outline Color", outline_color=color_to_str(c)))
        r2.addWidget(ocbtn)
        ow = QDoubleSpinBox()
        ow.setRange(1, 12); ow.setDecimals(0); ow.setValue(item.outline_width)
        ow.setToolTip("Outline width")
        ow.valueChanged.connect(lambda v: self._update("Outline Width", outline_width=float(v)))
        r2.addWidget(ow)
        sh = QCheckBox("Shadow")
        sh.setChecked(item.shadow)
        sh.toggled.connect(lambda v: self._update("Text Shadow", shadow=bool(v)))
        r2.addWidget(sh)

        r3 = self._row()
        cb = QPushButton("Curved")
        cb.setCheckable(True)
        cb.setChecked(bool(item.curved))
        cb.setObjectName("text_curved_btn")
        cb.setToolTip("Curve the text along a bendable curve (drag the orange handles)")
        cb.toggled.connect(lambda v: self._update("Curved Text", curved=bool(v)))
        r3.addWidget(cb)
        r3.addWidget(QLabel("Taper"))
        tp = QSpinBox()
        tp.setRange(-100, 100)
        tp.setSingleStep(10)
        tp.setSuffix("%")
        tp.setValue(int(item.taper))
        tp.setObjectName("text_taper_spin")
        tp.setToolTip("Character size taper: + shrinks large -> small, - grows small -> large, 0 = uniform")
        tp.valueChanged.connect(lambda v: self._update("Text Taper", taper=int(v)))
        r3.addWidget(tp)

    # ---- Pasted / Inserted Image (v3.4) ---------------------------------
    def _build_image_controls(self, item: ImageItem):
        r = item.rect
        r1 = self._row()
        r1.addWidget(QLabel("W"))
        ws = QSpinBox(); ws.setRange(4, 20000); ws.setValue(int(round(r.width()))); ws.setFixedWidth(70)
        r1.addWidget(ws)
        r1.addWidget(QLabel("H"))
        hs = QSpinBox(); hs.setRange(4, 20000); hs.setValue(int(round(r.height()))); hs.setFixedWidth(70)
        r1.addWidget(hs)
        lock = QToolButton(); lock.setCheckable(True); lock.setChecked(item.lock_aspect)
        lock.setText("Lock Ratio" if item.lock_aspect else "Free Ratio")
        lock.setToolTip("Keep aspect ratio when changing W / H or dragging handles")
        lock.toggled.connect(lambda v: self._update("Lock Ratio", lock_aspect=bool(v)))
        r1.addWidget(lock)

        def size_changed(which: str, v: int):
            it = self._current_item()
            if it is None:
                return
            rr = it.rect
            ratio = rr.width() / max(1e-6, rr.height())
            w, h = rr.width(), rr.height()
            if which == "w":
                w = float(v)
                if it.lock_aspect:
                    h = w / ratio
            else:
                h = float(v)
                if it.lock_aspect:
                    w = h * ratio
            self._update("Resize Image", rect=[rr.x(), rr.y(), max(4.0, w), max(4.0, h)])
        ws.valueChanged.connect(lambda v: size_changed("w", int(v)))
        hs.valueChanged.connect(lambda v: size_changed("h", int(v)))

        r2 = self._row()
        r2.addWidget(QLabel("Color"))
        cb = ColorSwatchButton(item.tint_color or "#FF1E88E5", "Recolor / tint image (alpha preserved)")
        cb.color_changed.connect(lambda c: self._update("Recolor Image", tint_color=color_to_str(c)))
        r2.addWidget(cb)
        reset = QPushButton("Reset")
        reset.setToolTip("Restore the original image colors")
        reset.setEnabled(bool(item.tint_color))
        reset.clicked.connect(lambda: self._update("Reset Image Color", tint_color=None))
        r2.addWidget(reset)
        r2.addWidget(QLabel("Opacity"))
        sl = QSlider(Qt.Orientation.Horizontal)
        sl.setRange(0, 100); sl.setFixedWidth(100)
        sl.setValue(int(round(item.opacity_value * 100)))
        lbl = QLabel(f"{sl.value()}%")
        def on_op(v: int):
            lbl.setText(f"{v}%")
            self._update("Opacity", opacity=v / 100.0)
        sl.valueChanged.connect(on_op)
        r2.addWidget(sl); r2.addWidget(lbl)
        sh = QCheckBox("Shadow")
        sh.setChecked(item.shadow)
        sh.toggled.connect(lambda v: self._update("Shadow", shadow=bool(v)))
        r2.addWidget(sh)
