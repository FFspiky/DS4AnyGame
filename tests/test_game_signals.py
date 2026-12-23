"""Routing, freshness and tactile output for the four opt-in game sources."""

import json
import os
import threading
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from dsany import server, titanfall2, wukong
from dsany.engine import Engine
from dsany.game_signals import TITLES, consent_id, describe, target_for
from dsany.library import Library
from dsany.protocol import OFF
from dsany.routing import GameRouter


class Bridge:
    def __init__(self, e):
        self.e = e

    def status(self):
        return dict(installed=True, admin=False, can_bridge=True, active=self.e.mode == "native")

    def start(self):
        self.e.mode = "native"

    def stop(self):
        self.e.mode = "steam"


def library(tmp):
    rows = [
        dict(id=str(k), store="steam", name=str(k), path=tmp / str(k)) for k in [*TITLES, 1293830, 124]
    ]
    return Library(tmp, root=tmp, scanner=lambda: rows)


@pytest.fixture
def router(tmp_path):
    e = Engine(tmp_path)
    e.device.status.update(connected=True, transport="Bluetooth")
    return GameRouter(e, library(tmp_path), Bridge(e), threading.RLock())


def accept(router, now, *events):
    hub = router.engine.signal_hub
    rows = [dict(game=hub.tag, **e) for e in events]
    hub.accept((rows, "", False), now)
    return router.engine.resolve(now)


def _tf(**fields):
    return (
        dict(
            event="state",
            role="pilot",
            weapon="mp_weapon_car",
            aim=0,
            reloading=False,
            melee_active=False,
            cloaked=False,
            health=100,
            max_health=100,
        )
        | fields
    )


def _wu(**fields):
    return (
        dict(event="state", focus_level=2, focus_max_level=4, weapon="", focus=125, focus_max=300)
        | fields
    )


@pytest.mark.parametrize("id", TITLES)
def test_title_and_install_bound(router, id):
    entry = router.library.items[id]
    root = router.library.paths[id]
    data = describe(entry, root, {})
    assert data["hud"] == (id in (814380, 1245620))
    assert data["equipment"] == (id == 1245620)
    assert not data["enabled"] and data["notes"]
    assert target_for(entry, root, {}).tag == TITLES[id]
    for change in ({"custom": True}, {"store": "other"}, {"steam_id": 1}, {"id": 50}):
        assert describe(entry | change, root, {}) is None
        assert target_for(entry | change, root, {}) is None


@pytest.mark.parametrize("id", [814380, 1245620])
def test_consent_tied_to_path_and_independent_of_override(router, id):
    e = router.engine
    game = router.library.items[id]
    router.configure(key=id, style="free")
    router.update(id, 1)
    old = e.signal_hub
    assert not e._can_read(old)
    assert old.status(1)["state"] == "off"
    assert not old.poll(1)[0] and not old.reader
    revision = router.library.revision
    router.configure(key=id, hud=True)
    new = e.signal_hub
    assert old is not new and e._can_read(new)
    assert e.game_style == "free" and router.library.revision == revision + 1
    assert str(router.library.paths[id]) not in router.path.read_text()
    again = GameRouter(e, router.library, router.bridge, threading.RLock())
    assert again.consents[id] == consent_id(game, router.library.paths[id])
    router.library.paths[id] /= "moved"
    router.update(id, 2)
    assert not e._can_read(e.signal_hub)
    assert not describe(game, router.library.paths[id], router.consents)["enabled"]
    router.configure(key=id, hud=False)
    assert not router.consents
    router.choose_mode("steam")
    router.configure(key=id, hud=True)
    assert router.manual and e.signal_hub is None and e.mode == "steam"


def test_rejected_consent_and_write_failure_leave_session_unchanged(router, monkeypatch):
    for key in (1237970, 2358720, 124, None):
        with pytest.raises(ValueError):
            router.configure(key=key, hud=True)
    router.update(814380, 1)
    before = router.engine.signal_hub

    def failure(*args):
        raise OSError("disk full")

    monkeypatch.setattr(type(router.path), "replace", failure)
    with pytest.raises(OSError):
        router.configure(key=814380, hud=True)
    assert not router.consents and router.engine.signal_hub is before


@pytest.mark.parametrize("app", TITLES)
def test_no_remote_event_impersonation(router, app):
    router.update(app, 1)
    e = router.engine
    receiver = e.receivers
    src = e.sources["events"]
    row = json.dumps(dict(game=TITLES[app].upper(), event="fire", weapon="fake")).encode()
    receiver.receive("events", row, src)
    assert e.resolve(time.monotonic()).source == "idle"
    assert not e.signal_hub.state and not e.signal_hub.pulses


def test_swaps_drop_concurrent_read_and_keep_native_priority(router):
    e = router.engine
    router.update(2358720, 1)
    active = e.signal_hub
    assert e._can_read(active)

    def swap(t, *args):
        router.update(1237970, t)
        return ([_wu(game="wukong", event="charge", draw=1)], "", False)

    active.poll = swap
    e.poll_title(active)
    assert e.signal_hub is not active and e.resolve(time.monotonic()).source == "idle"
    accept(router, 3, _tf(aim=1))
    assert e.resolve(3).left != OFF
    router.configure(key=1237970, route="native")
    assert e.signal_hub is None and e.resolve(3.01).source == "native"
    router.update(1293830, 4)
    assert e.signal_hub is None and e.game_profile == "racing"
    router.update(124, 6)
    assert e.signal_hub is None and e.resolve(6).source == "idle"
    router.update(2358720, 7)
    router.update(None, 8, immediate=True)
    assert e.signal_hub is None and e.mode == "steam"


def test_no_new_source_while_disconnected_paused_or_manual(router):
    e = router.engine
    router.update(1237970, 1)
    accept(router, 2, _tf(aim=1))
    hub = e.signal_hub
    e.device.status["connected"] = False
    assert e.resolve(2.01).source == "idle" and not e._can_read(hub)
    e.device_released()
    assert not e.signal_hub
    e.device.status["connected"] = True
    router.update(1237970, 3)
    assert hub is not e.signal_hub
    router.configure(enabled=False)
    assert e.signal_hub is None
    router.configure(enabled=True)
    assert e.signal_hub is not None
    e.emergency_stop()
    assert not e.signal_hub and e.resolve(3.1).source == "paused"


def test_malformed_reader_and_timing_overrun_do_not_lock_engine(router, monkeypatch):
    e = router.engine
    router.update(2358720, 1)
    hub = e.signal_hub

    def bad(*_):
        raise ValueError("sensitive filepath")

    hub.poll = bad
    e.poll_title(hub)
    assert hub.unavailable and "sensitive" not in hub.status(1)["message"]
    times = iter((10, 10.25))
    monkeypatch.setattr(server.time, "monotonic", lambda: next(times))
    hub.poll = lambda *_: ([_wu(game="wukong", event="charge", draw=0.7)], "", False)
    e.poll_title(hub)
    assert not hub.state and not hub.reader


@pytest.mark.parametrize(
    "app,event",
    [
        (814380, "bar_posture"),
        (814380, "bar_hp"),
        (1245620, "bar_fp"),
        (1245620, "bar_stamina"),
        (1245620, "bar_hp"),
    ],
)
def test_bar_pulses_do_not_invent_combat(router, app, event):
    router.configure(key=app, hud=True)
    router.update(app, 2)
    e = router.engine
    fx = accept(router, 2, dict(event="state"), dict(event=event, pixels=33))
    assert fx.source == TITLES[app] and fx.amplitude_l + fx.amplitude_r > 0
    assert fx.left == fx.right == OFF
    assert all(term not in fx.label for term in ("弹反", "放箭", "忍杀", "命中", "格挡"))
    assert accept(router, 2.03, dict(event="reset")).source == "idle"
    assert not e.signal_hub.state


@pytest.mark.parametrize(
    "name",
    ["heavy_recovery", "light_recovery", "spell", "locked_target_hp", "see_through", "charged_heavy"],
)
def test_wukong_pulse_only_without_sustained_hum(router, name):
    router.update(2358720, 1)
    e = router.engine
    fx = accept(router, 2, _wu(), dict(event="impact", weapon=name, focus_level_before=3))
    assert fx.source == "wukong" and fx.amplitude_r > 0 and fx.amplitude_l > 0
    assert e.resolve(2.24).source == "idle"
    assert e.signal_hub.status(2.3)["last"]
    assert e.signal_hub.status(2.4)["state"] == "waiting"
    assert e.resolve(2.4).right == OFF


def test_wukong_real_files_to_triggers_and_fallback(router):
    e = router.engine
    router.update(2358720, 1)
    hub = e.signal_hub
    f = router.library.paths[2358720] / wukong._FRAME
    f.parent.mkdir(parents=True)
    frame = dict(
        game="wukong",
        schema=1,
        seq=1,
        session="mock",
        segment=1,
        sent=int(time.time()),
        tick=50,
        active=True,
        level=1,
        cap=4,
        focus_milli=215000,
        limit_milli=400000,
        charge_id=10835,
        heavy=0,
        light=0,
        spell=0,
        spell_id=0,
        parry=0,
        damage=0,
        impact=0,
        released=False,
        pre_level=0,
    )

    def send(**fields):
        # The file reader intentionally caps its scan rate at 100 Hz.
        time.sleep(0.018)
        frame.update(fields)
        frame["sent"] = int(time.time())
        f.write_text(json.dumps(frame) + "\n", encoding="ascii")
        e.poll_title(hub)
        return e.resolve(time.monotonic())

    a = send()
    assert a.source == "wukong" and a.right[0] == 0x21 and not a.amplitude_r
    b = send(seq=2, tick=70, level=2)
    assert b.right != a.right and b.amplitude_r > 0
    c = send(seq=3, tick=88, heavy=88, released=True, pre_level=2, level=0, charge_id=0)
    assert c.right == OFF and c.amplitude_l > 0.5 and "重棍" in c.label
    f.unlink()
    time.sleep(0.018)
    e.poll_title(hub)
    assert not hub.state
    e.rumble(200, 230)
    assert e.resolve(e.rumble_at).source == "rumble"


@pytest.mark.parametrize(
    "role,gun",
    [
        ("pilot", "mp_weapon_car"),
        ("pilot", "mp_weapon_mastiff"),
        ("pilot", "mp_weapon_r101"),
        ("titan", "mp_titanweapon_40mm"),
    ],
)
def test_titan_state_fire_reload_restart_and_expiry(router, role, gun):
    router.update(1237970, 1)
    s = _tf(role=role, weapon=gun, aim=1)
    a = accept(router, 2, s)
    assert a.left[0] == 0x21 and a.right[0] == 0x25 and a.amplitude_r == 0
    b = accept(router, 2.03, s, dict(event="fire"))
    assert b.right[0] == 0x26 and b.amplitude_r > 0.35
    assert router.engine.resolve(2.12).right == a.right
    c = accept(router, 2.25, s | dict(reloading=True), dict(event="reload"))
    assert c.left == c.right == OFF and "换弹" in c.label
    assert router.engine.resolve(2.6).source == "idle"
    assert router.engine.signal_hub.status(2.6)["last"] == ""


def test_titan_snapshots_switch_and_new_role_state(router, monkeypatch):
    e = router.engine
    router.update(1237970, 1)
    folder = router.library.paths[1237970] / "R2Northstar/save_data/DS4AnyGame.Campaign"
    folder.mkdir(parents=True)
    hub = e.signal_hub
    epoch = 1700000000
    wall = SimpleNamespace(value=epoch + 0.1)
    monkeypatch.setattr(titanfall2, "time", SimpleNamespace(time=lambda: wall.value))

    def send(seq, role="pilot", actions=0, kind="-"):
        phase = 0.10 + 0.05 * seq
        wall.value = epoch + phase + 0.005
        clock = 10 + phase
        actor = 1 if role == "pilot" else 2
        melee = int(kind == "melee")
        path = folder / f"ds4ag_tf2_{seq % 2}.txt"
        path.write_text(
            f"DS4AG_TF2/2 SP sp_training {epoch - 10} 0.000 {seq} {actor} "
            f"{epoch} {phase:.3f} {clock:.3f} {clock:.3f} "
            f"{role} 100 100 0 {melee} mp_weapon_car 0 0 0 {actions} {kind} "
            f"{clock if actions else 0:.3f} 0 0 0.000 END {seq}",
            encoding="ascii",
        )
        os.utime(path, (epoch + phase, epoch + phase))
        time.sleep(0.014)
        e.poll_title(hub)
        return e.resolve(time.monotonic())

    assert not send(1).amplitude_r
    assert not send(2).amplitude_r
    assert "开火" in send(3, actions=1, kind="fire").label
    assert "泰坦控制" in send(4, "titan").label
    assert send(5, "titan", 1, "melee").right == OFF
    assert "泰坦近战" in hub.status(time.monotonic())["last"]


def test_local_api_consent_without_exposing_paths_or_screen_data(tmp_path):
    app = server.create_app(tmp_path, tmp_path / "config", hardware=False, library=library(tmp_path))
    headers = {"X-DSAny-Token": app.state.token}
    with TestClient(app) as c:

        def data():
            return {g["id"]: g["signals"] for g in c.get("/api/library").json()["games"]}

        assert all(not data()[k]["enabled"] for k in TITLES)
        assert data()[124] is None
        req = dict(key=1245620, hud=True)
        assert c.post("/api/routing", json=req).status_code == 403

        def post(path, **fields):
            return c.post("/api/" + path, headers=headers, json=fields)

        assert post("routing", key=2358720, hud=True).status_code == 409
        assert post("routing", key=1245620, hud=1).status_code == 422
        assert post("routing", **req).status_code == 200
        assert data()[1245620]["enabled"] and not data()[814380]["enabled"]
        m = dict(key=1245620, action="learn", category="blade", side="right")
        assert post("equipment", **m).status_code == 409
        assert post("equipment", **m, code="abc").status_code == 422
        app.state.engine.device.status["connected"] = True
        app.state.router.update(1245620, 1)
        assert post("equipment", **m).json()["equipment"]["learning"]
        assert post("equipment", **m).status_code == 409
        assert post("equipment", key=1245620, action="cancel").status_code == 200
        assert post("equipment", key=814380, action="clear").status_code == 422
        assert post("routing", key=1245620, hud=False).json()["equipment"]["can_learn"] is False
        assert str(tmp_path) not in str(data())
