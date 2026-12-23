"""Synthetic snapshots plus real Lua execution against read-only UE4SS doubles."""

import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from dsany import wukong

SCRIPT = Path(__file__).resolve().parents[1] / "adapters/wukong/Scripts/main.lua"
FRAME = Path("b1/Binaries/Win64/ue4ss/Mods/DS4AnyGame_Wukong/Scripts/DS4AnyGame_Wukong.json")
EPOCH = 1800000000
RESET = {"game": "wukong", "event": "reset"}


def frame(seq=1, **kw):
    f = dict(
        game="wukong",
        schema=1,
        seq=seq,
        session="test",
        segment=1,
        sent=EPOCH,
        tick=seq * 50,
        active=True,
    )
    if kw.get("active", True):
        f.update(
            level=2,
            cap=4,
            focus_milli=215000,
            limit_milli=400000,
            charge_id=0,
            heavy=0,
            light=0,
            released=False,
            pre_level=0,
            spell=0,
            spell_id=0,
            impact=0,
            damage=0,
            parry=0,
        )
    return f | kw


def kinds(events):
    assert all(e["game"] == "wukong" for e in events)
    return [e["event"] for e in events]


class Feed:
    def __init__(self, root):
        self.root = root
        self.path = root / FRAME
        self.now, self.wall = 0.0, EPOCH + 0.5
        self.reader = wukong.Reader()
        self.reader.configure(root)

    def put(self, obj, age=0.0):
        self.wall += 0.001
        raw = obj if isinstance(obj, bytes) else (json.dumps(obj) + "\n").encode()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_bytes(raw)
        os.utime(self.path, (self.wall, self.wall - age))

    def poll(self, dt=0.05):
        self.now += dt
        return self.reader.poll(self.now)

    def send(self, obj, age=0.0):
        self.put(obj, age)
        return self.poll()


@pytest.fixture
def feed(tmp_path, monkeypatch):
    feed = Feed(tmp_path)
    monkeypatch.setattr(wukong, "time", SimpleNamespace(time=lambda: feed.wall))
    return feed


def test_lifecycle_and_disable(feed):
    assert not feed.poll() and not feed.path.parent.exists()
    (first,) = feed.send(frame(light=50, damage=50))
    assert first["event"] == "state" and first["focus_level"] == 2
    assert first["focus"] == 215 and first["focus_max"] == 400
    feed.reader.configure(str(feed.root))
    assert feed.poll() == []
    feed.reader.configure(None)
    feed.reader.configure(None)
    assert feed.poll() == [RESET]
    assert not feed.poll() and feed.path.exists()
    feed.reader.configure(feed.root)
    assert not feed.poll()
    assert kinds(feed.send(frame(2, light=100))) == ["state"]
    feed.path.unlink()
    assert feed.poll() == [RESET]
    assert not feed.poll()
    assert kinds(feed.send(frame(3))) == ["state"]
    feed.reader.configure(feed.root / "other")
    assert feed.poll() == [RESET]


def test_transient_delivery_and_public_contract(feed):
    from dsany.events import decode_event

    feed.send(frame())
    events = feed.send(
        frame(3, light=100, heavy=150, released=True, pre_level=3, impact=100, damage=150)
    )
    assert kinds(events) == ["state", "melee", "impact", "damage"]
    assert events[1]["weapon"] == "charged_heavy" and events[1]["focus_level_before"] == 3
    assert events[2]["weapon"] == "locked_target_hp"
    for event in events:
        normalized = decode_event(json.dumps(event).encode())
        assert normalized["game"] == "wukong" and normalized["event"] == event["event"]
    assert not feed.poll()
    assert kinds(
        feed.send(frame(4, heavy=150, released=True, pre_level=3, impact=100, damage=150))
    ) == ["state"]
    assert kinds(feed.send(frame(5, spell=250, spell_id=10505, parry=250))) == [
        "state",
        "fire",
        "impact",
    ]


def test_session_menu_time_and_sequence(feed):
    feed.send(frame())
    assert feed.send(frame(2, active=False)) == [RESET]
    assert not feed.send(frame(3, active=False))
    assert not feed.send(frame(2, heavy=100))
    assert kinds(feed.send(frame(4, segment=2, heavy=200))) == ["state"]
    assert kinds(feed.send(frame(6, segment=3, heavy=300))) == ["reset", "state"]
    assert not feed.send(frame(7, segment=2))
    assert kinds(feed.send(frame(session="next", parry=50))) == ["reset", "state"]
    assert not feed.send(frame(8, segment=3, damage=400))
    assert not feed.send(frame(2, tick=45, session="next"))
    assert kinds(feed.send(frame(10, session="next", damage=500))) == ["reset", "state"]
    assert feed.send(frame(11, tick=500, session="next", active=False)) == [RESET]


def test_stale_edge_and_touch_do_not_extend_deadline(feed):
    assert not feed.send(frame(), age=1)
    assert not feed.send(frame(), age=-1)
    assert not feed.send(frame(sent=EPOCH - 3))
    assert not feed.send(frame(sent=EPOCH + 2))
    assert kinds(feed.send(frame())) == ["state"]
    assert kinds(feed.send(frame(2, damage=100), age=0.2)) == ["state"]
    assert not feed.send(frame(2, damage=100))
    assert feed.poll(0.12) == [RESET]
    assert not feed.poll(1)
    assert not feed.send(frame(2, damage=100))
    assert kinds(feed.send(frame(3, parry=150))) == ["state"]
    assert kinds(feed.send(frame(8, spell_id=10095, spell=200))) == ["state"]
    assert feed.poll(0.36) == [RESET]


@pytest.mark.parametrize(
    "bad",
    [
        b"",
        b"[",
        b"{}\n",
        b"[" * 1500 + b"\n",
        bytes([255, 10]),
        b"x" * 1537,
        json.dumps(frame(2)).encode(),
        (json.dumps(frame(2)).replace("{", '{"seq":1,', 1) + "\n").encode(),
        frame(2, game="other"),
        frame(2, extra=1),
        frame(2, active=1),
        frame(2, schema=True),
        frame(2, level=True),
        frame(2, level=5),
        frame(2, cap=0),
        frame(2, level=1.5),
        frame(2, focus_milli=-1),
        frame(2, limit_milli=0),
        frame(2, sent=float("nan")),
        frame(2, spell_id=10505),
        frame(2, spell=100, spell_id=9999),
        frame(2, charge_id=10505),
        frame(2, released=True),
        frame(2, damage=101),
        frame(2, schema=2),
        frame(2, schema=2, dodge=101, branch=0),
        frame(2, schema=2, dodge=0, branch=1),
        frame(2, schema=2, dodge=0, branch=3, parry=99),
        frame(2, schema=2, active=False, reason=0),
        frame(2, schema=2, active=False, reason="unexpected text"),
        frame(2, schema=2, active=False, reason=7),
    ],
)
def test_bad_samples_never_renew(feed, bad):
    feed.send(frame())
    assert not feed.send(bad)
    assert feed.poll(0.36) == [RESET]
    assert kinds(feed.send(frame(2, damage=100))) == ["state"]


# All game objects below are synthetic. The file integration test replaces
# the mock sink with standard Lua I/O in its own temporary directory.
MOCK = """
ms, api, standalone, players, paused = 1000, true, true, 1, false
name, world, cast, fail, unavailable = "fake-player", 10, 0, false, false
stats = {[1]=1000, [151]=900, [37]=4, [187]=2, [39]=400, [191]=215.125, [152]=300}
buffs, flags = {}, {}
enemy = {name="fake-enemy", attrs={[1]=5000,[151]=4000}, hostile=true}
function enemy:IsValid() return true end
function enemy:GetFullName() return self.name end
local function obj(tab)
    tab.IsValid = function() return true end
    return tab
end
pawn = obj({attrs=stats})
class = "Unit_Player_Wukong_C"
function pawn:GetFullName() return name end
function pawn:GetClass() return self end
function pawn:GetFName() return self end
function pawn:ToString() return class end
pc = obj({Pawn=pawn, IsLocalPlayerController=function() return true end,
          IsMoveInputIgnored=function() return locked end, IsLookInputIgnored=function() return locked end})
local game = obj({IsGamePaused=function() return paused end, GetTimeSeconds=function() return world end,
                  GetNumLocalPlayerControllers=function() return players end})
local system = obj({IsStandAlone=function() return standalone end})
local lib = obj({
    BGUHasUnitSimpleState=function(_, _, id) return flags[id] == true end,
    GetAttrValue=function(_, actor, id) return actor.attrs[id] end,
    BGUHasBuffByID=function(_, _, id)
        if unavailable then error("no buff API") end
        return buffs[id] == true
    end,
    BGUIsEnemyTeam=function(_, _, target) return target.hostile end,
    GetUnitLockTargetActor=function() return enemy end,
})
local skills = obj({BGUGetCastingSkillID=function() return cast end})
function StaticFindObject(path)
    if path == "/Script/b1-Managed.Default__BGUFunctionLibraryCS" and api then return lib end
    if path == "/Script/b1-Managed.Default__BGUFuncLibSkillCS" and not unavailable then return skills end
end
function require(key)
    assert(key == "UEHelpers")
    return {GetPlayerController = function() return pc end, GetGameplayStatics = function() return game end,
            GetKismetSystemLibrary = function() return system end}
end
os = {time=function() return epoch end, clock=function() return (ms+0.01)/1000 end}
io = {open=function(path, mode)
    if fail then return nil end
    return {write=function(self, data) emit(path, mode, data); return self end,
            close=function() return true end}
end}
ModRef = {OnUnload=function(_, fn) unload = fn end}
function LoopInGameThreadWithDelay(delay, fn) interval, step = delay, fn end
"""


def script_vm(feed, legacy=False):
    runtime = pytest.importorskip("lupa.lua54").LuaRuntime(register_eval=False, register_builtins=False)
    lua, rows = runtime.globals(), []

    def emit(path, mode, text):
        rows.append((path, mode, json.loads(text)))
        feed.put(text.encode())

    lua.epoch, lua.emit = EPOCH, emit
    runtime.execute(MOCK)
    if legacy:
        runtime.execute("""
            LoopInGameThreadWithDelay = nil
            count = 0
            function LoopAsync(ms, fn) interval, timer = ms, fn end
            function ExecuteInGameThread(fn) count = count+1; step = fn end
        """)
    runtime.execute(SCRIPT.read_text("utf-8"), name="@demo/DS4AnyGame_Wukong/Scripts/main.lua")
    return lua, rows


@pytest.fixture
def script(feed):
    lua, rows = script_vm(feed)

    def step(ms=50):
        lua.ms += ms
        lua.world += ms / 1000
        lua.step()
        return feed.poll(ms / 1000)

    return lua, rows, step


def test_lua_numeric_focus_no_guess_and_real_recovery(script):
    g, rows, step = script
    assert g.interval == 50
    (state,) = step()
    assert state["focus_level"] == 2 and state["focus"] == 215.125
    g.stats[187], g.stats[191] = 3, 90
    assert kinds(step()) == ["state"]  # level is independent of the numeric ratio
    g.stats[187], g.stats[191], g.stats[152] = 0, 0, 0
    assert kinds(step()) == ["state"]  # PE/MP spending is not release/casting
    g.cast = 10835
    g.stats[191] = 200
    (charge,) = step()
    assert charge["event"] == "charge" and charge["draw"] == 0.5
    g.cast = 0
    assert kinds(step()) == ["state"]  # interrupted
    g.cast, g.stats[187] = 10879, 3
    assert kinds(step()) == ["charge"]
    g.cast, g.buffs[1990], g.stats[187] = 0, True, 0
    state, action = step()
    assert action["weapon"] == "charged_heavy" and action["focus_level_before"] == 3
    assert kinds(step()) == ["state"]
    g.buffs[1990] = False
    step()
    g.buffs[1990] = True
    assert step()[1]["weapon"] == "heavy_recovery"
    g.buffs[1993] = True
    assert step()[1]["weapon"] == "light_recovery"
    assert rows[-1][0] == "demo/DS4AnyGame_Wukong/Scripts/" + FRAME.name
    assert rows[-1][1] == "wb" and "fake-" not in json.dumps(rows)


def test_lua_precision_dodge_never_from_related_buffs_or_an_existing_marker(script):
    g, rows, step = script
    g.buffs[1020] = True
    assert kinds(step()) == ["state"]
    g.buffs[1020], g.buffs[1019] = False, True
    assert kinds(step()) == ["state"]
    g.buffs[1020] = True
    assert step()[1]["weapon"] == "precise_dodge"
    assert rows[-1][2]["schema"] == 2
    for _ in range(5):
        assert kinds(step()) == ["state"]
    g.unavailable = True
    step()
    g.unavailable = False
    assert kinds(step()) == ["state"]
    g.buffs[1020] = False
    step()
    g.name, g.buffs[1020] = "fresh actor", True
    assert kinds(step()) == ["reset", "state"]


@pytest.mark.parametrize(
    "observed,label",
    [
        ([287], "smash_counter"),
        ([293, 295], "retreat_counter"),
        ([], "see_through"),
        ([293], "see_through"),
        ([295], "see_through"),
        ([287, 293, 295], "see_through"),
        ([287, 295], "see_through"),
    ],
)
def test_lua_branches_need_shared_success_and_unambiguous_same_sample(script, observed, label):
    g, _, step = script
    step()
    for marker in observed:
        g.buffs[marker] = True
    assert kinds(step()) == ["state"]
    g.buffs[288] = True
    assert kinds(step()) == ["state"]
    g.buffs[1007] = True
    assert step()[1]["weapon"] == label
    g.buffs[287], g.buffs[293], g.buffs[295] = False, True, True
    assert kinds(step()) == ["state"]


def test_lua_inactive_diagnostics_change_without_streaming_errors_or_paths(script, feed):
    g, rows, step = script
    step()
    g.paused = True
    assert step() == [RESET]
    assert "暂停" in feed.reader.message
    assert not step() and len(rows) == 2
    g.standalone = False
    assert not step() and "单人" in feed.reader.message
    g.standalone, g.paused, g.stats[187] = True, False, None
    assert not step() and "属性" in feed.reader.message
    g.stats[187] = 1
    assert kinds(step()) == ["state"] and feed.reader.message == ""
    g.pc.IsLocalPlayerController = g.load('error("secret path")')
    assert step() == [RESET] and "接口" in feed.reader.message
    assert "secret" not in str(rows)
    g.unload()
    assert not feed.poll() and "卸载" in feed.reader.message


def test_lua_gp_spell_and_hit_attribution(script):
    g, _, step = script
    step()
    g.buffs[287], g.buffs[293] = True, True
    assert kinds(step()) == ["state"]
    g.buffs[288] = True
    assert kinds(step()) == ["state"]
    g.buffs[1007] = True
    g.cast = 10505
    g.stats[151] = 700
    g.enemy.attrs[151] = 3000
    result = step()
    assert kinds(result) == ["state", "fire", "impact", "damage", "impact"]
    assert result[1]["skill_id"] == 10505
    assert [e["weapon"] for e in result[2:]] == ["locked_target_hp", "player_hp", "see_through"]
    assert kinds(step()) == ["state"]
    g.enemy.name, g.enemy.attrs[151] = "different", 1000
    g.cast = 88888
    assert kinds(step()) == ["state"]
    g.enemy.hostile, g.enemy.attrs[151] = False, 500
    g.stats[151], g.stats[1] = 400, 800
    assert kinds(step()) == ["state"]
    g.unavailable = True
    assert kinds(step()) == ["state"]
    g.unavailable, g.cast = False, 10518
    assert kinds(step()) == ["state"]
    g.cast = 0
    step()
    g.cast = 10518
    assert kinds(step()) == ["state", "fire"]


@pytest.mark.parametrize(
    "condition",
    [
        "standalone=false",
        "players=2",
        "paused=true",
        "pc.Pawn=nil",
        'class="Other"',
        "locked=true",
        "pc.bShowMouseCursor=true",
        "flags[6]=true",
        "flags[56]=true",
        "stats[151]=0",
        "stats[187]=nil",
        "name=nil",
        "api=false",
    ],
)
def test_lua_nonplay_stops_once(script, condition):
    g, rows, step = script
    step()
    g.load(condition)()
    assert step() == [RESET]
    assert not step() and len(rows) == 2


def test_lua_missed_menu_level_switch_stall_unload(script, feed):
    g, rows, step = script
    step()
    g.paused = True
    g.ms += 50
    g.step()  # reset frame overwritten before poll
    g.paused, g.stats[151] = False, 450
    assert kinds(step()) == ["reset", "state"]
    g.name = "different"
    assert kinds(step()) == ["reset", "state"]
    g.world = 0
    assert kinds(step()) == ["reset", "state"]
    assert kinds(step(300)) == ["reset", "state"]
    g.fail, g.stats[151] = True, 400
    assert not step()
    g.fail = False
    assert kinds(step()) == ["state", "damage"]
    g.unload()
    assert feed.poll() == [RESET]
    assert not step() and not rows[-1][2]["active"]


def test_lua_legacy_timer_one_pending_and_rate_limit(feed):
    g, rows = script_vm(feed, legacy=True)
    for _ in range(3):
        g.timer()
    assert g.count == 1 and not rows
    for ms in range(1000, 2000):
        g.ms = ms
        g.world = ms / 1000
        g.step()
        g.timer()
    assert len(rows) == 20
    assert all(row[2]["seq"] == i + 1 and len(json.dumps(row[2])) < 600 for i, row in enumerate(rows))
    g.unload()
    assert g.timer() and not rows[-1][2]["active"]


def test_lua_world_frozen_no_renewal(script, feed):
    g, rows, step = script
    step()
    for _ in range(8):
        g.ms += 50
        g.step()
    assert len(rows) == 1
    assert feed.poll(0.4) == [RESET]
    g.stats[151] = 400
    assert kinds(step()) == ["state"]


def test_lua_file_output_under_synthetic_root(tmp_path):
    runtime = pytest.importorskip("lupa.lua54").LuaRuntime(register_eval=False, register_builtins=False)
    g = runtime.globals()
    original_io = g.io
    runtime.execute(MOCK)
    g.io = original_io
    path = tmp_path / "offline sample" / FRAME
    path.parent.mkdir(parents=True)
    runtime.execute(SCRIPT.read_text("utf-8"), name="@" + str(path.with_name("main.lua")))
    reader = wukong.Reader()
    reader.configure(tmp_path / "offline sample")
    g.epoch = int(time.time())
    g.step()
    raw = path.read_bytes()
    assert raw.endswith(b"\n") and raw.count(b"\n") == 1
    assert list(path.parent.iterdir()) == [path]
    assert kinds(reader.poll(1.0)) == ["state"]
    g.ms, g.world, g.cast = 1050, 10.05, 10516
    g.epoch = int(time.time())
    g.step()
    assert kinds(reader.poll(1.05)) == ["state", "fire"]
    g.unload()
    assert reader.poll(1.1) == [RESET]
