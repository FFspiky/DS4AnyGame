"""Opt-in installation of the project's own game adapters at fixed destinations."""

import hashlib
import json
import zipfile
from datetime import datetime
from pathlib import Path

from . import cs2
from .cyberpunk import MOD_RELATIVE
from .discovery import _fixed_drives, _is_dir, _local_dir, _plain
from .running import RunningGames, steam_id

ROR2_GAME = Path("Risk of Rain 2_Data/Managed/RoR2.dll")
ROR2_GAME_SHA = "f76c85160547bb488998a60da7a3e889ddf2a4e8885e2252c7e3403d30d20e4a"
ROR2_CORE = Path("BepInEx/core/BepInEx.dll")
ROR2_MOD = Path("BepInEx/plugins/DS4AnyGame.RoR2")
STS2_GAME = Path("data_sts2_windows_x86_64/sts2.dll")
STS2_SHA = "395dc11003ea6abed934d9ce13cec62c151715b30399a0d7805978a4e3bdbbf0"
HK_MANAGED = Path("hollow_knight_Data/Managed")
HK_MOD = HK_MANAGED / "Mods/DS4AnyGame.HollowKnight"
HK_API_SHA = "635f88f09ea9e9eb509e902d5362ee49bed4b4584191f1adc357f42f2ad402f0"
STORY_SHA = "a3be69dcd33e6cffe316d7c17ee5c4f7fcedf0c7b7fa8cf68177398e6594c39f"
STORY_FILES = {
    "ScriptHookRDR2.dll": "3ac29fbe8c92b664e358f7d4f0af2ec9f1ca674885975087ef76bd98bf972a4c",
    "dinput8.dll": "956fb3765572d00f6c08bcae11e9856a00a68107464a87b6ccc6c1ffed46b88a",
}
WUKONG_ENV = Path("b1/Binaries/Win64/ue4ss")
WUKONG_MOD = WUKONG_ENV / "Mods/DS4AnyGame_Wukong"
TITAN_MOD = Path("R2Northstar/mods/DS4AnyGame.Campaign")
CAMPAIGN_ENV = Path("R2Northstar/mods")
# Exact file sets shipped in the public v0.4.0 archive, in SPECS order.
# A partial installation, modified file or mixed revision cannot be upgraded.
PREVIOUS_SCRIPTS = {
    "wukong": (
        "e93892f5888455d509ac9e4b6b7e08e1c399ab5e7cf67dc9982a9d01197eecde",
        "bdb4350b2ecb4ffb18c1af177d699488d523adb15eac357a74ecb50b18b0ae98",
    ),
    "titanfall2": (
        "9de53a894d44112f39077bf8e32b263f857e11d940d4a68f82b5e820cf098af2",
        "623e0d4da7436a2852ec3daa48054f7080e06d170608fe985a423c82f7fd29af",
    ),
}
SINGLE_PLAYER = {
    "wukong": (
        WUKONG_ENV / "UE4SS.dll",
        WUKONG_ENV / "Mods/shared/UEHelpers/UEHelpers.lua",
    ),
    "titanfall2": (
        CAMPAIGN_ENV / "Northstar.Client/mod.json",
        CAMPAIGN_ENV / "Northstar.Custom/mod.json",
        CAMPAIGN_ENV / "Northstar.CustomServers/mod.json",
    ),
}

# game id, process, package directory, destination, files, upstream prerequisites
SPECS = {
    "wukong": (
        2358720,
        "b1/Binaries/Win64/b1-Win64-Shipping.exe",
        "wukong",
        WUKONG_MOD,
        ("Scripts/main.lua", "enabled.txt"),
        "https://docs.ue4ss.com/guides/creating-a-lua-mod.html",
    ),
    "titanfall2": (
        1237970,
        "Titanfall2.exe",
        "titanfall2/DS4AnyGame.Campaign",
        TITAN_MOD,
        ("mod/scripts/vscripts/ds4ag_tf2_campaign.nut", "mod.json"),
        "https://docs.northstar.tf/Wiki/using-northstar/mods/",
    ),
    "re4": (
        2050650,
        "re4.exe",
        "re4",
        Path("reframework/autorun"),
        ("DS4AnyGame_RE4.lua",),
        "https://github.com/praydog/REFramework/releases",
    ),
    "sts1": (
        646570,
        "SlayTheSpire.exe",
        "sts1",
        Path("mods"),
        ("DS4AnyGame.StS1.jar",),
        "https://steamcommunity.com/sharedfiles/filedetails/?id=1605833019",
    ),
    "sts2": (
        2868840,
        "SlayTheSpire2.exe",
        "sts2",
        Path("mods/DS4AnyGameSTS2"),
        ("DS4AnyGameSTS2.dll", "DS4AnyGameSTS2.json"),
        "https://megacrit.com/sts2-mod-rules/",
    ),
    "ror2": (
        632360,
        "Risk of Rain 2.exe",
        "ror2",
        ROR2_MOD,
        ("DS4AnyGame.RoR2.dll",),
        "https://thunderstore.io/c/riskofrain2/p/bbepis/BepInExPack/",
    ),
    "cs2": (
        cs2.APPID,
        cs2.EXE,
        "cs2",
        cs2.DESTINATION,
        (cs2.FILENAME,),
        "https://developer.valvesoftware.com/wiki/Counter-Strike:_Global_Offensive_Game_State_Integration",
    ),
    "cyberpunk": (
        1091500,
        "bin/x64/Cyberpunk2077.exe",
        "cyberpunk2077",
        MOD_RELATIVE,
        ("init.lua", "telemetry.lua", "revision.txt"),
        "https://github.com/maximegmd/CyberEngineTweaks/releases",
    ),
    "hollowknight": (
        367520,
        "hollow_knight.exe",
        "hollowknight",
        HK_MOD,
        ("DS4AnyGame.HollowKnight.dll",),
        "https://github.com/hk-modding/api/releases/tag/1.5.12620-78",
    ),
    "rdr2": (
        1174180,
        "RDR2.exe",
        "rdr2",
        Path("."),
        ("DS4AnyGame.RDR2.asi",),
        "https://www.dev-c.com/rdr2/scripthookrdr2/",
    ),
}


def digest(path, limit=12 * 1024 * 1024):
    try:
        info = path.lstat()
        if not _plain(info, False) or info.st_size > limit:
            return None
        with path.open("rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest()
    except OSError:
        return None


def _plain_file(path):
    try:
        return _plain(path.lstat(), False)
    except OSError:
        return False


def _target(root, relative):
    # All names come from SPECS, never from a browser or a zip member name.
    base = root
    for part in relative.parts[:-1]:
        base = base / part
        if base.exists() and not _is_dir(base):
            raise ValueError("目标目录包含链接或文件，已取消操作")
        if base.is_symlink() or base.is_junction():
            raise ValueError("目标目录包含重定向，已取消操作")
    path = root / relative
    if path.is_symlink() or path.is_junction() or path.exists() and not _plain_file(path):
        raise ValueError("插件目标文件不能是链接或目录")
    return path


def cs2_key(root):
    try:
        return cs2.key_from_file(_target(root, cs2.DESTINATION / cs2.FILENAME))
    except (ValueError, OSError):
        return None


def prerequisites(kind, root):
    if kind in SINGLE_PLAYER:
        try:
            required = (Path(SPECS[kind][1]), *SINGLE_PLAYER[kind])
            return all(_plain_file(_target(root, name)) for name in required)
        except (ValueError, OSError):
            return False
    if kind in ("re4", "sts1", "sts2"):
        try:
            if not _plain_file(_target(root, Path(SPECS[kind][1]))):
                return False
            if kind == "sts2":
                return digest(_target(root, STS2_GAME)) == STS2_SHA
            if kind == "re4":
                return _plain_file(_target(root, Path("dinput8.dll"))) and _is_dir(
                    _target(root, Path("reframework/autorun/DS4AnyGame_RE4.lua")).parent
                )
            # Workshop items are siblings of common/, never plugin destinations.
            if not _plain_file(root / "desktop-1.0.jar"):
                return False
            if (
                root.parent.name.casefold() == "common"
                and root.parent.parent.name.casefold() == "steamapps"
            ):
                apps = root.parent.parent
                base = Path("workshop/content/646570")
                if all(
                    _plain_file(_target(apps, base / item))
                    for item in ("1605060445/ModTheSpire.jar", "1605833019/BaseMod.jar")
                ):
                    return True
            return _plain_file(root / "ModTheSpire.jar") and _plain_file(
                _target(root, Path("mods/BaseMod.jar"))
            )
        except (ValueError, OSError):
            return False
    if kind == "ror2":
        try:
            return (
                _plain_file(_target(root, ROR2_CORE))
                and digest(_target(root, ROR2_GAME)) == ROR2_GAME_SHA
            )
        except ValueError:
            return False
    if kind == "cs2":
        return _is_dir(root / cs2.DESTINATION) and _plain_file(root / cs2.EXE)
    if kind == "cyberpunk":
        return _plain_file(root / "bin/x64/plugins/cyber_engine_tweaks.asi")
    if kind == "rdr2":
        return _plain_file(root / "ScriptHookRDR2.dll") and any(
            _plain_file(root / name) for name in ("dinput8.dll", "version.dll")
        )
    if kind == "hollowknight":
        return digest(root / HK_MANAGED / "Assembly-CSharp.dll") == HK_API_SHA
    return False


def installed(kind, root):
    if kind == "cs2":
        return prerequisites(kind, root) and bool(cs2_key(root))
    if kind not in SPECS:
        return False
    _, _, _, dest, names, _ = SPECS[kind]
    try:
        return all(_plain_file(_target(root, dest / name)) for name in names) and prerequisites(
            kind, root
        )
    except (ValueError, OSError):
        return False


def running(exe, appid):
    if steam_id() == appid:
        return True
    return any(Path(path) == exe for path, _ in RunningGames().candidates({exe.name.casefold()}))


def place(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    # Exclusive creation avoids overwriting concurrent installers.
    with path.open("xb") as file:
        try:
            file.write(data)
            file.flush()
        except Exception:
            file.close()
            path.unlink(missing_ok=True)
            raise


class Addons:
    def __init__(self, root, runtime):
        self.root = Path(root) / "adapters"
        self.runtime = Path(runtime)
        self.archive = self.runtime / "installers/ScriptHookRDR2.zip"
        # An in-tree developer installation may already have the user's
        # downloaded archive. Refer to it in place, never distribute the zip.
        app = self.runtime.parent
        workspace = app.parent.parent
        if (
            not self.archive.exists()
            and app.name == "DS4AnyGame"
            and app.parent.name == "dist"
            and (workspace / "DS4AnyGame.spec").is_file()
        ):
            cached = workspace / "runtime/installers/ScriptHookRDR2.zip"
            if cached.is_file() and not cached.is_symlink():
                self.archive = cached

    def _receipt(self, root):
        tag = hashlib.sha256(str(root).casefold().encode("utf-8")).hexdigest()[:16]
        return self.runtime / "addons" / ("story-" + tag + ".json")

    def _story_owned(self, root):
        try:
            entry = json.loads(self._receipt(root).read_text("utf-8"))
            return entry == STORY_FILES and all(
                digest(root / file) == value for file, value in STORY_FILES.items()
            )
        except (OSError, ValueError, RecursionError):
            return False

    def describe(self, kind, root):
        _, _, directory, dest, names, link = SPECS[kind]
        try:
            own = [(self.root / directory / name, _target(root, dest / name)) for name in names]
        except (OSError, ValueError):
            return dict(
                ready=False,
                installed=False,
                conflict=True,
                available=False,
                story_cached=False,
                story_owned=False,
                url=link,
            )
        matches = (
            [bool(cs2_key(root))]
            if kind == "cs2"
            else [
                bool((expected := digest(source)) and digest(target) == expected)
                for source, target in own
            ]
        )
        legacy = (
            kind in PREVIOUS_SCRIPTS and not all(matches)
            and tuple(digest(t) for _, t in own) == PREVIOUS_SCRIPTS[kind]
        )
        conflict = not legacy and any(
            target.exists() and not same for (_, target), same in zip(own, matches)
        )
        available = prerequisites(kind, root)
        story = kind == "rdr2"
        cached = bool(
            story
            and not available
            and digest(self.archive) == STORY_SHA
            and not any((root / file).exists() for file in (*STORY_FILES, "version.dll"))
        )
        return {
            "ready": available,
            "installed": legacy or all(matches),
            "legacy": legacy,
            "conflict": conflict,
            "available": kind == "cs2" or all(source.is_file() for source, _ in own),
            "story_cached": cached,
            "story_owned": story and self._story_owned(root),
            "url": link,
        }

    def _story_files(self):
        if digest(self.archive) != STORY_SHA:
            raise ValueError("请从作者网站取得对应版本的 ScriptHookRDR2.zip")
        try:
            with zipfile.ZipFile(self.archive) as archive:
                result = {name: archive.read("bin/" + name) for name in STORY_FILES}
        except (OSError, KeyError, zipfile.BadZipFile) as exc:
            raise ValueError("无法读取故事模式依赖") from exc
        if any(hashlib.sha256(data).hexdigest() != STORY_FILES[name] for name, data in result.items()):
            raise ValueError("故事模式依赖校验失败")
        return result

    def apply(self, kind, root, action, *, offline=False, include_runtime=False):
        upgrade = action == "update" and kind in PREVIOUS_SCRIPTS
        if kind not in SPECS or (not upgrade and action not in ("install", "remove")):
            raise ValueError("无效的插件操作")
        root = _local_dir(root, _fixed_drives())
        if not root:
            raise ValueError("找不到本机游戏目录，或目录含有链接")
        appid, program, directory, dest, names, _ = SPECS[kind]
        exe = _target(root, Path(program))
        if not _plain_file(exe):
            raise ValueError("请重新扫描游戏库，未找到匹配的游戏主程序")
        if running(exe, appid):
            raise ValueError("请完全退出游戏后再管理插件")
        if kind == "sts1" and any(
            running(root / "jre/bin" / name, appid) for name in ("java.exe", "javaw.exe")
        ):
            raise ValueError("请先关闭 ModTheSpire 与游戏后再管理插件")
        if kind == "wukong" and running(root / "b1.exe", appid):
            raise ValueError("请先退出游戏及启动器")
        if kind in ("ror2", "sts2", "re4", *SINGLE_PLAYER) and action != "remove" and not offline:
            raise ValueError("请先确认只在单人离线模式使用")
        if kind == "rdr2" and action == "install" and not offline:
            raise ValueError("请先确认仅使用离线故事模式")
        if include_runtime and kind != "rdr2":
            raise ValueError("此游戏需要单独安装前置组件")
        paths = {}
        for name in names:
            target = _target(root, dest / name)
            if kind == "cs2":
                # Use the existing per-install key for removal or an idempotent reinstall.
                paths[target] = cs2.configuration(cs2_key(root))
                continue
            source = self.root / directory / name
            if not digest(source):
                raise ValueError("程序内的插件文件不完整，请重新解压")
            paths[target] = source.read_bytes()
        snapshot = self.describe(kind, root)
        if snapshot["conflict"]:
            raise ValueError("存在不同版本的同名插件，请先备份并手动移走原文件")
        if upgrade and (not snapshot.get("legacy") or not snapshot["ready"]):
            raise ValueError("请确认前置组件可用，并且旧版脚本完整匹配")
        replacement = paths if upgrade else {}
        if snapshot.get("legacy"):
            if action == "install":
                raise ValueError("已安装旧版脚本，请使用更新操作")
            current = {}
            for path, expected in zip(paths, PREVIOUS_SCRIPTS[kind], strict=True):
                if digest(path) != expected:
                    raise ValueError("旧版脚本已变化，已中止操作")
                data = path.read_bytes()
                if hashlib.sha256(data).hexdigest() != expected:
                    raise ValueError("旧版脚本已变化，已中止操作")
                current[path] = data
            paths = current
        if action == "install":
            if include_runtime:
                if not snapshot["story_cached"]:
                    raise ValueError("故事模式依赖已存在或缓存不匹配，保留原有文件")
                deps = {_target(root, Path(k)): v for k, v in self._story_files().items()}
                paths = {**deps, **paths}
            elif not snapshot["ready"]:
                raise ValueError("尚未检测到匹配的前置组件，请先按说明安装")
            written = []
            try:
                for path, data in paths.items():
                    if path.is_file() and path.read_bytes() == data:
                        continue
                    place(path, data)
                    written.append(path)
                if include_runtime:
                    receipt = self._receipt(root)
                    receipt.parent.mkdir(exist_ok=True, parents=True)
                    tmp = receipt.with_suffix(".tmp")
                    tmp.write_text(json.dumps(STORY_FILES), "utf-8")
                    tmp.replace(receipt)
            except Exception:
                for path in reversed(written):
                    if digest(path) == hashlib.sha256(paths[path]).hexdigest():
                        path.unlink()
                raise
            if kind in SINGLE_PLAYER:
                return "离线脚本已放入模组目录。请在兼容的单人环境中启用并确认收到游戏状态"
            return "已安装，重新启动游戏后生效"
        if include_runtime:
            if not snapshot["story_owned"]:
                raise ValueError("无法确认依赖归属，已保留现有文件")
            if any(p.name.casefold() != names[0].casefold() for p in root.glob("*.asi")):
                raise ValueError("目录中还有其他 ASI 模组，请先处理共用依赖")
            for name in STORY_FILES:
                path = _target(root, Path(name))
                if digest(path) != STORY_FILES[name]:
                    raise ValueError("依赖已发生变化，未做移除")
                paths[path] = path.read_bytes()
        backup = self.runtime / "backups" / (kind + "-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
        remove = []
        for path, data in paths.items():
            if not path.exists():
                continue
            if digest(path) != hashlib.sha256(data).hexdigest():
                raise ValueError("文件已发生变化，未做移除")
            place(backup / path.relative_to(root), data)
            remove.append(path)
        removed = []
        updated = []
        try:
            for path in remove:
                if digest(path) != hashlib.sha256(paths[path]).hexdigest():
                    raise ValueError("文件已变化，已中止移除")
                path.unlink()
                removed.append(path)
            for path, data in replacement.items():
                place(path, data)
                updated.append(path)
        except Exception:
            for path in reversed(updated):
                if digest(path) == hashlib.sha256(replacement[path]).hexdigest():
                    path.unlink()
            for path in removed:
                if not path.exists():
                    place(path, paths[path])
            raise
        if upgrade:
            return "已更新离线脚本，旧版备份在 runtime/backups 中"
        if include_runtime:
            self._receipt(root).unlink(missing_ok=True)
        return "已移除选定文件，备份在 runtime/backups 中"
