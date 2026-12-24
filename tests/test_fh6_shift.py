"""Forza Horizon 6 pedal changes over Data Out and both DualSense transports."""

import json
import math
import struct
import zlib

import pytest
from fastapi.testclient import TestClient

from dsany import server
from dsany.engine import Engine
from dsany.preview import preview
from dsany.protocol import OFF, control_report, scale_trigger, vibration
from dsany.telemetry import BRAKE_PEDAL, GAS_PEDAL, ForzaEffects, parse_forza

# Literal 11-byte blocks from the local 1.4.2 Default profile. Transport
# framing must come from our own writer, which also owns the two grips.
TAP = bytes.fromhex("0614ff0000000000000000")
DEEP = bytes.fromhex("26ff03ffffff3f14000000")


def dash(
    stamp, gear, *, throttle=170, brake=0, car=13, speed=20, active=True, size=324, slip=0, rpm=4000
):
    data = bytearray(size)
    offset = 12 if size in (323, 324) else 0
    struct.pack_into("<iIfff", data, 0, int(active), stamp, 8000, 800, rpm)
    struct.pack_into("<i", data, 212, car)
    for pos, value in [(244 + offset, speed), (252 + offset, 300), (84, slip)]:
        struct.pack_into("<f", data, pos, value)
    data[303 + offset : 305 + offset] = bytes([throttle, brake])
    data[307 + offset] = gear
    return parse_forza(data)


def blocks(fx):
    return fx.left, fx.right


def grips(fx):
    return fx.amplitude_l, fx.amplitude_r, fx.frequency_l, fx.frequency_r, fx.color, fx.label


def shift(**kwargs):
    f = ForzaEffects()
    start = f.update(dash(100, 3, **kwargs), 9.98)
    changed = dash(120, 4, **kwargs)
    return f, start, changed, f.update(changed, 10)


@pytest.mark.parametrize("size", [323, 324])
@pytest.mark.parametrize("gears", [(3, 4), (5, 4)])
@pytest.mark.parametrize(
    "brake,gas,want",
    [
        (0, 0, (TAP, TAP)),
        (0, 251, (TAP, TAP)),
        (252, 251, (DEEP, TAP)),
        (251, 252, (TAP, DEEP)),
        (255, 0, (DEEP, TAP)),
        (255, 255, (DEEP, DEEP)),
    ],
)
def test_local_reference_up_and_downshift_at_pedal_boundary(size, gears, brake, gas, want):
    f = ForzaEffects()

    def frame(stamp, gear):
        return dash(stamp, gear, throttle=gas, brake=brake, size=size)

    assert blocks(f.update(frame(1, gears[0]), 9.98)) == (BRAKE_PEDAL, GAS_PEDAL)
    t = frame(21, gears[1])
    for at in (10, 10.0399, 10.040, 10.06, 10.0999):
        fx = f.update(t, at)
        assert blocks(fx) == want and "换挡" in fx.label
    assert blocks(f.update(t, 10.1)) == (BRAKE_PEDAL, GAS_PEDAL)
    assert blocks(f.update(frame(140, gears[1]), 10.119)) == (BRAKE_PEDAL, GAS_PEDAL)
    assert "换挡" not in f.update(t, 10.17).label


@pytest.mark.parametrize("bluetooth", [True, False])
def test_no_channel_inversion_in_usb_and_bluetooth(bluetooth):
    *_, fx = shift(throttle=255)
    out = control_report(*blocks(fx), bluetooth=bluetooth)
    start = 13 if bluetooth else 11
    assert out[start : start + 22] == DEEP + TAP
    assert out[start - 10] & 12 == 12
    if bluetooth:
        assert int.from_bytes(out[-4:], "little") == zlib.crc32(b"\xa2" + out[:-4])


def test_grip_envelope_is_unchanged_during_and_after_shift():
    updated, original = ForzaEffects(), ForzaEffects()
    for f in (updated, original):
        f.update(dash(100, 3), 9.98)
    for ms in (0, 15, 41, 85, 100, 115, 129, 131, 155):
        frame = dash(120 + ms, 4)
        frame["strip"][0] = True
        frame["suspension"][1] = 0.3
        frame["smash_delta"] = 1
        frame["smash_mass"] = 200
        a = updated.update(frame, 10 + ms / 1000, 0.85)
        b = original.update(frame, 10 + ms / 1000, 0.85, shift_mode="release")
        assert grips(a) == grips(b)
        if ms >= 100:
            assert a == b
    f, _, sample, fx = shift(throttle=0)
    assert fx.amplitude_r == 0.25 and fx.amplitude_l == 0.25 * 0.65
    assert f.update(sample, 10.05).amplitude_r == pytest.approx(0.25 * math.exp(-0.05 / 0.037))


def test_pedal_crossing_during_burst_does_not_extend_or_restart_it():
    f, _, _, fx = shift(throttle=255)
    assert blocks(fx) == (TAP, DEEP)
    assert blocks(f.update(dash(145, 4, throttle=0, brake=255), 10.025)) == (DEEP, TAP)
    abs_frame = dash(200, 4, brake=255, throttle=0, slip=2)
    assert blocks(f.update(abs_frame, 10.08)) == (DEEP, TAP)
    assert blocks(f.update(abs_frame, 10.1)) == (vibration(2, 3, 12), GAS_PEDAL)


@pytest.mark.parametrize(
    "kwargs,want",
    [
        ({"rpm": 7900}, vibration(2, 2, 35)),
        ({"slip": 2}, vibration(3, 2, 21)),
    ],
)
def test_high_priority_pulses_return_to_live_car_feedback(kwargs, want):
    f, _, sample, fx = shift(**kwargs)
    assert fx.right == TAP
    assert f.update(sample, 10.1).right == want


def test_no_continuous_pulse_for_bouncing_gears():
    f, _, _, _ = shift()
    for i in range(1, 10):
        assert blocks(f.update(dash(120 + 10 * i, 4 + i % 2), 10 + i / 100)) == (TAP, TAP)
    assert blocks(f.update(dash(220, 4), 10.1)) == (BRAKE_PEDAL, GAS_PEDAL)
    assert blocks(f.update(dash(230, 5), 10.11)) == (BRAKE_PEDAL, GAS_PEDAL)
    assert blocks(f.update(dash(260, 6), 10.14)) == (TAP, TAP)


@pytest.mark.parametrize(
    "second,time",
    [
        (dash(120, 0), 10),
        (dash(120, 4, speed=1), 10),
        (dash(120, 4, car=17), 10),
        (dash(100, 4), 10),
        (dash(99, 4), 10),
        (dash(490, 4), 10),
        (dash(120, 4), 10.50),
    ],
)
def test_stationary_reverse_replay_and_discontinuity_are_quiet(second, time):
    f = ForzaEffects()
    f.update(dash(100, 3), 9.98)
    fx = f.update(second, time)
    assert blocks(fx) == (BRAKE_PEDAL, GAS_PEDAL) and "换挡" not in fx.label


def test_pause_and_vehicle_change_during_pulse_clear_immediately():
    f, _, _, _ = shift()
    assert blocks(f.update(dash(121, 4, active=False), 10.002)) == (OFF, OFF)
    assert blocks(f.update(dash(122, 5), 10.004)) == (BRAKE_PEDAL, GAS_PEDAL)
    assert blocks(f.update(dash(131, 4), 10.013)) == (TAP, TAP)
    assert blocks(f.update(dash(141, 5, car=15), 10.023)) == (BRAKE_PEDAL, GAS_PEDAL)


@pytest.mark.parametrize(
    "title,source,size",
    [
        (1551360, "forza", 324),
        (1293830, "forza", 323),
        (2440510, "forza", 331),
        (None, "forza", 311),
        (None, "f1", 324),
        (None, "assetto", 324),
    ],
)
def test_other_games_keep_v060_release_only(tmp_path, title, source, size):
    e = Engine(tmp_path)
    if title:
        e.set_context(dict(id=title, adapter=source))
    for stamp, gear, at in [(100, 3, 9.98), (120, 4, 10)]:
        assert e.accept_vehicle(source, dash(stamp, gear, size=size), at)
        fx = e.render(at)
    assert blocks(fx) == (BRAKE_PEDAL, OFF)
    assert blocks(e.render(10.05)) == (BRAKE_PEDAL, GAS_PEDAL)


def test_global_and_shift_strengths_do_not_edit_grips_or_regular_pedals(tmp_path):
    e = Engine(tmp_path)
    e.set_context(dict(id=2483190, adapter="forza"))
    e.restrict_sources = True
    e.game_profile = "racing"
    e.configure(dict(fh6_shift_strength=0.50))
    assert e.accept_vehicle("forza", dash(100, 3), 9.98)
    assert blocks(e.render(9.98)) == (BRAKE_PEDAL, GAS_PEDAL)
    assert e.accept_vehicle("forza", dash(120, 4, throttle=255), 10)
    signal = e.render(10)
    assert blocks(signal) == (scale_trigger(TAP, 0.5), scale_trigger(DEEP, 0.5))
    assert signal.left[:3] == bytes([6, 20, 128])
    assert signal.right[:3] == DEEP[:3] and signal.right[7:] == DEEP[7:] and signal.right != DEEP
    for level in (0, 0.5, 1):
        e.configure(dict(trigger_strength=level))
        current = e.render(10)
        assert blocks(current) == tuple(scale_trigger(x, level) for x in blocks(signal))
        assert grips(signal) == grips(current)
    e.configure(dict(fh6_shift_strength=0))
    assert blocks(e.render(10)) == (BRAKE_PEDAL, GAS_PEDAL)
    assert grips(signal) == grips(e.render(10))
    assert blocks(e.render(10.8)) == (OFF, OFF)


@pytest.mark.parametrize(
    "mode,want", [("adaptive", (TAP, DEEP)), ("pulse", (TAP, TAP)), ("release", (BRAKE_PEDAL, OFF))]
)
def test_saved_choice_matches_preview_and_driving(tmp_path, mode, want):
    e = Engine(tmp_path)
    e.configure(dict(fh6_shift_mode=mode))
    e = Engine(tmp_path)
    assert e.fh6_shift_mode == mode
    e.device.status.update(connected=True, input=dict(l2=0, r2=255))
    e.preview = "shift"
    e.preview_until = 11.5
    for elapsed in (0.56, 1.28):
        assert blocks(e.render(10 + elapsed)) == want
    e.cancel_test()
    assert blocks(e.render(11.4)) == (OFF, OFF)
    assert e.accept_vehicle("forza", dash(100, 3), 11.9)
    e.render(11.9)
    assert e.accept_vehicle("forza", dash(200, 4, throttle=255), 12)
    assert blocks(e.render(12)) == want
    e.emergency_stop()
    assert blocks(e.render(12.01)) == (OFF, OFF)


def test_shift_preview_has_two_finite_bursts_and_no_ghost_pulses():
    phases = [preview("shift", i / 1000) for i in range(1500)]
    active = [i for i, fx in enumerate(phases) if blocks(fx) == (TAP, TAP)]
    assert active == [*range(550, 650), *range(1270, 1370)]


def test_settings_validation_defaults_and_preview_api(tmp_path):
    (tmp_path / "settings.json").write_text(
        json.dumps(dict(fh6_shift_mode="anything", fh6_shift_strength=-1)), encoding="utf8"
    )
    library = server.Library(tmp_path, root=tmp_path, scanner=lambda: [], capabilities={})
    app = server.create_app(tmp_path, tmp_path, hardware=False, library=library)
    with TestClient(app) as client:
        headers = {"X-DSAny-Token": app.state.token}
        s = client.get("/api/status").json()
        assert s["fh6_shift_mode"] == "adaptive" and s["fh6_shift_strength"] == 1
        for data in [
            dict(fh6_shift_mode="unrecognized"),
            dict(fh6_shift_strength=1.1),
            dict(fh6_shift_strength=True),
        ]:
            assert client.post("/api/settings", headers=headers, json=data).status_code == 422
        assert (
            client.post(
                "/api/settings",
                headers=headers,
                json=dict(fh6_shift_mode="pulse", fh6_shift_strength=0.75),
            ).status_code
            == 200
        )
        scenes = client.get("/api/previews").json()
        shift = next(x for x in scenes if x["id"] == "shift")
        assert sum(frame[2:] == [6, 6] for frame in shift["frames"]) == 12
    assert Engine(tmp_path).fh6_shift_strength == 0.75
