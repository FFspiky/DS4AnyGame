"""Bounded Windows calls used by the unprivileged local bridge client."""

import ctypes as ct
import hashlib
import os
import subprocess
import time
from ctypes import wintypes as wt
from pathlib import Path

SERVICE = "DS4AnyGameBridge"
PIPE = r"\\.\pipe\DS4AnyGame.Bridge.v1"
_PIPE_RIGHTS = 0x100083  # synchronize, read attributes, read data, write data
_INVALID = ct.c_void_p(-1).value
_PENDING = 997


class BridgeFailure(RuntimeError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


class _Status(ct.Structure):
    _fields_ = [
        (field, wt.DWORD)
        for field in "kind state controls exitcode specific checkpoint wait pid flags".split()
    ]


class _Overlapped(ct.Structure):
    _fields_ = [
        ("internal", ct.c_size_t),
        ("internal_high", ct.c_size_t),
        ("offset", wt.DWORD),
        ("offset_high", wt.DWORD),
        ("event", wt.HANDLE),
    ]


class _ShellExecute(ct.Structure):
    _fields_ = [
        ("size", wt.DWORD),
        ("mask", wt.DWORD),
        ("window", wt.HWND),
        ("verb", wt.LPCWSTR),
        ("file", wt.LPCWSTR),
        ("parameters", wt.LPCWSTR),
        ("directory", wt.LPCWSTR),
        ("show", ct.c_int),
        ("instance", wt.HINSTANCE),
        ("items", wt.LPVOID),
        ("class_name", wt.LPCWSTR),
        ("class_key", wt.HKEY),
        ("hot_key", wt.DWORD),
        ("icon", wt.HANDLE),
        ("process", wt.HANDLE),
    ]


def _api(lib, name, result, *args):
    func = getattr(lib, name)
    func.argtypes = args
    func.restype = result
    return func


class WindowsChannel:
    """Authenticate the pipe against SCM before sending even a status query."""

    pipe = PIPE

    def __init__(self):
        kernel = ct.WinDLL("kernel32", use_last_error=True)
        advapi = ct.WinDLL("advapi32", use_last_error=True)
        handle, word, ptr, string = wt.HANDLE, wt.DWORD, wt.LPVOID, wt.LPCWSTR
        out = ct.POINTER(word)
        self._manager = _api(advapi, "OpenSCManagerW", handle, string, string, word)
        self._service = _api(advapi, "OpenServiceW", handle, handle, string, word)
        self._query = _api(advapi, "QueryServiceStatusEx", wt.BOOL, handle, word, ptr, word, out)
        self._close_service = _api(advapi, "CloseServiceHandle", wt.BOOL, handle)
        self._file = _api(kernel, "CreateFileW", handle, string, word, word, ptr, word, word, handle)
        self._server = _api(kernel, "GetNamedPipeServerProcessId", wt.BOOL, handle, out)
        self._event = _api(kernel, "CreateEventW", handle, ptr, wt.BOOL, wt.BOOL, string)
        self._close = _api(kernel, "CloseHandle", wt.BOOL, handle)
        self._read = _api(kernel, "ReadFile", wt.BOOL, handle, ptr, word, out, ptr)
        self._write = _api(kernel, "WriteFile", wt.BOOL, handle, ptr, word, out, ptr)
        self._result = _api(kernel, "GetOverlappedResult", wt.BOOL, handle, ptr, out, wt.BOOL)
        self._cancel = _api(kernel, "CancelIoEx", wt.BOOL, handle, ptr)
        self._wait = _api(kernel, "WaitForSingleObject", word, handle, word)
        self._exit_code = _api(kernel, "GetExitCodeProcess", wt.BOOL, handle, out)

    def status(self, name=SERVICE):
        """None means absent, zero means stopped, otherwise return the service PID."""
        manager = self._manager(None, None, 1)
        if not manager:
            raise BridgeFailure("SCM_QUERY")
        try:
            service = self._service(manager, name, 4)
            if not service:
                if ct.get_last_error() == 1060:
                    return None
                raise BridgeFailure("SCM_QUERY")
            try:
                status, used = _Status(), wt.DWORD()
                if not self._query(service, 0, ct.byref(status), ct.sizeof(status), ct.byref(used)):
                    raise BridgeFailure("SCM_QUERY")
                if status.kind != 0x10:
                    raise BridgeFailure("SERVICE_CONFLICT")
                return status.pid if status.state == 4 else 0
            finally:
                self._close_service(service)
        finally:
            self._close_service(manager)

    def _connect(self, deadline, expected_pid):
        while time.monotonic() < deadline:
            # SECURITY_IDENTIFICATION limits the server even if the pipe name
            # is occupied. No generic-write or create-instance right is needed.
            handle = self._file(self.pipe, _PIPE_RIGHTS, 0, None, 3, 0x40110000, None)
            if handle != _INVALID:
                try:
                    actual = wt.DWORD()
                    if (
                        not self._server(handle, ct.byref(actual))
                        or actual.value != expected_pid
                        or self.status() != expected_pid
                    ):
                        raise BridgeFailure("SERVER_ID")
                    return handle
                except BaseException:
                    self._close(handle)
                    raise
            error = ct.get_last_error()
            if error == 5:
                raise BridgeFailure("UNAUTHORIZED")
            if error not in (2, 231):
                raise BridgeFailure("PIPE_IO")
            time.sleep(0.01)
        raise BridgeFailure("PIPE_TIMEOUT")

    def _io(self, handle, function, data, count, deadline):
        remaining = int((deadline - time.monotonic()) * 1000)
        if remaining < 1:
            raise BridgeFailure("PIPE_TIMEOUT")
        event = self._event(None, True, False, None)
        if not event:
            raise BridgeFailure("PIPE_IO")
        operation = _Overlapped(event=event)
        pointer = ct.byref(operation)
        used = wt.DWORD()
        try:
            if not function(handle, data, count, ct.byref(used), pointer):
                if ct.get_last_error() != _PENDING:
                    raise BridgeFailure("PIPE_IO")
                finished = False
                try:
                    if self._wait(event, remaining) != 0:
                        raise BridgeFailure("PIPE_TIMEOUT")
                    finished = True
                    if not self._result(handle, pointer, ct.byref(used), True):
                        raise BridgeFailure("PIPE_IO")
                finally:
                    if not finished:
                        self._cancel(handle, pointer)
                        self._result(handle, pointer, ct.byref(used), True)
            return used.value
        finally:
            self._close(event)

    def call(self, operation: str, pid: int, timeout: float) -> bytes:
        if not pid or operation not in ("S", "T", "L", "A", "D"):
            raise BridgeFailure("INVALID_REQUEST")
        deadline = time.monotonic() + timeout
        handle = self._connect(min(deadline, time.monotonic() + 1.2), pid)
        try:
            frame = ("DSB1:" + operation).encode("ascii")
            if self._io(handle, self._write, frame, len(frame), deadline) != len(frame):
                raise BridgeFailure("PIPE_IO")
            reply = ct.create_string_buffer(513)
            size = self._io(handle, self._read, reply, len(reply), deadline)
            if not 0 < size <= 512:
                raise BridgeFailure("BAD_RESPONSE")
            try:
                self._io(handle, self._write, b"\x06", 1, deadline)
            except BridgeFailure:
                pass  # A complete reply has already been received.
            return reply.raw[:size]
        finally:
            self._close(handle)

    def setup(self, installer: Path, digest: str, args: list[str]) -> int:
        """Only called from a confirmed, authenticated local setup request."""
        import msvcrt

        if (
            installer.name != "DS4AnyGame.BridgeSetup.exe"
            or installer.resolve() != installer
            or installer.is_symlink()
            or installer.with_suffix(".exe.config").exists()
            or installer.with_suffix(".exe.local").exists()
        ):
            raise BridgeFailure("SETUP_TAMPERED")
        # Deny modification and deletion from hashing until installer exit.
        handle = self._file(str(installer), 0x80000000, 1, None, 3, 0x00200000, None)
        if handle == _INVALID:
            raise BridgeFailure("SETUP_TAMPERED")
        try:
            fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
        except BaseException:
            self._close(handle)
            raise
        with os.fdopen(fd, "rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise BridgeFailure("SETUP_TAMPERED")
            shell = ct.WinDLL("shell32", use_last_error=True)
            execute = _api(shell, "ShellExecuteExW", wt.BOOL, ct.POINTER(_ShellExecute))
            # The embedded requireAdministrator manifest requests standard UAC.
            request = _ShellExecute(
                size=ct.sizeof(_ShellExecute),
                mask=0x40 | 0x100 | 0x400,
                verb="runas",
                file=str(installer),
                parameters=subprocess.list2cmdline(args),
                directory=str(installer.parent),
                show=1,
            )
            if not execute(ct.byref(request)) or not request.process:
                if ct.get_last_error() == 1223:
                    raise BridgeFailure("CANCELLED")
                raise BridgeFailure("SETUP_LAUNCH")
            try:
                code = wt.DWORD()
                if self._wait(request.process, 75000) or not self._exit_code(
                    request.process, ct.byref(code)
                ):
                    raise BridgeFailure("SETUP_TIMEOUT")
                return code.value
            finally:
                self._close(request.process)
