# Changelog

All notable changes to Squibild are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses [Semantic Versioning](https://semver.org/).

## [5.0.6] - 2026-12-26

### Added

- **Squibild squirrel logo in the app**: a compact brand header with the teal squirrel logo and a bold **Squibild** wordmark now sits at the very top of the Library sidebar, above the Back to Editor button.
- **Empty Editor state**: when no image is open, the Editor shows a centered, faded squirrel logo with the hint "Press Print Screen to capture, or open an image" (it names your configured capture shortcut if you changed it). The hint disappears as soon as an image is opened and never intercepts clicks or drag-and-drop.
- **Snap Store listing metadata**: the snap now declares the title **Squibild**, the teal squirrel icon, and website, source code, issues and contact links to the GitHub repository, so the store page shows the Squibild icon and name.
- **Back to Editor button in the Library sidebar**: a prominent **Back to Editor** button (with the Editor icon) now sits at the top of the Library sidebar, so switching back to the Editor is always one click away, including while a folder is open. The View > Editor menu item is unchanged. If no image is open in the Editor, the button still switches to the Editor and loads the most recent capture, or shows the Editor's empty state when the Library is empty.

### Fixed

- **Expand (+100 px) ignored the anchor**: Expand always added 100 px on all four sides, so choosing an anchor such as top-right appeared to do nothing. Expand now keeps the image pinned to the selected anchor. It still grows the canvas by 200 px in width and height, but puts the padding on the opposite sides: top-right adds 200 px on the left and 200 px on the bottom, center adds 100 px on each side, top-center adds 100 px left, 100 px right and 200 px bottom, and so on.
- **Anchor choice reset to center**: after Expand or Apply, the Edit Canvas anchor jumped back to center. The selected anchor is now kept.
- **No feedback when choosing an anchor**: clicking an anchor now briefly (about 1.5 s) shows a dashed outline of the expanded canvas, arrows pointing toward the sides that will grow, and a marker on the anchor point. The status bar also says, for example, "Anchor: top-right. Expand and Custom Size will grow the canvas away from this corner". Custom Size Apply still uses the anchor. When padding values are entered, they are applied exactly as typed, and the hint says so.
- **Cut Out with gap ignored the edge style**: with **With gap** selected, Cut Out always left a straight-edged gap, even when Saw Tooth, Wave Edge, Torn Paper, or Blurred Edges was chosen. Both edges of the gap now follow the selected edge style, matching the No gap look. The two edges use the same profile offset by the gap width, so the gap keeps a consistent width. With Blurred Edges, both edges facing the gap are softened.

## [5.0.5] - 2026-12-26

### Fixed

- **Stacked Enhance on a selected element**: running Fast Enhance on a selected image after an earlier AI Enhance failed with `AttributeError: module 'squibild.effects' has no attribute 'enhance_image'`. The 5.0.4 selected-element Fast path called a function name that does not exist; it now calls `effects.enhance_upscale`, so Enhance methods can be applied repeatedly to the same element (AI then Fast, Fast then AI, at 2x or 4x, with Keep original size on or off).

### Changed

- **Select tool stays active for multi-select**: clicking a floating element still switches to that element's tool, except when Ctrl or Shift is held during the click. Then the Select tool stays active, so several elements can be selected without re-clicking Select. Ctrl/Shift+click on an element while another tool is active toggles that element into the multi-selection and returns to Select. Select also stays active while 2 or more elements are selected (including a group).

## [5.0.4] - 2026-12-26

### Added

- **Crop to Selection (G1)**: right-clicking a Select (marquee) box now offers **Crop to Selection** next to Copy and Paste, cropping the canvas to the marquee rect in a single undo step while keeping floating elements in place relative to the image and removing elements fully outside.
- **WYSIWYG curved-text editing (G7)**: typing edits curved text directly on the curve with a blinking caret and selection highlight—no separate straight-box editor—while keeping the orange curve handles visible and draggable during selection and editing.
- **Group / Ungroup floating objects (G9)**: Shift+click or Ctrl+click builds a multi-selection; right-clicking 2+ selected objects offers **Group** (Ctrl+G) to lock their relative positions (clicking any member selects the whole group, and move, nudge, and delete act on all of them), and right-clicking a grouped object offers **Ungroup** (Ctrl+Shift+G). Groups persist across save, history, undo/redo, and copy/paste.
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

- **Squibild 5.0.0**: new name across window titles, About, desktop entries, app ID, the `squibild` command, packages (.deb, AppImage, Flatpak, Snap, Windows), README and docs. The Python package directory is `squibild/`, and the library folder is `~/Pictures/Squibild`.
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