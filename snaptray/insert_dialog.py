"""Built-in stamp library picker dialog (v3.4)."""
from __future__ import annotations

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit,
                             QListView, QListWidget, QListWidgetItem, QVBoxLayout)

from . import stamps


class StampLibraryDialog(QDialog):
    """Categorized, searchable visual grid of the built-in transparent stamps."""

    stamp_chosen = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Insert - Stamp & Clipart Library")
        self.resize(760, 560)
        self.chosen: str | None = None
        lay = QVBoxLayout(self)

        top = QHBoxLayout()
        top.addWidget(QLabel("<b>Stamp Library</b>"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search stamps...")
        self.search.setClearButtonEnabled(True)
        top.addWidget(self.search, 1)
        top.addWidget(QLabel("Category"))
        self.category = QComboBox()
        self.category.addItem("All")
        for c in stamps.CATEGORIES:
            self.category.addItem(c)
        top.addWidget(self.category)
        lay.addLayout(top)

        self.grid = QListWidget()
        self.grid.setViewMode(QListView.ViewMode.IconMode)
        self.grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.grid.setMovement(QListView.Movement.Static)
        self.grid.setIconSize(QSize(72, 72))
        self.grid.setGridSize(QSize(112, 108))
        self.grid.setWordWrap(True)
        self.grid.setSpacing(4)
        self.grid.setStyleSheet(
            "QListWidget { background: #fafafa; border: 1px solid #d0d7de; }"
            "QListWidget::item { border-radius: 6px; padding: 2px; }"
            "QListWidget::item:hover { background: #e8f0fe; }"
            "QListWidget::item:selected { background: #d2e3fc; color: #1a1a1a; }"
        )
        lay.addWidget(self.grid, 1)

        self.count_label = QLabel()
        bottom = QHBoxLayout()
        bottom.addWidget(self.count_label)
        bottom.addStretch(1)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Insert")
        bottom.addWidget(bb)
        lay.addLayout(bottom)

        self.search.textChanged.connect(lambda _t: self.refresh())
        self.category.currentTextChanged.connect(lambda _t: self.refresh())
        self.grid.itemDoubleClicked.connect(lambda _i: self._accept_current())
        bb.accepted.connect(self._accept_current)
        bb.rejected.connect(self.reject)
        self.refresh()

    def refresh(self):
        self.grid.clear()
        ids = stamps.search_stamps(self.search.text(), self.category.currentText())
        for sid in ids:
            it = QListWidgetItem(QIcon(QPixmap.fromImage(stamps.render_stamp(sid, 144))), stamps.stamp_name(sid))
            it.setData(Qt.ItemDataRole.UserRole, sid)
            it.setToolTip(f"{stamps.stamp_name(sid)}  -  {stamps.stamp_category(sid)}")
            self.grid.addItem(it)
        self.count_label.setText(f"{len(ids)} stamps  (original MIT-licensed artwork)")
        if ids:
            self.grid.setCurrentRow(0)

    def visible_stamp_ids(self) -> list[str]:
        return [self.grid.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.grid.count())]

    def _accept_current(self):
        it = self.grid.currentItem()
        if it is None:
            return
        self.chosen = it.data(Qt.ItemDataRole.UserRole)
        self.stamp_chosen.emit(self.chosen)
        self.accept()
