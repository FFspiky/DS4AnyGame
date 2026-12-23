// DS4AnyGame's small broker protocol. The unprivileged client can send exactly
// one of five fixed requests. Only validated service configuration enters vDS.
using System;
using System.Collections.Generic;
using System.IO;
using System.Xml;
using System.Xml.Linq;
using System.Runtime.Serialization.Json;
using System.Security.Principal;
using System.Text;
using System.Text.RegularExpressions;

namespace DS4AnyGame.Bridge
{
    internal sealed class Refused : Exception
    {
        internal Refused(string reason) : base(reason) { }
    }

    internal sealed class Binding
    {
        internal readonly string Address;
        internal readonly string Profile;
        internal readonly string Sid;

        internal Binding(string address, string profile, string sid)
        {
            if (address == null || !Regex.IsMatch(address, @"\A[0-9a-f]{2}(:[0-9a-f]{2}){5}\z") ||
                address == "00:00:00:00:00:00" || address == "ff:ff:ff:ff:ff:ff" ||
                (profile != "ds5" && profile != "dse"))
                throw new Refused("INVALID_BINDING");
            SecurityIdentifier owner = new SecurityIdentifier(sid);
            if (owner.Value != sid || !owner.IsAccountSid() ||
                (!sid.StartsWith("S-1-5-21-", StringComparison.Ordinal) &&
                 !sid.StartsWith("S-1-12-1-", StringComparison.Ordinal)))
                throw new Refused("INVALID_OWNER");
            Address = address;
            Profile = profile;
            Sid = sid;
        }

        internal string Identity
        {
            get { return "\"address\":\"" + Address + "\",\"profile\":\"" + Profile + "\""; }
        }

        internal string Configuration
        {
            get { return Sid + "\n" + Address + "\n" + Profile + "\n"; }
        }

        internal static Binding Load(string path)
        {
            string[] fields = File.ReadAllLines(path, Encoding.ASCII);
            if (fields.Length != 3) throw new Refused("INVALID_BINDING");
            return new Binding(fields[1], fields[2], fields[0]);
        }
    }

    // No polymorphic deserialization or client JSON. Only the pinned local
    // vDS daemon's typed JSON lines are decoded here.
    internal sealed class Row
    {
        internal string Address { get; set; }
        internal string Profile { get; set; }
        internal int[] Ports { get; set; }
        internal string Path { get; set; }
        internal bool? Ok { get; set; }
        internal string Error { get; set; }
        internal bool? Registered { get; set; }
        internal bool? Online { get; set; }
        internal bool? Connected { get; set; }

        static void Require(bool valid)
        {
            if (!valid) throw new Refused("DAEMON_REPLY");
        }

        // DataContractJsonSerializer alone coerces strings such as "true".
        // Validate the JSON types and keys before admitting a daemon reply.
        internal static Row Parse(string line, string kind)
        {
            var quotas = new XmlDictionaryReaderQuotas
            {
                MaxDepth = 5, MaxStringContentLength = 4096, MaxArrayLength = 8,
                MaxBytesPerRead = 4096, MaxNameTableCharCount = 256
            };
            XElement root;
            try
            {
                using (var reader = JsonReaderWriterFactory.CreateJsonReader(
                    Encoding.UTF8.GetBytes(line), quotas))
                    root = XElement.Load(reader);
            }
            catch (XmlException) { throw new Refused("DAEMON_REPLY"); }
            Require((string)root.Attribute("type") == "object");
            var fields = new Dictionary<string,XElement>(StringComparer.Ordinal);
            foreach (var field in root.Elements())
            {
                string key = field.Name.LocalName;
                Require(field.Name.Namespace == XNamespace.None && !fields.ContainsKey(key));
                fields.Add(key, field);
            }
            Func<string,string,string> read = (key, type) =>
            {
                XElement field;
                Require(fields.TryGetValue(key, out field) && (string)field.Attribute("type") == type);
                return field.Value;
            };
            Func<string,bool> flag = key =>
            {
                string value = read(key, "boolean");
                Require(value == "true" || value == "false");
                return value == "true";
            };
            var row = new Row();
            if (fields.ContainsKey("OK"))
            {
                row.Ok = flag("OK");
                row.Error = read("error", "string");
                if (row.Ok == false && !fields.ContainsKey("address"))
                    throw new Refused("DAEMON_REPLY");
            }
            row.Address = read("address", "string");
            Require((row.Ok == false && row.Address == "") ||
                Regex.IsMatch(row.Address, @"\A[0-9a-f]{2}(:[0-9a-f]{2}){5}\z"));
            if (kind == "targets")
            {
                Require(fields.Count == 4 && row.Ok == null);
                read("name", "string");
                row.Online = flag("online");
                row.Registered = flag("registered");
            }
            else if (kind == "detach") Require(fields.Count == 3 && row.Ok != null);
            else
            {
                Require(fields.Count == 5);
                if (kind == "list")
                {
                    Require(row.Ok == null);
                    row.Path = read("path", "string");
                    row.Connected = flag("connected");
                }
                else Require(kind == "attach" && row.Ok != null);
                row.Profile = read("profile", "string");
                read("ports", "array");
                var ports = new List<int>();
                foreach (var port in fields["ports"].Elements())
                {
                    Require((string)port.Attribute("type") == "number" &&
                        Regex.IsMatch(port.Value, @"\A[0-3]\z"));
                    int n = port.Value[0] - '0';
                    Require(!ports.Contains(n));
                    ports.Add(n);
                }
                row.Ports = ports.ToArray();
            }
            return row;
        }

        internal bool Matches(Binding pad)
        {
            return Address == pad.Address && Profile == pad.Profile && Ports != null && Ports.Length == 0;
        }
    }

    internal interface IController
    {
        Row Target();
        Row Registration();
        void Attach();
        void Detach();
    }

    internal sealed class Vds : IController
    {
        readonly Binding pad;
        readonly Func<string,string> exchange;
        readonly Action<Binding> validate;

        internal Vds(Binding value, Func<string,string> io, Action<Binding> check)
        {
            pad = value;
            exchange = io;
            validate = check;
        }

        static List<Row> Read(string reply, string kind)
        {
            if (reply == null || reply.Length > 32768 || (reply.Length > 0 && !reply.EndsWith("\n")))
                throw new Refused("DAEMON_REPLY");
            var items = new List<Row>();
            string[] lines = reply.Split('\n');
            for (int i = 0; i < lines.Length - 1; i++)
            {
                string line = lines[i];
                if (items.Count >= 128 || line.Length == 0 || line.Length > 4096)
                    throw new Refused("DAEMON_REPLY");
                items.Add(Row.Parse(line, kind));
            }
            return items;
        }

        Row Lookup(string request, string kind)
        {
            Row found = null;
            foreach (Row item in Read(exchange(request), kind))
            {
                if (item.Ok == false) throw new Refused("DAEMON_REPLY");
                if (item.Address != pad.Address) continue;
                if (found != null) throw new Refused("DUPLICATE_ADDRESS");
                found = item;
            }
            return found;
        }

        public Row Target()
        {
            var item = Lookup("{\"command\":\"list-targets\"}\n", "targets");
            if (item != null && (!item.Registered.HasValue || !item.Online.HasValue))
                throw new Refused("DAEMON_REPLY");
            return item;
        }

        public Row Registration()
        {
            var item = Lookup("{\"command\":\"list\"}\n", "list");
            if (item != null && (!item.Connected.HasValue || item.Ports == null ||
                item.Profile == null || item.Path == null))
                throw new Refused("DAEMON_REPLY");
            return item;
        }

        public void Attach()
        {
            validate(pad);
            var rows = Read(exchange("{\"command\":\"attach\"," + pad.Identity + ",\"ports\":[]}\n"), "attach");
            if (rows.Count == 1 && rows[0].Ok == false)
                throw new Refused(rows[0].Error == "address is already registered" ? "REGISTERED" : "REJECTED");
            if (rows.Count != 1 || rows[0].Ok != true || !String.IsNullOrEmpty(rows[0].Error) ||
                !rows[0].Matches(pad)) throw new Refused("ATTACH_UNCONFIRMED");
        }

        public void Detach()
        {
            var rows = Read(exchange("{\"command\":\"detach\",\"address\":\"" + pad.Address + "\"}\n"), "detach");
            if (rows.Count != 1) throw new Refused("DETACH_UNCONFIRMED");
            if (rows[0].Ok == false && rows[0].Error == "address is not registered" &&
                rows[0].Address == "") return;
            if (rows[0].Address != pad.Address) throw new Refused("DETACH_UNCONFIRMED");
            if (rows[0].Ok != true || !String.IsNullOrEmpty(rows[0].Error))
                throw new Refused("DETACH_UNCONFIRMED");
        }
    }

    internal static class Protocol
    {
        internal const string Version = "0.3.0";
        internal const string Name = "DS4AnyGameBridge";
        internal const string Pipe = @"\\.\pipe\DS4AnyGame.Bridge.v1";
        internal const string DaemonPipe = @"\\.\pipe\vdsd";
        internal const string Prefix = "DSB1:";
        internal const string Empty = "{\"OK\":true,\"empty\":true}";
        internal static char Parse(byte[] data, int size)
        {
            if (size != 6 || Encoding.ASCII.GetString(data,0,5) != Prefix ||
                "STLAD".IndexOf((char)data[5]) < 0) throw new Refused("INVALID_REQUEST");
            return (char)data[5];
        }
        internal static string Yes(bool value) { return value ? "true" : "false"; }
        internal static string Failure(string code)
        {
            if (!Regex.IsMatch(code,@"\A[A-Z_]{1,48}\z")) code = "UNAVAILABLE";
            return "{\"OK\":false,\"error\":\"" + code + "\"}";
        }
    }
}
