# Changelog

All notable changes to SnapTray are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses [Semantic Versioning](https://semver.org/).

## [3.4.0] - 2026-12-23

Initial public open-source release.

### Added

- Screen capture on Wayland and X11 through the XDG Desktop Portal, with `gnome-screenshot`, `grim`, `spectacle` and Qt fallbacks.
- Instant click-drag-release region capture; <kbd>Print Screen</kbd> is the default capture key, with optional global GNOME binding.
- Annotation editor with Select, Draw, Erase, Arrow, Line, Shape, Ellipse, Callout, Text, Highlight, Blur, Step, Fill, Cut Out and Insert tools, each with its own editor bar.
- Floating objects with hover edit boxes, selection that keeps the edit box open, and a first-click-off deselect rule.
- Curved arrows with two draggable control points, configurable arrow caps, and solid, dashed or dotted lines.
- Callouts (rectangle, rounded, circle, oval) with a movable tail, and numbered or lettered Steps with inline text editing.
- Text with font, size, color, bold, italic, underline, outline color and thickness, and shadow.
- Free Draw in floating or flat mode with Smooth, Chalk/Pencil and Spray Paint textures; transparent Eraser with circle or square shape.
- Fill, and horizontal or vertical Cut Out with Smooth, Blurred Edges, Saw Tooth, Wave Edge and Torn Paper edges.
- Effects for the whole image or a selected item: color filters, greyscale, invert, sharpen, rotate, opacity, shadow, border and torn edge.
- Transparent canvas expansion and clipboard copy that preserves transparency.
- Persistent selection box with right-click copy and paste.
- Insert tool with 55 original transparent stamps and custom image import; inserted images support size, color and opacity editing.
- Last-used settings remembered for every tool.
- Library sidebar on the right organized by Dates, Folders and Tags, mirrored to real folders in `~/Pictures/SnapTray`.
- Linux packaging: Debian/Ubuntu `.deb`, universal installer with `--venv`, `--bind-print` and `--uninstall`, desktop entry, AppStream metadata and a Flatpak manifest.
