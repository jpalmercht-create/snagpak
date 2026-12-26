# Publishing Squibild on GitHub

This guide walks through publishing Squibild (formerly SnagPak) release files on GitHub. Every command is plain copy-paste. The GitHub repository is still named `snagpak` for now, so the links below point at `jpalmercht-create/squibild`.

You need `git` and, optionally, the GitHub CLI (`gh`).

## 1. Get the source

```bash
git clone https://github.com/jpalmercht-create/squibild.git
cd squibild
git checkout squibild-update   # until the 5.0.0 update is merged to main
```

## 2. Build the release files

Pushing a `v*` tag runs the **Release** workflow, which builds and attaches every package. You can also run that workflow manually from the Actions tab; a manual run builds and verifies everything but does not publish.

To build locally:

```bash
python3 scripts/build_release.py --out release-files    # .deb + source tarball
python3 scripts/build_appimage.py --out release-files   # AppImage
python3 scripts/build_windows.py --out release-files    # Windows (on Windows, needs PyInstaller and Inno Setup)
```

Real-ESRGAN-ncnn-vulkan is downloaded at build time by `scripts/fetch_realesrgan.py` and bundled, so AI Enhance works offline.

## 3. Tag the release

```bash
git tag -a v5.0.0 -m "Squibild 5.0.0"
git push origin v5.0.0
```

The Release workflow then creates the GitHub Release `v5.0.0` and attaches:

- `squibild_5.0.0_amd64.deb`
- `squibild-5.0.0-linux.tar.gz`
- `Squibild-5.0.0-x86_64.AppImage`
- `Squibild-5.0.0-x86_64.flatpak`
- `Squibild-5.0.0-windows-x64-portable.zip`
- `Squibild-5.0.0-windows-x64-setup.exe`
- `SHA256SUMS.txt`

## 4. Check the downloads

```bash
sha256sum -c SHA256SUMS.txt
```

## Optional: Flatpak

`packaging/flatpak/io.github.jpalmercht_create.Squibild.yml` is the Flatpak manifest (app ID `io.github.jpalmercht_create.Squibild`), built on the Freedesktop 25.08 runtime with pinned PyPI wheels for PyQt6 and Pillow. To build it locally:

```bash
flatpak install flathub org.freedesktop.Platform//25.08 org.freedesktop.Sdk//25.08
flatpak-builder --user --install --force-clean flatpak-build packaging/flatpak/io.github.jpalmercht_create.Squibild.yml
flatpak run io.github.jpalmercht_create.Squibild
```

The manifest uses a local `dir` source for local builds. Before submitting to Flathub, switch that source to the GitHub tag and commit that contains the Flathub files.

To publish on Flathub, submit the manifest to https://github.com/flathub/flathub as a pull request (see https://docs.flathub.org/docs/for-app-authors/submission).

## Optional: Snap

See [snap/README.md](snap/README.md).
