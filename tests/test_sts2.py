"""Native STS2 observer replayed against synthetic inputs, with no game loaded."""

import json
import os
import runpy
import socket
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from types import SimpleNamespace

import pytest

from dsany.events import SemanticEffects, decode_event
from dsany.protocol import OFF
from dsany.receivers import PORTS, Receivers

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "scripts/build-sts2.py"
WORK = ROOT / "build/sts2"

# Hand-written event publishers. No game code, account, file, port or scene data.
HARNESS = r"""
#if !STS2_REPLAY
#error Expected test-only transport
#endif
using System;
using System.Collections.Generic;
using System.Globalization;
using Godot;
using MegaCrit.Sts2.Core.Combat;
using MegaCrit.Sts2.Core.Combat.History;
using MegaCrit.Sts2.Core.Combat.History.Entries;
using MegaCrit.Sts2.Core.Entities.Cards;
using MegaCrit.Sts2.Core.Entities.Players;
using MegaCrit.Sts2.Core.Modding;
using MegaCrit.Sts2.Core.Multiplayer.Game;
using MegaCrit.Sts2.Core.Nodes;
using MegaCrit.Sts2.Core.Rooms;
using MegaCrit.Sts2.Core.Runs;

namespace Godot {
    public static class Time { public static ulong Now; public static ulong GetTicksMsec() => Now; }
    public class SceneTree {
        public event Action ProcessFrame, TreeExiting;
        public SceneTree Root => this;
        public bool Paused, focus = true;
        public bool HasFocus() => focus;
        public void Step() => ProcessFrame?.Invoke();
        public void Exit() => TreeExiting?.Invoke();
        public bool Leaked => ProcessFrame != null || TreeExiting != null;
    }
    public static class Engine {
        public static SceneTree tree = new SceneTree();
        public static object GetMainLoop() => tree;
    }
}
namespace MegaCrit.Sts2.Core {
    namespace Modding {
        public class ModInitializerAttribute : Attribute { public ModInitializerAttribute(string name) {} }
        public static class ModHelper {
            public static string version = "v0.115.0";
            public static string GetGameVersion() => version;
        }
    }
    namespace Multiplayer.Game {
        public enum NetGameType { None, Singleplayer, Host, Client, Replay }
        public class Service { public NetGameType Type = NetGameType.Singleplayer; }
    }
    namespace Context {
        public static class LocalContext { public static bool IsMe(Player player) => player.local; }
    }
    namespace Nodes {
        public class NGame {
            public static NGame Instance = new NGame();
            public NGame CurrentRunNode, Transition, GlobalUi, CapstoneContainer, Overlays, MapScreen;
            public object CombatRoom = new object(), CurrentCapstoneScreen;
            public bool InTransition, IsOpen;
            public int ScreenCount;
            public NGame() { CurrentRunNode = Transition = GlobalUi = CapstoneContainer = Overlays = MapScreen = this; }
        }
    }
    namespace Runs {
        public class RunManager {
            public static RunManager Instance = new RunManager();
            public bool IsInProgress = true, IsPaused, IsCleaningUp, HasRunEnded, IsAbandoned, IsGameOver, IsChangingRooms;
            public Service NetService = new Service();
        }
    }
    namespace Rooms { public class CombatRoom { public CombatState CombatState; } }
    namespace Entities.Players {
        public class Creature {
            public CombatState CombatState;
            public bool IsMonster, IsDead;
            public int MaxHp = 100;
        }
        public class Player {
            public bool local = true;
            public Creature Creature = new Creature();
            public int TurnNumber = 1;
            public Player PlayerCombatState => this;
        }
    }
    namespace Entities.Cards {
        public enum CardType { Attack, Power, Skill, Curse }
        public class Play {
            public Player Player;
            public Play Card => this;
            public CardType Type;
            public bool IsAutoPlay, IsFirstInSeries = true;
        }
    }
    namespace Combat {
        public enum CombatSide { None, Player, Enemy }
        public class CombatState {
            public CombatSide CurrentSide;
            public CombatState RunState => this;
            public object CurrentRoom;
            public int RoundNumber = 1;
            public List<Player> Players = new List<Player>();
            public bool live = true;
            public bool IsLiveCombat() => live;
        }
        public class CombatManager {
            public static CombatManager Instance = new CombatManager();
            public CombatHistory History = new CombatHistory();
            public event Action<CombatState> CombatBegan, TurnStarted;
            public event Action<CombatRoom> CombatEnded;
            public bool IsInProgress, IsOverOrEnding, IsPaused;
            public void Begin(CombatState state) { IsInProgress = true; CombatBegan?.Invoke(state); }
            public void End() { IsInProgress = false; CombatEnded?.Invoke(null); }
            public void Turn(CombatState state) => TurnStarted?.Invoke(state);
            public bool Leaked => CombatBegan != null || CombatEnded != null || TurnStarted != null;
        }
        namespace History {
            public class CombatHistoryEntry {}
            public class CombatHistory {
                public event Action Changed;
                public bool Leaked => Changed != null;
                public List<CombatHistoryEntry> rows = new List<CombatHistoryEntry>();
                public bool iterator;
                public IEnumerable<CombatHistoryEntry> Entries => iterator ? Enumerate() : rows;
                private IEnumerable<CombatHistoryEntry> Enumerate() { foreach(var e in rows) yield return e; }
                public void Add(CombatHistoryEntry e) { rows.Add(e); Changed?.Invoke(); }
                public void Repeat() => Changed?.Invoke();
            }
            namespace Entries {
                public class CardPlayStartedEntry : CombatHistoryEntry { public Play CardPlay; }
                public class BlockGainedEntry : CombatHistoryEntry { public Creature Receiver; public int Amount; }
                public class DamageReceivedEntry : CombatHistoryEntry {
                    public Creature Receiver, Dealer;
                    public int BlockedDamage, UnblockedDamage;
                    public DamageReceivedEntry Result => this;
                }
            }
        }
    }
}
namespace DS4AnyGame.Sts2 {
    internal static class Replay {
        internal static int Port;
        static Player player = new Player();
        static Player stranger = new Player {local = false};
        static Creature enemy = new Creature {IsMonster = true};
        static CombatState state = new CombatState();
        static CombatManager manager = CombatManager.Instance;
        static CombatHistory history = manager.History;
        static void Command(string instruction) {
            var run = RunManager.Instance;
            var game = NGame.Instance;
            string[] fields = instruction.Split('=');
            string op = fields[0];
            int number = fields.Length < 2 ? 1 : int.Parse(fields[1]);
            switch (op) {
                case "begin": manager.Begin(state); break;
                case "end": manager.End(); break;
                case "quit": Engine.tree.Exit(); break;
                case "wrongVersion": ModHelper.version = "v0.1.0"; break;
                case "iterator": history.iterator = true; break;
                case "clear": history.rows.Clear(); history.Repeat(); break;
                case "repeat": history.Repeat(); break;
                case "again": history.Add(history.rows[history.rows.Count-1]); break;
                case "attack": case "skill": case "power": case "other": case "auto": case "replay":
                    history.Add(new CardPlayStartedEntry {CardPlay = new Play {
                        Player = op=="other" ? stranger : player, IsFirstInSeries = op!="replay",
                        IsAutoPlay = op=="auto", Type=op=="skill" ? CardType.Skill :
                                               op=="power" ? CardType.Power : CardType.Attack }});
                    break;
                case "block": case "petblock":
                    history.Add(new BlockGainedEntry {
                        Receiver=op=="block" ? player.Creature : stranger.Creature, Amount=number});
                    break;
                case "hurt": case "absorbed": case "hit": case "pet": case "proc":
                    history.Add(new DamageReceivedEntry {
                        Receiver = op=="pet" ? stranger.Creature : op=="hit" || op=="proc" ? enemy : player.Creature,
                        Dealer = op=="hit" ? player.Creature : enemy,
                        UnblockedDamage = op=="absorbed" ? 0 : number,
                        BlockedDamage = op=="absorbed" ? number : 0});
                    break;
                case "mine": case "enemy":
                    state.CurrentSide = op=="mine" ? CombatSide.Player : CombatSide.Enemy;
                    if(op=="mine") player.TurnNumber=number; else state.RoundNumber=number;
                    manager.Turn(state); break;
                case "remote": player.local=false; break;
                case "two": state.Players.Add(stranger); break;
                case "host": run.NetService.Type=NetGameType.Host; break;
                case "client": run.NetService.Type=NetGameType.Client; break;
                case "recording": run.NetService.Type=NetGameType.Replay; break;
                case "unknown": run.NetService.Type=NetGameType.None; break;
                case "missing": run.NetService=null; break;
                case "inactive": state.live=false; break;
                case "dead": player.Creature.IsDead=true; break;
                case "detached": player.Creature.CombatState=null; break;
                case "cleanup": run.IsCleaningUp=true; break;
                case "lost": run.IsGameOver=true; break;
                case "ending": manager.IsOverOrEnding=true; break;
                case "pause": run.IsPaused=true; break;
                case "paused": manager.IsPaused=true; break;
                case "map": game.IsOpen=true; break;
                case "screen": game.CurrentCapstoneScreen=new object(); break;
                case "overlay": game.ScreenCount=1; break;
                case "settings": Engine.tree.Paused=true; break;
                case "menu": game.CurrentRunNode=null; break;
                case "transition": game.InTransition=true; break;
                case "nofocus": Engine.tree.focus=false; break;
                case "room": state.CurrentRoom=null; break;
                case "resume": run.IsPaused=false; break;
                default: throw new Exception(instruction);
            }
        }
        public static void Main(string[] args) {
            Port=int.Parse(args[0]);
            if (Port < 1024 || Port > 65535 || Port == 26761) throw new Exception("test port");
            CultureInfo.CurrentCulture=CultureInfo.GetCultureInfo("fr-FR");
            state.Players.Add(player);
            state.CurrentRoom=new CombatRoom {CombatState=state};
            player.Creature.CombatState=state;
            CombatMod.Initialize();
            CombatMod.Initialize();
            Engine.tree.Step();
            string line;
            while ((line=Console.ReadLine())!=null) {
                string[] cmds=line.Split(' ');
                Time.Now=ulong.Parse(cmds[0]);
                for(int i=1;i<cmds.Length;i++) Command(cmds[i]);
                Engine.tree.Step();
            }
            Engine.tree.Exit();
            if(manager.Leaked || history.Leaked || Engine.tree.Leaked) throw new Exception("subscription leak");
        }
    }
}
"""


def test_release_static():
    pytest.importorskip("pefile")
    subprocess.run([sys.executable, "-B", BUILD, "--check"], cwd=ROOT, check=True, timeout=15)


@pytest.fixture(scope="module")
def replay():
    if os.name != "nt":
        pytest.skip("Requires desktop Windows Roslyn")
    build = runpy.run_path(str(BUILD))
    try:
        compiler = build["compiler"]()
    except SystemExit as exc:
        pytest.skip(str(exc))
    WORK.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=WORK, prefix="test-") as folder:
        harness = Path(folder) / "Replay.cs"
        harness.write_text(HARNESS, encoding="utf-8")
        exe = harness.with_suffix(".exe")
        build["compile_cs"](
            compiler,
            exe,
            ["/target:exe", "/define:STS2_REPLAY", "/reference:System.dll", "/reference:System.Core.dll"],
            [*build["FILES"], harness],
        )

        def run(*frames):
            engine = SimpleNamespace(
                mode="studio", enabled=True, active_adapter="sts2", restrict_sources=True,
                lock=Lock(), semantic=SemanticEffects(),
            )
            target = Receivers(engine)
            source = target.sources["events"]
            results = []
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
                assert port != PORTS["events"] == 26761
                sock.settimeout(0.025)
                subprocess.run(
                    [exe, str(port)], cwd=folder, input="\n".join(frames).encode("ascii"),
                    timeout=10, check=True,
                )
                while True:
                    try:
                        raw, (host, _) = sock.recvfrom(8192)
                    except TimeoutError:
                        break
                    assert host == "127.0.0.1" and len(raw) < 180
                    assert set(json.loads(raw)) == {
                        "game", "event", "weapon", "intensity", "duration_ms", "side"
                    }
                    event = decode_event(raw)
                    assert event["game"] == "sts2"
                    target.receive("events", raw, source)
                    results.append(event)
            assert source["packets"] == len(results) and not source["rejected"]
            assert engine.semantic.game is None
            return results

        yield run


def kinds(events):
    return [e["event"] for e in events]


@pytest.mark.parametrize("source", ["0 begin", "0 iterator begin"])
def test_manual_card_once_per_play(replay, source):
    events = replay(
        source, "10 attack again repeat replay auto other", "20 skill power",
        "30 clear attack", "50 end", "55 attack",
    )
    assert kinds(events) == ["melee"] * 4 + ["reset"]
    assert [e["weapon"] for e in events[:3]] == ["card_attack", "card_skill", "card_power"]
    assert events[0]["intensity"] > events[1]["intensity"]


def test_history_baseline_and_no_resume_burst(replay):
    events = replay(
        "0 power begin repeat", "5 block=10", "10 pause", "20 hurt=45 attack",
        "30 resume repeat", "40 skill", "50 end", "60 begin repeat", "70 quit",
    )
    assert kinds(events) == ["block", "reset", "melee", "reset"]
    assert events[2]["weapon"] == "card_skill"


def test_turn_side_and_extra_player_turns(replay):
    events = replay("0 begin", "10 mine mine", "20 mine=2", "30 enemy enemy", "40 mine=3", "50 end")
    assert kinds(events) == ["footstep"] * 4 + ["reset"]
    assert [e["side"] for e in events[:-1]] == ["right", "right", "left", "right"]
    assert events[2]["weapon"] == "turn_enemy"


def test_block_release_does_not_cut_damage(replay):
    events = replay("0 begin", "10 skill block=8", "110 block=20", "190", "289 hurt=4", "290", "600")
    assert kinds(events) == ["melee", "block", "block", "damage", "state", "reset"]
    assert events[2]["intensity"] > events[1]["intensity"]
    assert (events[2]["side"], events[2]["duration_ms"]) == ("left", 180)
    assert events[3]["weapon"] == "hp_loss" and events[4]["weapon"] == ""

    # Deliver the guard late so it is still active when state arrives.
    # At the nominal end time natural expiry would hide an ignored release packet.
    fx = SemanticEffects()
    damage_only = SemanticEffects()
    fx.accept(events[2], 5)
    fx.accept(events[3], 5.075)
    damage_only.accept(events[3], 5.075)
    assert fx.render(5.1).amplitude_l > damage_only.render(5.1).amplitude_l
    fx.accept(events[4], 5.1)
    for now in (5.1, 5.15, 5.23):
        pulse = fx.render(now)
        assert pulse == damage_only.render(now)
        assert pulse.left == pulse.right == OFF
        assert pulse.amplitude_l > 0 and pulse.amplitude_r > 0
        assert "失去生命" in pulse.label
    assert not fx.active(5.232)


@pytest.mark.parametrize(
    "kind, tag, duration, limit",
    [
        ("block", "block_gain", 180, 180),
        ("impact", "blocked", 94, 94),
        ("block", "block_gain", 1000, 300),
    ],
)
def test_guard_expires_on_left_grip_without_release(kind, tag, duration, limit):
    # A lost state/reset datagram must not extend a guard to the transport TTL.
    packet = {
        "game": "sts2", "event": kind, "weapon": tag, "duration_ms": duration, "side": "left",
    }
    fx = SemanticEffects()
    fx.accept(decode_event(json.dumps(packet).encode()), 0)
    assert not fx.snapshot(0)["state"]
    end = limit / 1000
    for now in (0, end * 0.56, end - 0.001):
        pulse = fx.render(now)
        assert pulse.left == pulse.right == OFF
        assert pulse.amplitude_l > 0 and pulse.amplitude_r == 0
    if tag == "block_gain":
        second = fx.render(end * 0.56).amplitude_l
        assert fx.render(0).amplitude_l > second > fx.render(end * 0.3).amplitude_l
    for now in (end, 0.5, 1.49):
        assert not fx.active(now)
        idle = fx.render(now)
        assert idle.left == idle.right == OFF
        assert idle.amplitude_l == idle.amplitude_r == 0
    assert fx.render(1.5) is None


def test_card_turn_and_hit_packets_only_drive_grips(replay):
    events = replay("0 begin", "1 mine attack skill power enemy", "10 hit=6 absorbed=4", "20 end")
    assert [e["weapon"] for e in events[:-1]] == [
        "turn_player", "card_attack", "card_skill", "card_power", "turn_enemy", "enemy_hit", "blocked"
    ]
    for event in events[:-1]:
        fx = SemanticEffects()
        fx.accept(event, 0)
        pulse = fx.render(0)
        assert pulse.left == pulse.right == OFF
        assert (pulse.amplitude_l > 0) == (event["side"] != "right")
        assert (pulse.amplitude_r > 0) == (event["side"] != "left")
        assert not fx.active(event["duration_ms"] / 1000)


def test_damage_target_and_impact_priority(replay):
    events = replay(
        "0 begin", "5 petblock=2 pet=4 proc=9 block=0 hurt=0",
        "10 absorbed=6", "20 hurt=25 hit=12 absorbed=3", "200 hit=7", "240 hurt=500",
    )
    assert kinds(events) == ["impact", "damage", "impact", "damage", "reset"]
    assert [e["weapon"] for e in events[:-1]] == ["blocked", "hp_loss", "enemy_hit", "hp_loss"]
    assert events[0]["side"] == "left" and events[2]["side"] == "right"
    assert events[1]["intensity"] == 0.61 and events[3]["intensity"] == 1


@pytest.mark.parametrize(
    "gate", "host client unknown missing recording two remote inactive wrongVersion".split()
)
def test_not_a_supported_local_combat(replay, gate):
    assert not replay(f"0 {gate} begin", "10 mine attack block=8 hurt=10", "20 end")


@pytest.mark.parametrize(
    "gate",
    (
        "end quit dead detached cleanup lost ending inactive host client recording remote two "
        "pause paused map screen overlay settings menu transition nofocus room"
    ).split(),
)
def test_release_once_and_ignore_invalid_events(replay, gate):
    events = replay("0 begin", "10 block=8", f"20 {gate}", "40 attack hurt=4 mine", "800 repeat")
    assert kinds(events) == ["block", "reset"]
