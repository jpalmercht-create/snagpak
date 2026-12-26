#!/usr/bin/env bash
# Squibild per-user installer for Debian/Ubuntu/Mint/Pop!_OS, Fedora, Arch and openSUSE.
# No root required (except optional system dependency packages).
#
#   ./install.sh                 install using the system python3 (needs PyQt6 + Pillow)
#   ./install.sh --venv          create ./.venv and pip-install PyQt6 + Pillow into it
#   ./install.sh --bind-print    also bind Print Screen to Squibild in GNOME (Wayland)
#   ./install.sh --uninstall     remove the launcher, desktop entry, icons and metainfo
#                                (your captures in ~/Pictures/Squibild are kept)
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
APP_ID="io.github.jpalmercht_create.Squibild"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="$HOME/.local/share/applications"
ICON_SVG="$HOME/.local/share/icons/hicolor/scalable/apps/squibild.svg"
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
  rm -f "$BIN_DIR/squibild" "$BIN_DIR/snagpak" "$APPS_DIR/squibild.desktop" "$APPS_DIR/snagpak.desktop" "$ICON_SVG" \
        "$ICON_PNG_DIR/squibild.png" "$ICON_PNG_DIR/snagpak.png" "$META_DIR/$APP_ID.metainfo.xml" \
        "$META_DIR/io.github.jpalmercht_create.SnagPak.metainfo.xml" "$HOME/.local/share/icons/hicolor/scalable/apps/snagpak.svg"
  refresh_caches
  echo "Squibild launcher, desktop entry and icons removed."
  echo "Your captures in $HOME/Pictures/Squibild were kept (older SnagPak captures in $HOME/Pictures/SnagPak are kept too)."
  if [[ -d "$VENV" ]]; then
    echo "The virtualenv $VENV was kept; delete it with:  rm -rf \"$VENV\""
  fi
  if command -v gsettings >/dev/null 2>&1 && \
     gsettings get org.gnome.settings-daemon.plugins.media-keys custom-keybindings 2>/dev/null | grep -Eq 'squibild|snagpak'; then
    echo "Note: the GNOME Print Screen custom shortcut for Squibild is still registered."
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
    echo "Or let Squibild install PyQt6 + Pillow into a private virtualenv:" >&2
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
  echo "Note: PyQt6.QtDBus is not installed; Squibild will use gnome-screenshot, grim, spectacle"
  echo "      or Qt instead of the XDG Desktop Portal for captures."
fi

# ---------------------------------------------------------------- files
mkdir -p "$BIN_DIR" "$APPS_DIR" "$(dirname "$ICON_SVG")" "$ICON_PNG_DIR" "$META_DIR" "$HOME/Pictures/Squibild"

cat > "$BIN_DIR/squibild" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="$HERE\${PYTHONPATH:+:\$PYTHONPATH}"
exec "$PY" -m squibild "\$@"
EOF
chmod +x "$BIN_DIR/squibild"
# Compatibility alias for one release.
ln -sf squibild "$BIN_DIR/snagpak"

cp "$HERE/assets/squibild.svg" "$ICON_SVG"
cp "$HERE/assets/squibild-256.png" "$ICON_PNG_DIR/squibild.png"
# install.sh installs squibild.desktop, so point <launchable> at that desktop file.
sed -e 's|<launchable type="desktop-id">io.github.jpalmercht_create.Squibild.desktop</launchable>|<launchable type="desktop-id">squibild.desktop</launchable>|' \
    "$HERE/packaging/$APP_ID.metainfo.xml" > "$META_DIR/$APP_ID.metainfo.xml"

# Use absolute paths so the launcher works even when ~/.local/bin is not on PATH.
sed -e "s|^Exec=squibild|Exec=$BIN_DIR/squibild|" "$HERE/packaging/squibild.desktop" \
  > "$APPS_DIR/squibild.desktop"
# Remove leftovers from an earlier per-user SnagPak install.
rm -f "$APPS_DIR/snagpak.desktop" "$HOME/.local/share/icons/hicolor/scalable/apps/snagpak.svg" \
      "$ICON_PNG_DIR/snagpak.png" "$META_DIR/io.github.jpalmercht_create.SnagPak.metainfo.xml"
refresh_caches

if [[ "$BIND_PRINT" == "1" ]]; then
  PYTHONPATH="$HERE" "$PY" -c "from squibild.config import configure_gnome_print_screen; ok, msg = configure_gnome_print_screen(command='$BIN_DIR/squibild --capture region'); print(msg)"
else
  echo "Tip: to make Print Screen launch Squibild globally on GNOME Wayland, run:"
  echo "  ./install.sh --bind-print   (or click 'Bind in GNOME (Wayland)' in Squibild Settings)"
fi

echo "Installed Squibild $("$PY" -c 'import sys; sys.path.insert(0, "'"$HERE"'"); import squibild; print(squibild.__version__)')."
echo "Launch 'Squibild' from the app grid, or run: $BIN_DIR/squibild"
case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) echo "($BIN_DIR is not on your PATH; add it or use the full path above.)" ;;
esac
