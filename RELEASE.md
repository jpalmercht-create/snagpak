# Publishing SnapTray 3.4.3 on GitHub

This guide walks through putting SnapTray on GitHub and publishing the release files. Every command is plain copy-paste. The links below already point at the `jpalmercht-create` GitHub account; if you publish under a different account, replace `jpalmercht-create` with your GitHub username.

You need `git` and, optionally, the GitHub CLI (`gh`). If you don't have a GitHub account yet, create one at https://github.com/signup.

## 1. Create an empty repository on GitHub

1. Go to https://github.com/new
2. Repository name: `snaptray`
3. Choose **Public**.
4. Do **not** add a README, .gitignore or license (this folder already has them).
5. Click **Create repository**.

## 2. Put the source in a git repository

If you downloaded the release archive, extract it first:

```bash
tar -xzf snaptray-3.4.3-linux.tar.gz
cd snaptray
```

Then, from inside the `snaptray` folder:

```bash
# Optional: point the README, CONTRIBUTING and AppStream screenshot links at your account
grep -rl jpalmercht-create . --exclude-dir=.venv | xargs sed -i "s/jpalmercht-create/your-actual-username/g"

git init -b main
git add .
git commit -m "SnapTray 3.4.0: initial public open-source release"
git remote add origin https://github.com/jpalmercht-create/snaptray.git
git push -u origin main
```

GitHub may ask you to sign in when you push. The **Actions** tab on GitHub will run the test suite automatically after the push.

## 3. Tag the release

```bash
git tag -a v3.4.3 -m "SnapTray 3.4.3"
git push origin v3.4.3
```

## 4. Publish the GitHub Release

### With the GitHub CLI

```bash
gh release create v3.4.3 \
  snaptray_3.4.3_all.deb \
  snaptray-3.4.3-linux.tar.gz \
  SHA256SUMS.txt \
  --title "SnapTray 3.4.3" \
  --notes "Initial public open-source release of SnapTray, a screen capture, annotation and library tool for Linux (Wayland and X11)."
```

### In the browser

1. Open `https://github.com/jpalmercht-create/snaptray/releases/new`
2. Click **Choose a tag** and pick `v3.4.3`.
3. Release title: `SnapTray 3.4.3`
4. Description: `Initial public open-source release of SnapTray, a screen capture, annotation and library tool for Linux (Wayland and X11).`
5. Drag these three files into the **Attach binaries** box:
   - `snaptray_3.4.3_all.deb`
   - `snaptray-3.4.3-linux.tar.gz`
   - `SHA256SUMS.txt`
6. Click **Publish release**.

## 5. Check the downloads

Users can verify their downloads with:

```bash
sha256sum -c SHA256SUMS.txt
```

## Optional: Flatpak

`packaging/flatpak/io.github.jpalmercht_create.SnapTray.yml` is a Flatpak manifest (app ID `io.github.jpalmercht_create.SnapTray`) built on the Freedesktop 25.08 runtime with pinned PyPI wheels for PyQt6 and Pillow, plus MIT Kerberos built from source (QtNetwork needs `libgssapi_krb5`, which that runtime does not ship). To build it locally:

```bash
flatpak install flathub org.freedesktop.Platform//25.08 org.freedesktop.Sdk//25.08
flatpak-builder --user --install --force-clean flatpak-build packaging/flatpak/io.github.jpalmercht_create.SnapTray.yml
flatpak run io.github.jpalmercht_create.SnapTray
```

The manifest uses a local `dir` source for local builds. Before submitting to Flathub, switch that source to the GitHub tag and commit that contains the Flathub files.

To publish on Flathub, submit the manifest to https://github.com/flathub/flathub as a pull request (see https://docs.flathub.org/docs/for-app-authors/submission). Flathub may ask for the desktop file and icon names to match the app ID; the manifest already renames them during the build.
