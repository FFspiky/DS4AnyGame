"""Explicit local game entries for installations outside supported launchers."""

import json
import zlib
from pathlib import Path

from .discovery import _fixed_drives, _local_dir, _plain, _text, _valid_parts


def _entry(value, name, drives):
    text = _text(value)
    if text.startswith('"') and text.endswith('"'):
        text = text[1:-1]
    exe = Path(text)
    if exe.suffix.casefold() != ".exe" or not _valid_parts((exe.name,)):
        raise ValueError("请粘贴游戏主程序的完整 .exe 路径")
    if not _local_dir(exe.parent, drives):
        raise ValueError("请使用本机固定磁盘上存在的游戏目录，避开系统目录和链接")
    try:
        if not _plain(exe.lstat(), False):
            raise OSError()
    except OSError as exc:
        raise ValueError("找不到此游戏程序，请检查文件名和路径") from exc
    title = _text(name) or exe.stem
    if len(title) > 100:
        raise ValueError("游戏名称请控制在 100 字以内")
    identity = 10_000_000_000 + zlib.crc32(str(exe).casefold().encode("utf-8"))
    return identity, exe, title


class LocalGames:
    def __init__(self, runtime):
        self.path = Path(runtime) / "local-games.json"

    def load(self, strict=False):
        try:
            if self.path.stat().st_size > 512 * 1024:
                raise ValueError()
            entries = json.loads(self.path.read_text("utf-8-sig"))
            if not isinstance(entries, dict) or len(entries) > 256:
                raise ValueError()
            return entries
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, RecursionError) as exc:
            if strict:
                raise ValueError("无法读取本地游戏列表，请检查 local-games.json") from exc
            return {}

    def save(self, entries):
        tmp = self.path.with_suffix(".tmp")
        data = json.dumps(entries, ensure_ascii=False, indent=2)
        if len(data.encode("utf-8")) > 512 * 1024 or len(entries) > 256:
            raise ValueError("本地游戏列表已满")
        tmp.write_text(data, "utf-8")
        tmp.replace(self.path)

    def add(self, value, name, library):
        key, exe, title = _entry(value, name, _fixed_drives())
        if any(
            exe.is_relative_to(folder) and not library.items[i].get("custom")
            for i, folder in library.paths.items()
        ):
            raise ValueError("此目录已被自动识别，请直接在游戏库中设置")
        entries = self.load(strict=True)
        if str(key) in entries:
            raise ValueError("这款游戏已在本地列表中")
        entries[str(key)] = {"exe": str(exe), "title": title}
        self.save(entries)
        return key

    def remove(self, key):
        entries = self.load(strict=True)
        if str(key) not in entries:
            raise ValueError("找不到手动添加的游戏")
        del entries[str(key)]
        self.save(entries)

    def rows(self):
        drives = _fixed_drives()
        for saved, data in self.load().items():
            if not isinstance(data, dict):
                continue
            try:
                key, exe, title = _entry(data.get("exe"), data.get("title"), drives)
            except (ValueError, TypeError):
                continue
            if saved != str(key):
                continue
            yield dict(
                store="local",
                id=saved,
                name=title,
                path=exe.parent,
                executables=[exe.name],
                custom=True,
            )
