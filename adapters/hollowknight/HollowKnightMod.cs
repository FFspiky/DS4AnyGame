using System;
using GlobalEnums;
using Modding;
using UnityEngine;

[assembly: System.Reflection.AssemblyVersion("1.0.0.0")]

namespace DS4AnyGame.HollowKnight
{
    public sealed class HollowKnightMod : Mod, ITogglableMod
    {
        private readonly Loopback output;
        private bool enabled;
        private HeroController hero;
        private Feedback feedback;
        private float lastFrame;

        public HollowKnightMod() : this(new Loopback()) { }

        internal HollowKnightMod(Loopback sender) : base("DS4AnyGame.HollowKnight")
        {
            output = sender;
        }

        public override string GetVersion() => "1.0.0";

        public override void Initialize()
        {
            if (enabled) return;
            enabled = true;
            ModHooks.HeroUpdateHook += Update;
            ModHooks.AfterAttackHook += AfterAttack;
            ModHooks.SlashHitHook += SlashHit;
            ModHooks.SoulGainHook += SoulGain;
            ModHooks.BeforePlayerDeadHook += Stop;
            ModHooks.SceneChanged += SceneChanged;
            ModHooks.ApplicationQuitHook += Unload;
            Application.focusChanged += FocusChanged;
        }

        public void Unload()
        {
            if (!enabled) return;
            enabled = false;
            ModHooks.HeroUpdateHook -= Update;
            ModHooks.AfterAttackHook -= AfterAttack;
            ModHooks.SlashHitHook -= SlashHit;
            ModHooks.SoulGainHook -= SoulGain;
            ModHooks.BeforePlayerDeadHook -= Stop;
            ModHooks.SceneChanged -= SceneChanged;
            ModHooks.ApplicationQuitHook -= Unload;
            Application.focusChanged -= FocusChanged;
            Stop();
            output.Dispose();
        }

        private void SceneChanged(string scene) => Stop();

        private void FocusChanged(bool foreground)
        {
            if (!foreground) Stop();
        }

        private void Stop()
        {
            if (!ReferenceEquals(hero, null)) hero.OnTakenDamage -= TakenDamage;
            hero = null;
            if (feedback != null) output.Send("reset");
            feedback = null;
        }

        private static bool Playing(HeroController h)
        {
            GameManager game = GameManager.UnsafeInstance;
            if (!Application.isFocused || game == null || game.gameState != GameState.PLAYING || game.isPaused ||
                game.IsInSceneTransition || h == null || h.playerData == null) return false;
            HeroControllerStates s = h.cState;
            return s != null && !s.dead && !s.hazardDeath && !s.hazardRespawning &&
                   !s.isPaused && !s.transitioning;
        }

        private static int Masks(HeroController h) =>
            Math.Max(0, h.playerData.health) + Math.Max(0, h.playerData.healthBlue);

        private static Frame Snapshot(HeroController h, float now)
        {
            HeroControllerStates s = h.cState;
            PlayerData data = h.playerData;
            float chargeTime = data.equippedCharm_26 ? h.NAIL_CHARGE_TIME_CHARM : h.NAIL_CHARGE_TIME_DEFAULT;
            float maxFall = Math.Abs(h.MAX_FALL_VELOCITY);
            bool right = Math.Abs(h.current_velocity.x) > .01f ? h.current_velocity.x > 0 : s.facingRight;
            return new Frame
            {
                Now = now,
                GameDelta = Math.Max(0, Time.deltaTime),
                Masks = Masks(h),
                Soul = Math.Max(0, data.MPCharge) + Math.Max(0, data.MPReserve),
                Charging = s.nailCharging,
                Frozen = s.freezeCharge,
                Charged = s.nailCharging && h.artChargedEffect != null && h.artChargedEffect.activeInHierarchy,
                ChargeTime = chargeTime > .01f ? chargeTime : (data.equippedCharm_26 ? .75f : 1.35f),
                Parry = h.parryInvulnTimer > 0,
                Focus = s.focusing,
                FocusCost = data.focusMP_amount > 0 && data.focusMP_amount <= 99 ? data.focusMP_amount : 33,
                Shell = data.equippedCharm_5,
                ShellHits = data.blockerHits,
                Casting = s.casting,
                CastRecoil = s.castRecoiling,
                Quake = s.spellQuake,
                Dash = s.superDashing ? Dash.Crystal : s.shadowDashing ? Dash.Shadow :
                       s.backDashing ? Dash.Back : s.dashing ? Dash.Normal : Dash.None,
                Direction = h.dashingDown ? "both" : right ? "right" : "left",
                Jump = s.doubleJumping ? Jump.Wings : s.wallJumping ? Jump.Wall :
                       s.jumping ? Jump.Normal : Jump.None,
                Grounded = s.onGround,
                Bounce = s.bouncing,
                Spring = s.shroomBouncing,
                HardLand = s.willHardLand || h.hero_state == ActorStates.hard_landing,
                FallSpeed = maxFall > .01f ? Math.Max(0, Math.Min(1, -h.current_velocity.y / maxFall)) : 0
            };
        }

        private void Update()
        {
            HeroController current = HeroController.SilentInstance;
            if (!enabled || !Playing(current))
            {
                Stop();
                return;
            }
            float now = Time.unscaledTime;
            Frame f = Snapshot(current, now);
            if (current != hero || feedback == null || now < lastFrame || now - lastFrame > .6f)
            {
                Stop();
                hero = current;
                hero.OnTakenDamage += TakenDamage;
                feedback = new Feedback(output, f);
            }
            else feedback.Update(f);
            lastFrame = now;
        }

        private void TakenDamage()
        {
            if (feedback != null && Playing(hero))
                feedback.ObserveMasks(Time.unscaledTime, Masks(hero));
        }

        private void AfterAttack(AttackDirection direction)
        {
            if (feedback == null || !Playing(hero)) return;
            if (direction == AttackDirection.upward) feedback.Swing(Time.unscaledTime, "nail_up", "both");
            else if (direction == AttackDirection.downward) feedback.Swing(Time.unscaledTime, "nail_down", "both");
            else feedback.Swing(Time.unscaledTime, "nail", hero.cState.facingRight ? "right" : "left");
        }

        private void SlashHit(Collider2D other, GameObject slash)
        {
            if (feedback == null || other == null || slash == null || !Playing(hero)) return;
            if (!slash.transform.IsChildOf(hero.transform)) return;
            switch ((PhysLayers)other.gameObject.layer)
            {
                case PhysLayers.ENEMIES: feedback.Contact("nail_contact", 550); break;
                case PhysLayers.PROJECTILES: feedback.Contact("projectile_contact", 430); break;
                case PhysLayers.TERRAIN: feedback.Contact("terrain", 360); break;
                case PhysLayers.SOFT_TERRAIN: feedback.Contact("soft_terrain", 250); break;
                case PhysLayers.GRASS: feedback.Contact("grass", 140); break;
            }
        }

        private int SoulGain(int amount)
        {
            if (amount > 0 && feedback != null && Playing(hero)) feedback.Contact("soul_hit", 760);
            return amount; // Preserve the input, including any earlier mod's adjustment.
        }
    }
}
