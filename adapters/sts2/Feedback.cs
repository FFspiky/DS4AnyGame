using System;
using System.Diagnostics;
using System.Globalization;
using System.Net;
using System.Net.Sockets;
using System.Text;

namespace DS4AnyGame.Sts2
{
    internal sealed class Feedback : IDisposable
    {
#if STS2_REPLAY
        private readonly IPEndPoint destination = new IPEndPoint(IPAddress.Loopback, Replay.Port);
#else
        private readonly IPEndPoint destination = new IPEndPoint(IPAddress.Loopback, 26761);
#endif
        private Socket socket;
        private long retryAt;
        private ulong blockUntil, hurtUntil;
        private bool sent;

        // All string values are constants owned by this adapter.
        private void Send(string kind, string tag = "", int strength = 0,
                          int duration = 100, string side = "both")
        {
            if (socket == null && Stopwatch.GetTimestamp() < retryAt) return;
            try
            {
                if (socket == null)
                {
                    socket = new Socket(AddressFamily.InterNetwork, SocketType.Dgram, ProtocolType.Udp);
                    socket.Blocking = false;
                }
                string json = string.Format(CultureInfo.InvariantCulture,
                    "{{\"game\":\"sts2\",\"event\":\"{0}\",\"weapon\":\"{1}\"," +
                    "\"intensity\":{2:0.##},\"duration_ms\":{3},\"side\":\"{4}\"}}",
                    kind, tag, strength / 100.0, duration, side);
                socket.SendTo(Encoding.UTF8.GetBytes(json), destination);
                sent = kind != "reset";
            }
            catch (SocketException)
            {
                socket?.Dispose();
                socket = null;
                retryAt = Stopwatch.GetTimestamp() + Stopwatch.Frequency;
            }
        }

        internal void Card(string tag, int strength) => Send("melee", tag, strength, 110);

        internal void Turn(bool player)
        {
            Send("footstep", player ? "turn_player" : "turn_enemy", player ? 34 : 26,
                 140, player ? "right" : "left");
        }

        internal void Block(int amount, ulong now)
        {
            if (amount <= 0) return;
            Send("block", "block_gain", 25 + Math.Min(amount, 25) * 3, 180, "left");
            blockUntil = now + 180;
        }

        internal void Damage(int loss, int blocked, int maxHp, ulong now)
        {
            if (loss > 0)
            {
                double ratio = Math.Min(1.0, (double)loss / Math.Max(1, maxHp));
                Send("damage", "hp_loss", 22 + (int)Math.Round(78 * Math.Sqrt(ratio)), 156);
                hurtUntil = now + 156;
            }
            else if (blocked > 0 && now >= hurtUntil)
                Send("impact", "blocked", 24 + Math.Min(20, blocked) * 2, 94, "left");
        }

        internal void Hit(int loss, ulong now)
        {
            // Counterattacks share the impact layer. Never cover a fresh player hit.
            if (loss > 0 && now >= hurtUntil)
                Send("impact", "enemy_hit", 18 + Math.Min(loss, 32), 78, "right");
        }

        internal void Tick(ulong now)
        {
            if (blockUntil == 0 || now < blockUntil) return;
            blockUntil = 0;
            // block is a persistent receiver state. Clear it without dropping pulses.
            Send("state");
        }

        internal void Reset()
        {
            blockUntil = hurtUntil = 0;
            if (sent) Send("reset");
            sent = false;
        }

        public void Dispose()
        {
            Reset();
            socket?.Dispose();
            socket = null;
        }
    }
}
