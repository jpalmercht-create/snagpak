"""Tests for the 5.0.2 second fix pass: F3 GPU selection, F5 incremental/async history, F9 Auto/Manual text, F10 updater."""
from __future__ import annotations

import os
import stat
import sys
import threading
import time
from pathlib import Path

import pytest

from squibild import effects
from squibild.canvas import CanvasScene, CanvasView, MoveItemsCommand
from squibild.config import Settings
from squibild.editor import EditorWidget, EnhanceDialog
from squibild.items import RectItem, TextItem
from squibild.library import Library
from squibild.main_window import MainWindow
from squibild.qt import QColor, QImage, QPointF, QRectF, Qt
from squibild.settings_dialog import SettingsDialog
from squibild.updater import (
    UpdateBanner,
    UpdateInfo,
    check_latest_release,
    extract_highlights,
    is_newer_version,
    parse_semver,
    select_release_asset,
    should_check_now,
)


def _make_img(w: int = 200, h: int = 140, color: str = "#336699") -> QImage:
    im = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    im.fill(QColor(color))
    return im


# ===================================================================== F3
def test_f3_parse_and_select_vulkan_gpu_skips_lavapipe():
    sample_intel_first = (
        "[0 Intel(R) UHD Graphics (CML GT2)]  queueC=0[1]  queueG=0[1]  queueT=0[1]\n"
        "[1 llvmpipe (LLVM 19.1.7, 256 bits)]  queueC=0[1]  queueG=0[1]  queueT=0[1]\n"
    )
    devs = effects.parse_vulkan_devices(sample_intel_first)
    assert devs == [(0, "Intel(R) UHD Graphics (CML GT2)"), (1, "llvmpipe (LLVM 19.1.7, 256 bits)")]
    sel = effects.select_vulkan_gpu(devs)
    assert sel["gpu_id"] == 0
    assert "Intel" in sel["gpu_name"]
    assert sel["is_cpu_only"] is False

    # Reversed order: lavapipe at 0, Intel GPU at 1 -> must pick 1!
    sample_cpu_first = (
        "[0 llvmpipe (LLVM 19.1.7, 256 bits)]  queueC=0[1]\n"
        "[1 Intel(R) UHD Graphics (CML GT2)]  queueC=0[1]\n"
    )
    sel2 = effects.select_vulkan_gpu(effects.parse_vulkan_devices(sample_cpu_first))
    assert sel2["gpu_id"] == 1
    assert "Intel" in sel2["gpu_name"]
    assert sel2["is_cpu_only"] is False


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell mock script")
def test_f3_cpu_only_vulkan_falls_back_to_fast_and_warns_in_dialog(qapp, tmp_path):
    effects.clear_vulkan_probe_cache()
    fake_bin = tmp_path / "realesrgan-ncnn-vulkan"
    fake_bin.write_text(
        "#!/bin/sh\n"
        "echo '[0 llvmpipe (LLVM 19.1.7, 256 bits)]  queueC=0[1]' >&2\n"
        "exit 1\n",
        encoding="utf-8",
    )
    fake_bin.chmod(fake_bin.stat().st_mode | stat.S_IXUSR)

    img = _make_img(80, 60)
    out, _off, info = effects.enhance_upscale_detailed(
        img, scale=2, strength=60, mode="ai", realesrgan_bin=str(fake_bin),
    )
    assert not out.isNull()
    assert info["used_ai"] is False
    assert info["is_cpu_only"] is True
    assert "llvmpipe" in info["fallback_reason"].lower()

    dlg = EnhanceDialog(img, realesrgan_path=str(fake_bin))
    assert dlg.mode() == "lanczos"
    assert "llvmpipe" in dlg.info_label.text().lower()
    assert "warning" in dlg.info_label.text().lower()


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell mock script")
def test_f3_mock_binary_receives_gpu_flag_and_preview_never_calls_ai(qapp, tmp_path):
    effects.clear_vulkan_probe_cache()
    log_file = tmp_path / "calls.log"
    fake_bin = tmp_path / "realesrgan-ncnn-vulkan"
    fake_bin.write_text(
        f"#!{sys.executable}\n"
        "import sys, pathlib\n"
        "from PIL import Image\n"
        f"with open({str(log_file)!r}, 'a') as fh:\n"
        "    fh.write(' '.join(sys.argv[1:]) + '\\n')\n"
        "sys.stderr.write('[0 llvmpipe (LLVM 19.1.7, 256 bits)]  queueC=0[1]\\n')\n"
        "sys.stderr.write('[1 Intel(R) UHD Graphics (CML GT2)]  queueC=0[1]\\n')\n"
        "args = sys.argv[1:]\n"
        "in_p = args[args.index('-i') + 1] if '-i' in args else ''\n"
        "out_p = args[args.index('-o') + 1] if '-o' in args else ''\n"
        "sc = int(args[args.index('-s') + 1]) if '-s' in args else 2\n"
        "if not pathlib.Path(in_p).is_file():\n"
        "    sys.exit(1)\n"
        "im = Image.open(in_p).convert('RGBA')\n"
        "im.resize((im.width * sc, im.height * sc)).save(out_p, 'PNG')\n",
        encoding="utf-8",
    )
    fake_bin.chmod(fake_bin.stat().st_mode | stat.S_IXUSR)

    img = _make_img(60, 40)
    # 1. Opening EnhanceDialog and changing controls must NEVER run AI inference
    dlg = EnhanceDialog(img, realesrgan_path=str(fake_bin))
    assert dlg.mode() == "ai"
    assert "Intel(R) UHD Graphics" in dlg.info_label.text()
    assert "device 1" in dlg.info_label.text()
    dlg.strength_slider.setValue(85)
    dlg.scale_combo.setCurrentIndex(1)
    dlg.keep_size_check.setChecked(True)
    calls_after_preview = log_file.read_text(encoding="utf-8").splitlines()
    # Only the single non-processing probe call should have run (never an inference run with -t 128)
    assert len(calls_after_preview) == 1
    assert "-t 128" not in calls_after_preview[0]

    # 2. Full AI run on Apply must pass -g 1 and -t 128
    out, _off, info = effects.enhance_upscale_detailed(
        img, scale=4, strength=80, mode="ai", realesrgan_bin=str(fake_bin),
    )
    assert info["used_ai"] is True
    assert info["gpu_id"] == 1
    assert "Intel" in info["gpu_name"]
    assert out.width() == 240 and out.height() == 160
    all_calls = log_file.read_text(encoding="utf-8").splitlines()
    assert len(all_calls) == 2
    assert "-g 1" in all_calls[1]
    assert "-t 128" in all_calls[1]


# ===================================================================== F5
def test_f5_export_undo_history_never_calls_set_index(qapp, monkeypatch):
    sc = CanvasScene(_make_img(200, 140))
    uid = sc.add_items([RectItem(QRectF(10, 10, 40, 30)).to_dict()], "Add Rect")[0]
    it = sc.item_by_uid(uid)
    sc.move_items([it], 5, 0)
    sc.move_items([it], 5, 0)  # merges with previous nudge
    sc.update_items([it], "Resize", rect=[10.0, 10.0, 60.0, 40.0])

    def _forbid_set_index(*_a, **_kw):
        raise AssertionError("export_undo_history must NEVER call undo_stack.setIndex()")

    monkeypatch.setattr(sc.undo_stack, "setIndex", _forbid_set_index)
    snaps, idx = sc.export_undo_history(max_steps=15)
    # Initial + Add + merged Move + Resize = 4 snapshots, idx == 3
    assert len(snaps) == 4
    assert idx == 3
    assert len(snaps[0]["items"]) == 0
    assert len(snaps[-1]["items"]) == 1
    assert snaps[-1]["items"][0]["x"] == pytest.approx(10.0) and snaps[-1]["items"][0]["y"] == pytest.approx(0.0)


def test_f5_consecutive_nudges_merge_and_different_selection_splits(qapp):
    sc = CanvasScene(_make_img(200, 140))
    u1 = sc.add_items([RectItem(QRectF(10, 10, 30, 30)).to_dict()], "Add 1")[0]
    u2 = sc.add_items([RectItem(QRectF(60, 10, 30, 30)).to_dict()], "Add 2")[0]
    it1, it2 = sc.item_by_uid(u1), sc.item_by_uid(u2)
    base_count = sc.undo_stack.count()

    for _ in range(6):
        sc.move_items([it1], 1.0, 0.0)
    assert sc.undo_stack.count() == base_count + 1
    assert it1.pos().x() == pytest.approx(6.0)

    # Nudging a different selection starts a new undo command
    sc.move_items([it2], 0.0, 2.0)
    sc.move_items([it2], 0.0, 2.0)
    assert sc.undo_stack.count() == base_count + 2
    assert it2.pos().y() == pytest.approx(4.0)

    # One Undo reverts all nudges of it2; next Undo reverts all 6 nudges of it1
    sc.undo_stack.undo()
    assert it2.pos().y() == pytest.approx(0.0)
    sc.undo_stack.undo()
    assert it1.pos().x() == pytest.approx(0.0)


def test_f5_single_command_per_drag_and_no_position_jump_on_save(qapp, tmp_path):
    lib = Library(tmp_path / "lib")
    cid = lib.add_capture(_make_img(200, 140), "DragTest")
    ed = EditorWidget(lib, Settings())
    ed.open_capture(cid)
    sc = ed.scene
    uid = sc.add_items([RectItem(QRectF(20, 20, 40, 30)).to_dict()], "Add Rect")[0]
    it = sc.item_by_uid(uid)
    before_drag_count = sc.undo_stack.count()

    # Simulate a multi-step drag: mid-drag pushes 0 commands and save_current defers
    sc._press_state = {uid: it.to_dict()}
    sc._press_index = sc.undo_stack.index()
    sc._dragging_item = True
    for step in range(1, 6):
        it.setPos(step * 10.0, step * 5.0)
        assert sc.undo_stack.count() == before_drag_count
        ed.save_current()  # must defer while interacting, no jump!
        assert it.pos().x() == pytest.approx(step * 10.0)
        assert it.pos().y() == pytest.approx(step * 5.0)

    # Commit on drop/release: pushes exactly ONE MoveItemsCommand
    after = it.to_dict()
    sc._dragging_item = False
    sc.undo_stack.push(
        MoveItemsCommand(sc, [(uid, (0.0, 0.0), (50.0, 25.0))], "Move", already_applied=True, mergeable=False)
    )
    sc._press_state = {}
    assert sc.undo_stack.count() == before_drag_count + 1

    # Save off GUI thread and verify item did not jump to (0, 0)
    write_threads: list[int] = []
    orig_write = lib.write_capture_files

    def _spy_write(*a, **kw):
        write_threads.append(threading.get_ident())
        return orig_write(*a, **kw)

    lib.write_capture_files = _spy_write
    gui_tid = threading.get_ident()
    ed.save_current()
    ed.wait_for_saves(timeout=5.0)
    assert it.pos().x() == pytest.approx(50.0)
    assert it.pos().y() == pytest.approx(25.0)
    assert write_threads and write_threads[0] != gui_tid

    # Persisted history reloads cleanly
    loaded = lib.load_history(cid)
    assert loaded is not None
    snaps, hidx = loaded
    assert len(snaps) >= 2
    assert hidx == len(snaps) - 1
    ed.shutdown()


# ===================================================================== F9
def test_f9_auto_fit_cap_72_floor_8_and_shrink_to_fit(qapp):
    it = TextItem(QRectF(0, 0, 400, 300))
    it.auto_fit = True
    # Giant box: start size capped at 72 pt, NOT 200 pt
    sz_empty = it.compute_auto_fit_size(it.rect, "")
    assert sz_empty == 72
    sz_short = it.compute_auto_fit_size(it.rect, "Hi")
    assert sz_short == 72

    # Long text in a smaller box shrinks to fit, never below 8
    small = QRectF(0, 0, 140, 60)
    sz_one = it.compute_auto_fit_size(small, "Hello")
    sz_long = it.compute_auto_fit_size(small, "This is a much longer paragraph that wraps across multiple lines inside the box.")
    assert 8 <= sz_long < sz_one <= 72

    # Extremely dense text floors at 8
    sz_tiny = it.compute_auto_fit_size(QRectF(0, 0, 60, 24), " ".join(["word"] * 80))
    assert sz_tiny == 8

    # Resizing the box in Auto mode re-fits font_size
    it.rect = QRectF(0, 0, 140, 60)
    it.text = "Sample text that fits nicely"
    it.font_size = it.compute_auto_fit_size(it.rect, it.text)
    old_sz = it.font_size
    it.move_handle("br", QPointF(260, 120), False)
    assert it.font_size > old_sz


def test_f9_manual_mode_grows_box_height_and_width_for_overlong_word(qapp):
    it = TextItem(QRectF(0, 0, 140, 44))
    it.auto_fit = False
    it.font_size = 20

    # Multi-line wrapped text: font stays 20, width stays 140, height grows
    r_multi = it.compute_manual_box_rect(
        "Line one wraps into line two and line three and line four easily",
        base_rect=QRectF(0, 0, 140, 44),
    )
    assert it.font_size == 20
    assert r_multi.width() == pytest.approx(140.0)
    assert r_multi.height() > 44.0

    # Single over-long word wider than 140px: width expands to fit it
    r_wide = it.compute_manual_box_rect(
        "SupercalifragilisticexpialidociousWord",
        base_rect=QRectF(0, 0, 140, 44),
    )
    assert it.font_size == 20
    assert r_wide.width() > 140.0


def test_f9_font_size_combo_auto_first_and_mode_switching(qapp, tmp_path):
    lib = Library(tmp_path / "lib")
    cid = lib.add_capture(_make_img(300, 200), "TextUI")
    ed = EditorWidget(lib, Settings())
    ed.open_capture(cid)
    sc = ed.scene

    # First entry in font-size field is "Auto"
    assert ed.font_spin.itemText(0) == "Auto"
    assert ed.font_spin.is_auto()

    # Add a TextItem (starts Auto)
    it_d = TextItem(QRectF(10, 10, 160, 60)).to_dict()
    it_d["text"] = "Hello world"
    it_d["auto_fit"] = True
    uid = sc.add_items([it_d], "Add Text")[0]
    it = sc.item_by_uid(uid)
    sc.clearSelection()
    it.setSelected(True)
    ed._sync_bar_from_item(it)
    assert ed.font_spin.is_auto()

    # Pick manual number 24 -> switches to Manual
    ed._on_text_font_size_chosen(24)
    assert it.auto_fit is False
    assert it.font_size == 24
    ed._sync_bar_from_item(it)
    assert not ed.font_spin.is_auto()
    assert ed.font_spin.current_size() == 24

    # Pick Auto -> switches back to Auto and re-fits
    ed._on_text_font_size_chosen(None)
    assert it.auto_fit is True
    assert it.font_size == it.compute_auto_fit_size(it.rect, it.text)
    ed.shutdown()


# ===================================================================== F10
def test_f10_semver_throttle_highlights_and_asset_selection():
    assert parse_semver("v5.0.2") == (5, 0, 2)
    assert parse_semver("5.1.0") == (5, 1, 0)
    assert is_newer_version("5.0.3", "5.0.2") is True
    assert is_newer_version("5.0.2", "5.0.2") is False
    assert is_newer_version("5.0.1", "5.0.2") is False

    now = 1_700_000_000.0
    assert should_check_now(0.0, now=now) is True
    assert should_check_now(now - 3600, now=now) is False
    assert should_check_now(now - 86401, now=now) is True

    hl = extract_highlights("## What's New\n- Faster moves\n- **GPU selection** for AI Enhance\n")
    assert "Faster moves" in hl
    assert "GPU selection" in hl

    assets = [
        {"name": "squibild_5.0.3_amd64.deb", "browser_download_url": "https://example/a.deb"},
        {"name": "Squibild-5.0.3-x86_64.AppImage", "browser_download_url": "https://example/a.AppImage"},
        {"name": "Squibild-Setup-5.0.3.exe", "browser_download_url": "https://example/a.exe"},
    ]
    assert select_release_asset(assets, "deb")["name"].endswith(".deb")
    assert select_release_asset(assets, "appimage")["name"].endswith(".AppImage")
    assert select_release_asset(assets, "windows")["name"].endswith(".exe")
    assert select_release_asset(assets, "snap") is None
    assert select_release_asset(assets, "flatpak") is None


def test_f10_check_latest_release_mocked_newer_uptodate_and_offline():
    payload = {
        "tag_name": "v5.9.0",
        "html_url": "https://github.com/jpalmercht-create/squibild/releases/tag/v5.9.0",
        "body": "- Auto/Manual text sizing\n- Faster per-action saves",
        "assets": [{"name": "squibild_5.9.0_amd64.deb", "browser_download_url": "https://example/5.9.0.deb"}],
    }
    info, err = check_latest_release("5.0.2", fetcher=lambda _u, _t: payload)
    assert err == ""
    assert info is not None
    assert info.version == "5.9.0"
    assert "Auto/Manual" in info.highlights

    # Up to date
    info2, err2 = check_latest_release("5.9.0", fetcher=lambda _u, _t: payload)
    assert err2 == ""
    assert info2 is None

    # Offline / error handled cleanly
    def _offline(_u, _t):
        raise OSError("Network unreachable")

    info3, err3 = check_latest_release("5.0.2", fetcher=_offline)
    assert info3 is None
    assert "Network unreachable" in err3


def test_f10_banner_skip_settings_and_help_menu(qapp, tmp_path):
    s = Settings()
    assert s.check_updates is True
    sd = SettingsDialog(s)
    assert sd.check_updates.isChecked() is True

    lib = Library(tmp_path / "lib")
    win = MainWindow(library=lib, settings=s)
    assert hasattr(win, "act_check_updates")
    assert "Check for Updates" in win.act_check_updates.text()

    info = UpdateInfo(
        version="5.9.0",
        tag_name="v5.9.0",
        html_url="https://github.com/jpalmercht-create/squibild/releases/tag/v5.9.0",
        highlights="• Faster saves  • Better AI Enhance",
        assets=[{"name": "squibild_5.9.0_amd64.deb", "browser_download_url": "https://example/5.9.0.deb"}],
    )
    win._on_update_check_result(info, "", manual=False)
    assert not win.update_banner.isHidden()
    assert "5.9.0" in win.update_banner.title_label.text()

    # Clicking Skip this version hides banner and suppresses future auto banners for 5.9.0
    win.update_banner.btn_skip.click()
    assert win.update_banner.isHidden()
    assert win.settings.skipped_update_version == "5.9.0"
    win._on_update_check_result(info, "", manual=False)
    assert win.update_banner.isHidden()

    # Snap/Flatpak banner never shows Update now button and notes store auto-updates
    banner = UpdateBanner()
    banner.show_update(info, install_type="snap")
    assert banner.btn_update.isHidden()
    assert "Snap Store" in banner.notes_label.text()
    banner.show_update(info, install_type="flatpak")
    assert banner.btn_update.isHidden()
    assert "Flatpak" in banner.notes_label.text()
    win.close()
