"""Synthetic Configuration Manager responses. No HID device access."""

from types import SimpleNamespace

import pytest

from dsany import native_usb as usb

URL = "usbip://127.0.0.1:3240/1-2"
DS5 = r"HID\VID_054C&PID_0CE6&MI_03\7&EXAMPLE&0&0000"
EDGE = r"HID\VID_054C&PID_0DF2&MI_03&COL01\7&EXAMPLE&1&0000"


def test_port_mapping_uses_exact_url_and_import_port():
    text = (
        f"Port 01: device in use at high-speed\r\n   -> {URL}0\r\n"
        f"Port 08: device in use at high-speed\r\n   -> {URL}\r\n"
    )
    assert usb.imported_port(text, URL) == 8
    assert usb.imported_port(text + text, URL) is None
    assert usb.imported_port("    -> " + URL, URL) is None


@pytest.mark.parametrize(
    "url", ["", "usbip://192.168.0.1:3240/1-2", "usbip://127.0.0.1:1234/1-2", URL + "0", URL + "/other"]
)
def test_foreign_export_does_not_count(url):
    assert usb.imported_port("Port 01: in use\n    -> " + url, url) is None


class FakeConfigManager:
    """The chain from the HID node to the USB/IP emulated host has five nodes."""

    def __init__(self):
        self.devices = [
            DS5.lower(),
            EDGE,
            DS5.replace("MI_03", "MI_01"),
            DS5.replace("054C", "FFFF"),
            DS5.replace("0CE6", "0CE60"),
            r"HID\{00001124-0000-1000-8000-00805F9B34FB}_VID&0002054C_PID&0CE6\BT",
        ]
        self.status = 8
        self.port = 7
        self.hardware_ids = {
            1: [
                r"HID\VID_054C&PID_0CE6&MI_03",
                "HID_DEVICE_SYSTEM_GAME",
                "HID_DEVICE_UP:0001_U:0005",
                "HID_DEVICE",
            ],
            3: [r"USB\VID_054C&PID_0CE6&REV_0100", r"USB\VID_054C&PID_0CE6"],
            5: [r"Root\USBIP_WIN2\UDE"],
        }
        self.interfaces = [r"\\?\HID#VID_054C&PID_0CE6&MI_03#active"]
        self.ret = []

    @staticmethod
    def multi(items):
        return "\0".join(items) + "\0\0"

    def CM_Get_Device_ID_List_SizeW(self, size, enumerator, flags):
        assert enumerator == "HID" and flags == 0x101
        size._obj.value = len(self.multi(self.devices))
        return 0

    def CM_Get_Device_ID_ListW(self, enumerator, buf, length, flags):
        if self.ret:
            return self.ret.pop(0)
        buf[:] = self.multi(self.devices)
        return 0

    def CM_Locate_DevNodeW(self, node, instance, flags):
        assert instance in (DS5, EDGE) and flags == 0
        node._obj.value = 1
        return 0

    def CM_Get_DevNode_Status(self, status, problem, node, flags):
        status._obj.value = self.status
        return 0

    def CM_Get_DevNode_Registry_PropertyW(self, node, key, kind, buf, size, flags):
        if key == 0x1D:
            assert node.value == 3
            buf._obj.value = self.port
        else:
            assert key == 2
            text = self.multi(self.hardware_ids[node.value])
            buf._obj[: len(text)] = text
        return 0

    def CM_Get_Parent(self, parent, node, flags):
        parent._obj.value = node.value + 1
        return 0

    def CM_Get_Device_Interface_List_SizeW(self, size, guid, instance, flags):
        assert flags == 0 and guid == usb._HID
        size._obj.value = len(self.multi(self.interfaces))
        return 0

    def CM_Get_Device_Interface_ListW(self, guid, instance, buf, length, flags):
        assert instance in (DS5, EDGE) and flags == 0
        buf[:] = self.multi(self.interfaces)
        return 0


@pytest.fixture
def cm(monkeypatch):
    fake = FakeConfigManager()
    monkeypatch.setattr(usb.ct, "windll", SimpleNamespace(cfgmgr32=fake), raising=False)
    return fake


def test_enumeration_retries_hotplug_and_excludes_existing_nodes(cm):
    cm.ret = [0x1A]
    assert usb.hid_instances(0x0CE6) == {DS5}
    assert usb.hid_instances(0x0DF2) == {EDGE}
    assert usb.new_gamepad(0x0CE6, 7, {DS5}) is None
    assert usb.new_gamepad(0x0CE6, 7, set()) == DS5
    cm.hardware_ids[3] = [r"USB\VID_054C&PID_0DF2"]
    assert usb.new_gamepad(0x0DF2, 7, {DS5}) == EDGE


@pytest.mark.parametrize("error", [[0x1A] * 3, [0x0D]])
def test_failed_baseline_must_not_look_like_no_devices(cm, error):
    cm.ret = error.copy()
    with pytest.raises(OSError):
        usb.hid_instances(0x0CE6)


@pytest.mark.parametrize(
    "case",
    [
        "physical_usb",
        "inactive",
        "problem",
        "different_hub_port",
        "wrong_usage",
        "different_composite_pid",
        "no_present_interface",
    ],
)
def test_pnp_rejects_unrelated_unusable_or_physical_hid(cm, case):
    if case == "physical_usb":
        cm.hardware_ids[5] = [r"PCI\VEN_8086&DEV_1234"]
    elif case == "inactive":
        cm.status = 0
    elif case == "problem":
        cm.status |= 0x400
    elif case == "different_hub_port":
        cm.port = 3
    elif case == "wrong_usage":
        cm.hardware_ids[1] = ["HID_DEVICE_UP:0001_U:0004"]
    elif case == "different_composite_pid":
        cm.hardware_ids[3] = [r"USB\VID_054C&PID_0DF2"]
    else:
        cm.interfaces.clear()
    assert usb.new_gamepad(0x0CE6, 7, set()) is None
