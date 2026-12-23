"""No Steam installation, game process, real identity or hardware is used."""

import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dsany import addons, cs2, server
from dsany.events import SemanticEffects
from dsany.protocol import OFF

KEY = "a" * 48
USER = "1" * 17


def raw(
    clip=12,
    health=100,
    action="active",
    gun="weapon_ak47",
    kind="Rifle",
    player=USER,
    activity="playing",
    stamp=200,
    key=KEY,
):
    return {
        "auth": {"token": key},
        "provider": {"appid": 730, "steamid": USER, "timestamp": stamp},
        "player": {
            "steamid": player,
            "activity": activity,
            "state": {"health": health},
            "weapons": {
                "weapon_2": {
                    "name": gun,
                    "type": kind,
                    "state": action,
                    "ammo_clip": clip,
                    "ammo_clip_max": 30,
                },
                "weapon_0": {
                    "name": "weapon_glock",
                    "state": "holstered",
                    "type": "Pistol",
                    "ammo_clip": 7,
                },
            },
        },
    }


def frame(**kwargs):
    return cs2.parse(json.dumps(raw(**kwargs)).encode(), KEY)


def test_shots_only_from_consecutive_local_frames_and_reload():
    g, e = cs2.GameState(), SemanticEffects()
    g.feed(frame(), e, 2)
    assert e.render(2).right[0] == 0x25 and not e.pulses
    g.feed(frame(clip=10, health=64), e, 2.05)
    assert g.shots == 2 and e.snapshot(2.05)["kind"] == "fire"
    assert set(e.pulses) == {"impact", "action"}
    assert e.render(2.05).right[0] == 0x26
    assert e.render(2.05).amplitude_l > 0 and e.render(2.05).amplitude_r > 0
    g.feed(frame(clip=10, health=64), e, 2.07)
    assert g.shots == 2 and e.pulses["action"][1] == 2.05
    g.feed(frame(clip=10, action="reloading"), e, 2.2)
    assert e.snapshot(2.2)["kind"] == "reload" and e.render(2.2).right == OFF
    g.feed(frame(clip=30), e, 2.5)
    assert e.render(2.5).right[0] == 0x25 and g.shots == 2
    g.feed(frame(clip=0, gun="weapon_glock", kind="Pistol"), e, 2.6)
    assert e.render(2.6).right == OFF and g.shots == 2
    assert not e.active(4.2) and not g.status(4.2)["active"]
    assert USER not in repr(g.__dict__) and KEY not in repr(g.__dict__)


@pytest.mark.parametrize(
    "invalid",
    [
        {"health": 0},
        {"player": "2" * 17},
        {"player": None},
        {"activity": "menu"},
        {"activity": "textinput"},
        {"health": False},
        {"clip": 31},
        {"clip": None},
        {"clip": True},
        {"kind": "Knife"},
        {"action": "holstered"},
        {"gun": "not-a-gun"},
        {"kind": {}},
        {"kind": "Grenade"},
        {"kind": "C4"},
    ],
)
def test_death_menu_switch_spectator_or_invalid_state_never_emit_a_shot(invalid):
    g, e = cs2.GameState(), SemanticEffects()
    g.feed(frame(), e, 2)
    g.feed(frame(clip=11), e, 2.04)
    assert g.shots == 1
    g.feed(frame(**invalid), e, 2.06)
    assert not e.active(2.07) or e.render(2.07).right == OFF
    g.feed(frame(clip=1), e, 2.08)
    assert g.shots == 1
    assert e.snapshot(2.08)["kind"] == "state"


def test_old_packets_and_gaps_are_not_replayed():
    g, e = cs2.GameState(), SemanticEffects()
    g.feed(frame(), e, 2)
    assert g.feed(frame(clip=1, stamp=199), e, 2.1) is False
    g.feed(frame(clip=1), e, 5)
    assert not e.pulses and g.shots == 0


@pytest.mark.parametrize(
    "value",
    [
        b"{}",
        b"[]",
        b"null",
        b"\xff",
        b"[" * 5000,
        b" " * 40000,
        b'{"auth":{},"auth":{}}',
        json.dumps(raw(key="other")).encode(),
        json.dumps(raw(key="🎮")).encode(),
        json.dumps(dict(raw(), provider={"appid": 731, "timestamp": 2})).encode(),
    ],
)
def test_bad_and_wrongly_authenticated_packets(value):
    with pytest.raises(ValueError):
        cs2.parse(value, KEY)


@pytest.mark.parametrize(
    "kind", ["Pistol", "Rifle", "Submachine Gun", "Machine Gun", "Shotgun", "SniperRifle"]
)
def test_weapon_classes(kind):
    g, e = cs2.GameState(), SemanticEffects()
    g.feed(frame(kind=kind), e, 2)
    g.feed(frame(kind=kind, clip=11), e, 2.06)
    assert e.snapshot(2.065)["kind"] == "fire"
    assert g.status(2.065)["shots"] == 1


@pytest.fixture
def game(tmp_path, monkeypatch):
    monkeypatch.setattr(addons, "_fixed_drives", lambda: (Path(tmp_path.anchor),))
    monkeypatch.setattr(addons, "running", lambda path, appid: False)
    root = tmp_path / "game-root"
    exe = root / cs2.EXE
    exe.parent.mkdir(parents=True)
    exe.touch()
    (root / cs2.DESTINATION).mkdir(parents=True)
    return root, addons.Addons(tmp_path, tmp_path / "runtime")


def test_config_is_opt_in_local_minimal_and_never_overwrites_other_integrations(game):
    root, manager = game
    cfg = root / cs2.DESTINATION / cs2.FILENAME
    other = cfg.with_name("gamestate_integration_other.cfg")
    other.write_bytes(b"keep")
    assert not addons.installed("cs2", root)
    assert manager.describe("cs2", root)["ready"] and not cfg.exists()
    manager.apply("cs2", root, "install")
    assert addons.installed("cs2", root)
    a = addons.cs2_key(root)
    assert a and len(a) == 48 and a not in str(manager.describe("cs2", root))
    data = cfg.read_bytes()
    assert b"127.0.0.1:26760/integration/cs2" in data and b"allplayers" not in data
    manager.apply("cs2", root, "install")
    assert cfg.read_bytes() == data
    cfg.write_bytes(data + b"changed")
    for action in ("install", "remove"):
        with pytest.raises(ValueError):
            manager.apply("cs2", root, action)
    assert not addons.installed("cs2", root) and addons.cs2_key(root) is None
    cfg.write_bytes(data)
    manager.apply("cs2", root, "remove")
    assert not cfg.exists() and other.read_bytes() == b"keep"
    manager.apply("cs2", root, "install")
    assert addons.cs2_key(root) != a


@pytest.mark.skipif(os.name != "nt", reason="Windows desktop receiver")
def test_http_and_real_router_use_dedicated_key_only_while_current(game, tmp_path, monkeypatch):
    root, manager = game
    manager.apply("cs2", root, "install")
    key = addons.cs2_key(root)
    library = server.Library(
        tmp_path,
        root=tmp_path,
        scanner=lambda: [dict(path=root, name="CS2", id="730", store="steam", executables=[cs2.EXE])],
        capabilities={},
    )
    monkeypatch.setattr(server, "Library", lambda *_: library)
    monkeypatch.setattr(server, "LocalUser", lambda: None)
    monkeypatch.setattr(server.Broker, "start", lambda self: None)
    monkeypatch.setattr(server.GameRouter, "start", lambda self: None)
    monkeypatch.setattr(server.Engine, "start", lambda self: None)
    monkeypatch.setattr(server.Engine, "stop", lambda self: None)
    app = server.create_app(tmp_path, tmp_path / "runtime", hardware=True)
    e, r = app.state.engine, app.state.router
    with TestClient(app) as c:
        endpoint = cs2.URL_PATH
        assert c.post(endpoint, json=raw(key=key)).status_code == 403
        r.update(730, 1)
        assert r.route == "plugin" and e.active_adapter == "cs2"
        assert c.post(endpoint, json=raw()).status_code == 403
        assert (
            c.post(endpoint, json=raw(key=key), headers={"Origin": "http://testserver"}).status_code
            == 403
        )
        assert (
            c.post(endpoint, json=raw(key=key), headers={"Sec-Fetch-Site": "same-origin"}).status_code
            == 403
        )
        assert c.post(endpoint, json=raw(key=key), params={"path": "anything"}).status_code == 403
        assert c.post(endpoint, json=dict(raw(key=key), extra="x" * 35000)).status_code == 413
        assert c.post("/api/stop", json=raw(key=key)).status_code == 403
        for clip in (12, 11, 11):
            assert c.post(endpoint, json=raw(clip=clip, key=key)).status_code == 204
        assert e.cs2.shots == 1 and e.semantic.game == "cs2"
        assert e.semantic.pulses["action"][0]["event"] == "fire"
        assert c.post(endpoint, json=raw(clip=4, key=key, player="2" * 17)).status_code == 204
        assert e.semantic.game is None
        for path in ("status", "library", "diagnostics"):
            body = c.get("/api/" + path).text
            assert key not in body and USER not in body
        r.update(None, 4, immediate=True)
        assert c.post(endpoint, json=raw(key=key)).status_code == 403
        assert not e.cs2_key and not e.cs2.shots
