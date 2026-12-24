<p align="center">
  <img src="assets/snaptray-256.png" alt="SnapTray logo" width="128">
</p>

# SnapTray

**Capture, annotate and organize screenshots on Linux and Windows.** SnapTray is a free, open-source (MIT) screen capture tool with a full annotation editor and a built-in capture library. It is written in Python with Qt (PyQt6 on Linux, PyQt5 on Windows) and Pillow, works on **Linux (Wayland and X11)** and on **Windows 8.1, 10 and 11**.

![SnapTray editor with the Insert tool](screenshots/editor_v3_4_insert.png)

| Built-in stamp library | Vertical Cut Out |
| --- | --- |
| ![Stamp library](screenshots/insert_library_dialog.png) | ![Vertical Cut Out](screenshots/cutout_vertical_view.png) |

![Capture library with the sidebar on the right](screenshots/library_view.png)

## Features

- **Instant region capture.** Press <kbd>Print Screen</kbd>, click and drag a box, and release: the region is captured as soon as you let go of the mouse. No extra Capture button. Press <kbd>Esc</kbd> or right-click to cancel.
- **Print Screen by default.** <kbd>Print Screen</kbd> is the capture key inside SnapTray, and on GNOME you can bind it globally with one command or from Settings.
- **Wayland-native capture** through the XDG Desktop Portal, with fallbacks to `gnome-screenshot`, `grim`, `spectacle` and Qt.
- **Transparent canvas.** Expanding the canvas adds transparent space (shown over a checkerboard), and copying to the clipboard keeps the alpha channel, so transparency survives when you paste into documents.
- **Floating objects with hover edit boxes.** Hover over or click any object you drew to select it and open its edit box. The toolbar and the editor bar switch to that object's tool. The first click on empty canvas deselects.
- **Arrows and lines.** Color, thickness, shadow, start and end caps (None, Open Arrow, Filled, Stealth, Circle, Diamond, Square), solid, dashed or dotted lines, and curved arrows shaped with two draggable control points.
- **Shapes and ellipses.** Stroke color, fill or transparent center, thickness, solid/dashed/dotted borders, shadow, and switching the shape in place.
- **Callouts.** Rectangle, rounded, circle and oval callouts with a draggable tail. Double-click to edit the text while the font edit box stays open beside it.
- **Steps.** Numbered or lettered badges in several shapes. Double-click to change the label, and edit the text from the editor bar's **Text** field too.
- **Text** with font family, size, color, bold, italic, underline, outline color and thickness, and shadow.
- **Free Draw** in two modes: *Float Draw* (an editable, movable object) and *Flat Draw* (painted straight onto the image), with Smooth, Chalk/Pencil, Spray Paint (Fine) and Spray Paint (Heavy) textures.
- **Eraser** with circle or square shape and adjustable size. It erases to transparency by default, or to a color you choose, and only affects flattened pixels.
- **Highlighter** (color and opacity), **Blur** (Gaussian, Pixelate, Box Blur) and **Fill** (flood fill, including transparent areas, with custom colors).
- **Cut Out** instead of crop: make a horizontal or vertical cut with two clicks to remove a band across the whole image, with Smooth, Blurred Edges, Saw Tooth, Wave Edge or Torn Paper edges.
- **Effects** for the whole image or a single selected item: color filters, greyscale, invert, sharpen, rotate, opacity, drop shadow, border and torn edge.
- **Insert**: 55 original built-in transparent stamps in six categories, or import your own PNG, SVG, WebP or JPG. Inserted images can be resized, recolored and made more or less opaque.
- **Select box.** Drag a persistent selection box, resize it by its handles, then right-click to copy the flattened area and right-click to paste it elsewhere as a movable layer.
- **Library sidebar on the right**, open by default, organized by Dates, Folders and Tags. Captures are saved as real PNG files in `~/Pictures/SnapTray`, with subfolders that mirror the folders in the app.
- **Sticky settings.** Each tool remembers the settings you last used.

## Install

### Windows 8.1 / 10 / 11 (installer or portable)

Download one of these from the [Releases](https://github.com/jpalmercht-create/snaptray/releases) page:

- `SnapTray-3.4.8-windows-x64-setup.exe`: a per-user installer. Run it and follow the prompts; it does not need administrator rights. Start SnapTray from the Start menu or the desktop shortcut.
- `SnapTray-3.4.8-windows-x64-portable.zip`: a portable build. Extract the zip anywhere and run `SnapTray\SnapTray.exe`.

On Windows, <kbd>Print Screen</kbd> (or <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>Print Screen</kbd>) starts a region capture globally, and captures are saved in `%USERPROFILE%\Pictures\SnapTray`.

### Debian / Ubuntu / Linux Mint / Pop!_OS (.deb)

Download `snaptray_3.4.8_all.deb` from the [Releases](https://github.com/jpalmercht-create/snaptray/releases) page, then:

```bash
sudo apt install ./snaptray_3.4.8_all.deb
snaptray
```

To remove it: `sudo apt remove snaptray`

### AppImage (portable, any distribution, no installation)

Download `SnapTray-3.4.8-x86_64.AppImage` from the [Releases](https://github.com/jpalmercht-create/snaptray/releases) page. It bundles Python, PyQt6 and Pillow, so nothing else needs to be installed. Then:

```bash
chmod +x SnapTray-3.4.8-x86_64.AppImage
./SnapTray-3.4.8-x86_64.AppImage
```

If it does not start and complains about `libfuse.so.2` (newer Ubuntu releases no longer install FUSE 2 by default), either install it with `sudo apt install libfuse2t64` (or `libfuse2` on older releases) or run the AppImage without FUSE:

```bash
./SnapTray-3.4.8-x86_64.AppImage --appimage-extract-and-run
```

Keep the `.AppImage` file in a permanent place (for example `~/Applications`), because the **Bind in GNOME (Wayland)** button in Settings points the Print Screen shortcut at the AppImage file itself. To remove it, just delete the file.

To build the AppImage yourself: `python3 scripts/build_appimage.py` (writes `SnapTray-<version>-x86_64.AppImage` and updates `SHA256SUMS.txt` in `an output folder (default `/workspace/snaptray-release`), or pass `--out DIR`).

### Universal installer (Ubuntu, Fedora, Arch, openSUSE and others)

Download and extract `snaptray-3.4.8-linux.tar.gz` from the [Releases](https://github.com/jpalmercht-create/snaptray/releases) page, then:

```bash
tar -xzf snaptray-3.4.8-linux.tar.gz
cd snaptray
./install.sh --venv
~/.local/bin/snaptray
```

`--venv` installs PyQt6 and Pillow into a private virtualenv inside the extracted folder, so it works the same on every distribution. If you prefer your distribution's packages, install them and run `./install.sh` without `--venv`:

| Distribution | Dependencies |
| --- | --- |
| Debian / Ubuntu / Mint / Pop!_OS | `sudo apt install python3 python3-venv python3-pyqt6 python3-pyqt6.qtdbus python3-pil` |
| Fedora | `sudo dnf install python3 python3-pyqt6 python3-pillow` |
| Arch Linux / Manjaro | `sudo pacman -S python python-pyqt6 python-pillow` |
| openSUSE | `sudo zypper install python3 python313-PyQt6 python313-Pillow` (names may carry your Python version) |

The installer adds `~/.local/bin/snaptray`, an app-grid entry, the app icon and AppStream metadata, and creates `~/Pictures/SnapTray`. Keep the extracted folder where it is, because the launcher runs the code from it.

### Run from source

```bash
git clone https://github.com/jpalmercht-create/snaptray.git
cd snaptray
python3 -m venv .venv
.venv/bin/pip install .
.venv/bin/snaptray
```

Or, with the system packages installed: `python3 -m snaptray`

### Bind Print Screen globally (GNOME Wayland)

```bash
./install.sh --bind-print
```

This registers a GNOME custom shortcut so <kbd>Print Screen</kbd> starts a SnapTray region capture. You can also click **Bind in GNOME (Wayland)** in SnapTray's Settings. On other desktops, add a custom shortcut that runs `snaptray --capture region`.

### Uninstall the per-user install

```bash
./install.sh --uninstall
```

This removes the launcher, desktop entry and icons. Your captures in `~/Pictures/SnapTray` are kept.

## Wayland and X11

- **Wayland:** Wayland does not let applications read the screen directly, so SnapTray asks the XDG Desktop Portal for a silent full-screen grab and then shows its own selection overlay. Install `xdg-desktop-portal` and the portal backend for your desktop (`xdg-desktop-portal-gnome`, `-kde`, `-wlr`, ...). If the portal is unavailable, SnapTray falls back to `gnome-screenshot`, `grim` (wlroots compositors such as Sway) or `spectacle` (KDE).
- **X11:** SnapTray uses the portal when available and otherwise grabs the screen directly through Qt, or uses `gnome-screenshot` / `spectacle`.
- Window capture uses the desktop's own window picker through the portal where supported.

## Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| <kbd>Print Screen</kbd> | Capture a region (configurable in Settings) |
| <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>W</kbd> | Capture a window |
| <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>F</kbd> | Capture the full screen |
| <kbd>V</kbd> | Select |
| <kbd>P</kbd> | Draw |
| <kbd>K</kbd> | Erase |
| <kbd>A</kbd> | Arrow |
| <kbd>L</kbd> | Line |
| <kbd>R</kbd> | Shape |
| <kbd>E</kbd> | Ellipse |
| <kbd>C</kbd> | Callout |
| <kbd>T</kbd> | Text |
| <kbd>H</kbd> | Highlight |
| <kbd>B</kbd> | Blur |
| <kbd>N</kbd> | Step |
| <kbd>G</kbd> | Fill |
| <kbd>X</kbd> | Cut Out |
| <kbd>I</kbd> | Insert |
| <kbd>Ctrl</kbd>+<kbd>Z</kbd> / <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>Z</kbd> | Undo / Redo |
| <kbd>Ctrl</kbd>+<kbd>C</kbd> / <kbd>Ctrl</kbd>+<kbd>V</kbd> | Copy / paste the selection |
| <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>C</kbd> | Copy the image to the clipboard |
| <kbd>Ctrl</kbd>+<kbd>S</kbd> | Save / export |
| <kbd>Delete</kbd> | Delete the selected object |
| <kbd>Esc</kbd> | Cancel the current action or capture |

## Command line

```bash
snaptray                       # open the editor
snaptray --capture region      # start a region capture
snaptray --capture window
snaptray --capture fullscreen
snaptray --library             # open the Library view
snaptray --version
```

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md). To run the tests:

```bash
QT_QPA_PLATFORM=offscreen python -m pytest -q tests
```

## License

SnapTray's code and artwork, including the app icon and the built-in stamps, are original work released under the [MIT License](LICENSE). Copyright (c) 2026 Joseph Palmer.
