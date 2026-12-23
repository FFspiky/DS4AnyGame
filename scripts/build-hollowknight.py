"""Compile the optional Hollow Knight mod without touching the game installation."""

import argparse
import io
import os
import re
import subprocess
import urllib.request
import zipfile
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "adapters/hollowknight"
WORK = ROOT / ".research/hollowknight"
API = WORK / "v78/Assembly-CSharp.dll"
DLL = SRC / "DS4AnyGame.HollowKnight.dll"
FILES = [SRC / name for name in ("HollowKnightMod.cs", "Feedback.cs", "Loopback.cs")]
GAME_VERSION = "1.5.12620"
TAG = GAME_VERSION + "-78"
ARCHIVE_SHA = "2215288bdff23f2cd5df4df1af81da09238c67bef4318ea61bc132523d19b4f0"
API_SHA = "635f88f09ea9e9eb509e902d5362ee49bed4b4584191f1adc357f42f2ad402f0"


def find_compiler():
    for key in ("ProgramFiles(x86)", "ProgramFiles"):
        vs = Path(os.environ.get(key, "C:/Program Files")) / "Microsoft Visual Studio"
        tools = sorted(vs.glob("*/*/MSBuild/Current/Bin/Roslyn/csc.exe"), reverse=True)
        if tools:
            return tools[0]
    raise SystemExit("Roslyn csc.exe not found. Pass --compiler pointing to the VS desktop compiler.")


def find_managed():
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as steam:
        root = Path(winreg.QueryValueEx(steam, "SteamPath")[0])
    folders = (root / "steamapps/libraryfolders.vdf").read_text(encoding="utf-8-sig")
    paths = re.findall(r'"path"\s+"([^"]+)"', folders)
    for library in [root, *(Path(p.replace("\\\\", "\\")) for p in paths)]:
        manifest = library / "steamapps/appmanifest_367520.acf"
        if manifest.is_file():
            match = re.search(r'"installdir"\s+"([^"]+)"', manifest.read_text(encoding="utf-8-sig"))
            if match:
                managed = manifest.parent / "common" / match[1] / "hollow_knight_Data/Managed"
                if (managed / "Assembly-CSharp.dll").is_file():
                    return managed
    raise SystemExit("Steam 367520 not found. Pass --managed pointing to hollow_knight_Data/Managed.")


def fetch_api():
    """Fetch one matching compiler reference from the upstream release, never install it."""
    urls = (
        "https://api.github.com/repos/hk-modding/api/releases/assets/877655310",
        f"https://github.com/hk-modding/api/releases/download/{TAG}/moddingapi.v78.windows.zip",
    )
    for url in urls:
        request = urllib.request.Request(
            url, headers={"User-Agent": "DS4AnyGame-build", "Accept": "application/octet-stream"}
        )
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                archive = response.read(8 * 1024 * 1024)
        except OSError as error:
            print(f"Release download failed: {error}")
            continue
        if sha256(archive).hexdigest() != ARCHIVE_SHA:
            continue
        with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
            reference = bundle.read("Assembly-CSharp.dll")
        if sha256(reference).hexdigest() != API_SHA:
            raise SystemExit("Unexpected v78 reference digest")
        API.parent.mkdir(parents=True, exist_ok=True)
        API.write_bytes(reference)
        return
    raise SystemExit("No verified v78 download. Provide the matching release DLL with --api.")


def compile_cs(compiler, target, extra, sources=FILES):
    WORK.mkdir(parents=True, exist_ok=True)
    command = [
        compiler,
        "/nologo",
        "/noconfig",
        "/langversion:7.3",
        "/deterministic+",
        "/optimize+",
        "/platform:anycpu",
        "/warn:4",
        "/warnaserror+",
        f"/out:{target}",
        *extra,
        *sources,
    ]
    subprocess.run(command, check=True, cwd=WORK, env=dict(os.environ, TMP=str(WORK), TEMP=str(WORK)))


def check(binary):
    import pefile

    with pefile.PE(str(binary)) as pe:
        if not pe.is_dll() or not pe.OPTIONAL_HEADER.DATA_DIRECTORY[14].VirtualAddress:
            raise SystemExit("Expected a managed DLL")
    raw = binary.read_bytes()
    for name in (
        b"ITogglableMod",
        b"HollowKnightMod",
        b"ModHooks",
        b"add_HeroUpdateHook",
        b"remove_HeroUpdateHook",
        b"Assembly-CSharp",
        b"UnityEngine.Physics2DModule",
    ):
        if name not in raw:
            raise SystemExit(f"Missing CLR metadata: {name!r}")
    print(binary.name, len(raw), "bytes, SHA-256", sha256(raw).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--managed", type=Path, help="Read-only local game Managed directory")
    parser.add_argument("--compiler", type=Path, help="Path to Roslyn csc.exe")
    parser.add_argument("--check", action="store_true", help="Check the existing DLL only")
    api = parser.add_mutually_exclusive_group()
    api.add_argument("--api", type=Path, help="v78 Windows Assembly-CSharp.dll")
    api.add_argument("--fetch-api", action="store_true", help="Download the pinned build reference")
    args = parser.parse_args()
    if args.check:
        check(DLL)
        return

    managed = (args.managed or find_managed()).resolve()
    game = managed / "Assembly-CSharp.dll"
    if GAME_VERSION.encode("utf-16le") not in game.read_bytes():
        raise SystemExit(f"Expected Hollow Knight {GAME_VERSION}. No output was replaced.")
    reference = args.api.resolve() if args.api else API
    if args.fetch_api:
        fetch_api()
    elif not args.api and not API.exists():
        reference = game
    if sha256(reference.read_bytes()).hexdigest() != API_SHA:
        raise SystemExit("Need the matching Modding API v78 reference. Use --fetch-api or --api.")

    references = [
        managed / (name + ".dll")
        for name in (
            "mscorlib",
            "System",
            "System.Core",
            "netstandard",
            "UnityEngine",
            "UnityEngine.CoreModule",
            "UnityEngine.Physics2DModule",
        )
    ]
    candidate = WORK / DLL.name
    compiler = (args.compiler or find_compiler()).resolve()
    compile_cs(
        compiler,
        candidate,
        ["/nostdlib+", "/target:library", *(f"/reference:{path}" for path in [*references, reference])],
    )
    check(candidate)
    candidate.replace(DLL)
    print(f"Built for {TAG}: {DLL}")


if __name__ == "__main__":
    main()
