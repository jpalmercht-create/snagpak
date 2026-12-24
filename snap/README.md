# SnagPak snap

Files:

- `snap/snapcraft.yaml`: core24, strict confinement, `gnome` extension, `home` plug.
- `snap/gui/snagpak.desktop`: launcher entry (copy of `packaging/snagpak.desktop`).
- `snap/gui/icon.png`: 256x256 icon.
- `snap/local/snagpak-launch`: launcher that sets PYTHONPATH, QT_PLUGIN_PATH and
  points `SNAGPAK_DATA_DIR` at `~/Pictures/SnagPak` in the real home folder
  (snapd remaps HOME to `~/snap/snagpak/<rev>`).

## Build on Ubuntu 24.04 (or newer) with LXD

    sudo snap install snapcraft --classic
    sudo snap install lxd && sudo lxd init --auto
    snapcraft pack
    sudo snap install --dangerous ./snagpak_4.0.0_amd64.snap
    snagpak --version

Or build on GitHub: run the "Snap" workflow (Actions tab, "Snap", "Run workflow")
and download the `snagpak-snap` artifact.

## Publish (after registering the name "snagpak")

Manual upload from Ubuntu:

    snapcraft login
    snapcraft upload --release=edge snagpak_4.0.0_amd64.snap

GitHub Actions publishing: export credentials limited to this snap and store them
as the repository secret `SNAPCRAFT_STORE_CREDENTIALS`:

    snapcraft export-login --snaps=snagpak --acls=package_access,package_push,package_update,package_release exported.txt

Then add this step after the build step in `.github/workflows/snap.yml`:

    - uses: snapcore/action-publish@v1
      env:
        SNAPCRAFT_STORE_CREDENTIALS: ${{ secrets.SNAPCRAFT_STORE_CREDENTIALS }}
      with:
        snap: ${{ steps.build.outputs.snap }}
        release: edge

## Notes

- GNOME Print Screen: the in-app shortcut setup binds `/snap/bin/snagpak --capture region`.
  If it cannot write GNOME settings from inside the snap, set the custom shortcut
  manually to `/snap/bin/snagpak --capture region`.
- Screenshots use the XDG Desktop Portal over QtDBus. The portal exports the
  screenshot through the document portal for sandboxed apps.
