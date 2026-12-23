"""Build the optional offline RoR2 observer. Never load or install a game DLL."""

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
SRC = ROOT / "adapters/ror2"
WORK = ROOT / ".research/ror2"
OUT = ROOT / "build/ror2"
DLL = SRC / "DS4AnyGame.RoR2.dll"
FILES = [SRC / name for name in ("Plugin.cs", "Actions.cs", "Feedback.cs", "Loopback.cs")]
API = WORK / "BepInEx.dll"
URL = "https://nuget.bepinex.dev/v3/package/bepinex.baselib/5.4.21/bepinex.baselib.5.4.21.nupkg"
PACKAGE_SHA = "5fc1e42e0273e0a74d3f99b81944b5bf1c887cbba70893bf8e90d5f1d8cd8dae"
API_SHA = "475f794330ff7da4e70f892694498cf516d41eb9b064faa5797e09a1dd546b33"
GAME_SHA = "f76c85160547bb488998a60da7a3e889ddf2a4e8885e2252c7e3403d30d20e4a"
BUILD_ID = "27247517"
REFERENCES = (
    "mscorlib",
    "System",
    "System.Core",
    "netstandard",
    "UnityEngine",
    "UnityEngine.CoreModule",
    "com.unity.multiplayer-hlapi.Runtime",
    "Facepunch.Steamworks",
    "RoR2",
)


def find_compiler():
    for key in ("ProgramFiles", "ProgramFiles(x86)"):
        if key in os.environ:
            root = Path(os.environ[key]) / "Microsoft Visual Studio"
            for path in sorted(root.glob("*/*/MSBuild/Current/Bin/Roslyn/csc.exe"), reverse=True):
                if path.is_file():
                    return path
    raise SystemExit("Desktop Roslyn csc.exe not found. Use --compiler.")


def find_managed():
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
        steam = Path(winreg.QueryValueEx(key, "SteamPath")[0])
    vdf = (steam / "steamapps/libraryfolders.vdf").read_text(encoding="utf-8-sig")
    for library in [
        steam,
        *(Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', vdf)),
    ]:
        manifest = library / "steamapps/appmanifest_632360.acf"
        if manifest.is_file():
            match = re.search(r'"installdir"\s+"([^"\\/]+)"', manifest.read_text(encoding="utf-8-sig"))
            if match:
                managed = manifest.parent / "common" / match[1] / "Risk of Rain 2_Data/Managed"
                if (managed / "RoR2.dll").is_file():
                    return managed
    raise SystemExit("Steam 632360 not found. Pass --managed pointing to Risk of Rain 2_Data/Managed.")


def verify(data, digest, label):
    if sha256(data).hexdigest() != digest:
        raise SystemExit(f"Unexpected SHA-256 for {label}. Review the reference before rebuilding.")


def extract_reference(package):
    verify(package, PACKAGE_SHA, "BepInEx.BaseLib 5.4.21")
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        data = archive.read("lib/netstandard2.0/BepInEx.dll")
    verify(data, API_SHA, "BepInEx.dll")
    WORK.mkdir(parents=True, exist_ok=True)
    API.write_bytes(data)


def compile_cs(compiler, output, options, sources=FILES):
    output.parent.mkdir(exist_ok=True, parents=True)
    command = [
        compiler,
        "/nologo",
        "/noconfig",
        "/langversion:7.3",
        "/deterministic+",
        "/optimize+",
        "/platform:anycpu",
        "/warnaserror+",
        f"/out:{output}",
        *options,
        *sources,
    ]
    env = dict(os.environ, TMP=str(output.parent), TEMP=str(output.parent))
    subprocess.run(command, cwd=output.parent, env=env, check=True, timeout=60)


def check(binary):
    import pefile

    data = binary.read_bytes()
    with pefile.PE(data=data) as pe:
        cli = pe.OPTIONAL_HEADER.DATA_DIRECTORY[14]
        if not pe.is_dll() or not cli.VirtualAddress:
            raise SystemExit("Expected a managed DLL")
        header = pe.get_data(cli.VirtualAddress, cli.Size)
        if not int.from_bytes(header[16:20], "little") & 1:
            raise SystemExit("Expected IL-only code")
        offset = int.from_bytes(header[8:12], "little")
        size = int.from_bytes(header[12:16], "little")
        meta = pe.get_data(offset, size)
    for name in (
        "BepInPlugin",
        "BepInProcess",
        "BaseUnityPlugin",
        "RoR2",
        "Facepunch.Steamworks",
        "get_isInSinglePlayer",
        "get_IsLoggedOn",
        "add_onServerDamageDealt",
        "remove_onServerDamageDealt",
        "FirePistol2",
        "FireArrowSnipe",
        "SendTo",
    ):
        if name.encode() + b"\0" not in meta:
            raise SystemExit("Missing metadata: " + name)
    for name in (b"HarmonyLib", b"MonoMod", b"Replay", b"ReadProcessMemory", b"WriteProcessMemory"):
        if name in meta:
            raise SystemExit("Unexpected release dependency: " + name.decode())
    print(binary.name, len(data), "bytes, SHA-256", sha256(data).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Inspect existing DLL only, offline")
    parser.add_argument("--managed", type=Path, help="Read-only game Managed directory")
    parser.add_argument("--compiler", type=Path, help="Visual Studio desktop Roslyn csc.exe")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--fetch-api", action="store_true", help="Download the pinned reference only")
    source.add_argument("--package", type=Path, help="Local BepInEx.BaseLib 5.4.21 nupkg")
    source.add_argument("--api", type=Path, help="Extracted, pinned BepInEx.dll reference")
    args = parser.parse_args()
    if args.check:
        check(DLL)
        return
    managed = (args.managed or find_managed()).resolve()
    verify((managed / "RoR2.dll").read_bytes(), GAME_SHA, f"RoR2.dll (Steam {BUILD_ID})")
    if args.fetch_api:
        request = urllib.request.Request(
            URL,
            headers={
                "User-Agent": "DS4AnyGame-build/1.0 (+BepInEx-reference)",
                "Accept": "application/octet-stream",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                extract_reference(response.read(2_000_000))
        except OSError as error:
            parser.error(f"Reference download failed: {error}. Use --package for an offline build.")
    elif args.package:
        extract_reference(args.package.read_bytes())
    api = (args.api or API).resolve()
    if not api.is_file():
        parser.error("Missing reference. Use --fetch-api or --package.")
    verify(api.read_bytes(), API_SHA, api.name)
    references = [managed / (name + ".dll") for name in REFERENCES] + [api]
    options = ["/target:library", "/nostdlib+", *(f"/reference:{path}" for path in references)]
    candidate = OUT / DLL.name
    compile_cs((args.compiler or find_compiler()).resolve(), candidate, options)
    check(candidate)
    if not DLL.is_file() or DLL.read_bytes() != candidate.read_bytes():
        DLL.write_bytes(candidate.read_bytes())
    print("Verified against Steam", BUILD_ID, "and BepInEx.BaseLib 5.4.21")


if __name__ == "__main__":
    main()
