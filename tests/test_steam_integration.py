import json
import time
from types import SimpleNamespace

import pytest

from dsany.engine import Engine
from dsany.events import SemanticEffects, normalize_event
from dsany.library import Library
from dsany.protocol import OFF
from dsany.re4 import FRAME_RELATIVE
from dsany.routing import GameRouter


@pytest.mark.parametrize("appid,adapter", [(646570, "sts1"), (2868840, "sts2"), (2050650, "re4")])
def test_routing_probes_plugin_and_preserves_explicit_style(tmp_path, appid, adapter):
    sample = dict(store="steam", name="sample", id=appid, path=tmp_path)
    lib = Library(tmp_path, root=tmp_path, scanner=lambda: [sample])
    g = lib.items[appid]
    assert g["adapter"] == adapter and g["tuning"] and not g["adapter_ready"]
    planner = SimpleNamespace(rules={}, styles={})
    assert GameRouter.plan(planner, g)[1] == "generic"
    assert GameRouter.plan(planner, {**g, "adapter_ready": True})[1] == "plugin"
    planner.rules = {appid: "generic"}
    assert GameRouter.plan(planner, {**g, "adapter_ready": True})[1] == "generic"
    if appid == 646570:
        assert "javaw.exe" in lib.processes[appid][1]


@pytest.mark.parametrize("game", ["sts1", "sts2"])
def test_spire_never_latches_triggers_even_if_release_is_lost(game):
    s = SemanticEffects()

    def push(name, tag, side, t):
        s.accept(normalize_event(dict(game=game, event=name, weapon=tag, side=side)), t)

    push("block", "block_gain", "left", 5)
    push("melee", "card_attack", "right", 5.01)
    hit = s.render(5.02)
    assert hit.left == hit.right == OFF and hit.amplitude_l and hit.amplitude_r
    assert not s.active(5.13)
    push("damage", "hp_loss", "both", 5.2)
    push("impact", "enemy_hit", "right", 5.21)
    assert "失去生命" in s.render(5.22).label
    s.accept({"game": game, "event": "reset"}, 5.23)
    assert s.render(5.24) is None


def test_re4_file_through_engine_and_source_change(tmp_path):
    e = Engine(tmp_path / "runtime")
    e.set_context(dict(id=2050650, adapter="re4"), re4_root=tmp_path)
    path = tmp_path / FRAME_RELATIVE
    path.parent.mkdir(parents=True)
    payload = dict(
        schema=1,
        game="re4",
        session="a",
        segment=1,
        active=True,
        sent=int(time.time()),
        weapon_id=4100,
        aim=True,
        block=0,
        ammo=8,
        fire=0,
        reload=0,
        hit=0,
        loss=0.0,
    )

    def emit(seq, **fields):
        payload.update(seq=seq, tick=seq * 50, **fields)
        path.write_text(json.dumps(payload))
        e.poll_re4(e.re4, 1 + 0.05 * seq)
        return e.resolve(1 + 0.05 * seq)

    assert "霰弹枪" in emit(1).label
    fire = emit(2, ammo=7, fire=100)
    assert fire.source == "events" and fire.amplitude_r > fire.amplitude_l > 0
    emit(3)
    parry = emit(4, block=1, aim=False)
    assert parry.left == parry.right == OFF and parry.amplitude_l > 0
    emit(5)
    emit(6)
    assert emit(7).amplitude_l == 0
    assert e.resolve(1.40).source == "events"
    e.poll_re4(e.re4, 2)
    assert e.resolve(2).source == "idle"

    class Swapped:
        def poll(self, now):
            e.set_context(dict(id=646570, adapter="sts1"))
            return [{"game": "re4", "event": "damage"}]

    e.re4 = Swapped()
    e.poll_re4(e.re4, 3)
    assert e.resolve(3).source == "idle"
    assert e.re4 is None
