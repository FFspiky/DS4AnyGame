"""Offline replay of pad packets, real-code feedback and mocked device paths."""

import pytest

from dsany.elden_online import APP, DEMOS, Feel, preview
from dsany.generic import GenericEffects
from dsany.protocol import OFF
from dsany.telemetry import Effect


class Replay:
    def __init__(self, scheme="adaptive", power="normal"):
        self.feel = Feel(scheme, power)
        self.generic = GenericEffects()
        self.n = 0
        self.step()

    def step(self, count=1, *, rumble=None, focus=True, stale=0, options=None, **fields):
        raw = dict(b0=8, b1=0, b2=0, l2=0, r2=0)
        raw.update(fields)
        original = raw.copy()
        for _ in range(count):
            self.n += 1
            self.now = t = self.n / 100
            if focus is not None:
                self.feel.focus(focus, t)
            if rumble is not None:
                self.generic.update(rumble, raw, t)
            base = self.generic.render("auto", raw, t, APP)
            fx = self.feel.render(raw, t - stale, t, self.generic.motors, base, **(options or {}))
            assert raw == original
            assert 0 <= max(fx.amplitude_l, fx.amplitude_r) <= 0.78
        return fx


def quiet(fx):
    return fx.left == fx.right == OFF and fx.amplitude_l == fx.amplitude_r == 0


@pytest.mark.parametrize("kind", DEMOS)
def test_demo_is_bounded_and_copied(kind):
    frames = [preview(kind, n * 0.01) for n in range(151)]
    assert any(f.left != OFF for f in frames)
    assert any(f.right != OFF for f in frames)
    assert any(f.amplitude_l > 0.1 for f in frames)
    assert any(f.amplitude_r > 0.1 for f in frames)
    assert quiet(frames[-1]) and quiet(frames[0])
    a = preview(kind, 0.2)
    a.amplitude_l = 0
    assert preview(kind, 0.2).amplitude_l > 0


def test_hold_contours_and_release():
    releases = {}
    for mode in ("adaptive", "blade", "heavy", "staff", "bow"):
        r = Replay(mode)
        assert quiet(r.step(3, r2=120))
        first = r.step(4, r2=150)
        late = r.step(130, r2=230)
        assert OFF != first.right != late.right != OFF
        assert late.amplitude_l == late.amplitude_r == 0
        released = r.step()
        assert released.right == OFF and released.amplitude_r > released.amplitude_l > 0
        releases[mode] = released.amplitude_r
        assert quiet(r.step(17))
    assert releases["heavy"] > releases["adaptive"] > releases["blade"]


@pytest.mark.parametrize("fields", [dict(b1=2), dict(r2=235)])
def test_both_bow_slots_tension_and_rebound(fields):
    r = Replay("bow")
    assert r.step(62, **fields).right != OFF
    first = r.step()
    assert first.right == OFF and first.amplitude_r > 0.2
    low = r.step(4).amplitude_r
    assert r.step(2).amplitude_r > low
    assert quiet(r.step(5))


@pytest.mark.parametrize(
    "fields",
    [
        dict(b0=0x48),
        dict(b0=0x88),
        dict(b0=2),
        dict(b1=32),
        dict(b2=1),
        dict(b2=2),
        dict(focus=False),
        dict(stale=0.13),
    ],
)
def test_interrupt_clears_and_requires_neutral(fields):
    r = Replay("heavy")
    assert r.step(72, r2=233).right != OFF
    assert quiet(r.step(r2=234, **fields))
    assert quiet(r.step(90, r2=235))
    assert quiet(r.step())
    assert r.step(7, r2=210).right != OFF


def test_focus_timeout_and_trigger_time_limit():
    r = Replay()
    r.step(20, r2=225)
    assert quiet(r.step(18, r2=230, focus=None))
    assert quiet(r.step(r2=230))
    r.step()
    assert quiet(r.step(620, r2=220))
    assert quiet(r.step())


def test_crosstalk_and_jitter():
    r = Replay("crossbow")
    assert quiet(r.step(50, r2=43))
    assert r.step(10, r2=112).right[0] == 0x25
    assert r.feel.pulses == {}
    assert r.step(r2=170).amplitude_r > 0.2
    assert r.step(15, r2=192).amplitude_r == 0
    assert quiet(r.step())
    assert r.step(6, b1=2).amplitude_r > 0


@pytest.mark.parametrize(
    "fields,tag,side",
    [(dict(b1=1), "guard", "left"), (dict(l2=210), "clash", "left"), (dict(r2=215), "strike", "right")],
)
def test_motor_edges_are_one_shot_and_use_the_pressed_side(fields, tag, side):
    r = Replay()
    r.step(20, **fields)
    fx = r.step(rumble=(0.53, 0.36), **fields)
    assert getattr(fx, side)[0] == 0x26 and tag in r.feel.pulses
    first = r.feel.last_motor
    r.step(36, rumble=(0.53, 0.36), **fields)
    assert tag not in r.feel.pulses and first == r.feel.last_motor
    assert r.feel.status(r.now, True)["rumble"]
    assert not r.feel.status(r.now, False)["rumble"]


def test_release_does_not_double_game_impulse():
    r = Replay("heavy")
    r.step(42, r2=235)
    r.step(r2=235, rumble=(0.15, 0.74))
    assert r.step().right == OFF
    assert "heavy" not in r.feel.pulses


def test_audio_cannot_fire_from_background_alone():
    r = Replay()
    opts = {"audio": True}
    r.feel.audio(0.001, r.now)
    r.feel.audio(0.25, r.now + 0.005)
    assert quiet(r.step(options=opts))
    r.step(30, r2=200, options=opts)
    r.step(options=opts)
    r.feel.audio(0.001, r.now)
    r.feel.audio(0.28, r.now + 0.005)
    r.step(options=opts)
    assert "sound" in r.feel.pulses
    r.step(20)
    assert quiet(r.step())


def test_latched_preset_and_visible_ammo_evidence():
    r = Replay()
    r.step(25, r2=160, options={"icons": {"right": "heavy"}})
    r.step(6, r2=220, options={"icons": {"right": "blade"}})
    assert r.feel.style == "heavy"
    r.step(18)
    r.step(55, r2=217, options={"sight": True})
    assert r.feel.style == "bow"
    hud = Effect(source="eldenring", label="第二格弹药减 1", amplitude_r=0.48)
    shot = r.step(options={"sight": True, "hud": hud, "hud_events": {"ammo_2"}})
    assert shot.right == OFF and shot.amplitude_r == 0.48 and shot.label == hud.label
    assert "bow" not in r.feel.pulses


def test_max_pressure_tick_once_and_motor_takes_precedence():
    r = Replay("heavy")
    ticks = [r.step(r2=234).right[0] for _ in range(180)]
    assert 2 <= ticks.count(0x26) <= 5 and ticks[-1] == 0x21
    assert r.step(rumble=(0.42, 0.55)).right == OFF
    assert set(r.feel.pulses) == {"strike"}


def test_noise_filter_keeps_valid_early_motor_attack():
    r = Replay()
    r.step(b1=1, rumble=(0.7, 0.2))
    assert r.step(5, b1=1).left[0] == 0x26
    assert r.step().left == OFF


def test_legacy_and_current_gain_do_not_multiply_preview_in_place():
    amplitudes = [
        preview("pad_er_bow_" + power, 1.06).amplitude_r for power in ("soft", "normal", "strong")
    ]
    assert 0 < amplitudes[0] < amplitudes[1] < amplitudes[2]
