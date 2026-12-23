using System;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

namespace DS4AnyGame.Bridge
{
    // The pinned daemon commits changes via MoveFileEx(REPLACE_EXISTING).
    // Record only file identity + write time, never read or edit its database.
    // This distinguishes a later, otherwise identical registration at recovery.
    internal static class Generation
    {
        [StructLayout(LayoutKind.Sequential)]
        struct Information
        {
            internal uint Attributes, CreatedLow, CreatedHigh, AccessLow, AccessHigh;
            internal uint WriteLow, WriteHigh, Volume, HighSize, LowSize, Links, HighId, LowId;
        }
        [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)]
        static extern SafeFileHandle CreateFile(string path, uint access, uint share,
            IntPtr security, uint creation, uint flags, IntPtr template);
        [DllImport("kernel32.dll", SetLastError=true)]
        static extern bool GetFileInformationByHandle(SafeFileHandle file, out Information info);

        internal static string Current()
        {
            string directory = Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData), "vDS");
            Windows.NoLink(directory);
            using (var handle = CreateFile(Path.Combine(directory, "vdsd.db"), 0x80, 7,
                IntPtr.Zero, 3, 0x00200000, IntPtr.Zero))
            {
                Information data;
                if (handle.IsInvalid || !GetFileInformationByHandle(handle, out data) ||
                    (data.Attributes & 0x410) != 0 || data.Links != 1)
                    throw new Refused("STORAGE");
                return String.Format(CultureInfo.InvariantCulture, "{0:X8}{1:X8}{2:X8}{3:X8}{4:X8}",
                    data.Volume, data.HighId, data.LowId, data.WriteHigh, data.WriteLow);
            }
        }
    }
}
