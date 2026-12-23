"""Read local Windows game installations without starting a launcher or a game."""

import ctypes
import json
import os
import re
import stat
from itertools import islice
from pathlib import Path, PureWindowsPath
from xml.etree import ElementTree

if os.name == "nt":
    import winreg
else:
    winreg = None


def _fixed_drives():
    if os.name != "nt":
        return ()
    # DRIVE_FIXED only. Never probe paths on mapped network drives.
    drive_type = ctypes.windll.kernel32.GetDriveTypeW
    try:
        return tuple(Path(d) for d in os.listdrives() if drive_type(d) == 3)
    except OSError:
        return ()


def _text(value):
    if not isinstance(value, str) or re.search(r"[\x00-\x1f\x7f-\x9f\ud800-\udfff]", value):
        return ""
    return value.strip()


def _valid_parts(parts):
    return len(parts) <= 64 and all(
        0 < len(p) <= 255
        and not p.endswith((" ", "."))
        and not re.search(r'[<>:"|?*\x00-\x1f]', p)
        and not (os.name == "nt" and os.path.isreserved(p))
        for p in parts
    )


def _plain(info, directory):
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        return False
    return (stat.S_ISDIR if directory else stat.S_ISREG)(info.st_mode)


def _is_dir(path):
    try:
        return _plain(path.lstat(), True)
    except (OSError, ValueError):
        return False


def _local_dir(value, drives):
    """Check each component before accessing its children, including on Windows."""
    if not isinstance(value, (str, Path)) or str(value).startswith(("\\", "//")):
        return None
    path = Path(value)
    if (
        not path.is_absolute()
        or Path(path.anchor) not in drives
        or path == path.parent
        or not _valid_parts(path.parts[1:])
    ):
        return None
    components = [p.casefold() for p in path.parts[1:]]
    if (
        components[0] in {"windows", "$recycle.bin", "system volume information"}
        or "windowsapps" in components
        or components[0] == "users"
        and len(components) <= 2
    ):
        return None
    for parent in reversed((path, *path.parents)):
        if parent != parent.parent and not _is_dir(parent):
            return None
    return path


def _relative(value):
    if not isinstance(value, str):
        return None
    path = PureWindowsPath(value)
    if path.anchor or not path.parts or not _valid_parts(path.parts):
        return None
    return Path(*path.parts)


def _entries(folder, limit=8192):
    """Enumerate just one level. A disappearing or protected entry is harmless."""
    try:
        with os.scandir(folder) as entries:
            for entry in islice(entries, limit):
                yield entry
    except OSError:
        return


def _entry_is(entry, directory):
    try:
        return _plain(entry.stat(follow_symlinks=False), directory)
    except OSError:
        return False


def _read(path, limit=1024 * 1024):
    try:
        info = path.lstat()
        if _plain(info, False) and info.st_size <= limit:
            with path.open("rb") as file:
                data = file.read(limit + 1)
                if len(data) <= limit:
                    return data
    except (OSError, ValueError):
        pass
    return b""


def _reg_value(key, name):
    try:
        return _text(winreg.QueryValueEx(key, name)[0])
    except OSError:
        return ""


def _steam_roots():
    if winreg:
        for hive, view, field in (
            (winreg.HKEY_CURRENT_USER, 0, "SteamPath"),
            (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY, "InstallPath"),
            (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY, "InstallPath"),
        ):
            try:
                with winreg.OpenKey(hive, r"Software\Valve\Steam", 0, winreg.KEY_READ | view) as key:
                    if root := _reg_value(key, field):
                        yield Path(root)
            except OSError:
                continue
    for var in ("ProgramFiles(x86)", "ProgramFiles"):
        if root := os.environ.get(var):
            yield Path(root) / "Steam"


_TOKEN = re.compile(r'\s+|//[^\n]*|"(?:[^"\\]|\\.)*"|[{}]|[^\s"{}]+')


def _vdf(file):
    """Small KeyValues reader for Steam's text library and installation files."""
    try:
        text = _read(file).decode("utf-8-sig")
    except UnicodeError:
        return {}
    stack = [{}]
    key = None
    pos = 0
    for match in _TOKEN.finditer(text):
        if match.start() != pos:
            return {}
        pos = match.end()
        token = match[0]
        if token.isspace() or token.startswith("//"):
            continue
        if token == "{":
            if key is None or len(stack) >= 24:
                return {}
            child = {}
            stack[-1][key] = child
            stack.append(child)
            key = None
        elif token == "}":
            if key is not None or len(stack) == 1:
                return {}
            stack.pop()
        else:
            if token.startswith('"'):
                token = re.sub(r'\\(["\\])', r"\1", token[1:-1])
            if key is None:
                key = token.casefold()
            else:
                stack[-1][key] = token
                key = None
    return stack[0] if pos == len(text) and len(stack) == 1 and key is None else {}


def _steam_folders(drives):
    roots = set()
    folders = set()
    for raw in _steam_roots():
        if raw in roots or not (root := _local_dir(raw, drives)):
            continue
        roots.add(root)
        for parent in (root / "steamapps", root / "config"):
            if not _is_dir(parent):
                continue
            if parent.name == "steamapps" and parent not in folders:
                folders.add(parent)
                yield parent
            libraries = _vdf(parent / "libraryfolders.vdf").get("libraryfolders")
            if not isinstance(libraries, dict):
                continue
            for number, entry in libraries.items():
                if not number.isdecimal():
                    continue
                value = _text(entry.get("path") if isinstance(entry, dict) else entry)
                # Legacy libraries can live at a drive root. Only inspect steamapps.
                if not value:
                    continue
                folder = _local_dir(Path(value) / "steamapps", drives)
                if folder and folder not in folders:
                    folders.add(folder)
                    yield folder


# Shared components, SteamVR, Linux runtimes, Wallpaper Engine and Lossless Scaling.
_NON_GAMES = {"1007", "228980", "250820", "1070560", "1391110", "1628350", "431960", "993090"}
_UTILITY = re.compile(
    r"steamworks (?:shared|common|sdk)|steam linux runtime|steamvr|wallpaper engine|"
    r"dedicated server|redistributables?\b|^proton(?:\s+(?:\d|experimental|hotfix)|$)|^unreal engine(?:\s|$)|"
    r"^epic online services|^directx runtime|^microsoft visual c\+\+|^steam (?:sdk|runtime)",
    re.I,
)


def _steam(drives):
    for folder in _steam_folders(drives):
        common = folder / "common"
        if not _is_dir(common):
            continue
        for file in _entries(folder):
            match = re.fullmatch(r"appmanifest_([1-9][0-9]{0,9})\.acf", file.name, re.I)
            if not match or (appid := match[1]) in _NON_GAMES or int(appid) > 0xFFFFFFFF:
                continue
            state = _vdf(Path(file.path)).get("appstate")
            if not isinstance(state, dict) or state.get("appid") != appid:
                continue
            flags = _text(state.get("stateflags", "4"))
            if not re.fullmatch(r"[0-9]{1,10}", flags) or not int(flags) & 4:
                continue
            install = _relative(state.get("installdir"))
            if install and len(install.parts) == 1 and not _UTILITY.search(install.name):
                yield "steam", appid, state.get("name"), common / install, ()


def _epic(drives):
    data = os.environ.get("ProgramData")
    if not data:
        return
    folder = _local_dir(Path(data) / "Epic/EpicGamesLauncher/Data/Manifests", drives)
    if not folder:
        return
    for file in _entries(folder):
        if not file.name.lower().endswith(".item"):
            continue
        try:
            item = json.loads(_read(Path(file.path)))
        except (ValueError, RecursionError):
            continue
        if (
            not isinstance(item, dict)
            or item.get("bIsIncompleteInstall")
            or item.get("bIsDLC")
            or item.get("bIsApplication") is False
            or item.get("bIsExecutable") is False
        ):
            continue
        app = _text(item.get("AppName")) or _text(item.get("CatalogItemId"))
        main = _text(item.get("MainGameAppName"))
        if (main and main != app) or app.startswith("UE_"):
            continue
        yield (
            "epic",
            app,
            item.get("DisplayName"),
            item.get("InstallLocation"),
            (item.get("LaunchExecutable"),),
        )


def _gog(drives):
    if not winreg:
        return
    for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
        for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
            try:
                with winreg.OpenKey(
                    hive, r"Software\GOG.com\Games", 0, winreg.KEY_READ | view
                ) as games:
                    for i in range(min(winreg.QueryInfoKey(games)[0], 8192)):
                        try:
                            subkey = winreg.EnumKey(games, i)
                            with winreg.OpenKey(games, subkey, 0, winreg.KEY_READ | view) as key:
                                app = _reg_value(key, "gameID") or subkey
                                if not app.isdecimal() or _reg_value(key, "dependsOn") not in ("", "0"):
                                    continue
                                yield (
                                    "gog",
                                    app,
                                    _reg_value(key, "gameName"),
                                    _reg_value(key, "path"),
                                    (_reg_value(key, "exe"), _reg_value(key, "exeFile")),
                                )
                        except OSError:
                            continue
            except OSError:
                continue


def _xbox_roots(drives):
    for drive in drives:
        yield drive / "XboxGames"
        marker = _read(drive / ".GamingRoot", 4096)
        if marker.startswith(b"RGBX\x01\0\0\0"):
            try:
                folder = _relative(marker[8:].decode("utf-16-le").rstrip("\0"))
            except UnicodeError:
                continue
            if folder:
                yield drive / folder


def _xbox(drives):
    for value in dict.fromkeys(_xbox_roots(drives)):
        if not (library := _local_dir(value, drives)):
            continue
        for entry in _entries(library, 1024):
            if not _entry_is(entry, True):
                continue
            game = Path(entry.path)
            for root in (game / "Content", game):
                if not _is_dir(root):
                    continue
                data = _read(root / "MicrosoftGame.config") or _read(root / "AppxManifest.xml")
                if not data or b"<!DOCTYPE" in data.replace(b"\0", b""):
                    continue
                try:
                    xml = ElementTree.fromstring(data)
                except (ElementTree.ParseError, ValueError, LookupError):
                    continue
                if xml.tag.split("}")[-1] not in ("Game", "Package"):
                    continue
                identity = xml.find("{*}Identity")
                store_id = _text(xml.findtext("{*}StoreId"))
                if not store_id and identity is not None:
                    store_id = identity.get("Name")
                shell = xml.find("{*}ShellVisuals")
                name = (
                    shell.get("DefaultDisplayName")
                    if shell is not None
                    else xml.findtext("{*}Properties/{*}DisplayName")
                )
                if not name or name.lower().startswith("ms-resource:"):
                    name = game.name
                hints = [e.get("Name") for e in xml.findall("{*}ExecutableList/{*}Executable")]
                hints += [e.get("Executable") for e in xml.findall("{*}Applications/{*}Application")]
                yield "xbox", store_id, name, root, hints
                break


_BIN_DIRS = {
    "bin",
    "binaries",
    "game",
    "win32",
    "win64",
    "win_x64",
    "x86",
    "x64",
    "x86_64",
    "x64_dx12",
    "amd64",
    "32bit",
    "64bit",
    "retail",
    "release",
    "windows",
    "windowsnoeditor",
    "steam",
}
_SKIP_DIRS = {"engine", "redist", "support", "tools", "data", "content", "mods", "plugins"}
_HELPER = re.compile(
    r"^(?:unins|install|setup|dxsetup|directx|vcredist|vc_redist|dotnet|ue[45]prereq|"
    r"unitycrash|crashpad|start_protected_game|easyanticheat|beservice|battleye|eosoverlay|"
    r"steamservice|steamerror|steamwebhelper|cef|goggalaxy|prereq|playrdr2\.|playgtav\.|ffmpeg|ffprobe)|"
    r"launcher|crash[_-]?(?:handler|report|sender|uploader|dump)|errorreport|anticheat|"
    r"(?:updater|installer|helper|config|patcher|reporter|benchmark|diagnostics|tool|handler)\d*\.exe$",
    re.I,
)


def _scan_executables(root):
    """Search a bounded directory list, including Unreal's <project>/Binaries/Win64."""
    queue = [(root, 0)]
    projects = 0
    for folder, depth in queue:
        for entry in _entries(folder, 1024):
            name = entry.name.casefold()
            if name.endswith(".exe"):
                if _HELPER.search(name) or not _valid_parts((entry.name,)):
                    continue
                try:
                    info = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                if _plain(info, False):
                    yield Path(entry.path).relative_to(root), info.st_size
            elif (
                depth < 3
                and len(queue) < 24
                and name not in _SKIP_DIRS
                and not name.startswith((".", "_"))
                and (name in _BIN_DIRS or depth == 0)
                and _entry_is(entry, True)
            ):
                if name in _BIN_DIRS:
                    queue.append((Path(entry.path), depth + 1))
                elif projects < 32:
                    projects += 1
                    binaries = Path(entry.path) / "Binaries"
                    if _is_dir(binaries):
                        queue.append((binaries, 2))


def _executables(root, hints):
    result = {}
    for hint in hints[:16]:
        if not (hint := _text(hint)):
            continue
        if hint.startswith('"') and hint.endswith('"'):
            hint = hint[1:-1]
        absolute = Path(hint)
        if absolute.is_absolute():
            if not absolute.is_relative_to(root):
                continue
            hint = str(absolute.relative_to(root))
        rel = _relative(hint)
        if not rel or rel.suffix.lower() != ".exe" or _HELPER.search(rel.name):
            continue
        if len(rel.parts) > 12 or any(not _is_dir(root / p) for p in reversed(rel.parents)):
            continue
        try:
            if _plain((root / rel).lstat(), False):
                result[rel.as_posix().casefold()] = rel.as_posix()
        except OSError:
            continue

    def priority(candidate):
        rel, size = candidate
        return "shipping" not in rel.stem.lower(), -size, rel.as_posix().casefold()

    for rel, _ in sorted(_scan_executables(root), key=priority):
        result.setdefault(rel.as_posix().casefold(), rel.as_posix())
    return list(result.values())[:16]


def discover() -> list[dict]:
    """Return local, installed games and their verified root-relative Windows EXEs."""
    drives = _fixed_drives()
    if not drives:
        return []
    found = []
    ids = set()
    paths = set()
    for source in (_steam, _epic, _gog, _xbox):
        for store, app, name, value, hints in source(drives):
            app, name = _text(app), _text(name)
            key = store, app.casefold()
            if not app or not name or key in ids or _UTILITY.search(name):
                continue
            root = _local_dir(value, drives)
            if (
                not root
                or root in paths
                or root.name.casefold()
                in {
                    "windows",
                    "system32",
                    "syswow64",
                    "program files",
                    "program files (x86)",
                    "programdata",
                    "appdata",
                    "documents",
                    "downloads",
                    "desktop",
                    "pictures",
                    "music",
                    "videos",
                    "users",
                    "steamapps",
                    "common",
                    "steamlibrary",
                    "xboxgames",
                    "games",
                    "epic games",
                    "gog games",
                }
            ):
                continue
            if executables := _executables(root, hints):
                found.append(dict(store=store, id=app, name=name, path=root, executables=executables))
                ids.add(key)
                paths.add(root)
    return sorted(found, key=lambda game: (game["store"], game["id"]))
