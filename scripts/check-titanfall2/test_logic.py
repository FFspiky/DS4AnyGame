"""Developer-only replay of the campaign producer in stock Squirrel 3.2.

This checks the algorithm. The Respawn parser test covers the unmodified syntax.
Neither test implements Northstar, the game VM, or its asynchronous filesystem.
"""

import json
import os
import re
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from dsany import titanfall2 as tf
from dsany.game_signals import Session, Target
from dsany.protocol import OFF
from dsany.protocol import weapon as trigger_weapon

HERE = Path(__file__).resolve().parent
MOD = HERE.parents[1] / "adapters/titanfall2/DS4AnyGame.Campaign"
SOURCE = MOD / "mod/scripts/vscripts/ds4ag_tf2_campaign.nut"
DEFAULTS = {"bool": "false", "int": "0", "float": "0.0", "string": '""'}
EPOCH = 1751000000


def _constructor(match):
    # Structs in Respawn Squirrel are reference types. Use a fresh table with
    # the same scalar initializers for every declaration of an empty struct.
    table = []
    for row in match[2].strip().splitlines():
        kind, key, *value = row.strip().split(" ", 2)
        default = value[0].removeprefix("= ") if value else DEFAULTS[kind]
        table.append(key + " = " + default)
    return "function " + match[1] + "() {\n return { " + ",\n  ".join(table) + " }\n}"


def _function(match):
    names = [arg.strip().split()[-1] for arg in match[2].split(",") if arg.strip()]
    return f"function {match[1]}({','.join(names)})"


def _standard_squirrel(code):
    """Adapt just this file's Respawn declarations, thread start and array membership."""
    source = code.removeprefix("global function DS4AG_TF2_Start\n")
    source, count = re.subn(r"(?ms)^struct (DS4AG_TF2_\w+)\n\{\n([^{}]+)\n\}", _constructor, source)
    assert count == 2
    source, count = re.subn(
        r"(?m)^(?:string|void|DS4AG_TF2_Frame) function (DS4AG_TF2_\w+)\(([^()]*)\)", _function, source
    )
    assert count == 5
    source = re.sub(r"(?m)^([ \t]+)(DS4AG_TF2_(?:Frame|Edges)) (\w+)$", r"\1local \3 = \2()", source)
    source = re.sub(
        r"(?m)^([ \t]+)(?:int|bool|float|string|entity|array<\w+>|DS4AG_TF2_Frame) (\w+ = )",
        r"\1local \2",
        source,
    )
    assert source.count("thread DS4AG_TF2_Observe") == 1
    assert source.count("maps.contains( levelName )") == 1
    return source.replace("thread DS4AG_TF2_Observe", "DS4AG_TF2_Observe").replace(
        "maps.contains( levelName )", "maps.find( levelName ) != null"
    )


@pytest.fixture(scope="session")
def vm():
    # Do not resolve "sq" from PATH. Other programs also have this name.
    raw = os.environ.get("DS4AG_TEST_SQUIRREL")
    if not raw:
        pytest.skip("Set DS4AG_TEST_SQUIRREL to the absolute path of a trusted Squirrel 3.2 CLI")
    exe = Path(raw)
    assert exe.is_absolute() and exe.is_file()
    if os.name == "nt":
        assert exe.suffix.lower() == ".exe"
    version = subprocess.run([exe, "-v"], text=True, capture_output=True, timeout=5, check=True)
    assert "Squirrel 3.2" in version.stdout + version.stderr
    mock = (HERE / "mock-campaign.nut").read_text("utf-8")
    return exe, mock + "\n" + _standard_squirrel(SOURCE.read_text("utf-8"))


def _run(vm, path, frames, initial):
    exe, program = vm
    setup = "\n".join(f"::{key} = {json.dumps(value)}" for key, value in initial.items())
    steps = ",\n".join(
        "{ " + ", ".join(f"{key}={json.dumps(value)}" for key, value in step.items()) + " }"
        for step in frames
    )
    body = (
        program
        + "\n::steps <- ["
        + steps
        + "]\n"
        + setup
        + '\nDS4AG_TF2_Start()\nprint("DONE "+calls+" "+writes+"\\n")\n'
    )
    script = path / "campaign-check.nut"
    script.write_text(body, encoding="ascii")
    result = subprocess.run([exe, script], cwd=path, capture_output=True, text=True, timeout=6)
    lines = result.stdout.splitlines()
    assert not result.returncode and not result.stderr and lines and lines[-1].startswith("DONE "), (
        result.stderr,
        lines[-8:],
    )
    _, calls, writes = lines.pop().split()
    assert int(writes) == len(lines)
    return int(calls), lines


@pytest.fixture
def run(tmp_path, vm, monkeypatch):
    session = Session(Target(1237970, "titanfall2", tmp_path, True))
    folder = tmp_path / tf._FOLDER
    folder.mkdir(parents=True)
    clock = SimpleNamespace(time=lambda: EPOCH)
    monkeypatch.setattr(tf, "time", clock)
    silent = SimpleNamespace(level=lambda _: 0.0)

    def replay(frames, **initial):
        calls, lines = _run(vm, tmp_path, frames, initial)
        result = SimpleNamespace(calls=calls, events=[], frames=[], effects=[], cues=[])
        previous = 0
        for line in lines:
            mark, time_ms, file, payload = line.split(" ", 3)
            t = int(time_ms)
            assert mark == "OUT" and file in tf._SLOTS
            data = payload.encode("ascii")
            assert len(data) <= 512
            result.frames.append(tf._decode(data, tf._SLOTS.index(file)))
            assert not previous or t - previous >= 49
            previous = t
            path = folder / file
            path.write_bytes(data)
            wall = EPOCH + t / 1000
            os.utime(path, (wall, wall))
            clock.time = lambda stamp=wall: stamp
            now = 1 + t / 1000
            batch = session.poll(now)
            events = batch[0]
            assert not session.poll(now + 0.009)[0]
            result.events.extend(events)
            session.accept(batch, now)
            result.cues.extend(k for k, (stamp, _) in session.pulses.items() if stamp == now)
            result.effects.append(session.render(now, (silent, silent)))
        assert session.render(2 + previous / 1000, (silent, silent)) is None
        result.kinds = [e["event"] for e in result.events if e["event"] != "state"]
        return result

    return replay


@pytest.mark.parametrize("level", sorted(tf._MAPS))
def test_single_pilot_baseline_in_each_stock_map(run, level):
    out = run([dict(now=60)], level=level)
    assert out.calls == 2 and len(out.frames) == 1 and out.frames[0].session[0] == level
    assert not out.kinds and out.events[0]["role"] == "pilot"
    assert out.effects[0].right != OFF and out.effects[0].left == OFF


@pytest.mark.parametrize(
    "bad",
    [
        dict(level="sp_coop"),
        dict(level="mp_angel_city"),
        dict(level="sp_testing"),
        dict(playing=False),
        dict(multi=True),
    ],
)
def test_campaign_only(run, bad):
    out = run([dict(now=60)], **bad)
    assert not out.calls and not out.frames


@pytest.mark.parametrize(
    "bad",
    [
        dict(count=0),
        dict(count=2),
        dict(cin=1),
        dict(alive=False),
        dict(valid=False),
        dict(disabled=True),
        dict(context=True),
        dict(hp=0),
        dict(hp=101),
    ],
)
def test_loss_of_control_sends_one_reset(run, bad):
    out = run([dict(now=60), dict(now=180, **bad), dict(now=300)])
    assert out.kinds == ["reset"] and len(out.frames) == 2
    assert out.effects[-1] is None


@pytest.mark.parametrize(
    "off", [dict(level="sp_sewers1"), dict(multi=True), dict(playing=False), dict(denied=True)]
)
def test_stop_on_map_change_multiplayer_or_write_failure(run, off):
    out = run([dict(now=60), dict(now=180, shots=1, clip=34, **off), dict(now=300)])
    assert out.calls == 2 and len(out.frames) == 1 and not out.kinds


def test_pilot_actions_and_trigger_release(run):
    out = run(
        [
            dict(now=60),
            dict(now=120, shots=1, clip=34, aim=True),
            dict(now=180, reloading=True),
            dict(now=240, clip=35, reloading=False),
            dict(now=300, melee=True, hp=80),
            dict(now=360, melee=False),
            dict(now=420, wall=True),
            dict(now=480, cloak=True),
        ]
    )
    assert out.kinds == ["fire", "reload", "melee", "damage", "wall_run", "cloak"]
    assert out.cues == ["pilot_fire", "reload", "pilot_melee", "damage", "wall_run", "cloak"]
    base, shot, reload, ready, melee = out.effects[:5]
    assert shot.left != OFF and shot.right not in (OFF, base.right)
    assert shot.amplitude_r > 0
    assert reload.left == reload.right == melee.left == melee.right == OFF
    assert ready.right == base.right


@pytest.mark.parametrize(
    "changes",
    [
        dict(shots=1),
        dict(clip=34),
        dict(clip=33, shots=1),
        dict(clip=34, shots=2),
        dict(cost=0, shots=1),
        dict(clip=-1, shots=36),
        dict(shots=-1, clip=36),
        dict(shots=2, clip=33, cost=2),
        dict(shots=1, clip=34, gun=17),
        dict(shots=1, clip=34, weapon="mp_weapon_car"),
        dict(shots=1, clip=34, owned=False),
        dict(shots=1, clip=34, offhand=True),
        dict(shots=1, clip=34, armed=False),
        dict(shots=1, clip=34, melee=True),
        dict(shots=1, clip=34, reloading=True),
    ],
)
def test_never_infer_a_shot_after_swap_or_inconsistent_observations(run, changes):
    out = run([dict(now=60), dict(now=180, **changes), dict(now=300)])
    assert "fire" not in out.kinds
    assert not any(name.endswith("_fire") for name in out.cues)


def test_multi_round_weapon(run):
    out = run([dict(now=60, cost=2), dict(now=180, shots=3, clip=29), dict(now=300, shots=4, clip=27)])
    assert out.kinds == ["fire", "fire"] and out.frames[-1].actions == 4


def test_embark_shields_doom_and_disembark(run):
    out = run(
        [
            dict(now=60),
            dict(now=120, titan=True, hp=2200, hpMax=2200, weapon="mp_titanweapon_40mm"),
            dict(now=180, shield=800),
            dict(now=240, shield=0),
            dict(now=300, doomed=True, hp=1200),
            dict(now=360, melee=True),
            dict(now=420, titan=False, hp=90, hpMax=100, melee=False),
        ]
    )
    assert out.kinds == ["reset", "shield_loss", "shield_empty", "damage", "doomed", "melee", "reset"]
    assert out.cues == [
        "titan",
        "shield_loss",
        "shield_empty",
        "damage",
        "doomed",
        "titan_melee",
        "pilot",
    ]
    assert [e["role"] for e in out.events if e.get("role_changed")] == ["titan", "pilot"]


@pytest.mark.parametrize(
    "data",
    [dict(soulOwned=False), dict(soulValid=False), dict(chassis=10), dict(capacity=0), dict(shield=-1)],
)
def test_ignore_other_titans_and_unknown_shields(run, data):
    out = run([dict(now=60, titan=True), dict({"now": 180, "shield": 400}, **data), dict(now=300)])
    assert not {"shield_loss", "shield_empty", "doomed"} & set(out.kinds)


def test_coalesce_between_writes(run):
    out = run(
        [
            dict(now=60),
            dict(now=70, shots=1, clip=34),
            dict(now=80, shots=2, clip=33),
            dict(now=90, shots=3, clip=32),
            dict(now=120),
            dict(now=240),
        ]
    )
    assert out.kinds == ["fire"] and out.frames[-1].actions == 3


def test_dont_replay_shots_from_a_pause(run):
    out = run(
        [
            dict(now=60),
            dict(now=950, shots=1, clip=34),
            dict(now=1050),
            dict(now=1110, shots=2, clip=33),
        ]
    )
    assert out.kinds == ["reset", "fire"]


@pytest.mark.parametrize("rate", [30, 60, 120, 144, 240])
def test_regular_cadence_across_frame_rates(run, rate):
    frames = []
    for index in range(1, rate * 6 + 1):
        t = round(1000 * index / rate)
        shots = min(28, t // 200)
        frames.append(dict(now=t, shots=shots, clip=35 - shots))
    out = run(frames)
    assert out.kinds == ["fire"] * 28
    assert out.cues == ["pilot_fire"] * 28


@pytest.mark.parametrize(
    "weapon,titan,strength,fire",
    [
        ("mp_weapon_car", False, 2, "pilot_fire"),
        ("mp_weapon_rspn101", False, 3, "pilot_fire"),
        ("mp_weapon_mastiff", False, 4, "heavy_fire"),
        ("mp_titanweapon_40mm", True, 5, "titan_fire"),
    ],
)
def test_trigger_and_grips_follow_the_reported_weapon(run, weapon, titan, strength, fire):
    out = run(
        [
            dict(now=60, weapon=weapon, titan=titan),
            dict(now=120, aim=True),
            dict(now=180, shots=1, clip=34),
            dict(now=360, aim=False),
            dict(now=420, armed=False),
        ]
    )
    assert out.cues == [fire]
    idle, aiming, shot, reset, empty = out.effects
    assert idle.right == trigger_weapon(3, 7 if strength > 3 else 6, strength)
    assert idle.left == OFF and aiming.left != OFF and shot.left == aiming.left
    assert shot.right[0] == 0x26 and min(shot.amplitude_l, shot.amplitude_r) > 0
    assert reset.left == OFF and reset.right == idle.right
    assert reset.amplitude_l == reset.amplitude_r == 0
    assert empty.left == empty.right == OFF


def test_changing_to_the_same_model_resets_counts_but_not_later_shots(run):
    out = run(
        [
            dict(now=60),
            dict(now=120, shots=1, clip=34),
            dict(now=180, gun=12, shots=2, clip=33),
            dict(now=240, shots=3, clip=32),
        ]
    )
    assert out.kinds == ["fire", "reset", "fire"]
    assert [f.actions for f in out.frames] == [0, 1, 0, 1]
    assert [f.equipment for f in out.frames] == [0, 0, 1, 1]
