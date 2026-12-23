using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Text;
using System.Threading;
using Microsoft.Win32.SafeHandles;

namespace DS4AnyGame.Bridge
{
    // One local-only, first-instance pipe. Neither FILE_CREATE_PIPE_INSTANCE
    // nor GENERIC_WRITE is granted to the enrolled user. No impersonation.
    internal sealed class LocalPipe : IDisposable
    {
        const int Pending = 997, AlreadyConnected = 535;
        const int Capacity = 512;
        const int Connect = 0, Read = 1, Write = 2;
        [StructLayout(LayoutKind.Sequential)]
        struct Security
        {
            internal int Size;
            internal IntPtr Descriptor;
            internal int Inherit;
        }
        [StructLayout(LayoutKind.Sequential)]
        struct OverlappedIo
        {
            internal IntPtr Internal, InternalHigh;
            internal uint Offset, OffsetHigh;
            internal IntPtr Event;
        }

        [DllImport("kernel32.dll", SetLastError=true, CharSet=CharSet.Unicode)]
        static extern SafePipeHandle CreateNamedPipe(string name, uint openMode, uint pipeMode,
            int instances, int outSize, int inSize, int timeout, ref Security attributes);
        [DllImport("kernel32.dll", SetLastError=true)]
        static extern bool ConnectNamedPipe(SafePipeHandle handle, IntPtr asyncIo);
        [DllImport("kernel32.dll")]
        static extern bool DisconnectNamedPipe(SafePipeHandle pipe);
        [DllImport("kernel32.dll", SetLastError=true)]
        static extern bool ReadFile(SafePipeHandle pipe, IntPtr data, int size,
            out int received, IntPtr asyncIo);
        [DllImport("kernel32.dll", SetLastError=true)]
        static extern bool WriteFile(SafePipeHandle pipe, IntPtr data, int size,
            out int sent, IntPtr asyncIo);
        [DllImport("kernel32.dll", SetLastError=true)]
        static extern bool GetOverlappedResult(SafePipeHandle pipe, IntPtr asyncIo,
            out int transferred, bool wait);
        [DllImport("kernel32.dll")]
        static extern bool CancelIoEx(SafePipeHandle pipe, IntPtr asyncIo);

        readonly string sid;
        readonly ControllerLease lease;
        readonly SafePipeHandle pipe;
        readonly WaitHandle stop;
        readonly ManualResetEvent ready = new ManualResetEvent(false);
        readonly WaitHandle[] events;
        readonly IntPtr memory;
        readonly IntPtr buffer;

        internal static byte[] Descriptor(string sid)
        {
            var desc = new RawSecurityDescriptor("D:P(A;;GA;;;SY)(A;;0x00100083;;;" + sid + ")");
            byte[] bytes = new byte[desc.BinaryLength];
            desc.GetBinaryForm(bytes, 0);
            return bytes;
        }

        internal LocalPipe(string name, Binding binding, ControllerLease controller, WaitHandle shutdown)
        {
            sid = binding.Sid;
            lease = controller;
            stop = shutdown;
            events = new WaitHandle[] { stop, ready };
            byte[] bytes = Descriptor(sid);
            var security = new Security { Size = Marshal.SizeOf(typeof(Security)),
                Descriptor = Marshal.AllocHGlobal(bytes.Length) };
            try
            {
                Marshal.Copy(bytes, 0, security.Descriptor, bytes.Length);
                pipe = CreateNamedPipe(name, 0x40080003, 0x0E, 1, 1024, 1024, 400, ref security);
                if (pipe.IsInvalid) throw new Refused("PIPE_UNAVAILABLE");
            }
            finally { Marshal.FreeHGlobal(security.Descriptor); }
            int header = Marshal.SizeOf(typeof(OverlappedIo));
            memory = Marshal.AllocHGlobal(header + Capacity);
            buffer = IntPtr.Add(memory, header);
        }

        int Transfer(int operation, int size)
        {
            ready.Reset();
            var state = new OverlappedIo { Event = ready.SafeWaitHandle.DangerousGetHandle() };
            Marshal.StructureToPtr(state, memory, false);
            int count = 0;
            bool done;
            if (operation == Connect) done = ConnectNamedPipe(pipe, memory);
            else if (operation == Read) done = ReadFile(pipe, buffer, size, out count, memory);
            else done = WriteFile(pipe, buffer, size, out count, memory);
            if (done) return count;
            int error = Marshal.GetLastWin32Error();
            if (operation == Connect && error == AlreadyConnected) return 0;
            if (error != Pending) throw new IOException();
            bool pending = true;
            try
            {
                while (true)
                {
                    int result = WaitHandle.WaitAny(events, 500);
                    if (result == 1) break;
                    if (result == 0 || operation != Connect) throw new IOException();
                    lease.Tick();
                }
                pending = false;
                if (!GetOverlappedResult(pipe, memory, out count, true)) throw new IOException();
                return count;
            }
            finally
            {
                if (pending)
                {
                    CancelIoEx(pipe, memory);
                    GetOverlappedResult(pipe, memory, out count, true);
                }
            }
        }

        void Serve()
        {
            Transfer(Connect, 0);
            int size = Transfer(Read, 32);
            byte[] data = new byte[size];
            Marshal.Copy(buffer, data, 0, size);
            string reply;
            try
            {
                char operation = Protocol.Parse(data, size);
                var caller = Windows.Client(pipe, sid);
                reply = lease.Handle(caller, operation);
            }
            catch (Refused e) { reply = Protocol.Failure(e.Message); }
            catch (Exception) { reply = Protocol.Failure("UNAVAILABLE"); }

            byte[] result = Encoding.ASCII.GetBytes(reply);
            if (result.Length > Capacity) throw new IOException();
            Marshal.Copy(result, 0, buffer, result.Length);
            if (Transfer(Write, result.Length) != result.Length) throw new IOException();
            // No unbounded FlushFileBuffers on a client that stopped reading.
            // The one-byte acknowledgment prevents discarding a pending reply.
            Transfer(Read, 1);
        }

        internal void Run()
        {
            try
            {
                while (!stop.WaitOne(0))
                {
                    lease.Tick();
                    try { Serve(); }
                    catch (IOException) { /* invalid, oversized, stalled or disconnected peer */ }
                    finally { DisconnectNamedPipe(pipe); }
                }
            }
            finally { lease.TryRelease(); }
        }

        public void Dispose()
        {
            pipe.Dispose();
            ready.Dispose();
            Marshal.FreeHGlobal(memory);
        }
    }
}
