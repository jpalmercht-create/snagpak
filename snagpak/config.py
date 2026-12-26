"""Settings, storage paths, capture profiles and GNOME Print Screen setup."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path


def default_storage_dir() -> Path:
    return Path.home() / "Pictures" / "SnagPak"


def data_dir() -> Path:
    env = os.environ.get("SNAGPAK_DATA_DIR")
    base = Path(env) if env else default_storage_dir()
    base.mkdir(parents=True, exist_ok=True)
    return base


MODES = ("region", "window", "fullscreen", "open")

DEFAULT_TOOL_HOTKEYS: dict[str, str] = {
    "select": "S",
    "draw": "D",
    "arrow": "A",
    "line": "L",
    "rect": "R",
    "ellipse": "O",
    "callout": "C",
    "text": "T",
    "highlight": "H",
    "blur": "B",
    "step": "N",
    "insert": "I",
    "erase": "E",
    "fill": "F",
    "cutout": "X",
    "crop": "K",
    "effects": "G",
}
ACTIONS = ("editor", "clipboard", "library")
DELAYS = (0, 3, 5, 10)


@dataclass
class CaptureProfile:
    name: str
    mode: str = "region"
    delay: int = 0
    action: str = "editor"          # editor | clipboard | library
    copy_to_clipboard: bool = False


def default_profiles() -> list[CaptureProfile]:
    return [
        CaptureProfile("Region \u2192 Editor", "region", 0, "editor"),
        CaptureProfile("Window \u2192 Editor", "window", 0, "editor"),
        CaptureProfile("Full Screen \u2192 Clipboard", "fullscreen", 0, "clipboard", True),
        CaptureProfile("Delayed 3s \u2192 Editor", "region", 3, "editor"),
    ]


@dataclass
class Settings:
    save_folder: str = str(default_storage_dir())
    default_format: str = "PNG"            # PNG | JPEG | WEBP
    auto_copy: bool = False
    auto_open_editor: bool = True
    backend: str = "auto"                  # auto | portal | gnome-screenshot | grim | spectacle | qt
    capture_shortcut: str = "Print"
    # Flatpak only: True once GNOME's one-time screenshot permission dialog was allowed.
    flatpak_portal_granted: bool = False

    # Shared / general defaults
    stroke: str = "#FFE53935"
    fill: str = "#00000000"
    fill_tool_color: str = "#FFE53935"
    text_color: str = "#FFE53935"
    highlight: str = "#FFFFEB3B"
    highlight_opacity: float = 0.45
    width: float = 4.0
    font_family: str = "Sans Serif"
    font_size: int = 18

    # Text last-edited settings
    text_bold: bool = False
    text_italic: bool = False
    text_underline: bool = False
    text_outline_enabled: bool = False
    text_outline_color: str = "#FFFFFFFF"
    text_outline_width: float = 2.0
    text_shadow: bool = False
    text_curved: bool = False
    text_taper: int = 0

    # Arrow / Line last-edited settings
    arrow_color: str = "#FFE53935"
    arrow_width: float = 4.0
    arrow_line_style: str = "solid"
    arrow_start_cap: str = "none"
    arrow_end_cap: str = "filled"
    arrow_curved: bool = False
    arrow_shadow: bool = False
    line_color: str = "#FFE53935"
    line_width: float = 4.0
    line_style: str = "solid"
    line_shadow: bool = False

    # Shape last-edited settings
    shape_kind: str = "rect"
    shape_stroke: str = "#FFE53935"
    shape_fill: str = "#00000000"
    shape_width: float = 4.0
    shape_shadow: bool = False
    shape_line_style: str = "solid"        # solid | dashed | dotted

    # Callout last-edited settings
    callout_style: str = "rounded"         # rounded | rect | circle | oval
    callout_stroke: str = "#FFE53935"
    callout_fill: str = "#FFFFFFFF"
    callout_width: float = 3.0
    callout_shadow: bool = False
    callout_text_color: str = "#FF202124"
    callout_font_family: str = "Sans Serif"
    callout_font_size: int = 18
    callout_bold: bool = False
    callout_italic: bool = False
    callout_underline: bool = False
    callout_w: float = 200.0
    callout_h: float = 88.0

    # Step last-edited settings
    step_shape: str = "circle"
    step_fill: str = "#FFE53935"
    step_border_color: str = "#FFFFFFFF"
    step_border_width: float = 2.0
    step_font_family: str = "Sans Serif"
    step_font_size: int = 20
    step_bold: bool = True
    step_italic: bool = False
    step_underline: bool = False
    step_text_color: str = "#FFFFFFFF"
    step_size: float = 38.0
    step_shadow: bool = False
    step_number_style: str = "numbers"        # numbers | upper_alpha | lower_alpha | upper_roman | lower_roman

    # Free Draw last-edited settings
    draw_mode: str = "float"               # float | flat
    draw_color: str = "#FFE53935"
    draw_width: float = 6.0
    draw_texture: str = "smooth"           # smooth | chalk | spray_fine | spray_heavy
    draw_shadow: bool = False

    # Eraser last-edited settings
    erase_shape: str = "circle"            # circle | square
    erase_width: float = 24.0
    erase_color: str = "#00000000"         # transparent by default

    # Canvas, Blur & Cut Out
    canvas_bg: str = "#00000000"           # Transparent by default
    blur_mode: str = "gaussian"            # gaussian | pixelate | box
    blur_strength: int = 10
    cutout_orientation: str = "horizontal" # horizontal | vertical
    cutout_edge: str = "smooth"            # smooth | blurred | sawtooth | wave | torn
    cutout_gap: bool = False               # False = No gap (flush), True = With gap

    # New Blank Canvas: last-used size (fresh settings default to 1280 x 720)
    blank_canvas_width: int = 1280
    blank_canvas_height: int = 720
    realesrgan_path: str = ""              # optional path to realesrgan-ncnn-vulkan for AI Enhance
    tool_hotkeys: dict[str, str] = field(default_factory=lambda: dict(DEFAULT_TOOL_HOTKEYS))

    active_profile: int = 0
    profiles: list[CaptureProfile] = field(default_factory=default_profiles)

    def canvas_defaults(self) -> dict:
        skip = {"save_folder", "default_format", "auto_copy", "auto_open_editor",
                "backend", "capture_shortcut", "active_profile", "profiles",
                "tool_hotkeys", "realesrgan_path"}
        return {k: v for k, v in asdict(self).items() if k not in skip}

    def apply_canvas_defaults(self, d: dict) -> None:
        for k, v in d.items():
            if hasattr(self, k):
                setattr(self, k, v)

    @classmethod
    def config_dir(cls) -> Path:
        env = os.environ.get("SNAGPAK_DATA_DIR")
        if env:
            base = Path(env)
        elif sys.platform == "win32":
            appdata = os.environ.get("APPDATA")
            base = (Path(appdata) / "SnagPak") if appdata else default_storage_dir()
        else:
            base = default_storage_dir()
        base.mkdir(parents=True, exist_ok=True)
        return base

    @classmethod
    def path(cls) -> Path:
        return cls.config_dir() / "settings.json"

    @classmethod
    def load(cls) -> "Settings":
        p = cls.path()
        s = cls()
        if p.exists():
            try:
                raw = json.loads(p.read_text())
                profiles = [CaptureProfile(**pr) for pr in raw.pop("profiles", [])] or default_profiles()
                for k, v in raw.items():
                    if k == "tool_hotkeys" and isinstance(v, dict):
                        merged = dict(DEFAULT_TOOL_HOTKEYS)
                        for tk, tv in v.items():
                            if tk in merged and isinstance(tv, str) and len(tv.strip()) == 1:
                                merged[tk] = tv.strip().upper()
                        s.tool_hotkeys = merged
                    elif hasattr(s, k):
                        setattr(s, k, v)
                s.profiles = profiles
            except (ValueError, TypeError):
                pass
        return s

    def save(self) -> None:
        self.path().write_text(json.dumps(asdict(self), indent=2))


def gnome_print_screen_commands(command: str | None = None, binding: str = "Print") -> list[list[str]]:
    """Return the gsettings commands that bind Print Screen to SnagPak on GNOME."""
    snagpak_bin = shutil.which("snagpak") or str(Path.home() / ".local" / "bin" / "snagpak")
    appimage = os.environ.get("APPIMAGE")
    if command is None and appimage:
        # Running from an AppImage: bind the shortcut to the AppImage file itself,
        # since there is usually no `snagpak` on PATH.
        snagpak_bin = appimage
        if any(ch.isspace() for ch in snagpak_bin):
            import shlex
            snagpak_bin = shlex.quote(snagpak_bin)
    if command is None and not appimage and os.environ.get("SNAP") and os.environ.get("SNAP_NAME"):
        # Running from the snap: inside the sandbox the snagpak command resolves
        # to a path under /snap/snagpak/<rev>/ that GNOME cannot execute.
        # GNOME must launch the host-visible snap command instead.
        snap_name = os.environ.get("SNAP_INSTANCE_NAME") or os.environ.get("SNAP_NAME") or "snagpak"
        snagpak_bin = f"/snap/bin/{snap_name}"
    cmd = command or f"{snagpak_bin} --capture region"
    slot = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/snagpak/"
    schema = f"org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:{slot}"
    return [
        ["gsettings", "set", "org.gnome.shell.keybindings", "show-screenshot-ui", "[]"],
        ["gsettings", "set", "org.gnome.shell.keybindings", "screenshot", "[]"],
        ["gsettings", "set", schema, "name", "SnagPak Capture"],
        ["gsettings", "set", schema, "command", cmd],
        ["gsettings", "set", schema, "binding", binding],
    ]


def configure_gnome_print_screen(command: str | None = None, binding: str = "Print") -> tuple[bool, str]:
    """Bind Print Screen in GNOME Wayland via gsettings, appending our custom slot."""
    if sys.platform == "win32":
        return False, "GNOME shortcut setup is only available on Linux GNOME desktops."
    if not shutil.which("gsettings"):
        return False, "gsettings not found on PATH (only available on GNOME desktops)."
    slot = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/snagpak/"
    try:
        cur = subprocess.run(
            ["gsettings", "get", "org.gnome.settings-daemon.plugins.media-keys", "custom-keybindings"],
            capture_output=True, text=True, timeout=10,
        )
        existing = []
        if cur.returncode == 0:
            raw = cur.stdout.strip()
            if raw.startswith("@as"):
                raw = "[]"
            import ast
            try:
                existing = list(ast.literal_eval(raw))
            except Exception:
                existing = []
        if slot not in existing:
            existing.append(slot)
        subprocess.run(
            ["gsettings", "set", "org.gnome.settings-daemon.plugins.media-keys",
             "custom-keybindings", str(existing)],
            check=True, capture_output=True, text=True, timeout=10,
        )
        for cmd in gnome_print_screen_commands(command, binding):
            subprocess.run(cmd, check=False, capture_output=True, text=True, timeout=10)
        return True, f"Bound {binding} to SnagPak in GNOME Settings."
    except Exception as exc:
        return False, f"Could not update GNOME shortcut: {exc}"
