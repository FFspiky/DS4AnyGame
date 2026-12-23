using System;
using System.IO;
using System.Reflection;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Text;

[assembly: AssemblyTitle("DS4AnyGame Bridge Setup")]
[assembly: AssemblyDescription("DS4AnyGame 蓝牙原生桥接服务安装与移除")]

namespace DS4AnyGame.Bridge
{
    // Standalone, explicit requireAdministrator installer. Only the worker
    // embedded in this executable can become the installed service.
    internal static class Setup
    {
        internal static int ErrorCode(string what)
        {
            switch (what)
            {
                case "INVALID_OWNER": return 11;
                case "INVALID_BINDING": return 12;
                case "OFFLINE": case "ENUMERATION": case "MODEL_MISMATCH": return 13;
                case "REGISTERED": return 14;
                case "UNSAFE_ACL": case "UNSAFE_PATH": case "UNSAFE_OWNER": case "UNEXPECTED_FILE": return 15;
                case "SCM_ACCESS": case "SCM_CREATE": case "SCM_CONFIG": case "SCM_REMOVE": return 16;
                case "SERVICE_CONFLICT": return 17;
                case "PRIVILEGES": return 18;
                case "SCM_START": return 19;
                case "CLEANUP": case "RECEIPT_MISMATCH": return 20;
                case "UNTRUSTED_DAEMON": case "DAEMON_VERSION": return 21;
                case "DAEMON_ACCESS": case "DAEMON_UNAVAILABLE": case "DAEMON_IO":
                case "DAEMON_REPLY": case "DAEMON_TIMEOUT": return 22;
                case "BUSY": return 23;
                case "ROLLBACK": return 24;
                default: return 30;
            }
        }

        static void CheckTarget(Binding binding)
        {
            Physical.Check(binding);
            var daemon = new Vds(binding, Upstream.Exchange, Physical.Check);
            Row target = daemon.Target();
            if (target == null || target.Online != true) throw new Refused("OFFLINE");
            if (target.Registered != false || daemon.Registration() != null)
                throw new Refused("REGISTERED");
        }

        static void Recover()
        {
            if (!File.Exists(Windows.ReceiptFile)) return;
            var binding = Binding.Load(Windows.BindingFile);
            var lease = new ControllerLease(binding, new Vds(binding, Upstream.Exchange, Physical.Check),
                new Receipt(Windows.ReceiptFile, binding, Generation.Current), () => 0, p => false);
            lease.TryRelease();
            if (lease.Pending || File.Exists(Windows.ReceiptFile)) throw new Refused("CLEANUP");
        }

        static FileStream LockInstall()
        {
            var guard = File.Open(Windows.Maintenance, FileMode.OpenOrCreate,
                FileAccess.ReadWrite, FileShare.None);
            try
            {
                var acl = File.GetAccessControl(Windows.Maintenance);
                acl.SetOwner(ProtectedStore.Admins);
                File.SetAccessControl(Windows.Maintenance, acl);
                return guard;
            }
            catch { guard.Dispose(); throw; }
        }

        static void Stage(string path, Stream data)
        {
            string stage = path + ".new";
            File.Delete(stage);
            using (var target = new FileStream(stage, FileMode.CreateNew, FileAccess.Write,
                FileShare.None, 4096, FileOptions.WriteThrough))
            {
                data.CopyTo(target);
                target.Flush(true);
            }
            var acl = File.GetAccessControl(stage);
            acl.SetOwner(ProtectedStore.Admins);
            File.SetAccessControl(stage, acl);
            ProtectedStore.CheckSecurity(File.GetAccessControl(stage), false, false);
            data.Position = 0;
            using (var check = File.OpenRead(stage))
                if (Windows.Digest(check) != Windows.Digest(data)) throw new Refused("STORAGE");
        }

        static bool Publish(string path)
        {
            string backup = path + ".previous";
            File.Delete(backup);
            if (File.Exists(path))
            {
                File.Replace(path + ".new", path, backup);
                return true;
            }
            File.Move(path + ".new", path);
            return false;
        }

        static void Undo(string path, bool? replaced)
        {
            if (replaced == true) File.Replace(path + ".previous", path, null);
            else if (replaced == false) File.Delete(path);
            File.Delete(path + ".new");
        }

        static void Install(SetupManager manager, Binding binding)
        {
            bool exists = manager.Exists;
            bool running = false;
            bool? image = null, config = null;
            if (exists && !Directory.Exists(Windows.DirectoryPath)) throw new Refused("SERVICE_CONFLICT");
            if (!Directory.Exists(Windows.DirectoryPath))
                Directory.CreateDirectory(Windows.DirectoryPath, ProtectedStore.DirectoryAcl());
            ProtectedStore.CheckDirectory();
            // Check a proposed replacement before disturbing the old service.
            if (exists && (!File.Exists(Windows.ReceiptFile) ||
                Binding.Load(Windows.BindingFile).Configuration != binding.Configuration))
                CheckTarget(binding);
            // An exclusive file is used only while changing installed files.
            // The worker never opens this lock or accepts a caller-selected path.
            using (var guard = LockInstall())
            {
                try
                {
                    if (exists) running = manager.Stop();
                    Recover();
                    CheckTarget(binding);
                    using (var resource = Assembly.GetExecutingAssembly().GetManifestResourceStream("Worker"))
                    {
                        if (resource == null || resource.Length < 4096) throw new Refused("STORAGE");
                        Stage(Windows.ServiceFile, resource);
                    }
                    using (var data = new MemoryStream(Encoding.ASCII.GetBytes(binding.Configuration)))
                        Stage(Windows.BindingFile, data);
                    image = Publish(Windows.ServiceFile);
                    config = Publish(Windows.BindingFile);
                    ProtectedStore.CheckDirectory();
                    if (!exists) manager.CreateDisabled();
                    manager.Configure();
                    try { manager.Start(); }
                    catch (Exception) { throw new Refused("SCM_START"); }
                }
                catch
                {
                    try
                    {
                        if (manager.Exists && (image.HasValue || config.HasValue)) manager.Stop();
                        if (!exists && manager.Exists) manager.Remove();
                        Undo(Windows.BindingFile, config);
                        Undo(Windows.ServiceFile, image);
                        if (exists && running) manager.Start();
                    }
                    catch { throw new Refused("ROLLBACK"); }
                    throw;
                }
                File.Delete(Windows.BindingFile + ".previous");
                File.Delete(Windows.ServiceFile + ".previous");
            }
        }

        static void Uninstall(SetupManager manager)
        {
            if (!Directory.Exists(Windows.DirectoryPath))
            {
                if (manager.Exists) throw new Refused("SERVICE_CONFLICT");
                return;
            }
            ProtectedStore.CheckDirectory();
            using (var guard = LockInstall())
            {
                bool running = manager.Stop();
                try
                {
                    Recover();
                    manager.Remove();
                }
                catch
                {
                    if (running && manager.Exists) manager.Start();
                    throw;
                }
                foreach (string file in ProtectedStore.KnownFiles()) File.Delete(file);
            }
            File.Delete(Windows.Maintenance);
            Directory.Delete(Windows.DirectoryPath, false);
        }

        static int Main(string[] args)
        {
            try
            {
                if (!Environment.Is64BitProcess ||
                    !new WindowsPrincipal(WindowsIdentity.GetCurrent()).IsInRole(
                        WindowsBuiltInRole.Administrator)) return 10;
                bool remove = args.Length == 1 && args[0] == "remove";
                if (!remove && (args.Length != 3 || args[0] != "install")) return 12;
                var binding = remove ? null : new Binding(args[1], args[2], SetupIdentity.UserSid());
                ProtectedStore.CheckRoot();
                using (var manager = new SetupManager())
                {
                    if (remove) Uninstall(manager);
                    else Install(manager, binding);
                }
                return 0;
            }
            catch (Refused error) { return ErrorCode(error.Message); }
            catch (UnauthorizedAccessException) { return 15; }
            catch (IOException) { return 23; }
            catch (Exception) { return 30; }
        }
    }
}
