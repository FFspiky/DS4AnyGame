using System;

namespace DS4AnyGame.HollowKnight
{
    internal enum Dash { None, Normal, Shadow, Crystal, Back }
    internal enum Jump { None, Normal, Wall, Wings }

    // Only public observations cross this boundary. Time is in seconds.
    internal struct Frame
    {
        internal float Now, GameDelta, ChargeTime, FallSpeed;
        internal int Masks, Soul, FocusCost, ShellHits;
        internal bool Charging, Frozen, Charged, Parry, Shell, Focus, Casting, Quake, CastRecoil;
        internal bool Grounded, HardLand, Bounce, Spring;
        internal Dash Dash;
        internal Jump Jump;
        internal string Direction;
    }

    internal sealed class Feedback
    {
        private readonly Loopback output;
        private Frame previous;
        private int health, focusSoul;
        private float chargeElapsed, airTime, peakFall, nextState, nextCrystal;
        private float lastImpact = -1, lastDamage = -1, lastSwing = -1;
        private float soulSpentAt = -1, lastCast = -1, shellUntil = -1;
        private bool castReported;
        private string held, contact;
        private int contactStrength;

        internal Feedback(Loopback output, Frame first)
        {
            this.output = output;
            previous = first;
            health = first.Masks;
            focusSoul = first.Soul;
            castReported = first.Casting || first.Quake || first.CastRecoil;
            SendState(first);
        }

        internal void Swing(float now, string action, string side)
        {
            if (now - lastSwing < .035f) return;
            lastSwing = now;
            int strength = action == "nail_down" ? 780 : action == "nail_up" ? 650 : 560;
            output.Send("melee", action, strength, 105, side);
        }

        // SlashHit can report several colliders before the soul callback. Select
        // one contact on the following update, preferring evidence of an enemy hit.
        internal void Contact(string action, int strength)
        {
            if (strength <= contactStrength) return;
            contact = action;
            contactStrength = strength;
        }

        internal void ObserveMasks(float now, int masks)
        {
            int lost = health - masks;
            health = masks;
            if (lost <= 0) return;
            lastDamage = now;
            output.Send("damage", "masks", lost == 1 ? 650 : lost == 2 ? 880 : 1000, 180);
        }

        private void UpdateMotion(Frame f)
        {
            if (f.Dash != Dash.None && previous.Dash == Dash.None)
            {
                switch (f.Dash)
                {
                    case Dash.Shadow: output.Send("footstep", "shadow_dash", 980, 145, f.Direction); break;
                    case Dash.Back: output.Send("footstep", "back_dash", 650, 95, f.Direction); break;
                    case Dash.Crystal: output.Send("footstep", "crystal_dash", 1000, 170, f.Direction); break;
                    default: output.Send("footstep", "dash", 760, 105, f.Direction); break;
                }
                nextCrystal = f.Now + .16f;
            }
            else if (f.Dash == Dash.Crystal && f.Now >= nextCrystal)
            {
                output.Send("footstep", "crystal_glide", 440, 135, f.Direction);
                nextCrystal = f.Now + .16f;
            }
            else if ((f.Bounce && !previous.Bounce) || (f.Spring && !previous.Spring))
                output.Send("footstep", f.Spring ? "spring" : "bounce", 680, 100);
            else if (f.Jump != Jump.None && f.Jump != previous.Jump)
            {
                if (f.Jump == Jump.Wings) output.Send("footstep", "wings", 590, 115);
                else if (f.Jump == Jump.Wall) output.Send("footstep", "wall_jump", 550, 90, f.Direction);
                else if (previous.Grounded) output.Send("footstep", "jump", 350, 70);
            }

            if (!f.Grounded)
            {
                airTime += f.GameDelta;
                peakFall = Math.Max(peakFall, f.FallSpeed);
                return;
            }
            if (!previous.Grounded && airTime >= .10f)
            {
                if (f.Quake || previous.Quake) Contact("quake_land", 950);
                else if (f.HardLand || previous.HardLand) Contact("hard_land", 800);
                else if (peakFall > .08f && f.Dash == Dash.None)
                    output.Send("footstep", "land", 240 + (int)(peakFall * 450), 90);
            }
            airTime = peakFall = 0;
        }

        private void UpdateSpell(Frame f)
        {
            // A held focus button and cancelled casts must not become shots.
            if (f.Focus || previous.Focus) soulSpentAt = -1;
            else if (previous.Soul - f.Soul >= 24) soulSpentAt = f.Now;

            bool active = f.Casting || f.Quake || f.CastRecoil;
            if (!active) castReported = false;
            if (!active || castReported || f.Focus || f.Now - lastCast < .15f) return;
            if (!f.Quake && !f.CastRecoil && f.Now - soulSpentAt > .09f) return;
            castReported = true;
            lastCast = f.Now;
            soulSpentAt = -1;
            string name = f.Quake ? "spell_quake" : f.CastRecoil ? "spell_recoil" : "spell";
            output.Send("fire", name, f.Quake ? 940 : f.CastRecoil ? 730 : 820, 140);
        }

        private void SendState(Frame f)
        {
            string mode = f.Parry ? "parry" : f.Now < shellUntil ? "baldur_shell" :
                          f.Focus ? "focus" : f.Charging ? "nail_art" : "";
            if (held == mode && f.Now < nextState && f.Charged == previous.Charged) return;
            held = mode;
            nextState = f.Now + (mode == "" ? .35f : .033f);
            if (mode == "parry") output.Send("block", mode, 880);
            else if (mode == "baldur_shell") output.Send("block", mode, 720);
            else if (mode == "nail_art")
            {
                int draw = f.Charged ? 1000 : (int)(Math.Min(1f, chargeElapsed / f.ChargeTime) * 1000);
                output.Send("charge", mode, draw: draw);
            }
            else if (mode == "focus")
            {
                int draw = Math.Max(0, Math.Min(f.FocusCost, focusSoul - f.Soul)) * 1000 / f.FocusCost;
                output.Send("charge", mode, draw: draw);
            }
            else output.Send("state"); // block and charge persist until explicitly replaced
        }

        internal void Update(Frame f)
        {
            if (!f.Charging || !previous.Charging) chargeElapsed = 0;
            else if (!f.Frozen) chargeElapsed += f.GameDelta;

            if (!f.Focus) focusSoul = f.Soul;
            else if (!previous.Focus) focusSoul = previous.Soul;
            if (f.Masks > health && (f.Focus || previous.Focus))
            {
                Contact("focus_heal", 410);
                focusSoul = f.Soul;
            }
            ObserveMasks(f.Now, f.Masks);
            // A shell count change alone may be a bench repair. Require focus,
            // an equipped shell on both frames, and no simultaneous mask loss.
            bool absorbed = f.Shell && previous.Shell && (f.Focus || previous.Focus) &&
                            f.Masks == previous.Masks && f.Now - lastDamage > .12f &&
                            Math.Abs(f.ShellHits - previous.ShellHits) == 1;
            if (absorbed) shellUntil = f.Now + .105f;
            UpdateMotion(f);
            UpdateSpell(f);
            SendState(f);

            if (absorbed || (f.Parry && !previous.Parry && f.Now - lastDamage > .12f))
            {
                output.Send("impact", absorbed ? "baldur_shell" : "parry", 840, 85, "left");
                lastImpact = f.Now;
            }
            else if (contactStrength > 0 && f.Now - lastImpact >= .045f && f.Now - lastDamage > .12f)
            {
                output.Send("impact", contact, contactStrength, 95, contact == "focus_heal" ? "left" : "both");
                lastImpact = f.Now;
            }
            contactStrength = 0;
            previous = f;
        }
    }
}
