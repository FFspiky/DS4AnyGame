using System;
using System.Runtime.InteropServices;
using System.Security.Principal;

namespace DS4AnyGame.Bridge
{
    // Resolve the actual interactive desktop user, including over-the-shoulder
    // UAC. An administrator's alternate credential is not the beneficiary.
    internal static class SetupIdentity
    {
        [DllImport("wtsapi32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
        static extern bool WTSQuerySessionInformation(IntPtr server, int session, int info,
            out IntPtr data, out uint length);
        [DllImport("wtsapi32.dll")]
        static extern void WTSFreeMemory(IntPtr data);

        static string SessionField(int kind)
        {
            IntPtr data;
            uint length;
            if (!WTSQuerySessionInformation(IntPtr.Zero, -1, kind, out data, out length))
                throw new Refused("INVALID_OWNER");
            try
            {
                if (length < 4 || length > 2048 || data == IntPtr.Zero) throw new Refused("INVALID_OWNER");
                return Marshal.PtrToStringUni(data);
            }
            finally { WTSFreeMemory(data); }
        }

        internal static string UserSid()
        {
            try
            {
                var interactive = new NTAccount(SessionField(7), SessionField(5));
                return ((SecurityIdentifier)interactive.Translate(typeof(SecurityIdentifier))).Value;
            }
            catch (IdentityNotMappedException) { throw new Refused("INVALID_OWNER"); }
        }
    }
}
