# Changelog

All notable changes to Squibild (formerly SnagPak, and before that SnapTray) are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses [Semantic Versioning](https://semver.org/).

## [5.0.4] - 2026-12-26

### Added

- **Crop to Selection (G1)**: right-clicking a Select (marquee) box now offers **Crop to Selection** next to Copy and Paste, cropping the canvas to the marquee rect in a single undo step while keeping floating elements in place relative to the image and removing elements fully outside.
- **WYSIWYG curved-text editing (G7)**: typing edits curved text directly on the curve with a blinking caret and selection highlight—no separate straight-box editor—while keeping the orange curve handles visible and draggable during selection and editing.
- **Labeled Font and Size controls (G6)**: added clear **Font:** and **Size:** labels in the text popup and options bar.

### Changed

- **Streamlined toolbar & options bar (G1, G2)**: removed the standalone Crop tool (and K hotkey / Crop options page) in favor of edge dragging, Edit Canvas > Crop to Content, and Select > right-click > Crop to Selection; removed the redundant zoom buttons from the bar beneath the toolbar.
- **Non-obstructing popups (G4)**: element option popups now open to the right of the selected element (falling back to left, below, then above) so dropdowns do not cover what is being previewed.
- **Live rubber-band text box creation (G5)**: dragging out a new text box draws its dashed outline live with no placeholder "Text" string.
- **Selected-element AI Enhance & clearer canvas border (G8)**: Enhance on a selected element now crops to its tight non-transparent alpha bounding box before upscaling (eliminating canvas-sized transparent padding), defaults **Keep original size** on, prompts to expand the canvas when an enlarged element exceeds the canvas, and draws a clear foreground border around the canvas perimeter.

### Fixed

- **Single text box & live resize re-fit (G3)**: removed the duplicate inner dashed rect painted by `WysiwygTextEditor`; resizing a text box during or after editing now immediately re-fits Auto text and re-wraps Manual text.
- **Curved-text freeze (G7)**: eliminated repeated uncached `QPainterPath.percentAtLength()` and O(n²) advance recomputations in `TextItem.content_rect()` / `_glyph_paths()` by pre-sampling the cubic Bezier arc-length LUT and caching layout/paths/bounds.
- **Content-aware Crop to Content (G8)**: `crop_to_content()` now computes bounds from actual non-transparent pixels of both the base image and visible floating items, ignoring transparent padding.

## [5.0.3] - 2026-12-25

### Changed

- **AI Enhance default model**: AI Enhance now defaults to realesr-animevideov3 (native x2/x4 weights, bundled), which is about 25x faster than realesrgan-x4plus on integrated Intel graphics and well suited to screenshots, UI, and text. A new **Model** choice in the Enhance dialog offers **Screenshots & graphics (fast)** (default) and **Photos (high detail, slow)** (realesrgan-x4plus). Because realesrgan-x4plus is a native 4x network, 2x Photos requests run at 4x and are downsampled to 2x with Lanczos.
- **Size-based time estimate**: the Enhance dialog shows an estimated AI time ("about N seconds/minutes") before Apply, based on image pixels, the chosen model, and the -t tile size, calibrated from measured runs on Intel UHD graphics. The progress dialog repeats the estimate.

### Fixed

- **AI Enhance no longer cut off by a 90 s timeout**: removed the fixed 90 s limit that aborted slow realesrgan-x4plus runs on large captures and fell back to Fast mode. AI runs now continue until they finish or the user presses Cancel in the progress dialog (still off the GUI thread). Only a generous hang guard of at least 30 minutes (or 6x the estimate, whichever is larger) stops a stuck process. Choosing the slow Photos model on a large image shows a clear warning with the estimated time before running.

## [5.0.2] - 2026-12-25

### Added

- **In-app update checker (F10)**: checks the public GitHub Releases API once per 24 h on startup (off the GUI thread, sending no personal data) and shows a non-blocking banner with release-note highlights, **Update now**, **Install later**, and **Skip this version**. Detects `.deb`, AppImage, Windows, Snap, and Flatpak installs (noting automatic store updates for Snap/Flatpak). Added **Settings > Check for updates automatically** and **Help > Check for Updates...**.

### Fixed

- **AI Enhance Vulkan GPU selection (F3)**: enumerates Vulkan devices from `realesrgan-ncnn-vulkan`, automatically picks a hardware GPU with `-g` (skipping `llvmpipe`/`lavapipe` CPU drivers), shows the chosen GPU in the Enhance dialog, warns and falls back to Fast mode when only a CPU Vulkan driver is present, and keeps live previews strictly on Fast mode.
- **Per-action history persistence off the GUI thread (F5)**: replaced `undo_stack.setIndex()` replay in `export_undo_history()` with incremental snapshot recording, moved PNG and history JSON disk writes to a background worker thread, committed one undo command per drag/resize on release, and merged consecutive arrow nudges into a single undo action.

### Changed

- **Text Auto vs. Manual sizing (F9)**: replaced the Text font-size spinner with an editable selector whose first entry is **Auto** (default for new boxes). In **Auto**, the box stays fixed and text starts from box height (capped at 72 pt, floored at 8 pt), wrapping at box width and shrinking only on overflow. In **Manual** (any chosen number), font size stays fixed and the box grows taller line by line as you type (and wider only for an over-long word).

## [5.0.1] - 2026-12-25

### Fixed

- **Canvas drag-resize highlight (F1)**: unified canvas handle/edge drag handling and ensured resize preview, edge highlight, marquee, and selection are always cleared after any manual canvas resize.
- **Edit Canvas Expand (+100 px) button (F2)**: fixed Qt `clicked(bool)` signal passing `False` (0 px) as the expansion amount; clicking the button now adds 100 px per side reliably.
- **Crash-proof AI Enhance (F3)**: runs Real-ESRGAN off the GUI thread in a subprocess with cancelable progress, a 90 s timeout, `-t 128` tiles for integrated GPUs, and an output-size safety cap; every failure falls back cleanly to Fast Lanczos mode with an explanatory message. Installed a global `sys.excepthook` that logs uncaught exceptions to `crash.log` instead of terminating the app.
- **Drag-lift & arrow-nudge lag + top-left jump glitch (F5)**: added lightweight `MoveItemsCommand` (no PNG re-encoding per move/nudge, coalesced arrow nudges), cached `ImageItem` PNG bytes, and deferred autosave while a drag is in progress so items never jump to `(0, 0)`.

### Changed

- **Enhance "Keep original size" (F4)**: added a checkbox to upscale (AI or Fast) and Lanczos-downscale back to the original dimensions for cleaner detail at the same size.
- **Toolbar button size & hotkey badges (F6)**: restored full toolbar button size and single-line labels; hotkeys now appear in tooltips and as compact corner badges without shrinking buttons.
- **Menu bar replacing upper bar (F7)**: replaced the upper capture toolbar with a clean menu bar (`Capture`, `File`, `View`, `Settings`, `Help`) plus a compact **Capture** button at the start of the tool toolbar.
- **Dedicated canvas zoom widget (F8)**: added a compact zoom overlay (`−`, editable `%`, `+`, `Fit`) anchored at the bottom-right corner of the canvas beside the scrollbars.
- **WYSIWYG Text tool redesign (F9)**: click-and-drag draws a text box and immediately enters on-canvas `QGraphicsTextItem` WYSIWYG editing with auto-sizing to fit the box (also applied to Callout and Step). Clicking outside finishes editing and deselects without creating a new text item, and new text boxes always start with the default style.

## [5.0.0] - 2026-12-25

### Changed

- **Rebranded SnagPak to Squibild** across window titles, About, desktop entries, app ID, the `squibild` command, packages (.deb, AppImage, Flatpak, Snap, Windows), README and docs. The Python package directory is now `squibild/`. The old `snagpak` command stays as an alias for one release.
- **Migration**: on first launch, existing SnagPak settings, library, undo history and captures are copied from `~/Pictures/SnagPak` (Windows: `%APPDATA%\SnagPak`) to `~/Pictures/Squibild`. The originals are not deleted or modified.
- **New icon**: the teal squirrel holding a navy camera in a teal circle, with transparent background, in every size (PNG 16-512, `.ico`, SVG).
- **Select persists**: Select stays the active tool through copy, paste, highlight, delete and clicking off a pasted image until another tool is chosen. Selecting an element switches to that element's tool.
- **Canvas**: the Canvas tool is split into **Edit Canvas** (Crop to content, Expand +100 px per side, repeatable, and custom width and height) and **New Blank Canvas** (unchanged). The canvas edge is easier to grab, with a resize cursor on hover.
- **Effects**: hovering an effect previews it; adjustable effects use live sliders with Apply and Cancel. Brightness is separate from sharpening, and a new **Contrast** tool was added. Sharpen is now **Clarity**, a two-way slider from soften to sharpen. Opacity goes down to 0%, and the strong ends of the ranges are stronger.
- **Enhance (Upscale)**: 2x or 4x with a strength slider and live before/after preview. Real-ESRGAN AI super-resolution is bundled and runs offline; it falls back to Lanczos + detail sharpening when no Vulkan GPU is available.
- **Tool hotkeys**: every toolbar tool has a single-key hotkey shown under its button (S Select, D Draw, A Arrow, L Line, R Rectangle, O Ellipse, C Callout, T Text, H Highlight, B Blur, N Step, I Insert, E Erase, F Fill, X Cut Out, K Crop, G Effects). Hotkeys can be reassigned in Settings > Hotkeys.
- **Zoom** up to 6400%, with a pixel grid at high zoom. Canvas scrollbars use a high-contrast color.
- Text, Callout and Step text size changes show live, even while the text edit box is open. Hovering a font style previews it on the text.
- Cut Out has a **With gap** / **No gap** toggle. The Draw and Erase cursor shows the brush size. Move and resize cursors are distinct, and the hovered handle is highlighted.
- Floating-object popup menus stay open while the object is selected, hide while it is moved or resized, and reappear when it is dropped.
- Each image keeps its undo history after closing and reopening the app.

### Added

- **Flip** horizontal and vertical for a selection.
- **Delete** clears a highlighted area of the flattened image, and dragging a highlighted area picks it up and moves it. Arrow keys nudge the selection or lifted piece by 1 px.
- Pasting an image larger than the canvas asks whether to expand the canvas to fit.

### Fixed

- After a capture, the editor opens again (including the .deb on GNOME Wayland, where a minimized window still reports itself as visible). Cancelling with Esc still leaves the window as it was.
- After resizing the canvas, the selection outline no longer stays at the previous canvas size.
- Desktop entries declare specification Version 1.4 again, so `desktop-file-validate` on Ubuntu 22.04 accepts them.
- The Flatpak build downloads the Real-ESRGAN zip as a declared source, because flatpak-builder builds without network access.
- The per-user `install.sh` now installs Squibild (it still referred to SnagPak files).

## [4.0.0] - 2026-12-24

### Changed

- **Rebranded SnapTray to SnagPak** across the application, Python package (`snagpak`), CLI (`snagpak`), desktop entry, Flatpak app ID (`io.github.jpalmercht_create.SnagPak`), AppImage, Debian package (`snagpak`), Windows installer/portable builds, and default capture folder (`~/Pictures/SnagPak`; existing captures in `~/Pictures/SnapTray` are never deleted or modified).
- **New SnagPak icon**: crisp 1024x1024 vibrant electric-blue angled double-screen stack inside a pure black squircle with glowing cyan rims and neon mint capture brackets, bundled directly as multi-size PNGs and Windows `.ico` with zero `QtSvg` dependency.

## [3.4.8] - 2026-12-24

### Fixed

- Linux (.deb): SnapTray failed to start on Ubuntu and other Debian-based systems because `PyQt6.QtSvg` was imported as a hard requirement, but Ubuntu's `python3-pyqt6` package does not include it (it lives in the separate `python3-pyqt6.qtsvg` package). `QtSvg` is now optional: without it, the app icon is drawn with the built-in QPainter logo and SVG imports fall back cleanly.

### Improved

- Effects > **Sharpen...** now opens a dialog with **Strength** (25% - 400%, default 150%) and **Radius** (0.5 - 5.0 px, default 2.0 px) sliders with live value labels and Apply / Cancel buttons. Sharpen uses a proper Unsharp Mask, so the effect is clearly visible on screenshots (the old Sharpen used a subtle 3x3 filter that barely changed anything). Transparency is preserved, and the previous `sharpen(factor=...)` call still works.

## [3.4.7] - 2026-12-24

### Added

- Windows 8.1, 10 and 11 support: a per-user `SnapTray-3.4.7-windows-x64-setup.exe` installer and a portable `SnapTray-3.4.7-windows-x64-portable.zip`, native Win32 screen capture, a global Print Screen / Ctrl+Shift+Print Screen hotkey, and a PyQt5 compatibility layer.
- New SnapTray logo and branding across all app icons, the system tray, the Windows `.ico` and the SVG/PNG assets, and the README.

### Fixed

- Windows: single-instance IPC delivery, so launching SnapTray again forwards the command to the running instance.
- Windows: `SnapTray.exe --version` no longer fails in the windowed build when no console streams are attached.

## [3.4.6] - 2026-12-24

### Fixed

- GNOME Wayland: pressing Esc (or right-click) to cancel a capture no longer reopens SnapTray when its window was minimized. On Wayland a minimized window still reports itself as visible and not minimized, so SnapTray hid it for the capture and showed it again on cancel, which mapped a new, unminimized window. On Wayland, SnapTray now leaves its window untouched when it is not the focused window, so a minimized window stays minimized and a window in the background stays in the background.

## [3.4.5] - 2026-12-24

### Added

- Right-click Bring to Front / Send to Back for floating elements, with Undo/Redo.
- 2x12 Quick Access tray: the 24 most recent captures in 2 rows of 12, auto-fit thumbnails, no horizontal scrolling.
- New Blank Canvas toggle in the Canvas editor bar (1280 x 720 white by default, transparent or custom background color, size presets).
- Step numbering styles dropdown, first on the left of the Step toolbar (1, 2, 3; A, B, C; a, b, c; I, II, III; i, ii, iii), respected by Reset Step Counter.
- Curved Text with draggable two-point Bezier handles matching curved arrows, and Character Size Taper (-100% to +100%), synced in the Text editor toolbar and the Text floating edit box.

### Fixed

- Undo for curved text bend-handle drags.
- CI: the test suite no longer segfaults during session-fixture teardown on Python 3.12 after all tests pass (test-only change).

## [3.4.4] - 2026-12-24

### Added

- Right-click Bring to Front / Send to Back for floating elements, with Undo/Redo.
- 2x12 Quick Access tray: the 24 most recent captures in 2 rows of 12, auto-fit thumbnails, no horizontal scrolling.
- New Blank Canvas toggle in the Canvas editor bar (1280 x 720 white by default, transparent or custom background color, size presets).
- Step numbering styles dropdown, first on the left of the Step toolbar (1, 2, 3; A, B, C; a, b, c; I, II, III; i, ii, iii), respected by Reset Step Counter.
- Curved Text with draggable two-point Bezier handles matching curved arrows, and Character Size Taper (-100% to +100%), synced in the Text editor toolbar and the Text floating edit box.

### Fixed

- Undo for curved text bend-handle drags.

## [3.4.3] - 2026-12-23

### Fixed

- Desktop entry compatibility: packaging/snaptray.desktop now declares desktop-entry specification Version=1.4 instead of 1.5, so desktop-file-validate on Ubuntu 22.04 accepts it and the release build on Ubuntu 22.04 succeeds.

## [3.4.2] - 2026-12-23

### Added

- Flatpak build and Flathub metadata under the app ID io.github.jpalmercht_create.SnapTray, on the Freedesktop 25.08 runtime with pinned PyQt6 and Pillow wheels for x86_64 and aarch64.
- Store screenshots for the Flathub listing in docs/screenshots/.

### Fixed

- First screenshot capture inside the Flatpak sandbox on GNOME Wayland: SnapTray asks for screenshot permission while its window is still focused so GNOME can show its one-time "Allow" dialog, then hides and takes the clean capture. The .deb, AppImage and source installs are unchanged.

## [3.4.1] - 2026-12-23

### Added

- `Text` field in the Editor toolbar for Callouts.
- Bold, Italic and Underline for Callouts and Steps, in both the floating text edit box and the Editor toolbar.

### Fixed

- Floating Free Draw drawings can now be selected by clicking or hovering inside their bounding box, then moved or resized with the box handles.
- Changing font color (or any control) in the floating text edit box while editing Callout or Step text keeps the inline text box and the floating edit box open together; they close only when you click off both.
- While an element is selected, its floating edit box stays pinned to it until deselected; hovering over another element opens that element's box only when nothing is selected.
- GitHub Actions CI installs `desktop-file-utils` so the desktop entry check passes.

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
