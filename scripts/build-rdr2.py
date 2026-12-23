"""Build the story-mode ASI or the independent, SDK-free replay driver."""

import argparse
import os
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "adapters/rdr2"
OUT = ROOT / "build/rdr2"
TEMP = ROOT / ".research/rdr-work"
ASI = SRC / "DS4AnyGame.RDR2.asi"
HOOK = b"scripthookrdr2.dll"
IMPORTS = {
    b"?scriptRegister@@YAXPEAUHINSTANCE__@@P6AXXZ@Z",
    b"?scriptUnregister@@YAXPEAUHINSTANCE__@@@Z",
    b"?scriptWait@@YAXK@Z",
    b"?nativeInit@@YAX_K@Z",
    b"?nativePush64@@YAX_K@Z",
    b"?nativeCall@@YAPEA_KXZ",
}


def verify(binary, runtime):
    import pefile

    # Read PE tables as data. Never load the game, its runtime or the plugin.
    with pefile.PE(str(binary)) as pe:
        if (
            pe.FILE_HEADER.Machine != 0x8664
            or not pe.is_dll()
            or pe.OPTIONAL_HEADER.Magic != 0x20B
            or not pe.OPTIONAL_HEADER.AddressOfEntryPoint
        ):
            raise ValueError("Expected an x64 PE32+ DLL with an entry point")
        imports = {lib.dll.lower(): {s.name for s in lib.imports} for lib in pe.DIRECTORY_ENTRY_IMPORT}
        if imports.get(HOOK) != IMPORTS:
            raise ValueError(f"Unexpected ScriptHookRDR2 imports: {imports.get(HOOK)}")
        if not {b"socket", b"sendto", b"closesocket"} <= imports.get(b"ws2_32.dll", set()):
            raise ValueError("Missing UDP sender")
        print("Verified x64 DLL imports:", ", ".join(key.decode() for key in sorted(imports)))
    if runtime:
        with pefile.PE(str(runtime)) as dll:
            if dll.FILE_HEADER.Machine != 0x8664 or not dll.is_dll():
                raise ValueError("Expected an x64 ScriptHookRDR2.dll")
            missing = IMPORTS - {s.name for s in dll.DIRECTORY_ENTRY_EXPORT.symbols}
            if missing:
                raise ValueError(f"Missing runtime exports: {missing}")
        print("All six SDK imports match", runtime)
    else:
        print("No local runtime provided. Only the plugin import table was checked.")
    print("SHA-256", sha256(binary.read_bytes()).hexdigest())


def compile_target(source, output, extra):
    import ziglang

    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT))
    from dsany.events import KINDS

    OUT.mkdir(parents=True, exist_ok=True)
    TEMP.mkdir(parents=True, exist_ok=True)
    env = dict(
        os.environ,
        TEMP=str(TEMP),
        TMP=str(TEMP),
        ZIG_LOCAL_CACHE_DIR=str(TEMP / "zig-local"),
        ZIG_GLOBAL_CACHE_DIR=str(TEMP / "zig-global"),
    )
    zig = Path(ziglang.__file__).parent / "zig.exe"
    # The SDK .lib has MSVC-decorated C++ imports. Keep the exact ABI.
    cancel = "bow_cancel" if "bow_cancel" in KINDS else "reset"
    print("Bow cancellation event:", cancel)
    command = [
        zig,
        "cc",
        "-target",
        "x86_64-windows-msvc",
        "-std=c++17",
        "-O2",
        "-s",
        f"-DRDR2_HAS_BOW_CANCEL={int(cancel == 'bow_cancel')}",
        "-fms-extensions",
        "-fno-strict-aliasing",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-Wno-unused-command-line-argument",
        SRC / source,
        *extra,
        "-lkernel32",
        "-lws2_32",
        "-o",
        output,
    ]
    subprocess.run(command, cwd=OUT, env=env, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--replay", action="store_true", help="Only build the test executable")
    mode.add_argument("--check", action="store_true", help="Check the existing ASI without compiling")
    parser.add_argument("--sdk", type=Path, default=ROOT / ".research/rdr2-sdk")
    local = ROOT / ".research/rdr2-runtime/bin/ScriptHookRDR2.dll"
    parser.add_argument(
        "--runtime",
        type=Path,
        default=local if local.is_file() else None,
        help="Optional local DLL for an offline export check",
    )
    args = parser.parse_args()
    if args.replay:
        driver = OUT / "replay.exe"
        compile_target("replay.cpp", driver, [])
        print(driver)
        return
    if args.check:
        verify(ASI, args.runtime)
        return

    sdk = args.sdk.resolve()
    library = sdk / "lib/ScriptHookRDR2.lib"
    for path in (sdk / "inc/natives.h", library):
        if not path.is_file():
            parser.error(f"Missing {path}. Pass --sdk pointing at your private SDK.")
    candidate = OUT / "DS4AnyGame.RDR2.dll"
    compile_target("adapter.cpp", candidate, ["-shared", "-isystem", sdk / "inc", library])
    verify(candidate, args.runtime)
    candidate.replace(ASI)
    print(ASI)


if __name__ == "__main__":
    main()
