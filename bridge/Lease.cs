using System;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;

namespace DS4AnyGame.Bridge
{
    // Creation time is part of the capability. A recycled PID cannot renew
    // or release its predecessor's registration.
    internal sealed class Peer
    {
        internal readonly uint Id;
        internal readonly long Created;
        internal Peer(uint pid, long created) { Id = pid; Created = created; }
        internal bool Same(Peer other)
        {
            return other != null && Id == other.Id && Created == other.Created;
        }
    }

    internal enum Phase { None, Intent, Confirmed, Releasing }

    internal interface IReceipt
    {
        Phase Load();
        bool Unchanged();
        void Begin();
        void Save();
        void Releasing();
        void Clear();
    }

    internal sealed class Receipt : IReceipt
    {
        readonly string path;
        readonly Binding binding;
        readonly Func<string> generation;
        string recorded;
        internal Receipt(string file, Binding pad, Func<string> current)
        {
            path = file;
            binding = pad;
            generation = current;
        }

        public Phase Load()
        {
            if (!File.Exists(path)) return Phase.None;
            string raw = File.ReadAllText(path, Encoding.ASCII);
            if (!raw.StartsWith(binding.Configuration, StringComparison.Ordinal))
                throw new Refused("RECEIPT_MISMATCH");
            string body = raw.Substring(binding.Configuration.Length);
            if (body == "I") return Phase.Intent;
            if (!Regex.IsMatch(body, @"\A[CD][0-9A-F]{40}\z"))
                throw new Refused("RECEIPT_MISMATCH");
            recorded = body.Substring(1);
            return body[0] == 'C' ? Phase.Confirmed : Phase.Releasing;
        }

        public bool Unchanged() { return recorded != null && recorded == generation(); }

        void Persist(string content, bool replacing)
        {
            byte[] bytes = Encoding.ASCII.GetBytes(binding.Configuration + content);
            using (var file = new FileStream(path + ".new", FileMode.Create,
                FileAccess.Write, FileShare.None, 512, FileOptions.WriteThrough))
            {
                file.Write(bytes, 0, bytes.Length);
                file.Flush(true);
            }
            if (replacing) File.Replace(path + ".new", path, null);
            else File.Move(path + ".new", path);
        }

        public void Begin() { recorded = null; Persist("I", false); }
        public void Save() { recorded = generation(); Persist("C" + recorded, true); }
        public void Releasing() { Persist("D" + recorded, true); }
        public void Clear() { File.Delete(path); recorded = null; }
    }

    // Single-threaded. The service's pipe thread is also the watchdog.
    // An orphan is never inherited by a new process. Read-only status
    // checks intentionally do not keep a lease alive.
    internal sealed class ControllerLease
    {
        internal const int LeaseSeconds = 22;
        internal const int DisconnectSeconds = 16;
        readonly Binding pad;
        readonly IController controller;
        readonly IReceipt receipt;
        readonly Func<double> time;
        readonly Func<Peer,bool> alive;
        Peer owner;
        bool attached;
        bool cleanup;
        bool review;
        double lastRenewal;
        double? offlineSince;
        double nextCheck;
        double retryAt;

        internal ControllerLease(Binding binding, IController io, IReceipt journal,
            Func<double> clock, Func<Peer,bool> isAlive)
        {
            pad = binding;
            controller = io;
            receipt = journal;
            time = clock;
            alive = isAlive;
            Phase phase = receipt.Load();
            cleanup = phase != Phase.None;
            attached = phase == Phase.Confirmed;
            review = cleanup && !attached;
        }

        internal bool Review { get { return review; } }
        internal bool Pending { get { return cleanup; } }
        internal bool Attached { get { return attached; } }

        void Forget()
        {
            // Even if disk cleanup fails, do not ever detach again on the
            // basis of an address that we know has changed hands.
            attached = false;
            review = false;
            owner = null;
            offlineSince = null;
            cleanup = true;
            receipt.Clear();
            retryAt = 0;
            cleanup = false;
        }

        Row Current()
        {
            Row row = controller.Registration();
            if (attached && (row == null || !row.Matches(pad)))
            {
                Forget();
                return null;
            }
            if (row != null && !row.Matches(pad)) throw new Refused("REGISTERED");
            return row;
        }

        void Uncertain()
        {
            // This covers a lost success acknowledgment and a changed vDS
            // database. Either way the next requests are strictly read-only.
            attached = false;
            owner = null;
            cleanup = review = true;
            retryAt = time() + 3;
        }

        void Release()
        {
            cleanup = true;
            retryAt = time() + 3;
            if (review)
            {
                var existing = controller.Registration();
                if (existing == null || !existing.Matches(pad)) Forget();
                return;
            }
            if (attached)
            {
                if (Current() == null) return;
                if (!receipt.Unchanged())
                {
                    Uncertain();
                    throw new Refused("REVIEW");
                }
                receipt.Releasing();
                try { controller.Detach(); }
                catch (Exception) { Uncertain(); throw; }
            }
            Forget();
        }

        internal void Tick()
        {
            double now = time();
            if (now < nextCheck) return;
            nextCheck = now + 0.5;
            if (!cleanup && attached)
            {
                if (owner == null || now - lastRenewal >= LeaseSeconds ||
                    (offlineSince.HasValue && now - offlineSince.Value >= DisconnectSeconds) ||
                    !alive(owner)) cleanup = true;
            }
            if (cleanup && now >= retryAt) TryRelease();
        }

        internal void TryRelease()
        {
            if (!attached && !cleanup) return;
            try { Release(); }
            catch (Exception) { retryAt = time() + 3; }
        }

        string Status(Peer caller)
        {
            return "{\"OK\":true,\"protocol\":1,\"version\":\"" + Protocol.Version + "\"," +
                pad.Identity + ",\"owned\":" + Protocol.Yes(attached) +
                ",\"busy\":" + Protocol.Yes(owner != null && !owner.Same(caller)) +
                ",\"cleanup\":" + Protocol.Yes(cleanup) +
                ",\"review\":" + Protocol.Yes(review) + "}";
        }

        Row Target()
        {
            Row target = controller.Target();
            if (target != null && target.Profile != null && target.Profile != pad.Profile)
                throw new Refused("MODEL_MISMATCH");
            return target;
        }

        string Attach(Peer caller)
        {
            if (attached) throw new Refused("REGISTERED");
            var target = Target();
            if (target == null || target.Online != true) throw new Refused("OFFLINE");
            if (target.Registered != false || Current() != null) throw new Refused("REGISTERED");
            if (!alive(caller)) throw new Refused("OWNER_GONE");
            // Persist before sending the write. A stale intent requires
            // reconciliation and is never itself evidence of ownership.
            try { receipt.Begin(); }
            catch (Exception) { throw new Refused("STORAGE"); }
            try { controller.Attach(); }
            catch (Refused error)
            {
                if (error.Message == "REGISTERED" || error.Message == "REJECTED" ||
                    error.Message == "MODEL_MISMATCH" || error.Message == "ENUMERATION")
                    Forget();
                else Uncertain();
                throw;
            }
            catch (Exception) { Uncertain(); throw; }
            attached = true;
            owner = caller;
            lastRenewal = time();
            offlineSince = lastRenewal;
            try { receipt.Save(); }
            catch (Exception)
            {
                TryRelease();
                throw new Refused("STORAGE");
            }
            return "{\"OK\":true," + pad.Identity + ",\"ports\":[]}";
        }

        string List()
        {
            var row = Current();
            if (row == null) return Protocol.Empty;
            bool online = row.Connected == true;
            if ((online && !Regex.IsMatch(row.Path ?? "", @"\Ausbip://127\.0\.0\.1:3240/1-[1-4]\z")) ||
                (!online && !String.IsNullOrEmpty(row.Path))) throw new Refused("DAEMON_REPLY");
            if (attached)
            {
                lastRenewal = time();
                if (online) offlineSince = null;
                else if (!offlineSince.HasValue) offlineSince = lastRenewal;
            }
            return "{\"OK\":true," + pad.Identity + ",\"ports\":[],\"connected\":" +
                Protocol.Yes(online) + ",\"managed\":" + Protocol.Yes(attached) +
                ",\"path\":\"" + row.Path + "\"}";
        }

        internal string Handle(Peer caller, char operation)
        {
            if (caller == null) throw new Refused("UNAUTHORIZED");
            Tick();
            if (operation == 'S') return Status(caller);
            if (review) throw new Refused("REVIEW");
            if (cleanup) throw new Refused("CLEANUP");
            if (owner != null && !owner.Same(caller)) throw new Refused("BUSY");
            switch (operation)
            {
                case 'T':
                    var target = Target();
                    if (target == null) return Protocol.Empty;
                    return "{\"OK\":true," + pad.Identity + ",\"online\":" +
                        Protocol.Yes(target.Online == true) + ",\"registered\":" +
                        Protocol.Yes(target.Registered == true) + "}";
                case 'A': return Attach(caller);
                case 'L': return List();
                case 'D':
                    if (!attached || owner == null) throw new Refused("NOT_OWNED");
                    Release();
                    return "{\"OK\":true," + pad.Identity + "}";
                default: throw new Refused("INVALID_REQUEST");
            }
        }
    }
}
