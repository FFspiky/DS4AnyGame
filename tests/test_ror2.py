"""Offline replay. Compile the production sources with synthetic public API inputs only."""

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
BUILD = ROOT / "scripts/build-ror2.py"
WORK = ROOT / "build/ror2"

# No RoR2, Steam, BepInEx or Unity DLL is referenced by this executable. These
# stand-ins hold only the observations the plugin needs, with invented values.
STUBS = r"""
#if !ROR2_REPLAY
#error The test transport must be built for the ephemeral test port
#endif
using System;
using System.Collections.Generic;
using System.Globalization;
using EntityStates;
using EntityStates.Railgunner.Weapon;
using RoR2;
using UnityEngine;

namespace BepInEx {
    public class BepInPlugin : Attribute { public BepInPlugin(string a, string b, string c) {} }
    public class BepInProcess : Attribute { public BepInProcess(string s) {} }
    public class BaseUnityPlugin {
        public BaseUnityPlugin Logger => this;
        public void LogWarning(string message) { throw new Exception(message); }
    }
}
namespace UnityEngine {
    public class Object { public static implicit operator bool(Object o) => o != null; }
    public class Application { public static bool isFocused = true; }
    public class Time {
        public static double timeAsDouble, realtimeSinceStartupAsDouble;
        public static float timeScale = 1;
    }
}
namespace UnityEngine.SceneManagement {
    public struct Scene {}
    public static class SceneManager {
        public static event Action<Scene,Scene> activeSceneChanged;
        public static void Change() => activeSceneChanged?.Invoke(new Scene(), new Scene());
        public static bool Subscribed => activeSceneChanged != null;
    }
}
namespace UnityEngine.Networking {
    public class NetworkServer { public static bool active = true, localClientActive = true; }
}
namespace Facepunch.Steamworks {
    public class Client {
        public static Client Instance = new Client();
        public bool IsValid = true, IsLoggedOn;
    }
}
namespace RoR2.UI { public class PauseScreenController { public static bool pauseScreenUp; } }
namespace RoR2 {
    public static class RoR2Application {
        public static bool isLoading, isDedicatedServer, isInMultiPlayer, isInLocalMultiPlayer;
        public static bool isInSinglePlayer = true;
    }
    public class PauseManager { public static bool isPaused; }
    public class PlatformSystems { public static bool ShouldUseEpicOnlineSystems; }
    public class Run : UnityEngine.Object {
        public static Run instance = new Run();
        public int participatingPlayerCount = 1;
        public bool isGameOverServer, NetworkinSceneTransition;
    }
    public enum SceneType { Stage, Menu, Cutscene, UntimedStage }
    public class SceneDef : UnityEngine.Object { public SceneType sceneType; }
    public class Stage : UnityEngine.Object {
        public static Stage instance = new Stage();
        public SceneDef sceneDef = new SceneDef();
    }
    public class LocalUserManager {
        public static List<LocalUser> readOnlyLocalUsersList = new List<LocalUser>();
    }
    public class LocalUser {
        public NetworkUser currentNetworkUser;
        public bool isUIFocused;
        public CharacterBody cachedBody;
        public UnityEngine.Object cachedMaster;
    }
    public class NetworkUser : UnityEngine.Object {
        public static List<NetworkUser> readOnlyInstancesList = new List<NetworkUser>();
        public static List<NetworkUser> readOnlyLocalPlayersList = new List<NetworkUser>();
        public LocalUser localUser;
        public bool isLocalPlayer = true, isParticipating = true;
        public UnityEngine.Object master;
        public CharacterBody current;
        public CharacterBody GetCurrentBody() => current;
    }
    public class EntityStateMachine : UnityEngine.Object {
        public EntityState state;
        public void Enter(EntityState value) {
            state = value;
            if (state != null) state.outer = this;
        }
    }
    public class HealthComponent : UnityEngine.Object {
        public bool alive = true;
        public float fullCombinedHealth = 100;
    }
    public class CharacterBody : UnityEngine.Object {
        public UnityEngine.Object master = new UnityEngine.Object();
        public bool hasEffectiveAuthority = true, isPlayerControlled = true, activeInHierarchy = true;
        public bool allSkillsDisabled;
        public CharacterBody gameObject => this;
        public HealthComponent healthComponent = new HealthComponent();
        public EntityStateMachine[] machines = { new EntityStateMachine(), new EntityStateMachine() };
        public T[] GetComponents<T>() => (T[])(object)machines;
    }
    public class DamageInfo { public bool rejected; }
    public class DamageReport {
        public CharacterBody victimBody;
        public HealthComponent victim;
        public DamageInfo damageInfo = new DamageInfo();
        public float damageDealt;
    }
    public static class GlobalEventManager {
        public static event Action<DamageReport> onServerDamageDealt;
        public static void Report(DamageReport value) => onServerDamageDealt?.Invoke(value);
        public static bool Subscribed => onServerDamageDealt != null;
    }
}
namespace EntityStates {
    public class EntityState { public EntityStateMachine outer; }
    namespace Railgunner.Weapon {
        public class BaseFireSnipe : EntityState {
            public static event Action<BaseFireSnipe> onFireSnipe;
            public void Shoot() => onFireSnipe?.Invoke(this);
            public static bool Subscribed => onFireSnipe != null;
        }
        public class FireSnipeHeavy : BaseFireSnipe {}
        public class BaseChargeSnipe : EntityState { public float baseDuration = 1; }
        public class FirePistol : EntityState {}
    }
    namespace Railgunner.Scope {
        public class BaseActive : EntityState {}
        public class ActiveScopeHeavy : BaseActive {}
    }
    namespace Huntress.HuntressWeapon {
        public class ChargeArrow : EntityState { public static float baseMaxChargeTime = 1; }
        public class FireSeekingArrow : EntityState {}
        public class FireFlurrySeekingArrow : FireSeekingArrow {}
        public class FireArrow : EntityState {}
    }
    namespace Huntress.Weapon { public class FireArrowSnipe : EntityState { public float charge; } }
    namespace Huntress { public class AimArrowSnipe : EntityState {} }
    namespace DroneTech.Weapon { public class FireNanoPistol : EntityState { public float charge; } }
    namespace Enforcer {
        public class FireRiotShotgunBase : EntityState {}
        public class FireRiotShotgunShielded : FireRiotShotgunBase {}
    }
    namespace Treebot.Weapon {
        public class ChargeSonicBoom : EntityState { public static float baseDuration = 1; }
    }
    namespace Captain.Weapon {
        public class ChargeCaptainShotgun : EntityState { public static float baseChargeDuration = 1; }
    }
    namespace Toolbot {
        public class ChargeSpear : EntityState { public static float baseChargeDuration = 1; }
        public class FireSpear : EntityState { public float charge; }
    }
    namespace Engi.EngiWeapon {
        public class ChargeGrenades : EntityState { public static float baseMaxChargeTime = 1; }
    }
    namespace Mage.Weapon {
        public class BaseChargeBombState : EntityState { public float baseDuration = 1; }
        public class ChargeNovabomb : BaseChargeBombState {}
        public class BaseThrowBombState : EntityState { public float charge; }
    }
    namespace Loader {
        public class BaseChargeFist : EntityState { public float baseChargeDuration = 1; }
        public class ChargeFist : BaseChargeFist {}
        public class BaseSwingChargedFist : EntityState { public float charge; }
        public class SwingChargedFist : BaseSwingChargedFist {}
    }
    namespace VoidSurvivor.Weapon {
        public class ChargeMegaBlaster : EntityState { public float baseDuration = 1; }
        public class ChargeHandBeam : EntityState { public float baseDuration = 1; }
        public class ChargeCorruptHandBeam : EntityState { public float baseDuration = 1; }
    }
}
"""

EMPTY_STATES = {
    "Commando.CommandoWeapon": (
        "FirePistol2 FireFMJ FireShotgunBlast FireShotgun FireBarrage FireRocket ReloadPistols PrepBarrage"
    ),
    "Bandit2.Weapon": "Bandit2FireRifle FireShotgun2 BaseFireSidearmRevolverState Reload SlashBlade",
    "Captain.Weapon": "FireCaptainShotgun FireTazer",
    "Toolbot": "FireNailgun FireGrenadeLauncher",
    "Enforcer": (
        "ReloadRiotShotgun ReloadRiotShotgunShielded ReloadClusterGrenade ReloadClusterGrenadeShielded "
        "FireClusterGrenadeBase FireTearGasGrenade EnforcerCharacterMainShielded KineticChargeShieldActive"
    ),
    "Engi.EngiWeapon": "FireGrenades",
    "Mage.Weapon": "FireFireBolt FireLightningBolt FireIceBolt",
    "Treebot.Weapon": "FireMortar FireMortar2 FireSyringe FireSonicBoom",
    "VoidSurvivor.Weapon": (
        "FireMegaBlasterBase FireBlasterBase FireHandBeam FireCorruptHandBeam SwingMeleeBase"
    ),
    "Railgunner.Reload": "Reloading",
    "Loader": "BigPunch SwingComboFist",
    "Merc.Weapon": "GroundLight2",
    "Merc": "Uppercut WhirlwindBase",
    "Croco": "Slash Bite",
    "FalseSon": "ClubSwing ChargedClubSwing",
    "Drifter": "BluntForceHit1 BluntForceHit2 BluntForceHit3",
}

DRIVER = r"""
namespace DS4AnyGame.RoR2 {
    public sealed partial class Plugin {
        internal void Tick() { FixedUpdate(); LateUpdate(); }
        internal void Message(string op) {
            switch (op) {
                case "enable": OnEnable(); break;
                case "disable": OnDisable(); break;
                case "destroy": OnDestroy(); break;
                case "quit": OnApplicationQuit(); break;
                case "focus": OnApplicationFocus(true); break;
                case "blur": OnApplicationFocus(false); break;
                case "suspend": OnApplicationPause(true); break;
                case "resume": OnApplicationPause(false); break;
                default: throw new Exception(op);
            }
        }
    }

    internal static class Replay {
        internal static int Port;
        static readonly LocalUser local = new LocalUser();
        static readonly NetworkUser user = new NetworkUser();
        static readonly CharacterBody other = new CharacterBody();
        static CharacterBody body;
        static void Spawn() {
            body = new CharacterBody();
            user.localUser = local;
            local.currentNetworkUser = user;
            user.current = local.cachedBody = body;
            user.master = local.cachedMaster = body.master;
        }
        static EntityState State(string name) {
            switch (name) {
                case "-": return null;
                case "prep": return new EntityStates.Commando.CommandoWeapon.PrepBarrage();
                case "pistol": return new EntityStates.Commando.CommandoWeapon.FirePistol2();
                case "rifle": return new EntityStates.Bandit2.Weapon.Bandit2FireRifle();
                case "burst": return new EntityStates.Commando.CommandoWeapon.FireBarrage();
                case "reload": return new EntityStates.Bandit2.Weapon.Reload();
                case "shotgun": return new EntityStates.Captain.Weapon.FireCaptainShotgun();
                case "riot": return new EntityStates.Enforcer.FireRiotShotgunShielded();
                case "shield": return new EntityStates.Enforcer.EnforcerCharacterMainShielded();
                case "spear": return new EntityStates.Toolbot.FireSpear {charge = 3};
                case "nano": return new EntityStates.DroneTech.Weapon.FireNanoPistol {charge = .36f};
                case "charge": return new EntityStates.Captain.Weapon.ChargeCaptainShotgun();
                case "mage": return new EntityStates.Mage.Weapon.ChargeNovabomb();
                case "badtime": return new EntityStates.Mage.Weapon.ChargeNovabomb {baseDuration=float.NaN};
                case "fist": return new EntityStates.Loader.ChargeFist();
                case "punch": return new EntityStates.Loader.SwingChargedFist();
                case "slash": return new EntityStates.Croco.Slash();
                case "scope": return new EntityStates.Railgunner.Scope.ActiveScopeHeavy();
                case "rail": return new FireSnipeHeavy();
                case "aim": return new EntityStates.Huntress.AimArrowSnipe();
                case "draw": return new EntityStates.Huntress.HuntressWeapon.ChargeArrow();
                case "flurry": return new EntityStates.Huntress.HuntressWeapon.FireFlurrySeekingArrow();
                case "arrow": return new EntityStates.Huntress.HuntressWeapon.FireSeekingArrow();
                case "ballista": return new EntityStates.Huntress.Weapon.FireArrowSnipe {charge = .75f};
                default: throw new Exception(name);
            }
        }
        static void Command(Plugin plugin, string token) {
            string[] parts = token.Split('=');
            string op = parts[0], arg = parts.Length == 2 ? parts[1] : "";
            var steam = Facepunch.Steamworks.Client.Instance;
            switch (op) {
                case "w": body.machines[0].Enter(State(arg)); break;
                case "x": body.machines[1].Enter(State(arg)); break;
                case "foreign": other.machines[0].Enter(State(arg)); break;
                case "snipe": ((BaseFireSnipe)body.machines[0].state).Shoot(); break;
                case "stray": new FireSnipeHeavy {outer=other.machines[0]}.Shoot(); break;
                case "hit": case "rejected": case "other": case "wrong":
                    var victim = op == "other" ? other : body;
                    GlobalEventManager.Report(new DamageReport {
                        victimBody = victim, victim = (op=="wrong" ? other : victim).healthComponent,
                        damageInfo = new DamageInfo {rejected=op=="rejected"},
                        damageDealt = float.Parse(arg, CultureInfo.InvariantCulture)
                    });
                    break;
                case "clock": Time.timeAsDouble = int.Parse(arg) / 1000.0; break;
                case "pause": PauseManager.isPaused = true; break;
                case "unpause": PauseManager.isPaused = false; break;
                case "pauseUI": global::RoR2.UI.PauseScreenController.pauseScreenUp = true; break;
                case "ui": local.isUIFocused = true; break;
                case "online": steam.IsLoggedOn = true; break;
                case "offline": steam.IsLoggedOn = false; break;
                case "invalid": steam.IsValid = false; break;
                case "nosteam": Facepunch.Steamworks.Client.Instance = null; break;
                case "eos": PlatformSystems.ShouldUseEpicOnlineSystems = true; break;
                case "multi": RoR2Application.isInMultiPlayer = true; break;
                case "split": RoR2Application.isInLocalMultiPlayer = true; break;
                case "network": RoR2Application.isInSinglePlayer = false; break;
                case "dedicated": RoR2Application.isDedicatedServer = true; break;
                case "server": UnityEngine.Networking.NetworkServer.active = false; break;
                case "client": UnityEngine.Networking.NetworkServer.localClientActive = false; break;
                case "loading": RoR2Application.isLoading = true; break;
                case "unfocused": Application.isFocused = false; break;
                case "freeze": Time.timeScale = 0; break;
                case "spectate": user.isParticipating = false; break;
                case "remote": user.isLocalPlayer = false; break;
                case "detached": user.current = other; break;
                case "master": user.master = other.master; break;
                case "extra": NetworkUser.readOnlyInstancesList.Add(new NetworkUser()); break;
                case "two": LocalUserManager.readOnlyLocalUsersList.Add(new LocalUser()); break;
                case "nobody": NetworkUser.readOnlyLocalPlayersList.Clear(); break;
                case "ai": body.isPlayerControlled = false; break;
                case "authority": body.hasEffectiveAuthority = false; break;
                case "locked": body.allSkillsDisabled = true; break;
                case "inactive": body.activeInHierarchy = false; break;
                case "dead": body.healthComponent.alive = false; break;
                case "respawn": Spawn(); break;
                case "over": Run.instance.isGameOverServer = true; break;
                case "transition": Run.instance.NetworkinSceneTransition = true; break;
                case "players": Run.instance.participatingPlayerCount = 2; break;
                case "lobby": Run.instance = null; break;
                case "menu": Stage.instance.sceneDef.sceneType = SceneType.Menu; break;
                case "cutscene": Stage.instance.sceneDef.sceneType = SceneType.Cutscene; break;
                case "nostage": Stage.instance = null; break;
                case "newstage": Stage.instance = new Stage(); break;
                case "newrun": Run.instance = new Run(); break;
                case "scene": UnityEngine.SceneManagement.SceneManager.Change(); break;
                default: plugin.Message(op); break;
            }
        }
        public static void Main(string[] args) {
            Port = int.Parse(args[0]);
            if (Port < 1024 || Port == 26761 || Port > 65535) throw new Exception("test port");
            CultureInfo.CurrentCulture = CultureInfo.GetCultureInfo("fr-FR");
            LocalUserManager.readOnlyLocalUsersList.Add(local);
            NetworkUser.readOnlyInstancesList.Add(user);
            NetworkUser.readOnlyLocalPlayersList.Add(user);
            Spawn();
            var plugin = new Plugin();
            plugin.Message("enable");
            string line;
            while ((line = Console.ReadLine()) != null) {
                string[] fields = line.Split(' ');
                Time.realtimeSinceStartupAsDouble = Time.timeAsDouble = int.Parse(fields[0]) / 1000.0;
                for (int i = 1; i < fields.Length; i++) Command(plugin, fields[i]);
                plugin.Tick();
            }
            plugin.Message("destroy");
            if (GlobalEventManager.Subscribed || BaseFireSnipe.Subscribed ||
                UnityEngine.SceneManagement.SceneManager.Subscribed)
                throw new Exception("leaked subscription");
        }
    }
}
"""


def receiver(adapter="ror2"):
    engine = SimpleNamespace(
        enabled=True,
        mode="studio",
        restrict_sources=True,
        active_adapter=adapter,
        lock=Lock(),
        semantic=SemanticEffects(),
    )
    return Receivers(engine)


@pytest.fixture(scope="module")
def replay():
    if os.name != "nt":
        pytest.skip("The C# replay uses desktop Roslyn on Windows")
    build = runpy.run_path(str(BUILD))
    try:
        compiler = build["find_compiler"]()
    except SystemExit as exc:
        pytest.skip(str(exc))
    others = "".join(
        f"namespace EntityStates.{namespace} {{ public class {name} : EntityState {{}} }}\n"
        for namespace, names in EMPTY_STATES.items()
        for name in names.split()
    )
    WORK.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=WORK, prefix="replay-") as folder:
        harness = Path(folder) / "Replay.cs"
        harness.write_text(STUBS + others + DRIVER, encoding="utf-8")
        exe = harness.with_suffix(".exe")
        build["compile_cs"](
            compiler,
            exe,
            ["/target:exe", "/define:ROR2_REPLAY", "/reference:System.dll", "/reference:System.Core.dll"],
            [*build["FILES"], harness],
        )

        def run(*frames):
            events = []
            target = receiver()
            source = target.sources["events"]
            assert PORTS["events"] == 26761
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
                udp.bind(("127.0.0.1", 0))
                port = udp.getsockname()[1]
                assert port != PORTS["events"]
                udp.settimeout(0.025)
                subprocess.run(
                    [exe, str(port)],
                    input="\n".join(frames).encode("ascii"),
                    cwd=folder,
                    timeout=10,
                    check=True,
                )
                while True:
                    try:
                        data, (sender, _) = udp.recvfrom(8192)
                    except TimeoutError:
                        break
                    assert sender == "127.0.0.1" and len(data) < 200
                    assert set(json.loads(data)) == {
                        "game", "event", "weapon", "intensity", "duration_ms", "draw", "aim"
                    }
                    event = decode_event(data)
                    assert event["game"] == "ror2" and not event["firing"]
                    target.receive("events", data, source)
                    events.append(event)
            assert source["packets"] == len(events) and not source["rejected"]
            assert target.engine.semantic.game is None  # final destroy released all effects
            return events

        yield run


def kinds(events):
    return [e["event"] for e in events]


def test_real_plugin_offline_check():
    pytest.importorskip("pefile")
    subprocess.run([sys.executable, "-B", BUILD, "--check"], cwd=ROOT, check=True, timeout=15)


def test_attacks_are_edges_not_inputs_or_ticks(replay):
    events = replay(
        "0 w=pistol", "10 w=prep", "11", "20 w=pistol", "21", "22", "30 w=pistol",
        "45 w=rifle", "70 w=burst", "280", "460", "520 w=reload", "540", "600 w=slash",
    )
    assert kinds(events) == ["fire", "fire", "fire", "fire", "reload", "melee", "reset"]
    assert [e["weapon"] for e in events[:4]] == ["pistol", "pistol", "rifle", "smg"]


def test_arrow_edges_and_cancel(replay):
    events = replay(
        "0", "10 w=draw", "20", "510", "1110", "1150 w=-", "1200 w=draw",
        "1360 w=arrow", "1370", "1560 w=flurry", "1700", "1710 w=-",
    )
    assert kinds(events) == [
        "bow_draw", "bow_draw", "bow_draw", "bow_cancel", "bow_draw",
        "bow_release", "bow_release", "reset",
    ]
    assert [e["draw"] for e in events[:3]] == [0, 0.5, 1]
    fx = SemanticEffects()
    fx.accept(events[2], 10)
    assert fx.render(10).right != OFF
    fx.accept(events[3], 10.01)
    assert fx.render(10.01).right == OFF and not fx.active(10.01)
    fx.accept(events[5], 11)
    assert fx.render(11).amplitude_r > 0


def test_ballista_targeting_is_not_draw_progress(replay):
    events = replay("0", "20 x=aim", "160 w=ballista", "200", "310", "320 x=-", "340 w=-")
    assert kinds(events) == ["state", "bow_release", "state", "bow_cancel", "reset"]
    assert events[0]["aim"] == 1 and events[0]["draw"] == 0 and events[0]["weapon"] == "bow"
    assert events[1]["draw"] == 0.75


def test_held_shield_and_shot_share_the_frame(replay):
    events = replay("0", "1 x=shield", "15 w=riot", "120", "135 x=-")
    assert kinds(events) == ["block", "fire", "block", "state", "reset"]
    assert events[1]["weapon"] == "shotgun"
    fx = SemanticEffects()
    fx.accept(events[0], 30)
    fx.accept(events[1], 30.01)
    effect = fx.render(30.02)
    assert effect.left != OFF and effect.right != OFF


def test_release_charge_is_bounded(replay):
    events = replay("0", "10 w=nano", "20 w=spear")
    assert [e["draw"] for e in events[:2]] == [0.36, 0]


def test_temporary_disconnect_cannot_arm_same_run(replay):
    events = replay(
        "0", "20 w=charge", "35 online", "45 offline", "100 w=shotgun", "150 hit=5",
        "200 newrun", "220 w=rifle",
    )
    assert kinds(events) == ["charge", "reset", "fire", "reset"]
    assert events[2]["weapon"] == "rifle"


def test_snipe_callback_requires_local_machine(replay):
    events = replay("0", "5 x=scope stray", "15 w=rail", "20 snipe", "21", "75 x=-")
    assert kinds(events) == ["state", "fire", "state", "reset"]
    assert events[0]["aim"] == 1 and events[0]["weapon"] == events[1]["weapon"] == "sniper"
    assert not events[2]["weapon"]


def test_damage_rejection_locality_coalescing_and_layering(replay):
    events = replay(
        "0", "10 foreign=pistol stray rejected=20 other=30 wrong=50 hit=0 hit=-1 hit=NaN",
        "40 hit=4 hit=25 w=shotgun", "60 hit=200", "70 hit=25 pause",
    )
    assert kinds(events) == ["fire", "damage", "damage", "reset"]
    assert [e["intensity"] for e in events[1:3]] == [0.5, 1]
    fx = SemanticEffects()
    fx.accept(events[0], 10)
    fx.accept(events[1], 10)
    assert fx.render(10).right != OFF and fx.render(10).amplitude_l > 0


def test_hold_limits_scaled_time_and_timeout(replay):
    events = replay("0", "10 w=charge", *(str(t) for t in range(11, 1511, 5)), "1550 w=shotgun")
    assert 22 <= kinds(events).count("charge") <= 27
    assert kinds(events)[-3:] == ["state", "fire", "reset"]
    assert events[-4]["draw"] == 1
    events = replay("0", "10 w=mage", "510 clock=260", "620 w=badtime", "850", "900 w=-")
    assert [e["draw"] for e in events if e["event"] == "charge"] == [0, 0.25, 0, 0]
    fx = SemanticEffects()
    fx.accept(events[1], 10)
    assert fx.render(10.2).right != OFF
    assert fx.render(11.5) is None and not fx.active(11.5)


def test_cancel_and_confirmed_melee(replay):
    events = replay("0", "10 w=fist", "55 w=-", "80 w=fist", "140 w=punch")
    assert kinds(events) == ["charge", "state", "charge", "state", "melee", "reset"]


@pytest.mark.parametrize(
    "gate",
    (
        "pause pauseUI ui online invalid nosteam eos multi split network dedicated server client "
        "loading unfocused freeze spectate remote detached master extra two nobody ai authority "
        "locked inactive dead over transition players lobby menu cutscene nostage suspend blur "
        "disable quit destroy"
    ).split(),
)
def test_stop_and_stay_quiet(replay, gate):
    events = replay("0", "10 w=draw", f"20 {gate} w=arrow hit=8", "40 w=pistol", "60 w=rail snipe")
    assert kinds(events) == ["bow_draw", "reset"]


@pytest.mark.parametrize("transition", ["newstage", "newrun", "scene", "respawn"])
def test_rebind_suppresses_old_attacks(replay, transition):
    events = replay("0", "10 w=draw", f"20 {transition} w=arrow", "50", "70 w=pistol")
    assert kinds(events) == ["bow_draw", "reset", "fire", "reset"]


def test_resume_and_unsubscribe(replay):
    events = replay(
        "0", "10 w=draw", "20 pause", "30 w=arrow", "50 unpause", "60 w=pistol",
        "70 disable", "80 w=draw", "90 enable", "100 w=pistol", "110 quit", "120 destroy",
    )
    assert kinds(events) == ["bow_draw", "reset", "fire", "reset", "fire", "reset"]
    assert not replay("0 online", "10 w=draw", "100 w=arrow", "130 hit=10", "140 w=pistol")


def test_other_adapter_does_not_accept_telemetry(replay):
    event = replay("0", "10 w=rifle")[0]
    target = receiver("hollowknight")
    source = target.sources["events"]
    target.receive("events", json.dumps(event).encode(), source)
    assert source["packets"] == 0 and target.engine.semantic.game is None
