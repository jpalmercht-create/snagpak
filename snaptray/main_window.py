"""Main window: capture bar, default-open Library sidebar, Editor / Library switcher."""
from __future__ import annotations

from PyQt6.QtCore import QSize, Qt, QTimer
from PyQt6.QtGui import QAction, QActionGroup, QImage, QKeySequence
from PyQt6.QtWidgets import (QApplication, QComboBox, QFileDialog, QInputDialog, QLabel,
                             QMainWindow, QMenu, QMessageBox, QSizePolicy, QSplitter,
                             QStackedWidget, QStatusBar, QSystemTrayIcon, QToolBar, QWidget)

from . import APP_NAME, __version__
from .canvas import copy_image_to_clipboard
from .capture import CaptureCancelled, CaptureEngine, CaptureError, grab_fullscreen_silent, session_info
from .region_overlay import RegionCaptureOverlay
from .config import Settings
from .editor import EditorWidget
from .icons import icon
from .library import Library
from .library_view import LibrarySidebarPanel, LibraryView
from .settings_dialog import SettingsDialog

STYLE = """
QMainWindow, QWidget { font-size: 10pt; }
QToolBar#CaptureBar { background: #1f3b57; border: 0; padding: 4px 6px; spacing: 4px; }
QToolBar#CaptureBar QToolButton { color: white; padding: 4px 8px; border-radius: 4px; }
QToolBar#CaptureBar QToolButton:hover { background: #2d5277; }
QToolBar#CaptureBar QToolButton:checked { background: #f5f7fa; color: #1f3b57; font-weight: bold; }
QToolBar#CaptureBar QLabel { color: #dbe6f1; padding: 0 4px; }
QToolBar#CaptureBar QComboBox { min-width: 70px; }
QToolBar#Ribbon { background: #f5f7fa; border-bottom: 1px solid #d0d7de; padding: 2px 6px; spacing: 2px; }
QToolBar#Ribbon QToolButton { min-width: 48px; padding: 3px 4px; border-radius: 4px; }
QToolBar#Ribbon QToolButton:checked { background: #d2e3fc; border: 1px solid #8ab4f8; }
QToolBar#PropsBar { background: #eef1f5; border-bottom: 1px solid #d0d7de; padding: 2px 6px; spacing: 3px; }
QToolBar#ContextBar { background: #f7f9fb; border-bottom: 1px solid #d0d7de; padding: 2px 6px; spacing: 4px; }
QToolBar#ContextBar QToolButton:checked { background: #d2e3fc; border: 1px solid #8ab4f8; border-radius: 3px; }
QListWidget#CaptureTray { background: #2b2f33; color: #e8eaed; border: 0; border-top: 1px solid #444; }
QListWidget#CaptureTray::item:selected { background: #1a73e8; color: white; border-radius: 4px; }
QListWidget#LibraryGrid { background: #fafbfc; border: 1px solid #d0d7de; }
QListWidget#LibraryGrid::item:selected { background: #d2e3fc; color: #202124; border-radius: 6px; }
QTreeWidget#LibrarySidebar { background: #f5f7fa; border: 1px solid #d0d7de; }
QLabel#LibraryHeading { font-size: 12pt; }
QLabel#SidebarTitle { font-size: 10.5pt; color: #1f3b57; padding: 2px 2px; }
QLabel#InspectorPreview { background: #2b2f33; border-radius: 6px; color: #bbb; }
"""


class MainWindow(QMainWindow):
    def __init__(self, library: Library | None = None, settings: Settings | None = None,
                 engine: CaptureEngine | None = None):
        super().__init__()
        self.settings = settings or Settings.load()
        self.library = library or Library()
        self.engine = engine or CaptureEngine(self.settings.backend)
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.resize(1460, 920)
        self.setStyleSheet(STYLE)

        # v3.1: workspace (Editor / Library) on the left, default-open Library sidebar on the RIGHT
        self.splitter = QSplitter()
        self.sidebar_panel = LibrarySidebarPanel(self.library)
        self.stack = QStackedWidget()
        self.editor = EditorWidget(self.library, self.settings)
        self.library_view = LibraryView(self.library, sidebar_panel=self.sidebar_panel)
        self.stack.addWidget(self.editor)
        self.stack.addWidget(self.library_view)
        self.splitter.addWidget(self.stack)
        self.splitter.addWidget(self.sidebar_panel)
        self.splitter.setSizes([1230, 230])
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        self.setCentralWidget(self.splitter)
        self.setStatusBar(QStatusBar())
        self._build_capture_bar()

        self.sidebar_panel.filter_selected.connect(self._on_sidebar_filter)
        self.sidebar_panel.changed.connect(self._library_changed)
        self.sidebar_panel.status.connect(lambda m: self.statusBar().showMessage(m, 4000))
        self.editor.status.connect(lambda m: self.statusBar().showMessage(m, 4000))
        self.editor.document_saved.connect(lambda _c: self.library_view.refresh())
        self.library_view.status.connect(lambda m: self.statusBar().showMessage(m, 4000))
        self.library_view.open_requested.connect(self.open_in_editor)
        self.library_view.changed.connect(self._library_changed)
        self.editor.tray.action_requested.connect(self._tray_action)
        self.editor.refresh_tray()
        recent = self.library.recent(1)
        if recent:
            self.editor.open_capture(recent[0]["id"])
        self._region_overlay: RegionCaptureOverlay | None = None
        self._tray_icon()
        self.show_editor()

    # ---------------------------------------------------------------- UI
    def _build_capture_bar(self):
        tb = QToolBar("Capture")
        tb.setObjectName("CaptureBar")
        tb.setMovable(False)
        tb.setIconSize(QSize(20, 20))
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)
        self.capture_bar = tb
        brand = QLabel("<b style='color:white;font-size:12pt'>SnapTray</b>")
        tb.addWidget(brand)
        tb.addSeparator()

        pr_sc = self.settings.capture_shortcut or "Print"
        self.act_region = tb.addAction(icon("region"), "Region", lambda: self.capture("region"))
        self.act_region.setShortcut(QKeySequence(pr_sc))
        self.act_region.setToolTip(f"Capture region ({pr_sc})")
        for mode, label, sc in (("window", "Window", "Ctrl+Shift+W"),
                                ("fullscreen", "Full Screen", "Ctrl+Shift+F")):
            a = tb.addAction(icon(mode), label, lambda m=mode: self.capture(m))
            a.setShortcut(QKeySequence(sc))
            a.setToolTip(f"Capture {label.lower()} ({sc})")
        tb.addAction(icon("open"), "Open Image", self.open_image_file)
        tb.addWidget(QLabel(" Delay"))
        self.delay_combo = QComboBox()
        for d in (0, 3, 5, 10):
            self.delay_combo.addItem(f"{d}s", d)
        tb.addWidget(self.delay_combo)
        tb.addWidget(QLabel(" Profile"))
        self.profile_combo = QComboBox()
        self.profile_combo.setMinimumWidth(185)
        self._fill_profiles()
        tb.addWidget(self.profile_combo)
        tb.addAction(icon("region"), "Capture", self.capture_with_profile).setToolTip("Capture using the selected profile")

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)

        grp = QActionGroup(self)
        self.act_editor = tb.addAction(icon("editor"), "Editor", self.show_editor)
        self.act_library = tb.addAction(icon("library"), "Library", self.show_library)
        for a in (self.act_editor, self.act_library):
            a.setCheckable(True)
            grp.addAction(a)
        tb.addAction("Settings", self.open_settings).setToolTip("Preferences: Print Screen shortcut, profiles, defaults")

    def _fill_profiles(self):
        self.profile_combo.clear()
        for p in self.settings.profiles:
            self.profile_combo.addItem(p.name)
        self.profile_combo.setCurrentIndex(max(0, min(self.settings.active_profile, len(self.settings.profiles) - 1)))

    def _tray_icon(self):
        self.tray_icon = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            t = QSystemTrayIcon(icon("region"), self)
            m = QMenu()
            m.addAction("Capture Region (Print Screen)", lambda: self.capture("region"))
            m.addAction("Capture Window", lambda: self.capture("window"))
            m.addAction("Capture Full Screen", lambda: self.capture("fullscreen"))
            m.addSeparator()
            m.addAction("Show SnapTray", self.showNormal)
            m.addAction("Quit", QApplication.quit)
            t.setContextMenu(m)
            t.show()
            self.tray_icon = t

    def _on_sidebar_filter(self, key):
        """Clicking a Date/Folder/Tag in the sidebar shows all matching images."""
        self.library_view.set_filter(key)
        rows = self.library_view.query_rows()
        self.editor.refresh_tray(rows)
        self.show_library()

    def _tray_action(self, action: str, cid: int):
        lib = self.library
        if action == "rename":
            t, ok = QInputDialog.getText(self, "Rename", "Title:", text=lib.get(cid)["title"])
            if ok and t.strip():
                lib.rename(cid, t.strip())
        elif action == "tag":
            t, ok = QInputDialog.getText(self, "Add Tag", "Tag(s), comma separated:")
            if ok:
                lib.add_tags([cid], t.split(","))
        elif action == "folder":
            folders = lib.folders()
            names = ["(Unfiled)"] + [f["rel_path"] for f in folders] + ["New folder..."]
            n, ok = QInputDialog.getItem(self, "Move to Folder", "Folder:", names, 0, False)
            if not ok:
                return
            if n == "New folder...":
                n, ok = QInputDialog.getText(self, "New Folder", "Name:")
                if not (ok and n.strip()):
                    return
                fid = lib.create_folder(n)
            else:
                fid = None if n == "(Unfiled)" else next((f["id"] for f in folders if f["rel_path"] == n), None)
            lib.set_folder([cid], fid)
        elif action == "copy":
            if cid == self.editor.current_id:
                self.editor.copy_to_clipboard()
            else:
                copy_image_to_clipboard(lib.load_image(cid))
        elif action == "export":
            if cid != self.editor.current_id:
                self.editor.open_capture(cid)
            self.editor.export_dialog()
        elif action == "delete":
            self.editor.close_capture(cid)
            lib.delete([cid])
            rest = lib.recent(1)
            if rest and self.editor.current_id is None:
                self.editor.open_capture(rest[0]["id"])
        self.library_view.refresh()
        self.editor.refresh_tray()

    def show_editor(self):
        self.stack.setCurrentWidget(self.editor)
        self.act_editor.setChecked(True)

    def show_library(self):
        self.editor.save_current()
        self.library_view.refresh()
        self.stack.setCurrentWidget(self.library_view)
        self.act_library.setChecked(True)

    def open_in_editor(self, cid: int):
        self.editor.open_capture(cid)
        self.show_editor()

    def _library_changed(self):
        for cid in list(self.editor.scenes):
            if not self.library.exists(cid):
                self.editor.close_capture(cid)
        self.library_view.refresh()
        self.editor.refresh_tray()

    def open_settings(self):
        if SettingsDialog(self.settings, self).exec():
            self.engine.preferred = self.settings.backend
            self.act_region.setShortcut(QKeySequence(self.settings.capture_shortcut or "Print"))
            self._fill_profiles()

    # ---------------------------------------------------------------- capture
    def capture_with_profile(self):
        i = self.profile_combo.currentIndex()
        if 0 <= i < len(self.settings.profiles):
            p = self.settings.profiles[i]
            self.settings.active_profile = i
            if p.mode == "open":
                return self.open_image_file()
            self.capture(p.mode, p.delay, p.action, p.copy_to_clipboard)

    def capture(self, mode: str, delay: int | None = None, action: str | None = None, copy: bool = False):
        delay = self.delay_combo.currentData() if delay is None else delay
        # Remember how the window looked before the capture so a cancel (Esc) can
        # leave it exactly as it was, without stealing focus.
        self._pre_capture_state = {
            "visible": self.isVisible(),
            "minimized": self.isMinimized(),
            "active": self.isActiveWindow(),
        }
        self.hide()
        QTimer.singleShot(int(delay) * 1000 + 350, lambda: self._do_capture(mode, action, copy))

    def _restore_after_cancel(self):
        """Cancel (Esc / right-click): put the window back without changing focus."""
        st = getattr(self, "_pre_capture_state", None) or {"visible": True, "minimized": False, "active": True}
        self._pre_capture_state = None
        if not st["visible"]:
            # Window was hidden (fresh --capture launch, or closed to background): stay hidden.
            self.hide()
            if getattr(self, "quit_when_capture_cancelled_hidden", False) and not self.isVisible():
                app = QApplication.instance()
                if app is not None:
                    QTimer.singleShot(0, app.quit)
            return
        if st["minimized"]:
            self.showMinimized()
            return
        # Was visible: show it again but do not raise or activate it, so the user's
        # current window keeps focus.
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.show()
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)

    def _do_capture(self, mode, action, copy):
        # Works whether the window was visible or already hidden (e.g. launched with --capture).
        if self.isVisible():
            self.hide()
        if mode == "region":
            full, backend = grab_fullscreen_silent(self.engine)
            if full is not None and not full.isNull():
                self._show_region_overlay(full, action, copy, backend)
                return
        img = None
        try:
            # Fallback only: interactive portal (GNOME's own UI) when no silent grab worked.
            img = self.engine.capture(mode)
        except CaptureCancelled:
            self.statusBar().showMessage("Capture cancelled", 3000)
            self._restore_after_cancel()
            return
        except CaptureError as e:
            QMessageBox.warning(self, "Capture failed", str(e))
        self.show()
        self.raise_()
        self.activateWindow()
        if img is not None and not img.isNull():
            self.add_capture(img, source=mode, action=action, copy=copy)

    def _show_region_overlay(self, full: QImage, action, copy, backend=None):
        ov = RegionCaptureOverlay(full)
        self._region_overlay = ov  # keep a reference while it is shown
        self._region_backend = backend

        def done(img: QImage):
            self._region_overlay = None
            if not img.isNull():
                self.add_capture(img, source="region", action=action, copy=copy)
            self.showNormal()
            self.raise_()
            self.activateWindow()

        def cancel():
            self._region_overlay = None
            self.statusBar().showMessage("Capture cancelled", 3000)
            self._restore_after_cancel()

        ov.region_selected.connect(done)
        ov.cancelled.connect(cancel)
        if session_info().get("wayland"):
            # Wayland compositors map the overlay reliably when shown fullscreen.
            ov.showFullScreen()
        else:
            ov.show()
        ov.raise_()
        ov.activateWindow()
        ov.setFocus()

    def add_capture(self, img: QImage, title=None, source="", action=None, copy=False) -> int:
        cid = self.library.add_capture(img, title=title, source=source)
        action = action or ("editor" if self.settings.auto_open_editor else "library")
        if copy or self.settings.auto_copy or action == "clipboard":
            copy_image_to_clipboard(img)
            self.statusBar().showMessage("Capture copied to clipboard", 3000)
        self.library_view.refresh()
        self.editor.refresh_tray()
        if action == "library":
            self.show_library()
        elif action == "editor":
            self.open_in_editor(cid)
        return cid

    def open_image_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open Image", "", "Images (*.png *.jpg *.jpeg *.webp *.bmp *.gif)")
        if path:
            img = QImage(path)
            if img.isNull():
                QMessageBox.warning(self, "Open", "Could not read that image.")
                return
            from pathlib import Path
            self.add_capture(img, title=Path(path).stem, source="file", action="editor")

    def closeEvent(self, e):
        self.editor.shutdown()
        self.settings.save()
        super().closeEvent(e)
