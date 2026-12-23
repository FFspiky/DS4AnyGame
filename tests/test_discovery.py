"""Offline fixtures only. No launchers, games, controllers or real registry writes."""

import json
import os
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from dsany import discovery as d
from dsany.discovery import _xbox_roots


@pytest.fixture(autouse=True)
def local_only(tmp_path, monkeypatch):
    monkeypatch.setattr(d, "_fixed_drives", lambda: (Path(tmp_path.anchor),))
    monkeypatch.setattr(d, "_steam_roots", lambda: (tmp_path / "Steam",))
    monkeypatch.setattr(d, "_xbox_roots", lambda drives: (tmp_path / "XboxGames",))
    monkeypatch.setattr(d, "winreg", None)
    monkeypatch.setenv("ProgramData", str(tmp_path / "ProgramData"))


def write(path, data=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(data, encoding="utf-8")
    return path


def quoted(value):
    return json.dumps(str(value), ensure_ascii=False)


def steam(library, appid, folder, name="Example Game", flags="4"):
    apps = library / "steamapps"
    write(
        apps / f"appmanifest_{appid}.acf",
        f'\ufeff"AppState" {{ "appid" "{appid}" "name" {quoted(name)} '
        f'"StateFlags" "{flags}" "installdir" {quoted(folder)} '
        '"UserConfig" { "name" "not the title" } }',
    )
    return apps / "common" / folder


def epic(tmp_path, app, root, **fields):
    data = {"AppName": app, "DisplayName": "Epic Title", "InstallLocation": str(root), **fields}
    folder = tmp_path / "ProgramData/Epic/EpicGamesLauncher/Data/Manifests"
    return write(folder / f"{app}.item", json.dumps(data))


def test_steam_all_libraries_and_relative_executables(tmp_path):
    c, d1, e = tmp_path / "Steam", tmp_path / "D library", tmp_path / "E"
    write(
        c / "steamapps/libraryfolders.vdf",
        f'"libraryfolders" {{ // Steam client\n "0" {{ "path" {quoted(c)} }} '
        f'"1" {{ "path" {quoted(d1)} "apps" {{ "991" "1" }} }} '
        f'"2" {quoted(e)} "3" {quoted(d1)} }}',
    )
    write(c / "config/libraryfolders.vdf", f'"LibraryFolders" {{ "1" {quoted(e)} }}')
    game = steam(c, 101, "RootGame", '原名 "Alpha" // Beta')
    write(game / "Play.exe")
    write(game / "PlayLauncher.exe")
    write(game / "UnityCrashHandler64.exe")
    write(game / "_CommonRedist/runtime.exe")
    game2 = steam(d1, 102, "Game2", flags="6")
    write(game2 / "bin/x64/Game.EXE")
    write(game2 / "bin/x64/ErrorReporter.exe")
    game3 = steam(e, 103, "Game3")
    write(game3 / "Project/Binaries/Win64/Game-Win64-Shipping.exe")
    write(game3 / "Engine/Binaries/Win64/UnrealEditor.exe")
    write(game3 / "Game3.exe")
    assert d.discover() == [
        dict(store="steam", id="101", name='原名 "Alpha" // Beta', path=game, executables=["Play.exe"]),
        dict(
            store="steam", id="102", name="Example Game", path=game2, executables=["bin/x64/Game.EXE"]
        ),
        dict(
            store="steam",
            id="103",
            name="Example Game",
            path=game3,
            executables=["Project/Binaries/Win64/Game-Win64-Shipping.exe", "Game3.exe"],
        ),
    ]


def test_bad_vdf_and_stale_manifests_are_isolated(tmp_path):
    c, other = tmp_path / "Steam", tmp_path / "Other"
    apps = c / "steamapps"
    write(apps / "libraryfolders.vdf", '"libraryfolders" { "1" "unterminated')
    write(c / "config/libraryfolders.vdf", f'"LibraryFolders" {{ "1" {quoted(other)} }}')
    write(steam(other, 11, "OK") / "OK.exe")
    write(apps / "appmanifest_12.acf", b"\xff\x80")
    write(apps / "appmanifest_13.acf", '"AppState" { "appid" "13" "name" "Bad" "installdir" "OK"')
    write(apps / "appmanifest_14.acf", '"AppState" { "appid" "99" "name" "Bad" "installdir" "OK" }')
    write(apps / "appmanifest_15.acf", '"AppState" "wrong type"')
    write(apps / "appmanifest_16.acf", b"x" * (1024 * 1024 + 1))
    write(apps / "common/OK/OK.exe")
    steam(c, 17, "Absent")
    write(steam(c, 18, "Incomplete", flags="2") / "Incomplete.exe")
    write(steam(c, 19, "BadFlag", flags="x") / "Example.exe")
    write(steam(c, 20, "RedistOnly") / "unins000.exe")
    write(steam(c, 21, "Broken") / "Game.exe" / "data")
    assert [game["id"] for game in d.discover()] == ["11"]


def test_shared_tools_and_installers_are_excluded(tmp_path):
    c = tmp_path / "Steam"
    for appid, name in [
        (228980, "Shared"),
        (431960, "Wallpaper"),
        (250820, "VR"),
        (100, "Steamworks Common Redistributables"),
        (101, "Game Dedicated Server"),
        (102, "Steam Linux Runtime 3.0"),
    ]:
        write(steam(c, appid, str(appid), name) / "Run.exe")
    root = steam(c, 103, "Steamworks Shared")
    write(root / "Run.exe")
    root = steam(c, 104, "OnlyTools")
    for name in (
        "setup.exe",
        "unins001.exe",
        "vcredist_x64.exe",
        "EasyAntiCheat.exe",
        "CrashReportClient.exe",
        "start_protected_game.exe",
        "GameLauncher.exe",
    ):
        write(root / name)
    assert d.discover() == []


def test_scan_platform_subfolder_without_recursive_walk(tmp_path, monkeypatch):
    root = steam(tmp_path / "Steam", 501, "Example")
    write(root / "Steam/CrashAdventure.exe")
    write(root / "Steam/CrashReporter.exe")
    write(root / "Steam/ConfigTool.exe")
    write(root / "Steam/CrashHandler.exe")
    write(root / "data/more/Game.exe")
    write(root / "random/unrelated/Other.exe")
    real_scan = os.scandir

    def scan(path):
        if Path(path).is_relative_to(root):
            assert Path(path) in {root, root / "Steam"}
        return real_scan(path)

    monkeypatch.setattr(os, "scandir", scan)
    assert d.discover()[0]["executables"] == ["Steam/CrashAdventure.exe"]


def test_deduplicate_across_libraries_and_stores(tmp_path):
    c, other = tmp_path / "Steam", tmp_path / "second"
    write(c / "steamapps/libraryfolders.vdf", f'"libraryfolders" {{ "1" {quoted(other)} }}')
    root = steam(c, 51, "Game")
    write(root / "Game.exe")
    write(steam(other, 51, "Old") / "Game.exe")
    steam(other, 52, "Game")
    write(steam(other, 53, "Game") / "Game.exe")
    epic(tmp_path, "DuplicatePath", root)
    extra = tmp_path / "AnotherTitle"
    epic(tmp_path, "51", extra)
    write(extra / "Game.exe")
    results = d.discover()
    assert len(results) == 3
    assert {game["path"] for game in results} == {root, other / "steamapps/common/Game", extra}
    assert {game["store"] for game in results if game["id"] == "51"} == {"steam", "epic"}


def test_epic_declared_exe_and_malformed_items(tmp_path):
    root = tmp_path / "Title"
    write(root / "custom/platform/Title.exe")
    item = epic(tmp_path, "Product", root, LaunchExecutable=r".\custom\platform\Title.exe")
    write(item.parent / "invalid.item", b"\xff\x80")
    write(item.parent / "invalid2.item", "[null]")
    write(item.parent / "invalid3.item", '{"AppName":123,"InstallLocation":[]}')
    write(item.parent / "invalid4.item", "[" * 2000)
    for n, fields in enumerate(
        [
            {"bIsIncompleteInstall": True},
            {"bIsApplication": False},
            {"MainGameAppName": "Parent"},
            {"DisplayName": "Unreal Engine 5.4"},
        ]
    ):
        other = tmp_path / f"Partial{n}"
        write(other / "ShouldNotAppear.exe")
        epic(tmp_path, f"Other{n}", other, **fields)
    assert d.discover() == [
        dict(
            store="epic",
            id="Product",
            name="Epic Title",
            path=root,
            executables=["custom/platform/Title.exe"],
        )
    ]


def test_exe_priority_and_count_limit(tmp_path):
    root = tmp_path / "Title"
    epic(tmp_path, "App", root, LaunchExecutable=r"bin\Main.exe")
    write(root / "bin/Main.exe")
    write(root / "bin/Main-Win64-Shipping.exe")
    write(root / "Large.exe", b"large")
    for i in range(25):
        write(root / f"Small{i}.exe")
    names = d.discover()[0]["executables"]
    assert names[:3] == ["bin/Main.exe", "bin/Main-Win64-Shipping.exe", "Large.exe"]
    assert len(set(names)) == len(names) == 16


def test_system_library_and_user_folders_are_not_game_roots(tmp_path, monkeypatch):
    for i, name in enumerate(("System32", "WindowsApps/Package", "Desktop", "Epic Games")):
        root = tmp_path / name
        write(root / "HelperProgram.exe")
        epic(tmp_path, f"Bad{i}", root)
    monkeypatch.setattr(d, "_executables", lambda *args: pytest.fail("unexpected directory scan"))
    assert d.discover() == []


def test_nonlocal_drives_are_rejected_before_file_access(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "lstat", lambda *args: pytest.fail("unexpected file access"))
    assert d._local_dir(tmp_path, ()) is None
    monkeypatch.setattr(d, "_fixed_drives", lambda: ())
    assert d.discover() == []


def test_refresh_uses_current_files(tmp_path):
    root = steam(tmp_path / "Steam", 501, "Title", "Game\u00a0Edition")
    write(root / "Support/notes.txt")
    assert d.discover() == []
    binary = write(root / "Game.exe")
    assert d.discover() == [
        dict(store="steam", id="501", name="Game\u00a0Edition", path=root, executables=["Game.exe"])
    ]
    binary.unlink()
    assert d.discover() == []


def test_never_probe_escaped_or_network_paths(tmp_path, monkeypatch):
    c = tmp_path / "Steam"
    write(
        c / "steamapps/libraryfolders.vdf",
        '"libraryfolders" { "1" "//no-server/Share" "2" "relative" }',
    )
    outside = tmp_path / "outside"
    write(outside / "Game.exe")
    steam(c, 31, "../../outside")
    steam(c, 32, str(outside))
    steam(c, 33, "Nested/Child")
    write(c / "steamapps/common/Nested/Child/Game.exe")
    for i, invalid in enumerate(
        (
            "//no-server/share",
            r"\\no-server\share",
            r"\\?\C:\invalid",
            "..",
            str(tmp_path.anchor),
            str(tmp_path / "X/../outside"),
        )
    ):
        epic(tmp_path, f"bad{i}", invalid)
    for i, hint in enumerate(
        (
            "../outside/Game.exe",
            str(outside / "Game.exe"),
            r"\\no-server\share\Game.exe",
            r"C:Game.exe",
            "Game.exe:stream",
            r"folder\..\Game.exe",
        )
    ):
        root = tmp_path / f"empty{i}"
        root.mkdir()
        epic(tmp_path, f"Hint{i}", root, LaunchExecutable=hint)
    original = Path.lstat

    def guarded(path):
        assert "no-server" not in str(path)
        assert path != outside and outside not in path.parents
        return original(path)

    monkeypatch.setattr(Path, "lstat", guarded)
    assert d.discover() == []


def test_permission_errors_do_not_hide_other_games(tmp_path, monkeypatch):
    c = tmp_path / "Steam"
    for i in (61, 62, 63, 64):
        write(steam(c, i, str(i)) / "Game.exe")
    real_open, real_scandir, real_stat = Path.open, os.scandir, Path.lstat

    def denied_open(path, *args, **kwargs):
        if path.name == "appmanifest_61.acf":
            raise PermissionError
        return real_open(path, *args, **kwargs)

    def denied_scan(path):
        if Path(path).name == "62":
            raise PermissionError
        return real_scandir(path)

    def denied_stat(path):
        if path.name == "63":
            raise PermissionError
        return real_stat(path)

    monkeypatch.setattr(Path, "open", denied_open)
    monkeypatch.setattr(os, "scandir", denied_scan)
    monkeypatch.setattr(Path, "lstat", denied_stat)
    assert [game["id"] for game in d.discover()] == ["64"]


def test_junction_is_not_followed(tmp_path, monkeypatch):
    root = tmp_path / "junction/OutsideGame"
    epic(tmp_path, "App", root)
    original = Path.lstat

    def simulate(path):
        assert path != root
        if path == root.parent:
            return SimpleNamespace(
                st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT, st_mode=stat.S_IFDIR
            )
        return original(path)

    monkeypatch.setattr(Path, "lstat", simulate)
    assert d.discover() == []


def test_gog_registry_views_and_absolute_exes(tmp_path, monkeypatch):
    root = tmp_path / "GOGTitle"
    binary = write(root / "custom/win/Game.exe")
    extra = tmp_path / "GOG64"
    write(extra / "Other.exe")
    data = {
        "101": {"gameName": "GOG 游戏", "path": str(root), "exe": f'"{binary}"'},
        "102": {"gameName": "GOG 64", "path": str(extra), "exeFile": "Other.exe"},
        "103": {"gameName": "Expansion", "path": str(tmp_path / "DLC"), "dependsOn": "102"},
    }
    write(tmp_path / "DLC/Expansion.exe")

    class Key:
        def __init__(self, values):
            self.values = values

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    def open_key(parent, name, reserved=0, access=0):
        if parent == "HKLM":
            assert name == r"Software\GOG.com\Games"
            return Key(["denied", "101", "103"] if access == 1 else ["101", "102"])
        if parent == "HKCU" or name == "denied":
            raise PermissionError
        return Key(data[name])

    def value(key, field):
        if field not in key.values:
            raise FileNotFoundError
        return key.values[field], 1

    monkeypatch.setattr(
        d,
        "winreg",
        SimpleNamespace(
            HKEY_LOCAL_MACHINE="HKLM",
            HKEY_CURRENT_USER="HKCU",
            KEY_READ=0,
            KEY_WOW64_32KEY=1,
            KEY_WOW64_64KEY=2,
            OpenKey=open_key,
            QueryInfoKey=lambda key: (len(key.values),),
            EnumKey=lambda key, i: key.values[i],
            QueryValueEx=value,
        ),
    )
    assert d.discover() == [
        dict(store="gog", id="101", name="GOG 游戏", path=root, executables=["custom/win/Game.exe"]),
        dict(store="gog", id="102", name="GOG 64", path=extra, executables=["Other.exe"]),
    ]


def test_xbox_content_and_namespaced_package(tmp_path):
    library = tmp_path / "XboxGames"
    root = library / "Title/Content"
    write(
        root / "MicrosoftGame.config",
        '<Game><Identity Name="Package.Title"/><StoreId>9ABC</StoreId>'
        '<ShellVisuals DefaultDisplayName="游戏 X"/>'
        '<ExecutableList><Executable Name="sub\\X.exe"/></ExecutableList></Game>',
    )
    write(root / "sub/X.exe")
    root2 = library / "Folder title"
    write(
        root2 / "AppxManifest.xml",
        '<Package xmlns="urn:test"><Identity Name="Package.Other"/>'
        "<Properties><DisplayName>ms-resource:Name</DisplayName></Properties>"
        '<Applications><Application Executable="Other.exe"/></Applications></Package>',
    )
    write(root2 / "Other.exe")
    write(library / "Unknown/Content/Random.exe")
    write(library / "Invalid/Content/MicrosoftGame.config", "<Game><")
    write(library / "Invalid/Content/Other.exe")
    write(
        library / "DTD/MicrosoftGame.config",
        '<!DOCTYPE Game [<!ENTITY x "unsafe">]><Game><Identity Name="X"/></Game>',
    )
    write(library / "DTD/Other.exe")
    assert d.discover() == [
        dict(store="xbox", id="9ABC", name="游戏 X", path=root, executables=["sub/X.exe"]),
        dict(
            store="xbox", id="Package.Other", name="Folder title", path=root2, executables=["Other.exe"]
        ),
    ]


@pytest.mark.parametrize(
    ("target", "valid"),
    [
        ("Custom\\Installed", True),
        ("..\\Outside", False),
        ("\\\\no-server\\share", False),
    ],
)
def test_xbox_local_gaming_root_marker(tmp_path, target, valid):
    write(tmp_path / ".GamingRoot", b"RGBX\x01\0\0\0" + (target + "\0").encode("utf-16-le"))
    expected = [tmp_path / "XboxGames"]
    if valid:
        expected.append(tmp_path / "Custom/Installed")
    assert list(_xbox_roots((tmp_path,))) == expected
