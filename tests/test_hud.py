"""Generated, deliberately simple player gauges. No screenshots or desktop access."""

import ctypes as c
import os
from pathlib import PureWindowsPath
from types import SimpleNamespace

import numpy as np
import pytest

from dsany.hud import BarTracker, Reader, measure
from dsany.window_read import WindowReader, scale_bounds


def _elden(hp=180, fp=84, stamina=146):
    a = np.full((56, 801, 3), 12, dtype=np.uint8)
    for y, length, rgb in ((13, hp, [95, 27, 21]), (29, fp, [23, 68, 86]), (45, stamina, [33, 74, 51])):
        a[y - 3 : y + 4, 16 : 16 + length] = rgb
    return [a]


def _sekiro(hp=147, posture=75):
    a = np.full((35, 470, 3), 31, dtype=np.uint8)
    a[12:22, 25 : 25 + hp] = [161, 68, 47]
    b = np.full((29, 400, 3), 67, dtype=np.uint8)
    b[11:20, 200 - posture : 201 + posture] = [177, 158, 42]
    b[11:20, 199:202] = [209, 211, 213]
    return [a, b]


def _boss(slots=(0, 1), hp=206, posture=96):
    corner = np.full((53, 246, 3), 29, dtype=np.uint8)
    corner[34:44, 12 : 12 + hp] = [96, 34, 32]
    y, x = np.ogrid[:53, :246]
    for slot in slots:
        distance = (x - 20 - 25 * slot) ** 2 + (y - 18) ** 2
        corner[distance <= 75] = [203, 32, 21]
        corner[distance <= 13] = [248, 168, 94]
    return _sekiro() + [corner, _sekiro(posture=posture)[1]]


def test_two_boss_bars_and_marker_anchor_are_independent_of_player_bars():
    values = measure("sekiro", _boss())
    assert values == dict(hp=147, posture=75, markers=0b11, enemy_hp=206, enemy_posture=96)
    # A window in front of the upper bars must not erase the player's own HUD.
    player = dict(hp=147, posture=75)
    assert measure("sekiro", _boss(())) == player
    assert measure("sekiro", _boss(hp=0, posture=0)) == player
    cropped = _boss()
    cropped[2][10:27, 41:49] = [170, 28, 19]
    assert measure("sekiro", cropped) == player
    cropped[2][10:27] = [248, 168, 94]
    assert measure("sekiro", cropped) == player


@pytest.mark.parametrize("remaining", [(0,), (1,)])
def test_only_one_stable_lost_marker_cues(remaining):
    reader = Reader("sekiro")
    reader.configure(r"C:\Games\Sekiro")
    frames = iter([_boss()] * 3 + [_boss(remaining)] * 9)
    reader.screen = SimpleNamespace(read=lambda *_: next(frames))
    pulses = [row for i in range(12) for row in reader.poll(10 + 0.05 * i) if row["event"] != "state"]
    assert pulses == [{"game": "sekiro", "event": "fewer_markers"}]


@pytest.mark.parametrize(
    "series",
    [
        [3, 3, 0, 0, 0],
        [3, 3, 1, 1, 3],
        [3, 3, 4, 4, 4],
        [7, 7, 1, 1, 1],
        [1, 1, 3, 3, 3],
        [3, 3, None, 1, 1, 1],
        [1, 3, 1, 1, 1],
    ],
)
def test_missing_replaced_flickering_or_multiple_markers_are_not_a_verdict(series):
    tracker = BarTracker()
    for n, mask in enumerate(series):
        assert not tracker.observe(dict(markers=mask) if mask is not None else None, n * 0.05)


def test_marker_change_and_time_gap_rebaseline_enemy_bars():
    tracker = BarTracker()
    for n, mask, hp in [
        (1, 3, 190),
        (1.05, 3, 190),
        (1.10, 1, 50),
        (1.15, 1, 50),
        (2.0, 1, 24),
        (2.05, 1, 24),
    ]:
        assert not tracker.observe(dict(markers=mask, enemy_hp=hp), n)


@pytest.mark.parametrize("size", [(1280, 720), (1600, 900), (1920, 1080), (2560, 1440), (3840, 2160)])
def test_hud_strips_only(size):
    x, y, w, h = scale_bounds((114, 29, 915, 85), size)
    assert (x, y) == (round(114 * size[0] / 1600), round(29 * size[1] / 900))
    assert x + w <= size[0] and y + h <= size[1]
    assert 0 < w * h < size[0] * size[1] * 0.04


@pytest.mark.parametrize("size", [(0, 0), (1024, 576), (3440, 1440), (4096, 2160), (1920, 1200)])
def test_invalid_scale_rejected(size):
    with pytest.raises(ValueError):
        scale_bounds((114, 29, 915, 85), size)


@pytest.mark.parametrize("box", [(0, 0, 1600, 900), (-1, 0, 1600, 6), (0, 2, 1610, 3)])
def test_outside_client_or_large_capture_rejected(box):
    with pytest.raises(ValueError):
        scale_bounds(box, (1920, 1080))


def test_hp_and_symmetric_posture_only():
    crops = _sekiro()
    assert measure("sekiro", crops) == dict(hp=147, posture=75)
    crops[1][:, 201:] = 0
    assert measure("sekiro", crops) == dict(hp=147)
    crops[0][:] = [161, 68, 47]
    assert measure("sekiro", crops) is None


def test_sekiro_untrusted_centre():
    crops = _sekiro()
    crops[1][:, 198:203] = [177, 158, 42]
    assert measure("sekiro", crops) == dict(hp=147)


def test_elden_three_distinct_bars_and_small_gaps():
    crops = _elden()
    crops[0][:, 31:33] = 0
    assert measure("eldenring", crops) == dict(hp=180, fp=84, stamina=146)
    crops[0][26:32] = 0
    assert measure("eldenring", crops) is None


def test_no_claims_on_hidden_shifted_or_noisy_interface():
    assert measure("eldenring", [np.roll(_elden()[0], 33, axis=1)]) is None
    assert measure("eldenring", [np.zeros_like(_elden()[0])]) is None
    rng = np.random.default_rng(10)
    for _ in range(30):
        noise = rng.integers(0, 255, _elden()[0].shape, dtype=np.uint8)
        assert measure("eldenring", [noise]) is None


@pytest.mark.parametrize(
    "key,first,second",
    [
        ("hp", 160, 102),
        ("posture", 43, 107),
        ("enemy_posture", 50, 80),
        ("enemy_hp", 185, 141),
        ("fp", 132, 116),
        ("stamina", 201, 140),
    ],
)
def test_two_baselines_and_two_changes_then_silence(key, first, second):
    t = BarTracker()
    results = []
    for n, value in enumerate([first, first, second, second, second, second, first, first, first]):
        results.extend(t.observe({key: value}, 20 + n * 0.05))
    assert results == [{"event": "bar_" + key, "pixels": abs(second - first)}]


@pytest.mark.parametrize(
    "series",
    [
        [80, 80, 2, 80],
        [80, 80, 77, 77],
        [80, 80, None, 40, 40],
        [80, 60, 55, 55],
    ],
)
def test_single_frame_animation_disappearance_and_noise_do_not_fire(series):
    t = BarTracker()
    for n, v in enumerate(series):
        assert not t.observe(None if v is None else {"hp": v}, n * 0.05)


def test_time_gaps_and_a_lost_bar_rearm():
    t = BarTracker()
    for n, values in [
        (1, {"posture": 50}),
        (1.05, {"posture": 50}),
        (1.5, {"posture": 100}),
        (1.55, {"posture": 100}),
        (1.6, {"hp": 200}),
        (1.65, {"posture": 135}),
        (1.7, {"posture": 135}),
    ]:
        assert not t.observe(values, n)


def test_non_foreground_drops_history_and_releases():
    r = Reader("sekiro")
    r.configure(r"C:\Games\Sekiro")
    assert r.expected == PureWindowsPath("C:/Games/Sekiro/sekiro.exe")
    inputs = iter([_sekiro(), _sekiro(), _sekiro(97), _sekiro(97), None, None, _sekiro(69)])
    r.screen = SimpleNamespace(read=lambda *_: next(inputs))
    assert [len(r.poll(20 + i * 0.05)) for i in range(3)] == [1, 1, 1]
    assert r.poll(20.15)[1]["event"] == "bar_hp"
    assert r.poll(20.2) == [dict(game="sekiro", event="reset")]
    assert not r.poll(20.25)
    assert r.poll(20.3) == [dict(game="sekiro", event="state")]
    r.configure(None)
    assert not r.poll(20.35)


@pytest.mark.parametrize("failure", [OSError, ValueError, AttributeError])
def test_screen_unavailable_no_pixels_or_paths_in_status(failure):
    def read(*args):
        raise failure("private")

    r = Reader("eldenring")
    r.configure(r"C:\Games\Elden")
    assert r.expected == PureWindowsPath("C:/Games/Elden/Game/eldenring.exe")
    r.screen = SimpleNamespace(read=read)
    assert r.poll(100) == []
    assert r.unavailable and "private" not in r.message


def test_foreground_handle_never_falls_back_to_desktop_or_another_exe():
    r = WindowReader.__new__(WindowReader)
    r.front = lambda: 0
    expected = PureWindowsPath("C:/Games/Sekiro/sekiro.exe")
    assert r.read(expected, ()) is None
    r.front = lambda: 20
    r.visible = lambda _: True
    r.iconic = lambda _: False

    def pid(window, out):
        out._obj.value = 11
        return 1

    def query(process, flags, buffer, size):
        buffer.value = r"C:\Other\sekiro.exe"
        return True

    r.pid = pid
    r.open_process = lambda flags, inherit, pid: 49 if flags == 0x1000 else None
    r.image_path = query
    closed = []
    r.close = closed.append
    assert r.read(expected, ()) is None
    assert closed == [49]


@pytest.mark.skipif(os.name != "nt", reason="in-memory Win32 GDI test")
def test_windows_memory_dc_real_bgra_rows_copy_and_resize_without_reading_desktop():
    import struct

    r = WindowReader()
    source = r.create(None)  # a private memory DC, not a window or a screen DC
    target = r.create(source)
    assert source and target
    bits = c.c_void_p()
    header = struct.pack("<IiiHHIIiiII", 40, 1600, -900, 1, 32, 0, 0, 0, 0, 0, 0)
    bitmap = r.dib(source, header, 0, c.byref(bits), None, 0)
    assert bitmap and bits.value
    old = r.select(source, bitmap)
    try:
        raw = np.frombuffer((c.c_ubyte * (1600 * 900 * 4)).from_address(bits.value), np.uint8)
        arr = raw.reshape(900, 1600, 4)
        arr[29:85, 114:915, 2::-1] = _elden()[0]
        for _ in range(16):
            strip = r._strip(source, target, (114, 29, 915, 85), (1600, 900))
        assert np.array_equal(strip, _elden()[0])
        assert measure("eldenring", [strip]) == dict(hp=180, fp=84, stamina=146)
        arr[:] = 0
        assert np.array_equal(strip, _elden()[0])
    finally:
        r.select(source, old)
        r.delete(bitmap)
        r.destroy(target)
        r.destroy(source)
