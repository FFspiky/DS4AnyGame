"""Isolated RE4 file protocol tests and optional execution of the actual Lua adapter."""

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from dsany import re4

LUA = Path(__file__).resolve().parents[1] / "adapters/re4/DS4AnyGame_RE4.lua"
EPOCH = 1800000000
RESET = {"game": "re4", "event": "reset"}


def frame(seq=1, **values):
    f = dict(
        schema=1,
        game="re4",
        session="a",
        seq=seq,
        segment=1,
        active=True,
        tick=1000 + 50 * seq,
        sent=EPOCH,
    )
    if values.get("active", True):
        f.update(weapon_id=4000, aim=True, block=0, ammo=10, fire=0, reload=0, hit=0, loss=0.0)
    return {**f, **values}


def kinds(events):
    assert all(e["game"] == "re4" for e in events)
    return [e["event"] for e in events]


class Feed:
    def __init__(self, root):
        self.root = root
        self.path = root / re4.FRAME_RELATIVE
        self.reader = re4.RE4Reader()
        self.reader.configure(root)
        self.wall = EPOCH + 0.5
        self.now = 1.0

    def put(self, data, age=0.0):
        self.wall += 0.001
        self.path.parent.mkdir(parents=True, exist_ok=True)
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.path.write_bytes(raw)
        os.utime(self.path, (self.wall, self.wall - age))

    def poll(self, delta=0.05):
        self.now += delta
        return self.reader.poll(self.now)

    def send(self, data, age=0.0):
        self.put(data, age)
        return self.poll()


@pytest.fixture
def feed(tmp_path, monkeypatch):
    obj = Feed(tmp_path)
    monkeypatch.setattr(re4, "time", SimpleNamespace(time=lambda: obj.wall))
    return obj


def test_no_io_on_configure_and_clear_on_disable(feed):
    assert not feed.path.parent.exists()
    assert feed.poll() == []
    assert not feed.path.parent.exists()
    assert kinds(feed.send(frame(fire=1050, hit=1040, loss=0.1))) == ["state"]
    feed.reader.configure(str(feed.root))
    assert feed.poll() == []
    feed.reader.configure(None)
    feed.reader.configure(None)
    assert feed.poll() == [RESET]
    assert feed.poll() == []
    feed.reader.configure(feed.root)
    assert feed.poll() == []  # still the identical file
    assert kinds(feed.send(frame(2, fire=1100))) == ["state"]
    feed.reader.configure(feed.root / "other")
    assert feed.poll() == [RESET]
    assert feed.path.is_file()


@pytest.mark.parametrize(
    ("model", "name"),
    [
        (4001, "pistol"),
        (4102, "shotgun"),
        (4200, "smg"),
        (4402, "rifle"),
        (4500, "revolver"),
        (4501, "pistol"),
        (4900, "gun"),
        (6104, "smg"),
        (5000, "unarmed"),
        (0, "unarmed"),
        (7890, "unarmed"),
    ],
)
def test_weapon_classes(feed, model, name):
    (event,) = feed.send(frame(weapon_id=model))
    assert event["weapon"] == name and event["aim"] == int(name != "unarmed")
    events = feed.send(frame(2, weapon_id=model, fire=1100))
    assert ("fire" in kinds(events)) == (name != "unarmed")


def test_two_layers_skipped_poll_and_no_repeat(feed):
    feed.send(frame())
    events = feed.send(frame(3, fire=1100, hit=1150, loss=0.25))
    assert kinds(events) == ["state", "fire", "damage"]
    for e in events[1:]:
        assert 0 < e["intensity"] <= 1 and 10 <= e["duration_ms"] <= 1000
    assert feed.poll() == []
    assert kinds(feed.send(frame(4, fire=1100, hit=1150, loss=0.25))) == ["state"]
    assert kinds(feed.send(frame(6, fire=1250, reload=1300))) == ["state", "reload"]
    assert kinds(feed.send(frame(7, weapon_id=4200, fire=1350))) == ["state"]
    assert kinds(feed.send(frame(8, block=1))) == ["block"]
    assert feed.send(frame(9, block=2))[0]["intensity"] == 1
    assert kinds(feed.send(frame(10))) == ["state"]


def test_menu_session_replay_and_gaps(feed):
    feed.send(frame())
    assert feed.send(frame(2, active=False)) == [RESET]
    assert feed.send(frame(3, active=False)) == []
    assert feed.send(frame(2, fire=1100)) == []
    assert kinds(feed.send(frame(4, segment=2, fire=1200))) == ["state"]
    assert kinds(feed.send(frame(6, segment=3, fire=1300))) == ["reset", "state"]
    assert feed.send(frame(7, segment=2)) == []
    assert kinds(feed.send(frame(1, session="b", fire=1050))) == ["reset", "state"]
    assert feed.send(frame(10, session="a", segment=3, fire=1500)) == []
    assert feed.send(frame(2, session="b", tick=900)) == []
    assert kinds(feed.send(frame(9, session="b", fire=1450))) == ["reset", "state"]
    feed.path.unlink()
    assert feed.poll() == [RESET]
    assert feed.poll() == []


def test_freshness_and_expiry_not_extended_by_touch(feed):
    assert feed.send(frame(), age=0.9) == []
    assert feed.send(frame(), age=-1) == []
    assert feed.send(frame(sent=EPOCH - 5)) == []
    assert feed.send(frame(sent=EPOCH + 1)) == []
    assert kinds(feed.send(frame())) == ["state"]
    assert kinds(feed.send(frame(2, fire=1100), age=0.225)) == ["state"]
    assert feed.send(frame(2, fire=1100)) == []
    assert feed.poll(0.14) == [RESET]
    assert feed.poll(1) == []
    assert feed.send(frame(2, fire=1100)) == []
    assert kinds(feed.send(frame(3, fire=1150))) == ["state"]
    assert feed.poll(re4.FRESH_SECONDS + 0.01) == [RESET]
    assert feed.poll() == []


@pytest.mark.parametrize(
    "bad",
    [
        b"",
        b"{",
        bytes([255]),
        b"[" * 1500,
        b" " * 2049,
        b"[]",
        json.dumps(frame(2)).replace("{", '{"seq":2,', 1).encode(),
        frame(2, game="other"),
        frame(2, active=1),
        frame(2, loss=float("nan")),
        frame(2, schema=True),
        frame(2, segment=-1),
        frame(2, weapon_id=True),
        frame(2, ammo=-1),
        frame(2, aim=1),
        frame(2, block=3),
        frame(2, hit=1100),
        frame(2, fire=1101),
        frame(2, session=[]),
        frame(2, extra="bad"),
    ],
)
def test_bad_or_partial_file_never_renews(feed, bad):
    feed.send(frame())
    assert feed.send(bad) == []
    assert feed.poll(0.41) == [RESET]
    assert kinds(feed.send(frame(2, fire=1100))) == ["state"]


def test_malformed_read_can_retry_same_sequence(feed):
    feed.send(frame())
    assert not feed.send(b'{"game":"re4"')
    assert kinds(feed.send(frame(2, fire=1100))) == ["state", "fire"]


def test_event_contract_and_in_memory_effects(feed):
    from dsany.events import SemanticEffects, decode_event

    effects = SemanticEffects()
    for packet in (
        frame(),
        frame(2, fire=1100, hit=1100, loss=0.1),
        frame(3, reload=1150),
        frame(4, block=1),
        frame(5),
        frame(6, active=False),
    ):
        events = feed.send(packet)
        assert events
        for event in events:
            normalized = decode_event(json.dumps(event).encode())
            assert all(normalized[k] == value for k, value in event.items())
            effects.accept(event, feed.now)
        if packet["seq"] == 2:
            assert effects.pulses.keys() == {"action", "impact"}
        assert effects.active(feed.now) == packet["active"]
        assert (effects.render(feed.now) is not None) == packet["active"]


# No REFramework runtime is loaded. Only the documented read API, clock and
# JSON sink below are visible to the script. Every object and sample is fake.
MOCK = """
ms, game, fail_save, no_item, simple = 1000, "re4", false, false, false
os = { clock = function() return (ms + 0.01) / 1000 end, time = function() return epoch end }
reframework = { get_game_name = function() return game end }
re = {
    on_frame = function(fn) step = fn end,
    on_script_reset = function(fn) stop = fn end
}
json = {dump_file = function(path, value, indent)
    if fail_save then return false end
    return save(path, value, indent)
end}
local function get(self, name, ...)
    if name == "getComponent(System.Type)" then
        if (...) == "chainsaw.PlayerEquipment" then return equipment end
    end
    if self[name] == nil then error("missing getter " .. name) end
    return self[name]
end
local function object(t) t.call = get; return t end
ammo = object({get_CurrentAmmoCount = 12})
inventory = object({["getEquippedWeapon()"] = ammo})
function inventory:get_type_definition()
    if no_item then error("no inventory API") end
    return {get_method = function(_, name)
        if simple then return nil end
        if name == "getEquippedWeapon(chainsaw.EquipType)" then
            return {call = function(_, obj, slot)
                if obj == inventory and slot == 0 then return ammo end
            end}
        end
    end}
end
equipment = object({["get_EquipWeaponID()"] = 4000, get_IsEquipGun = true,
                    get_InventoryController = inventory})
hp = object({get_CurrentHitPoint = 900, get_DefaultHitPoint = 1000})
head = object({get_Name = "synthetic"})
player = object({
    get_HitPoint = hp, get_HeadGameObject = head, get_CurrentStageID = 1,
    get_IsHolding = true, get_IsAiming = false, get_IsShooting = false,
    get_IsShootDryFire = false, get_IsWeaponChanging = false, get_IsReloading = false,
    get_IsBigParry = false, get_IsParry = false, get_IsRestrictionAll = false,
    get_IsTalkActing = false, get_IsEventLocked = false
})
windows = object({get_CurrActiveInputevel = 0})
gui = object({get_IsPlayingEvent = false, get_GuiOpenCloseData = windows})
pause = object({["isPaused()"] = false})
manager = object({getPlayerContextRef = player})
local singletons = {["chainsaw.CharacterManager"] = manager, ["chainsaw.GuiManager"] = gui,
                    ["share.PauseManager"] = pause}
sdk = {
    get_managed_singleton = function(name) return singletons[name] end,
    typeof = function(name) return name end,
    find_type_definition = function(name)
        if name == "chainsaw.EquipType" then
            return {get_field = function(_, key)
                if key == "Main" then return {get_data = function() return 0 end} end
            end}
        end
    end
}
"""


def make_script(feed, game="re4"):
    runtime = pytest.importorskip("lupa.lua54").LuaRuntime(register_eval=False, register_builtins=False)
    lua = runtime.globals()
    frames = []

    def save(path, data, indent):
        packet = dict(data.items())
        frames.append((path, packet, indent))
        feed.put(packet)
        return True

    lua.epoch, lua.save = EPOCH, save
    runtime.execute(MOCK)
    lua.game = game
    runtime.execute(LUA.read_text(encoding="utf-8"))
    return lua, frames


@pytest.fixture
def script(feed):
    lua, frames = make_script(feed)

    def step(delta=50):
        lua.ms += delta
        lua.step()
        return feed.poll(delta / 1000)

    return lua, frames, step


def test_lua_only_re4_and_throttle(feed):
    other, frames = make_script(feed, "re2")
    assert other.step is None and not frames
    lua, frames = make_script(feed)
    for ms in range(1000, 2000):
        lua.ms = ms
        lua.step()
    assert len(frames) == 25
    for i, (path, f, indent) in enumerate(frames):
        assert path == re4.FRAME_RELATIVE.name and indent == -1
        assert f["seq"] == i + 1 and f["tick"] == 1000 + 40 * i
        assert f["ammo"] == 12 and "life" not in f and "character" not in f
        assert len(json.dumps(f)) < 512
        re4._decode(json.dumps(f).encode())
    lua.stop()
    assert len(frames) == 25  # within the 40 ms write budget


def test_lua_live_rounds_reload_and_independent_damage(script):
    lua, frames, step = script
    assert kinds(step()) == ["state"]
    lua.player.get_IsShooting = True
    lua.ammo.get_CurrentAmmoCount = 11
    lua.hp.get_CurrentHitPoint = 720
    assert kinds(step()) == ["state", "fire", "damage"]
    assert frames[-1][1]["loss"] == pytest.approx(0.18)
    assert kinds(step()) == ["state"]
    lua.ammo.get_CurrentAmmoCount = 9
    assert kinds(step()) == ["state", "fire"]
    lua.player.get_IsShooting = False
    lua.player.get_IsReloading = True
    assert kinds(step()) == ["state", "reload"]
    lua.ammo.get_CurrentAmmoCount = 12
    assert kinds(step()) == ["state"]
    lua.player.get_IsReloading = False
    lua.hp.get_CurrentHitPoint = 900
    lua.ammo.get_CurrentAmmoCount = 13
    assert kinds(step()) == ["state"]
    lua.player.get_IsParry = True
    assert kinds(step()) == ["block"]
    lua.player.get_IsBigParry = True
    assert step()[0]["intensity"] == 1.0
    lua.player.get_IsBigParry = lua.player.get_IsParry = False
    assert kinds(step()) == ["state"]


def test_lua_switching_dry_fire_and_missing_inventory(script):
    lua, frames, step = script
    lua.simple = True
    step()
    assert frames[-1][1]["ammo"] == 12
    lua.equipment["get_EquipWeaponID()"] = 4100
    lua.ammo.get_CurrentAmmoCount = 4
    assert kinds(step()) == ["state"]
    lua.player.get_IsWeaponChanging = True
    assert step()[0]["weapon"] == "unarmed"
    lua.player.get_IsWeaponChanging = False
    lua.ammo.get_CurrentAmmoCount = 1
    assert kinds(step()) == ["state"]
    lua.player.get_IsShootDryFire = True
    lua.ammo.get_CurrentAmmoCount = 0
    assert kinds(step()) == ["state"]
    lua.no_item = True
    assert kinds(step()) == ["state"] and "ammo" not in frames[-1][1]
    lua.player.get_IsShooting = True
    assert kinds(step()) == ["state"]
    lua.player.get_IsShooting = False
    lua.player.get_IsShootDryFire = False
    step()
    lua.player.get_IsShooting = True
    assert kinds(step()) == ["state", "fire"]
    assert kinds(step()) == ["state"]
    lua.player.get_IsShootDryFire = None
    lua.player.get_IsShooting = False
    step()
    lua.player.get_IsShooting = True
    assert kinds(step()) == ["state"]


@pytest.mark.parametrize(
    ("obj", "field", "value"),
    [
        ("windows", "get_CurrActiveInputevel", 1),
        ("pause", "isPaused()", True),
        ("gui", "get_IsPlayingEvent", True),
        ("gui", "get_GuiOpenCloseData", None),
        ("player", "get_IsEventLocked", True),
        ("player", "get_IsRestrictionAll", True),
        ("manager", "getPlayerContextRef", None),
        ("hp", "get_CurrentHitPoint", 0),
    ],
)
def test_lua_menu_death_and_missing_api(script, obj, field, value):
    lua, frames, step = script
    step()
    original = lua[obj][field]
    lua[obj][field] = value
    assert step() == [RESET]
    assert not step() and len(frames) == 2
    lua[obj][field] = original
    lua.hp.get_CurrentHitPoint = 400
    lua.ammo.get_CurrentAmmoCount = 7
    assert kinds(step()) == ["state"]


def test_lua_missed_pause_failed_write_stage_and_stop(script, feed):
    lua, frames, step = script
    step()
    lua.windows.get_CurrActiveInputevel = 1
    lua.ms += 50
    lua.step()  # menu packet overwritten before the next poll
    lua.windows.get_CurrActiveInputevel = 0
    lua.ammo.get_CurrentAmmoCount = 7
    assert kinds(step()) == ["reset", "state"]
    lua.player.get_CurrentStageID = 2
    lua.hp.get_CurrentHitPoint = 400
    assert kinds(step()) == ["reset", "state"]
    lua.head.get_Name = "replacement"
    assert kinds(step()) == ["reset", "state"]
    lua.ammo.get_CurrentAmmoCount = 5
    assert kinds(step(300)) == ["reset", "state"]
    lua.fail_save = True
    lua.ammo.get_CurrentAmmoCount = 4
    assert not step()
    lua.fail_save = False
    assert kinds(step()) == ["state", "fire"]
    lua.ms += 50
    lua.stop()
    assert not frames[-1][1]["active"]
    assert feed.poll() == [RESET]
