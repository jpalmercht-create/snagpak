"""Phase E: Squibild rename, SnagPak migration, icon assets, bundled Real-ESRGAN discovery."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from squibild import APP_ID, APP_NAME, __version__
from squibild.config import (
    Settings,
    default_storage_dir,
    legacy_storage_dir,
    migrate_from_snagpak,
)
from squibild.effects import find_realesrgan, realesrgan_models_dir


def test_app_branding_constants():
    assert APP_NAME == "Squibild"
    assert __version__ == "5.0.6"
    assert APP_ID == "io.github.jpalmercht_create.Squibild"
    assert default_storage_dir().name == "Squibild"
    assert legacy_storage_dir().name == "SnagPak"


def test_migrate_from_snagpak_copies_without_destroying(tmp_path: Path):
    old = tmp_path / "SnagPak"
    new = tmp_path / "Squibild"
    old.mkdir()
    (old / "settings.json").write_text(json.dumps({"save_folder": str(old / "Captures"), "brush_size": 7}), encoding="utf-8")
    (old / "Captures").mkdir()
    (old / "Captures" / "a.png").write_bytes(b"PNG")
    (old / "library.db").write_bytes(b"")  # empty is fine; migration still copies

    assert migrate_from_snagpak(old, new) is True
    assert (new / "settings.json").is_file()
    assert (new / "Captures" / "a.png").is_file()
    assert (new / ".migrated_from_snagpak").is_file()
    # Original untouched
    assert (old / "settings.json").is_file()
    assert (old / "Captures" / "a.png").read_bytes() == b"PNG"
    # Paths rewritten
    data = json.loads((new / "settings.json").read_text(encoding="utf-8"))
    assert data["save_folder"].startswith(str(new))
    assert data["brush_size"] == 7
    # Second run is a no-op
    assert migrate_from_snagpak(old, new) is False


def test_find_realesrgan_prefers_env_and_bundled(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("SQUIBILD_REALESRGAN_DIR", raising=False)
    monkeypatch.delenv("SNAP", raising=False)
    monkeypatch.delenv("APPDIR", raising=False)
    # Fake a bundled tree
    d = tmp_path / "realesrgan"
    d.mkdir()
    import sys
    exe = d / ("realesrgan-ncnn-vulkan.exe" if sys.platform == "win32" else "realesrgan-ncnn-vulkan")
    exe.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
    exe.chmod(0o755)
    (d / "models").mkdir()
    monkeypatch.setenv("SQUIBILD_REALESRGAN_DIR", str(d))
    found = find_realesrgan()
    assert found == str(exe)
    assert realesrgan_models_dir(found) == str(d / "models")


def test_find_realesrgan_respects_configured_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("SQUIBILD_REALESRGAN_DIR", raising=False)
    exe = tmp_path / "custom-esrgan"
    exe.write_text("x", encoding="utf-8")
    exe.chmod(0o755)
    assert find_realesrgan(str(exe)) == str(exe)


def test_settings_realesrgan_path_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SQUIBILD_DATA_DIR", str(tmp_path / "data"))
    s = Settings()
    s.realesrgan_path = "/opt/realesrgan/realesrgan-ncnn-vulkan"
    s.save()
    s2 = Settings.load()
    assert s2.realesrgan_path == "/opt/realesrgan/realesrgan-ncnn-vulkan"


def test_enhance_dialog_status_mentions_offline(qapp):
    from squibild.qt import QImage
    from squibild.editor import EnhanceDialog
    img = QImage(32, 32, QImage.Format.Format_ARGB32)
    img.fill(0)
    dlg = EnhanceDialog(img, realesrgan_path="")
    try:
        text = dlg.info_label.text().lower()
        assert "offline" in text or "lanczos" in text
    finally:
        dlg.close()
