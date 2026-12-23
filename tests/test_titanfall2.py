"""Offline campaign tests on real files. No game, profile, log or controller required."""

import json
import os
import re
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from dsany import titanfall2 as tf

_MOD = Path(__file__).resolve().parents[1] / "adapters/titanfall2/DS4AnyGame.Campaign"
_EPOCH = 1_700_000_000
_RESET = {"game": "titanfall2", "event": "reset"}


def _sample(
    seq, *, sent=0.10, born=_EPOCH - 10, origin=0.0, clock=None, tick=None, segment=1,
    level="sp_training", mode="SP", role="pilot", hp=100, maximum=100, cloak=0, melee=0,
    weapon="mp_weapon_car", equipment=0, aim=0, reload=0, actions=0, kind="-", action_at=0.0,
    hits=0, loss=0, hit_at=0.0, version=2, wall_run=0, soul=0, shield=0, shield_max=0, doomed=0,
):
    second = int(sent)
    clock = 10 + sent if clock is None else clock
    tick = clock if tick is None else tick
    header = (
        f"DS4AG_TF2/{version} {mode} {level} {born} {origin:.3f} {seq} {segment} "
        f"{_EPOCH + second} {sent - second:.3f} {clock:.3f} {tick:.3f} "
    )
    data = "reset" if role == "reset" else (
        f"{role} {hp} {maximum} {cloak} {melee} {weapon} {equipment} {aim} {reload} "
        f"{actions} {kind} {action_at:.3f} {hits} {loss} {hit_at:.3f}"
    )
    if version == 3 and role != "reset":
        data += f" {wall_run} {soul} {shield} {shield_max} {doomed}"
    return (header + data + f" END {seq}").encode("ascii")


def _kinds(events):
    assert all(e["game"] == "titanfall2" for e in events)
    return [e["event"] for e in events]


class _Files:
    def __init__(self, root):
        self.root = root
        self.folder = root / "R2Northstar/save_data/DS4AnyGame.Campaign"
        self.folder.mkdir(parents=True)
        self.slots = tuple(self.folder / f"ds4ag_tf2_{i}.txt" for i in range(2))
        self.reader = tf.Reader()
        self.reader.configure(root)
        self.wall = _EPOCH

    def write(self, seq, sent, *, modified=None, raw=None, slot=None, **fields):
        path = self.slots[seq % 2 if slot is None else slot]
        path.write_bytes(raw if raw is not None else _sample(seq, sent=sent, **fields))
        when = _EPOCH + (sent if modified is None else modified)
        os.utime(path, (when, when))

    def poll(self, elapsed):
        self.wall = _EPOCH + elapsed
        return self.reader.poll(100.0 + elapsed)

    def send(self, seq, sent, **fields):
        self.write(seq, sent, **fields)
        return self.poll(sent)


@pytest.fixture
def feed(tmp_path, monkeypatch):
    files = _Files(tmp_path)
    monkeypatch.setattr(tf, "time", SimpleNamespace(time=lambda: files.wall))
    return files


def test_mod_contract_and_sensors():
    manifest = json.loads((_MOD / "mod.json").read_text(encoding="utf-8"))
    (script,) = manifest["Scripts"]
    assert script["RunOn"] == "SERVER && SP && !MP"
    source = (_MOD / "mod/scripts/vscripts" / script["Path"]).read_text(encoding="utf-8")
    assert "global function " + script["ServerCallback"]["After"] in source
    assert set(re.findall(r'"(sp_[a-z0-9_]+)"', source)) == tf._MAPS
    assert len(tf._MAPS) == 13 and "sp_coop" not in tf._MAPS
    assert source.count("!IsSingleplayer() || IsMultiplayer()") >= 2
    assert "players.len() != 1" in source and "WaitFrame()" in source
    assert re.findall(r'NSSaveFile\( "([^"]+)", payload \)', source) == list(tf._SLOTS)
    assert source.count("NSSaveFile") == 2
    assert "payload.len() > 512" in source and "sequence % 2 == 0" in source
    assert "DS4AG_TF2/3 SP " in source and 'format( " END %i", sequence )' in source
    for bad in (
        "OnWeaponAttack", "IsInputCommandHeld", "IsWeaponAdsButtonPressed", "print(", "NSDelete",
    ):
        assert bad not in source
    for method in (
        "GetShotCount", "GetWeaponPrimaryClipCount", "GetAmmoPerShot", "IsReloading",
        "GetActiveWeapon", "IsWeaponInAds", "IsTitan", "IsCloaked", "PlayerMelee_IsAttackActive",
        "GetHealth", "GetMaxHealth", "GetCinematicEventFlags", "GetWeaponOwner", "GetEncodedEHandle",
        "IsWallRunning", "GetTitanSoul", "GetTitan", "IsDoomed", "GetShieldHealth", "GetShieldHealthMax",
    ):
        assert f".{method}()" in source
    for check in (
        "delta = f.shots - old.shots", "delta > 0", "old.clip - f.clip == delta * f.cost",
        "f.cost > 0", "f.cost == old.cost", "f.gun", "f.reloading && !old.reloading",
        "f.melee && !old.melee", "f.hp < old.hp", "stamp - lastStamp > 0.4",
        "GetUnixTimestamp()", "PlatformTime()", "tick < lastTick", "stamp - anchor",
        "soul.GetTitan() == pilot", "old.chassis != f.chassis", "old.hasSoul != f.hasSoul",
    ):
        assert check in source
    assert source.index("DS4AG_TF2_Compare( old, f") < source.index("stamp - lastWrite < interval")


def test_producer_format_round_trip():
    source = next(_MOD.rglob("*.nut")).read_text(encoding="utf-8")
    body, gear, edges, extra, session, timing, tail = re.findall(r'format\( "([^"]+)"', source)
    prefix = re.search(r'string header = "([^"]+)"', source)[1]
    header = prefix + "sp_training" + session % (_EPOCH - 10, 0, 1, 1)
    header += timing % (_EPOCH, 0.1, 10.1, 10.1)
    payload = "pilot" + body % (100, 100, 0, 0) + "mp_weapon_car" + gear % (0, 0, 0, 1)
    payload += "fire" + edges % (10.09, 0, 0, 0)
    data = (header + payload + extra % (1, 0, 0, 0, 0) + tail % 1).encode("ascii")
    assert data == _sample(1, actions=1, kind="fire", action_at=10.09, version=3, wall_run=1)
    assert tf._decode(data, 1).kind == "fire"
    assert (header + "reset" + tail % 1).encode("ascii") == _sample(1, role="reset", version=3)
    titan = payload.replace("pilot", "titan") + extra % (0, 1, 23, 1200, 0)
    assert tf._decode((header + titan + tail % 1).encode("ascii"), 1).shield == 23


def test_checked_pilot_actions_are_edges_and_v2_remains_supported(feed):
    legacy = feed.send(1, 0.10)
    assert "wall_running" not in legacy[0]
    # A missing v2 wall-running value must never mean the player was on the ground.
    assert _kinds(feed.send(2, 0.15, version=3, wall_run=1)) == ["state"]
    feed.send(3, 0.21, version=3)
    events = feed.send(4, 0.27, version=3, wall_run=1, cloak=1)
    assert _kinds(events) == ["state", "wall_run", "cloak"]
    assert events[0]["wall_running"] and events[0]["cloaked"]
    assert _kinds(feed.send(5, 0.33, version=3, wall_run=1, cloak=1)) == ["state"]
    assert _kinds(feed.send(6, 0.39, version=3)) == ["state"]
    assert feed.send(7, 0.46, version=3, role="reset") == [_RESET]


def test_titan_shield_is_distinct_from_hp_depletion_and_doomed(feed):
    t = dict(version=3, role="titan", soul=1, shield_max=2000, hp=4000, maximum=4000)
    assert _kinds(feed.send(1, 0.10, **t, shield=1900)) == ["state"]
    events = feed.send(2, 0.16, **t, shield=1800)
    assert _kinds(events) == ["state", "shield_loss"]
    assert events[1]["intensity"] == pytest.approx(0.05)
    assert (events[0]["shield"], events[0]["shield_max"]) == (1800, 2000)
    # Regeneration never plays a hit.
    assert _kinds(feed.send(3, 0.22, **t, shield=1900)) == ["state"]
    events = feed.send(4, 0.28, **t, shield=0)
    assert _kinds(events) == ["state", "shield_empty"] and not events[0]["doomed"]
    events = feed.send(5, 0.34, **t, shield=0, doomed=1)
    assert _kinds(events) == ["state", "doomed"] and events[0]["doomed"]
    assert _kinds(feed.send(6, 0.40, **t, doomed=1)) == ["state"]


@pytest.mark.parametrize("seq,dt,fields", [
    (3, 0.06, {}), (2, 0.30, {}), (2, 0.06, dict(tick=10.1)),
    (2, 0.06, dict(segment=2)), (2, 0.06, dict(soul=0, shield_max=0, doomed=0)),
])
def test_hardware_state_gaps_do_not_imply_titan_damage(feed, seq, dt, fields):
    t = dict(version=3, role="titan", soul=1, shield_max=2000)
    feed.send(1, 0.10, **t, shield=2000)
    events = feed.send(seq, 0.1 + dt, **(t | dict(shield=0, doomed=1) | fields))
    assert _kinds(events) in (["state"], ["reset", "state"])


def test_shield_max_and_first_observation(feed):
    t = dict(version=3, role="titan", soul=1)
    feed.send(1, 0.10, role="titan")
    assert _kinds(feed.send(2, 0.16, **t, shield_max=500, shield=400, doomed=1)) == ["state"]
    assert _kinds(feed.send(3, 0.22, **t, shield_max=300, shield=0)) == ["state"]


def test_real_clock_two_slots_and_expiry(tmp_path):
    files = _Files(tmp_path)
    start = time.time()
    for seq in range(1, 5):
        sent = time.time()
        raw = _sample(
            seq, born=int(start), sent=sent - _EPOCH, clock=10 + sent - start,
            actions=int(seq > 1), kind="fire" if seq > 1 else "-", action_at=10.01 if seq > 1 else 0,
        )
        files.slots[seq % 2].write_bytes(raw)
        kinds = _kinds(files.reader.poll(time.monotonic()))
        assert kinds == (["state", "fire"] if seq == 2 else ["state"])
        time.sleep(0.055)
    assert len(list(files.folder.iterdir())) == 2
    time.sleep(0.41)
    assert files.reader.poll(time.monotonic()) == [_RESET]
    assert files.reader.poll(time.monotonic()) == []


def test_stock_old_logs_and_wrong_mod_have_no_effect(tmp_path):
    reader = tf.Reader()
    reader.configure(tmp_path)
    assert reader.poll(0) == []
    assert not list(tmp_path.iterdir())
    for location in ("logs/nslog2026-01-01 00-00-00.txt", "save_data/other/ds4ag_tf2_1.txt"):
        path = tmp_path / "R2Northstar" / location
        path.parent.mkdir(parents=True)
        path.write_bytes(_sample(1, born=int(time.time()), sent=time.time() - _EPOCH))
    assert reader.poll(1) == []


def test_baseline_no_replay_on_attach_or_reconfigure(feed):
    feed.write(1, 0.1, actions=1, kind="fire", action_at=10.08, aim=1, cloak=1)
    (state,) = feed.poll(0.1)
    assert state == {
        "game": "titanfall2", "event": "state", "weapon": "mp_weapon_car", "role": "pilot",
        "aim": 1, "health": 100, "max_health": 100, "cloaked": True,
        "reloading": False, "melee_active": False,
    }
    feed.reader.configure(str(feed.root))
    assert feed.poll(0.2) == []
    feed.reader.configure(None)
    assert feed.poll(0.21) == [_RESET]
    assert feed.poll(0.22) == []
    feed.reader.configure(feed.root)
    assert _kinds(feed.poll(0.23)) == ["state"]


def test_late_write_lost_frames_duplicate_and_counter_jump(feed):
    assert _kinds(feed.send(1, 0.1)) == ["state"]
    feed.write(4, 0.23, actions=3, kind="fire", action_at=10.20)
    feed.write(3, 0.18, modified=0.25, actions=2, kind="fire", action_at=10.17)
    assert _kinds(feed.poll(0.26)) == ["state", "fire"]
    feed.write(2, 0.14, modified=0.27, actions=1, kind="fire", action_at=10.13)
    assert feed.poll(0.27) == []
    assert _kinds(feed.send(5, 0.3, actions=3, kind="fire", action_at=10.20)) == ["state"]
    assert feed.poll(0.32) == []
    assert _kinds(feed.send(6, 0.35, actions=4, kind="reload", action_at=10.34)) == ["state", "reload"]


def test_rapid_edges_and_independent_damage(feed):
    feed.send(1, 0.10)
    events = feed.send(
        2, 0.18, actions=1, kind="reload", action_at=10.11, reload=0,
        hits=1, hp=100, loss=15, hit_at=10.14,
    )
    assert _kinds(events) == ["state", "reload", "damage"]
    assert events[-1]["intensity"] == pytest.approx(0.15)
    events = feed.send(
        3, 0.24, actions=1, kind="melee", action_at=10.21, equipment=1,
        weapon="-", hits=1, loss=15, hit_at=10.14,
    )
    assert _kinds(events) == ["reset", "state", "melee"]
    assert events[1]["weapon"] == "unarmed"
    assert _kinds(feed.send(4, 0.30, equipment=2, hits=1, loss=15, hit_at=10.14)) == ["reset", "state"]


def test_flags_and_falling_hp_alone_never_create_pulses(feed):
    feed.send(1, 0.1)
    assert _kinds(feed.send(2, 0.2, hp=80, reload=1, melee=1, aim=1)) == ["state"]


def test_titan_and_equipment_switches_are_boundaries(feed):
    feed.send(1, 0.1)
    events = feed.send(2, 0.17, segment=2, role="titan", hp=3200, maximum=4000)
    assert _kinds(events) == ["reset", "state"]
    assert events[1]["role"] == "titan" and events[1]["health"] == 3200
    assert events[1]["role_changed"] is True
    events = feed.send(
        3, 0.25, segment=2, role="titan", hp=3000, maximum=4000, hits=1, loss=200,
        hit_at=10.21, actions=1, kind="fire", action_at=10.23,
    )
    assert _kinds(events) == ["state", "fire", "damage"]
    assert events[-1]["intensity"] == pytest.approx(0.05)
    assert _kinds(feed.send(4, 0.3, segment=3)) == ["reset", "state"]
    feed.write(5, 0.34, segment=3, actions=1, kind="fire", action_at=10.32)
    assert _kinds(feed.send(6, 0.4, segment=3, equipment=1)) == ["reset", "state"]


@pytest.mark.parametrize(
    "sequence,gap,changes",
    [
        (2, 0.17, dict(segment=3)),
        (3, 0.17, dict(segment=2)),
        (2, 0.37, dict(segment=2)),
        (2, 0.17, dict(level="sp_crashsite", born=_EPOCH, origin=0.05)),
    ],
)
def test_role_requires_adjacent_fresh_samples_from_one_campaign(feed, sequence, gap, changes):
    feed.send(1, 0.1)
    events = feed.send(sequence, gap, role="titan", **changes)
    assert _kinds(events) == ["reset", "state"]
    assert not events[1].get("role_changed")


def test_reset_out_of_order_and_missed_reset(feed):
    feed.send(1, 0.1)
    feed.write(3, 0.2, segment=2, role="reset")
    feed.write(2, 0.16, modified=0.23, actions=1, kind="fire", action_at=10.14)
    assert feed.poll(0.23) == [_RESET]
    assert feed.poll(0.25) == []
    assert _kinds(feed.send(4, 0.3, segment=3, actions=1, kind="fire", action_at=10.26)) == ["state"]
    assert _kinds(feed.send(7, 0.4, segment=5, actions=1, kind="fire", action_at=10.38)) == [
        "reset", "state",
    ]


@pytest.mark.parametrize("level", ["sp_crashsite", "sp_training"])
def test_vm_restart_allows_lower_platform_clock_and_rejects_retired_session(feed, level):
    feed.send(99, 0.1, clock=400)
    new = dict(born=_EPOCH, origin=0.01, level=level)
    assert _kinds(feed.send(1, 0.2, clock=0.2, **new)) == ["reset", "state"]
    feed.write(100, 0.17, modified=0.23, clock=400.07, actions=1, kind="fire", action_at=400.06)
    assert feed.poll(0.24) == []
    events = feed.send(2, 0.30, clock=0.30, actions=1, kind="fire", action_at=0.26, **new)
    assert _kinds(events) == ["state", "fire"]


def test_same_second_different_vms_wait_for_unambiguous_slots(feed):
    feed.send(8, 0.1, born=_EPOCH, origin=10.0)
    new = dict(born=_EPOCH, origin=0.05, level="sp_crashsite")
    assert feed.send(1, 0.2, clock=0.2, **new) == [_RESET]
    assert _kinds(feed.send(2, 0.3, clock=0.3, **new)) == ["state"]
    feed.write(9, 0.15, modified=0.31, born=_EPOCH, origin=10.0)
    assert feed.poll(0.32) == []


def test_delayed_snapshot_expiry_and_monotonic_pause(feed):
    feed.write(1, 0.1, modified=0.35)
    assert _kinds(feed.poll(0.36)) == ["state"]
    assert feed.poll(0.51) == [_RESET]
    feed.write(2, 0.17, modified=0.65, actions=1, kind="fire", action_at=10.16)
    assert feed.poll(0.65) == []
    feed.write(3, 0.70, modified=0.10)
    assert feed.poll(0.70) == []
    assert _kinds(feed.send(4, 0.72, actions=2, kind="fire", action_at=10.70)) == ["state"]
    assert feed.reader.poll(101.13) == [_RESET]
    assert feed.reader.poll(101.20) == []


def test_delayed_edge_does_not_survive_in_fresh_snapshot(feed):
    feed.send(1, 0.1)
    events = feed.send(
        3, 0.39, actions=1, kind="fire", action_at=10.12, hits=1, loss=25, hit_at=10.13,
    )
    assert _kinds(events) == ["state"]
    assert _kinds(feed.send(4, 0.45, actions=2, kind="fire", action_at=10.42,
                            hits=1, loss=25, hit_at=10.13)) == ["state", "fire"]


def test_partial_then_complete_and_folder_loss(feed):
    feed.send(1, 0.10)
    raw = _sample(2, sent=0.2, actions=1, kind="fire", action_at=10.19)
    feed.write(2, 0.2, raw=raw[:-3])
    assert feed.poll(0.2) == []
    feed.write(2, 0.21, raw=raw)
    assert _kinds(feed.poll(0.21)) == ["state", "fire"]
    for path in feed.slots:
        path.unlink()
    feed.folder.rmdir()
    assert feed.poll(0.22) == [_RESET]
    assert feed.poll(0.5) == []


def test_both_slots_lost_and_polling_duplicates_do_not_extend_state(feed):
    feed.send(1, 0.1)
    events = feed.send(2, 0.16, actions=1, kind="fire", action_at=10.14)
    assert _kinds(events) == ["state", "fire"]
    for i in range(1, 101):
        assert feed.poll(0.16 + i / 1000) == []
    for path in feed.slots:
        path.unlink()
    assert feed.poll(0.28) == [_RESET]
    assert feed.poll(0.29) == []
    assert _kinds(feed.send(3, 0.31, actions=2, kind="fire", action_at=10.29)) == ["state"]


def test_pause_or_checkpoint_starts_new_session_with_same_map_and_lower_tick(feed):
    feed.send(60, 0.1, tick=60.0)
    feed.write(1, 0.2, born=_EPOCH, origin=10.19, tick=0.1)
    assert _kinds(feed.poll(0.2)) == ["reset", "state"]
    feed.write(62, 0.18, tick=60.08, modified=0.23, actions=1, kind="fire", action_at=10.17)
    assert feed.poll(0.24) == []
    assert _kinds(feed.send(2, 0.3, born=_EPOCH, origin=10.19, tick=0.2,
                            actions=1, kind="fire", action_at=10.27)) == ["state", "fire"]


def test_no_replay_from_late_close_at_unix_second_boundary(feed):
    feed.send(1, 0.94)
    feed.write(2, 1.03, actions=1, kind="fire", action_at=11.01)
    feed.write(3, 1.09, actions=2, kind="reload", action_at=11.06)
    assert _kinds(feed.poll(1.1)) == ["state", "reload"]
    feed.write(1, 0.94, modified=1.13)
    assert feed.poll(1.13) == []
    assert feed.poll(1.51) == [_RESET]


@pytest.mark.parametrize("bad", [
    _sample(1, mode="MP"), _sample(1, level="mp_lobby"), _sample(1, level="sp_coop"),
    _sample(1, level="sp_unknown"), _sample(1, aim=2), _sample(1, hp=0), _sample(1, hp=101),
    _sample(1, weapon="bad/name"), _sample(1, role="npc"), _sample(1, clock=float("nan")),
    _sample(1, born=_EPOCH + 1), _sample(1, origin=20), _sample(1, segment=0), _sample(1, hits=1),
    _sample(1, kind="fire"), _sample(1, actions=1), _sample(1, actions=1, kind="fire", action_at=11),
    _sample(1, weapon="-", actions=1, kind="fire", action_at=10.08),
    _sample(1, hits=1, loss=150, hit_at=10.08), _sample(1, sent=0.8), _sample(2),
    _sample(1)[:-1] + b"2", b"", b"x" * 513, b"\xff", b"echo " + _sample(1),
    _sample(1).replace(b"/2 ", b"/1 "), _sample(1) + b"\n" + _sample(1),
    _sample(1, version=3, wall_run=2), _sample(1, version=3, soul=1),
    _sample(1, version=3, role="titan", wall_run=1),
    _sample(1, version=3, role="titan", soul=1, shield=20, shield_max=10),
    _sample(1, version=3, role="titan", shield_max=100),
    _sample(1, version=3, role="titan", doomed=1),
    _sample(1, version=3, role="titan", soul=1, doomed=2),
    _sample(1, version=3).replace(b"/3 ", b"/2 "), _sample(1).replace(b"/2 ", b"/3 "),
])
def test_fail_closed(feed, bad):
    feed.write(1, 0.1, raw=bad)
    assert feed.poll(0.1) == []
