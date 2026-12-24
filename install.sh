#!/usr/bin/env bash
# SnapTray per-user installer for Debian/Ubuntu/Mint/Pop!_OS, Fedora, Arch and openSUSE.
# No root required (except optional system dependency packages).
#
#   ./install.sh                 install using the system python3 (needs PyQt6 + Pillow)
#   ./install.sh --venv          create ./.venv and pip-install PyQt6 + Pillow into it
#   ./install.sh --bind-print    also bind Print Screen to SnapTray in GNOME (Wayland)
#   ./install.sh --uninstall     remove the launcher, desktop entry, icons and metainfo
#                                (your captures in ~/Pictures/SnapTray are kept)
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
APP_ID="io.github.jpalmercht_create.SnapTray"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="$HOME/.local/share/applications"
ICON_SVG="$HOME/.local/share/icons/hicolor/scalable/apps/snaptray.svg"
ICON_PNG_DIR="$HOME/.local/share/icons/hicolor/256x256/apps"
META_DIR="$HOME/.local/share/metainfo"
VENV="$HERE/.venv"

USE_VENV=0
BIND_PRINT=0
UNINSTALL=0
for arg in "$@"; do
  case "$arg" in
    --venv) USE_VENV=1 ;;
    --bind-print|--bind-print-screen) BIND_PRINT=1 ;;
    --uninstall) UNINSTALL=1 ;;
    -h|--help)
      sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'
      exit 0 ;;
    *) echo "Unknown option: $arg (try --help)" >&2; exit 2 ;;
  esac
done

refresh_caches() {
  command -v update-desktop-database >/dev/null 2>&1 && \
    update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
  command -v gtk-update-icon-cache >/dev/null 2>&1 && \
    gtk-update-icon-cache -q -t "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
}

if [[ "$UNINSTALL" == "1" ]]; then
  rm -f "$BIN_DIR/snaptray" "$APPS_DIR/snaptray.desktop" "$ICON_SVG" \
        "$ICON_PNG_DIR/snaptray.png" "$META_DIR/$APP_ID.metainfo.xml"
  refresh_caches
  echo "SnapTray launcher, desktop entry and icons removed."
  echo "Your captures in $HOME/Pictures/SnapTray were kept."
  if [[ -d "$VENV" ]]; then
    echo "The virtualenv $VENV was kept; delete it with:  rm -rf \"$VENV\""
  fi
  if command -v gsettings >/dev/null 2>&1 && \
     gsettings get org.gnome.settings-daemon.plugins.media-keys custom-keybindings 2>/dev/null | grep -q snaptray; then
    echo "Note: the GNOME Print Screen custom shortcut for SnapTray is still registered."
    echo "Remove it in Settings > Keyboard > Custom Shortcuts if you no longer need it."
  fi
  exit 0
fi

# ---------------------------------------------------------------- distro detection
distro_hint() {
  local id="" like=""
  if [[ -r /etc/os-release ]]; then
    # shellcheck disable=SC1091
    . /etc/os-release
    id="${ID:-}"; like="${ID_LIKE:-}"
  fi
  local family="$id $like"
  if command -v apt-get >/dev/null 2>&1 || [[ "$family" =~ (debian|ubuntu) ]]; then
    echo "sudo apt install python3 python3-venv python3-pyqt6 python3-pyqt6.qtdbus python3-pil"
  elif command -v dnf >/dev/null 2>&1 || [[ "$family" =~ (fedora|rhel) ]]; then
    echo "sudo dnf install python3 python3-pyqt6 python3-pillow"
  elif command -v pacman >/dev/null 2>&1 || [[ "$family" =~ arch ]]; then
    echo "sudo pacman -S python python-pyqt6 python-pillow"
  elif command -v zypper >/dev/null 2>&1 || [[ "$family" =~ (suse|opensuse) ]]; then
    echo "sudo zypper install python3 python313-PyQt6 python313-Pillow   # package names may carry your Python version"
  else
    echo "install Python 3.10+, PyQt6 and Pillow with your distribution's package manager, or rerun with --venv"
  fi
}

fail_deps() {
  echo "$1" >&2
  echo "Install the dependencies for your distribution:" >&2
  echo "  $(distro_hint)" >&2
  if [[ "$USE_VENV" != "1" ]]; then
    echo "Or let SnapTray install PyQt6 + Pillow into a private virtualenv:" >&2
    echo "  ./install.sh --venv" >&2
  fi
  exit 1
}

command -v python3 >/dev/null 2>&1 || fail_deps "python3 was not found."
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
  || fail_deps "Python 3.10 or newer is required (found $(python3 -V 2>&1))."

PY=python3
if [[ "$USE_VENV" == "1" ]]; then
  if [[ ! -x "$VENV/bin/python" ]]; then
    python3 -m venv "$VENV" 2>/dev/null \
      || fail_deps "Could not create a virtualenv (the Python venv module or ensurepip is missing)."
  fi
  if ! "$VENV/bin/python" -m pip --version >/dev/null 2>&1; then
    "$VENV/bin/python" -m ensurepip --upgrade >/dev/null 2>&1 \
      || fail_deps "pip is not available inside the virtualenv."
  fi
  echo "Installing PyQt6 and Pillow into $VENV ..."
  "$VENV/bin/python" -m pip install -q --upgrade pip >/dev/null 2>&1 || true
  "$VENV/bin/python" -m pip install -q -r "$HERE/requirements.txt" \
    || fail_deps "pip could not install PyQt6 and Pillow."
  PY="$VENV/bin/python"
elif [[ -x "$VENV/bin/python" ]] && "$VENV/bin/python" -c "import PyQt6.QtWidgets, PIL" 2>/dev/null; then
  # Reuse a virtualenv created by an earlier --venv install.
  PY="$VENV/bin/python"
fi

"$PY" -c "import PyQt6.QtWidgets, PIL" 2>/dev/null \
  || fail_deps "PyQt6 and/or Pillow were not found for $PY."
if ! "$PY" -c "import PyQt6.QtDBus" 2>/dev/null; then
  echo "Note: PyQt6.QtDBus is not installed; SnapTray will use gnome-screenshot, grim, spectacle"
  echo "      or Qt instead of the XDG Desktop Portal for captures."
fi

# ---------------------------------------------------------------- files
mkdir -p "$BIN_DIR" "$APPS_DIR" "$(dirname "$ICON_SVG")" "$ICON_PNG_DIR" "$META_DIR" "$HOME/Pictures/SnapTray"

cat > "$BIN_DIR/snaptray" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="$HERE\${PYTHONPATH:+:\$PYTHONPATH}"
exec "$PY" -m snaptray "\$@"
EOF
chmod +x "$BIN_DIR/snaptray"

cp "$HERE/assets/snaptray.svg" "$ICON_SVG"
cp "$HERE/assets/snaptray-256.png" "$ICON_PNG_DIR/snaptray.png"
# install.sh installs snaptray.desktop, so point <launchable> at that desktop file.
sed -e 's|<launchable type="desktop-id">io.github.jpalmercht_create.SnapTray.desktop</launchable>|<launchable type="desktop-id">snaptray.desktop</launchable>|' \
    "$HERE/packaging/$APP_ID.metainfo.xml" > "$META_DIR/$APP_ID.metainfo.xml"

# Use absolute paths so the launcher works even when ~/.local/bin is not on PATH.
sed -e "s|^Exec=snaptray|Exec=$BIN_DIR/snaptray|" "$HERE/packaging/snaptray.desktop" \
  > "$APPS_DIR/snaptray.desktop"
refresh_caches

if [[ "$BIND_PRINT" == "1" ]]; then
  PYTHONPATH="$HERE" "$PY" -c "from snaptray.config import configure_gnome_print_screen; ok, msg = configure_gnome_print_screen(command='$BIN_DIR/snaptray --capture region'); print(msg)"
else
  echo "Tip: to make Print Screen launch SnapTray globally on GNOME Wayland, run:"
  echo "  ./install.sh --bind-print   (or click 'Bind in GNOME (Wayland)' in SnapTray Settings)"
fi

echo "Installed SnapTray $("$PY" -c 'import sys; sys.path.insert(0, "'"$HERE"'"); import snaptray; print(snaptray.__version__)')."
echo "Launch 'SnapTray' from the app grid, or run: $BIN_DIR/snaptray"
case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) echo "($BIN_DIR is not on your PATH; add it or use the full path above.)" ;;
esac
