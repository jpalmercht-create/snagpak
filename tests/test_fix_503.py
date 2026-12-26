"""Tests for Squibild 5.0.3: AI Enhance model choice, size-based estimates, no short timeout."""
import os
import stat
import sys
import time

import pytest

from squibild import effects
from squibild.editor import EditorWidget, EnhanceDialog


def _make_img(w=80, h=60, color="#336699"):
    from squibild.qt import QImage, QColor
    img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor(color))
    return img


def _mock_binary(tmp_path, log_file, sleep_s: float = 0.0):
    fake_bin = tmp_path / "realesrgan-ncnn-vulkan"
    fake_bin.write_text(
        f"#!{sys.executable}\n"
        "import sys, pathlib, time\n"
        "from PIL import Image\n"
        f"with open({str(log_file)!r}, 'a') as fh:\n"
        "    fh.write(' '.join(sys.argv[1:]) + '\\n')\n"
        "sys.stderr.write('[0 Intel(R) UHD Graphics (CML GT2)]  queueC=0[1]\\n')\n"
        "sys.stderr.write('[1 llvmpipe (LLVM 19.1.7, 256 bits)]  queueC=0[1]\\n')\n"
        "args = sys.argv[1:]\n"
        "in_p = args[args.index('-i') + 1] if '-i' in args else ''\n"
        "out_p = args[args.index('-o') + 1] if '-o' in args else ''\n"
        "sc = int(args[args.index('-s') + 1]) if '-s' in args else 4\n"
        "if not pathlib.Path(in_p).is_file():\n"
        "    sys.exit(1)\n"
        f"time.sleep({sleep_s!r})\n"
        "im = Image.open(in_p).convert('RGBA')\n"
        "im.resize((im.width * sc, im.height * sc)).save(out_p, 'PNG')\n",
        encoding="utf-8",
    )
    fake_bin.chmod(fake_bin.stat().st_mode | stat.S_IXUSR)
    return fake_bin


def _inference_calls(log_file):
    if not log_file.exists():
        return []
    return [ln for ln in log_file.read_text(encoding="utf-8").splitlines() if "-t 128" in ln or "-t " in ln]


# ------------------------------------------------------------- model choice
def test_default_model_is_animevideov3_for_both_scales():
    for sc in (2, 4):
        cmd = effects.build_realesrgan_cmd("/bin/x", "/tmp/in.png", "/tmp/out.png", sc)
        assert cmd[cmd.index("-n") + 1] == "realesr-animevideov3"
        assert cmd[cmd.index("-s") + 1] == str(sc)


def test_photos_model_uses_x4plus_and_runs_4x_for_2x_requests():
    cmd4 = effects.build_realesrgan_cmd("/bin/x", "i", "o", 4, model="photos")
    assert cmd4[cmd4.index("-n") + 1] == "realesrgan-x4plus"
    assert cmd4[cmd4.index("-s") + 1] == "4"
    cmd2 = effects.build_realesrgan_cmd("/bin/x", "i", "o", 2, model="photos")
    assert cmd2[cmd2.index("-n") + 1] == "realesrgan-x4plus"
    # x4plus is a native 4x network: run -s 4, downsample to 2x afterwards
    assert cmd2[cmd2.index("-s") + 1] == "4"
    assert effects.normalize_ai_model(None) == "screenshots"
    assert effects.normalize_ai_model("realesrgan-x4plus") == "photos"


def test_gpu_selection_still_prefers_intel_over_llvmpipe():
    devs = effects.parse_vulkan_devices(
        "[0 Intel(R) UHD Graphics (CML GT2)]  queueC=0[1]\n[1 llvmpipe (LLVM 19.1.7, 256 bits)]  queueC=0[1]\n"
    )
    sel = effects.select_vulkan_gpu(devs)
    assert sel["gpu_id"] == 0 and "Intel" in sel["gpu_name"] and sel["is_cpu_only"] is False
    sel2 = effects.select_vulkan_gpu([(0, "llvmpipe (LLVM 19)"), (1, "Intel(R) UHD Graphics")])
    assert sel2["gpu_id"] == 1


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX mock script")
def test_photos_2x_downsamples_4x_output_to_2x(qapp, tmp_path):
    effects.clear_vulkan_probe_cache()
    log = tmp_path / "calls.log"
    fake = _mock_binary(tmp_path, log)
    img = _make_img(60, 40)
    out, _off, info = effects.enhance_upscale_detailed(
        img, scale=2, strength=100, mode="ai", realesrgan_bin=str(fake), model="photos",
    )
    assert info["used_ai"] is True
    assert info["model"] == "photos"
    assert out.width() == 120 and out.height() == 80
    call = _inference_calls(log)[-1]
    assert "-n realesrgan-x4plus" in call and "-s 4" in call and "-g 0" in call

    out4, _off, info4 = effects.enhance_upscale_detailed(
        img, scale=4, strength=100, mode="ai", realesrgan_bin=str(fake),
    )
    assert info4["used_ai"] is True and info4["model"] == "screenshots"
    assert out4.width() == 240 and out4.height() == 160
    call4 = _inference_calls(log)[-1]
    assert "-n realesr-animevideov3" in call4 and "-s 4" in call4


# ------------------------------------------------------------- estimates
def test_estimates_match_laptop_calibration():
    anime = effects.estimate_ai_enhance_seconds(400, 300, 4, "screenshots", tile_size=128)
    photos = effects.estimate_ai_enhance_seconds(400, 300, 4, "photos", tile_size=128)
    assert 1.7 <= anime <= 3.0
    assert 42.4 <= photos <= 46.0
    # 1920x1080 at 4x: fast model well under a minute-ish, photos ~12 minutes
    a_hd = effects.estimate_ai_enhance_seconds(1920, 1080, 4, "screenshots")
    p_hd = effects.estimate_ai_enhance_seconds(1920, 1080, 4, "photos")
    assert 25 <= a_hd <= 40
    assert 650 <= p_hd <= 800
    # Scales linearly with pixels
    assert effects.estimate_ai_enhance_seconds(800, 600, 4, "photos") > 3.5 * photos


def test_estimate_scales_with_tile_size(monkeypatch):
    monkeypatch.delenv("SQUIBILD_REALESRGAN_TILE", raising=False)
    base = effects.estimate_ai_enhance_seconds(1920, 1080, 4, "photos", tile_size=128)
    small = effects.estimate_ai_enhance_seconds(1920, 1080, 4, "photos", tile_size=64)
    big = effects.estimate_ai_enhance_seconds(1920, 1080, 4, "photos", tile_size=256)
    assert small > base > big
    monkeypatch.setenv("SQUIBILD_REALESRGAN_TILE", "64")
    assert effects.estimate_ai_enhance_seconds(1920, 1080, 4, "photos") == pytest.approx(small)


def test_format_estimate_text():
    assert effects.format_enhance_estimate(2.2) == "about 2 seconds"
    assert effects.format_enhance_estimate(43.4).startswith("about 4")
    assert "minute" in effects.format_enhance_estimate(734)


def test_dialog_model_choice_and_estimate_and_slow_warning(qapp, tmp_path, monkeypatch):
    monkeypatch.delenv("SQUIBILD_REALESRGAN_TILE", raising=False)
    effects.clear_vulkan_probe_cache()
    log = tmp_path / "calls.log"
    fake = _mock_binary(tmp_path, log)

    dlg = EnhanceDialog(_make_img(400, 300), realesrgan_path=str(fake))
    assert dlg.model() == "screenshots"
    assert dlg.model_combo.itemText(0) == "Screenshots & graphics (fast)"
    assert dlg.model_combo.itemText(1) == "Photos (high detail, slow)"
    assert dlg.mode() == "ai"
    assert "about" in dlg.estimate_label.text() and "second" in dlg.estimate_label.text()
    assert not dlg.slow_warning_label.isVisibleTo(dlg)
    # Changing model/scale never runs AI inference (only the probe ran)
    dlg.model_combo.setCurrentIndex(1)
    assert dlg.model() == "photos"
    assert _inference_calls(log) == []
    dlg.close()

    big = EnhanceDialog(_make_img(1920, 1080), realesrgan_path=str(fake))
    big.scale_combo.setCurrentIndex(1)
    assert "second" in big.estimate_label.text()
    assert not big.slow_warning_label.isVisibleTo(big)
    big.model_combo.setCurrentIndex(1)
    assert "minute" in big.estimate_label.text()
    assert big.slow_warning_label.isVisibleTo(big)
    assert "slow" in big.slow_warning_label.text().lower()
    # Fast mode: no AI estimate shown
    big.mode_combo.setCurrentIndex(big.mode_combo.findData("lanczos"))
    assert big.estimate_label.text() == ""
    assert not big.model_combo.isEnabled()
    big.close()


# ------------------------------------------------------------- no short timeout
def test_default_has_no_short_timeout_only_generous_hang_guard():
    import inspect
    sig = inspect.signature(effects.enhance_upscale_detailed)
    assert sig.parameters["timeout"].default is None
    est = effects.estimate_ai_enhance_seconds(1920, 1080, 4, "photos")
    guard = effects.ai_hang_guard_seconds(est)
    assert guard >= 30 * 60
    assert guard >= 3 * est  # far above the expected run time
    huge = effects.estimate_ai_enhance_seconds(3840, 2160, 4, "photos")
    assert effects.ai_hang_guard_seconds(huge) > huge
    import squibild.editor as ed
    src = inspect.getsource(ed.EditorWidget._run_enhance_async)
    assert "timeout=90" not in src


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX mock script")
def test_slow_ai_run_is_not_killed_by_default(qapp, tmp_path):
    effects.clear_vulkan_probe_cache()
    log = tmp_path / "calls.log"
    fake = _mock_binary(tmp_path, log, sleep_s=2.5)
    img = _make_img(60, 40)
    t0 = time.monotonic()
    out, _off, info = effects.enhance_upscale_detailed(
        img, scale=4, strength=100, mode="ai", realesrgan_bin=str(fake), model="photos",
    )
    assert time.monotonic() - t0 >= 2.5
    assert info["used_ai"] is True
    assert info["fallback_reason"] == ""
    assert "estimated_seconds" in info


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX mock script")
def test_cancel_still_works_without_timeout(qapp, tmp_path):
    effects.clear_vulkan_probe_cache()
    log = tmp_path / "calls.log"
    fake = _mock_binary(tmp_path, log, sleep_s=20.0)
    img = _make_img(60, 40)
    t0 = time.monotonic()
    _out, _off, info = effects.enhance_upscale_detailed(
        img, scale=4, strength=100, mode="ai", realesrgan_bin=str(fake),
        cancel_check=lambda: time.monotonic() - t0 > 1.0,
    )
    assert info["cancelled"] is True
    assert time.monotonic() - t0 < 10
