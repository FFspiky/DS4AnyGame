"""Game catalog with evidence-based capability hints and optional fixed adapters."""

import json
import os
import re
import zlib
from pathlib import Path

from .addons import SPECS, installed
from .game_feel import describe
from .local_games import LocalGames

FORZA = {
    2483190: "极限竞速：地平线 6",
    1551360: "极限竞速：地平线 5",
    1293830: "极限竞速：地平线 4",
    2440510: "极限竞速 Motorsport",
}
F1 = {2108330: "F1 23", 2488620: "F1 24", 3059520: "F1 25"}
ASSETTO = {244210: "神力科莎", 805550: "神力科莎 竞速版"}
RACING = ("forza", "f1", "assetto")
SPECIAL = {
    2050650: ("生化危机 4 重制版", "re4"),
    646570: ("杀戮尖塔", "sts1"),
    2868840: ("杀戮尖塔 2", "sts2"),
    730: ("反恐精英 2", "cs2"),
    632360: ("雨中冒险 2", "ror2"),
    1091500: ("赛博朋克 2077", "cyberpunk"),
    1174180: ("荒野大镖客：救赎 2", "rdr2"),
    367520: ("空洞骑士", "hollowknight"),
    **{key: (title, "forza") for key, title in FORZA.items()},
    **{key: (title, "f1") for key, title in F1.items()},
    **{key: (title, "assetto") for key, title in ASSETTO.items()},
}
PRIORITY = [1091500, 2483190, 1174180, 1551360, 1293830]
CAPABILITIES = Path(__file__).with_name("capabilities.json")


def steam_root():
    if os.name == "nt":
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                return Path(winreg.QueryValueEx(key, "SteamPath")[0])
        except OSError:
            pass
    return Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) / "Steam"


def cached_cover(root, key, hero=False):
    folder = root / "appcache/librarycache" / str(key)
    try:
        if folder.is_dir():
            names = (
                ("library_hero.jpg", "library_hero_schinese.jpg", "library_hero_english.jpg")
                if hero
                else (
                    "library_header_schinese.jpg",
                    "library_header.jpg",
                    "library_header_english.jpg",
                    "header_schinese.jpg",
                    "header.jpg",
                    "header_english.jpg",
                )
            )
            for name in names:
                for path in (folder / name, *folder.glob("*/" + name)):
                    if not path.is_file():
                        continue
                    if (
                        path.resolve().is_relative_to(folder.resolve())
                        and path.stat().st_size < 3_000_000
                    ):
                        return path
        if hero:
            return None
        legacy = folder.with_name(f"{key}_header.jpg")
        if legacy.is_file():
            return legacy
    except OSError:
        pass
    return None


def normalize(text):
    return re.sub(r"[\W_]+", "", str(text).replace("™", "").replace("®", "").casefold())


def known_key(row, cap):
    if row["store"] == "steam" and str(row["id"]).isdigit():
        return int(row["id"])
    title = normalize(row["name"])
    matches = [
        k
        for k, item in cap.items()
        if title
        and any(normalize(s) == title for s in (item.get("title", ""), *item.get("aliases", [])))
    ]
    if len(matches) == 1:
        return matches[0]
    filenames = {Path(x).name.casefold() for x in row.get("executables", ())}
    if filenames.intersection({"acs.exe", "acs_x86.exe"}) or title == "assettocorsa":
        return 244210
    if (
        filenames.intersection({"acc-win64-shipping.exe", "acc.exe"})
        or title == "assettocorsacompetizione"
    ):
        return 805550
    if "risk of rain 2.exe" in filenames:
        return 632360
    if "cs2.exe" in filenames:
        return 730
    if "cyberpunk2077.exe" in filenames:
        return 1091500
    if "rdr2.exe" in filenames:
        return 1174180
    if "hollow_knight.exe" in filenames:
        return 367520
    # Never infer native support from ambiguous shared engine binaries.
    filenames -= set(
        ("game.exe", "launcher.exe", "start.exe", "win64-shipping.exe", "client.exe", "main.exe")
    )
    matched = [
        k for k, item in cap.items() if any(str(x).casefold() in filenames for x in item.get("exe", ()))
    ]
    return matched[0] if len(matched) == 1 else None


def load_capabilities():
    try:
        data = json.loads(CAPABILITIES.read_text("utf-8-sig"))
        return {int(k): v for k, v in data.items() if isinstance(v, dict)}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def has_adapter(key, path):
    for kind, spec in SPECS.items():
        if key == spec[0]:
            return installed(kind, path)
    return key in FORZA or key in F1 or key in ASSETTO


class Library:
    def __init__(self, runtime, root=None, scanner=None, capabilities=None):
        self.root = root or steam_root()
        self.runtime = Path(runtime)
        self.scanner = scanner
        self.local = LocalGames(self.runtime)
        self.capabilities = load_capabilities() if capabilities is None else capabilities
        self.revision = 0
        self.refresh()

    def refresh(self):
        if self.scanner is None:
            from .discovery import discover

            rows = discover()
        else:
            rows = self.scanner()
        rows = sorted(rows, key=lambda r: r["store"] != "steam")
        try:
            config = json.loads((self.runtime / "games.json").read_text("utf-8-sig"))
            for name, key, exe in (
                ("cyberpunk2077", 1091500, "bin/x64/Cyberpunk2077.exe"),
                ("rdr2", 1174180, "RDR2.exe"),
            ):
                if isinstance(config, dict) and name in config:
                    path = Path(config[name])
                    if (
                        path.is_absolute()
                        and not str(path).startswith(("\\\\", "//"))
                        and (path / exe).is_file()
                    ):
                        if not any(path == row["path"] for row in rows):
                            rows.append(
                                dict(
                                    name=SPECIAL[key][0],
                                    store="local",
                                    id=str(key),
                                    path=path,
                                    executables=[exe],
                                )
                            )
        except (OSError, ValueError, TypeError):
            pass
        rows.extend(self.local.rows())
        paths, covers, items, processes, heroes = {}, {}, {}, {}, {}
        for row in rows:
            path = Path(row["path"])
            custom = row.get("custom", False)
            if custom:
                if any(
                    path.is_relative_to(folder)
                    for i, folder in paths.items()
                    if not items[i].get("custom")
                ):
                    continue
            elif path in paths.values():
                continue
            linked = known_key(row, self.capabilities)
            key = int(row["id"]) if custom else linked
            if not key or key in paths:
                identity = row["store"] + "/" + str(row["id"])
                key = 5_000_000_000 + zlib.crc32(identity.encode())
            info = self.capabilities.get(linked, {})
            support = info.get("route")
            is_native = support == "native" and bool(info.get("features")) and bool(info.get("sources"))
            title, adapter = SPECIAL.get(linked, (info.get("title") or row["name"], None))
            if support == "forza":
                adapter = "forza"
            route = "forza" if adapter in RACING else "native" if is_native else adapter or "generic"
            install = path
            if (
                custom
                and linked == 1091500
                and path.name.lower() == "x64"
                and path.parent.name.lower() == "bin"
            ):
                install = path.parent.parent
            if (
                custom
                and linked == 730
                and path.parts[-3:]
                and tuple(p.casefold() for p in path.parts[-3:]) == ("game", "bin", "win64")
            ):
                install = path.parents[2]
            paths[key] = install
            cover = cached_cover(self.root, linked) if linked else None
            if cover:
                covers[key] = cover
            hero = cached_cover(self.root, linked, True) if linked else None
            if hero:
                heroes[key] = hero
            running_files = {
                Path(x).name.casefold() for x in (*row.get("executables", ()), *info.get("exe", []))
            }
            if custom:
                title = row["name"]
                running_files = {row["executables"][0].casefold()}
            elif linked == 646570:
                # ModTheSpire uses the bundled JRE. RunningGames also checks the path.
                running_files.update(("java.exe", "javaw.exe"))
            processes[key] = (str(path), running_files)
            items[key] = dict(
                id=key,
                steam_id=linked,
                title=title,
                original=row["name"],
                store=row["store"],
                route=route,
                adapter=adapter,
                adapter_ready=has_adapter(linked, install),
                tuning=describe(linked),
                custom=custom,
                native_supported=is_native,
                features=info.get("features", []),
                sources=info.get("sources", []),
                note=info.get("note", ""),
                bluetooth=info.get("bluetooth"),
                cover=f"/api/library/{key}/cover" if cover else None,
                hero=f"/api/library/{key}/hero" if hero else None,
            )
        changed = (
            not self.revision
            or self.items != items
            or self.paths != paths
            or self.processes != processes
            or self.covers != covers
            or self.heroes != heroes
        )
        self.covers = covers
        self.heroes = heroes
        self.paths = paths
        self.processes = processes
        self.items = items
        if changed:
            self.revision += 1

    def adapter_path(self, adapter, current=None):
        if current in self.items and self.items[current]["adapter"] == adapter:
            return self.paths[current]
        return next((self.paths[k] for k, row in self.items.items() if row["adapter"] == adapter), None)

    def entries(self):
        def order(x):
            k = x["id"]
            return (
                PRIORITY.index(k) if k in PRIORITY else len(PRIORITY),
                {"forza": 0, "native": 1, "cyberpunk": 2, "rdr2": 3, "hollowknight": 3}.get(
                    x["route"], 4
                ),
                x["title"],
            )

        return sorted(self.items.values(), key=order)
