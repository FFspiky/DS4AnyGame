"""Verify the owner of the HTTP client's loopback socket before handing out control.

A name like localhost alone does not separate Windows users on a shared PC.
Only inspect the matching TCP connection and compare its token's user SID.
"""

import ctypes as ct
import os
import socket
import struct
from ctypes import wintypes as wt

from .bridge_win import _api

_ROW = struct.Struct("<6I")
_LOCAL = int.from_bytes(socket.inet_aton("127.0.0.1"), "little")
_ESTABLISHED = 5
_TCP_TABLE_OWNER_PID_CONNECTIONS = 4


def _owner(table, port, peer):
    local_port, remote_port = socket.htons(peer), socket.htons(port)
    count = struct.unpack_from("<I", table)[0]
    if len(table) < 4 + count * _ROW.size:
        return None
    for i in range(count):
        state, src, sport, dst, dport, pid = _ROW.unpack_from(table, 4 + i * _ROW.size)
        if (
            state == _ESTABLISHED
            and src == dst == _LOCAL
            and sport == local_port
            and dport == remote_port
        ):
            return pid or None
    return None


class LocalUser:
    def __init__(self):
        kernel = ct.WinDLL("kernel32", use_last_error=True)
        advapi = ct.WinDLL("advapi32", use_last_error=True)
        network = ct.WinDLL("iphlpapi", use_last_error=True)
        handle, word, ptr = wt.HANDLE, wt.DWORD, wt.LPVOID
        self._tcp = _api(
            network, "GetExtendedTcpTable", word, ptr, ct.POINTER(word), wt.BOOL, word, word, word
        )
        self._open = _api(kernel, "OpenProcess", handle, word, wt.BOOL, word)
        self._close = _api(kernel, "CloseHandle", wt.BOOL, handle)
        self._open_token = _api(advapi, "OpenProcessToken", wt.BOOL, handle, word, ct.POINTER(handle))
        self._token_info = _api(
            advapi, "GetTokenInformation", wt.BOOL, handle, word, ptr, word, ct.POINTER(word)
        )
        self._length = _api(advapi, "GetLengthSid", word, ptr)
        self._account = self._user(os.getpid())
        if not self._account:
            raise OSError("无法识别当前 Windows 用户")

    def _user(self, pid):
        process = self._open(0x1000, False, pid)
        if not process:
            return None
        try:
            token = wt.HANDLE()
            if not self._open_token(process, 8, ct.byref(token)):
                return None
            try:
                data = ct.create_string_buffer(512)
                used = wt.DWORD()
                if not self._token_info(token, 1, data, len(data), ct.byref(used)):
                    return None
                sid = ct.c_void_p.from_buffer(data).value
                if not sid:
                    return None
                length = self._length(sid)
                if 0 < length <= 68:
                    return ct.string_at(sid, length)
            finally:
                self._close(token)
        finally:
            self._close(process)
        return None

    def allows(self, port, peer):
        size = wt.DWORD(16384)
        for _ in range(3):
            if not 4 <= size.value <= 16 * 1024 * 1024:
                break
            rows = ct.create_string_buffer(size.value)
            error = self._tcp(
                rows, ct.byref(size), False, socket.AF_INET, _TCP_TABLE_OWNER_PID_CONNECTIONS, 0
            )
            if error == 122:  # The number of active connections can change.
                continue
            if error:
                break
            pid = _owner(rows, port, peer)
            return bool(pid and self._account == self._user(pid))
        return False
