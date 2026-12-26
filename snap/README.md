# Squibild snap

Files:

- `snap/snapcraft.yaml`: core24, strict confinement, `gnome` extension (opengl /
  Vulkan for bundled Real-ESRGAN), `home` plug. No network plug.
- `snap/gui/squibild.desktop`: launcher entry (copy of `packaging/squibild.desktop`).
- `snap/gui/icon.png`: 512x512 teal squirrel icon.
- `snap/local/squibild-launch`: launcher that sets PYTHONPATH, QT_PLUGIN_PATH,
  `SQUIBILD_REALESRGAN_DIR` and points `SQUIBILD_DATA_DIR` at `~/Pictures/Squibild`
  in the real home folder (snapd remaps HOME to `~/snap/squibild/<rev>`).
- Real-ESRGAN-ncnn-vulkan (+ models) is fetched at build time by
  `scripts/fetch_realesrgan.py` (~45 MiB) and staged under
  `lib/squibild/realesrgan`. AI Enhance works completely offline.

The old command is kept for one release as the snap app `snagpak`, which snap exposes as `squibild.snagpak`. A bare `snagpak` command from the snap would need a Snap Store alias granted by the store.

## Build on Ubuntu 24.04 (or newer) with LXD

    sudo snap install snapcraft --classic
    sudo snap install lxd && sudo lxd init --auto
    snapcraft pack
    sudo snap install --dangerous ./squibild_5.0.0_amd64.snap
    squibild --version

Or build on GitHub: run the "Snap" workflow (Actions tab, "Snap", "Run workflow")
and download the `squibild-snap` artifact.

## Publish (after registering the name "squibild")

Manual upload from Ubuntu:

    snapcraft login
    snapcraft upload --release=edge squibild_5.0.0_amd64.snap

GitHub Actions publishing: export credentials limited to this snap and store them
as the repository secret `SNAPCRAFT_STORE_CREDENTIALS`:

    snapcraft export-login --snaps=squibild --acls=package_access,package_push,package_update,package_release exported.txt

Then add this step after the build step in `.github/workflows/snap.yml`:

    - uses: snapcore/action-publish@v1
      env:
        SNAPCRAFT_STORE_CREDENTIALS: ${{ secrets.SNAPCRAFT_STORE_CREDENTIALS }}
      with:
        snap: ${{ steps.build.outputs.snap }}
        release: edge
