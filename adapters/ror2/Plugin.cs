using System;
using BepInEx;
using EntityStates;
using EntityStates.Railgunner.Weapon;
using RoR2;
using RoR2.UI;
using UnityEngine;
using UnityEngine.Networking;
using UnityEngine.SceneManagement;

[assembly: System.Reflection.AssemblyVersion("1.0.0.0")]
[assembly: System.Reflection.AssemblyTitle("DS4AnyGame RoR2")]

namespace DS4AnyGame.RoR2
{
    [BepInPlugin("ds4anygame.ror2.offline", "DS4AnyGame RoR2", "1.0.0")]
    [BepInProcess("Risk of Rain 2.exe")]
    public sealed partial class Plugin : BaseUnityPlugin
    {
        private sealed class Watch
        {
            internal readonly EntityStateMachine Machine;
            private EntityState state;
            private Signal signal;
            private double since;

            internal Watch(EntityStateMachine machine)
            {
                Machine = machine;
                // A state already in progress when gaining control is not a new attack.
                state = machine.state;
            }

            internal void Sample(Feedback feedback, double time)
            {
                if (!Machine) return;
                EntityState current = Machine.state;
                bool entered = !ReferenceEquals(current, state);
                if (entered)
                {
                    state = current;
                    since = time;
                    signal = Actions.Read(current);
                }
                feedback.Observe(signal, current, entered, time - since);
            }
        }

        private readonly Feedback feedback = new Feedback();
        private Watch[] watches;
        private CharacterBody body;
        private Stage stage;
        private Run run, excludedRun;
        private bool failed, listening, paused, unfocused;

        private CharacterBody ControlledBody()
        {
            var currentRun = Run.instance;
            if (!currentRun || currentRun == excludedRun || RoR2Application.isDedicatedServer ||
                PlatformSystems.ShouldUseEpicOnlineSystems)
                return null;
            var steam = Facepunch.Steamworks.Client.Instance;
            if (steam == null || !steam.IsValid) return null;
            // Never arm midway through a connected run after a transient outage.
            if (steam.IsLoggedOn || RoR2Application.isInMultiPlayer ||
                RoR2Application.isInLocalMultiPlayer || currentRun.participatingPlayerCount > 1)
            {
                excludedRun = currentRun;
                return null;
            }
            if (!Application.isFocused || !(Time.timeScale > 0) || !Stage.instance ||
                RoR2Application.isLoading || PauseManager.isPaused || PauseScreenController.pauseScreenUp ||
                !RoR2Application.isInSinglePlayer ||
                !NetworkServer.active || !NetworkServer.localClientActive ||
                currentRun.NetworkinSceneTransition || currentRun.isGameOverServer ||
                currentRun.participatingPlayerCount != 1)
                return null;

            var scene = Stage.instance.sceneDef;
            if (!scene || (scene.sceneType != SceneType.Stage && scene.sceneType != SceneType.UntimedStage))
                return null;
            var locals = LocalUserManager.readOnlyLocalUsersList;
            var users = NetworkUser.readOnlyInstancesList;
            if (locals.Count != 1 || users.Count != 1 || NetworkUser.readOnlyLocalPlayersList.Count != 1)
                return null;
            var local = locals[0];
            var user = users[0];
            if (local == null || local.isUIFocused || !user || !user.isLocalPlayer ||
                !user.isParticipating || user != NetworkUser.readOnlyLocalPlayersList[0] ||
                local.currentNetworkUser != user || user.localUser != local)
                return null;
            var current = local.cachedBody;
            if (!current || !current.isPlayerControlled || !current.hasEffectiveAuthority ||
                !current.gameObject.activeInHierarchy || !current.master ||
                current.master != local.cachedMaster || current.master != user.master ||
                current != user.GetCurrentBody() || !current.healthComponent ||
                !current.healthComponent.alive || current.allSkillsDisabled)
                return null;
            return current;
        }

        private void OnEnable()
        {
            if (failed || listening) return;
            listening = true;
            paused = unfocused = false;
            SceneManager.activeSceneChanged += SceneChanged;
        }
        private void SceneChanged(Scene before, Scene after) => Release();
        private void OnApplicationFocus(bool focused)
        {
            unfocused = !focused;
            if (unfocused) Release();
        }
        private void OnApplicationPause(bool value)
        {
            paused = value;
            if (paused) Release();
        }
        private void OnApplicationQuit() => Stop();
        private void OnDisable() => Stop();
        private void OnDestroy() => Stop();

        private void Stop()
        {
            listening = false;
            SceneManager.activeSceneChanged -= SceneChanged;
            Release();
            feedback.Dispose();
        }

        private void Release()
        {
            if (watches == null) return;
            GlobalEventManager.onServerDamageDealt -= Damaged;
            BaseFireSnipe.onFireSnipe -= Sniped;
            watches = null;
            body = null;
            run = null;
            stage = null;
            feedback.Reset();
        }

        private void Fault()
        {
            failed = true;
            Stop();
            Logger.LogWarning("RoR2 observation stopped. Check the supported game and loader versions.");
        }

        private void Damaged(DamageReport report)
        {
            try
            {
                if (report == null || !body || report.victimBody != body ||
                    report.victim != body.healthComponent || report.damageInfo == null ||
                    report.damageInfo.rejected || ControlledBody() != body)
                    return;
                feedback.Damage(report.damageDealt, body.healthComponent.fullCombinedHealth);
            }
            catch (Exception) { Fault(); }
        }

        private void Sniped(BaseFireSnipe shot)
        {
            try
            {
                if (shot == null || watches == null || !body || !shot.outer) return;
                foreach (var watch in watches)
                {
                    if (watch.Machine != shot.outer) continue;
                    if (ControlledBody() == body) feedback.Snipe();
                    return;
                }
            }
            catch (Exception) { Fault(); }
        }

        // Sample short-lived states between rendered frames. LateUpdate also
        // observes menu and pause transitions when fixed updates are suspended.
        private void FixedUpdate() => Sample();
        private void LateUpdate() => Sample();

        private void Sample()
        {
            if (!listening || paused || unfocused) return;
            try
            {
                var current = ControlledBody();
                if (!current)
                {
                    Release();
                    return;
                }
                if (current != body || run != Run.instance || stage != Stage.instance)
                {
                    Release();
                    var machines = current.GetComponents<EntityStateMachine>();
                    var next = new Watch[machines.Length];
                    for (int i = 0; i < machines.Length; i++) next[i] = new Watch(machines[i]);
                    body = current;
                    run = Run.instance;
                    stage = Stage.instance;
                    watches = next;
                    GlobalEventManager.onServerDamageDealt += Damaged;
                    BaseFireSnipe.onFireSnipe += Sniped;
                    return;
                }
                double now = Time.timeAsDouble;
                foreach (var watch in watches) watch.Sample(feedback, now);
                feedback.Flush(Time.realtimeSinceStartupAsDouble);
            }
            catch (Exception) { Fault(); }
        }
    }
}
