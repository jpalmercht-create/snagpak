"""Library sidebar (Dates / Folders / Tags) + searchable thumbnail grid + inspector."""
from __future__ import annotations

import calendar
import json

from .qt import qt_exec, event_point, QMimeData, QSize, Qt, pyqtSignal
from .qt import QIcon, QPixmap
from .qt import (QAbstractItemView, QComboBox, QFileDialog, QFormLayout, QHBoxLayout,
                             QInputDialog, QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem,
                             QMenu, QMessageBox, QPushButton, QSplitter, QTreeWidget, QTreeWidgetItem,
                             QVBoxLayout, QWidget)

from .icons import app_logo_pixmap, icon

BRAND_LOGO_SIZE = 44   # logical px, 5.0.6 sidebar brand header

MIME = "application/x-snagpak-capture-ids"
ROLE = Qt.ItemDataRole.UserRole


class CaptureGrid(QListWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setIconSize(QSize(200, 130))
        self.setGridSize(QSize(224, 178))
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.setWordWrap(True)
        self.setSpacing(6)
        self.setObjectName("LibraryGrid")

    def mimeData(self, items):
        md = QMimeData()
        md.setData(MIME, json.dumps([i.data(ROLE) for i in items]).encode())
        return md

    def mimeTypes(self):
        return [MIME]


class Sidebar(QTreeWidget):
    dropped = pyqtSignal(list, object)   # capture ids, folder id (None = unfiled)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DropOnly)
        self.setIndentation(14)
        self.setObjectName("LibrarySidebar")

    def dragEnterEvent(self, e):
        e.acceptProposedAction() if e.mimeData().hasFormat(MIME) else e.ignore()

    def dragMoveEvent(self, e):
        it = self.itemAt(event_point(e))
        d = it.data(0, ROLE) if it else None
        if d and d[0] == "folder":
            e.acceptProposedAction()
        else:
            e.ignore()

    def dropEvent(self, e):
        it = self.itemAt(event_point(e))
        d = it.data(0, ROLE) if it else None
        if d and d[0] == "folder" and e.mimeData().hasFormat(MIME):
            ids = json.loads(bytes(e.mimeData().data(MIME)).decode())
            self.dropped.emit(ids, None if d[1] == "unfiled" else d[1])
            e.acceptProposedAction()


class LibrarySidebarPanel(QWidget):
    """Persistent left Library sidebar with Dates, Folders (nested) and Tags."""

    filter_selected = pyqtSignal(object)   # ("date"|"folder"|"tag", value)
    changed = pyqtSignal()
    status = pyqtSignal(str)
    editor_requested = pyqtSignal()   # 5.0.6: "Back to Editor" button at the top of the sidebar

    def __init__(self, library, parent=None):
        super().__init__(parent)
        self.library = library
        self.current_filter = ("date", "all")
        self.setMinimumWidth(210)
        self.setMaximumWidth(340)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 4, 6)
        lay.setSpacing(6)

        # 5.0.6: compact brand header (squirrel logo + wordmark) at the very top of the sidebar
        brand = QWidget()
        brand.setObjectName("SidebarBrand")
        bl = QHBoxLayout(brand)
        bl.setContentsMargins(4, 0, 2, 0)
        bl.setSpacing(8)
        self.brand_logo = QLabel()
        self.brand_logo.setObjectName("SidebarBrandLogo")
        dpr = float(self.devicePixelRatioF() or 1.0)
        pm = app_logo_pixmap(int(round(BRAND_LOGO_SIZE * dpr)))
        pm.setDevicePixelRatio(dpr)
        self.brand_logo.setPixmap(pm)
        self.brand_logo.setFixedSize(BRAND_LOGO_SIZE, BRAND_LOGO_SIZE)
        self.brand_logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.brand_name = QLabel("Squibild")
        self.brand_name.setObjectName("SidebarBrandName")
        bl.addWidget(self.brand_logo)
        bl.addWidget(self.brand_name)
        bl.addStretch(1)
        self.brand_header = brand
        lay.addWidget(brand)

        # 5.0.6: prominent, always-visible way back to the Editor (also in View > Editor)
        self.back_to_editor_btn = QPushButton(icon("editor"), "Back to Editor")
        self.back_to_editor_btn.setObjectName("BackToEditorButton")
        self.back_to_editor_btn.setToolTip("Switch back to the Editor")
        self.back_to_editor_btn.setMinimumHeight(34)
        self.back_to_editor_btn.setStyleSheet(
            "QPushButton#BackToEditorButton { background: #0f8b8d; color: white; font-weight: 600;"
            " border: 1px solid #0b6e70; border-radius: 6px; padding: 6px 10px; text-align: center; }"
            "QPushButton#BackToEditorButton:hover { background: #12a3a5; }"
            "QPushButton#BackToEditorButton:pressed { background: #0b6e70; }")
        self.back_to_editor_btn.clicked.connect(self.editor_requested.emit)
        lay.addWidget(self.back_to_editor_btn)

        hdr = QLabel("<b>Library</b>")
        hdr.setObjectName("SidebarTitle")
        lay.addWidget(hdr)

        self.tree = Sidebar()
        self.tree.itemClicked.connect(self._on_item_clicked)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.tree.dropped.connect(self._on_drop)
        lay.addWidget(self.tree, 1)

        row = QHBoxLayout()
        row.setSpacing(4)
        for text, fn in (("New Folder", self.new_folder), ("New Tag", self.new_tag)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        self.refresh()

    def refresh(self, active_filter=None):
        if active_filter is not None:
            self.current_filter = active_filter
        lib = self.library
        cur = self.current_filter
        self.tree.blockSignals(True)
        self.tree.clear()
        counts = lib.date_counts()
        dates = QTreeWidgetItem(["Dates"])
        dates.setIcon(0, icon("calendar"))
        dates.setFlags(Qt.ItemFlag.ItemIsEnabled)
        self.tree.addTopLevelItem(dates)
        sel = None

        def add(parent, text, key, ico=None):
            nonlocal sel
            it = QTreeWidgetItem(parent, [text])
            it.setData(0, ROLE, key)
            if ico:
                it.setIcon(0, icon(ico))
            if key == cur:
                sel = it
            return it

        add(dates, f"All Captures ({counts['all']})", ("date", "all"))
        add(dates, f"Today ({counts['today']})", ("date", "today"))
        add(dates, f"Last 7 Days ({counts['last7']})", ("date", "last7"))
        for y, info in counts["years"].items():
            yi = add(dates, f"{y} ({info['count']})", ("date", (y,)))
            for m, n in info["months"].items():
                add(yi, f"{calendar.month_name[m]} ({n})", ("date", (y, m)))

        folders = QTreeWidgetItem(["Folders"])
        folders.setIcon(0, icon("folder"))
        folders.setFlags(Qt.ItemFlag.ItemIsEnabled)
        self.tree.addTopLevelItem(folders)
        add(folders, f"Unfiled ({lib.unfiled_count()})", ("folder", "unfiled"), "folder")

        folder_items: dict[int, QTreeWidgetItem] = {}
        all_folders = lib.folders()
        # Top-level folders first, then nested subfolders
        pending = list(all_folders)
        for _ in range(10):
            if not pending:
                break
            nxt = []
            for fo in pending:
                pid = fo.get("parent_id")
                if pid is None:
                    folder_items[fo["id"]] = add(folders, f"{fo['name']} ({fo['count']})", ("folder", fo["id"]), "folder")
                elif pid in folder_items:
                    folder_items[fo["id"]] = add(folder_items[pid], f"{fo['name']} ({fo['count']})", ("folder", fo["id"]), "folder")
                else:
                    nxt.append(fo)
            pending = nxt

        tags = QTreeWidgetItem(["Tags"])
        tags.setIcon(0, icon("tag"))
        tags.setFlags(Qt.ItemFlag.ItemIsEnabled)
        self.tree.addTopLevelItem(tags)
        for t in lib.tags():
            add(tags, f"{t['name']} ({t['count']})", ("tag", t["name"]), "tag")

        self.tree.expandAll()
        if sel:
            self.tree.setCurrentItem(sel)
        self.tree.blockSignals(False)

    def _on_item_clicked(self, item, _col):
        if item is None:
            return
        key = item.data(0, ROLE)
        if key:
            self.current_filter = tuple(key) if not isinstance(key, tuple) else key
            self.filter_selected.emit(self.current_filter)

    def _on_drop(self, ids, folder_id):
        self.library.set_folder(ids, folder_id)
        self.status.emit(f"Moved {len(ids)} capture(s)")
        self.refresh()
        self.changed.emit()

    def new_folder(self, parent_id: int | None = None):
        name, ok = QInputDialog.getText(self, "New Folder", "Folder name:")
        if ok and name.strip():
            self.library.create_folder(name, parent_id=parent_id)
            self.refresh()
            self.changed.emit()

    def new_tag(self):
        name, ok = QInputDialog.getText(self, "New Tag", "Tag name:")
        if ok and name.strip():
            self.library.create_tag(name)
            self.refresh()
            self.changed.emit()

    def _menu(self, pos):
        it = self.tree.itemAt(pos)
        key = it.data(0, ROLE) if it else None
        m = QMenu(self)
        m.addAction("New Folder...", lambda: self.new_folder(None))
        m.addAction("New Tag...", self.new_tag)
        if key and key[0] == "folder" and key[1] != "unfiled":
            fid = key[1]
            m.addAction("New Subfolder...", lambda: self.new_folder(fid))
            def ren():
                n, ok = QInputDialog.getText(self, "Rename Folder", "Name:")
                if ok and n.strip():
                    self.library.rename_folder(fid, n)
                    self.refresh()
                    self.changed.emit()
            m.addAction("Rename Folder...", ren)
            m.addAction("Delete Folder", lambda: (
                self.library.delete_folder(fid),
                self.refresh(("date", "all")),
                self.filter_selected.emit(("date", "all")),
                self.changed.emit(),
            ))
        if key and key[0] == "tag":
            m.addAction("Delete Tag", lambda: (
                self.library.delete_tag(key[1]),
                self.refresh(("date", "all")),
                self.filter_selected.emit(("date", "all")),
                self.changed.emit(),
            ))
        qt_exec(m, self.tree.mapToGlobal(pos))


class LibraryView(QWidget):
    """Searchable thumbnail grid + inspector (uses shared or embedded sidebar)."""

    open_requested = pyqtSignal(int)
    changed = pyqtSignal()
    status = pyqtSignal(str)

    def __init__(self, library, sidebar_panel: LibrarySidebarPanel | None = None, parent=None):
        super().__init__(parent)
        self.library = library
        self.filter = ("date", "all")
        self._own_sidebar = sidebar_panel is None
        self.sidebar_panel = sidebar_panel

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        split = QSplitter()
        lay.addWidget(split)

        if self._own_sidebar:
            self.sidebar_panel = LibrarySidebarPanel(library)
            self.sidebar_panel.filter_selected.connect(self.set_filter)
            self.sidebar_panel.changed.connect(self._emit)
            self.sidebar_panel.status.connect(self.status.emit)
            split.addWidget(self.sidebar_panel)
        self.sidebar = self.sidebar_panel.tree

        # centre grid
        mid = QWidget()
        ml = QVBoxLayout(mid)
        ml.setContentsMargins(6, 8, 4, 8)
        top = QHBoxLayout()
        self.heading = QLabel("All Captures")
        self.heading.setObjectName("LibraryHeading")
        top.addWidget(self.heading)
        top.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search title, tag, folder or date...")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(260)
        self.search.textChanged.connect(lambda _t: self.refresh_grid())
        top.addWidget(self.search)
        ml.addLayout(top)
        self.grid = CaptureGrid()
        self.grid.itemDoubleClicked.connect(lambda it: self.open_requested.emit(it.data(ROLE)))
        self.grid.itemSelectionChanged.connect(self._update_inspector)
        self.grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self._grid_menu)
        ml.addWidget(self.grid)
        split.addWidget(mid)

        # inspector
        right = QWidget()
        right.setObjectName("Inspector")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(8, 8, 8, 8)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumHeight(160)
        self.preview.setObjectName("InspectorPreview")
        rl.addWidget(self.preview)
        form = QFormLayout()
        self.title_edit = QLineEdit()
        self.title_edit.editingFinished.connect(self._rename_from_inspector)
        form.addRow("Title", self.title_edit)
        self.date_label = QLabel("-")
        form.addRow("Captured", self.date_label)
        self.size_label = QLabel("-")
        form.addRow("Size", self.size_label)
        self.layers_label = QLabel("-")
        form.addRow("Editable", self.layers_label)
        self.folder_combo = QComboBox()
        self.folder_combo.activated.connect(self._folder_from_inspector)
        form.addRow("Folder", self.folder_combo)
        self.tags_edit = QLineEdit()
        self.tags_edit.setPlaceholderText("comma, separated, tags")
        self.tags_edit.editingFinished.connect(self._tags_from_inspector)
        form.addRow("Tags", self.tags_edit)
        rl.addLayout(form)
        self.add_tag_edit = QLineEdit()
        self.add_tag_edit.setPlaceholderText("Add tag to all selected + Enter")
        self.add_tag_edit.returnPressed.connect(self._batch_add_tag)
        rl.addWidget(self.add_tag_edit)
        btns = QHBoxLayout()
        self.open_btn = QPushButton(icon("editor"), "Open")
        self.open_btn.clicked.connect(self._open_selected)
        self.export_btn = QPushButton(icon("save"), "Export")
        self.export_btn.clicked.connect(self._export_selected)
        self.delete_btn = QPushButton(icon("delete"), "Delete")
        self.delete_btn.clicked.connect(self._delete_selected)
        for b in (self.open_btn, self.export_btn, self.delete_btn):
            btns.addWidget(b)
        rl.addLayout(btns)
        rl.addStretch(1)
        split.addWidget(right)
        if self._own_sidebar:
            split.setSizes([230, 760, 290])
            split.setStretchFactor(1, 1)
        else:
            split.setSizes([820, 290])
            split.setStretchFactor(0, 1)
        self.refresh()

    # ------------------------------------------------------------ build
    def refresh(self):
        self.refresh_sidebar()
        self.refresh_grid()

    def refresh_sidebar(self):
        self.sidebar_panel.refresh(self.filter)
        self.folder_combo.clear()
        self.folder_combo.addItem("(Unfiled)", None)
        for fo in self.library.folders():
            self.folder_combo.addItem(fo["rel_path"], fo["id"])

    def query_rows(self):
        kind, val = self.filter
        kw = {"search": self.search.text().strip() or None}
        if kind == "date":
            kw["date"] = val
        elif kind == "folder":
            kw["folder"] = val
        elif kind == "tag":
            kw["tag"] = val
        return self.library.query(**kw)

    def refresh_grid(self):
        selected = set(self.selected_ids())
        self.grid.blockSignals(True)
        self.grid.clear()
        rows = self.query_rows()
        for r in rows:
            it = QListWidgetItem(QIcon(QPixmap.fromImage(self.library.load_thumbnail(r["id"]))),
                                 f"{r['title']}\n{r['created'].strftime('%b %d, %Y  %I:%M %p')}")
            it.setData(ROLE, r["id"])
            it.setToolTip(f"{r['title']}\nFolder: {r['folder'] or 'Unfiled'}\nTags: {', '.join(r['tags']) or '-'}")
            self.grid.addItem(it)
            if r["id"] in selected:
                it.setSelected(True)
        self.grid.blockSignals(False)
        names = {"all": "All Captures", "today": "Today", "last7": "Last 7 Days"}
        kind, val = self.filter
        if kind == "date":
            label = names.get(val) if isinstance(val, str) else (
                str(val[0]) if len(val) == 1 else f"{calendar.month_name[val[1]]} {val[0]}")
        elif kind == "folder":
            label = "Unfiled" if val == "unfiled" else next(
                (f["rel_path"] for f in self.library.folders() if f["id"] == val), "Folder")
        else:
            label = f"Tag: {val}"
        self.heading.setText(f"<b>{label}</b> \u2014 {len(rows)} capture{'s' if len(rows) != 1 else ''}")
        self._update_inspector()

    def set_filter(self, key):
        self.filter = tuple(key) if not isinstance(key, tuple) else key
        self.refresh_sidebar()
        self.refresh_grid()

    # ------------------------------------------------------------ selection
    def selected_ids(self) -> list[int]:
        return [i.data(ROLE) for i in self.grid.selectedItems()]

    def select_ids(self, ids):
        for i in range(self.grid.count()):
            it = self.grid.item(i)
            it.setSelected(it.data(ROLE) in ids)

    def _update_inspector(self):
        ids = self.selected_ids()
        enabled = bool(ids)
        for w in (self.title_edit, self.folder_combo, self.tags_edit, self.add_tag_edit,
                  self.open_btn, self.export_btn, self.delete_btn):
            w.setEnabled(enabled)
        if not ids:
            self.preview.setText("Select a capture")
            for l in (self.date_label, self.size_label, self.layers_label):
                l.setText("-")
            self.title_edit.clear(); self.tags_edit.clear()
            return
        r = self.library.get(ids[0])
        pm = QPixmap.fromImage(self.library.load_thumbnail(ids[0]))
        self.preview.setPixmap(pm.scaled(260, 180, Qt.AspectRatioMode.KeepAspectRatio,
                                         Qt.TransformationMode.SmoothTransformation))
        multi = len(ids) > 1
        self.title_edit.setEnabled(not multi)
        self.title_edit.setText(f"{len(ids)} captures selected" if multi else r["title"])
        self.date_label.setText(r["created"].strftime("%A, %b %d, %Y %I:%M %p"))
        self.size_label.setText(f"{r['width']} x {r['height']} px")
        self.layers_label.setText(f"{len(r['elements'])} annotation layer(s)")
        idx = self.folder_combo.findData(r["folder_id"])
        self.folder_combo.setCurrentIndex(max(0, idx))
        self.tags_edit.setText(", ".join(r["tags"]))

    # ------------------------------------------------------------ edits
    def _emit(self):
        self.refresh()
        self.changed.emit()

    def _rename_from_inspector(self):
        ids = self.selected_ids()
        if len(ids) == 1 and self.title_edit.text().strip():
            if self.title_edit.text().strip() != self.library.get(ids[0])["title"]:
                self.library.rename(ids[0], self.title_edit.text().strip())
                self._emit()

    def _folder_from_inspector(self, _i):
        ids = self.selected_ids()
        if ids:
            self.library.set_folder(ids, self.folder_combo.currentData())
            self._emit()

    def _tags_from_inspector(self):
        ids = self.selected_ids()
        if len(ids) == 1:
            names = [t.strip() for t in self.tags_edit.text().split(",") if t.strip()]
            if names != self.library.get(ids[0])["tags"]:
                self.library.set_tags(ids[0], names)
                self._emit()

    def _batch_add_tag(self):
        ids = self.selected_ids()
        names = [t.strip() for t in self.add_tag_edit.text().split(",") if t.strip()]
        if ids and names:
            self.library.add_tags(ids, names)
            self.add_tag_edit.clear()
            self._emit()

    def _on_drop(self, ids, folder_id):
        self.library.set_folder(ids, folder_id)
        self.status.emit(f"Moved {len(ids)} capture(s)")
        self._emit()

    def _open_selected(self):
        ids = self.selected_ids()
        if ids:
            self.open_requested.emit(ids[0])

    def _export_selected(self):
        ids = self.selected_ids()
        if not ids:
            return
        folder = QFileDialog.getExistingDirectory(self, "Export to folder")
        if folder:
            from .editor import export_image
            for cid in ids:
                r = self.library.get(cid)
                safe = "".join(c if c.isalnum() or c in " -_" else "_" for c in r["title"])
                export_image(self.library.load_image(cid), f"{folder}/{safe}.png")
            self.status.emit(f"Exported {len(ids)} capture(s)")

    def _delete_selected(self):
        ids = self.selected_ids()
        if ids and QMessageBox.question(self, "Delete", f"Delete {len(ids)} capture(s)?") == QMessageBox.StandardButton.Yes:
            self.library.delete(ids)
            self._emit()

    def _grid_menu(self, pos):
        ids = self.selected_ids()
        if not ids:
            return
        m = QMenu(self)
        m.addAction("Open in Editor", self._open_selected)
        fm = m.addMenu("Move to Folder")
        fm.addAction("(Unfiled)", lambda: (self.library.set_folder(ids, None), self._emit()))
        for fo in self.library.folders():
            fm.addAction(fo["rel_path"], lambda f=fo["id"]: (self.library.set_folder(ids, f), self._emit()))
        m.addAction("Add Tag...", lambda: self._prompt_tag(ids))
        m.addAction("Export...", self._export_selected)
        m.addAction("Delete", self._delete_selected)
        qt_exec(m, self.grid.mapToGlobal(pos))

    def _prompt_tag(self, ids):
        n, ok = QInputDialog.getText(self, "Add Tag", "Tag(s), comma separated:")
        if ok:
            self.library.add_tags(ids, [t for t in n.split(",")])
            self._emit()
