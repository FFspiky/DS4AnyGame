using System;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using Microsoft.Win32.SafeHandles;

namespace DS4AnyGame.Bridge
{
    // No elevated subprocess. vDS rc1 accepts one JSONL command per local
    // message pipe transaction. Authenticate the SCM process before writing.
    internal static class Upstream
    {
        const int Capacity = 32768;
        const int Pending = 997;
        const uint OverlappedIdentification = 0x40110000;
        [StructLayout(LayoutKind.Sequential)]
        struct OverlappedIo
        {
            internal IntPtr Internal, InternalHigh;
            internal uint Offset, OffsetHigh;
            internal IntPtr Event;
        }
        [DllImport("kernel32.dll", SetLastError=true, CharSet=CharSet.Unicode)]
        static extern SafePipeHandle CreateFile(string filename, uint access, uint share,
            IntPtr security, uint creation, uint flags, IntPtr template);
        [DllImport("kernel32.dll", SetLastError=true)]
        static extern bool SetNamedPipeHandleState(SafePipeHandle pipe, ref uint mode,
            IntPtr maximum, IntPtr timeout);
        [DllImport("kernel32.dll", SetLastError=true)]
        static extern bool TransactNamedPipe(SafePipeHandle pipe, IntPtr request, int length,
            IntPtr response, int size, out int received, IntPtr asyncIo);
        [DllImport("kernel32.dll", SetLastError=true)]
        static extern bool GetOverlappedResult(SafePipeHandle pipe, IntPtr asyncIo,
            out int received, bool wait);
        [DllImport("kernel32.dll", SetLastError=true)]
        static extern bool CancelIoEx(SafePipeHandle pipe, IntPtr asyncIo);

        internal static string Exchange(string request)
        {
            return Transaction(Protocol.DaemonPipe, request, Windows.TrustDaemon, 2200);
        }

        internal static string Transaction(string pipeName, string request,
            Action<SafePipeHandle> authenticate, int timeoutMs)
        {
            byte[] bytes = Encoding.UTF8.GetBytes(request);
            if (bytes.Length > 511) throw new Refused("INVALID_REQUEST");
            var timer = Stopwatch.StartNew();
            while (true)
            {
                using (var handle = CreateFile(pipeName, 0xC0000000, 0, IntPtr.Zero, 3,
                    OverlappedIdentification, IntPtr.Zero))
                {
                    if (!handle.IsInvalid)
                    {
                        authenticate(handle);
                        uint mode = 2;
                        if (!SetNamedPipeHandleState(handle, ref mode, IntPtr.Zero, IntPtr.Zero))
                            throw new Refused("DAEMON_UNAVAILABLE");
                        return Execute(handle, bytes, timeoutMs);
                    }
                    int error = Marshal.GetLastWin32Error();
                    if (error == 5) throw new Refused("DAEMON_ACCESS");
                    if ((error != 231 && error != 2) || timer.ElapsedMilliseconds >= 400)
                        throw new Refused("DAEMON_UNAVAILABLE");
                }
                Thread.Sleep(15);
            }
        }

        static string Execute(SafePipeHandle pipe, byte[] request, int timeoutMs)
        {
            using (var signal = new ManualResetEvent(false))
            {
                // One unmanaged allocation lives until completion, including
                // completion of a cancelled transaction on timeout.
                int extra = Marshal.SizeOf(typeof(OverlappedIo));
                IntPtr memory = Marshal.AllocHGlobal(extra + request.Length + Capacity);
                try
                {
                    var state = new OverlappedIo { Event = signal.SafeWaitHandle.DangerousGetHandle() };
                    Marshal.StructureToPtr(state, memory, false);
                    IntPtr outbound = IntPtr.Add(memory, extra);
                    IntPtr inbound = IntPtr.Add(outbound, request.Length);
                    Marshal.Copy(request, 0, outbound, request.Length);
                    int count;
                    if (!TransactNamedPipe(pipe, outbound, request.Length, inbound, Capacity, out count, memory))
                    {
                        if (Marshal.GetLastWin32Error() != Pending) throw new Refused("DAEMON_IO");
                        if (!signal.WaitOne(timeoutMs))
                        {
                            CancelIoEx(pipe, memory);
                            GetOverlappedResult(pipe, memory, out count, true);
                            throw new Refused("DAEMON_TIMEOUT");
                        }
                        if (!GetOverlappedResult(pipe, memory, out count, false))
                            throw new Refused("DAEMON_IO");
                    }
                    if (count < 0 || count > Capacity) throw new Refused("DAEMON_REPLY");
                    byte[] data = new byte[count];
                    Marshal.Copy(inbound, data, 0, count);
                    return new UTF8Encoding(false,true).GetString(data);
                }
                finally { Marshal.FreeHGlobal(memory); }
            }
        }
    }
}
