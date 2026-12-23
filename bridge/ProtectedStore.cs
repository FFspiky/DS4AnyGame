using System;
using System.IO;
using System.Security.AccessControl;
using System.Security.Principal;

namespace DS4AnyGame.Bridge
{
    internal static class ProtectedStore
    {
        internal static readonly SecurityIdentifier Admins = new SecurityIdentifier(
            WellKnownSidType.BuiltinAdministratorsSid, null);
        static readonly SecurityIdentifier SystemSid = new SecurityIdentifier(
            WellKnownSidType.LocalSystemSid, null);
        static readonly SecurityIdentifier Installer = new SecurityIdentifier(
            "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464");

        static bool Trusted(IdentityReference sid, bool parent)
        {
            return Admins.Equals(sid) || SystemSid.Equals(sid) || (parent && Installer.Equals(sid));
        }

        internal static void CheckSecurity(FileSystemSecurity acl, bool parent, bool folder)
        {
            if (!Trusted(acl.GetOwner(typeof(SecurityIdentifier)), parent))
                throw new Refused("UNSAFE_OWNER");
            if (!parent && folder && !acl.AreAccessRulesProtected)
                throw new Refused("UNSAFE_ACL");
            var descriptor = new RawSecurityDescriptor(acl.GetSecurityDescriptorBinaryForm(), 0);
            if (descriptor.DiscretionaryAcl == null) throw new Refused("UNSAFE_ACL");
            foreach (GenericAce ace in descriptor.DiscretionaryAcl)
            {
                if ((ace.AceFlags & AceFlags.InheritOnly) != 0) continue;
                var entry = ace as CommonAce;
                if (entry == null || entry.IsCallback) throw new Refused("UNSAFE_ACL");
                if (entry.AceQualifier == AceQualifier.AccessDenied) continue;
                if (entry.AceQualifier != AceQualifier.AccessAllowed)
                    throw new Refused("UNSAFE_ACL");
                if (Trusted(entry.SecurityIdentifier, parent)) continue;
                if (parent && (entry.AccessMask & ~0x1200a9) == 0) continue;
                throw new Refused("UNSAFE_ACL");
            }
        }

        internal static void CheckRoot()
        {
            if (String.IsNullOrEmpty(Windows.ProgramFiles) ||
                !Path.IsPathRooted(Windows.ProgramFiles)) throw new Refused("UNSAFE_PATH");
            Windows.NoLink(Windows.ProgramFiles);
            CheckSecurity(Directory.GetAccessControl(Windows.ProgramFiles), true, true);
        }

        internal static DirectorySecurity DirectoryAcl()
        {
            var acl = new DirectorySecurity();
            acl.SetAccessRuleProtection(true, false);
            acl.SetOwner(Admins);
            foreach (var sid in new[] { SystemSid, Admins })
                acl.AddAccessRule(new FileSystemAccessRule(sid, FileSystemRights.FullControl,
                    InheritanceFlags.ObjectInherit | InheritanceFlags.ContainerInherit,
                    PropagationFlags.None, AccessControlType.Allow));
            return acl;
        }

        internal static string[] KnownFiles()
        {
            return new[] { Windows.BindingFile, Windows.ReceiptFile, Windows.ServiceFile,
                Windows.BindingFile + ".new", Windows.ReceiptFile + ".new", Windows.ServiceFile + ".new",
                Windows.BindingFile + ".previous", Windows.ServiceFile + ".previous" };
        }

        internal static void CheckDirectory()
        {
            CheckRoot();
            Windows.NoLink(Windows.DirectoryPath);
            CheckSecurity(Directory.GetAccessControl(Windows.DirectoryPath), false, true);
            foreach (string file in Directory.GetFileSystemEntries(Windows.DirectoryPath))
            {
                if (!String.Equals(Windows.Maintenance, file, StringComparison.OrdinalIgnoreCase) &&
                    !Array.Exists(KnownFiles(), allowed =>
                    String.Equals(allowed, file, StringComparison.OrdinalIgnoreCase)))
                    throw new Refused("UNEXPECTED_FILE");
                try
                {
                    Windows.NoLink(file);
                    CheckSecurity(File.GetAccessControl(file), false, false);
                }
                catch (FileNotFoundException) { /* the service can retire its lease concurrently */ }
            }
        }
    }
}
