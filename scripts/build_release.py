#!/usr/bin/env python3
"""Build Squibild release artifacts: .deb, source tarball and SHA256SUMS.txt.

    python3 scripts/build_release.py [--out /workspace/squibild-release]

Produces:
  squibild_<version>_all.deb      /usr/bin/squibild (+ snagpak alias), /usr/lib/squibild/,
                                  desktop, icons, metainfo, doc, bundled Real-ESRGAN
  squibild-<version>-linux.tar.gz source tree under squibild/ (without .venv, caches)
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCLUDE_NAMES = {".venv", "__pycache__", ".pytest_cache", ".git", "realesrgan"}


def version() -> str:
    for line in (ROOT / "squibild" / "__init__.py").read_text().splitlines():
        if line.startswith("__version__"):
            return line.split("=", 1)[1].strip().strip('"\'')
    raise SystemExit("version not found")


LAUNCHER = """#!/bin/sh
# Squibild launcher (Debian/Ubuntu package)
export PYTHONPATH="/usr/lib/squibild${PYTHONPATH:+:$PYTHONPATH}"
if [ -d /usr/lib/squibild/realesrgan ]; then
  export SQUIBILD_REALESRGAN_DIR=/usr/lib/squibild/realesrgan
fi
if ! python3 -c "import PyQt6.QtWidgets, PIL" >/dev/null 2>&1; then
  echo "Squibild: PyQt6 and/or Pillow are missing. Install them with:" >&2
  echo "  sudo apt install python3-pyqt6 python3-pil" >&2
  exit 1
fi
exec python3 -m squibild "$@"
"""

POSTINST = """#!/bin/sh
set -e
if [ "$1" = "configure" ]; then
  command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q /usr/share/applications || true
  command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q -t /usr/share/icons/hicolor || true
fi
exit 0
"""

POSTRM = """#!/bin/sh
set -e
if [ "$1" = "remove" ] || [ "$1" = "purge" ]; then
  command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database -q /usr/share/applications || true
  command -v gtk-update-icon-cache >/dev/null 2>&1 && gtk-update-icon-cache -q -t /usr/share/icons/hicolor || true
fi
exit 0
"""


def ignore(_dir, names):
    return [n for n in names if n in EXCLUDE_NAMES or n.endswith(".pyc")]


def stage_realesrgan(dest: Path) -> None:
    """Fetch Real-ESRGAN at build time into dest (offline AI Enhance)."""
    subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "fetch_realesrgan.py"),
         "--platform", "linux", "--dest", str(dest)],
        check=True,
    )


def build_deb(ver: str, out: Path) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="squibild-deb-"))
    root = tmp / f"squibild_{ver}_all"
    (root / "DEBIAN").mkdir(parents=True)
    (root / "usr/bin").mkdir(parents=True)
    (root / "usr/lib/squibild").mkdir(parents=True)
    shutil.copytree(ROOT / "squibild", root / "usr/lib/squibild/squibild", ignore=ignore)
    stage_realesrgan(root / "usr/lib/squibild/realesrgan")
    launcher = root / "usr/bin/squibild"
    launcher.write_text(LAUNCHER)
    launcher.chmod(0o755)
    alias = root / "usr/bin/snagpak"
    alias.write_text("#!/bin/sh\nexec squibild \"$@\"\n")
    alias.chmod(0o755)
    apps = root / "usr/share/applications"
    apps.mkdir(parents=True)
    shutil.copy2(ROOT / "packaging/squibild.desktop", apps / "squibild.desktop")
    for size in (16, 24, 32, 48, 64, 128, 256, 512):
        d = root / f"usr/share/icons/hicolor/{size}x{size}/apps"
        d.mkdir(parents=True)
        shutil.copy2(ROOT / f"assets/squibild-{size}.png", d / "squibild.png")
    d = root / "usr/share/icons/hicolor/scalable/apps"
    d.mkdir(parents=True)
    shutil.copy2(ROOT / "assets/squibild.svg", d / "squibild.svg")
    d = root / "usr/share/metainfo"
    d.mkdir(parents=True)
    meta = (ROOT / "packaging/io.github.jpalmercht_create.Squibild.metainfo.xml").read_text()
    meta = meta.replace(
        '<launchable type="desktop-id">io.github.jpalmercht_create.Squibild.desktop</launchable>',
        '<launchable type="desktop-id">squibild.desktop</launchable>',
    )
    (d / "io.github.jpalmercht_create.Squibild.metainfo.xml").write_text(meta)
    doc = root / "usr/share/doc/squibild"
    doc.mkdir(parents=True)
    with gzip.GzipFile(doc / "changelog.gz", "wb", mtime=0) as gz:
        gz.write((ROOT / "CHANGELOG.md").read_bytes())
    shutil.copy2(ROOT / "LICENSE", doc / "copyright")
    # Real-ESRGAN licenses
    esr = root / "usr/lib/squibild/realesrgan"
    for name in ("LICENSE-ncnn-vulkan.txt", "LICENSE-models-BSD-3.txt"):
        if (esr / name).is_file():
            shutil.copy2(esr / name, doc / name)
    installed_kb = sum(p.stat().st_size for p in root.rglob("*") if p.is_file()) // 1024
    control = f"""Package: squibild
Version: {ver}
Section: graphics
Priority: optional
Architecture: amd64
Depends: python3 (>= 3.10), python3-pyqt6, python3-pil
Recommends: python3-pyqt6.qtsvg
Provides: snagpak
Replaces: snagpak
Conflicts: snagpak
Installed-Size: {installed_kb}
Maintainer: Joseph Palmer
Description: Capture, annotate and organize screenshots on Linux
 Squibild (formerly SnagPak) is an open-source screen capture tool with a full
 annotation editor and a built-in capture library, for Wayland and X11 desktops.
 Includes offline AI Enhance via bundled Real-ESRGAN-ncnn-vulkan (~45 MiB).
"""
    (root / "DEBIAN/control").write_text(control)
    for name, text in (("postinst", POSTINST), ("postrm", POSTRM)):
        p = root / "DEBIAN" / name
        p.write_text(text)
        p.chmod(0o755)
    for p in root.rglob("*"):
        if p.is_dir():
            p.chmod(0o755)
    deb = out / f"squibild_{ver}_amd64.deb"
    subprocess.run(["dpkg-deb", "--root-owner-group", "-Zxz", "--build", str(root), str(deb)],
                   check=True, stdout=subprocess.DEVNULL)
    shutil.rmtree(tmp)
    return deb


def build_tarball(ver: str, out: Path) -> Path:
    tar_path = out / f"squibild-{ver}-linux.tar.gz"
    stage = Path(tempfile.mkdtemp(prefix="squibild-tar-"))
    shutil.copytree(ROOT, stage / "squibild", ignore=ignore)
    with tarfile.open(tar_path, "w:gz") as tf:
        tf.add(stage / "squibild", arcname="squibild")
    shutil.rmtree(stage)
    return tar_path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/workspace/squibild-release")
    args = ap.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    ver = version()
    deb = build_deb(ver, out)
    tar = build_tarball(ver, out)
    lines = []
    for f in (deb, tar):
        lines.append(f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.name}")
    (out / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n")
    for f in (deb, tar, out / "SHA256SUMS.txt"):
        print(f"{f}  {f.stat().st_size} bytes")


if __name__ == "__main__":
    sys.exit(main())
