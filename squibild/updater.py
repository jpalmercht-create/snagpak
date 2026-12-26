"""F10: Non-blocking in-app update checker using the public GitHub Releases API.

Sends no personal data; handles offline and HTTP errors silently during automatic checks.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from .capture import is_flatpak, is_snap
from .qt import Qt, QThread, pyqtSignal
from .qt import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

GITHUB_RELEASES_API = "https://api.github.com/repos/jpalmercht-create/squibild/releases/latest"
CHECK_INTERVAL_SECONDS = 24 * 60 * 60  # 24 hours


@dataclass
class UpdateInfo:
    version: str
    tag_name: str
    html_url: str
    body: str = ""
    highlights: str = ""
    assets: list[dict] = field(default_factory=list)


def parse_semver(version: str) -> tuple[int, int, int]:
    """Parse a semver string like 'v5.0.2' or '5.1.0-beta.1' into (major, minor, patch)."""
    s = (version or "").strip()
    if s.lower().startswith("v"):
        s = s[1:]
    m = re.match(r"^(\d+)(?:\.(\d+))?(?:\.(\d+))?", s)
    if not m:
        return (0, 0, 0)
    return (int(m.group(1) or 0), int(m.group(2) or 0), int(m.group(3) or 0))


def is_newer_version(latest: str, current: str) -> bool:
    """Return True iff *latest* is strictly newer than *current* by semver."""
    return parse_semver(latest) > parse_semver(current)


def should_check_now(last_check_ts: float, now: float | None = None,
                     interval_sec: float = CHECK_INTERVAL_SECONDS) -> bool:
    """Return True if at least *interval_sec* (default 24h) has elapsed since *last_check_ts*."""
    cur = time.time() if now is None else float(now)
    try:
        prev = float(last_check_ts or 0.0)
    except (TypeError, ValueError):
        prev = 0.0
    if prev <= 0.0:
        return True
    return (cur - prev) >= max(0.0, float(interval_sec))


def extract_highlights(body: str, max_lines: int = 3, max_chars: int = 240) -> str:
    """Extract concise release-note highlights from a GitHub release markdown body."""
    if not body:
        return ""
    lines: list[str] = []
    for raw in body.splitlines():
        s = raw.strip()
        if not s or s.startswith("#") or s.startswith("---"):
            continue
        s = re.sub(r"^[-*•]\s+", "• ", s)
        s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
        lines.append(s)
        if len(lines) >= max_lines:
            break
    out = "  ".join(lines)
    if len(out) > max_chars:
        out = out[: max_chars - 1].rstrip() + "…"
    return out


def detect_install_type() -> str:
    """Detect how Squibild was installed: snap | flatpak | appimage | windows | deb | source."""
    if is_snap():
        return "snap"
    if is_flatpak():
        return "flatpak"
    if os.environ.get("APPIMAGE"):
        return "appimage"
    if sys.platform == "win32":
        return "windows"
    try:
        pkg_path = str(Path(__file__).resolve())
        if pkg_path.startswith("/usr/"):
            return "deb"
        if shutil.which("dpkg-query"):
            r = subprocess.run(
                ["dpkg-query", "-W", "-f=${Status}", "squibild"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=2.0,
            )
            if r.returncode == 0 and b"install ok installed" in (r.stdout or b""):
                return "deb"
    except Exception:
        pass
    return "source"


def select_release_asset(assets: list[dict], install_type: str) -> dict | None:
    """Select the matching GitHub release asset dict for *install_type*."""
    if not assets:
        return None
    if install_type == "deb":
        for a in assets:
            if str(a.get("name", "")).lower().endswith(".deb"):
                return a
    elif install_type == "appimage":
        for a in assets:
            if str(a.get("name", "")).lower().endswith(".appimage"):
                return a
    elif install_type == "windows":
        for a in assets:
            name = str(a.get("name", "")).lower()
            if name.endswith(".exe") and ("setup" in name or "installer" in name):
                return a
        for a in assets:
            if str(a.get("name", "")).lower().endswith(".exe"):
                return a
    return None


def _default_fetch_json(url: str, timeout: float = 8.0) -> dict:
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "Squibild-UpdateChecker",
        },
        method="GET",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read().decode("utf-8", errors="replace")
    return json.loads(data)


def check_latest_release(
    current_version: str,
    *,
    api_url: str = GITHUB_RELEASES_API,
    timeout: float = 8.0,
    fetcher=None,
) -> tuple[UpdateInfo | None, str]:
    """Query the GitHub Releases API and return (UpdateInfo | None, error_message)."""
    fetch = fetcher or _default_fetch_json
    try:
        payload = fetch(api_url, timeout)
    except Exception as exc:
        return None, f"{type(exc).__name__}: {exc}"
    if not isinstance(payload, dict):
        return None, "Unexpected response from GitHub API"
    tag = str(payload.get("tag_name") or "").strip()
    if not tag:
        return None, "Release response missing tag_name"
    ver = tag[1:] if tag.lower().startswith("v") else tag
    if not is_newer_version(ver, current_version):
        return None, ""
    body = str(payload.get("body") or "")
    info = UpdateInfo(
        version=ver,
        tag_name=tag,
        html_url=str(payload.get("html_url") or "https://github.com/jpalmercht-create/squibild/releases/latest"),
        body=body,
        highlights=extract_highlights(body),
        assets=list(payload.get("assets") or []),
    )
    return info, ""


def download_asset(url: str, dest: Path, timeout: float = 120.0) -> Path:
    """Download *url* to *dest* atomically via a temporary sibling file."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "Squibild-UpdateChecker"})
    with urllib.request.urlopen(req, timeout=timeout) as resp, open(tmp, "wb") as out:
        shutil.copyfileobj(resp, out, length=65536)
    tmp.replace(dest)
    return dest


def apply_downloaded_update(install_type: str, downloaded_path: Path) -> tuple[bool, str]:
    """Launch or apply the downloaded update according to *install_type*."""
    if install_type == "deb":
        cmd_hint = f"sudo apt install {downloaded_path}"
        if shutil.which("xdg-open"):
            try:
                subprocess.Popen(["xdg-open", str(downloaded_path)],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return True, (
                    f"Downloaded to {downloaded_path} and opened in your system installer.\n\n"
                    f"Or install from a terminal with:\n{cmd_hint}"
                )
            except Exception:
                pass
        return True, f"Downloaded to {downloaded_path}.\n\nInstall from a terminal with:\n{cmd_hint}"

    if install_type == "appimage":
        target = os.environ.get("APPIMAGE", "")
        if target:
            target_p = Path(target)
            try:
                downloaded_path.chmod(downloaded_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
                shutil.move(str(downloaded_path), str(target_p))
                return True, f"Updated {target_p}. Please restart Squibild to use the new version."
            except Exception as exc:
                return False, f"Downloaded to {downloaded_path}, but could not replace {target_p}: {exc}"
        return True, f"Downloaded AppImage to {downloaded_path}."

    if install_type == "windows":
        try:
            if hasattr(os, "startfile"):
                os.startfile(str(downloaded_path))
            else:
                subprocess.Popen([str(downloaded_path)])
            return True, f"Launched installer: {downloaded_path}"
        except Exception as exc:
            return False, f"Downloaded to {downloaded_path}, but could not launch installer: {exc}"

    return True, f"Downloaded update to {downloaded_path}."


class UpdateCheckWorker(QThread):
    """Background worker that queries GitHub Releases without blocking the GUI."""

    result_ready = pyqtSignal(object, str, bool)

    def __init__(self, current_version: str, manual: bool = False,
                 api_url: str = GITHUB_RELEASES_API, fetcher=None, parent=None):
        super().__init__(parent)
        self._current_version = current_version
        self._manual = manual
        self._api_url = api_url
        self._fetcher = fetcher

    def run(self):
        info, err = check_latest_release(
            self._current_version,
            api_url=self._api_url,
            fetcher=self._fetcher,
        )
        self.result_ready.emit(info, err, self._manual)


class UpdateDownloadWorker(QThread):
    """Background worker that downloads the matching release asset."""

    finished_download = pyqtSignal(str, str)

    def __init__(self, url: str, dest: Path, parent=None):
        super().__init__(parent)
        self._url = url
        self._dest = dest

    def run(self):
        try:
            p = download_asset(self._url, self._dest)
            self.finished_download.emit(str(p), "")
        except Exception as exc:
            self.finished_download.emit("", f"{type(exc).__name__}: {exc}")


class UpdateBanner(QFrame):
    """F10: Non-blocking top banner shown when a newer Squibild version is available."""

    update_now_clicked = pyqtSignal()
    install_later_clicked = pyqtSignal()
    skip_version_clicked = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("UpdateBanner")
        self.setStyleSheet("""
            QFrame#UpdateBanner {
                background: #e8f0fe;
                border-bottom: 1px solid #8ab4f8;
                padding: 4px 10px;
            }
            QFrame#UpdateBanner QLabel#UpdateTitle {
                color: #174ea6;
                font-weight: bold;
            }
            QFrame#UpdateBanner QLabel#UpdateNotes {
                color: #3c4043;
                font-size: 9pt;
            }
            QFrame#UpdateBanner QPushButton#UpdatePrimary {
                background: #1a73e8;
                color: white;
                border: none;
                border-radius: 4px;
                padding: 4px 12px;
                font-weight: bold;
            }
            QFrame#UpdateBanner QPushButton#UpdatePrimary:hover {
                background: #1557b0;
            }
            QFrame#UpdateBanner QPushButton {
                background: white;
                color: #202124;
                border: 1px solid #dadce0;
                border-radius: 4px;
                padding: 4px 10px;
            }
            QFrame#UpdateBanner QPushButton:hover {
                background: #f1f3f4;
            }
        """)
        self._info: UpdateInfo | None = None

        row = QHBoxLayout(self)
        row.setContentsMargins(6, 4, 6, 4)
        row.setSpacing(10)

        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        self.title_label = QLabel("")
        self.title_label.setObjectName("UpdateTitle")
        self.notes_label = QLabel("")
        self.notes_label.setObjectName("UpdateNotes")
        self.notes_label.setWordWrap(True)
        text_col.addWidget(self.title_label)
        text_col.addWidget(self.notes_label)
        row.addLayout(text_col, 1)

        self.btn_update = QPushButton("Update now")
        self.btn_update.setObjectName("UpdatePrimary")
        self.btn_later = QPushButton("Install later")
        self.btn_skip = QPushButton("Skip this version")
        row.addWidget(self.btn_update)
        row.addWidget(self.btn_later)
        row.addWidget(self.btn_skip)

        self.btn_update.clicked.connect(self.update_now_clicked.emit)
        self.btn_later.clicked.connect(self._on_later)
        self.btn_skip.clicked.connect(self._on_skip)
        self.hide()

    def show_update(self, info: UpdateInfo, install_type: str | None = None) -> None:
        self._info = info
        itype = install_type or detect_install_type()
        self.title_label.setText(f"Squibild {info.version} is available")
        if itype in ("snap", "flatpak"):
            store = "Snap Store" if itype == "snap" else "Flathub / Flatpak"
            extra = f"Updates automatically via {store}."
            notes = f"{info.highlights}  ({extra})" if info.highlights else extra
            self.btn_update.hide()
        else:
            notes = info.highlights or "A new release is ready to install."
            self.btn_update.show()
            self.btn_update.setEnabled(True)
            self.btn_update.setText("Update now")
        self.notes_label.setText(notes)
        self.show()

    def _on_later(self) -> None:
        self.hide()
        self.install_later_clicked.emit()

    def _on_skip(self) -> None:
        ver = self._info.version if self._info is not None else ""
        self.hide()
        self.skip_version_clicked.emit(ver)
