"""Preferences: general, Print Screen shortcut, annotation defaults and capture profiles."""
from __future__ import annotations

import sys

from .qt import QColor, QKeySequence
from .qt import (QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox,
                             QFileDialog, QFontComboBox, QFormLayout, QHBoxLayout, QKeySequenceEdit,
                             QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton, QSpinBox,
                             QTabWidget, QVBoxLayout, QWidget)

from .config import ACTIONS, DEFAULT_TOOL_HOTKEYS, DELAYS, MODES, CaptureProfile, configure_gnome_print_screen
from .icons import color_icon


class SettingsDialog(QDialog):
    def __init__(self, settings, parent=None, hotkey_status: str = ""):
        super().__init__(parent)
        self.s = settings
        self.setWindowTitle("Squibild Preferences")
        self.resize(580, 470)
        lay = QVBoxLayout(self)
        tabs = QTabWidget()
        lay.addWidget(tabs)

        # General tab
        g = QWidget(); gf = QFormLayout(g)
        row = QHBoxLayout()
        self.folder = QLineEdit(settings.save_folder)
        b = QPushButton("Browse...")
        b.clicked.connect(lambda: self.folder.setText(QFileDialog.getExistingDirectory(self, "Save folder", self.folder.text()) or self.folder.text()))
        row.addWidget(self.folder); row.addWidget(b)
        gf.addRow("Default save folder", row)
        self.fmt = QComboBox(); self.fmt.addItems(["PNG", "JPEG", "WEBP"]); self.fmt.setCurrentText(settings.default_format)
        gf.addRow("Default format", self.fmt)
        self.auto_copy = QCheckBox("Copy every capture to the clipboard"); self.auto_copy.setChecked(settings.auto_copy)
        gf.addRow(self.auto_copy)
        self.auto_open = QCheckBox("Open new captures in the editor"); self.auto_open.setChecked(settings.auto_open_editor)
        gf.addRow(self.auto_open)
        self.check_updates = QCheckBox("Check for updates automatically")
        self.check_updates.setChecked(bool(getattr(settings, "check_updates", True)))
        gf.addRow(self.check_updates)
        self.backend = QComboBox()
        backends = ["auto", "windows", "qt"] if sys.platform == "win32" else ["auto", "portal", "gnome-screenshot", "grim", "spectacle", "qt"]
        self.backend.addItems(backends)
        self.backend.setCurrentText(settings.backend)
        gf.addRow("Capture backend", self.backend)

        sc_row = QHBoxLayout()
        self.shortcut_edit = QKeySequenceEdit(QKeySequence(settings.capture_shortcut or "Print"))
        reset_pr = QPushButton("Print Screen")
        reset_pr.clicked.connect(lambda: self.shortcut_edit.setKeySequence(QKeySequence("Print")))
        sc_row.addWidget(self.shortcut_edit)
        sc_row.addWidget(reset_pr)
        if sys.platform != "win32":
            gnome_btn = QPushButton("Bind in GNOME (Wayland)")
            gnome_btn.clicked.connect(self._bind_gnome)
            sc_row.addWidget(gnome_btn)
        gf.addRow("Capture shortcut", sc_row)
        if sys.platform == "win32":
            tip_text = hotkey_status or "Global Windows hotkey active while Squibild is running (falls back to Ctrl+Shift+Print if Windows Snipping Tool claims Print Screen)."
            self.win_hotkey_label = QLabel(tip_text)
            self.win_hotkey_label.setWordWrap(True)
            gf.addRow("", self.win_hotkey_label)
        esr_row = QHBoxLayout()
        self.realesrgan_edit = QLineEdit(getattr(settings, "realesrgan_path", ""))
        self.realesrgan_edit.setPlaceholderText("Optional: path to realesrgan-ncnn-vulkan")
        esr_browse = QPushButton("Browse...")
        esr_browse.clicked.connect(lambda: self.realesrgan_edit.setText(
            QFileDialog.getOpenFileName(self, "Select realesrgan-ncnn-vulkan", self.realesrgan_edit.text())[0]
            or self.realesrgan_edit.text()))
        esr_row.addWidget(self.realesrgan_edit); esr_row.addWidget(esr_browse)
        gf.addRow("AI Enhance binary", esr_row)
        tabs.addTab(g, "General")

        # Annotations tab
        a = QWidget(); af = QFormLayout(a)
        self.colors = {}
        for key, label in (("stroke", "Stroke color"), ("fill", "Shape fill"), ("text_color", "Callout text"),
                           ("highlight", "Highlighter"), ("canvas_bg", "Canvas expansion fill")):
            btn = QPushButton(getattr(settings, key))
            btn.setIcon(color_icon(QColor(getattr(settings, key))))
            btn.clicked.connect(lambda _c=False, k=key, bt=btn: self._pick(k, bt))
            self.colors[key] = getattr(settings, key)
            af.addRow(label, btn)
        self.width = QSpinBox(); self.width.setRange(1, 40); self.width.setValue(int(settings.width))
        af.addRow("Line width", self.width)
        self.font = QFontComboBox(); self.font.setCurrentText(settings.font_family)
        af.addRow("Font", self.font)
        self.font_size = QSpinBox(); self.font_size.setRange(6, 200); self.font_size.setValue(settings.font_size)
        af.addRow("Font size", self.font_size)
        tabs.addTab(a, "Annotations")

        # Capture Profiles tab
        p = QWidget(); pl = QHBoxLayout(p)
        self.profiles = [CaptureProfile(**vars(x)) for x in settings.profiles]
        self.plist = QListWidget()
        pl.addWidget(self.plist, 1)
        pf_w = QWidget(); pf = QFormLayout(pf_w)
        self.p_name = QLineEdit(); self.p_mode = QComboBox(); self.p_mode.addItems(MODES)
        self.p_delay = QComboBox(); self.p_delay.addItems([f"{d}" for d in DELAYS])
        self.p_action = QComboBox(); self.p_action.addItems(ACTIONS)
        self.p_copy = QCheckBox("Also copy to clipboard")
        for lab, w in (("Name", self.p_name), ("Mode", self.p_mode), ("Delay (s)", self.p_delay), ("Then", self.p_action)):
            pf.addRow(lab, w)
        pf.addRow(self.p_copy)
        br = QHBoxLayout()
        add = QPushButton("Add"); rem = QPushButton("Remove")
        add.clicked.connect(self._add); rem.clicked.connect(self._remove)
        br.addWidget(add); br.addWidget(rem)
        pf.addRow(br)
        pl.addWidget(pf_w, 1)
        tabs.addTab(p, "Capture Profiles")

        # Hotkeys tab (#11: single-key reassignable tool hotkeys)
        hk_tab = QWidget(); hk_v = QVBoxLayout(hk_tab)
        hk_info = QLabel("Single-key tool shortcuts (active when the window is focused and not typing in a text box; no 3-key combos):")
        hk_info.setWordWrap(True)
        hk_v.addWidget(hk_info)
        from .qt import QGridLayout
        hk_grid = QGridLayout()
        self.hotkey_edits: dict[str, QLineEdit] = {}
        cur_hks = dict(DEFAULT_TOOL_HOTKEYS)
        cur_hks.update(getattr(settings, "tool_hotkeys", {}) or {})
        tool_names = [
            ("select", "Select"), ("draw", "Draw"), ("arrow", "Arrow"), ("line", "Line"),
            ("rect", "Shape / Rect"), ("ellipse", "Ellipse"), ("callout", "Callout"), ("text", "Text"),
            ("highlight", "Highlight"), ("blur", "Blur"), ("step", "Step"), ("insert", "Insert"),
            ("erase", "Erase"), ("fill", "Fill"), ("cutout", "Cut Out"), ("crop", "Crop"),
            ("effects", "Effects"),
        ]
        for idx, (tkey, tlabel) in enumerate(tool_names):
            r, c = divmod(idx, 2)
            ed_hk = QLineEdit(cur_hks.get(tkey, DEFAULT_TOOL_HOTKEYS[tkey]))
            ed_hk.setMaxLength(1)
            ed_hk.setFixedWidth(40)
            ed_hk.textChanged.connect(lambda txt, e=ed_hk: e.setText(txt.upper()) if txt != txt.upper() else None)
            self.hotkey_edits[tkey] = ed_hk
            hk_grid.addWidget(QLabel(tlabel), r, c * 2)
            hk_grid.addWidget(ed_hk, r, c * 2 + 1)
        hk_v.addLayout(hk_grid)
        reset_hk = QPushButton("Reset Hotkeys to Defaults")
        reset_hk.clicked.connect(lambda: [self.hotkey_edits[k].setText(v) for k, v in DEFAULT_TOOL_HOTKEYS.items()])
        hk_v.addWidget(reset_hk)
        hk_v.addStretch(1)
        tabs.addTab(hk_tab, "Hotkeys")
        self.plist.currentRowChanged.connect(self._load_profile)
        self.p_name.textEdited.connect(self._store_profile)
        for w in (self.p_mode, self.p_delay, self.p_action):
            w.currentIndexChanged.connect(self._store_profile)
        self.p_copy.toggled.connect(self._store_profile)
        self._fill_list()
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(self._accept); bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def _bind_gnome(self):
        binding = self.shortcut_edit.keySequence().toString() or "Print"
        ok, msg = configure_gnome_print_screen(binding=binding)
        if ok:
            QMessageBox.information(self, "GNOME Shortcut", msg)
        else:
            QMessageBox.warning(self, "GNOME Shortcut", msg)

    def _pick(self, key, btn):
        c = QColorDialog.getColor(QColor(self.colors[key]), self, key, QColorDialog.ColorDialogOption.ShowAlphaChannel)
        if c.isValid():
            self.colors[key] = c.name(QColor.NameFormat.HexArgb)
            btn.setText(self.colors[key]); btn.setIcon(color_icon(c))

    def _fill_list(self):
        self.plist.blockSignals(True)
        self.plist.clear()
        self.plist.addItems([p.name for p in self.profiles])
        self.plist.blockSignals(False)
        if self.profiles:
            self.plist.setCurrentRow(0)
            self._load_profile(0)

    def _load_profile(self, i):
        if not (0 <= i < len(self.profiles)):
            return
        pr = self.profiles[i]
        self._loading = True
        self.p_name.setText(pr.name); self.p_mode.setCurrentText(pr.mode)
        self.p_delay.setCurrentText(str(pr.delay)); self.p_action.setCurrentText(pr.action)
        self.p_copy.setChecked(pr.copy_to_clipboard)
        self._loading = False

    def _store_profile(self, *_):
        i = self.plist.currentRow()
        if getattr(self, "_loading", False) or not (0 <= i < len(self.profiles)):
            return
        pr = self.profiles[i]
        pr.name = self.p_name.text(); pr.mode = self.p_mode.currentText()
        pr.delay = int(self.p_delay.currentText()); pr.action = self.p_action.currentText()
        pr.copy_to_clipboard = self.p_copy.isChecked()
        self.plist.item(i).setText(pr.name)

    def _add(self):
        self.profiles.append(CaptureProfile("New profile"))
        self._fill_list()
        self.plist.setCurrentRow(len(self.profiles) - 1)

    def _remove(self):
        i = self.plist.currentRow()
        if 0 <= i < len(self.profiles) and len(self.profiles) > 1:
            self.profiles.pop(i)
            self._fill_list()

    def _accept(self):
        s = self.s
        s.save_folder = self.folder.text(); s.default_format = self.fmt.currentText()
        s.auto_copy = self.auto_copy.isChecked(); s.auto_open_editor = self.auto_open.isChecked()
        s.backend = self.backend.currentText()
        s.capture_shortcut = self.shortcut_edit.keySequence().toString() or "Print"
        for k, v in self.colors.items():
            setattr(s, k, v)
        s.width = float(self.width.value()); s.font_family = self.font.currentText(); s.font_size = self.font_size.value()
        s.profiles = self.profiles
        s.active_profile = min(s.active_profile, len(self.profiles) - 1)
        s.realesrgan_path = self.realesrgan_edit.text().strip()
        s.check_updates = self.check_updates.isChecked()
        s.tool_hotkeys = {
            k: (e.text().strip().upper()[:1] or DEFAULT_TOOL_HOTKEYS[k])
            for k, e in self.hotkey_edits.items()
        }
        s.save()
        self.accept()
