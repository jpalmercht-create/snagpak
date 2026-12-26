#!/usr/bin/env python3
"""Build Squibild Windows 8.1 / 10 / 11 release artifacts (PyQt5 + Python 3.11).

    python scripts/build_windows.py [--out ./release-files-windows]

Produces:
  Squibild-<version>-windows-x64-portable.zip   Self-contained portable folder
  Squibild-<version>-windows-x64-setup.exe      Inno Setup installer (when iscc is installed)
  SHA256SUMS.txt                                Checksums for generated artifacts
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def version() -> str:
    for line in (ROOT / "squibild" / "__init__.py").read_text(encoding="utf-8").splitlines():
        if line.startswith("__version__"):
            return line.split("=", 1)[1].strip().strip('"\'')
    raise SystemExit("version not found")


def version_tuple(ver: str) -> tuple[int, int, int, int]:
    nums = []
    for part in ver.split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        nums.append(int(digits) if digits else 0)
    while len(nums) < 4:
        nums.append(0)
    return tuple(nums[:4])  # type: ignore[return-value]


def generate_ico(src_png: Path | None = None, dst_ico: Path | None = None) -> Path:
    """Create a multi-resolution Windows .ico from Squibild's 256x256 PNG icon."""
    from PIL import Image

    src = src_png or (ROOT / "assets" / "squibild-256.png")
    if not src.exists():
        raise FileNotFoundError(f"Source icon not found: {src}")
    dst = dst_ico or (Path(tempfile.gettempdir()) / "squibild.ico")
    dst.parent.mkdir(parents=True, exist_ok=True)
    img = Image.open(src).convert("RGBA")
    img.save(dst, format="ICO", sizes=ICO_SIZES)
    return dst


def write_version_info(ver: str, dst: Path) -> Path:
    """Write a PyInstaller Windows VSVersionInfo resource file."""
    vt = version_tuple(ver)
    content = f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={vt},
    prodvers={vt},
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable(
        '040904B0',
        [
          StringStruct('CompanyName', 'Joseph Palmer'),
          StringStruct('FileDescription', 'Squibild Screen Capture & Annotation Editor'),
          StringStruct('FileVersion', '{ver}'),
          StringStruct('InternalName', 'Squibild'),
          StringStruct('LegalCopyright', 'MIT License'),
          StringStruct('OriginalFilename', 'Squibild.exe'),
          StringStruct('ProductName', 'Squibild'),
          StringStruct('ProductVersion', '{ver}'),
        ]
      )
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"""
    dst.write_text(content, encoding="utf-8")
    return dst


def build_pyinstaller(ver: str, work: Path, ico: Path, ver_file: Path) -> Path:
    entry = work / "squibild_entry.py"
    entry.write_text(
        "import sys\nfrom squibild.app import main\nif __name__ == '__main__':\n    sys.exit(main())\n",
        encoding="utf-8",
    )
    dist_dir = work / "dist"
    build_dir = work / "build"
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--windowed",
        "--name", "Squibild",
        "--icon", str(ico),
        "--version-file", str(ver_file),
        "--distpath", str(dist_dir),
        "--workpath", str(build_dir),
        "--specpath", str(work),
        "--paths", str(ROOT),
        "--add-data", f"{ROOT / 'squibild' / 'logo.png'}{os.pathsep}squibild",
        "--hidden-import", "PyQt5.QtCore",
        "--hidden-import", "PyQt5.QtGui",
        "--hidden-import", "PyQt5.QtWidgets",
        "--hidden-import", "PyQt5.QtNetwork",
        "--hidden-import", "PyQt5.QtSvg",
        "--hidden-import", "PIL.Image",
        "--hidden-import", "squibild.win_hotkey",
        "--exclude-module", "PyQt6",
        "--exclude-module", "tkinter",
        str(entry),
    ]
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=str(work))
    bundle = dist_dir / "Squibild"
    exe = bundle / "Squibild.exe"
    if not exe.exists():
        raise SystemExit(f"Expected {exe} after PyInstaller build")
    # Offline Real-ESRGAN AI Enhance (~40 MiB), fetched at build time.
    esr_dest = bundle / "realesrgan"
    subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "fetch_realesrgan.py"),
         "--platform", "windows", "--dest", str(esr_dest)],
        check=True,
    )
    return bundle


def build_portable_zip(bundle: Path, ver: str, out: Path) -> Path:
    target = out / f"Squibild-{ver}-windows-x64-portable.zip"
    target.unlink(missing_ok=True)
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for path in sorted(bundle.rglob("*")):
            if path.is_file():
                rel = Path("Squibild") / path.relative_to(bundle)
                zf.write(path, rel.as_posix())
    return target


def find_iscc() -> str | None:
    found = shutil.which("iscc") or shutil.which("ISCC")
    if found:
        return found
    for candidate in (
        Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Inno Setup 6" / "ISCC.exe",
        Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Inno Setup 6" / "ISCC.exe",
        Path.home() / "AppData" / "Local" / "Programs" / "Inno Setup 6" / "ISCC.exe",
    ):
        if candidate.exists():
            return str(candidate)
    return None


def build_inno_installer(bundle: Path, ver: str, out: Path, ico: Path) -> Path | None:
    iscc = find_iscc()
    if not iscc:
        print("[build_windows] Inno Setup (iscc) not found; skipping installer .exe", file=sys.stderr)
        return None
    iss = ROOT / "packaging" / "windows" / "squibild.iss"
    cmd = [
        iscc,
        f"/DMyAppVersion={ver}",
        f"/DMySourceDir={bundle}",
        f"/DMyIconFile={ico}",
        f"/DMyOutputDir={out}",
        f"/DMyLicenseFile={ROOT / 'LICENSE'}",
        str(iss),
    ]
    print("+", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True)
    target = out / f"Squibild-{ver}-windows-x64-setup.exe"
    if not target.exists():
        raise SystemExit(f"Expected {target} after Inno Setup build")
    return target


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_sums(out: Path, files: list[Path]) -> None:
    sums = out / "SHA256SUMS.txt"
    lines = [f"{sha256(p)}  {p.name}" for p in sorted(files, key=lambda x: x.name)]
    sums.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build Squibild Windows portable .zip and Inno Setup .exe")
    ap.add_argument("--out", default=str(ROOT.parent / "squibild-release-windows"))
    ap.add_argument("--work", default=str(Path(tempfile.gettempdir()) / "squibild-win-build"))
    ap.add_argument("--icon-only", help="Only generate squibild.ico at this path and exit")
    ap.add_argument("--skip-installer", action="store_true", help="Skip Inno Setup .exe build")
    args = ap.parse_args(argv)

    if args.icon_only:
        ico = generate_ico(dst_ico=Path(args.icon_only))
        print(f"Generated {ico} ({ico.stat().st_size} bytes)")
        return 0

    out = Path(args.out).resolve()
    work = Path(args.work).resolve()
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)

    ver = version()
    ico = generate_ico(dst_ico=work / "squibild.ico")
    ver_file = write_version_info(ver, work / "version_info.txt")
    bundle = build_pyinstaller(ver, work, ico, ver_file)

    artifacts: list[Path] = []
    zip_path = build_portable_zip(bundle, ver, out)
    artifacts.append(zip_path)
    print(f"Built {zip_path} ({zip_path.stat().st_size} bytes)")

    if not args.skip_installer:
        exe_path = build_inno_installer(bundle, ver, out, ico)
        if exe_path is not None:
            artifacts.append(exe_path)
            print(f"Built {exe_path} ({exe_path.stat().st_size} bytes)")

    write_sums(out, artifacts)
    return 0


if __name__ == "__main__":
    sys.exit(main())
