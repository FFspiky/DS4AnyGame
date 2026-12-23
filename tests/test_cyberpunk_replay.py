"""Offline inputs only. These replays do not start a game or open a HID device."""

import json
import os
import time

import pytest

from dsany.cyberpunk import MOD_RELATIVE, CyberpunkSource, validate
from dsany.protocol import OFF, bow, feedback, vibration, weapon


@pytest.fixture
def source(tmp_path):
    (tmp_path / "games.json").write_text(json.dumps({"cyberpunk2077": str(tmp_path)}))
    return CyberpunkSource(tmp_path)


def frame(seq, **changes):
    s = dict(
        schema=1,
        revision=5,
        session="test",
        seq=seq,
        segment=1,
        sample_ms=seq * 20,
        active=True,
        player_id="V",
        weapon="gamedataItemType : Wea_Handgun (82)",
        weapon_id="42ULL",
        weapon_state=5,
        melee_state=0,
        upper_body=0,
        shots=0,
        ammo=12,
        capacity=12,
        aiming=False,
        reloading=False,
        health=250,
    )
    s.update(changes)
    return validate(json.dumps(s).encode())


def quiet(effect):
    assert effect.amplitude_l == effect.amplitude_r == 0


def test_legacy_rifle_empty_and_reload(source):
    # Synthetic legacy frames with an empty magazine followed by a full reload.
    old = dict(
        schema=1,
        session="test-legacy",
        active=True,
        shots=0,
        charge=0,
        reloading=False,
        aiming=False,
        weapon_state=0,
        weapon="gamedataItemType : Wea_Rifle (93)",
        capacity=24,
    )
    for seq, ammo, now, right in [(1, 0, 10, feedback(7, 1)), (29, 24, 10.57, weapon(3, 6, 3))]:
        source.accept(validate(json.dumps(dict(old, seq=seq, ammo=ammo))), now)
        fx = source.render(now, {})
        assert fx.right == right and fx.left == OFF
        quiet(fx)


def test_pistol_aim_shoot_hold_reload_and_safety(source):
    source.accept(frame(1, aiming=True, upper_body=6), 1)
    fx = source.render(1, {})
    assert fx.left == feedback(1, 2) and fx.right == weapon(3, 6, 2)
    # A dropped poll still conveys the shot count. Holding Shoot is not a second shot.
    source.accept(frame(3, weapon_state=8, ammo=11, shots=1), 1.04)
    fx = source.render(1.04, {})
    assert fx.right == vibration(2, 2, 25)
    assert (fx.amplitude_r, fx.amplitude_l) == pytest.approx((0.32, 0.096))
    source.accept(frame(4, weapon_state=8, ammo=11, shots=1), 1.06)
    quiet(source.render(1.16, {}))
    source.accept(frame(5, weapon_state=2, ammo=11, shots=1), 1.18)
    fx = source.render(1.18, {})
    assert fx.right == OFF and fx.amplitude_r == 0.14
    source.accept(frame(6, ammo=12, shots=1), 1.37)
    assert "装填完成" in source.render(1.37, {}).label
    for seq, state in [(7, 6), (8, 7)]:
        source.accept(frame(seq, weapon_state=state, shots=seq), 1.37 + seq / 100)
        fx = source.render(1.37 + seq / 100, {})
        assert fx.right == OFF and "开火" not in fx.label
        quiet(fx)


def test_quick_melee_is_a_single_gun_bash(source):
    source.accept(frame(1), 1)
    source.accept(frame(2, weapon_state=3), 1.02)
    fx = source.render(1.02, {})
    assert fx.right == OFF and "近战" in fx.label and fx.amplitude_r > 0
    source.accept(frame(3, weapon_state=3), 1.11)
    quiet(source.render(1.15, {}))


def test_overlapping_burst_has_quiet_gaps_but_isolated_shot_keeps_original_shape(source):
    source.accept(frame(1), 1)
    source.accept(frame(2, shots=1), 1.02)
    assert source.render(1.12, {}).amplitude_r == 0.32
    for i in range(2, 11):
        now = 1.20 + (i - 2) * 0.06
        source.accept(frame(i + 1, shots=i, weapon_state=8), now)
        assert source.render(now, {}).amplitude_r == 0.32
        if i > 2:
            assert 0 < source.render(now + 0.02, {}).amplitude_r < 0.32
            quiet(source.render(now + 0.055, {}))
    assert source.render(now + 0.12, {}).right == weapon(3, 6, 2)


def test_charge_uses_fraction_without_body_buzz(source):
    for seq, charge in enumerate((0, 0.5, 1), 1):
        source.accept(frame(seq, charge=charge, weapon_state=1), 5 + 0.02 * seq)
        fx = source.render(5 + 0.02 * seq, {})
        assert fx.right == (bow(1, 7, 1 + round(charge * 4), 2) if charge else weapon(3, 6, 2))
        quiet(fx)


@pytest.mark.parametrize("state", [5, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21])
def test_melee_edges_are_short(source, state):
    def melee(seq, value):
        return frame(seq, weapon="Wea_Katana", melee_state=value)

    source.accept(melee(1, 6), 1)
    assert source.render(1, {}).right == bow(1, 7, 2, 2)
    source.accept(melee(2, 7), 1.03)
    assert source.render(1.03, {}).right == bow(1, 7, 4, 2)
    source.accept(melee(3, 8), 1.05)
    assert source.render(1.05, {}).left == feedback(2, 3)
    source.accept(melee(4, state), 1.07)
    fx = source.render(1.07, {})
    assert fx.amplitude_r == pytest.approx(0.38 if state in (12, 13) else 0.23)
    assert (fx.amplitude_l > fx.amplitude_r) == (state in (5, 10))
    source.accept(melee(5, state), 1.17)
    quiet(source.render(1.20, {}))


def test_damage_missing_health_healing_and_overlapping_shot(source):
    source.accept(frame(1), 1)
    source.accept(frame(2, health=249.5), 1.02)
    quiet(source.render(1.02, {}))
    source.accept(frame(3, health=250), 1.04)
    quiet(source.render(1.04, {}))
    source.accept(frame(4, shots=1, health=230), 1.06)
    fx = source.render(1.06, {})
    assert "受击" in fx.label and "开火" in fx.label
    assert fx.amplitude_l == pytest.approx(0.4) and fx.amplitude_r == 0.32
    assert 0 < source.render(1.14, {}).amplitude_l < fx.amplitude_l
    quiet(source.render(1.23, {}))
    missing = frame(5, shots=1, degraded="health,ammo,melee_state")
    for key in ("health", "ammo", "shots", "melee_state"):
        missing.pop(key)
    source.accept(missing, 1.24)
    source.accept(frame(6, health=10, shots=33, melee_state=11), 1.26)
    quiet(source.render(1.26, {}))


@pytest.mark.parametrize(
    "change",
    [
        {"session": "new"},
        {"segment": 2},
        {"player_id": "replacement"},
        {"sample_ms": 600},
        {"sample_ms": 10},
    ],
)
def test_new_baseline_even_if_inactive_packet_was_missed(source, change):
    source.accept(frame(1), 1)
    source.accept(frame(2, shots=9, ammo=3, health=10, **change), 1.02)
    quiet(source.render(1.02, {}))


def test_out_of_order_and_shutdown_cannot_resurrect_old_pulses(source):
    source.accept(frame(2), 1)
    source.accept(frame(1, active=False), 1.03)
    assert source.last_at == 1 and source.data["active"]
    source.accept(frame(3, active=False), 1.05)
    source.accept(frame(2, shots=8), 1.07)
    assert not source.data["active"]
    source.accept(frame(4, shots=8), 1.09)
    quiet(source.render(1.09, {}))
    source.accept(frame(5, active=False, status="shutdown"), 1.11)
    assert source.render(1.11, {}) is None
    source.accept(frame(4, shots=99), 2)
    assert not source.fresh(2)
    assert source.info["packets"] == 4


def test_reset_freeze_and_resume(source):
    source.accept(frame(1), 1)
    source.accept(frame(2, shots=1, health=180), 1.02)
    source.reset_pulses()
    quiet(source.render(1.02, {}))
    source.accept(frame(3, shots=2, health=160), 1.05)
    quiet(source.render(1.05, {}))
    fx = source.render(1.39, {})
    assert fx.right == fx.left == OFF
    assert source.render(1.7, {}) is None
    source.accept(frame(4, shots=50, health=20), 1.72)
    quiet(source.render(1.72, {}))
    source.accept(frame(5, shots=51, health=20), 1.74)
    assert "开火" in source.render(1.74, {}).label


def test_exchange_and_change_of_driver(source):
    source.accept(frame(1), 1)
    source.accept(frame(2, weapon_id="43ULL", shots=21), 1.02)
    quiet(source.render(1.02, {}))
    vehicle = {"driver": True, "speed": 20, "gear": 3}
    source.accept(frame(3, vehicle=vehicle, shots=22), 1.04)
    assert "驾驶" in source.render(1.04, {}).label
    source.accept(frame(4, vehicle={**vehicle, "driver": False}, shots=28), 1.06)
    fx = source.render(1.06, {})
    assert "驾驶" not in fx.label
    quiet(fx)


def test_read_retries_partial_writes_and_rechecks_equal_stamps(source, tmp_path, monkeypatch):
    target = tmp_path / MOD_RELATIVE / "telemetry.json"
    target.parent.mkdir(parents=True)
    clock = [5.0]
    monkeypatch.setattr("dsany.cyberpunk.time.monotonic", lambda: clock[0])
    assert source.read() is None
    data = json.dumps(frame(1)).encode()
    target.write_bytes(data[:-1])
    assert source.read() is None and source.last_read is None
    target.write_bytes(data)
    source.poll()
    assert source.last_key == ("test", 1)
    assert source.status()["revision"] == 5
    assert source.read() is None
    stamp = target.stat().st_mtime_ns
    target.write_bytes(json.dumps(frame(2)).encode())
    os.utime(target, ns=(stamp, stamp))
    clock[0] += 0.12
    source.poll()
    assert source.last_key == ("test", 2)
    clock[0] += 0.2
    source.poll()
    assert source.info["packets"] == 2 and source.status()["age"] == 0.2
    for delta in (-5, 5):
        timestamp = time.time() + delta
        os.utime(target, (timestamp, timestamp))
        assert source.read() is None
    target.write_bytes(b" " * 16385)
    assert source.read() is None
    source.configure(tmp_path / "other")
    assert not source.fresh(clock[0])


def test_rewrite_during_open_gets_one_immediate_retry(source, monkeypatch):
    path = source.path
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(frame(1)))
    original = type(path).open
    attempts = []

    def interleave(self, mode="r", *args, **kwargs):
        if self == path and mode == "rb":
            attempts.append(mode)
            if len(attempts) == 1:
                path.write_text(json.dumps(frame(100, health=80)))
        return original(self, mode, *args, **kwargs)

    monkeypatch.setattr(type(path), "open", interleave)
    assert source.read() == frame(100, health=80)
    assert len(attempts) == 2


@pytest.mark.parametrize(
    "bad",
    [
        {"schema": True},
        {"seq": -1},
        {"session": ""},
        {"sample_ms": 3.1},
        {"segment": -1},
        {"revision": False},
        {"health": float("inf")},
        {"melee_state": []},
        {"weapon_id": 123},
        {"degraded": {}},
        {"vehicle": {"right_z": float("nan")}},
        {"vehicle": {"driver": 1}},
        {"vehicle": {"id": {}}},
        {"vehicle": {"vz": 10**900}},
    ],
)
def test_bad_frame(bad):
    with pytest.raises(ValueError):
        validate(json.dumps({**frame(1), **bad}))
