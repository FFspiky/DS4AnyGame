using System;

namespace DS4AnyGame.RoR2
{
    // Higher values win within the same output layer and sample.
    internal enum Kind { None, Block, Scope, AimBow, Charge, Draw, Reload, Melee, Fire, Arrow }

    internal readonly struct Signal
    {
        internal readonly Kind Kind;
        internal readonly string Weapon;
        internal readonly int Strength;
        internal readonly int Duration;
        internal readonly float Seconds;
        internal readonly int ReleaseDraw;

        internal Signal(Kind kind, string weapon, int strength = 0, int duration = 100,
                        float seconds = 0, float charge = 0)
        {
            Kind = kind;
            Weapon = weapon;
            Strength = strength;
            Duration = duration;
            Seconds = seconds;
            // Never reinterpret an out-of-range counter as a normalized fraction.
            ReleaseDraw = charge > 0 && charge <= 1 ? (int)Math.Round(100 * charge) : 0;
        }

        internal static Signal Fire(string weapon, int strength, int duration)
            => new Signal(Kind.Fire, weapon, strength, duration);
        internal static Signal Charge(string weapon, float seconds)
            => new Signal(Kind.Charge, weapon, seconds: seconds);
    }

    // No Unity references. Elapsed game time advances estimated charge, while
    // unscaled time limits traffic and renews a still-observed hold.
    internal sealed class Feedback : IDisposable
    {
        private readonly Loopback output = new Loopback();
        private Signal hold, pulse;
        private object candidate, previous;
        private Kind last;
        private double sentAt, bowReadyAt;
        private int draw, sentDraw, damage;
        private bool sent;

        internal void Observe(Signal signal, object key, bool entered, double elapsed)
        {
            if (signal.Kind >= Kind.Reload)
            {
                if (entered && signal.Kind > pulse.Kind) pulse = signal;
                return;
            }
            if (signal.Kind <= hold.Kind) return;
            candidate = key;
            hold = signal;
            draw = 0;
            if (signal.Seconds > 0 && !float.IsInfinity(signal.Seconds) && elapsed > 0)
                draw = 5 * (int)Math.Floor(20 * Math.Min(1, elapsed / signal.Seconds));
        }

        internal void Snipe() => pulse = Signal.Fire("sniper", 86, 146);

        internal void Damage(float amount, float capacity)
        {
            if (!(amount > 0 && capacity > 0) || float.IsInfinity(amount) || float.IsInfinity(capacity))
                return;
            double fraction = Math.Min(1, (double)amount / capacity);
            damage = Math.Max(damage, Math.Max(10, (int)Math.Round(100 * Math.Sqrt(fraction))));
        }

        private static bool IsBow(Kind kind) => kind == Kind.AimBow || kind == Kind.Draw;

        internal void Flush(double now)
        {
            bool released = pulse.Kind == Kind.Arrow;
            // Ballista can keep aiming on a second machine between arrows.
            if (released) bowReadyAt = now + pulse.Duration / 1000.0;
            if (IsBow(hold.Kind) && now < bowReadyAt)
            {
                hold = default;
                candidate = null;
            }
            if (last != Kind.None && hold.Kind == Kind.None && !released)
            {
                // Clear the hold without erasing an independent damage pulse.
                output.Send(IsBow(last) ? "bow_cancel" : "state");
            }
            if (hold.Kind != Kind.None &&
                (!ReferenceEquals(previous, candidate) || now - sentAt >= 0.10 ||
                 (draw != sentDraw && now - sentAt >= 0.04)))
            {
                string kind = hold.Kind == Kind.Block ? "block" :
                              hold.Kind == Kind.Draw ? "bow_draw" :
                              hold.Kind == Kind.Charge ? "charge" : "state";
                output.Send(kind, hold.Weapon, hold.Strength, draw: draw, aim: hold.Kind == Kind.AimBow ||
                            hold.Kind == Kind.Scope);
                sent = true;
                sentAt = now;
                sentDraw = draw;
            }
            last = hold.Kind;
            previous = candidate;
            if (pulse.Kind != Kind.None)
            {
                string kind = released ? "bow_release" : pulse.Kind == Kind.Reload ? "reload" :
                              pulse.Kind == Kind.Melee ? "melee" : "fire";
                output.Send(kind, pulse.Weapon, pulse.Strength, pulse.Duration, pulse.ReleaseDraw);
                sent = true;
            }
            if (damage > 0)
            {
                output.Send("damage", strength: damage, duration: 136);
                sent = true;
            }
            ClearSample();
        }

        private void ClearSample()
        {
            hold = pulse = default;
            candidate = null;
            damage = draw = 0;
        }

        internal void Reset()
        {
            ClearSample();
            previous = null;
            last = Kind.None;
            bowReadyAt = 0;
            if (sent) output.Send("reset");
            sent = false;
        }

        public void Dispose()
        {
            Reset();
            output.Dispose();
        }
    }
}
