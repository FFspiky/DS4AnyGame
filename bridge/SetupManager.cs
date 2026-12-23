using System;
using System.Runtime.InteropServices;
using System.Diagnostics;
using System.ServiceProcess;

namespace DS4AnyGame.Bridge
{
    internal sealed class SetupManager : IDisposable
    {
        const uint Rights = 0x10037; // delete, query/change config, query status, start and stop
        const uint NoChange = 0xffffffff;
        const string Display = "DS4AnyGame Bridge";
        readonly string binary = "\"" + Windows.ServiceFile + "\"";
        IntPtr scm;
        IntPtr service;

        [DllImport("advapi32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
        static extern IntPtr CreateService(IntPtr manager, string name, string display, uint rights,
            uint type, uint startup, uint error, string command, string loadGroup, IntPtr tag,
            IntPtr dependencies, string account, string password);
        [DllImport("advapi32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
        static extern bool ChangeServiceConfig(IntPtr handle, uint type, uint startup, uint error,
            string binary, string loadGroup, IntPtr tag, IntPtr dependencies,
            string account, string password, string display);
        [DllImport("advapi32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
        static extern bool QueryServiceConfig(IntPtr handle, IntPtr data, int capacity, out int needed);
        [DllImport("advapi32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
        static extern bool ChangeServiceConfig2(IntPtr service, uint kind, IntPtr data);
        [DllImport("advapi32.dll", SetLastError=true)]
        static extern bool DeleteService(IntPtr handle);

        [StructLayout(LayoutKind.Sequential)]
        struct Query
        {
            internal uint Type, Startup, Error;
            internal IntPtr Command, Group;
            internal uint Tag;
            internal IntPtr Dependencies, Account, Display;
        }
        [StructLayout(LayoutKind.Sequential)]
        struct Recovery
        {
            internal uint Reset;
            internal IntPtr Reboot, Command;
            internal uint Count;
            internal IntPtr Actions;
        }

        internal SetupManager()
        {
            scm = Windows.OpenSCManager(null, null, 3);
            if (scm == IntPtr.Zero) throw new Refused("SCM_ACCESS");
            try
            {
                service = Windows.OpenService(scm, Protocol.Name, Rights);
                if (service == IntPtr.Zero)
                {
                    if (Marshal.GetLastWin32Error() != 1060) throw new Refused("SCM_ACCESS");
                }
                else Verify();
            }
            catch { Dispose(); throw; }
        }

        internal bool Exists { get { return service != IntPtr.Zero; } }

        void Verify()
        {
            IntPtr buffer = Marshal.AllocHGlobal(8192);
            try
            {
                int needed;
                if (!QueryServiceConfig(service, buffer, 8192, out needed))
                    throw new Refused("SCM_ACCESS");
                var config = (Query)Marshal.PtrToStructure(buffer, typeof(Query));
                if (config.Type != 0x10 || Marshal.PtrToStringUni(config.Command) != binary ||
                    Marshal.PtrToStringUni(config.Account) != "LocalSystem")
                    throw new Refused("SERVICE_CONFLICT");
            }
            finally { Marshal.FreeHGlobal(buffer); }
        }

        internal bool Stop()
        {
            if (!Exists) return false;
            using (var item = new ServiceController(Protocol.Name))
            {
                if (item.Status == ServiceControllerStatus.Stopped) return false;
                // Never stop dependents belonging to another program.
                if (item.DependentServices.Length != 0) throw new Refused("SERVICE_CONFLICT");
                var pid = Windows.ServicePid(Protocol.Name);
                Process old = null;
                try
                {
                    if (pid != 0)
                    {
                        try { old = Process.GetProcessById((int)pid); }
                        catch (ArgumentException) { /* the old process has already exited */ }
                    }
                    if (item.Status != ServiceControllerStatus.StopPending) item.Stop();
                    item.WaitForStatus(ServiceControllerStatus.Stopped, TimeSpan.FromSeconds(25));
                    if (old != null && !old.WaitForExit(3000)) throw new Refused("BUSY");
                }
                finally { if (old != null) old.Dispose(); }
                return true;
            }
        }

        internal void CreateDisabled()
        {
            service = CreateService(scm, Protocol.Name, Display, Rights, 0x10, 4, 1, binary,
                null, IntPtr.Zero, IntPtr.Zero, null, null);
            if (!Exists) throw new Refused("SCM_CREATE");
        }

        // vdsd rc1's control pipe permits SYSTEM and administrators only.
        // The own-process service drops all token privileges except traversal.
        internal void Configure()
        {
            Verify();
            IntPtr privilege = Marshal.StringToHGlobalUni("SeChangeNotifyPrivilege\0");
            IntPtr dependency = Marshal.StringToHGlobalUni("vdsd\0");
            IntPtr info = Marshal.AllocHGlobal(Marshal.SizeOf(typeof(Recovery)));
            IntPtr actions = Marshal.AllocHGlobal(24);
            try
            {
                Marshal.WriteIntPtr(info, privilege);
                if (!ChangeServiceConfig2(service, 6, info)) throw new Refused("PRIVILEGES");
                // No reboot action, shell command or custom parameters.
                Marshal.Copy(new int[] { 1, 4000, 1, 15000, 0, 0 }, 0, actions, 6);
                var recovery = new Recovery { Reset = 3600, Count = 3, Actions = actions };
                Marshal.StructureToPtr(recovery, info, false);
                if (!ChangeServiceConfig2(service, 2, info)) throw new Refused("SCM_CONFIG");
                if (!ChangeServiceConfig(service, NoChange, 2, NoChange, null, null, IntPtr.Zero,
                    dependency, null, null, null)) throw new Refused("SCM_CONFIG");
            }
            finally
            {
                Marshal.FreeHGlobal(privilege);
                Marshal.FreeHGlobal(dependency);
                Marshal.FreeHGlobal(info);
                Marshal.FreeHGlobal(actions);
            }
        }

        internal void Start()
        {
            using (var item = new ServiceController(Protocol.Name))
            {
                if (item.Status == ServiceControllerStatus.Stopped) item.Start();
                item.WaitForStatus(ServiceControllerStatus.Running, TimeSpan.FromSeconds(15));
                if (Windows.ServicePid(Protocol.Name) == 0) throw new Refused("SCM_START");
            }
        }

        internal void Remove()
        {
            if (!Exists) return;
            if (!DeleteService(service)) throw new Refused("SCM_REMOVE");
            Windows.CloseServiceHandle(service);
            service = IntPtr.Zero;
        }

        public void Dispose()
        {
            if (Exists) Windows.CloseServiceHandle(service);
            if (scm != IntPtr.Zero) Windows.CloseServiceHandle(scm);
            service = scm = IntPtr.Zero;
        }
    }
}
