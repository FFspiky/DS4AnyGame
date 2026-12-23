import json

import pytest

from dsany.cyberpunk import CyberpunkSource, validate
from dsany.protocol import OFF


def snapshot(**kwargs):
    return {
        "schema": 1,
        "session": "test",
        "seq": 1,
        "active": True,
        "shots": 20,
        "weapon": "gamedataItemType.Wea_Handgun",
        "ammo": 12,
        **kwargs,
    }


def test_no_replay_on_connect_and_shots_from_counter(tmp_path):
    c = CyberpunkSource(tmp_path)
    c.accept(snapshot(), 10)
    assert c.render(10, {}).amplitude_r == 0
    c.accept(snapshot(seq=2, shots=21, ammo=11), 10.02)
    assert "开火" in c.render(10.03, {}).label
    assert c.render(10.2, {}).amplitude_r == 0
    assert c.render(10.7, {}) is None


def test_menu_and_reload_release_trigger(tmp_path):
    c = CyberpunkSource(tmp_path)
    c.accept(snapshot(reloading=True), 20)
    assert c.render(20, {}).right == OFF
    c.accept(snapshot(seq=2, active=False), 20.1)
    assert c.render(20.1, {}).left == c.render(20.1, {}).right == OFF


def test_vehicle_shift_and_slip(tmp_path):
    c = CyberpunkSource(tmp_path)
    v = {"driver": True, "speed": 20, "rpm": 4000, "max_rpm": 8000, "gear": 2, "slip": 0.4}
    c.accept(snapshot(vehicle=v), 30)
    assert "抓地变化" in c.render(30, {"r2": 180}).label
    c.accept(snapshot(seq=2, vehicle={**v, "gear": 3}), 30.1)
    assert "换挡" in c.render(30.1, {}).label
    assert "换挡" not in c.render(30.3, {}).label


def test_invalid_snapshot_rejected():
    for s in [
        snapshot(ammo=float("nan")),
        snapshot(vehicle={"rpm": float("inf")}),
        snapshot(active="yes"),
        snapshot(seq="1"),
    ]:
        with pytest.raises(ValueError):
            validate(json.dumps(s).encode())


def test_duplicate_snapshot_does_not_extend_freshness(tmp_path):
    c = CyberpunkSource(tmp_path)
    c.accept(snapshot(), 10)
    c.accept(snapshot(), 100)
    assert c.render(100, {}) is None
