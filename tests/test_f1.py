"""Offline F1 UDP packet replays. No game, socket, controller or recorded files."""

import json
import math
import struct

import pytest

from dsany.f1 import DEFAULT_HOST, DEFAULT_PORT, TIMEOUT, F1Parser
from dsany.telemetry import ForzaEffects, parse_forza

# Wire lengths in EA's annual specs, transposed by packet type. Do not derive
# fixture lengths or offsets from dsany.f1.
LENGTHS = [
    (1349, 1349, 1349, 1325),
    (644, 753, 753, 926),
    (1131, 1285, 1285, 1399),
    (45, 45, 45, 45),
    (1306, 1350, 1284, 1470),
    (1107, 1133, 1133, 1233),
    (1352, 1352, 1352, 1448),
    (1239, 1239, 1239, 1445),
    (1020, 1020, 1042, 1134),
    (1218, 1306, 954, 1062),
    (953, 953, 1041, 1133),
    (1460, 1460, 1460, 1460),
    (231, 231, 231, 231),
    (217, 237, 273, 273),
    (None, 101, 101, 104),
    (None, None, 1131, 1231),
    (None, None, None, 269),
]
UID = (1 << 64) - 123


def packet(kind, *, year=2025, player=0, frame=10, overall=None, seconds=None, uid=UID):
    data = bytearray(LENGTHS[kind][year - 2023])
    struct.pack_into("<H", data, 0, year)
    data[2:7] = bytes([year % 100, 1, 26, 1, kind])
    struct.pack_into("<Qf", data, 7, uid, frame / 50 if seconds is None else seconds)
    struct.pack_into("<II", data, 19, frame, frame if overall is None else overall)
    data[27:29] = bytes([player, 255])
    return data


def car(*, speed=200, gas=0.0, brake=0.0, gear=4, rpm=10000, surfaces=(0, 0, 0, 0), **kwargs):
    p = packet(6, **kwargs)
    d = p[27] * (59 if len(p) == 1448 else 60)
    struct.pack_into("<H", p, d + 29, speed)
    struct.pack_into("<fff", p, d + 31, gas, -0.25, brake)
    p[d + 43] = 32
    struct.pack_into("<bH", p, d + 44, gear, rpm)
    p[d + 47 : d + 49] = bytes([1, 84])
    start = d + (84 if len(p) == 1448 else 85)
    p[start : start + 4] = bytes(surfaces)
    return bytes(p)


def status(*, paused=False, **kwargs):
    p = packet(7, **kwargs)
    stride = 59 if len(p) == 1445 else 55
    d = p[27] * stride
    struct.pack_into("<HH", p, 46 + d, 13500, 3400)
    struct.pack_into("<ff", p, 58 + d, 400000.0, -50000.0)
    p[d + 28 + stride] = int(paused)
    return bytes(p)


def motion(*, positions=(0.0,) * 4, ratios=(0.0,) * 4, angles=(0.0,) * 4, **kwargs):
    p = packet(13, **kwargs)
    struct.pack_into("<4f", p, 29, *positions)
    struct.pack_into("<4f", p, 93, *ratios)
    struct.pack_into("<4f", p, 109, *angles)
    return bytes(p)


def session(*, paused=False, spectating=False, **kwargs):
    p = packet(1, **kwargs)
    p[43:45] = bytes((paused, spectating))
    return bytes(p)


def event(code, **kwargs):
    p = packet(3, **kwargs)
    p[29:33] = code
    return bytes(p)


@pytest.mark.parametrize("year,player", [(2023, 21), (2024, 19), (2025, 7), (2026, 23)])
def test_full_replay_and_forza_contract(year, player):
    assert (DEFAULT_HOST, DEFAULT_PORT, TIMEOUT) == ("127.0.0.1", 20777, 0.75)
    f = F1Parser()
    kw = dict(year=year, player=player, seconds=12.345)
    entries = packet(4, **kw)
    entries[29] = 24 if year == 2026 else 22
    stride = {2023: 58, 2024: 60, 2025: 57, 2026: 60}[year]
    entries[(38 if year == 2026 else 35) + stride * player] = 44
    lap = packet(2, **kw)
    offset = 71 + 50 * player if year == 2023 else 73 + 57 * player
    lap[offset : offset + 2] = bytes((4, 2))
    g = packet(0, **kw)
    if year == 2026:
        struct.pack_into("<h", g, 69 + player * 54, -1250)
    else:
        struct.pack_into("<f", g, 73 + player * 60, -1.25)
    ex = motion(
        positions=(-16.0, 40.0, 68.0, 26.0),
        ratios=(0.3, -0.06, -0.15, 0.03),
        angles=(-0.28, 0.14, 0.07, 0.0),
        **kw,
    )
    for p in [session(**kw), entries, lap, g, ex, status(**kw)]:
        assert f.feed(p, 2) is None
    assert not f.fresh(2)
    t = f.feed(car(gas=0.75, brake=0.125, surfaces=(8, 4, 1, 0), **kw), 2)
    assert set(parse_forza(bytes(324))) <= set(t)
    json.dumps(t, allow_nan=False)
    assert f.fresh(2) and t["active"] is True
    assert (t["timestamp"], t["speed"], t["rpm"]) == (12345, 200, 10000)
    assert (t["player_index"], t["race_number"], t["session_uid"]) == (player, 44, str(UID))
    assert (t["packet_format"], t["bytes"]) == (year, 1448 if year == 2026 else 1352)
    assert (t["throttle"], t["brake"], t["clutch"], t["steer"]) == (0.75, 0.125, 0.32, -0.25)
    assert (t["drivetrain"], t["gear"], t["max_rpm"], t["idle_rpm"]) == (1, 4, 13500, 3400)
    assert t["torque"] == pytest.approx(350000 * 60 / (10000 * math.tau))
    assert t["accel_y"] == pytest.approx(-1.25 * 9.80665)
    assert t["slip"] == pytest.approx([1, 0.2, 2, 0.4])
    assert t["slip_angle"] == pytest.approx([0.5, 0, 2, 1])
    assert t["combined_slip"][2] == pytest.approx(math.sqrt(8))
    assert t["wheel_slip_ratio"] == pytest.approx([-0.15, 0.03, 0.3, -0.06])
    assert t["suspension"] == pytest.approx([0.7, 0.4, 0.1, 0.5])
    assert t["surface_type"] == [1, 0, 8, 4]
    assert t["strip"] == [True, False, False, False]
    assert t["water"] == [0, 0, 0.25, 0]
    assert t["surface"] == [0, 0, 0, 0.85]
    assert t["drs"] and t["rev_lights"] == 84
    assert not t["handbrake"] and t["smash_mass"] == t["smash_delta"] == 0
    assert ForzaEffects().update(t, 2, 0.5).extra is t


@pytest.mark.parametrize("year", [2023, 2024, 2025, 2026])
def test_every_packet_type_exact_size(year):
    for kind, sizes in enumerate(LENGTHS):
        if sizes[year - 2023] is None:
            continue
        p = packet(kind, year=year)
        f = F1Parser()
        assert (f.feed(p, 20) is not None) == (kind == 6)
        for invalid in (p[:-1], p + b"\0"):
            with pytest.raises(ValueError):
                f.feed(invalid, 20)


@pytest.mark.parametrize(
    "offset,fmt,value",
    [
        (0, "H", 2022),
        (5, "B", 2),
        (6, "B", 16),
        (6, "B", 255),
        (15, "f", math.nan),
        (27, "B", 22),
        (28, "B", 23),
        (31, "f", math.nan),
        (35, "f", math.inf),
        (39, "f", -0.1),
        (43, "B", 101),
        (44, "b", -2),
        (44, "b", 9),
        (47, "B", 2),
        (48, "B", 101),
    ],
)
def test_bad_input_is_atomic(offset, fmt, value):
    f = F1Parser()
    initial = f.feed(car(), 1)
    bad = bytearray(car(frame=11, uid=55))
    struct.pack_into("<" + fmt, bad, offset, value)
    with pytest.raises(ValueError):
        f.feed(bytes(bad), 1.2)
    assert f.fresh(1.2)
    assert f.feed(car(frame=11), 1.3)["car"] == initial["car"]


@pytest.mark.parametrize("kind,offset", [(0, 73), (7, 58), (7, 62), (13, 29), (13, 93), (13, 109)])
def test_nonfinite_auxiliary_does_not_poison_cache(kind, offset):
    f = F1Parser()
    f.feed(motion(ratios=(0.3, 0, 0, 0)), 0)
    bad = packet(kind, frame=500, uid=9)
    struct.pack_into("<f", bad, offset, -math.inf)
    with pytest.raises(ValueError):
        f.feed(bad, 0.01)
    assert f.feed(car(), 0.02)["slip"][2] == pytest.approx(2.0)


def test_bad_header_flags_and_clock():
    f = F1Parser()
    for bad in (b"", bytes(28), bytes(29), bytes(1352), None):
        with pytest.raises(ValueError):
            f.feed(bad, 0)
    for kind, offset in [(1, 43), (1, 44), (4, 29), (7, 83)]:
        bad = packet(kind)
        bad[offset] = 255
        with pytest.raises(ValueError):
            f.feed(bad, 0)
    with pytest.raises(ValueError):
        f.feed(car(), math.nan)


def test_grid_zero_session_time_distinct_frames_and_wrap():
    f = F1Parser()
    times = []
    for i in range(470):
        p = car(frame=i, seconds=0, rpm=4000 + 10 * i, gear=0 if i < 50 else 1, speed=0)
        t = f.feed(p, i / 50)
        assert t["rpm"] == 4000 + 10 * i
        assert f.feed(p, i / 50 + 0.001) is None
        times.append(t["timestamp"])
    assert times == list(range(0, 9400, 20))
    assert f.feed(car(frame=470, seconds=0.020), 9.4)["timestamp"] == 9400
    f.reset()
    assert f.feed(car(frame=0xFFFFFFFF, seconds=1), 10)
    assert f.feed(car(frame=0, seconds=1.02), 10.02)
    assert f.feed(car(frame=0xFFFFFFFF, seconds=1), 10.03) is None


def test_join_aux_sent_after_telemetry_and_expire_without_resampling():
    f = F1Parser()
    a = f.feed(car(), 0)
    assert not a["motion_ex"] and a["torque"] == a["accel_y"] == 0
    assert f.feed(status(), 0.001) is None
    assert f.feed(motion(ratios=(0.3, 0, 0, 0)), 0.002) is None
    assert f.feed(car(), 0.003) is None
    b = f.feed(car(frame=11), 0.02)
    assert b["motion_ex"] and b["max_rpm"] == 13500
    assert b["slip"][2] == pytest.approx(2.0)
    b["slip"][2] = 88
    b["wheel_slip_ratio"][2] = 42
    assert f.feed(car(frame=12), 0.04)["slip"][2] == pytest.approx(2.0)
    assert f.feed(motion(frame=10), 0.05) is None
    c = f.feed(car(frame=20), 0.20)
    assert not c["motion_ex"] and c["car"] != b["car"]
    assert c["max_rpm"] == 13500 and c["slip"] == [0.0] * 4
    d = f.feed(car(frame=31), 0.42)
    assert (d["max_rpm"], d["idle_rpm"], d["torque"]) == (15000, 3500, 0.0)
    for i in range(33, 90):
        assert f.feed(motion(frame=i), 0.02 * i) is None
    assert not f.fresh(1.2)
    assert f.feed(car(frame=31), 1.3) is None
    assert not f.fresh(1.3)
    assert f.feed(car(frame=90), 1.8)["car"] != d["car"]


def test_expiry_uses_both_clocks_and_duplicate_never_extends_timeout():
    f = F1Parser()
    f.feed(motion(), 1)
    t = f.feed(car(), 1)
    assert f.fresh(1.749) and not f.fresh(1.75)
    assert f.feed(car(), 2) is None
    assert not f.fresh(2)
    u = f.feed(car(frame=11), 2.01)
    assert u["car"] != t["car"] and not u["motion_ex"]
    f.feed(motion(frame=12), 2.02)
    assert not f.feed(car(frame=30), 2.03)["motion_ex"]


def test_reordering_does_not_drop_new_car_or_borrow_future_status():
    f = F1Parser()
    assert f.feed(status(frame=11), 1) is None
    assert f.feed(motion(frame=11), 1) is None
    assert f.feed(status(frame=9), 1.001) is None
    a = f.feed(car(frame=10), 1.002)
    assert a["torque"] == 0 and not a["motion_ex"]
    assert f.feed(car(frame=10), 1.003) is None
    b = f.feed(car(frame=11), 1.02)
    assert b["torque"] > 0 and b["motion_ex"]
    assert f.feed(session(frame=10, paused=True), 1.03) is None and f.fresh(1.03)
    f.feed(session(frame=13, paused=True), 1.04)
    assert f.feed(car(frame=12), 1.05) is None and not f.fresh(1.05)
    f.feed(session(frame=13, paused=False), 1.06)
    assert not f.fresh(1.06)
    assert f.feed(car(frame=13), 1.06)["active"]


def test_event_retransmission_cannot_emit_twice_or_undo_resume():
    f = F1Parser()
    assert f.feed(car(), 1)
    assert f.feed(event(b"FLBK"), 1.001) is None and not f.fresh(1.001)
    assert f.feed(car(), 1.002) is None
    start = event(b"SSTA", frame=11)
    assert f.feed(start, 1.02) is None
    assert f.feed(car(frame=11), 1.021)
    assert f.feed(start, 1.022) is None and f.fresh(1.022)
    assert f.feed(car(frame=11), 1.023) is None


@pytest.mark.parametrize("gate", ["paused", "spectating", "network", "garage", "inactive", "finished"])
def test_pause_or_lap_gate_releases_immediately_and_requires_new_car(gate):
    def flag(frame, stop):
        if gate == "network":
            return status(paused=stop, frame=frame)
        if gate in ("paused", "spectating"):
            return session(frame=frame, **{gate: stop})
        p = packet(2, frame=frame)
        p[73] = 0 if stop and gate == "garage" else 4
        p[74] = {"inactive": 1, "finished": 3}.get(gate, 2) if stop else 2
        return p

    f, fx = F1Parser(), ForzaEffects()
    t = f.feed(car(), 1)
    fx.update(t, 1)
    assert f.fresh(1)
    assert f.feed(flag(11, True), 1.02) is None
    assert not f.fresh(1.02)
    p = f.feed(car(frame=11), 1.02)
    assert not p["active"]
    effect = fx.update(p, 1.02)
    assert effect.amplitude_l == effect.amplitude_r == 0 and fx.last is None
    assert f.feed(flag(12, False), 1.04) is None
    assert not f.fresh(1.04)
    u = f.feed(car(gear=7, frame=12), 1.04)
    assert u["active"] and u["car"] != t["car"] and f.fresh(1.04)


def test_spectator_without_player_never_drives_car_zero():
    f = F1Parser()
    f.feed(car(), 1)
    assert f.feed(session(player=255, spectating=True, frame=11), 1.01) is None
    assert not f.fresh(1.01)
    for kind in (0, 2, 4, 6, 7, 13):
        assert f.feed(packet(kind, player=255, frame=11), 1.02) is None
    assert not f.feed(car(frame=12), 1.04)["active"]
    f.feed(session(frame=12), 1.045)
    assert f.feed(car(frame=13), 1.06)["active"]


def test_session_change_retired_stream_player_switch_reset_and_compatibility():
    f = F1Parser()
    f.feed(status(), 1)
    a = f.feed(car(), 1)
    b = f.feed(car(frame=11, player=1), 1.02)
    assert a["car"] != b["car"] and not b["torque"]
    c = f.feed(car(frame=0, uid=12), 1.04)
    assert c["car"] != b["car"]
    assert f.feed(session(paused=True, frame=21), 1.05) is None
    assert f.feed(car(frame=22), 1.06) is None and f.fresh(1.06)
    f.reset()
    assert not f.fresh(1.06)
    p = bytearray(car(year=2023))
    p[2] = 25  # A later game broadcasting a compatibility format
    p[28] = 2
    d = f.feed(p, 1.08)
    assert d["packet_format"] == 2023 and d["game_year"] == 25 and d["car"] != a["car"]


def test_foreign_session_cannot_lock_out_recovery_after_silence():
    f = F1Parser()
    t = f.feed(car(), 0)
    f.feed(status(uid=17), 0.1)
    assert not f.fresh(0.1)
    assert f.feed(car(frame=11), 0.12) is None
    u = f.feed(car(frame=51), 0.9)
    assert u["active"] and u["car"] != t["car"] and u["torque"] == 0
    f.feed(car(frame=76), 1.4)
    assert f.feed(car(uid=17, frame=60), 1.8) is None
    assert f.fresh(1.8)


def test_events_and_implicit_flashback_do_not_replay_old_wheel_state():
    f = F1Parser()
    f.feed(motion(), 0)
    a = f.feed(car(), 0)
    assert f.feed(event(b"DRSE"), 0.001) is None and f.fresh(0.001)
    b = f.feed(car(frame=3, overall=11), 0.02)
    assert b["car"] != a["car"] and not b["motion_ex"]
    assert f.feed(car(frame=10), 0.03) is None
    assert f.feed(event(b"FLBK", frame=4, overall=12), 0.04) is None and not f.fresh(0.04)
    c = f.feed(car(frame=1, overall=13), 0.06)
    assert c["car"] != b["car"]
    assert f.feed(event(b"SEND", frame=2, overall=14), 0.08) is None
    assert not f.fresh(0.08)
    assert f.feed(car(frame=3, overall=15), 0.1) is None
    f.feed(event(b"SSTA", frame=4, overall=16), 0.12)
    assert f.feed(car(frame=5, overall=17), 0.14)["active"]


def test_real_effects_direction_grip_and_no_false_bump_at_motion_edges():
    f, fx = F1Parser(), ForzaEffects()
    p = car(surfaces=(0, 0, 1, 0))
    t = f.feed(p, 0)
    road = fx.update(t, 0, 0.7)
    assert road.amplitude_l > 0 and road.amplitude_r == 0
    assert fx.update(t, 0, 0).amplitude_l == 0
    f.feed(motion(frame=11, positions=(40, 40, 40, 40)), 0.02)
    b = fx.update(f.feed(car(frame=11), 0.02), 0.02)
    assert b.amplitude_l == b.amplitude_r == 0
    f.feed(motion(frame=12, positions=(40, 40, 40, 60)), 0.04)
    c = fx.update(f.feed(car(frame=12), 0.04), 0.04)
    assert c.amplitude_l == 0 < c.amplitude_r
    d = fx.update(f.feed(car(frame=21), 0.22), 0.22)
    assert d.amplitude_l == d.amplitude_r == 0
    for i, ratios, gas, brake, expected in [
        (22, (0, 0, -0.3, 0), 0.8, 0, "加速"),
        (23, (0, 0.3, 0, 0), 0.8, 0, "驱动轮打滑"),
        (24, (0, 0, -0.3, 0), 0, 0.8, "重刹打滑"),
    ]:
        now = i / 50
        f.feed(motion(frame=i, ratios=ratios), now)
        effect = fx.update(f.feed(car(frame=i, gas=gas, brake=brake), now), now, 1)
        assert expected in effect.label


def test_shifts_neutral_reverse_and_quiet_reconnect():
    f, fx = F1Parser(), ForzaEffects()
    for i, gear in enumerate([-1, 0, 1, 2]):
        sample = f.feed(car(frame=i, gear=gear), i / 50)
        assert sample["f1_gear"] == gear and sample["gear"] == max(0, gear)
        out = fx.update(sample, i / 50)
        assert ("换挡" in out.label) == (gear == 2)
    sample = f.feed(car(frame=100, gear=6), 2)
    out = fx.update(sample, 2)
    assert "换挡" not in out.label and out.amplitude_l == out.amplitude_r == 0
    sample = f.feed(car(frame=101, speed=0, rpm=0, gas=0, surfaces=(1, 1, 4, 4)), 2.02)
    out = fx.update(sample, 2.02)
    assert out.amplitude_l == out.amplitude_r == sample["torque"] == 0
