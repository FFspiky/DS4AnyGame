using EntityStates;
using Bandit = EntityStates.Bandit2.Weapon;
using Captain = EntityStates.Captain.Weapon;
using Commando = EntityStates.Commando.CommandoWeapon;
using Croco = EntityStates.Croco;
using Drifter = EntityStates.Drifter;
using DroneTech = EntityStates.DroneTech.Weapon;
using Enforcer = EntityStates.Enforcer;
using Engi = EntityStates.Engi.EngiWeapon;
using FalseSon = EntityStates.FalseSon;
using Huntress = EntityStates.Huntress;
using Bow = EntityStates.Huntress.HuntressWeapon;
using Loader = EntityStates.Loader;
using Mage = EntityStates.Mage.Weapon;
using Merc = EntityStates.Merc;
using Rail = EntityStates.Railgunner;
using Toolbot = EntityStates.Toolbot;
using Treebot = EntityStates.Treebot.Weapon;
using Void = EntityStates.VoidSurvivor.Weapon;

namespace DS4AnyGame.RoR2
{
    // Only concrete actions on a locally controlled body's own state machines.
    // A skill becoming available, consuming stock or entering prep is not a shot.
    internal static class Actions
    {
        internal static Signal Read(EntityState state)
        {
            if (state is Commando.FirePistol2 || state is Rail.Weapon.FirePistol)
                return Signal.Fire("pistol", 42, 73);
            if (state is DroneTech.FireNanoPistol nano)
                return new Signal(Kind.Fire, "pistol", 46, 82, charge: nano.charge);
            if (state is Commando.FireFMJ || state is Bandit.Bandit2FireRifle)
                return Signal.Fire("rifle", 62, 100);
            if (state is Commando.FireShotgunBlast || state is Commando.FireShotgun ||
                state is Captain.FireCaptainShotgun || state is Bandit.FireShotgun2 ||
                state is Enforcer.FireRiotShotgunBase)
                return Signal.Fire("shotgun", 82, 140);
            if (state is Bandit.BaseFireSidearmRevolverState)
                return Signal.Fire("revolver", 81, 138);
            if (state is Commando.FireBarrage || state is Toolbot.FireNailgun)
                return Signal.Fire("smg", 46, 90);
            if (state is Toolbot.FireSpear spear)
                return new Signal(Kind.Fire, "sniper", 81, 138, charge: spear.charge);
            if (state is Toolbot.FireGrenadeLauncher || state is Engi.FireGrenades ||
                state is Enforcer.FireClusterGrenadeBase || state is Enforcer.FireTearGasGrenade ||
                state is Treebot.FireMortar || state is Treebot.FireMortar2 ||
                state is Commando.FireRocket || state is Void.FireMegaBlasterBase)
                return Signal.Fire("gun", 74, 132);
            if (state is Mage.BaseThrowBombState thrown)
                return new Signal(Kind.Fire, "gun", 60, 118, charge: thrown.charge);
            if (state is Mage.FireFireBolt || state is Mage.FireLightningBolt ||
                state is Mage.FireIceBolt || state is Treebot.FireSyringe ||
                state is Treebot.FireSonicBoom || state is Captain.FireTazer ||
                state is Void.FireBlasterBase || state is Void.FireHandBeam ||
                state is Void.FireCorruptHandBeam)
                return Signal.Fire("gun", 48, 92);

            // Ballista aim is a targeting window, not a measured charge curve.
            if (state is Huntress.AimArrowSnipe) return new Signal(Kind.AimBow, "bow");
            if (state is Bow.ChargeArrow)
                return new Signal(Kind.Draw, "bow", seconds: Bow.ChargeArrow.baseMaxChargeTime);
            // FireSeekingArrow includes Flurry. A volley has just one observed entry.
            if (state is Huntress.Weapon.FireArrowSnipe arrow)
                return new Signal(Kind.Arrow, "bow", 64, 130, charge: arrow.charge);
            if (state is Bow.FireSeekingArrow || state is Bow.FireArrow)
                return new Signal(Kind.Arrow, "bow", 64, 130);

            if (state is Enforcer.EnforcerCharacterMainShielded || state is Enforcer.KineticChargeShieldActive)
                return new Signal(Kind.Block, "unarmed", 58);
            if (state is Rail.Scope.BaseActive) return new Signal(Kind.Scope, "sniper");
            // Actual Railgunner shots arrive via BaseFireSnipe.onFireSnipe.
            if (state is Rail.Weapon.BaseChargeSnipe rail)
                return Signal.Charge("sniper", rail.baseDuration);
            if (state is Captain.ChargeCaptainShotgun)
                return Signal.Charge("shotgun", Captain.ChargeCaptainShotgun.baseChargeDuration);
            if (state is Toolbot.ChargeSpear)
                return Signal.Charge("sniper", Toolbot.ChargeSpear.baseChargeDuration);
            if (state is Engi.ChargeGrenades)
                return Signal.Charge("gun", Engi.ChargeGrenades.baseMaxChargeTime);
            if (state is Treebot.ChargeSonicBoom)
                return Signal.Charge("gun", Treebot.ChargeSonicBoom.baseDuration);
            if (state is Mage.BaseChargeBombState bomb)
                return Signal.Charge("gun", bomb.baseDuration);
            if (state is Loader.BaseChargeFist fist)
                return Signal.Charge("unarmed", fist.baseChargeDuration);
            if (state is Void.ChargeMegaBlaster blaster)
                return Signal.Charge("gun", blaster.baseDuration);
            if (state is Void.ChargeHandBeam beam)
                return Signal.Charge("gun", beam.baseDuration);
            if (state is Void.ChargeCorruptHandBeam corrupt)
                return Signal.Charge("gun", corrupt.baseDuration);

            if (state is Bandit.Reload || state is Rail.Reload.Reloading ||
                state is Commando.ReloadPistols || state is Enforcer.ReloadRiotShotgun ||
                state is Enforcer.ReloadRiotShotgunShielded || state is Enforcer.ReloadClusterGrenade ||
                state is Enforcer.ReloadClusterGrenadeShielded)
                return new Signal(Kind.Reload, "gun", 38, 235);
            if (state is Loader.BaseSwingChargedFist swing)
                return new Signal(Kind.Melee, "unarmed", 84, 155, charge: swing.charge);
            if (state is Loader.BigPunch || state is FalseSon.ChargedClubSwing)
                return new Signal(Kind.Melee, "unarmed", 84, 155);
            if (state is Loader.SwingComboFist || state is Bandit.SlashBlade ||
                state is Merc.Weapon.GroundLight2 || state is Merc.Uppercut ||
                state is Merc.WhirlwindBase || state is Croco.Slash || state is Croco.Bite ||
                state is Void.SwingMeleeBase || state is FalseSon.ClubSwing ||
                state is Drifter.BluntForceHit1 || state is Drifter.BluntForceHit2 ||
                state is Drifter.BluntForceHit3)
                return new Signal(Kind.Melee, "unarmed", 54, 105);
            return default;
        }
    }
}
