import json

import pytest

from dsany.engine import Engine
from dsany.generic import STYLES, GenericEffects
from dsany.protocol import OFF


def test_two_independent_channels_and_long_level_adaptation():
    g = GenericEffects()
    g.update((1.0, 0), {}, 10)
    first = g.render("auto", {}, 10)
    for i in range(1, 501):
        g.update((1.0, 0), {}, 10 + i / 100)
    steady = g.render("auto", {}, 15)
    assert first.amplitude_l > 0.7 and 0.29 < steady.amplitude_l < 0.36
    assert first.amplitude_r == 0 == steady.amplitude_r
    assert first.frequency_l > steady.frequency_l
    assert first.right == first.left == OFF
    assert g.render("auto", {}, 17).source == "idle"
    g.update((0, 1.0), {}, 18)
    right = g.render("auto", {}, 18)
    assert right.amplitude_l == 0 and right.amplitude_r > 0.7
    assert right.frequency_r > first.frequency_l


def test_short_motor_signal_survives_sub_frame_stop():
    g = GenericEffects()
    g.update((0.4, 0.2), {}, 100)
    g.update((0, 0), {}, 100.003)
    a = g.render("auto", {}, 100.011)
    assert a.amplitude_l > a.amplitude_r > 0
    for i in range(20):
        g.update((0, 0), {}, 100.004 + i * 0.002)
    assert g.render("auto", {}, 100.06).source == "idle"


def test_both_physical_action_and_motor_attack_required():
    g = GenericEffects()
    g.update((1.0, 1.0), {}, 100)
    held = {"r2": 201}
    assert g.render("auto", held, 100.02).right == OFF
    g.update((0, 0), held, 100.05)
    g.update((0, 0.12), held, 100.08)
    assert g.render("auto", held, 100.1).right == OFF
    g.update((0.7, 0.6), held, 100.12)
    hit = g.render("auto", held, 100.125)
    assert hit.left == OFF and hit.right[0] == 0x26
    g.update((0.7, 0.6), held, 100.18)
    assert g.render("auto", held, 100.20).right == OFF
    g.update((0, 0), held, 100.24)
    g.update((0.8, 0.8), held, 100.27)
    assert g.render("auto", held, 100.28).right[0] == 0x26
    assert g.render("auto", {}, 100.29).right == OFF
    assert g.render("auto", held, 100.3).right == OFF


@pytest.mark.parametrize("style", ("classic", "free"))
def test_preserve_free_triggers(style):
    g = GenericEffects()
    state = {"r2": 222, "l2": 188}
    g.update((0.2, 0.8), state, 1)
    fx = g.render(style, state, 1.01)
    assert fx.left == fx.right == OFF
    if style == "classic":
        assert (fx.amplitude_l, fx.amplitude_r) == pytest.approx((0.14, 0.56))
        g.update((0, 0), state, 1.014)
        assert g.render(style, state, 1.015).source == "idle"


def test_bow_trigger_uses_time_and_motion_then_releases_once():
    g = GenericEffects()
    state = {"r2": 226}
    initial = g.render("bow", state, 3)
    held = g.render("bow", state, 4)
    assert initial.right[0] == 0x22 == held.right[0]
    assert held.right[3] > initial.right[3]
    assert held.amplitude_r == 0
    released = g.render("bow", {}, 4.1)
    assert released.right == OFF and released.amplitude_r > 0.2
    assert g.render("bow", {}, 4.2).amplitude_r < released.amplitude_r
    assert g.render("bow", {}, 4.3).amplitude_r == 0
    g.render("bow", {"r2": 40}, 5)
    assert g.render("bow", {}, 5.05).amplitude_r == 0


@pytest.mark.parametrize("style", STYLES)
def test_clip_safe_quiet_no_spurious_grip(style):
    g = GenericEffects()
    for i in range(10):
        now = 10 + i / 20
        fx = g.render(style, {}, now)
        assert fx.amplitude_l == 0 == fx.amplitude_r
        assert len(fx.left) == 11 == len(fx.right)
    g.update((1.0, 1.0), {"l2": 241, "r2": 220}, 11)
    fx = g.render(style, {"l2": 240, "r2": 200}, 11.01)
    assert max(fx.amplitude_l, fx.amplitude_r) <= 0.75


def test_telemetry_has_priority_and_stop_forgets_preset(tmp_path):
    e = Engine(tmp_path)
    e.mode = "xinput"
    e.game_style = "pistol"
    assert e.render(4).right[0] == 0x25
    e.receivers.receive(
        "events",
        json.dumps({"event": "bow_draw", "game": "test", "draw": 0.9}).encode(),
        e.sources["events"],
    )
    import time

    now = time.monotonic()
    fx = e.render(now)
    assert fx.source == "events" and fx.right[0] == 0x22
    assert e.render(now + 2).right[0] == 0x25
    e.rumble(255, 255)
    e.emergency_stop()
    assert e.render(now + 0.01).right == OFF
    e.configure({"enabled": True})
    assert not e.render(now + 0.02).amplitude_l
