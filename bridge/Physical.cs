using System;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;

namespace DS4AnyGame.Bridge
{
    // vDS list-targets has no product ID. Correlate the Bluetooth HID service
    // node with this address without opening the physical or virtual gamepad.
    internal static class Physical
    {
        [DllImport("cfgmgr32.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
        static extern uint CM_Get_Device_ID_List_SizeW(out int count, string filter, uint flags);
        [DllImport("cfgmgr32.dll", CharSet=CharSet.Unicode, ExactSpelling=true)]
        static extern uint CM_Get_Device_ID_ListW(string filter, [Out] char[] data, int count, uint flags);
        const uint Present = 0x101;

        internal static bool Matches(Binding pad, string device)
        {
            string prefix = @"BTHENUM\{00001124-0000-1000-8000-00805F9B34FB}_VID&0002054C_PID&" +
                (pad.Profile == "ds5" ? "0CE6" : "0DF2") + "\\";
            if (!device.StartsWith(prefix, StringComparison.OrdinalIgnoreCase)) return false;
            return Regex.IsMatch(device.Substring(prefix.Length).ToUpperInvariant(),
                @"\A[0-9A-F&]{1,90}&" + pad.Address.Replace(":", "").ToUpperInvariant() +
                @"_C[0-9A-F]{8}\z");
        }

        internal static void Check(Binding pad)
        {
            for (int attempt = 0; attempt < 3; attempt++)
            {
                int count;
                if (CM_Get_Device_ID_List_SizeW(out count, "BTHENUM", Present) != 0 ||
                    count <= 0 || count > 1048576) throw new Refused("ENUMERATION");
                var data = new char[count];
                uint result = CM_Get_Device_ID_ListW("BTHENUM", data, count, Present);
                if (result == 0x1a) continue;
                if (result != 0) throw new Refused("ENUMERATION");
                foreach (string id in new string(data).Split('\0'))
                    if (Matches(pad, id)) return;
                throw new Refused("MODEL_MISMATCH");
            }
            throw new Refused("ENUMERATION");
        }
    }
}
