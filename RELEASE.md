# Publishing SnapTray 3.4.1 on GitHub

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
tar -xzf snaptray-3.4.1-linux.tar.gz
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
git tag -a v3.4.1 -m "SnapTray 3.4.1"
git push origin v3.4.1
```

## 4. Publish the GitHub Release

### With the GitHub CLI

```bash
gh release create v3.4.1 \
  snaptray_3.4.1_all.deb \
  snaptray-3.4.1-linux.tar.gz \
  SHA256SUMS.txt \
  --title "SnapTray 3.4.1" \
  --notes "Initial public open-source release of SnapTray, a screen capture, annotation and library tool for Linux (Wayland and X11)."
```

### In the browser

1. Open `https://github.com/jpalmercht-create/snaptray/releases/new`
2. Click **Choose a tag** and pick `v3.4.1`.
3. Release title: `SnapTray 3.4.1`
4. Description: `Initial public open-source release of SnapTray, a screen capture, annotation and library tool for Linux (Wayland and X11).`
5. Drag these three files into the **Attach binaries** box:
   - `snaptray_3.4.1_all.deb`
   - `snaptray-3.4.1-linux.tar.gz`
   - `SHA256SUMS.txt`
6. Click **Publish release**.

## 5. Check the downloads

Users can verify their downloads with:

```bash
sha256sum -c SHA256SUMS.txt
```

## Optional: Flatpak

`packaging/flatpak/io.github.snaptray.SnapTray.yml` is a Flatpak manifest built on the KDE Qt 6 runtime. To build it locally:

```bash
flatpak install flathub org.kde.Platform//6.9 org.kde.Sdk//6.9
flatpak-builder --user --install --force-clean flatpak-build packaging/flatpak/io.github.snaptray.SnapTray.yml
flatpak run io.github.snaptray.SnapTray
```

To publish on Flathub, submit the manifest to https://github.com/flathub/flathub as a pull request (see https://docs.flathub.org/docs/for-app-authors/submission). Flathub may ask for the desktop file and icon names to match the app ID; the manifest already renames them during the build.
