"""Assemble and verify a portable zip from a fresh PyInstaller staging directory."""

import json
import shutil
import sys
import zipfile
from hashlib import sha256
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from dsany import VERSION  # noqa: E402 - project root added above for standalone scripts
from dsany._setup_hash import SHA256 as SETUP_DIGEST  # noqa: E402

LAUNCHERS = {
    "Start-DS4AnyGame.cmd": "",
}
GUIDES = [
    "development.zh-CN.md",
    "dualsense-feasibility.zh-CN.md",
    "game-support.md",
    "native-bridge.zh-CN.md",
    "cyberpunk2077-rev5.md",
    "cs2.zh-CN.md",
    "discovery.md",
    "assettocorsa.zh-CN.md",
    "f1.zh-CN.md",
    "hollowknight.zh-CN.md",
    "rdr2.zh-CN.md",
    "re4.zh-CN.md",
    "sts1.zh-CN.md",
    "sts2.zh-CN.md",
    "game-feel.zh-CN.md",
    "wukong.zh-CN.md",
    "titanfall2.zh-CN.md",
    "sekiro.zh-CN.md",
    "eldenring.zh-CN.md",
    "game-signals.zh-CN.md",
    "ror2.zh-CN.md",
    "validation.zh-CN.md",
    "game-events.md",
    "getting-started.zh-CN.md",
]
# Manual offline integrations. Never ship loaders, user telemetry or general directory trees.
OBSERVER_SOURCE = (
    "Cargo.toml",
    "Cargo.lock",
    "README.md",
    "src/lib.rs",
    "src/channel.rs",
    "src/observe.rs",
    "examples/replay.rs",
)
OFFLINE_SCRIPTS = (
    "adapters/wukong/Scripts/main.lua",
    "adapters/wukong/enabled.txt",
    "adapters/titanfall2/DS4AnyGame.Campaign/mod.json",
    "adapters/titanfall2/DS4AnyGame.Campaign/mod/scripts/vscripts/ds4ag_tf2_campaign.nut",
)
SOURCES = {
    "re4": ("DS4AnyGame_RE4.lua",),
    "sts1": ("Loopback.java", "Sts1Mod.java", "ModTheSpire.json", "DS4AnyGame.StS1.jar"),
    "sts2": ("CombatMod.cs", "Feedback.cs", "DS4AnyGameSTS2.json", "DS4AnyGameSTS2.dll"),
    "ror2": ("Actions.cs", "Feedback.cs", "Loopback.cs", "Plugin.cs", "DS4AnyGame.RoR2.dll"),
    "cyberpunk2077": ("init.lua", "telemetry.lua", "revision.txt"),
    "rdr2": ("adapter.cpp", "packet.hpp", "telemetry.hpp", "udp.hpp", "DS4AnyGame.RDR2.asi"),
    "hollowknight": ("Feedback.cs", "HollowKnightMod.cs", "Loopback.cs", "DS4AnyGame.HollowKnight.dll"),
}


def copy(src, dst):
    if not src.is_file() or src.is_symlink():
        raise RuntimeError("Missing source " + str(src))
    dst.parent.mkdir(exist_ok=True, parents=True)
    shutil.copyfile(src, dst)


def check(name):
    path = PurePosixPath(name)
    if path.is_absolute() or ".." in path.parts or path.parts[0] != "DS4AnyGame":
        raise ValueError("Invalid package path " + name)
    if path.parts[1] == "runtime":
        raise ValueError("Local preferences must not be published")
    if any(
        part.lower() in {".research", "__pycache__", "appcache", "steamapps", "node_modules", ".git"}
        for part in path.parts
    ):
        raise ValueError("Unexpected directory " + name)
    if path.name.lower() in {
        "scripthookrdr2.dll",
        "bepinex.dll",
        "ror2.dll",
        "assembly-csharp.dll",
        "dinput8.dll",
        "nativetrainer.asi",
        "scripthookrdr2.zip",
        "telemetry.json",
        "settings.json",
        "games.json",
        "routing.json",
        "equipment.json",
        "ds4anygame_wukong.json",
        "guard_log.jsonl",
        "ds4ag_tf2_0.txt",
        "ds4ag_tf2_1.txt",
        "local-games.json",
        "bridge.selftest.exe",
        "ds4anygame.bridge.exe",
        "vdssetup-0.4.0-rc1-x64.exe",
        "login.json",
        "gamestate_integration_ds4anygame.cfg",
        "controller.dat",
        "lease.dat",
        "sts2.dll",
        "godotsharp.dll",
        "ds4anygame_re4.json",
        "reframework.dll",
    }:
        raise ValueError("Unexpected dependency or user file " + name)
    if (
        path.suffix.lower() in {".msi", ".pdb", ".log", ".dmp", ".db", ".acf", ".vdf", ".asi"}
        and path.name != "DS4AnyGame.RDR2.asi"
    ):
        raise ValueError("Unexpected content " + name)
    if path.suffix.lower() == ".jar" and path.name != "DS4AnyGame.StS1.jar":
        raise ValueError("Unexpected Java content " + name)


def assemble(stage):
    stage = stage.resolve(strict=True)
    if stage.parent != ROOT / "build" or not stage.name.startswith("release-"):
        raise ValueError("Use a build/release-* stage")
    package = stage / "DS4AnyGame"
    internal = package / "_internal"
    if not (package / "DS4AnyGame.exe").is_file() or not internal.is_dir():
        raise FileNotFoundError("Expected a complete one-folder build")
    if (package / "runtime").exists() and any(p.is_file() for p in (package / "runtime").rglob("*")):
        raise ValueError("This staging copy has been run. Build a clean copy for distribution.")
    setup = internal / "bridge/DS4AnyGame.BridgeSetup.exe"
    if sha256(setup.read_bytes()).hexdigest() != SETUP_DIGEST:
        raise ValueError("Bridge setup payload differs from embedded checksum")
    if list(setup.parent.iterdir()) != [setup]:
        raise ValueError("Unexpected extra file beside bridge installer")
    for name, flags in LAUNCHERS.items():
        (package / name).write_bytes(
            ('@echo off\r\ncd /d "%~dp0"\r\nstart "" "%~dp0DS4AnyGame.exe"' + flags + "\r\n").encode(
                "ascii"
            )
        )
    for name in (
        "README.md",
        "README.en.md",
        "THIRD-PARTY-NOTICES.md",
        "dsany/capabilities.json",
        "docs/images/cover.png",
        "docs/images/console.png",
        "docs/images/lab.png",
        "docs/images/library.png",
    ):
        copy(ROOT / name, package / name)
    for name in GUIDES:
        copy(ROOT / "docs" / name, package / "docs" / name)
    # This experimental plugin is source-only. Never collect a local build,
    # a third-party host or files from a user's profile.
    for name in OBSERVER_SOURCE:
        rel = Path("adapters/eldenring") / name
        copy(ROOT / rel, package / rel)
    for name in OFFLINE_SCRIPTS:
        copy(ROOT / name, package / name)
        if (internal / name).read_bytes() != (package / name).read_bytes():
            raise RuntimeError("Frozen offline script mismatch: " + name)
    for folder, names in SOURCES.items():
        for name in names:
            rel = Path("adapters") / folder / name
            copy(ROOT / rel, package / rel)
            if (
                rel.suffix not in {".cs", ".hpp", ".cpp", ".java"}
                and rel.name != "ModTheSpire.json"
                and (internal / rel).read_bytes() != (package / rel).read_bytes()
            ):
                raise RuntimeError("Frozen adapter mismatch: " + name)
    if (ROOT / "dsany/capabilities.json").read_bytes() != (
        internal / "dsany/capabilities.json"
    ).read_bytes():
        raise RuntimeError("Offline game catalogue missing or stale")
    for asset in (
        "app.js",
        "app.css",
        "stage.js",
        "controller.png",
        "dualsense.glb",
        "index.html",
        "logo.svg",
        "inter.woff2",
    ):
        if (ROOT / "ui" / asset).read_bytes() != (internal / "ui" / asset).read_bytes():
            raise RuntimeError("Asset mismatch: " + asset)
    zip_path = stage / f"DS4AnyGame-{VERSION}-win64.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=7) as archive:
        for path in sorted(package.rglob("*")):
            if path.is_symlink() or path.is_junction():
                raise RuntimeError("Unexpected link in stage")
            if path.is_dir():
                continue
            name = path.relative_to(stage).as_posix()
            check(name)
            archive.write(path, name)
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
        if len(names) != len(set(n.lower() for n in names)) or archive.testzip() is not None:
            raise ValueError("Corrupt or ambiguous zip entries")
        for name in names:
            check(name)
        observer_prefix = "DS4AnyGame/adapters/eldenring/"
        exported = {name.removeprefix(observer_prefix) for name in names if name.startswith(observer_prefix)}
        if exported != set(OBSERVER_SOURCE) or any(
            name.lower().endswith(("ds4ag_er_observer.dll", "me3.exe")) for name in names
        ):
            raise ValueError("Unexpected offline observer payload")
        catalogue = json.loads(archive.read("DS4AnyGame/_internal/dsany/capabilities.json"))
        if len(catalogue) < 200:
            raise RuntimeError("Offline data not found")
    digest = sha256(zip_path.read_bytes()).hexdigest()
    zip_path.with_suffix(".zip.sha256").write_text(digest + "  " + zip_path.name + "\n", "ascii")
    print("Verified", len(names), "files,", len(catalogue), "games,", zip_path.stat().st_size, "bytes")
    print("SHA256", digest)
    return zip_path


if __name__ == "__main__":
    assemble(Path(sys.argv[1]))
