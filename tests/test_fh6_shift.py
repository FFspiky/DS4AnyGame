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
    # Pin the 0.6.1 compatibility profile regardless of the new-install default.
    f = ForzaEffects()
    start = f.update(dash(100, 3, **kwargs), 9.98)
    changed = dash(120, 4, **kwargs)
    return f, start, changed, f.update(changed, 10, shift_mode="adaptive")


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
        fx = f.update(t, at, shift_mode="adaptive")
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
        a = updated.update(frame, 10 + ms / 1000, 0.85, shift_mode="adaptive")
        b = original.update(frame, 10 + ms / 1000, 0.85, shift_mode="release")
        assert grips(a) == grips(b)
        if ms >= 100:
            assert a == b
    f, _, sample, fx = shift(throttle=0)
    assert fx.amplitude_r == 0.25 and fx.amplitude_l == 0.25 * 0.65
    assert f.update(sample, 10.05, shift_mode="adaptive").amplitude_r == pytest.approx(
        0.25 * math.exp(-0.05 / 0.037)
    )


def test_pedal_crossing_during_burst_does_not_extend_or_restart_it():
    f, _, _, fx = shift(throttle=255)
    assert blocks(fx) == (TAP, DEEP)
    assert blocks(f.update(dash(145, 4, throttle=0, brake=255), 10.025, shift_mode="adaptive")) == (
        DEEP,
        TAP,
    )
    abs_frame = dash(200, 4, brake=255, throttle=0, slip=2)
    assert blocks(f.update(abs_frame, 10.08, shift_mode="adaptive")) == (DEEP, TAP)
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
    e.configure(dict(fh6_shift_strength=0.50, fh6_shift_mode="adaptive"))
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
        assert s["fh6_shift_mode"] == "kick" and s["fh6_shift_strength"] == 1
        assert s["fh6_shift_grip"] == 1.25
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


# 0.6.2 — the kick is one max-resistance step, not another 0x26 vibration.
PUSH = bytes.fromhex("21ff03ffffff3f00000000")


@pytest.mark.parametrize("size", [323, 324])
@pytest.mark.parametrize("value", [240, 251, 252, 255])
@pytest.mark.parametrize("bluetooth", [True, False])
def test_wide_open_upshift_has_one_release_one_push_and_no_retrigger(size, value, bluetooth):
    f = ForzaEffects()
    f.update(dash(100, 3, size=size, throttle=value, rpm=7900), 9.98)
    t = dash(120, 4, size=size, throttle=value)
    for ms, want in [
        (0, OFF),
        (19.99, OFF),
        (20, PUSH),
        (50, PUSH),
        (99.99, PUSH),
        (100, GAS_PEDAL),
        (120, GAS_PEDAL),
    ]:
        fx = f.update(t, 10 + ms / 1000)
        left = TAP if ms < 100 else BRAKE_PEDAL
        assert blocks(fx) == (left, want)
        out = control_report(*blocks(fx), bluetooth=bluetooth)
        start = 13 if bluetooth else 11
        assert out[start : start + 22] == want + left


@pytest.mark.parametrize("gas", [0, 128, 220, 239])
def test_part_throttle_still_has_the_original_tap_and_more_grip(gas):
    f, reference = ForzaEffects(), ForzaEffects()
    for a in (f, reference):
        a.update(dash(100, 3, throttle=gas), 9.98)
    for i in (0, 15, 40, 80, 100, 120, 131, 145):
        t = dash(120 + i, 4, throttle=gas)
        now = 10 + i / 1000
        t["strip"][0] = True
        fx = f.update(t, now)
        old = reference.update(t, now, shift_mode="adaptive")
        assert blocks(fx) == blocks(old)
        if i < 100:
            assert fx.right == TAP
        extra = 0.25 * 0.25 * math.exp(-i / 37) if i < 130 else 0
        assert fx.amplitude_r - old.amplitude_r == pytest.approx(extra)
        assert fx.amplitude_l - old.amplitude_l == pytest.approx(extra * 0.65)
        assert grips(fx)[2:] == grips(old)[2:]


@pytest.mark.parametrize(
    "client_ms,game_ms,trigger",
    [
        (70, 70, True),
        (80, 80, True),
        (81, 70, False),
        (30, 81, False),
        (20, 17, True),
        (100, 100, False),
    ],
)
def test_recent_high_pedal_handles_torque_cut_with_both_clocks(client_ms, game_ms, trigger):
    f = ForzaEffects()
    start = 0xFFFFFFF5
    f.update(dash(start, 5, throttle=255), 10)
    f.update(dash(0xFFFFFFFF, 5, throttle=0), 10.01)
    changed = dash((start + game_ms) & 0xFFFFFFFF, 6, throttle=0)
    now = 10 + client_ms / 1000
    assert f.update(changed, now).right == (OFF if trigger else TAP)
    assert f.update(changed, now + 0.04).right == (PUSH if trigger else TAP)


def test_input_travel_dip_does_not_cut_the_push_or_start_a_second_one():
    f = ForzaEffects()
    f.update(dash(100, 3, throttle=255), 9.98)
    assert f.update(dash(120, 4, throttle=255), 10).right == OFF
    for i, gas in [(10, 0), (20, 0), (38, 220), (58, 245), (84, 0), (94, 255)]:
        fx = f.update(dash(120 + i, 4, throttle=gas), 10 + i / 1000)
        assert fx.right == (OFF if i < 20 else PUSH)
    assert f.update(dash(220, 4, throttle=255, rpm=7900), 10.1).right == vibration(2, 2, 35)
    assert f.update(dash(228, 4, throttle=255, slip=2), 10.108).right == vibration(3, 2, 21)
    assert f.update(dash(275, 4, throttle=255), 10.155).right == GAS_PEDAL


def test_downshift_with_throttle_blip_is_not_an_upshift_and_keeps_brake():
    f = ForzaEffects()
    f.update(dash(100, 6, throttle=255), 9.98)
    t = dash(120, 5, throttle=0, brake=255, slip=2)
    assert blocks(f.update(t, 10)) == (DEEP, TAP)
    t = dash(150, 5, throttle=255, brake=255, slip=2)
    assert blocks(f.update(t, 10.03)) == (DEEP, DEEP)
    assert blocks(f.update(t, 10.1)) == (vibration(2, 3, 12), GAS_PEDAL)


def test_pressure_history_clears_at_car_change_pause_and_broken_timestamp():
    for end in (dash(121, 4, active=False), dash(121, 4, car=77), dash(3, 4)):
        f = ForzaEffects()
        f.update(dash(100, 3, throttle=255), 9.98)
        f.update(dash(120, 4, throttle=255), 10)
        assert f.update(end, 10.04).right in (OFF, GAS_PEDAL)
        f.update(dash(133, 4), 10.045)
        assert f.update(dash(146, 5), 10.055).right == TAP


def test_full_gas_gear_bounce_cannot_extend_a_kick():
    f = ForzaEffects()
    f.update(dash(100, 4, throttle=255), 9.98)
    for i in range(12):
        fx = f.update(dash(120 + 10 * i, 5 - i % 2, throttle=255), 10 + i / 100)
        assert fx.right == (OFF if i < 2 else PUSH if i < 10 else GAS_PEDAL)
    t = dash(260, 5, throttle=255)
    assert f.update(t, 10.14).right == OFF
    assert f.update(t, 10.17).right == PUSH
    assert f.update(t, 10.25).right == GAS_PEDAL


@pytest.mark.parametrize("grip", [0, 1.0, 1.25, 1.5])
def test_trigger_grip_global_and_road_controls_are_independent(tmp_path, grip):
    e = Engine(tmp_path)
    e.set_context(dict(id=2483190, adapter="forza"))
    e.configure(dict(fh6_shift_grip=grip, strength=0.65, trigger_strength=1))
    assert e.accept_vehicle("forza", dash(100, 3, throttle=255), 9.98)
    e.render(9.98)
    assert e.accept_vehicle("forza", dash(120, 4, throttle=0), 10)
    start = e.render(10)
    assert start.amplitude_r == pytest.approx(0.65 * 0.25 * grip)
    assert start.right == OFF
    full = e.render(10.04)
    assert blocks(full) == (TAP, PUSH)
    for shift_amount, global_amount in [(0, 1), (0.5, 1), (1, 0), (0.5, 0.25)]:
        e.configure(dict(fh6_shift_strength=shift_amount, trigger_strength=global_amount))
        current = e.render(10.04)
        expected = scale_trigger(PUSH, shift_amount) if shift_amount else GAS_PEDAL
        assert current.right == scale_trigger(expected, global_amount)
        assert grips(current) == grips(full)
    assert blocks(e.render(10.8)) == (OFF, OFF)


def test_r2_comparison_is_silent_elsewhere_and_has_equal_windows():
    frames = [preview("shift_r2", t / 1000, pedals={"l2": 255, "r2": 0}) for t in range(1500)]
    assert all(fx.amplitude_l == fx.amplitude_r == 0 and fx.left == OFF for fx in frames)
    assert [f.right for f in frames] == (
        [GAS_PEDAL] * 550
        + [DEEP] * 100
        + [GAS_PEDAL] * 620
        + [OFF] * 20
        + [PUSH] * 80
        + [GAS_PEDAL] * 130
    )


def test_preview_latches_each_pedal_separately_and_matches_game_grip(tmp_path):
    e = Engine(tmp_path)
    e.device.status.update(connected=True, input=dict(l2=0, r2=255))
    e.preview, e.preview_until = "shift", 11.5
    assert e.render(10.56).right == OFF
    e.device.status["input"]["r2"] = 150
    assert e.render(10.58).right == PUSH
    assert e.render(10.75).right == GAS_PEDAL
    assert e.render(11.28).right == TAP
    assert e.render(11.5).right == OFF
    assert preview("shift", 0.55, shift_grip=0.8).amplitude_r == pytest.approx(0.20)


@pytest.mark.parametrize("kind", ["shift", "shift_r2"])
def test_live_game_wins_over_both_previews_and_cancel_releases(tmp_path, kind, monkeypatch):
    monkeypatch.setattr("dsany.engine.time.monotonic", lambda: 10)
    e = Engine(tmp_path)
    e.device.status.update(connected=True, input=dict(l2=0, r2=255))
    e.test_effect(kind)
    assert e.render(11.32).right == PUSH
    e.cancel_test()
    assert blocks(e.render(11.33)) == (OFF, OFF)
    e.test_effect(kind)
    assert e.accept_vehicle("forza", dash(100, 3), 10)
    with pytest.raises(ValueError, match="暂停驾驶"):
        e.test_effect(kind)
    assert blocks(e.render(10.04)) == (BRAKE_PEDAL, GAS_PEDAL)
    assert e.preview is None
    assert e.accept_vehicle("forza", dash(120, 4, throttle=255), 10.06)
    assert e.render(10.06).right == OFF
    assert e.render(10.09).right == PUSH
    e.emergency_stop()
    assert blocks(e.render(10.092)) == (OFF, OFF)


def test_kick_settings_validate_and_remember_prior_selection(tmp_path):
    (tmp_path / "settings.json").write_text('{"fh6_shift_mode":"adaptive","fh6_shift_grip":2}')
    e = Engine(tmp_path)
    assert e.fh6_shift_mode == "adaptive" and e.fh6_shift_grip == 1.25
    library = server.Library(tmp_path, root=tmp_path, scanner=lambda: [], capabilities={})
    app = server.create_app(tmp_path, tmp_path, hardware=False, library=library)
    with TestClient(app) as client:

        def change(**values):
            return client.post("/api/settings", headers={"X-DSAny-Token": app.state.token}, json=values)

        for bad in (True, -0.1, 1.501, "1.3"):
            assert change(fh6_shift_grip=bad).status_code == 422
        assert change(strength=1.25).status_code == 422
        assert change(fh6_shift_mode="kick", fh6_shift_grip=1.5).status_code == 200
    saved = Engine(tmp_path)
    assert saved.fh6_shift_mode == "kick" and saved.fh6_shift_grip == 1.5
