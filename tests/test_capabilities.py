"""Offline checks for the Windows game catalogue. No Steam or device access."""

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

CATALOGUE = Path(__file__).resolve().parents[1] / "dsany" / "capabilities.json"
FIELDS = {"title", "route", "exe", "aliases", "features", "sources", "note", "bluetooth"}
FORZA = {"1293830", "1551360", "2483190", "2440510"}


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        assert key not in result, f"duplicate JSON key {key!r}"
        result[key] = value
    return result


def catalogue():
    data = json.loads(CATALOGUE.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
    assert isinstance(data, dict) and data
    return data


def test_capability_schema():
    for appid, row in catalogue().items():
        assert re.fullmatch(r"[1-9][0-9]*", appid) and int(appid) <= 0xFFFFFFFF, appid
        assert isinstance(row, dict) and set(row) == FIELDS, appid
        for key in ("title", "note"):
            value = row[key]
            assert isinstance(value, str) and value.strip() == value and value, (appid, key)
        for key in ("exe", "aliases", "features", "sources"):
            values = row[key]
            assert isinstance(values, list), (appid, key)
            assert all(isinstance(v, str) and v and v == v.strip() for v in values), (appid, key)
            assert len(set(v.casefold() for v in values)) == len(values), (appid, key)
        assert row["aliases"] and any(re.search("[A-Za-z]", v) for v in row["aliases"]), appid
        assert row["bluetooth"] is None or type(row["bluetooth"]) is bool, appid
        assert row["route"] in {"native", "generic", "forza"}, appid
        assert set(row["features"]) <= {"triggers", "haptics"}, appid
        assert bool(row["features"]) == (row["route"] == "native"), appid
        if row["route"] != "native":
            assert row["bluetooth"] is None, appid
        if row["bluetooth"] is True:
            assert "triggers" in row["features"] and "蓝牙" in row["note"], appid


def test_sources_are_direct_https_links():
    for appid, row in catalogue().items():
        assert row["sources"], appid
        for link in row["sources"]:
            parsed = urlsplit(link)
            assert parsed.scheme == "https" and parsed.hostname and parsed.path.strip("/"), link
            assert not parsed.username and not parsed.password and not re.search(r"\s", link), link
            if parsed.hostname == "www.pcgamingwiki.com":
                assert parsed.path.startswith("/wiki/") and "/List_of_games" not in parsed.path, link
            if parsed.hostname == "store.steampowered.com" and parsed.path.startswith("/app/"):
                assert parsed.path.split("/")[2] == appid, link
            if parsed.hostname == "steamcommunity.com":
                assert re.fullmatch(rf"/games/{appid}/announcements/detail/[0-9]+/?", parsed.path), link
            if parsed.hostname == "store.steampowered.com" and parsed.path.startswith("/news/app/"):
                assert parsed.path.split("/")[3] == appid, link


def test_match_names_and_executables():
    names = {}
    for appid, row in catalogue().items():
        for label in [row["title"], *row["aliases"]]:
            # Mirror Library's exact title matching without importing the runtime.
            key = re.sub(r"[\W_]+", "", label.replace("™", "").replace("®", "").casefold())
            assert key and names.setdefault(key, appid) == appid, (label, appid, names.get(key))
        for name in row["exe"]:
            assert re.fullmatch(r'[^<>:"/\\|?*\x00-\x1f]+\.exe', name, re.IGNORECASE), name
            assert name.casefold() not in {
                "launcher.exe",
                "game.exe",
                "start_protected_game.exe",
                "javaw.exe",
                "bootstrapper.exe",
                "steam.exe",
                "redprelauncher.exe",
            }, (appid, name)


def test_priority_games_and_routes():
    games = catalogue()
    assert {i for i, row in games.items() if row["route"] == "forza"} == FORZA
    for appid in (
        "1091500",
        "1659420",
        "1817070",
        "1850570",
        "1888930",
        "292030",
        "3489700",
        "4115450",
    ):
        assert games[appid]["route"] == "native", appid
        assert set(games[appid]["features"]) == {"triggers", "haptics"}, appid
    for appid in (
        "1174180",
        "1225570",
        "1237970",
        "1245620",
        "1426210",
        "1687950",
        "2001120",
        "2050650",
        "2358720",
        "246420",
        "2567870",
        "2868840",
        "367520",
        "632360",
        "646570",
        "814380",
    ):
        assert games[appid]["route"] == "generic", appid
    assert games["1091500"]["bluetooth"] is False
    assert games["1659420"]["bluetooth"] is False
    for appid in ("1817070", "1850570", "1888930", "3489700"):
        assert games[appid]["bluetooth"] is True
    assert not {"228980", "431960"} & games.keys()


def test_distinct_editions_and_partial_support():
    games = catalogue()
    for original, upgraded in (
        ("1190460", "1850570"),
        ("1151640", "2561580"),
        ("1593500", "2322010"),
        ("271590", "3240220"),
    ):
        assert games[original]["route"] == "generic"
        assert games[upgraded]["route"] == "native"
    assert games["3240220"]["features"] == ["triggers"]
    assert games["2428810"]["features"] == ["haptics"]
    assert games["2022670"]["features"] == games["2397500"]["features"] == []
