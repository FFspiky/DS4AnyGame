"""Routing, freshness and tactile output for the four opt-in game sources."""

import hashlib
import json
import os
import threading
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from dsany import server, titanfall2, wukong
from dsany.engine import Engine
from dsany.game_signals import TITLES, consent_id, describe, observer_consent, target_for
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


def test_old_consent_does_not_enable_new_regions_or_invalidate_saved_gear(router):
    for key in (814380, 1245620):
        root = router.library.paths[key]
        raw = str(key) + "\n" + os.path.normcase(os.path.normpath(root))
        old = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        target = target_for(router.library.items[key], root, {key: old})
        assert not target.enabled and target.equipment_id is None
        game = router.library.items[key]
        updated = target_for(game, root, {key: consent_id(game, root)})
        assert updated.enabled
        if key == 1245620:
            assert updated.equipment_id == old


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
        (814380, "bar_enemy_hp"),
        (814380, "bar_enemy_posture"),
        (1245620, "bar_fp"),
        (1245620, "bar_stamina"),
        (1245620, "bar_hp"),
    ],
)
def test_bar_pulses_do_not_invent_combat(router, app, event):
    # Isolate the original HUD-only path from the foreground-gated pad profile.
    router.configure(key=app, hud=True, er_scheme="off" if app == 1245620 else None)
    router.update(app, 2)
    e = router.engine
    fx = accept(router, 2, dict(event="state"), dict(event=event, pixels=33))
    assert fx.source == TITLES[app] and fx.amplitude_l + fx.amplitude_r > 0
    assert fx.left == fx.right == OFF
    assert all(term not in fx.label for term in ("弹反", "放箭", "忍杀", "命中", "格挡"))
    assert accept(router, 2.03, dict(event="reset")).source == "idle"
    assert not e.signal_hub.state


def test_marker_loss_is_a_short_double_pulse_and_does_not_claim_the_action(router):
    router.configure(key=814380, hud=True)
    router.update(814380, 1)
    fx = accept(router, 2, dict(event="state"), dict(event="fewer_markers"))
    assert fx.label == "强敌忍杀标记减少" and fx.amplitude_l > 0.65
    assert router.engine.resolve(2.07).amplitude_l == 0
    assert router.engine.resolve(2.095).amplitude_l > 0.4
    assert router.engine.resolve(2.18).source == "idle"


@pytest.mark.parametrize("slot", (1, 2))
def test_elden_precision_mode_tension_and_release_only_on_the_r2_slot(router, slot):
    router.configure(key=1245620, hud=True, er_scheme="off")
    router.update(1245620, 1)
    aim = dict(event="state", reticle=True)
    ammo = dict(event=f"ammo_{slot}")
    assert accept(router, 2, dict(event="state"), ammo).source == "idle"
    tension = accept(router, 2.05, aim)
    assert tension.right[0] == 0x21 and tension.left == OFF
    assert tension.amplitude_l == tension.amplitude_r == 0
    pulse = accept(router, 2.10, aim, ammo)
    assert pulse.amplitude_r > pulse.amplitude_l > 0
    assert pulse.right == (OFF if slot == 2 else tension.right)
    assert "弹药" in pulse.label and "放箭" not in pulse.label
    assert router.engine.resolve(2.20).right == tension.right
    assert accept(router, 2.21, dict(event="reset")).right == OFF


@pytest.mark.parametrize(
    "name",
    [
        "heavy_recovery",
        "light_recovery",
        "spell",
        "locked_target_hp",
        "see_through",
        "charged_heavy",
        "precise_dodge",
        "smash_counter",
        "retreat_counter",
    ],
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


def test_reset_in_same_poll_does_not_turn_a_new_save_into_a_focus_gain(router):
    router.update(2358720, 1)
    hub = router.engine.signal_hub
    accept(router, 2, _wu(focus_level=1))
    fx = accept(router, 2.05, dict(event="reset"), _wu(focus_level=3))
    assert fx.source == "idle" and not hub.pulses and hub.status(2.05)["last"] == ""
    assert accept(router, 2.10, _wu(focus_level=4)).label == "棍势升层"


def test_starting_a_different_map_does_not_simulate_a_titan_transition(router):
    router.update(1237970, 1)
    hub = router.engine.signal_hub
    accept(router, 2, _tf(), dict(event="fire"))
    fx = accept(router, 2.1, dict(event="reset"), _tf(role="titan"))
    assert fx.right != OFF and fx.amplitude_l == fx.amplitude_r == 0
    assert not hub.pulses and hub.status(2.1)["last"] == ""


@pytest.mark.parametrize(
    "role,kind,label",
    [
        ("pilot", "wall_run", "滑墙"),
        ("pilot", "cloak", "隐身"),
        ("titan", "shield_loss", "护盾减少"),
        ("titan", "shield_empty", "护盾耗尽"),
        ("titan", "doomed", "濒毁"),
    ],
)
def test_campaign_sensors_do_not_generate_fire_or_a_continuous_hum(router, role, kind, label):
    router.update(1237970, 1)
    state = _tf(role=role, shield=200, shield_max=500, doomed=kind == "doomed")
    before = accept(router, 2, state)
    onset = accept(router, 2.05, state, dict(event=kind, intensity=0.15))
    assert label in onset.label and onset.amplitude_r > 0.10
    assert onset.right == before.right and onset.left == before.left
    hub = router.engine.signal_hub
    if kind == "doomed":
        assert "濒毁" in hub.status(2.05)["message"]
        assert router.engine.resolve(2.16).amplitude_l == 0
        assert router.engine.resolve(2.205).amplitude_l > 0
    after = accept(router, 2.35, state)
    assert after.amplitude_l == after.amplitude_r == 0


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


def test_receipt_counts_sensor_changes_only_and_survives_leaving_game(router, tmp_path):
    e = router.engine
    router.update(2358720, 1)
    assert not e.status()["reception"]
    baseline = _wu(event="charge", draw=0.55)
    accept(router, 2, baseline)
    accept(router, 2.05, baseline, dict(event="impact", weapon="precise_dodge"))
    accept(router, 2.06, dict(event="reset"))
    initial = e.status()["reception"]
    assert initial == [dict(id=2358720, frames=2, seen=["棍势蓄力"], changes={"精准闪避标记": 1})]
    router.update(1237970, 3)
    accept(router, 3, _tf(weapon="private_sample_name", aim=1), dict(event="fire"))
    report = e.status()["reception"]
    assert len(report) == 2 and report[0] == initial[0]
    assert "private_sample_name" not in str(report) and str(tmp_path) not in str(report)
    router.update(None, 4, immediate=True)
    assert not e.signal_hub and e.status()["reception"] == report
    e.clear_reception(2358720)
    assert e.status()["reception"] == report[1:]
    router.update(2358720, 5)
    accept(router, 5, _wu())
    assert initial[0]["frames"] == 2 and e.status()["reception"][0]["frames"] == 1
    assert not Engine(tmp_path).status()["reception"]


def test_revoke_hud_consent_erases_counts_after_exit_and_keeps_other_games(router):
    e = router.engine
    for key in (814380, 1245620):
        router.configure(key=key, hud=True)
        router.update(key, 1)
        accept(router, 2, dict(event="state"), dict(event="bar_hp", pixels=13))
    assert len(e.status()["reception"]) == 2
    router.configure(key=814380, hud=False)
    assert [r["id"] for r in e.status()["reception"]] == [1245620]
    router.configure(key=1245620, hud=False)
    assert not e.status()["reception"] and not e._can_read(e.signal_hub)


def test_reception_clear_is_local_and_does_not_disarm_or_export_data(tmp_path):
    app = server.create_app(tmp_path, tmp_path / "cfg", hardware=False, library=library(tmp_path))
    headers = {"X-DSAny-Token": app.state.token}
    url = "/api/reception/clear"
    with TestClient(app) as c:
        router = app.state.router
        e = router.engine
        e.device.status["connected"] = True
        router.update(1237970, 1)
        before = accept(router, 2, _tf(), dict(event="fire"))
        assert c.get("/api/status").json()["reception"][0]["changes"] == {"铁驭开火": 1}
        assert "reception" not in c.get("/api/diagnostics").text
        assert c.post(url, json={"key": 1237970}).status_code == 403
        assert c.post(url, headers=headers, json={"key": "1237970"}).status_code == 422
        assert c.post(url, headers=headers, json={"key": 124}).status_code == 409
        assert c.post(url, headers=headers, json={"key": 1237970}).json()["reception"] == []
        assert e.resolve(2).right == before.right
        assert e.signal_hub.state["role"] == "pilot"
        accept(router, 2.04, _tf())
        assert e.status()["reception"][0]["frames"] == 1


def test_csv_consent_is_separate_bound_to_installation_and_revocable(router):
    e = router.engine
    key = 814380
    game = router.library.items[key]
    root = router.library.paths[key]
    assert describe(game, root, {})["combat"]
    assert not describe(game, root, {})["combat_enabled"]
    assert not describe(router.library.items[1245620], root, {})["combat"]
    router.update(key, 1)
    assert not e.signal_hub.target.enabled
    router.configure(key=key, combat=True)
    hub = e.signal_hub
    assert e._can_read(hub) and not hub.target.allow_hud
    assert hub.target.combat_log == e.runtime / "sekiro-fights.csv"
    assert router.combat != consent_id(game, root)
    assert not router.consents
    assert describe(game, root, {}, router.combat)["combat_enabled"]
    assert str(root) not in router.path.read_text()
    assert not target_for(game, root / "other", {}, router.combat, e.runtime).enabled
    router.configure(key=key, hud=True)
    assert not e._can_read(hub)
    assert e.signal_hub.target.allow_hud and e.signal_hub.target.combat_log
    accept(router, 2, {"event": "state", "fight_log": True}, {"event": "wolf_deflect"})
    assert e.status()["reception"][0]["changes"] == {"玩家弹开动作": 1}
    router.configure(key=key, hud=False)
    assert e.signal_hub.target.enabled and not e.signal_hub.target.allow_hud
    assert not e.status()["reception"]
    assert GameRouter(e, router.library, router.bridge, threading.RLock()).combat == router.combat
    router.update(key, 3)
    router.configure(key=key, combat=False)
    assert router.combat is None and not e.signal_hub.target.enabled


def test_no_file_selection_or_cross_game_enabling_via_local_api(tmp_path):
    app = server.create_app(tmp_path, tmp_path / "runtime", hardware=False, library=library(tmp_path))
    url = "/api/routing"
    headers = {"X-DSAny-Token": app.state.token}
    with TestClient(app) as client:
        req = dict(key=814380, combat=True)
        assert client.post(url, json=req).status_code == 403

        def post(**data):
            return client.post(url, json=req | data, headers=headers)

        assert post(key=1245620).status_code == 409
        assert post(key=2358720).status_code == 409
        assert post(key=1237970).status_code == 409
        assert post(combat="true").status_code == 422
        assert post(path="other.csv").status_code == 422
        assert post().status_code == 200
        response = client.get("/api/library").json()
        info = next(g["signals"] for g in response["games"] if g["id"] == 814380)
        assert info["combat_enabled"] and not info["enabled"]
        assert "sekiro-fights.csv" not in client.get("/api/diagnostics").text
        assert post(combat=False).status_code == 200


def test_elden_observer_consent_is_distinct_install_bound_and_revocable(router):
    key = 1245620
    e = router.engine
    game = router.library.items[key]
    root = router.library.paths[key]
    router.update(key, 1)
    assert not e.signal_hub.target.enabled
    router.configure(key=key, hud=True)
    assert not e.signal_hub.target.observer
    assert e.signal_hub.target.equipment_id
    router.configure(key=key, observer=True)
    assert e.signal_hub.target.observer and e.signal_hub.target.allow_hud
    token = observer_consent(game, root)
    assert token and token != consent_id(game, root)
    assert router.observer == token and not router.combat
    router.configure(key=key, hud=False)
    old = e.signal_hub
    assert old.target.observer and not old.target.allow_hud
    assert old.target.enabled and not old.target.equipment_id and e._can_read(old)
    assert str(root) not in router.path.read_text()
    again = GameRouter(e, router.library, router.bridge, threading.RLock())
    assert again.observer == token and not again.consents
    router.library.paths[key] /= "new root"
    router.update(key, 2)
    assert not e._can_read(old) and not e.signal_hub.target.observer
    assert not e.signal_hub.target.enabled
    router.library.paths[key] = root
    router.update(key, 3)
    assert e.signal_hub.target.observer
    e.signal_hub.reception.observe({"event": "state", "er_live": True})
    router.configure(key=key, observer=False)
    assert not e._can_read(e.signal_hub) and not e.status()["reception"]


@pytest.mark.parametrize(
    "change",
    [{"store": "other"}, {"steam_id": 2622380}, {"custom": True}, {"id": 2622380, "steam_id": 2622380}],
)
def test_elden_observer_is_only_for_base_game(router, change):
    key = 1245620
    game = router.library.items[key]
    assert not observer_consent(game | change, router.library.paths[key])
    assert not observer_consent(game, r"\\network\share\ER")


def test_elden_control_plane_accepts_no_dll_path_pid_or_frame_injection(tmp_path):
    app = server.create_app(tmp_path, tmp_path / "runtime", hardware=False, library=library(tmp_path))
    headers = {"X-DSAny-Token": app.state.token}
    row = {"key": 1245620, "observer": True}
    with TestClient(app) as c:
        url = "/api/routing"
        assert c.post(url, json=row).status_code == 403
        for root in (
            {"key": 814380},
            {"key": 2358720},
            {"key": 1237970},
            {"key": 124},
            {"combat": True},
        ):
            assert c.post(url, json=row | root, headers=headers).status_code == 409
        for extra in (
            {"path": "plugin.dll"},
            {"pid": 123},
            {"frame": [1, 2, 3]},
            {"observer": "true"},
            {"observer": 1},
        ):
            assert c.post(url, json=row | extra, headers=headers).status_code == 422
        assert c.post(url, json=row, headers=headers).status_code == 200
        games = c.get("/api/library").json()["games"]
        selected = next(g["signals"] for g in games if g["id"] == 1245620)
        assert (
            selected["observer_enabled"] and not selected["enabled"] and not selected["combat_enabled"]
        )
        assert not any(
            g.get("signals") and g["signals"]["observer"] for g in games if g["id"] != 1245620
        )
        assert "Local\\" not in c.get("/api/diagnostics").text
        assert c.post(url, json=row | {"observer": False}, headers=headers).status_code == 200


@pytest.mark.parametrize("route,mode", [("auto", "xinput"), ("steam", "steam")])
def test_er_pad_uses_unmodified_input_and_no_unrequested_sources(router, route, mode):
    key = 1245620
    router.configure(key=key, route=route)
    router.update(key, 1)
    e = router.engine
    hub = e.signal_hub
    assert e.mode == mode and e.game_style == "auto" and hub.pad
    assert not e._can_read(hub) and not hub.reader and not hub.reception
    assert not hub.target.observer and not hub.target.allow_hud
    seen = []

    def foreground(path):
        seen.append(path)
        return True

    hub.window = SimpleNamespace(foreground=foreground)
    now = time.monotonic()
    raw = dict(b0=8, b1=0, b2=0, l2=0, r2=0)
    e.device.status["input"] = raw
    e.device.input_at = now
    assert e.resolve(now).source == "idle"
    e.poll_pad_focus(hub)
    assert seen[0].parts[-2:] == ("Game", "eldenring.exe")
    now = time.monotonic()
    e.resolve(now)
    raw["r2"] = 235
    e.resolve(now + 0.01)
    fx = e.resolve(now + 0.06)
    assert fx.right != OFF and fx.source == "eldenring"
    assert not e.thresholds() and raw["r2"] == 235 and not hub.reader and not e.reception
    hub.window = SimpleNamespace(foreground=lambda _: False)
    e.poll_pad_focus(hub)
    assert e.resolve(now + 0.07).right == OFF
    assert not hub.pad.active
    e.device_released()
    router.update(key, 2)
    assert e.signal_hub is not hub and not e.signal_hub.pad.active
    router.update(1293830, 3)
    assert not e.signal_hub
    router.update(key, 4)
    assert e.signal_hub.pad and e.signal_hub.last_focus is None
    router.configure(key=key, route="native")
    assert e.resolve(now + 0.08).source == "native" and e.signal_hub is None


def test_er_pad_modes_and_fresh_consent(router):
    key = 1245620
    e = router.engine
    router.update(key, 1)
    hub = e.signal_hub
    legacy = target_for(
        router.library.items[key],
        router.library.paths[key],
        {key: consent_id(router.library.items[key], router.library.paths[key])},
    )
    old = hashlib.sha256((legacy.equipment_id + "\nplayer-aim-ammo-v2").encode()).hexdigest()
    assert not target_for(router.library.items[key], router.library.paths[key], {key: old}).enabled
    router.configure(key=key, er_scheme="bow", er_power="soft")
    assert e.signal_hub is not hub and e.signal_hub.pad.scheme == "bow"
    assert GameRouter(e, router.library, Bridge(e), threading.RLock()).er_pad == ("bow", "soft")
    router.configure(key=key, hud=True)
    assert e.signal_hub.pad and e._can_read(e.signal_hub) and not e.signal_hub.target.observer
    router.configure(key=key, observer=True)
    assert e.signal_hub.target.observer and e.signal_hub.pad is None
    router.configure(key=key, observer=False, hud=False)
    assert e.signal_hub.pad and not e._can_read(e.signal_hub)
    router.configure(key=key, style="free")
    assert e.signal_hub.pad is None
    router.configure(key=key, style="auto", er_scheme="off")
    assert e.signal_hub.pad is None


def test_er_pad_control_is_restricted_and_has_no_event_injection(tmp_path):
    app = server.create_app(tmp_path, tmp_path / "config", hardware=False, library=library(tmp_path))
    headers = {"X-DSAny-Token": app.state.token}
    with TestClient(app) as c:

        def post(**fields):
            return c.post("/api/routing", headers=headers, json=fields)

        for key in (814380, 124, 2622380):
            assert post(key=key, er_scheme="heavy").status_code == 409
        assert post(key=1245620, er_scheme="bow", er_power="strong").status_code == 200
        for payload in (
            dict(er_power="very strong"),
            dict(er_scheme="file"),
            dict(er_scheme="bow", r2=225),
        ):
            assert post(key=1245620, **payload).status_code == 422
        data = next(g for g in c.get("/api/library").json()["games"] if g["id"] == 1245620)["signals"]
        assert data["er_scheme"] == "bow" and data["er_power"] == "strong"
        assert not data["enabled"] and not data["observer_enabled"]


def test_er_live_pad_and_opt_in_hud_fuse_and_discard_stale_samples(router):
    key = 1245620
    router.configure(key=key, hud=True)
    router.update(key, 1)
    e = router.engine
    hub = e.signal_hub
    hub.window = SimpleNamespace(foreground=lambda path: True)
    e.poll_pad_focus(hub)
    now = time.monotonic()
    raw = dict(b0=8, b1=0, b2=0, l2=0, r2=0)
    e.device.status["input"] = raw
    e.device.input_at = now
    assert accept(router, now, dict(event="state", reticle=True)).right != OFF
    raw["r2"] = 222
    e.resolve(now + 0.01)
    assert e.resolve(now + 0.06).right != OFF and hub.pad.style == "bow"
    shot = accept(router, now + 0.07, dict(event="ammo_2"))
    assert shot.right == OFF and shot.amplitude_r > 0.4
    assert "弹药" in shot.label
    assert e.resolve(now + 0.3).right == OFF
    router.configure(key=key, hud=False)
    assert not e._can_read(e.signal_hub) and not e.signal_hub.state
    assert e.resolve(now + 0.31).source == "idle"
