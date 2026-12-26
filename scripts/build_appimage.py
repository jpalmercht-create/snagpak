#!/usr/bin/env python3
"""Build a portable Squibild AppImage (x86_64) with PyInstaller + appimagetool.

    python3 scripts/build_appimage.py [--out /workspace/squibild-release]

What it does:
  1. Picks a Python that ships a shared libpython (PyInstaller needs one). The
     project .venv is used when it has one; otherwise a private build venv is
     created under the work dir with a uv-managed Python (Debian's system
     Python 3.13 has no libpython3.13.so).
  2. Runs PyInstaller --onedir on squibild/__main__.py, bundling PyQt6
     (QtDBus, QtSvg, QtNetwork, Wayland/X11/offscreen platform plugins,
     iconengines, imageformats) and Pillow, excluding unused Qt modules.
  3. Assembles an AppDir (AppRun, desktop entry, 256x256 icon, AppStream
     metainfo) and runs the official appimagetool (cached in /tmp).
  4. Writes <out>/Squibild-<version>-x86_64.AppImage and updates
     <out>/SHA256SUMS.txt.

All temporary files (PyInstaller build/dist, AppDir, build venv) live in the
work dir (default /tmp/squibild-appimage), never inside the repository.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import platform
import shutil
import stat
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APPIMAGETOOL_URL = ("https://github.com/AppImage/appimagetool/releases/download/"
                    "continuous/appimagetool-x86_64.AppImage")
APPIMAGETOOL_CACHE = Path("/tmp/appimagetool-x86_64.AppImage")

HIDDEN_IMPORTS = ["PyQt6.QtDBus", "PyQt6.QtSvg", "PyQt6.QtNetwork", "PIL", "PIL.Image"]
EXCLUDED_MODULES = [
    "PyQt6.QtWebEngine", "PyQt6.QtWebEngineCore", "PyQt6.QtWebEngineWidgets",
    "PyQt6.QtWebEngineQuick", "PyQt6.Qt3DCore", "PyQt6.Qt3DRender", "PyQt6.Qt3DAnimation",
    "PyQt6.Qt3DExtras", "PyQt6.Qt3DInput", "PyQt6.Qt3DLogic", "PyQt6.QtBluetooth",
    "PyQt6.QtCharts", "PyQt6.QtMultimedia", "PyQt6.QtMultimediaWidgets", "PyQt6.QtNfc",
    "PyQt6.QtPdf", "PyQt6.QtPdfWidgets", "PyQt6.QtPositioning", "PyQt6.QtQml",
    "PyQt6.QtQuick", "PyQt6.QtQuick3D", "PyQt6.QtQuickWidgets", "PyQt6.QtRemoteObjects",
    "PyQt6.QtSensors", "PyQt6.QtSerialPort", "PyQt6.QtSpatialAudio", "PyQt6.QtSql",
    "PyQt6.QtTest", "PyQt6.QtTextToSpeech", "PyQt6.QtWebChannel", "PyQt6.QtWebSockets",
    "PyQt6.QtDesigner", "PyQt6.QtHelp", "PyQt6.QtOpenGLWidgets", "PyQt6.QtXml",
    "tkinter", "pytest", "PyInstaller", "setuptools",
]

APPRUN = """#!/bin/sh
# Squibild AppImage launcher
HERE="$(dirname "$(readlink -f "$0")")"
APPDIR="${APPDIR:-$HERE}"
BUNDLE="$APPDIR/usr/bin/squibild"
if [ -d "$APPDIR/usr/lib/squibild/realesrgan" ]; then
  export SQUIBILD_REALESRGAN_DIR="$APPDIR/usr/lib/squibild/realesrgan"
fi
# Help Qt find the bundled platform plugins (wayland, xcb, offscreen), icon engines
# and image formats. Qt still auto-detects Wayland vs X11 exactly as usual.
for p in "$BUNDLE/_internal/PyQt6/Qt6/plugins" "$BUNDLE/PyQt6/Qt6/plugins"; do
  if [ -d "$p" ]; then
    export QT_PLUGIN_PATH="$p${QT_PLUGIN_PATH:+:$QT_PLUGIN_PATH}"
    break
  fi
done
exec "$BUNDLE/squibild" "$@"
"""


def version() -> str:
    for line in (ROOT / "squibild" / "__init__.py").read_text().splitlines():
        if line.startswith("__version__"):
            return line.split("=", 1)[1].strip().strip('"\'')
    raise SystemExit("version not found")


def run(cmd, **kw):
    print("+", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def has_libpython(python: Path) -> bool:
    code = ("import sysconfig,glob,os\n"
            "d=sysconfig.get_config_var('LIBDIR') or ''\n"
            "pl=sysconfig.get_config_var('LIBPL') or ''\n"
            "n=sysconfig.get_config_var('LDLIBRARY') or ''\n"
            "ok=bool(n) and (os.path.exists(os.path.join(d,n)) or bool(glob.glob(os.path.join(pl,n))))\n"
            "print('yes' if ok else 'no')\n")
    try:
        out = subprocess.run([str(python), "-c", code], capture_output=True, text=True, timeout=30)
        return out.stdout.strip() == "yes"
    except Exception:
        return False


def ensure_build_python(work: Path) -> Path:
    """Return a Python that has PyInstaller, PyQt6 and Pillow and a shared libpython."""
    venv_py = ROOT / ".venv" / "bin" / "python"
    if venv_py.exists() and has_libpython(venv_py):
        if subprocess.run([str(venv_py), "-c", "import PyInstaller"]).returncode != 0:
            if shutil.which("uv"):
                run(["uv", "pip", "install", "--python", venv_py, "pyinstaller"])
            else:
                run([venv_py, "-m", "pip", "install", "pyinstaller"])
        return venv_py
    # On GitHub Actions / python.org builds, the interpreter running this script
    # usually ships libpython even when the project .venv does not.
    here = Path(sys.executable)
    if here.exists() and has_libpython(here) and not (venv_py.exists() and here.resolve() == venv_py.resolve()):
        bvenv = work / "venv"
        if not (bvenv / "bin" / "python").exists():
            run([here, "-m", "venv", bvenv])
        py = bvenv / "bin" / "python"
        run([py, "-m", "pip", "install", "-q", "--upgrade", "pip"])
        run([py, "-m", "pip", "install", "-q", "pyinstaller", "-r", ROOT / "requirements.txt"])
        if has_libpython(py):
            return py
    if not shutil.which("uv"):
        raise SystemExit("No Python with a shared libpython found and `uv` is not installed. "
                         "Install uv (https://docs.astral.sh/uv/) or a Python that ships libpython.")
    print("Project .venv uses a Python without a shared libpython; "
          "creating a private build venv with a uv-managed Python.")
    pyver = os.environ.get("SQUIBILD_APPIMAGE_PYTHON", "3.12")
    run(["uv", "python", "install", pyver])
    bvenv = work / "venv"
    if not (bvenv / "bin" / "python").exists():
        run(["uv", "venv", "--python", pyver, bvenv])
    py = bvenv / "bin" / "python"
    run(["uv", "pip", "install", "--python", py, "pyinstaller", "-r", ROOT / "requirements.txt"])
    if not has_libpython(py):
        raise SystemExit(f"{py} still has no shared libpython")
    return py


def pyinstaller(py: Path, work: Path) -> Path:
    dist, build, spec = work / "dist", work / "build", work / "spec"
    for d in (dist, build):
        shutil.rmtree(d, ignore_errors=True)
    cmd = [py, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--name", "squibild",
           "--paths", ROOT, "--add-data", f"{ROOT / 'squibild' / 'logo.png'}:squibild", "--distpath", dist, "--workpath", build, "--specpath", spec]
    for h in HIDDEN_IMPORTS:
        cmd += ["--hidden-import", h]
    for m in EXCLUDED_MODULES:
        cmd += ["--exclude-module", m]
    cmd.append(ROOT / "squibild" / "__main__.py")
    # Build with a clean environment: variables set by an extracted/running AppImage
    # (LD_LIBRARY_PATH, QT_PLUGIN_PATH, APPDIR, ...) can stop PyInstaller from
    # collecting Qt's plugins or make it pick up the wrong libraries.
    env = {k: v for k, v in os.environ.items()
           if k not in ("LD_LIBRARY_PATH", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH",
                        "APPDIR", "APPIMAGE", "PYTHONPATH", "PYTHONHOME")}
    run(cmd, cwd=ROOT, env=env)
    out = dist / "squibild"
    if not (out / "squibild").exists():
        raise SystemExit("PyInstaller output missing")
    prune(out)
    verify_bundle(out)
    return out


def prune(bundle: Path) -> None:
    """Drop files Squibild never uses to keep the AppImage small."""
    internal = bundle / "_internal"
    shutil.rmtree(internal / "PyQt6" / "Qt6" / "translations", ignore_errors=True)
    plugins = internal / "PyQt6" / "Qt6" / "plugins"
    for name in ("sqldrivers", "multimedia", "texttospeech", "position", "sceneparsers",
                 "renderers", "renderplugins", "assetimporters", "geometryloaders",
                 "qmllint", "qmlls", "scxmldatamodel", "sensors", "designer", "help"):
        shutil.rmtree(plugins / name, ignore_errors=True)
    platforms = plugins / "platforms"
    if platforms.is_dir():
        keep = {"libqwayland.so", "libqxcb.so", "libqoffscreen.so", "libqminimal.so"}
        for p in platforms.iterdir():
            if p.name not in keep:
                p.unlink()


def verify_bundle(bundle: Path) -> None:
    """Fail the build if required Qt plugins or modules were not bundled."""
    internal = bundle / "_internal"
    plugins = internal / "PyQt6" / "Qt6" / "plugins"
    required = [plugins / "platforms" / "libqwayland.so",
                plugins / "platforms" / "libqxcb.so",
                plugins / "platforms" / "libqoffscreen.so",
                plugins / "iconengines" / "libqsvgicon.so",
                internal / "PyQt6" / "QtDBus.abi3.so",
                internal / "PyQt6" / "QtSvg.abi3.so",
                internal / "PyQt6" / "QtNetwork.abi3.so"]
    missing = [str(p.relative_to(bundle)) for p in required if not p.exists()]
    if not (plugins / "imageformats").is_dir() or not any((plugins / "imageformats").iterdir()):
        missing.append("PyQt6/Qt6/plugins/imageformats")
    if not (plugins / "wayland-shell-integration").is_dir():
        missing.append("PyQt6/Qt6/plugins/wayland-shell-integration")
    if missing:
        raise SystemExit("Bundle is missing required files: " + ", ".join(missing))


def make_icon(dest: Path) -> None:
    src = ROOT / "assets" / "squibild-256.png"
    if src.exists():
        shutil.copy2(src, dest)
        return
    code = ("import sys;from PyQt6.QtWidgets import QApplication;from PyQt6.QtGui import QImage,QPainter;"
            "from PyQt6.QtSvg import QSvgRenderer;from PyQt6.QtCore import Qt;app=QApplication([]);"
            "img=QImage(256,256,QImage.Format.Format_ARGB32_Premultiplied);img.fill(Qt.GlobalColor.transparent);"
            "p=QPainter(img);QSvgRenderer(sys.argv[1]).render(p);p.end();img.save(sys.argv[2])")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    run([sys.executable, "-c", code, ROOT / "assets" / "squibild.svg", dest], env=env)


def assemble_appdir(bundle: Path, work: Path) -> Path:
    appdir = work / "AppDir"
    shutil.rmtree(appdir, ignore_errors=True)
    (appdir / "usr" / "bin").mkdir(parents=True)
    shutil.copytree(bundle, appdir / "usr" / "bin" / "squibild", symlinks=True)
    # Offline Real-ESRGAN AI Enhance (~45 MiB), fetched at build time.
    esr_dest = appdir / "usr" / "lib" / "squibild" / "realesrgan"
    run([sys.executable, ROOT / "scripts" / "fetch_realesrgan.py",
         "--platform", "linux", "--dest", esr_dest])
    # Also place next to the frozen binary so _MEIPASS-adjacent lookup works.
    esr_bundle = appdir / "usr" / "bin" / "squibild" / "realesrgan"
    if esr_bundle.exists():
        shutil.rmtree(esr_bundle)
    shutil.copytree(esr_dest, esr_bundle)
    apprun = appdir / "AppRun"
    apprun.write_text(APPRUN)
    apprun.chmod(0o755)
    shutil.copy2(ROOT / "packaging" / "squibild.desktop", appdir / "squibild.desktop")
    apps = appdir / "usr" / "share" / "applications"
    apps.mkdir(parents=True)
    shutil.copy2(ROOT / "packaging" / "squibild.desktop", apps / "squibild.desktop")
    make_icon(appdir / "squibild.png")
    icons = appdir / "usr" / "share" / "icons" / "hicolor" / "256x256" / "apps"
    icons.mkdir(parents=True)
    shutil.copy2(appdir / "squibild.png", icons / "squibild.png")
    svg_dir = appdir / "usr" / "share" / "icons" / "hicolor" / "scalable" / "apps"
    svg_dir.mkdir(parents=True)
    shutil.copy2(ROOT / "assets" / "squibild.svg", svg_dir / "squibild.svg")
    (appdir / ".DirIcon").unlink(missing_ok=True)
    shutil.copy2(appdir / "squibild.png", appdir / ".DirIcon")
    meta = appdir / "usr" / "share" / "metainfo"
    meta.mkdir(parents=True)
    # The AppImage ships squibild.desktop, so point <launchable> at that desktop file.
    meta_text = (ROOT / "packaging" / "io.github.jpalmercht_create.Squibild.metainfo.xml").read_text()
    meta_text = meta_text.replace(
        '<launchable type="desktop-id">io.github.jpalmercht_create.Squibild.desktop</launchable>',
        '<launchable type="desktop-id">squibild.desktop</launchable>')
    (meta / "io.github.jpalmercht_create.Squibild.metainfo.xml").write_text(meta_text)
    if shutil.which("desktop-file-validate"):
        run(["desktop-file-validate", appdir / "squibild.desktop"])
    return appdir


def get_appimagetool() -> Path:
    if not APPIMAGETOOL_CACHE.exists() or APPIMAGETOOL_CACHE.stat().st_size < 1_000_000:
        print(f"Downloading {APPIMAGETOOL_URL}")
        urllib.request.urlretrieve(APPIMAGETOOL_URL, APPIMAGETOOL_CACHE)
    APPIMAGETOOL_CACHE.chmod(APPIMAGETOOL_CACHE.stat().st_mode | stat.S_IXUSR)
    return APPIMAGETOOL_CACHE


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def update_sums(out: Path, appimage: Path) -> None:
    sums = out / "SHA256SUMS.txt"
    lines = []
    if sums.exists():
        lines = [ln for ln in sums.read_text().splitlines()
                 if ln.strip() and ln.split()[-1].lstrip("*") != appimage.name]
    lines.append(f"{sha256(appimage)}  {appimage.name}")
    lines.sort(key=lambda ln: ln.split()[-1])
    sums.write_text("\n".join(lines) + "\n")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default="/workspace/squibild-release")
    ap.add_argument("--work", default="/tmp/squibild-appimage")
    args = ap.parse_args()
    arch = platform.machine()
    if arch != "x86_64":
        raise SystemExit(f"This script builds x86_64 AppImages; this machine is {arch}")
    out = Path(args.out).resolve()
    work = Path(args.work).resolve()
    if ROOT == work or ROOT in work.parents:
        raise SystemExit("work dir must be outside the repository")
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    ver = version()

    py = ensure_build_python(work)
    bundle = pyinstaller(py, work)
    appdir = assemble_appdir(bundle, work)
    tool = get_appimagetool()
    target = out / f"Squibild-{ver}-x86_64.AppImage"
    target.unlink(missing_ok=True)
    env = dict(os.environ, APPIMAGE_EXTRACT_AND_RUN="1", ARCH="x86_64")
    run([tool, "--no-appstream", appdir, target], env=env, cwd=work)
    target.chmod(0o755)
    update_sums(out, target)
    size = target.stat().st_size
    print(f"Built {target} ({size} bytes, {size / 2**20:.1f} MiB)")
    print(f"SHA256 {sha256(target)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
