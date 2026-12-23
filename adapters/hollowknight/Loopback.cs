using System;
using System.Diagnostics;
using System.Globalization;
using System.Net;
using System.Net.Sockets;
using System.Text;

namespace DS4AnyGame.HollowKnight
{
    // All strings are internal action names, never scene names or save data.
    internal sealed class Loopback : IDisposable
    {
        private readonly IPEndPoint target;
        private Socket socket;
        private long retryAt;

        internal Loopback(int port = 26761)
        {
            target = new IPEndPoint(IPAddress.Loopback, port);
        }

        internal void Send(string kind, string action = "", int strength = 0,
                           int duration = 100, string side = "both", int draw = 0)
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
                    "{{\"game\":\"hollowknight\",\"event\":\"{0}\",\"weapon\":\"{1}\"," +
                    "\"intensity\":{2:0.###},\"duration_ms\":{3},\"side\":\"{4}\",\"draw\":{5:0.###}}}",
                    kind, action, strength / 1000.0, duration, side, draw / 1000.0);
                socket.SendTo(Encoding.UTF8.GetBytes(json), target);
            }
            catch (SocketException)
            {
                // Feedback loss must never stall the game or replay stale pulses.
                Dispose();
                retryAt = Stopwatch.GetTimestamp() + Stopwatch.Frequency;
            }
        }

        public void Dispose()
        {
            if (socket != null) socket.Dispose();
            socket = null;
            retryAt = 0;
        }
    }
}
