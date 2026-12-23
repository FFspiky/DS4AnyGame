"""Compile the production C# sources against event doubles, without loading Unity."""

import json
import os
import runpy
import socket
import subprocess
import sys
from pathlib import Path
from threading import Lock
from types import SimpleNamespace

import pytest

from dsany.events import SemanticEffects, decode_event
from dsany.protocol import OFF
from dsany.receivers import PORTS, Receivers

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "scripts/build-hollowknight.py"
WORK = ROOT / ".research/hollowknight"

# Fake only the public members read by the plugin. This executable references
# neither the game nor the published Modding API. No production socket is used.
HARNESS = r"""
using System;
using System.Globalization;
using System.Threading;
using DS4AnyGame.HollowKnight;
using GlobalEnums;
using Modding;
using UnityEngine;

namespace UnityEngine
{
    public class Transform { public Transform parent; public bool IsChildOf(Transform t) => parent == t; }
    public class GameObject { public int layer; public bool activeInHierarchy; public Transform transform = new Transform(); }
    public class Collider2D { public GameObject gameObject = new GameObject(); }
    public static class Time { public static float unscaledTime, deltaTime; }
    public static class Application { public static bool isFocused = true; public static Action<bool> focusChanged; }
    public struct Vector2 { public float x,y; }
}
namespace GlobalEnums
{
    public enum AttackDirection { normal, upward, downward }
    public enum GameState { PLAYING, MAIN_MENU, CUTSCENE }
    public enum ActorStates { idle, hard_landing }
    public enum PhysLayers { TERRAIN=8, ENEMIES=11, PROJECTILES=12, GRASS=21, SOFT_TERRAIN=25 }
}
namespace Modding
{
    public abstract class Mod
    {
        protected Mod(string name) {}
        public abstract string GetVersion();
        public abstract void Initialize();
    }
    public interface ITogglableMod { void Unload(); }
    public static class ModHooks
    {
        public static Action HeroUpdateHook, BeforePlayerDeadHook, ApplicationQuitHook;
        public static Action<AttackDirection> AfterAttackHook;
        public static Action<Collider2D,GameObject> SlashHitHook;
        public static Func<int,int> SoulGainHook;
        public static Action<string> SceneChanged;

        public static void Check(bool active)
        {
            foreach (Delegate d in new Delegate[] { HeroUpdateHook, AfterAttackHook, SlashHitHook,
                     BeforePlayerDeadHook, ApplicationQuitHook, SoulGainHook, SceneChanged, Application.focusChanged })
                if ((d == null ? 0 : d.GetInvocationList().Length) != (active ? 1 : 0))
                    throw new Exception("Wrong subscription count");
        }
    }
}
public class GameManager
{
    public static GameManager UnsafeInstance = new GameManager();
    public GameState gameState;
    public bool isPaused, IsInSceneTransition;
}
public class PlayerData
{
    public int health = 5, healthBlue, MPCharge = 99, MPReserve, focusMP_amount = 33, blockerHits = 4;
    public bool equippedCharm_26, equippedCharm_5;
}
public class HeroControllerStates
{
    public bool dead, hazardDeath, hazardRespawning, isPaused, transitioning, facingRight, nailCharging,
                freezeCharge, focusing, casting, castRecoiling, spellQuake, superDashing, shadowDashing,
                backDashing, dashing, doubleJumping, wallJumping, jumping, onGround, bouncing,
                shroomBouncing, willHardLand;
}
public class HeroController
{
    public static HeroController SilentInstance = new HeroController();
    public HeroControllerStates cState = new HeroControllerStates();
    public PlayerData playerData = new PlayerData();
    public float NAIL_CHARGE_TIME_CHARM = .5f, NAIL_CHARGE_TIME_DEFAULT = 1, MAX_FALL_VELOCITY = 20;
    public float parryInvulnTimer;
    public Vector2 current_velocity;
    public bool dashingDown;
    public ActorStates hero_state;
    public Transform transform = new Transform();
    public GameObject artChargedEffect = new GameObject();
    public Action OnTakenDamage;
}
class Replay
{
    static void Main(string[] args)
    {
        Thread.CurrentThread.CurrentCulture = CultureInfo.GetCultureInfo("fr-FR");
        int port = int.Parse(args[0]);
        if (port == 26761 || port < 1024) throw new Exception("Use an ephemeral test port");
        var mod = new HollowKnightMod(new Loopback(port));
        mod.Initialize();
        mod.Initialize();
        ModHooks.Check(true);
        var gm = GameManager.UnsafeInstance;
        string line;
        while ((line = Console.ReadLine()) != null)
        {
            string[] words = line.Split(' ');
            bool Has(string name) => Array.IndexOf(words, name) >= 0;
            float now = int.Parse(words[0]) / 1000f;
            Time.deltaTime = now - Time.unscaledTime;
            Time.unscaledTime = now;
            if (Has("quit")) { ModHooks.ApplicationQuitHook(); ModHooks.Check(false); continue; }
            if (Has("off")) { mod.Unload(); mod.Unload(); ModHooks.Check(false); continue; }
            if (Has("on")) { mod.Initialize(); ModHooks.Check(true); }
            if (Has("blur") || Has("return"))
            {
                Application.isFocused = Has("return");
                Application.focusChanged?.Invoke(Application.isFocused);
                if (!Application.isFocused) continue;
            }
            if (Has("scene")) { ModHooks.SceneChanged("private-scene"); continue; }
            if (Has("death")) { ModHooks.BeforePlayerDeadHook(); continue; }
            var old = HeroController.SilentInstance;
            if (Has("new")) HeroController.SilentInstance = new HeroController();
            var h = HeroController.SilentInstance;
            var pd = h.playerData;
            var s = h.cState = new HeroControllerStates();
            gm.isPaused = Has("pause");
            gm.IsInSceneTransition = Has("transition");
            gm.gameState = Has("menu") ? GameState.MAIN_MENU : Has("cut") ? GameState.CUTSCENE : GameState.PLAYING;
            s.dead = Has("dead"); s.hazardDeath = Has("hazard"); s.hazardRespawning = Has("respawn");
            s.isPaused = Has("paused"); s.transitioning = Has("transit");
            s.onGround = !Has("air"); s.facingRight = !Has("left"); h.dashingDown = Has("down_dash");
            s.dashing = Has("dash"); s.shadowDashing = Has("shadow"); s.superDashing = Has("crystal");
            s.backDashing = Has("back"); s.jumping = Has("jump"); s.doubleJumping = Has("wings");
            s.wallJumping = Has("wall"); s.bouncing = Has("bounce"); s.shroomBouncing = Has("spring");
            h.current_velocity.y = Has("fall") ? -18 : 0;
            h.hero_state = Has("hard") ? ActorStates.hard_landing : ActorStates.idle;
            h.parryInvulnTimer = Has("parry") ? .12f : 0;
            s.casting = Has("cast"); s.castRecoiling = Has("recoil"); s.spellQuake = Has("quake");
            s.focusing = Has("focus"); s.nailCharging = Has("charge"); s.freezeCharge = Has("freeze");
            pd.equippedCharm_26 = Has("charm"); h.artChargedEffect.activeInHierarchy = Has("full");
            pd.equippedCharm_5 = Has("shell");
            foreach (string word in words)
            {
                string[] pair = word.Split('=');
                if (pair.Length != 2) continue;
                int n = int.Parse(pair[1]);
                switch (pair[0])
                {
                    case "hp": pd.health = n; break;
                    case "blue": pd.healthBlue = n; break;
                    case "mp": pd.MPCharge = n; break;
                    case "reserve": pd.MPReserve = n; break;
                    case "cost": pd.focusMP_amount = n; break;
                    case "blocks": pd.blockerHits = n; break;
                    case "soul":
                        if (ModHooks.SoulGainHook(n) != n) throw new Exception("SOUL changed");
                        break;
                    case "hit":
                        var owner = new GameObject();
                        if (!Has("foreign")) owner.transform.parent = h.transform;
                        var collider = new Collider2D();
                        collider.gameObject.layer = n;
                        ModHooks.SlashHitHook(collider, owner);
                        break;
                }
            }
            if (Has("hurt")) { h.OnTakenDamage?.Invoke(); h.OnTakenDamage?.Invoke(); }
            if (Has("slash")) ModHooks.AfterAttackHook(AttackDirection.normal);
            if (Has("up")) ModHooks.AfterAttackHook(AttackDirection.upward);
            if (Has("down")) ModHooks.AfterAttackHook(AttackDirection.downward);
            ModHooks.HeroUpdateHook?.Invoke();
            if (old != h && old.OnTakenDamage != null) throw new Exception("Old hero still subscribed");
        }
        mod.Unload();
        ModHooks.Check(false);
        if (HeroController.SilentInstance.OnTakenDamage != null) throw new Exception("Hero still subscribed");
    }
}
"""


@pytest.fixture(scope="module")
def replay():
    if os.name != "nt":
        pytest.skip("Native build test uses Windows desktop Roslyn")
    build = runpy.run_path(str(BUILD))
    try:
        compiler = build["find_compiler"]()
    except SystemExit as exc:
        pytest.skip(str(exc))
    WORK.mkdir(parents=True, exist_ok=True)
    harness = WORK / "Replay.cs"
    harness.write_text(HARNESS, encoding="utf-8")
    exe = WORK / "Replay.exe"
    build["compile_cs"](
        compiler,
        exe,
        ["/target:exe", "/reference:System.dll", "/reference:System.Core.dll"],
        [*build["FILES"], harness],
    )

    def run(*frames):
        engine = SimpleNamespace(enabled=True, mode="studio", lock=Lock(), semantic=SemanticEffects())
        receiver = Receivers(engine)
        source = receiver.sources["events"]
        events = []
        assert PORTS["events"] == 26761
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
            udp.bind(("127.0.0.1", 0))
            udp.settimeout(0.03)
            port = udp.getsockname()[1]
            assert port != PORTS["events"]
            subprocess.run(
                [exe, str(port)],
                input="\n".join(frames).encode("ascii"),
                check=True,
                cwd=WORK,
                timeout=10,
            )
            while True:
                try:
                    data, (sender, _) = udp.recvfrom(8192)
                except TimeoutError:
                    break
                assert sender == "127.0.0.1" and len(data) < 200
                assert b"private-scene" not in data
                receiver.receive("events", data, source)
                event = decode_event(data)
                assert event["game"] == "hollowknight"
                assert set(json.loads(data)) == {
                    "event",
                    "game",
                    "weapon",
                    "draw",
                    "side",
                    "intensity",
                    "duration_ms",
                }
                events.append(event)
        assert source["packets"] == len(events) and source["rejected"] == 0
        assert engine.semantic.game is None
        return events

    return run


def actions(events, kind):
    return [e["weapon"] for e in events if e["event"] == kind]


def test_real_managed_plugin():
    pytest.importorskip("pefile")
    subprocess.run([sys.executable, "-B", BUILD, "--check"], cwd=ROOT, check=True)


def test_three_slashes_and_contact_priority(replay):
    events = replay(
        "0",
        "40 slash left",
        "60 hit=8 hit=11 soul=11",
        "180 up",
        "220 hit=8",
        "360 down",
        "380 hit=11 foreign",
        "450 hit=9",
    )
    swings = [e for e in events if e["event"] == "melee"]
    assert [e["weapon"] for e in swings] == ["nail", "nail_up", "nail_down"]
    assert [e["side"] for e in swings] == ["left", "both", "both"]
    assert actions(events, "impact") == ["soul_hit", "terrain"]


def test_mask_loss_not_damage_attempt_or_healing(replay):
    events = replay(
        "0 hp=5 blue=2",
        "40 hurt",
        "90 hurt blue=1 hit=11",
        "100 hurt",
        "180 hp=3",
        "250 hp=5",
        "350 hp=1 hurt",
    )
    assert [e["intensity"] for e in events if e["event"] == "damage"] == [0.65, 0.88, 1]
    assert not actions(events, "impact")


def test_contact_layers_and_coalescing(replay):
    events = replay(
        "0",
        "50 hit=21",
        "115 hit=25",
        "200 hit=12",
        "260 hit=11",
        "270 hit=8",
        "390 soul=0",
        "460 soul=-3",
        "510 hit=20",
    )
    assert actions(events, "impact") == ["grass", "soft_terrain", "projectile_contact", "nail_contact"]


def test_charge_freeze_full_cancel_and_release_timeout(replay):
    events = replay("0", "80 charge", "330 charge", "500 charge freeze", "650 charge full", "660")
    assert [e["draw"] for e in events if e["event"] == "charge"] == pytest.approx(
        [0, 0.25, 0.25, 1], abs=0.001
    )
    assert [e["event"] for e in events[-2:]] == ["state", "reset"]
    assert not actions(events, "melee") and not actions(events, "fire")
    effects = SemanticEffects()
    effects.accept(events[-3], 1)
    assert effects.render(1.01).right != OFF
    assert not effects.active(2.51) and effects.render(2.51) is None
    effects.accept(events[-3], 4)
    effects.accept(events[-2], 4.01)
    assert effects.render(4.02).right == OFF and not effects.render(4.02).amplitude_r


def test_charm_uses_live_duration_and_no_replayed_swing(replay):
    events = replay(
        "0", "100 charge charm", "350 charge charm", "600 charge charm", "660 down", "665 down"
    )
    assert [e["draw"] for e in events if e["event"] == "charge"] == [0, 0.5, 1]
    assert actions(events, "melee") == ["nail_down"]


def test_parry_interrupts_and_restores_held_state(replay):
    events = replay(
        "0", "100 charge", "200 charge parry hit=11", "230 charge parry", "250 charge", "280"
    )
    assert actions(events, "block") == ["parry"]
    assert actions(events, "impact") == ["parry"]
    effects = SemanticEffects()
    for event in events:
        effects.accept(event, 2)
        if event["event"] == "block":
            assert effects.render(2.01).left != OFF and effects.render(2.01).right == OFF
    assert [e["event"] for e in events[-3:]] == ["charge", "state", "reset"]
    assert not effects.active(2.02)


def test_real_dash_edges_and_crystal_refresh(replay):
    events = replay(
        "0",
        "30 left dash",
        "60 left dash",
        "90",
        "160 shadow dash down_dash",
        "210 shadow",
        "240",
        "300 back",
        "335",
        "410 crystal",
        "500 crystal",
        "600 crystal",
        "635",
    )
    motion = [e for e in events if e["event"] == "footstep"]
    assert [e["weapon"] for e in motion] == [
        "dash",
        "shadow_dash",
        "back_dash",
        "crystal_dash",
        "crystal_glide",
    ]
    assert motion[0]["side"] == "left" and motion[1]["side"] == "both"
    assert not actions(events, "impact")


def test_jump_bounce_and_landing_strength(replay):
    events = replay(
        "0",
        "40 air jump",
        "110 air wall",
        "190 air wings",
        "260 air fall",
        "350",
        "450 air bounce",
        "520 air spring",
        "600 air fall",
        "650 hard",
    )
    assert actions(events, "footstep") == ["jump", "wall_jump", "wings", "land", "bounce", "spring"]
    assert actions(events, "impact") == ["hard_land"]


def test_spells_need_execution_evidence_and_deduplicate(replay):
    events = replay(
        "0",
        "20 cast",
        "60",
        "100 cast mp=66",
        "120 cast recoil mp=66",
        "200 recoil",
        "280",
        "350 recoil",
        "390",
        "450 air cast quake",
        "540 air quake fall",
        "640",
    )
    assert actions(events, "fire") == ["spell", "spell_recoil", "spell_quake"]
    assert actions(events, "impact") == ["quake_land"]


def test_focus_is_not_a_spell_and_uses_total_soul(replay):
    events = replay(
        "0 hp=4 reserve=20",
        "50 focus cast",
        "130 cast focus mp=82",
        "210 focus cast hp=5 mp=99 reserve=0",
        "245",
    )
    assert not actions(events, "fire")
    draws = [e["draw"] for e in events if e["event"] == "charge"]
    assert draws == pytest.approx([0, 17 / 33, 0], abs=0.002)
    assert actions(events, "impact") == ["focus_heal"]
    assert events[-2]["event"] == "state" and events[-2]["weapon"] == ""


@pytest.mark.parametrize(
    "mode",
    [
        "menu",
        "pause",
        "paused",
        "cut",
        "transition",
        "transit",
        "dead",
        "hazard",
        "respawn",
        "death",
        "scene",
    ],
)
def test_interrupt_and_resume_has_no_stale_effects(replay, mode):
    events = replay("0 charge", f"30 {mode}", "80 hp=2", "110 slash")
    assert [e["event"] for e in events] == ["charge", "reset", "state", "melee", "reset"]


def test_hero_replacement_long_frame_and_unload(replay):
    events = replay("0", "50 new hp=1", "800 hp=0", "900 off", "920", "1000 on", "1030 quit")
    assert [e["event"] for e in events] == ["state", "reset"] * 4
    assert not actions(events, "damage")


def test_foreground_loss_without_a_hero_update(replay):
    events = replay("0 charge", "50 blur", "70 slash", "90 return", "140 up")
    assert [e["event"] for e in events] == ["charge", "reset", "state", "melee", "reset"]
    assert actions(events, "melee") == ["nail_up"]


def test_shell_absorption_and_repair_are_distinct(replay):
    events = replay(
        "0 shell blocks=3",
        "50 shell focus",
        "120 shell blocks=2",
        "240 shell",
        "290 shell blocks=3",
        "350 shell focus",
        "390 shell blocks=2 hp=4",
    )
    assert actions(events, "block") == ["baldur_shell"]
    assert actions(events, "impact") == ["baldur_shell"]
    assert actions(events, "damage") == ["masks"]
    assert events[4]["event"] == "state" and not events[4]["weapon"]


def test_focus_custom_cost_and_zero_fallback(replay):
    events = replay("0", "50 focus cost=20 mp=89", "100", "140 focus cost=0 mp=78")
    assert [e["draw"] for e in events if e["event"] == "charge"] == pytest.approx([0.5, 0.333])
    assert not actions(events, "fire")


def test_spell_twister_threshold_and_one_frame_gap(replay):
    events = replay(
        "0",
        "50 cast mp=83",
        "100",
        "150 cast mp=59",
        "166",
        "183 recoil",
        "215",
        "330 cast",
        "360 cast mp=26",
    )
    assert actions(events, "fire") == ["spell", "spell"]


def test_final_charge_edge_is_not_throttled(replay):
    events = replay("0", "100 charge", "105 charge full", "110")
    assert [e["draw"] for e in events if e["event"] == "charge"] == [0, 1]
