"""Build the optional Java 8 observer using read-only local compile references.

No downloads, game launch, mod installation, annotation processors or repackaged
libraries. A Java 8 JDK or a newer JDK supporting --release 8 is required.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "adapters/sts1"
WORK = ROOT / "build/sts1"
OUTPUT = SRC / "DS4AnyGame.StS1.jar"
CLASSES = ("Sts1Mod", "Loopback")
REFERENCES = (
    "desktop-1.0.jar",
    "1605060445/ModTheSpire.jar",
    "1605833019/BaseMod.jar",
)


def steam_paths():
    if os.name != "nt":
        return None, None
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
        steam = Path(winreg.QueryValueEx(key, "SteamPath")[0])
    vdf = (steam / "steamapps/libraryfolders.vdf").read_text(encoding="utf-8-sig")
    game = workshop = None
    paths = re.findall(r'"path"\s+"([^"]+)"', vdf)
    for root in [steam, *(Path(x.replace("\\\\", "\\")) for x in paths)]:
        apps = root / "steamapps"
        manifest = apps / "appmanifest_646570.acf"
        if manifest.is_file():
            name = re.search(r'"installdir"\s+"([^"/\\]+)"', manifest.read_text("utf-8-sig"))
            if name and (apps / "common" / name[1] / REFERENCES[0]).is_file():
                game = apps / "common" / name[1]
        candidate = apps / "workshop/content/646570"
        if all((candidate / jar).is_file() for jar in REFERENCES[1:]):
            workshop = candidate
    return game, workshop


def compiler(jdk=None):
    name = "javac.exe" if os.name == "nt" else "javac"
    if jdk:
        return jdk / "bin" / name
    if os.environ.get("JAVA_HOME"):
        path = Path(os.environ["JAVA_HOME"]) / "bin" / name
        if path.is_file():
            return path
    path = shutil.which(name)
    if path:
        return Path(path)
    return next((ROOT / ".research/sts1-tools").glob("jdk*/bin/" + name), None)


def java_env():
    env = os.environ.copy()
    options = ("JAVA_TOOL_OPTIONS", "_JAVA_OPTIONS", "JDK_JAVA_OPTIONS", "JDK_JAVAC_OPTIONS")
    for key in (*options, "CLASSPATH"):
        env.pop(key, None)
    return env


def compile_java(javac, files, refs, output):
    output.mkdir()
    env = java_env()
    command = [
        str(javac), "-J-XX:-UsePerfData", "-J-Djava.io.tmpdir=" + str(output.parent),
        "-J-Duser.home=" + str(output.parent),
    ]
    version = subprocess.check_output(
        [*command, "-version"], stderr=subprocess.STDOUT, text=True, env=env, timeout=15,
    )
    target = ["-source", "8", "-target", "8"] if "javac 1.8." in version else ["--release", "8"]
    subprocess.run(
        [
            *command, *target, "-encoding", "UTF-8", "-g:none", "-proc:none", "-implicit:none",
            "-sourcepath", str(output), "-classpath", os.pathsep.join(map(str, refs)) or str(output),
            "-d", str(output), *map(str, files),
        ],
        check=True, env=env, timeout=60,
    )


def package(classes, target):
    metadata = (SRC / "ModTheSpire.json").read_bytes()
    info = json.loads(metadata)
    if info["modid"] != "ds4anygame_sts1" or info["dependencies"] != ["basemod"]:
        raise ValueError("Bad mod metadata")
    names = {"ds4anygame/sts1/" + name + ".class" for name in CLASSES}
    if {f.relative_to(classes).as_posix() for f in classes.rglob("*.class")} != names:
        raise ValueError("Unexpected compiler output")
    files = {"ModTheSpire.json": metadata}
    for name in sorted(names):
        data = (classes / name).read_bytes()
        if data[:8] != bytes.fromhex("cafebabe00000034"):
            raise ValueError("Java 8 bytecode required")
        files[name] = data
    with zipfile.ZipFile(target, "w") as jar:
        for name, data in files.items():
            entry = zipfile.ZipInfo(name)  # Fixed timestamp, no local paths.
            entry.create_system = 0
            jar.writestr(entry, data, compress_type=zipfile.ZIP_DEFLATED)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, help="JDK root containing bin/javac")
    parser.add_argument("--game", type=Path, help="Slay the Spire root")
    parser.add_argument("--workshop", type=Path, help="Workshop content/646570 root")
    args = parser.parse_args()
    javac = compiler(args.jdk)
    if not javac or not javac.is_file():
        raise SystemExit("JDK not found. Use --jdk.")
    game, workshop = args.game, args.workshop
    if not game or not workshop:
        original, mods = steam_paths()
        game, workshop = game or original, workshop or mods
    if not game or not workshop:
        raise SystemExit("Supply --game and --workshop for the existing Steam 646570 installation.")
    refs = [game / REFERENCES[0], *(workshop / ref for ref in REFERENCES[1:])]
    for ref in refs:
        if not ref.is_file():
            raise SystemExit("Missing local compile reference: " + ref.name)
    WORK.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        classes = Path(tmp) / "classes"
        compile_java(javac, [SRC / (name + ".java") for name in CLASSES], refs, classes)
        jar = Path(tmp) / OUTPUT.name
        package(classes, jar)
        jar.replace(OUTPUT)
    print(f"Built {OUTPUT.name} (Java 8, {len(CLASSES)} project classes)")


if __name__ == "__main__":
    main()
