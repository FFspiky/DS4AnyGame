"""Read-only USB/IP and Windows PnP checks. Never open a controller handle."""

import ctypes as ct
import re
from uuid import UUID

# Windows SDK hidclass.h, cfgmgr32.h and cfg.h.
_HID = UUID("4d1e55b2-f16f-11cf-88cb-001111000030").bytes_le
_PRESENT_ENUMERATOR = 0x100 | 0x01
_BUFFER_SMALL = 0x1A
_HARDWARE_ID = 0x02
_ADDRESS = 0x1D
_STARTED = 0x08
_HAS_PROBLEM = 0x400


def imported_port(output: str, path: str) -> int | None:
    """Map vdsd's export URL to the *client's* hub port, which may differ."""
    if not isinstance(path, str) or not re.fullmatch(r"usbip://127\.0\.0\.1:3240/1-[1-4]", path):
        return None
    port = None
    matches = []
    for line in output.splitlines():
        if match := re.match(r"^\s*Port\s+(\d+):", line):
            port = int(match[1])
        if path in line.split() and port:
            matches.append(port)
    return matches[0] if len(matches) == 1 else None


def _check(result):
    if result:
        raise OSError(f"Windows 查询 USB HID 失败（Config Manager 0x{result:X}）")


def _multi_strings(size_fn, list_fn, *filters, flags):
    # PnP may change the required size between the two calls.
    length = ct.c_ulong()
    for _ in range(3):
        _check(size_fn(ct.byref(length), *filters, flags))
        buf = ct.create_unicode_buffer(length.value)
        result = list_fn(*filters, buf, length.value, flags)
        if result != _BUFFER_SMALL:
            _check(result)
            return set(buf[:].upper().split("\0")) - {""}
    raise OSError("Windows USB HID 设备列表正在变化，请重试")


def hid_instances(pid: int) -> set[str]:
    """Include even a pending MI_03 device in the pre-attach exclusion set."""
    cm = ct.windll.cfgmgr32
    devices = _multi_strings(
        cm.CM_Get_Device_ID_List_SizeW, cm.CM_Get_Device_ID_ListW, "HID", flags=_PRESENT_ENUMERATOR
    )
    pattern = re.compile(
        rf"HID\\VID_054C&PID_{pid:04X}(?:&REV_[0-9A-F]{{4}})?&MI_03(?:&COL[0-9A-F]{{2}})?\\.+"
    )
    return {device for device in devices if pattern.fullmatch(device)}


def _property(node, key, buf):
    size = ct.c_ulong(ct.sizeof(buf))
    _check(
        ct.windll.cfgmgr32.CM_Get_DevNode_Registry_PropertyW(
            node, key, None, ct.byref(buf), ct.byref(size), 0
        )
    )


def _hardware_ids(node):
    buf = ct.create_unicode_buffer(2048)
    _property(node, _HARDWARE_ID, buf)
    return buf[:].upper().rstrip("\0").split("\0")


def _parent(node):
    parent = ct.c_ulong()
    _check(ct.windll.cfgmgr32.CM_Get_Parent(ct.byref(parent), node, 0))
    return parent


def _on_virtual_port(instance: str, pid: int, port: int) -> bool:
    cm = ct.windll.cfgmgr32
    node, status, problem = ct.c_ulong(), ct.c_ulong(), ct.c_ulong()
    _check(cm.CM_Locate_DevNodeW(ct.byref(node), instance, 0))
    _check(cm.CM_Get_DevNode_Status(ct.byref(status), ct.byref(problem), node, 0))
    if not status.value & _STARTED or status.value & _HAS_PROBLEM:
        return False
    if "HID_DEVICE_UP:0001_U:0005" not in _hardware_ids(node):
        return False

    # HID collection -> MI_03 -> composite USB device -> root hub -> host.
    # Read the address of the composite device, not its interface number.
    composite = _parent(_parent(node))
    if rf"USB\VID_054C&PID_{pid:04X}" not in _hardware_ids(composite):
        return False
    address = ct.c_ulong()
    _property(composite, _ADDRESS, address)
    if address.value != port or r"ROOT\USBIP_WIN2\UDE" not in _hardware_ids(
        _parent(_parent(composite))
    ):
        return False
    return bool(
        _multi_strings(
            cm.CM_Get_Device_Interface_List_SizeW,
            cm.CM_Get_Device_Interface_ListW,
            _HID,
            instance,
            flags=0,
        )
    )


def new_gamepad(pid: int, port: int, before: set[str]) -> str | None:
    matches = [device for device in hid_instances(pid) - before if _on_virtual_port(device, pid, port)]
    return matches[0] if len(matches) == 1 else None
