"""Qt5 / Qt6 compatibility layer for Squibild.

Linux defaults to PyQt6 (native, zero regressions).
Windows 8.1 / 10 / 11 builds use PyQt5 (Qt 5.15, the last Qt series supporting
Windows 8.1) and automatically fall back to PyQt5 when PyQt6 is not installed.

Set SQUIBILD_QT_API=pyqt5 or SQUIBILD_QT_API=pyqt6 to force a binding.
"""
from __future__ import annotations

import os
import sys
from typing import Any

_REQUESTED = (os.environ.get("SQUIBILD_QT_API") or os.environ.get("SNAGPAK_QT_API", "")).strip().lower()


def _load_binding():
    if _REQUESTED == "pyqt5":
        order = ("pyqt5",)
    elif _REQUESTED == "pyqt6":
        order = ("pyqt6",)
    else:
        order = ("pyqt6", "pyqt5")

    last_err: Exception | None = None
    for api in order:
        try:
            if api == "pyqt6":
                from PyQt6 import QtCore, QtGui, QtNetwork, QtWidgets
                try:
                    from PyQt6 import QtSvg
                except ImportError:
                    QtSvg = None  # type: ignore[assignment]
                try:
                    from PyQt6 import QtDBus
                except ImportError:
                    QtDBus = None  # type: ignore[assignment]
                try:
                    from PyQt6 import QtTest
                except ImportError:
                    QtTest = None  # type: ignore[assignment]
                return "pyqt6", QtCore, QtGui, QtWidgets, QtNetwork, QtSvg, QtDBus, QtTest
            else:
                from PyQt5 import QtCore, QtGui, QtNetwork, QtWidgets
                try:
                    from PyQt5 import QtSvg
                except ImportError:
                    QtSvg = None  # type: ignore[assignment]
                try:
                    from PyQt5 import QtDBus
                except ImportError:
                    QtDBus = None  # type: ignore[assignment]
                try:
                    from PyQt5 import QtTest
                except ImportError:
                    QtTest = None  # type: ignore[assignment]
                return "pyqt5", QtCore, QtGui, QtWidgets, QtNetwork, QtSvg, QtDBus, QtTest
        except ImportError as exc:
            last_err = exc
    raise ImportError(
        f"Squibild requires PyQt6 or PyQt5 (SQUIBILD_QT_API={_REQUESTED!r})"
    ) from last_err


QT_API, QtCore, QtGui, QtWidgets, QtNetwork, QtSvg, QtDBus, QtTest = _load_binding()
IS_PYQT6 = QT_API == "pyqt6"
IS_PYQT5 = QT_API == "pyqt5"

# Classes that moved from QtWidgets (PyQt5) to QtGui (PyQt6)
if IS_PYQT6:
    QAction = QtGui.QAction
    QActionGroup = QtGui.QActionGroup
    QUndoCommand = QtGui.QUndoCommand
    QUndoStack = QtGui.QUndoStack
else:
    QAction = QtWidgets.QAction
    QActionGroup = QtWidgets.QActionGroup
    QUndoCommand = QtWidgets.QUndoCommand
    QUndoStack = QtWidgets.QUndoStack

QAbstractNativeEventFilter = QtCore.QAbstractNativeEventFilter

# Optional QtDBus / QtTest symbols (None on Windows and minimal Linux installs)
QDBusConnection = getattr(QtDBus, "QDBusConnection", None) if QtDBus is not None else None
QDBusMessage = getattr(QtDBus, "QDBusMessage", None) if QtDBus is not None else None
QDBusAbstractAdaptor = getattr(QtDBus, "QDBusAbstractAdaptor", None) if QtDBus is not None else None
QDBusArgument = getattr(QtDBus, "QDBusArgument", None) if QtDBus is not None else None
QDBusObjectPath = getattr(QtDBus, "QDBusObjectPath", None) if QtDBus is not None else None
QTest = getattr(QtTest, "QTest", None) if QtTest is not None else None
# Optional QtSvg (Ubuntu's python3-pyqt6 does not ship PyQt6.QtSvg; it lives in
# the separate python3-pyqt6.qtsvg package). Callers fall back to QPainter/Pillow.
QSvgRenderer = getattr(QtSvg, "QSvgRenderer", None) if QtSvg is not None else None


class _EnumProxy:
    """Fallback proxy exposing flat PyQt5 enum constants under their Qt6 scoped name."""

    def __init__(self, target: Any, aliases: dict[str, str] | None = None):
        self._target = target
        self._aliases = aliases or {}

    def __getattr__(self, name: str) -> Any:
        mapped = self._aliases.get(name, name)
        return getattr(self._target, mapped)


def _ensure_enum_proxies() -> None:
    """Ensure Qt6-style scoped enums work on every PyQt5 5.15 build."""
    if not IS_PYQT5:
        return

    Qt = QtCore.Qt
    pairs = [
        (Qt, "AlignmentFlag"),
        (Qt, "AspectRatioMode"),
        (Qt, "BrushStyle"),
        (Qt, "CaseSensitivity"),
        (Qt, "CheckState"),
        (Qt, "ContextMenuPolicy"),
        (Qt, "CursorShape"),
        (Qt, "FillRule"),
        (Qt, "FocusPolicy"),
        (Qt, "FocusReason"),
        (Qt, "GlobalColor"),
        (Qt, "ItemDataRole"),
        (Qt, "ItemFlag"),
        (Qt, "Key"),
        (Qt, "KeyboardModifier"),
        (Qt, "MouseButton"),
        (Qt, "Orientation"),
        (Qt, "PenCapStyle"),
        (Qt, "PenJoinStyle"),
        (Qt, "PenStyle"),
        (Qt, "ScrollBarPolicy"),
        (Qt, "TextElideMode"),
        (Qt, "TextFlag"),
        (Qt, "ToolBarArea"),
        (Qt, "ToolButtonStyle"),
        (Qt, "TransformationMode"),
        (Qt, "WidgetAttribute"),
        (Qt, "WindowState"),
        (Qt, "WindowType"),
        (QtCore.QEvent, "Type"),
        (QtCore.QIODevice, "OpenModeFlag"),
        (QtCore.QBuffer, "OpenModeFlag"),
        (QtGui.QImage, "Format"),
        (QtGui.QFont, "Weight"),
        (QtGui.QPainter, "RenderHint"),
        (QtGui.QPainter, "CompositionMode"),
        (QtGui.QColor, "NameFormat"),
        (QtGui.QKeySequence, "StandardKey"),
        (QtGui.QTextOption, "WrapMode"),
        (QtGui.QContextMenuEvent, "Reason"),
        (QtWidgets.QGraphicsItem, "GraphicsItemFlag"),
        (QtWidgets.QGraphicsItem, "GraphicsItemChange"),
        (QtWidgets.QGraphicsView, "ViewportUpdateMode"),
        (QtWidgets.QGraphicsView, "ViewportAnchor"),
        (QtWidgets.QGraphicsView, "DragMode"),
        (QtWidgets.QAbstractItemView, "SelectionMode"),
        (QtWidgets.QAbstractItemView, "EditTrigger"),
        (QtWidgets.QAbstractItemView, "DragDropMode"),
        (QtWidgets.QDialog, "DialogCode"),
        (QtWidgets.QDialogButtonBox, "StandardButton"),
        (QtWidgets.QMessageBox, "StandardButton"),
        (QtWidgets.QColorDialog, "ColorDialogOption"),
        (QtWidgets.QSystemTrayIcon, "ActivationReason"),
        (QtWidgets.QFrame, "Shape"),
        (QtWidgets.QFrame, "Shadow"),
        (QtWidgets.QSizePolicy, "Policy"),
        (QtWidgets.QListView, "ViewMode"),
        (QtWidgets.QListView, "ResizeMode"),
        (QtWidgets.QListView, "Movement"),
        (QtWidgets.QToolButton, "ToolButtonPopupMode"),
        (QtNetwork.QLocalSocket, "LocalSocketState"),
    ]
    if QDBusMessage is not None:
        pairs.append((QDBusMessage, "MessageType"))

    for cls, enum_name in pairs:
        if not hasattr(cls, enum_name):
            try:
                setattr(cls, enum_name, _EnumProxy(cls))
            except Exception:
                pass


_ensure_enum_proxies()


def qt_exec(obj: Any, *args: Any, **kwargs: Any) -> Any:
    """Invoke exec() (PyQt6 / PyQt5) or exec_() (legacy PyQt5) on apps, dialogs, menus, loops."""
    if hasattr(obj, "exec"):
        return obj.exec(*args, **kwargs)
    return obj.exec_(*args, **kwargs)


def event_pos(event: Any) -> QtCore.QPointF:
    """Return local event position as a QPointF across PyQt5 and PyQt6."""
    if hasattr(event, "position"):
        return event.position()
    if hasattr(event, "localPos"):
        return QtCore.QPointF(event.localPos())
    if hasattr(event, "posF"):
        return QtCore.QPointF(event.posF())
    return QtCore.QPointF(event.pos())


def event_point(event: Any) -> QtCore.QPoint:
    """Return local event position as a QPoint across PyQt5 and PyQt6."""
    return event_pos(event).toPoint()


def event_global_pos(event: Any) -> QtCore.QPointF:
    """Return global event position as a QPointF across PyQt5 and PyQt6."""
    if hasattr(event, "globalPosition"):
        return event.globalPosition()
    if hasattr(event, "globalPos"):
        return QtCore.QPointF(event.globalPos())
    return QtCore.QPointF()


def enable_high_dpi_scaling() -> None:
    """Enable crisp HiDPI scaling before QApplication is created (required on PyQt5)."""
    if not IS_PYQT5:
        return
    Qt = QtCore.Qt
    QApp = QtWidgets.QApplication
    for attr_name in ("AA_EnableHighDpiScaling", "AA_UseHighDpiPixmaps"):
        attr = getattr(Qt, attr_name, None)
        if attr is not None:
            try:
                QApp.setAttribute(attr, True)
            except Exception:
                pass
    policy_enum = getattr(Qt, "HighDpiScaleFactorRoundingPolicy", None)
    if policy_enum is not None and hasattr(QApp, "setHighDpiScaleFactorRoundingPolicy"):
        pass_through = getattr(policy_enum, "PassThrough", None)
        if pass_through is not None:
            try:
                QApp.setHighDpiScaleFactorRoundingPolicy(pass_through)
            except Exception:
                pass


def set_desktop_file_name(app: Any, name: str) -> None:
    """Set XDG desktop file name on Linux; no-op on Windows or if unavailable."""
    if sys.platform == "win32":
        return
    fn = getattr(app, "setDesktopFileName", None)
    if fn is not None:
        fn(name)


_SEARCH_MODULES = tuple(m for m in (QtWidgets, QtGui, QtCore, QtNetwork, QtSvg) if m is not None)


def __getattr__(name: str) -> Any:
    for mod in _SEARCH_MODULES:
        if hasattr(mod, name):
            val = getattr(mod, name)
            globals()[name] = val
            return val
    raise AttributeError(f"module 'squibild.qt' has no attribute {name!r}")

QThread = QtCore.QThread
QProgressDialog = QtWidgets.QProgressDialog
