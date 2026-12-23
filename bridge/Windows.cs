using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using Microsoft.Win32.SafeHandles;

[assembly: DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
[assembly: System.Reflection.AssemblyVersion("0.3.0.0")]
[assembly: System.Reflection.AssemblyCompany("DS4AnyGame")]
[assembly: System.Reflection.AssemblyProduct("DS4AnyGame")]

namespace DS4AnyGame.Bridge
{
    internal static class Windows
    {
        internal static readonly string ProgramFiles =
            Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles);
        internal static readonly string DirectoryPath = Path.Combine(ProgramFiles, "DS4AnyGame Bridge");
        internal static readonly string ServiceFile = Path.Combine(DirectoryPath, "DS4AnyGame.Bridge.exe");
        internal static readonly string BindingFile = Path.Combine(DirectoryPath, "controller.dat");
        internal static readonly string ReceiptFile = Path.Combine(DirectoryPath, "lease.dat");
        internal static readonly string Maintenance = Path.Combine(DirectoryPath, "maintenance.lock");
        internal static readonly string DaemonFile = Path.Combine(ProgramFiles, @"vDS\vdsd.exe");
        internal const string DaemonDigest = "4ED97C0611251405AE3AA89BE24F66FA74059F9285DF13FD4DF1755C41B0E6B4";
        static Peer checkedDaemon;

        [DllImport("kernel32.dll")]
        static extern bool GetNamedPipeServerProcessId(SafePipeHandle pipe, out uint pid);
        [DllImport("kernel32.dll")]
        static extern bool GetNamedPipeClientProcessId(SafePipeHandle pipe, out uint pid);
        [DllImport("kernel32.dll")]
        static extern SafeFileHandle OpenProcess(uint access, bool inherit, uint pid);
        [DllImport("kernel32.dll")]
        static extern bool GetProcessTimes(SafeFileHandle process, out long created, out long exit,
            out long kernel, out long user);
        [DllImport("kernel32.dll")]
        static extern uint WaitForSingleObject(SafeFileHandle handle, uint timeout);
        [DllImport("kernel32.dll", CharSet=CharSet.Unicode)]
        static extern bool QueryFullProcessImageName(SafeFileHandle process, uint flags,
            StringBuilder path, ref int size);
        [DllImport("advapi32.dll")]
        static extern bool OpenProcessToken(SafeFileHandle process, uint rights, out SafeFileHandle token);
        [DllImport("advapi32.dll")]
        static extern bool GetTokenInformation(SafeFileHandle token, uint kind, IntPtr data,
            uint size, out uint actual);
        [DllImport("advapi32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
        internal static extern IntPtr OpenSCManager(string machine, string database, uint desired);
        [DllImport("advapi32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
        internal static extern IntPtr OpenService(IntPtr scm, string name, uint desired);
        [DllImport("advapi32.dll")]
        internal static extern bool CloseServiceHandle(IntPtr handle);
        [StructLayout(LayoutKind.Sequential)]
        struct Status
        {
            internal uint Type, State, Controls, ExitCode, Specific, Checkpoint, WaitHint, Pid, Flags;
        }
        [DllImport("advapi32.dll")]
        static extern bool QueryServiceStatusEx(IntPtr service, uint level, out Status data,
            int size, out uint required);

        internal static uint ServicePid(string name)
        {
            IntPtr scm = OpenSCManager(null, null, 1);
            if (scm == IntPtr.Zero) return 0;
            try
            {
                IntPtr service = OpenService(scm, name, 4);
                if (service == IntPtr.Zero) return 0;
                try
                {
                    Status status;
                    uint required;
                    if (!QueryServiceStatusEx(service, 0, out status, Marshal.SizeOf(typeof(Status)),
                        out required) || status.State != 4 || status.Type != 0x10) return 0;
                    return status.Pid;
                }
                finally { CloseServiceHandle(service); }
            }
            finally { CloseServiceHandle(scm); }
        }

        static Peer Identify(SafeFileHandle process, uint pid)
        {
            long born, end, system, user;
            if (pid == 0 || process.IsInvalid || !GetProcessTimes(process, out born, out end,
                out system, out user) || WaitForSingleObject(process, 0) != 258)
                throw new Refused("OWNER_GONE");
            return new Peer(pid, born);
        }

        internal static bool Alive(Peer peer)
        {
            try
            {
                using (var process = OpenProcess(0x101000, false, peer.Id))
                    return peer.Same(Identify(process, peer.Id));
            }
            catch (Refused) { return false; }
        }

        static string OwnerSid(SafeFileHandle process)
        {
            SafeFileHandle token;
            if (!OpenProcessToken(process, 8, out token)) throw new Refused("UNAUTHORIZED");
            using (token)
            {
                IntPtr data = Marshal.AllocHGlobal(512);
                try
                {
                    uint actual;
                    if (!GetTokenInformation(token, 1, data, 512, out actual) ||
                        actual < IntPtr.Size) throw new Refused("UNAUTHORIZED");
                    return new SecurityIdentifier(Marshal.ReadIntPtr(data)).Value;
                }
                finally { Marshal.FreeHGlobal(data); }
            }
        }

        internal static Peer Client(SafePipeHandle pipe, string enrolledSid)
        {
            uint pid;
            if (!GetNamedPipeClientProcessId(pipe, out pid) || pid == 0)
                throw new Refused("UNAUTHORIZED");
            using (var process = OpenProcess(0x101000, false, pid))
            {
                Peer client = Identify(process, pid);
                if (OwnerSid(process) != enrolledSid) throw new Refused("UNAUTHORIZED");
                return client;
            }
        }

        internal static string Digest(Stream data)
        {
            using (var hash = SHA256.Create())
                return BitConverter.ToString(hash.ComputeHash(data)).Replace("-", "");
        }

        internal static void NoLink(string path)
        {
            if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0)
                throw new Refused("UNSAFE_PATH");
        }

        internal static void TrustDaemon(SafePipeHandle pipe)
        {
            uint pid;
            if (!GetNamedPipeServerProcessId(pipe, out pid) || pid == 0 || ServicePid("vdsd") != pid)
                throw new Refused("UNTRUSTED_DAEMON");
            using (var process = OpenProcess(0x101000, false, pid))
            {
                Peer current = Identify(process, pid);
                if (current.Same(checkedDaemon)) return;
                int length = 1024;
                var image = new StringBuilder(length);
                if (!QueryFullProcessImageName(process, 0, image, ref length) ||
                    !String.Equals(image.ToString(), DaemonFile, StringComparison.OrdinalIgnoreCase))
                    throw new Refused("UNTRUSTED_DAEMON");
                NoLink(ProgramFiles);
                NoLink(Path.GetDirectoryName(DaemonFile));
                NoLink(DaemonFile);
                using (var file = File.OpenRead(DaemonFile))
                    if (Digest(file) != DaemonDigest) throw new Refused("DAEMON_VERSION");
                checkedDaemon = current;
            }
        }
    }
}
