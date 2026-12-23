"""Replay the measured driving channels, never the controller or game process."""

import math

import pytest

from dsany.cyberpunk import CyberpunkSource
from dsany.driving import DrivingEffects
from dsany.protocol import OFF, vibration, zoned


def car(**values):
    return {
        "id": "a",
        "speed": 20,
        "rpm": 3000,
        "max_rpm": 7000,
        "gear": 2,
        "vz": 0,
        "driver": True,
        "slip": 0,
        "engine_on": True,
        "in_air": False,
        **values,
    }


def quiet(fx):
    assert fx.amplitude_l == fx.amplitude_r == 0


def test_recorded_idle_collision_flag_and_pedal_curves():
    effects = DrivingEffects()
    # The first and last parked speeds in the original 80-frame trace, m/s.
    for i, speed in enumerate((-0.011793072335422, -0.021104915067554)):
        v = dict(
            max_rpm=7100,
            gear=-1,
            slip=0,
            collision=True,
            handbrake=0,
            suspension=0,
            speed=speed,
            driver=True,
            rpm=800.00006103516,
        )
        effects.accept(v, 10 + i * 0.1)
        fx = effects.render(v, {}, 10 + i * 0.1)
        assert fx.left == zoned([0, 0, 1, 1, 2, 2, 3, 3, 4, 4])
        assert fx.right == zoned([0, 0, 1, 1, 1, 1, 1, 2, 2, 2])
        quiet(fx)


@pytest.mark.parametrize("side", [-1, 1])
def test_only_measured_bumps_can_bias_a_side(side):
    d = DrivingEffects()
    d.accept(car(right_z=0), 1)
    tilted = car(right_z=0.012 * side, suspension=100 * side)
    d.accept(tilted, 1.02)
    quiet(d.render(tilted, {}, 1.02))
    v = car(vz=0.4, right_z=0.024 * side)
    d.accept(v, 1.04)
    fx = d.render(v, {}, 1.04)
    assert (fx.amplitude_r > fx.amplitude_l) == (side == 1)
    assert 0 < fx.amplitude_l <= 0.144001 and 0 < fx.amplitude_r <= 0.108001
    quiet(d.render(v, {}, 1.04, road_gain=0))
    assert d.render(v, {}, 1.04, road_gain=0.5).amplitude_l == pytest.approx(0.5 * fx.amplitude_l)
    assert d.render(v, {}, 1.17).amplitude_l < 0.04


def test_old_stereo_mix_and_producer_clock_when_polling_jitters(tmp_path):
    s = CyberpunkSource(tmp_path)
    sample = {"schema": 1, "session": "driver", "active": True, "segment": 3}
    s.accept(dict(sample, seq=1, vehicle=car(), sample_ms=100), 1)
    s.accept(dict(sample, seq=3, vehicle=car(vz=0.4), sample_ms=120), 1.048)
    fx = s.render(1.048, {})
    assert (fx.amplitude_l, fx.amplitude_r) == pytest.approx((0.144, 0.108))
    assert "72 km/h" in fx.label
    s.accept(dict(sample, seq=4, vehicle=car(gear=3, vz=0.8), sample_ms=520), 1.065)
    quiet(s.render(1.065, {}))


def test_impossible_vertical_jump_clears_a_pending_bump():
    d = DrivingEffects()
    d.accept(car(), 1)
    d.accept(car(vz=0.4), 1.02)
    assert d.road > 0
    v = car(vz=100)
    d.accept(v, 1.04)
    quiet(d.render(v, {}, 1.04))


@pytest.mark.parametrize(
    "first,second",
    [
        (car(), car(id="b", gear=3, vz=0.5)),
        (car(), car(speed=200, gear=3, vz=0.5)),
        (car(in_air=True), car(gear=3, vz=0.5)),
        (car(engine_on=False), car(gear=3, vz=0.5)),
        (car(vz=0.5), {k: v for k, v in car().items() if k != "vz"}),
        ({k: v for k, v in car().items() if k != "vz"}, car(vz=0.5)),
        (car(), {k: v for k, v in car(gear=3, vz=0.5).items() if k != "speed"}),
    ],
)
def test_no_synthetic_road_or_shift_after_discontinuity(first, second):
    d = DrivingEffects()
    d.accept(first, 1)
    d.accept(second, 1.02)
    quiet(d.render(second, {}, 1.02))


def test_skid_gets_one_short_pulse_and_can_rearm():
    d = DrivingEffects()
    d.accept(car(), 1)
    v = car(skidding=True, slip=0.4)
    d.accept(v, 1.02)
    fx = d.render(v, {"l2": 190}, 1.02)
    assert fx.left == vibration(2, 2, 13) and fx.amplitude_l > 0
    quiet(d.render(v, {}, 1.02, road_gain=0))
    assert d.render(v, {"l2": 190}, 1.02, road_gain=0).left[0] == 0x21
    for i in range(1, 101):
        now = 1.02 + 0.02 * i
        d.accept(v, now)
        if i > 10:
            fx = d.render(v, {"l2": 190}, now)
            assert fx.left[0] == 0x21
            quiet(fx)
    d.accept(car(), 3.04)
    d.accept(v, 3.06)
    assert d.render(v, {}, 3.06).amplitude_l > 0
    quiet(d.render(v, {"r2": 255}, 3.32))


def test_limit_feedback_expires_despite_high_rpm():
    d = DrivingEffects()
    d.accept(car(rpm=6500), 1)
    v = car(rpm=7000)
    pulses = []
    for i in range(1, 51):
        now = 1 + 0.02 * i
        d.accept(v, now)
        fx = d.render(v, {"r2": 255}, now)
        if fx.right == vibration(3, 2, 35):
            pulses.append(now)
        if i > 12:
            assert 0 <= fx.amplitude_r <= 0.035
    assert pulses and pulses[-1] - pulses[0] < 0.12
    quiet(d.render(v, {}, 2))
    for state in (dict(engine_on=False), dict(in_air=True)):
        fx = d.render(car(**state), {"r2": 255}, 2)
        assert fx.left == fx.right == OFF
        quiet(fx)


def test_v2_throttle_and_shift_strength():
    d = DrivingEffects()
    d.accept(car(), 1)
    v = car(gear=3)
    d.accept(v, 1.02)
    fx = d.render(v, {"r2": 255}, 1.02)
    engine = 0.035 * 3000 / 7000 * 0.35
    assert fx.right == OFF
    assert fx.amplitude_r == pytest.approx(engine + 0.18)
    assert fx.amplitude_l == pytest.approx(engine * 0.45 + 0.18 * 0.6)
    assert d.render(v, {}, 1.07).amplitude_r == pytest.approx(0.18 * math.exp(-0.05 / 0.035))
    quiet(d.render(v, {}, 1.15))
