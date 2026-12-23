// Compiled only into an unprivileged, test-only executable. Never installed.
using System;
using System.Diagnostics;
using System.IO;
using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Text;
using System.Threading;
using Microsoft.Win32.SafeHandles;

namespace DS4AnyGame.Bridge
{
    internal static class SelfTest
    {
        const string Address = "02:00:00:00:00:01";
        static readonly string User = WindowsIdentity.GetCurrent().User.Value;
        static readonly string Id = Process.GetCurrentProcess().Id.ToString();
        static readonly Binding Pad = new Binding(Address, "ds5", User);
        static readonly Peer Client = new Peer(11, 100);
        static int passed;

        static void Check(bool ok, string name)
        {
            if (!ok) throw new Exception("Failed " + name);
            passed++;
        }
        static void Denied(Action operation, string code)
        {
            try { operation(); }
            catch (Refused e) { Check(e.Message == code || code == "*", "expected " + code + " got " + e.Message); return; }
            throw new Exception("Expected " + code);
        }
        static string Fixture(string name)
        {
            return File.ReadAllText("tests/fixtures/vds/" + name + ".jsonl").Replace("\r\n", "\n");
        }

        sealed class EmulatedController : IController
        {
            internal int Attaches, Detaches;
            internal bool Offline, Busy, FailNextLookup, DropDetachAck, DropAttachAck, PretendDetach;
            internal Row Device;
            public Row Target()
            {
                return new Row { Address = Address, Online = !Offline, Registered = Busy };
            }
            public Row Registration()
            {
                if (FailNextLookup) { FailNextLookup = false; throw new Refused("DAEMON_TIMEOUT"); }
                return Device;
            }
            public void Attach()
            {
                if (Device != null) throw new Refused("REGISTERED");
                ++Attaches;
                Device = new Row { Address = Address, Profile = "ds5", Ports = new int[0],
                    Connected = true, Path = "usbip://127.0.0.1:3240/1-1" };
                if (DropAttachAck) throw new Refused("DAEMON_TIMEOUT");
            }
            public void Detach()
            {
                ++Detaches;
                if (!PretendDetach) Device = null;
                if (DropDetachAck) throw new Refused("DAEMON_TIMEOUT");
            }
        }
        sealed class Note : IReceipt
        {
            internal bool Stored, Replaced, Fail;
            internal Phase State;
            public Phase Load() { return State; }
            public void Begin() { State = Phase.Intent; }
            public void Releasing() { State = Phase.Releasing; }
            public bool Unchanged() { return !Replaced; }
            public void Save() { if (Fail) throw new IOException(); Stored = true; State = Phase.Confirmed; }
            public void Clear() { Stored = false; State = Phase.None; }
        }
        sealed class Rig
        {
            internal bool Alive = true;
            internal double Seconds;
            internal Note Journal = new Note();
            internal EmulatedController Controller = new EmulatedController();
            internal ControllerLease Lease;
            internal Rig() { Restart(); }
            internal void Restart()
            {
                Lease = new ControllerLease(Pad, Controller, Journal, () => Seconds, p => Alive);
            }
            internal string Request(char code) { return Lease.Handle(Client, code); }
            internal void Advance(double seconds) { Seconds += seconds; Lease.Tick(); }
        }

        static void ContractCases()
        {
            string physical = @"BTHENUM\{00001124-0000-1000-8000-00805F9B34FB}_VID&0002054C_PID&0CE6\7&1FA2F71E&0&020000000001_C00000000";
            Check(Physical.Matches(Pad, physical), "bluetooth PnP");
            Check(!Physical.Matches(Pad, physical.Replace("0CE6", "0DF2")), "wrong model");
            Check(!Physical.Matches(Pad, physical.Replace("020000000001", "020000000002")), "wrong address");
            Denied(() => new Binding("bad", "ds5", User), "INVALID_BINDING");
            Denied(() => new Binding(Address, "other", User), "INVALID_BINDING");
            Denied(() => new Binding(Address, "ds5", "S-1-5-18"), "INVALID_OWNER");
            foreach (string invalid in new[] { "", "DSB1:A\n", "DSB1:Z", "DSB1:S\0", "DSB1:AT", "DSB2:D", "DSB1:" })
                Denied(() => Protocol.Parse(Encoding.ASCII.GetBytes(invalid), invalid.Length), "INVALID_REQUEST");
            foreach (char op in "STLAD")
                Check(Protocol.Parse(Encoding.ASCII.GetBytes("DSB1:" + op), 6) == op, "request");
            string request = "";
            string reply = "";
            var daemon = new Vds(Pad, cmd => { request = cmd; return reply; }, _ => {});
            reply = Fixture("list-targets");
            Check(daemon.Target().Online == true && request == Fixture("request-list-targets"), "target");
            reply = Fixture("list-targets-other-only");
            Check(daemon.Target() == null, "bound only");
            reply = Fixture("list-targets-offline");
            Check(daemon.Target().Online == false, "target offline");
            reply = Fixture("list-targets-registered");
            Check(daemon.Target().Registered == true, "already registered");
            foreach (string name in new[] { "list-before", "list-empty" })
            {
                reply = Fixture(name);
                Check(daemon.Registration() == null && request == Fixture("request-list"), "empty");
            }
            reply = Fixture("list-disconnected");
            Check(daemon.Registration().Connected == false, "disconnected");
            reply = Fixture("list-connected");
            Check(daemon.Registration().Path.EndsWith("1-2"), "other address excluded");
            reply = Fixture("list-profile-changed");
            Check(!daemon.Registration().Matches(Pad), "profile changed");
            reply = Fixture("list-connected") + Fixture("list-connected");
            Denied(() => daemon.Registration(), "DUPLICATE_ADDRESS");
            reply = Fixture("attach-ok");
            daemon.Attach();
            Check(request == Fixture("request-attach"), "attach frame");
            foreach (string name in new[] { "attach-duplicate", "attach-edge-ok", "attach-fixed-port-rejected",
                "attach-missing-ports", "attach-rejected", "error-daemon-stopping", "error-list-unknown-field" })
            {
                reply = Fixture(name);
                Denied(daemon.Attach, "*");
            }
            var ack = Fixture("attach-ok");
            foreach (string invalid in new[] { "\n", ack.Trim(), ack + ack, ack.Replace("true", "\"true\""),
                ack.Replace("true", "1"), ack.Replace("true", "true,\"OK\":true"),
                ack.Replace(",\"error\":\"\"", ""), ack.Replace("[]", "[0]"), ack.Replace("[]", "[\"0\"]"),
                ack.Replace("[]", "null"), ack.Replace("[]", "[0,0]"), ack.Replace("[]", "[] ,\"z\":\"\""),
                ack.Replace(Address, "02:00:00:00:00:02"), ack + new String('a',4100) + "\n", "", null })
            {
                reply = invalid;
                Denied(daemon.Attach, "*");
            }
            reply = Fixture("detach-ok");
            daemon.Detach();
            Check(request == Fixture("request-detach"), "detach frame");
            reply = Fixture("detach-not-registered");
            daemon.Detach();
            var edge = new Vds(new Binding(Address, "dse", User), cmd => { request = cmd; return reply; }, _ => {});
            reply = Fixture("attach-edge-ok");
            edge.Attach();
            Check(request == Fixture("request-attach-edge"), "edge attachment");
            reply = Fixture("list-edge-connected");
            Check(edge.Registration().Profile == "dse", "edge list");
        }

        static void LeaseCases()
        {
            var r = new Rig();
            Denied(() => r.Request('D'), "NOT_OWNED");
            Denied(() => r.Lease.Handle(null, 'A'), "UNAUTHORIZED");
            r.Controller.Busy = true;
            Denied(() => r.Request('A'), "REGISTERED");
            r.Controller.Busy = false;
            r.Controller.Offline = true;
            Denied(() => r.Request('A'), "OFFLINE");
            r.Controller.Offline = false;
            r.Request('A');
            Check(r.Journal.Stored && r.Lease.Attached && r.Controller.Attaches == 1, "acknowledged");
            Denied(() => r.Request('A'), "REGISTERED");
            var replacement = new Peer(Client.Id, Client.Created + 1);
            foreach (char op in "DTLA") Denied(() => r.Lease.Handle(replacement, op), "BUSY");
            Check(r.Lease.Handle(replacement, 'S').Contains("\"busy\":true"), "busy");
            Check(r.Request('L').Contains("usbip://127.0.0.1:3240/1-1"), "sanitized list");
            r.Controller.Device.Path = "unexpected";
            Denied(() => r.Request('L'), "DAEMON_REPLY");
            r.Controller.Device.Path = "usbip://127.0.0.1:3240/1-1";
            r.Advance(14);
            r.Request('L');
            r.Advance(14);
            Check(r.Lease.Attached, "heartbeat");
            r.Request('S');
            r.Advance(9);
            Check(!r.Lease.Attached && !r.Journal.Stored && r.Controller.Detaches == 1, "missed heartbeat");
            r.Request('A');
            r.Alive = false;
            r.Advance(1);
            Check(!r.Lease.Attached && r.Controller.Detaches == 2, "dead client");
            r.Alive = true;
            r.Request('A');
            r.Controller.Device.Connected = false;
            r.Controller.Device.Path = "";
            r.Request('L');
            r.Advance(10);
            r.Request('L');
            r.Advance(7);
            Check(!r.Lease.Attached && r.Controller.Detaches == 3, "offline expired");
            r.Request('A');
            r.Restart();
            r.Advance(1);
            Check(!r.Lease.Attached && r.Controller.Detaches == 4, "restart cleanup");
            r.Request('A');
            r.Controller.FailNextLookup = true;
            r.Lease.TryRelease();
            Check(r.Journal.Stored && r.Lease.Pending, "retain pending");
            r.Advance(4);
            Check(!r.Lease.Attached && r.Controller.Detaches == 5, "recovered");
            r.Request('A');
            r.Controller.Device.Profile = "dse";
            Check(r.Request('L') == Protocol.Empty, "lost ownership");
            r.Lease.TryRelease();
            Check(r.Controller.Detaches == 5, "different profile preserved");
            r.Controller.Device = null;
            r.Request('A');
            r.Journal.Replaced = true;
            Denied(() => r.Request('D'), "REVIEW");
            Check(r.Journal.Stored && r.Lease.Review && r.Controller.Detaches == 5, "same profile replaced");
            r.Advance(4);
            Check(r.Journal.Stored && r.Lease.Review && r.Controller.Detaches == 5, "read only");
            r.Controller.Device = null;
            r.Advance(4);
            Check(!r.Journal.Stored && !r.Lease.Pending, "conflict resolved");
            r = new Rig();
            r.Journal.Fail = true;
            Denied(() => r.Request('A'), "STORAGE");
            Check(r.Controller.Detaches == 1 && !r.Lease.Attached, "journal rollback");
            r = new Rig();
            r.Request('A');
            r.Controller.DropDetachAck = true;
            Denied(() => r.Request('D'), "DAEMON_TIMEOUT");
            r.Advance(4);
            Check(r.Controller.Detaches == 1 && !r.Lease.Attached, "lost reply without replay");
            r = new Rig();
            r.Controller.DropAttachAck = true;
            Denied(() => r.Request('A'), "DAEMON_TIMEOUT");
            Check(r.Lease.Review && r.Journal.State == Phase.Intent, "unconfirmed attach durable");
            r.Restart();
            r.Advance(10);
            Denied(() => r.Request('D'), "REVIEW");
            Check(r.Controller.Detaches == 0 && r.Lease.Pending, "unconfirmed registration never removed");
            r.Controller.Device = null;
            r.Advance(6);
            Check(!r.Lease.Pending, "orphan externally retired");
            r = new Rig();
            r.Request('A');
            r.Controller.DropDetachAck = r.Controller.PretendDetach = true;
            Denied(() => r.Request('D'), "DAEMON_TIMEOUT");
            r.Restart();
            r.Advance(10);
            r.Advance(10);
            Check(r.Lease.Review && r.Controller.Detaches == 1, "uncertain removal never replayed");
            r = new Rig();
            r.Request('A');
            r.Controller.Device = null;
            r.Request('D');
            Check(r.Controller.Detaches == 0 && !r.Journal.Stored, "registration removed");
        }

        static void AclCases()
        {
            ProtectedStore.CheckRoot();
            if (Environment.UserInteractive && Process.GetCurrentProcess().SessionId != 0)
                Check(SetupIdentity.UserSid() == User, "interactive session");
            Check(Setup.ErrorCode("INVALID_OWNER") == 11, "setup status");
            var acl = ProtectedStore.DirectoryAcl();
            ProtectedStore.CheckSecurity(acl, false, true);
            acl.AddAccessRule(new FileSystemAccessRule(new SecurityIdentifier(User),
                FileSystemRights.Modify, AccessControlType.Allow));
            Denied(() => ProtectedStore.CheckSecurity(acl, false, true), "UNSAFE_ACL");
            var dacl = new RawSecurityDescriptor(LocalPipe.Descriptor(User), 0).DiscretionaryAcl;
            Check(dacl.Count == 2, "limited principals");
            var ace = (CommonAce)dacl[1];
            Check(ace.SecurityIdentifier.Value == User && (ace.AccessMask & 4) == 0, "no create instance");
            var me = Process.GetCurrentProcess();
            Check(Windows.Alive(new Peer((uint)me.Id, me.StartTime.ToFileTime())), "physical client");
            Check(!Windows.Alive(new Peer((uint)me.Id, 1)), "reused PID");
            string path = Path.Combine(Path.GetTempPath(), Guid.NewGuid().ToString("N"));
            try
            {
                var journal = new Receipt(path, Pad, () => new string('F', 40));
                journal.Begin();
                Check(journal.Load() == Phase.Intent, "intent on disk");
                journal.Save();
                var recovered = new Receipt(path, Pad, () => new string('F', 40));
                Check(recovered.Load() == Phase.Confirmed && recovered.Unchanged(), "durable receipt");
                var changed = new Receipt(path, Pad, () => new string('A', 40));
                Check(changed.Load() == Phase.Confirmed && !changed.Unchanged(), "foreign database");
                var other = new Receipt(path, new Binding(Address, "dse", User), () => "");
                Denied(() => other.Load(), "RECEIPT_MISMATCH");
                journal.Releasing();
                Check(recovered.Load() == Phase.Releasing, "releasing on disk");
                journal.Clear();
                Check(journal.Load() == Phase.None, "retired receipt");
            }
            finally { File.Delete(path); File.Delete(path + ".new"); }

            var note = new Receipt(path, Pad, () => { throw new IOException(); });
            var device = new EmulatedController();
            var lease = new ControllerLease(Pad, device, note, () => 1, p => true);
            try
            {
                Denied(() => lease.Handle(Client, 'A'), "STORAGE");
                Check(lease.Review && note.Load() == Phase.Intent && device.Detaches == 0,
                    "generation unavailable retains unconfirmed evidence");
            }
            finally { File.Delete(path); File.Delete(path + ".new"); }
        }

        [DllImport("kernel32.dll", SetLastError=true)]
        static extern bool WriteFile(SafePipeHandle file, byte[] data, int length,
            out int sent, IntPtr overlapped);

        static void TransactionCase(string response, bool stall)
        {
            string name = "DS4AnyGame.Upstream.Test." + Id;
            using (var pipe = new NamedPipeServerStream(name, PipeDirection.InOut, 1,
                PipeTransmissionMode.Message, PipeOptions.None))
            {
                bool seen = false;
                bool sent = false;
                var task = new Thread(() =>
                {
                    pipe.WaitForConnection();
                    byte[] data = new byte[512];
                    int received = pipe.Read(data, 0, data.Length);
                    seen = Encoding.ASCII.GetString(data, 0, received) == Fixture("request-list");
                    if (stall) Thread.Sleep(240);
                    else
                    {
                        byte[] output = Encoding.UTF8.GetBytes(response);
                        int bytes;
                        sent = WriteFile(pipe.SafePipeHandle, output, output.Length, out bytes, IntPtr.Zero);
                    }
                    pipe.Disconnect();
                }) { IsBackground = true };
                task.Start();
                bool verified = false;
                Func<string> send = () => Upstream.Transaction(@"\\.\pipe\" + name, Fixture("request-list"),
                    handle => { verified = true; }, stall ? 80 : 1200);
                if (stall) Denied(() => send(), "DAEMON_TIMEOUT");
                else Check(send() == response, "real message transaction");
                Check(task.Join(2000) && seen && verified && (sent || stall), "peer completion");
            }
        }

        static void TestServer(bool otherUser)
        {
            var controller = new EmulatedController();
            var clock = Stopwatch.StartNew();
            var pad = otherUser ? new Binding(Address, "ds5", "S-1-5-21-11111111-22222222-33333333-1999") : Pad;
            var lease = new ControllerLease(pad, controller, new Note(),
                () => clock.Elapsed.TotalSeconds, Windows.Alive);
            using (var stop = new ManualResetEvent(false))
            using (var listener = new LocalPipe(@"\\.\pipe\DS4AnyGame.Test." + Id, pad, lease, stop))
            {
                var worker = new Thread(listener.Run) { IsBackground = true };
                worker.Start();
                Console.WriteLine("READY");
                Console.ReadLine();
                stop.Set();
                Check(worker.Join(3000), "stop server");
                Console.WriteLine("END {0} {1}", controller.Attaches, controller.Detaches);
            }
        }

        static int Main(string[] args)
        {
            try
            {
                if (args.Length == 1 && args[0] == "local-check")
                {
                    var pad = new Binding(Console.ReadLine(), Console.ReadLine(), SetupIdentity.UserSid());
                    Physical.Check(pad);
                    ProtectedStore.CheckRoot();
                    Check(Windows.ServicePid("vdsd") != 0, "vDS is running");
                    using (var file = File.OpenRead(Windows.DaemonFile))
                        Check(Windows.Digest(file) == Windows.DaemonDigest, "trusted vDS binary");
                    Check(Generation.Current().Length == 40, "read-only registration identity");
                    Console.WriteLine("PASS Bluetooth model, user, storage, vDS process and digest");
                }
                else if (args.Length == 1 && (args[0] == "server" || args[0] == "other"))
                    TestServer(args[0] == "other");
                else
                {
                    ContractCases();
                    LeaseCases();
                    AclCases();
                    TransactionCase(Fixture("list-empty"), false);
                    TransactionCase(Fixture("list-connected"), false);
                    TransactionCase("", true);
                    Console.WriteLine("PASS {0} checks", passed);
                }
                return 0;
            }
            catch (Exception e) { Console.Error.WriteLine(e.ToString()); return 1; }
        }
    }
}
