#!/usr/bin/env python3
"""Fetch Real-ESRGAN-ncnn-vulkan binaries + models at build time (not committed to git).

Downloads the official xinntao/Real-ESRGAN release zips (v0.2.5.0), extracts the
portable binary, selected models (realesr-animevideov3 + realesrgan-x4plus), and
license files into a destination directory for packaging.

    python3 scripts/fetch_realesrgan.py --platform linux --dest /path/to/realesrgan
    python3 scripts/fetch_realesrgan.py --platform windows --dest /path/to/realesrgan

Environment:
  SQUIBILD_REALESRGAN_CACHE  Optional cache dir for downloaded zips (default: /tmp/squibild-realesrgan-cache)
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

RELEASE = "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0"
ASSETS = {
    "linux": {
        "url": f"{RELEASE}/realesrgan-ncnn-vulkan-20220424-ubuntu.zip",
        "sha256": "e5aa6eb131234b87c0c51f82b89390f5e3e642b7b70f2b9bbe95b6a285a40c96",
        "exe": "realesrgan-ncnn-vulkan",
        "extras": [],
    },
    "windows": {
        "url": f"{RELEASE}/realesrgan-ncnn-vulkan-20220424-windows.zip",
        "sha256": "abc02804e17982a3be33675e4d471e91ea374e65b70167abc09e31acb412802d",
        "exe": "realesrgan-ncnn-vulkan.exe",
        "extras": ["vcomp140.dll"],
    },
}

# Keep only the models Squibild Enhance uses (2x animevideov3, 4x x4plus).
KEEP_MODELS = {
    "realesr-animevideov3-x2.bin",
    "realesr-animevideov3-x2.param",
    "realesr-animevideov3-x4.bin",
    "realesr-animevideov3-x4.param",
    "realesrgan-x4plus.bin",
    "realesrgan-x4plus.param",
}

LICENSE_NCNN = """The MIT License (MIT)

Copyright (c) 2021 Xintao Wang

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

------------------------
The following is the License of realsr-ncnn-vulkan

The MIT License (MIT)

Copyright (c) 2019 nihui

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""

LICENSE_MODELS = """BSD 3-Clause License

Copyright (c) 2021, Xintao Wang
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

1. Redistributions of source code must retain the above copyright notice, this
   list of conditions and the following disclaimer.

2. Redistributions in binary form must reproduce the above copyright notice,
   this list of conditions and the following disclaimer in the documentation
   and/or other materials provided with the distribution.

3. Neither the name of the copyright holder nor the names of its
   contributors may be used to endorse or promote products derived from
   this software without specific prior written permission.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.

Models bundled: realesr-animevideov3 (x2, x4) and realesrgan-x4plus.
Source: https://github.com/xinntao/Real-ESRGAN (release v0.2.5.0).
"""

README = """# Bundled Real-ESRGAN-ncnn-vulkan (offline AI Enhance)

This directory is populated at package *build* time by
`scripts/fetch_realesrgan.py` from the official xinntao/Real-ESRGAN release.
It is not committed to git.

- Binary: MIT (Real-ESRGAN-ncnn-vulkan / realsr-ncnn-vulkan / ncnn)
- Models: BSD-3-Clause (Real-ESRGAN weights)
- Runtime: no network access required; Vulkan GPU preferred, Lanczos fallback
  when no Vulkan device is present.

Squibild looks for this directory via:
  $SQUIBILD_REALESRGAN_DIR, $SNAP/lib/squibild/realesrgan,
  $APPDIR/usr/lib/squibild/realesrgan, /app/lib/squibild/realesrgan,
  /usr/lib/squibild/realesrgan, or next to a frozen PyInstaller bundle.
"""


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _download(url: str, dest: Path, expected_sha: str) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file() and _sha256(dest) == expected_sha:
        print(f"cache hit: {dest}", flush=True)
        return dest
    tmp = dest.with_suffix(dest.suffix + ".part")
    print(f"downloading {url}", flush=True)
    urllib.request.urlretrieve(url, tmp)
    digest = _sha256(tmp)
    if digest != expected_sha:
        tmp.unlink(missing_ok=True)
        raise SystemExit(f"SHA256 mismatch for {url}: got {digest}, expected {expected_sha}")
    tmp.replace(dest)
    return dest


def fetch(platform: str, dest: Path, cache: Path) -> Path:
    info = ASSETS[platform]
    zip_path = _download(info["url"], cache / Path(info["url"]).name, info["sha256"])
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    models = dest / "models"
    models.mkdir()
    with zipfile.ZipFile(zip_path) as zf:
        for name in zf.namelist():
            base = Path(name).name
            if name.endswith("/") or not base:
                continue
            if base == info["exe"] or base in info["extras"]:
                target = dest / base
                with zf.open(name) as src, target.open("wb") as out:
                    shutil.copyfileobj(src, out)
                if base == info["exe"] and platform == "linux":
                    target.chmod(0o755)
            elif base in KEEP_MODELS and name.startswith("models/"):
                target = models / base
                with zf.open(name) as src, target.open("wb") as out:
                    shutil.copyfileobj(src, out)
    (dest / "LICENSE-ncnn-vulkan.txt").write_text(LICENSE_NCNN, encoding="utf-8")
    (dest / "LICENSE-models-BSD-3.txt").write_text(LICENSE_MODELS, encoding="utf-8")
    (dest / "README.txt").write_text(README, encoding="utf-8")
    exe = dest / info["exe"]
    if not exe.is_file():
        raise SystemExit(f"expected binary missing: {exe}")
    for m in KEEP_MODELS:
        if not (models / m).is_file():
            raise SystemExit(f"expected model missing: {m}")
    total = sum(p.stat().st_size for p in dest.rglob("*") if p.is_file())
    print(f"staged {dest} ({total} bytes, {total / (1024 * 1024):.1f} MiB)", flush=True)
    return dest


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--platform", choices=sorted(ASSETS), required=True)
    ap.add_argument("--dest", type=Path, required=True)
    ap.add_argument(
        "--cache",
        type=Path,
        default=Path(os.environ.get("SQUIBILD_REALESRGAN_CACHE", "/tmp/squibild-realesrgan-cache")),
    )
    args = ap.parse_args()
    fetch(args.platform, args.dest, args.cache)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
