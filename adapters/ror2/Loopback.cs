using System;
using System.Diagnostics;
using System.Globalization;
using System.Net;
using System.Net.Sockets;
using System.Text;

namespace DS4AnyGame.RoR2
{
    internal sealed class Loopback : IDisposable
    {
#if ROR2_REPLAY
        private readonly IPEndPoint target = new IPEndPoint(IPAddress.Loopback, Replay.Port);
#else
        private readonly IPEndPoint target = new IPEndPoint(IPAddress.Loopback, 26761);
#endif
        private Socket socket;
        private long retry;

        // Kind and weapon come exclusively from the adapter's fixed vocabulary.
        internal void Send(string kind, string weapon = "", int strength = 0,
                           int duration = 100, int draw = 0, bool aim = false)
        {
            if (socket == null && Stopwatch.GetTimestamp() < retry) return;
            try
            {
                if (socket == null)
                {
                    socket = new Socket(AddressFamily.InterNetwork, SocketType.Dgram, ProtocolType.Udp);
                    socket.Blocking = false;
                }
                string json = string.Format(CultureInfo.InvariantCulture,
                    "{{\"game\":\"ror2\",\"event\":\"{0}\",\"weapon\":\"{1}\"," +
                    "\"intensity\":{2:0.##},\"duration_ms\":{3},\"draw\":{4:0.##},\"aim\":{5}}}",
                    kind, weapon, strength / 100.0, duration, draw / 100.0, aim ? 1 : 0);
                socket.SendTo(Encoding.UTF8.GetBytes(json), target);
            }
            catch (SocketException)
            {
                Dispose();
                retry = Stopwatch.GetTimestamp() + Stopwatch.Frequency;
            }
        }

        public void Dispose()
        {
            if (socket != null) socket.Dispose();
            socket = null;
        }
    }
}
