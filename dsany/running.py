"""Select the running game locally. Only image names and paths are used."""

import ctypes
import os
import re
from ctypes import wintypes as wt
from pathlib import PureWindowsPath

IGNORE = re.compile(
    r"crash|diagnostic|unins|setup|redist|reporter|updater|webhelper|overlay|steamservice|anti.?cheat|launcher|playrdr2|helper|modmanager|bencht[o]?ol|notepad",
    re.I,
)


def steam_id():
    if os.name != "nt":
        return 0
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            return int(winreg.QueryValueEx(key, "RunningAppID")[0])
    except (OSError, ValueError, TypeError):
        return 0


def choose(items, catalog, processes, steam, current=None):
    """Prefer the active game, then Steam, then the previously selected game.

    Matching a basename alone is never enough. Multiple games can ship Game.exe.
    A protected game can be identified by Steam's own running app ID.
    """
    matches = set()
    for exe, foreground in processes:
        path = PureWindowsPath(exe)
        if IGNORE.search(path.name) or path.suffix.casefold() != ".exe":
            continue
        for key, (root, names) in catalog.items():
            if not path.is_relative_to(PureWindowsPath(root)):
                continue
            if items.get(key, {}).get("custom"):
                if path.parent != PureWindowsPath(root) or path.name.casefold() not in names:
                    continue
            elif names and path.name.casefold() not in names and not foreground:
                continue
            if foreground:
                return key
            matches.add(key)
    if steam in items and items[steam].get("store") == "steam":
        return steam
    if current in matches:
        return current
    return min(matches) if matches else None


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wt.DWORD),
        ("cntUsage", wt.DWORD),
        ("th32ProcessID", wt.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wt.DWORD),
        ("cntThreads", wt.DWORD),
        ("th32ParentProcessID", wt.DWORD),
        ("pcPriClassBase", wt.LONG),
        ("dwFlags", wt.DWORD),
        ("szExeFile", wt.WCHAR * 260),
    ]


class RunningGames:
    def __init__(self):
        if os.name != "nt":
            return
        self.kernel = k = ctypes.WinDLL("kernel32", use_last_error=True)
        self.user = u = ctypes.WinDLL("user32", use_last_error=True)
        for func, args, ret in (
            (k.CreateToolhelp32Snapshot, (wt.DWORD, wt.DWORD), wt.HANDLE),
            (k.Process32FirstW, (wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)), wt.BOOL),
            (k.Process32NextW, (wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)), wt.BOOL),
            (k.OpenProcess, (wt.DWORD, wt.BOOL, wt.DWORD), wt.HANDLE),
            (
                k.QueryFullProcessImageNameW,
                (wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)),
                wt.BOOL,
            ),
            (k.CloseHandle, (wt.HANDLE,), wt.BOOL),
            (u.GetForegroundWindow, (), wt.HWND),
            (u.GetWindowThreadProcessId, (wt.HWND, ctypes.POINTER(wt.DWORD)), wt.DWORD),
        ):
            func.argtypes = args
            func.restype = ret

    def candidates(self, match):
        k = self.kernel
        snapshot = k.CreateToolhelp32Snapshot(2, 0)
        if snapshot == wt.HANDLE(-1).value:
            return []
        pid = wt.DWORD()
        self.user.GetWindowThreadProcessId(self.user.GetForegroundWindow(), ctypes.byref(pid))
        paths = []
        try:
            entry = PROCESSENTRY32W()
            entry.dwSize = ctypes.sizeof(entry)
            more = k.Process32FirstW(snapshot, ctypes.byref(entry))
            while more:
                front = pid.value == entry.th32ProcessID
                if front or entry.szExeFile.casefold() in match:
                    # PROCESS_QUERY_LIMITED_INFORMATION, no VM read/write handles.
                    handle = k.OpenProcess(0x1000, False, entry.th32ProcessID)
                    if handle:
                        try:
                            size = wt.DWORD(4096)
                            buffer = ctypes.create_unicode_buffer(size.value)
                            if k.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                                paths.append((buffer.value, front))
                        finally:
                            k.CloseHandle(handle)
                more = k.Process32NextW(snapshot, ctypes.byref(entry))
        finally:
            k.CloseHandle(snapshot)
        return paths

    def current(self, library, last=None):
        if os.name != "nt":
            return None
        catalog = library.processes
        names = {name for _, files in catalog.values() for name in files}
        return choose(library.items, catalog, self.candidates(names), steam_id(), last)
