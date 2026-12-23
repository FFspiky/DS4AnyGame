from types import SimpleNamespace

import pytest

from dsany.engine import Engine
from dsany.game_feel import TITLES, describe
from dsany.generic import GenericEffects
from dsany.protocol import OFF
from dsany.routing import GameRouter

BOTH = {"l2": 180, "r2": 230, "b1": 1}


@pytest.mark.parametrize("game", TITLES)
def test_no_signal_no_action_and_independent_channels(game):
    g = GenericEffects()
    x = g.render("auto", BOTH, 1, game)
    assert x.left == x.right == OFF and x.amplitude_r == x.amplitude_l == 0
    assert x.source == "idle"
    g.update((0.91, 0), BOTH, 2)
    first = g.render("auto", BOTH, 2, game)
    assert 0.25 <= first.amplitude_l <= 0.78 and first.amplitude_r == 0
    assert first.source == "rumble" and describe(game)["name"] in first.label
    assert 40 <= first.frequency_l <= 110 and 100 <= first.frequency_r <= 225
    for tick in range(1, 60):
        g.update((0.91, 0), BOTH, 2 + tick / 60)
    steady = g.render("auto", BOTH, 3, game)
    assert steady.left == steady.right == OFF
    assert 0 < steady.amplitude_l < first.amplitude_l * 0.25
    assert steady.amplitude_r == 0
    assert g.render("auto", BOTH, 5.1, game).source == "idle"
    g.update((0, 0.7), {}, 6)
    opposite = g.render("auto", {}, 6, game)
    assert opposite.amplitude_l == 0 < opposite.amplitude_r
    assert opposite.left == opposite.right == OFF


@pytest.mark.parametrize(
    "game,left,right",
    [
        (814380, False, False),
        (1245620, False, True),
        (2358720, False, False),
        (2050650, False, True),
        (1237970, False, True),
        (1687950, False, False),
        (2001120, True, True),
        (1225570, True, True),
    ],
)
def test_trigger_roles_and_immediate_release(game, left, right):
    g = GenericEffects()
    g.update((0.5, 1), BOTH, 2)
    fx = g.render("auto", BOTH, 2.01, game)
    assert (fx.left != OFF, fx.right != OFF) == (left, right)
    relaxed = g.render("auto", {}, 2.02, game)
    assert relaxed.left == relaxed.right == OFF
    assert g.render("auto", BOTH, 2.05, game).right == OFF


def test_aim_gate_shoulder_timbre_and_explicit_override():
    g = GenericEffects()
    g.update((0.8, 0.7), BOTH, 1)
    assert g.render("auto", {"r2": 160}, 1, 2050650).right == OFF
    assert g.render("auto", BOTH, 1, 2050650).right != OFF
    assert g.render("auto", BOTH, 1, 814380).frequency_r > g.render("auto", {}, 1, 814380).frequency_r
    for name in ("free", "pistol", "melee", "pedals", "classic"):
        assert g.render(name, BOTH, 1, 814380) == g.render(name, BOTH, 1)
    assert g.render("auto", BOTH, 1, -1) == g.render("auto", BOTH, 1)
    assert describe(-1) is None


def test_full_engine_preserves_source_priority_and_clears_between_titles(tmp_path):
    e = Engine(tmp_path)
    e.device.status["input"] = BOTH.copy()
    e.mode = "xinput"
    e.set_context({"id": 123, "steam_id": 814380})
    e.restrict_sources = True
    e.rumble(255, 200)
    now = e.rumble_at
    assert "刀锋" in e.resolve(now).label
    e.game_style = "classic"
    assert "刀锋" not in e.resolve(now).label
    e.game_style = "auto"
    e.semantic.accept({"game": "demo", "event": "state", "weapon": "rifle"}, now)
    assert e.resolve(now).source == "events"
    e.mode = "native"
    assert e.resolve(now).source == "native"
    e.mode = "xinput"
    e.set_context({"id": 1237970})
    assert e.resolve(now).source == "idle"
    e.rumble(220, 220)
    assert "快速射击" in e.resolve(e.rumble_at).label
    e.enabled = False
    assert e.resolve(now).left == e.resolve(now).right == OFF


def test_titles_visible_in_automatic_routing_only():
    context = SimpleNamespace(rules={}, styles={})
    game = {"id": 814380, "route": "generic", "tuning": describe(814380)}
    assert "刀锋" in GameRouter.plan(context, game)[3]
    context.styles[814380] = "free"
    assert "刀锋" not in GameRouter.plan(context, game)[3]
