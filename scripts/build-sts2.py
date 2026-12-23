"""Compile the native STS2 mod from read-only game references. No installation."""

import argparse
import json
import os
import re
import subprocess
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "adapters/sts2"
OUT = ROOT / "build/sts2"
NAME = "DS4AnyGameSTS2"
DLL = SRC / (NAME + ".dll")
FILES = (SRC / "CombatMod.cs", SRC / "Feedback.cs")
GAME_SHA = "395dc11003ea6abed934d9ce13cec62c151715b30399a0d7805978a4e3bdbbf0"
REFERENCES = (
    "mscorlib",
    "netstandard",
    "System.Private.CoreLib",
    "System.Runtime",
    "System.Collections",
    "System.Net.Primitives",
    "System.Net.Sockets",
    "System.Memory",
    "Microsoft.Win32.Primitives",
    "GodotSharp",
    "sts2",
)


def compiler():
    for key in ("ProgramFiles", "ProgramFiles(x86)"):
        if key in os.environ:
            vs = Path(os.environ[key]) / "Microsoft Visual Studio"
            for tool in sorted(vs.glob("*/*/MSBuild/Current/Bin/Roslyn/csc.exe"), reverse=True):
                if tool.is_file():
                    return tool
    raise SystemExit("Desktop Roslyn not found. Specify --compiler.")


def managed():
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
        steam = Path(winreg.QueryValueEx(key, "SteamPath")[0])
    vdf = (steam / "steamapps/libraryfolders.vdf").read_text(encoding="utf-8-sig")
    paths = re.findall(r'"path"\s+"([^"]+)"', vdf)
    for library in [steam, *(Path(p.replace("\\\\", "\\")) for p in paths)]:
        manifest = library / "steamapps/appmanifest_2868840.acf"
        if manifest.is_file():
            match = re.search(r'"installdir"\s+"([^"\\/]+)"', manifest.read_text(encoding="utf-8-sig"))
            if match:
                path = manifest.parent / "common" / match[1] / "data_sts2_windows_x86_64"
                if (path / "sts2.dll").is_file():
                    return path
    raise SystemExit("Steam 2868840 not found. Pass --managed pointing to data_sts2_windows_x86_64.")


def compile_cs(tool, output, options, sources=FILES):
    output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        tool,
        "/nologo",
        "/noconfig",
        "/langversion:12",
        "/deterministic+",
        "/optimize+",
        "/warnaserror+",
        f"/out:{output}",
        *options,
        *sources,
    ]
    env = dict(os.environ, TMP=str(output.parent), TEMP=str(output.parent))
    subprocess.run(command, cwd=output.parent, env=env, check=True, timeout=60)


def check(binary):
    import pefile

    manifest = json.loads((SRC / (NAME + ".json")).read_text(encoding="utf-8"))
    if (
        manifest["id"] != NAME
        or binary.stem != NAME
        or manifest["has_dll"] is not True
        or manifest["has_pck"] is not False
        or manifest["affects_gameplay"] is not False
        or any(manifest.get(key) for key in ("dependencies", "extra_dlls", "extra_pcks"))
    ):
        raise SystemExit("Expected one native, gameplay-neutral mod DLL and its matching manifest.")
    data = binary.read_bytes()
    with pefile.PE(data=data) as pe:
        cli = pe.OPTIONAL_HEADER.DATA_DIRECTORY[14]
        if not pe.is_dll() or not cli.VirtualAddress:
            raise SystemExit("Expected managed DLL")
        header = pe.get_data(cli.VirtualAddress, cli.Size)
        if not int.from_bytes(header[16:20], "little") & 1 or any(header[24:32]):
            raise SystemExit("Expected IL-only mod without embedded resources")
        offset = int.from_bytes(header[8:12], "little")
        metadata = pe.get_data(offset, int.from_bytes(header[12:16], "little"))
    for name in (
        "ModInitializerAttribute", "Initialize", "GodotSharp", "sts2", "add_CombatBegan",
        "add_CombatEnded", "add_TurnStarted", "add_Changed", "remove_Changed",
        "CardPlayStartedEntry", "DamageReceivedEntry", "BlockGainedEntry", "SendTo",
    ):
        if name.encode() + b"\0" not in metadata:
            raise SystemExit("Missing metadata: " + name)
    for name in (b"HarmonyLib", b"MonoMod", b"DebugOnlyGetState", b"Replay\0", b"GodotSharpEditor"):
        if name in metadata:
            raise SystemExit("Unexpected dependency in release: " + name.decode())
    print(binary.name, len(data), "bytes, SHA-256", sha256(data).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check existing mod only, without a game")
    parser.add_argument("--managed", type=Path, help="Game's data_sts2_windows_x86_64 directory")
    parser.add_argument("--compiler", type=Path, help="Visual Studio desktop Roslyn csc.exe")
    args = parser.parse_args()
    if args.check:
        check(DLL)
        return
    folder = (args.managed or managed()).resolve()
    if sha256((folder / "sts2.dll").read_bytes()).hexdigest() != GAME_SHA:
        parser.error("Unexpected game assembly. Recheck the public API against Steam build 27301894.")
    refs = [f"/reference:{folder / (name + '.dll')}" for name in REFERENCES]
    candidate = OUT / DLL.name
    compile_cs((args.compiler or compiler()).resolve(), candidate, ["/target:library", "/nostdlib+", *refs])
    check(candidate)
    if not DLL.is_file() or DLL.read_bytes() != candidate.read_bytes():
        DLL.write_bytes(candidate.read_bytes())


if __name__ == "__main__":
    main()
