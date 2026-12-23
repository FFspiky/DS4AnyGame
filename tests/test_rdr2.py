"""Replay the same C++ transition logic and datagrams as the story-mode ASI."""

import json
import socket
import subprocess
import sys
from pathlib import Path
from threading import Lock
from types import SimpleNamespace

import pytest

from dsany.events import KINDS, SemanticEffects, decode_event
from dsany.protocol import OFF
from dsany.receivers import PORTS, Receivers

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "scripts/build-rdr2.py"
DRIVER = ROOT / "build/rdr2/replay.exe"
CANCEL = "bow_cancel" if "bow_cancel" in KINDS else "reset"
WEAPONS = ("", "bow", "pistol", "revolver", "repeater", "rifle", "sniper", "shotgun", "gun")


def frame(
    ms,
    weapon="bow",
    *,
    ped=1,
    clock=None,
    wid=None,
    ammo_type=7,
    ammo=12,
    hp=100,
    max_hp=100,
    aim=True,
    attack=False,
    cancel=False,
    shooting=False,
    recent=False,
    reload=False,
):
    kind = WEAPONS.index(weapon)
    return (
        ms,
        ms if clock is None else clock,
        ped,
        kind if wid is None else wid,
        kind,
        ammo_type,
        ammo,
        hp,
        max_hp,
        aim,
        attack,
        cancel,
        shooting,
        recent,
        reload,
    )


@pytest.fixture(scope="module")
def replay():
    if sys.platform != "win32":
        pytest.skip("The native replay driver uses Windows UDP")
    pytest.importorskip("ziglang")
    subprocess.run([sys.executable, "-B", BUILD, "--replay"], check=True, cwd=ROOT)

    def execute(*frames, sock=None, receiver=None):
        args = [DRIVER]
        if sock is not None:
            args.append(str(sock.getsockname()[1]))
        data = "".join(" ".join(str(int(x)) for x in row) + "\n" for row in frames)
        proc = subprocess.run(
            args, input=data.encode("ascii"), stdout=subprocess.PIPE, timeout=10, check=True, cwd=ROOT
        )
        results = []
        for line in proc.stdout.splitlines():
            index, packet = line.split(b" ", 1)
            if sock is not None:
                wire, (sender, _) = sock.recvfrom(8192)
                assert sender == "127.0.0.1"
                assert packet == wire
                if receiver is not None:
                    receiver.receive("events", wire, receiver.sources["events"])
            event = decode_event(packet)
            assert event["game"] == "rdr2"
            assert len(packet) < 224 and json.loads(packet)["event"] == event["event"]
            results.append((int(index), event))
        return results

    return execute


def kinds(events):
    return [event["event"] for _, event in events]


def render(events, frames):
    effects = SemanticEffects()
    for index, event in events:
        effects.accept(event, 10 + frames[index][0] / 1000)
    return effects


def test_built_plugin_imports():
    pytest.importorskip("pefile")
    subprocess.run([sys.executable, "-B", BUILD, "--check"], check=True, cwd=ROOT)


def test_draw_estimate_uses_game_clock_and_saturates(replay):
    rows = [frame(0)] + [
        frame(t, attack=True, clock=c)
        for t, c in [(10, 10), (20, 15), (260, 210), (550, 435), (905, 860), (1200, 1150)]
    ]
    events = replay(*rows)
    assert events[0][1]["weapon"] == "" and events[0][1]["aim"] == 1
    assert [i for i, event in events if event["event"] == "bow_draw"] == [1, 3, 4, 5, 6]
    assert [event["draw"] for _, event in events[1:]] == [0, 0.235, 0.5, 1, 1]
    effects = render(events, rows)
    assert effects.render(11.21).right != OFF
    assert not effects.active(12.71) and effects.render(12.71) is None


@pytest.mark.parametrize("signal", [{"shooting": True}, {"recent": True}, {"ammo": 11}])
def test_release_requires_evidence_and_fires_once(replay, signal):
    rows = [
        frame(0, attack=True),
        frame(300, attack=True),
        frame(600, attack=True),
        frame(650),
        frame(670, **signal),
        frame(700, shooting=True, recent=True, ammo=11),
        frame(720, recent=True, ammo=11),
    ]
    events = replay(*rows)
    assert [(i, e["event"]) for i, e in events if e["event"] == "bow_release"] == [(4, "bow_release")]
    assert CANCEL not in kinds(events) and "fire" not in kinds(events)
    # Even before the delayed confirmation the user should feel no residual draw.
    pending = render([(i, e) for i, e in events if i <= 3], rows).render(10.66)
    assert pending.right == OFF and pending.amplitude_r == 0
    effects = render(events, rows)
    released = effects.render(10.70)
    assert released.right == OFF and released.amplitude_r > 0
    assert effects.render(10.80).amplitude_r == 0


def test_unconfirmed_release_never_pulses_or_consumes_late_shots(replay):
    rows = [
        frame(0, attack=True),
        frame(270, attack=True),
        frame(300),
        frame(461),
        frame(470, shooting=True, ammo=11),
    ]
    events = replay(*rows)
    assert kinds(events).count(CANCEL) == 1 and "bow_release" not in kinds(events)
    fx = render(events, rows).render(10.48)
    assert fx.left == fx.right == OFF and fx.amplitude_r == 0


@pytest.mark.parametrize(
    "change",
    [{"aim": False}, {"cancel": True}, {"reload": True}, {"ammo_type": 8, "ammo": 11}, {"ammo": 0}],
)
def test_cancel_while_held_needs_a_new_pull(replay, change):
    rows = [
        frame(0, attack=True),
        frame(100, attack=True, **change),
        frame(180, attack=True),
        frame(200),
        frame(250, attack=True),
    ]
    events = replay(*rows)
    assert [(i, e["event"]) for i, e in events if e["event"] != "state"] == [
        (0, "bow_draw"),
        (1, CANCEL),
        (4, "bow_draw"),
    ]
    assert events[-1][1]["draw"] == 0


def test_switch_during_draw_or_confirmation_does_not_fire(replay):
    for middle in ([], [frame(70)]):
        events = replay(
            frame(0, attack=True),
            *middle,
            frame(90, "rifle", shooting=True, recent=True, ammo=11),
            frame(110, "rifle", recent=True, ammo=11),
            frame(130, "", aim=False),
        )
        assert CANCEL in kinds(events)
        assert "bow_release" not in kinds(events) and "fire" not in kinds(events)
        assert [event["weapon"] for _, event in events if event["event"] == "state"][-2:] == [
            "rifle",
            "",
        ]
        assert all(not e["firing"] for _, e in events)


def test_gun_to_bow_clears_recoil_and_waits_for_a_new_attack(replay):
    rows = [
        frame(0, "pistol"),
        frame(30, "pistol", attack=True, shooting=True),
        frame(45, attack=True, recent=True),
        frame(60, attack=True),
        frame(70),
        frame(80, attack=True),
    ]
    events = replay(*rows)
    assert [i for i, e in events if e["event"] == "bow_draw"] == [5]
    fx = render([(i, e) for i, e in events if i <= 2], rows).render(10.05)
    assert fx.right == OFF and fx.amplitude_r == 0


def test_nocking_during_confirmed_shot_and_cancel_wins_over_stale_signal(replay):
    rows = [
        frame(0, attack=True),
        frame(300, shooting=True, reload=True),
        frame(320),
        frame(420, attack=True),
        frame(480, cancel=True, shooting=True),
    ]
    events = replay(*rows)
    assert [i for i, e in events if e["event"] == "bow_release"] == [1]
    assert [i for i, e in events if e["event"] == CANCEL] == [4]
    assert "reload" not in kinds(events)


def test_last_arrow_and_fast_weapon_switch_clear_release(replay):
    rows = [frame(0, attack=True, ammo=1), frame(300, ammo=0), frame(350, "shotgun", aim=False)]
    events = replay(*rows)
    assert [i for i, e in events if e["event"] == "bow_release"] == [1]
    assert events[-2][1]["event"] == "reset" and events[-1][1]["weapon"] == "shotgun"
    fx = render(events, rows).render(10.36)
    assert fx.right != OFF and fx.amplitude_r == 0


def test_aim_cancel_inhibits_inventory_only_evidence(replay):
    events = replay(
        frame(0, attack=True),
        frame(60, aim=False, ammo=11),
        frame(120, aim=True, shooting=True, recent=True, ammo=11),
    )
    assert CANCEL in kinds(events) and "bow_release" not in kinds(events)


def test_no_draw_without_aim_or_arrows(replay):
    events = replay(
        frame(0, attack=True, aim=False),
        frame(60, attack=True, ammo=0),
        frame(90, ammo=0),
        frame(100, aim=False),
    )
    assert set(kinds(events)) == {"state"}
    assert all(not e["weapon"] and not e["firing"] for _, e in events)


def test_gun_edges_ammo_reload_damage_and_same_class_switch(replay):
    rows = [
        frame(0, "rifle", aim=False),
        frame(20, "rifle"),
        frame(100, "rifle", attack=True, shooting=True),
        frame(115, "rifle", attack=True, shooting=True, ammo=11, recent=True),
        frame(200, "rifle", attack=True, shooting=True, ammo=10, recent=True),
        frame(260, "rifle", ammo=10),
        frame(280, "rifle", reload=True, ammo=10),
        frame(300, "rifle", reload=True, ammo=9, attack=True),
        frame(440, "rifle", ammo=9, hp=90),
        frame(480, "rifle", ammo=9, hp=92),
        frame(500, "rifle", ammo=8, hp=92, wid=77, attack=True),
    ]
    events = replay(*rows)
    assert [(i, e["event"]) for i, e in events if e["event"] != "state"] == [
        (2, "fire"),
        (4, "fire"),
        (6, "reload"),
        (8, "damage"),
        (10, "reset"),
    ]
    states = {i: e for i, e in events if e["event"] == "state"}
    assert states[0]["aim"] == 0 and states[1]["aim"] == 1
    assert states[2]["firing"] and not states[5]["firing"]
    assert states[10]["weapon"] == "rifle"


def test_invalid_player_pause_resume_or_clock_jump_resets(replay):
    rows = [
        frame(0, attack=True),
        frame(30, ped=0),
        frame(50, ped=0),
        frame(120, hp=70),
        frame(150, hp=50, ped=2),
        frame(750, hp=20, ped=2),
        frame(760, hp=10, ped=2, clock=3),
    ]
    events = replay(*rows)
    assert [i for i, e in events if e["event"] == "reset"] == [1, 4, 5, 6]
    assert "damage" not in kinds(events) and "bow_release" not in kinds(events)
    assert render(events[:2], rows).render(10.04) is None


def test_gun_trigger_is_not_a_shot_and_recent_covers_missed_frames(replay):
    rows = [
        frame(0, "revolver"),
        frame(15, "revolver", attack=True),
        frame(50, "revolver", attack=True, ammo_type=8, ammo=11),
        frame(70, "revolver", ammo_type=8, ammo=11),
        frame(100, "revolver", ammo_type=8, ammo=11, recent=True, hp=80, reload=True),
        frame(120, "revolver", ammo_type=8, ammo=11, recent=True, hp=80, reload=True),
    ]
    events = replay(*rows)
    assert [(i, e["event"]) for i, e in events if e["event"] != "state"] == [
        (4, "damage"),
        (4, "reload"),
        (4, "fire"),
    ]
    assert render(events, rows).render(10.13).amplitude_r > 0


def test_idle_refresh_and_unsigned_game_timer_rollover(replay):
    events = replay(*(frame(t, "pistol") for t in range(0, 2001, 10)))
    assert [i for i, _ in events] == list(range(0, 201, 25))
    assert set(kinds(events)) == {"state"}
    wrap = replay(frame(0, attack=True, clock=2**32 - 200), frame(425, attack=True, clock=225))
    assert kinds(wrap) == ["bow_draw", "bow_draw"]
    assert wrap[-1][1]["draw"] == 0.5


def test_udp_bytes_and_real_receiver_without_production_port(replay):
    assert PORTS["events"] == 26761
    rows = [
        frame(0, attack=True),
        frame(100, attack=True, cancel=True),
        frame(120),
        frame(150, attack=True),
        frame(300, shooting=True, ammo=11),
        frame(350, "pistol"),
        frame(400, "pistol", shooting=True),
        frame(450, "pistol", reload=True),
        frame(470, "pistol", hp=60),
        frame(490, ped=0),
    ]
    engine = SimpleNamespace(enabled=True, mode="studio", lock=Lock(), semantic=SemanticEffects())
    receiver = Receivers(engine)
    source = receiver.sources["events"]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        sock.settimeout(2)
        events = replay(*rows, sock=sock, receiver=receiver)
    assert {"state", "bow_draw", CANCEL, "bow_release", "fire", "reload", "damage", "reset"} <= set(
        kinds(events)
    )
    assert source["packets"] == len(events) and source["rejected"] == 0
    assert engine.semantic.game is None
