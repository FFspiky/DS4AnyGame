"""Offline layout and lifecycle tests. Nothing here opens an OS mapping."""

import ctypes
import math
import struct
from collections import Counter
from types import SimpleNamespace

import pytest

from dsany import assettocorsa as ac
from dsany.protocol import OFF
from dsany.telemetry import ForzaEffects, parse_forza

AC, ACC = 244210, 805550


class Pages:
    """Simulate 64-bit Win32 handles and addresses using bytearrays only."""

    def __init__(self):
        self.graphics = bytearray(1588)
        self.physics = bytearray(800)
        self.static = bytearray(784)
        self.handles = {}
        self.views = {}
        self.opened, self.closed, self.unmapped = [], [], []
        self.reads = []
        self.fail = None
        self.hook = None
        self.version(AC)
        self.frame(7)
        self.status(2)

    def version(self, game):
        self.static[:] = bytes(len(self.static))
        sm, build = ("1.7", "1.16.4") if game == AC else ("1.8.12", "1.10.3")
        struct.pack_into("<30s30s", self.static, 0, sm.encode("utf-16-le"), build.encode("utf-16-le"))
        struct.pack_into("<66s", self.static, 68, "model_1".encode("utf-16-le"))
        self.static[200:398] = b"X" * 198
        struct.pack_into("<ffi", self.static, 404, 720.0, 510.0, 7800)
        struct.pack_into("<4f", self.static, 420, 0.1, 0.2, 0.3, 0.4)

    def status(self, status, packet=90):
        struct.pack_into("<Ii", self.graphics, 0, packet, status)

    def frame(self, packet, gear=3):
        struct.pack_into("<Ifff", self.physics, 0, packet, 0.6, 0.05, 35.0)
        struct.pack_into("<iiff", self.physics, 16, gear, 5400, -0.35, 126.0)
        struct.pack_into("<3f", self.physics, 44, 0.1, -0.5, 0.2)
        struct.pack_into("<4f", self.physics, 56, -0.1, 0.2, -0.3, 0.4)
        struct.pack_into("<4f", self.physics, 184, 0.01, 0.04, 0.09, 0.16)
        struct.pack_into("<f", self.physics, 364, 0.25)
        struct.pack_into("<i", self.physics, 416, 0)
        struct.pack_into("<4f", self.physics, 640, 0.015, -0.03, 0.18, 0)
        struct.pack_into("<4f", self.physics, 656, 0.014, -0.028, 0, 0.14)
        struct.pack_into("<f", self.physics, 784, -0.6)

    def OpenFileMappingW(self, access, inherit, name):
        assert (access, inherit) == (4, False)
        assert name in {r"Local\acpmf_physics", r"Local\acpmf_static", r"Local\acpmf_graphics"}
        page = name.removeprefix("Local\\acpmf_")
        self.opened.append(page)
        if self.fail == ("open", page):
            return 0
        handle = 0x100000000 + len(self.opened)
        self.handles[handle] = page
        return handle

    def MapViewOfFile(self, handle, access, high, low, size):
        page = self.handles[handle]
        assert (access, high, low) == (4, 0, 0)
        assert 0 < size <= len(getattr(self, page))
        if self.fail == ("map", page):
            return 0
        base = handle * 4096
        self.views[base] = page, size
        return base

    def UnmapViewOfFile(self, base):
        page, _ = self.views.pop(base)
        self.unmapped.append(page)
        return self.fail != ("unmap", page)

    def CloseHandle(self, handle):
        page = self.handles.pop(handle)
        self.closed.append(page)
        return self.fail != ("close", page)

    def copy(self, address, length):
        base = address & ~4095
        page, size = self.views[base]
        offset = address - base
        assert 0 <= offset < offset + length <= size
        if page == "static":
            assert offset + length <= 134 or offset >= 412
        self.reads.append((page, offset, length))
        if self.hook:
            self.hook(page)
        if self.fail == ("read", page):
            raise OSError("simulated read failure")
        return bytes(getattr(self, page)[offset : offset + length])


@pytest.fixture
def pages(monkeypatch):
    memory = Pages()
    monkeypatch.setattr(ac, "_kernel32", lambda: memory)
    monkeypatch.setattr(ac, "_COPY", memory.copy)
    return memory


@pytest.fixture
def reader(pages):
    instance = ac.AssettoReader()
    yield instance
    instance.close()
    assert not pages.handles and not pages.views


def test_ac_contract_and_units(reader, pages):
    sample = reader.poll(AC, 12.345)
    assert reader.error is None
    assert sample.keys() == parse_forza(bytes(323)).keys()
    assert sample["active"] and sample["layout"] == "AC" and sample["timestamp"] == 12345
    assert sample["bytes"] == 420 and sample["speed"] == 126
    assert sample["rpm"] == 5400 and sample["max_rpm"] == 7800 and sample["gear"] == 2
    assert [sample[x] for x in ("throttle", "brake", "clutch", "steer")] == pytest.approx(
        [0.6, 0.05, 0.25, -0.35]
    )
    assert sample["accel_y"] == pytest.approx(-4.903325)
    assert sample["slip"] == pytest.approx([0.1, 0.2, 0.3, 0.4])
    assert sample["suspension"] == pytest.approx([0.1, 0.2, 0.3, 0.4])
    assert sample["slip_angle"] == sample["water"] == sample["surface"] == [0] * 4
    assert not any(sample["strip"]) and sample["torque"] == sample["smash_mass"] == 0
    assert all(start + n <= 420 for page, start, n in pages.reads if page == "physics")
    assert "model_1" not in str(sample)


def test_acc_extended_fields_and_reserved_slots(reader, pages):
    pages.version(ACC)
    struct.pack_into("<4f", pages.static, 420, *([math.nan] * 4))
    struct.pack_into("<f", pages.physics, 588, 200.0)
    t = reader.poll(ACC, 10)
    assert t["layout"] == "ACC" and t["bytes"] == 788 and t["max_rpm"] == 7800
    assert t["slip"] == pytest.approx([0.1, 0.2, 1.2, 0])
    assert t["slip_angle"] == pytest.approx([0.1, 0.2, 0, 1])
    assert t["combined_slip"] == pytest.approx([0.1, 0.2, 0.3, 0.4])
    assert t["surface"] == pytest.approx([0.6] * 4) and not any(t["strip"])
    assert t["suspension"] == pytest.approx([0.01 / 0.15, 0.04 / 0.15, 0.6, 1])
    assert all(start + n <= 416 for page, start, n in pages.reads if page == "static")
    fx = ForzaEffects().update(t, 10, 0.8)
    assert "驱动轮打滑" in fx.label and 0 < fx.amplitude_r <= 0.65


def test_old_acc_uses_common_prefix(reader, pages):
    pages.version(ACC)
    struct.pack_into("<30s", pages.static, 0, "1.7.4".encode("utf-16-le"))
    pages.physics = pages.physics[:420]
    t = reader.poll(ACC, 1)
    assert t["layout"] == "ACC" and t["bytes"] == 420
    assert t["slip"] == pytest.approx([0.1, 0.2, 0.3, 0.4])
    assert not any(t["surface"])


def test_acc_travel_scale_and_single_outlier(reader, pages):
    pages.version(ACC)
    struct.pack_into("<4f", pages.physics, 184, 15, 30, 45, 60)
    assert reader.poll(ACC, 1)["suspension"] == pytest.approx([0.1, 0.2, 0.3, 0.4])
    pages.frame(8)
    struct.pack_into("<4f", pages.physics, 184, 0.015, 0.03, 0.045, 3)
    assert reader.poll(ACC, 1.02)["suspension"] == pytest.approx([0.1, 0.2, 0.3, 1])


@pytest.mark.parametrize("raw, expected", [(0, 0), (1, 11), (2, 1), (7, 6)])
def test_forza_gear_encoding(reader, pages, raw, expected):
    pages.frame(1, raw)
    assert reader.poll(AC, 0)["gear"] == expected


def test_only_new_physics_triggers_and_timestamp_wrap(reader, pages):
    effects = ForzaEffects()
    start = (2**32 - 5) / 1000
    pages.frame(0xFFFFFFFF)
    t = reader.poll(AC, start)
    effects.update(t, start, 1)
    pages.status(2, 91)
    assert reader.poll(AC, start + 0.01) is None
    pages.frame(0, 4)
    t = reader.poll(AC, start + 0.02)
    assert t["timestamp"] == 15
    fx = effects.update(t, start + 0.02, 1)
    assert "换挡" in fx.label and fx.amplitude_r > 0
    assert reader.poll(AC, start + 0.03) is None
    assert Counter(pages.opened) == {"graphics": 1, "physics": 1, "static": 1}


@pytest.mark.parametrize("status", [0, 1, 3])
def test_pause_replay_or_off_releases_even_with_frozen_physics(reader, pages, status):
    effects = ForzaEffects()
    effects.update(reader.poll(AC, 1), 1, 1)
    pages.status(status)
    quiet = reader.poll(AC, 1.01)
    assert quiet["active"] is False and quiet["throttle"] == 0
    fx = effects.update(quiet, 1.01, 1)
    assert fx.left == fx.right == OFF and effects.last is None
    assert reader.poll(AC, 1.02) is None
    pages.status(2)
    assert reader.poll(AC, 1.03) is None
    pages.frame(8)
    assert reader.poll(AC, 1.04)["active"]


def test_menu_without_physics_and_ai_control(reader, pages):
    pages.status(0)
    assert not reader.poll(AC, 0)["active"]
    assert pages.opened == ["graphics"]
    pages.status(2)
    struct.pack_into("<i", pages.physics, 416, 1)
    assert not reader.poll(AC, 0.1)["active"]
    assert reader.poll(AC, 0.2) is None


def test_car_change_resets_feedback_and_bad_static_defaults(reader, pages):
    fx = ForzaEffects()
    a = reader.poll(AC, 1)
    fx.update(a, 1, 1)
    struct.pack_into("<66s", pages.static, 68, "model_2".encode("utf-16-le"))
    struct.pack_into("<i", pages.static, 412, -1)
    struct.pack_into("<4f", pages.static, 420, 0, math.nan, math.inf, 0.4)
    pages.frame(8, 6)
    b = reader.poll(AC, 1.02)
    assert a["car"] != b["car"] and b["max_rpm"] == 9000
    assert b["suspension"] == pytest.approx([0.01 / 0.15, 0.04 / 0.15, 0.6, 0.4])
    assert "换挡" not in fx.update(b, 1.02, 1).label


def test_clamps_and_no_fake_impacts(reader, pages):
    struct.pack_into("<ff", pages.physics, 4, 3, -1)
    struct.pack_into("<ff", pages.physics, 24, -5, -10)
    struct.pack_into("<4f", pages.physics, 56, -55, 10, 0, 0.2)
    struct.pack_into("<4f", pages.physics, 184, -1, 2, -3, 4)
    struct.pack_into("<5f", pages.physics, 224, 2, 3, 4, 5, 6)
    t = reader.poll(AC, 1)
    assert [t[k] for k in ("throttle", "brake", "steer", "speed")] == [1, 0, -1, 0]
    assert t["slip"] == pytest.approx([3, 3, 0, 0.2])
    assert t["suspension"] == [0, 1, 0, 1]
    assert t["smash_mass"] == t["smash_delta"] == 0


@pytest.mark.parametrize(
    "fault",
    [
        ("open", "graphics"),
        ("open", "static"),
        ("open", "physics"),
        ("map", "graphics"),
        ("map", "static"),
        ("map", "physics"),
        ("read", "graphics"),
        ("read", "static"),
        ("read", "physics"),
    ],
)
def test_partial_open_or_read_failure_closes_everything_and_retries(reader, pages, fault):
    pages.fail = fault
    assert reader.poll(AC, 30) is None
    assert reader.error and not pages.handles and not pages.views
    attempts = len(pages.opened)
    assert reader.poll(AC, 30.1) is None and len(pages.opened) == attempts
    pages.fail = None
    assert reader.poll(AC, 30.5)["active"] and reader.error is None
    reader.close()
    reader.close()
    assert not pages.handles and not pages.views
    assert len(pages.closed) == len(pages.opened) - int(fault[0] == "open")
    assert len(pages.unmapped) == len(pages.closed) - int(fault[0] == "map")


@pytest.mark.parametrize("action", ["unmap", "close"])
def test_cleanup_failure_still_releases_other_views(reader, pages, action):
    assert reader.poll(AC, 1)
    pages.fail = (action, "physics")
    reader.close()
    assert reader.error and not pages.handles and not pages.views
    assert Counter(pages.unmapped) == Counter(pages.closed) == Counter(pages.opened)
    pages.fail = None
    assert reader.poll(AC, 2) and reader.error is None


def test_stale_pages_unmap_and_do_not_replay_same_packet(reader, pages):
    assert reader.poll(AC, 3)
    assert reader.poll(AC, 4.1) is None
    assert reader.error and not pages.views and not pages.handles
    assert reader.poll(AC, 4.7) is None
    pages.frame(8)
    assert reader.poll(AC, 4.72)["active"] and reader.error is None


def test_long_pause_can_resume_on_next_frame(reader, pages):
    assert reader.poll(AC, 10)
    pages.status(3)
    assert not reader.poll(AC, 10.1)["active"]
    assert reader.poll(AC, 12) is None
    assert not pages.views
    pages.status(2)
    pages.frame(8)
    assert reader.poll(AC, 12.01)["active"]


def test_switch_title_and_version_conflict(reader, pages):
    assert reader.poll(42, 1) is None and not pages.opened
    assert reader.poll(AC, 1.1)["layout"] == "AC"
    assert reader.poll(ACC, 1.12) is None
    assert reader.error and not pages.views and not pages.handles
    pages.version(ACC)
    assert reader.poll(ACC, 2)["layout"] == "ACC"
    assert reader.poll(AC, 2.01) is None
    assert reader.error and not pages.handles and not pages.views
    assert reader.poll(42, 2.1) is None and reader.error is None


@pytest.mark.parametrize(
    "offset, fmt, value",
    [
        (4, "f", math.nan),
        (8, "f", 1e30),
        (28, "f", math.inf),
        (56, "f", -math.inf),
        (184, "f", math.nan),
        (16, "i", 200),
        (20, "i", -9999),
        (416, "i", 100),
        (640, "f", math.nan),
        (784, "f", math.nan),
    ],
)
def test_bad_payload_is_not_published(reader, pages, offset, fmt, value):
    pages.version(ACC)
    original = bytes(pages.physics)
    struct.pack_into("<" + fmt, pages.physics, offset, value)
    assert reader.poll(ACC, 20) is None
    assert reader.error and not pages.views and not pages.handles
    pages.physics[:] = original
    assert reader.poll(ACC, 21)["active"]
    assert reader.error is None


def test_bad_status_or_clock_does_not_activate(reader, pages):
    pages.status(-10)
    assert reader.poll(AC, 0) is None and reader.error
    pages.status(2)
    assert reader.poll(AC, 1)
    assert reader.poll(AC, float("nan")) is None
    assert reader.error and not pages.views
    pages.frame(8)
    assert reader.poll(AC, 2)["active"]


def test_never_emit_torn_sample_or_busy_wait(reader, pages):
    reads = 0

    def changing(page):
        nonlocal reads
        if page == "physics":
            reads += 1
            # The producer can modify a field before incrementing packetId.
            struct.pack_into("<i", pages.physics, 20, 5000 + reads)

    pages.hook = changing
    assert reader.poll(AC, 1000) is None
    assert reads == 4
    pages.hook = None
    assert reader.poll(AC, 1000.015)["rpm"] == 5004


def test_zero_page_then_valid_frame_at_counter_zero(reader, pages):
    pages.physics[:] = bytes(800)
    assert reader.poll(AC, 10) is None
    pages.frame(0)
    assert reader.poll(AC, 10.02)["rpm"] == 5400


def test_switching_car_during_capture_drops_only_that_snapshot(reader, pages):
    def replace_model(page):
        if page == "physics":
            struct.pack_into("<66s", pages.static, 68, "model_2".encode("utf-16-le"))

    pages.hook = replace_model
    assert reader.poll(AC, 1) is None
    assert reader.poll(AC, 1.02)["active"]


def test_feedback_is_quiet_at_rest_and_road_gain_controls_kerb(reader, pages):
    pages.version(ACC)
    effects = ForzaEffects()
    struct.pack_into("<f", pages.physics, 28, 0)
    stationary = effects.update(reader.poll(ACC, 1), 1, 1)
    assert stationary.amplitude_l == stationary.amplitude_r == 0
    pages.frame(8)
    struct.pack_into("<f", pages.physics, 4, 0)
    sample = reader.poll(ACC, 1.02)
    assert effects.update(sample, 1.02, 1).amplitude_l > 0
    assert effects.update(sample, 1.02, 0).amplitude_l == 0


def test_pause_during_copy_wins_over_physics(reader, pages):
    def pause(page):
        if page == "physics":
            pages.status(3)

    pages.hook = pause
    assert reader.poll(AC, 3)["active"] is False


def test_bounds_and_short_copies_are_rejected(pages, monkeypatch):
    view = ac._View(1234, 8)
    for offset, count in [(-1, 1), (4, 5), (0, 0), (8, 1)]:
        with pytest.raises(ValueError):
            view.read(offset, count)
    assert not pages.reads
    monkeypatch.setattr(ac, "_COPY", lambda address, size: b"")
    with pytest.raises(ValueError):
        view.read(0, 8)


def test_windows_abi_is_pointer_sized_and_lazy(monkeypatch):
    api = SimpleNamespace(
        OpenFileMappingW=SimpleNamespace(),
        MapViewOfFile=SimpleNamespace(),
        UnmapViewOfFile=SimpleNamespace(),
        CloseHandle=SimpleNamespace(),
    )
    calls = []

    def load(name, use_last_error):
        calls.append((name, use_last_error))
        return api

    monkeypatch.setattr(ac, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(ctypes, "WinDLL", load, raising=False)
    instance = ac.AssettoReader()
    assert not calls and instance.error is None
    assert ac._kernel32() is api and calls == [("kernel32", True)]
    assert api.OpenFileMappingW.restype is ctypes.c_void_p
    assert api.MapViewOfFile.restype is ctypes.c_void_p
    assert api.MapViewOfFile.argtypes[-1] is ctypes.c_size_t
    assert api.UnmapViewOfFile.argtypes == api.CloseHandle.argtypes == (ctypes.c_void_p,)


def test_unsupported_platform_fails_without_access(monkeypatch):
    monkeypatch.setattr(ac, "os", SimpleNamespace(name="posix"))
    reader = ac.AssettoReader()
    assert reader.poll(AC, 0) is None and reader.error
    reader.close()
    assert reader.error is None
