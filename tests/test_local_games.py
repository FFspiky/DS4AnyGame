from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from dsany import server
from dsany.library import Library
from dsany.running import choose


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr("dsany.local_games._fixed_drives", lambda: (Path(tmp_path.anchor),))
    return Library(
        tmp_path,
        root=tmp_path,
        scanner=lambda: [],
        capabilities={
            957: {
                "title": "Demo Racer",
                "exe": ["Racer.exe"],
                "route": "native",
                "features": ["haptics"],
                "sources": ["https://example.org/"],
            },
        },
    )


def test_manual_library_uses_exact_executable_and_disambiguates_shared_folder(isolated, tmp_path):
    racer = tmp_path / "Racer.exe"
    other = tmp_path / "Other.exe"
    racer.touch()
    other.touch()
    key = isolated.local.add(f'"{racer}"', "赛车游戏", isolated)
    second = isolated.local.add(str(other), "", isolated)
    isolated.refresh()
    assert isolated.items[key]["route"] == "native"
    assert isolated.items[key]["title"] == "赛车游戏"
    assert isolated.items[second]["route"] == "generic"
    assert isolated.items[second]["title"] == "Other"
    assert choose(isolated.items, isolated.processes, [(str(other), True)], None) == second
    assert (
        choose(isolated.items, isolated.processes, [(str(tmp_path / "sub/Racer.exe"), True)], None)
        is None
    )
    assert (
        choose(isolated.items, isolated.processes, [(str(tmp_path / "Browser.exe"), True)], None)
        is None
    )
    with pytest.raises(ValueError):
        isolated.local.add(str(racer), "", isolated)
    isolated.local.remove(key)
    isolated.refresh()
    assert key not in isolated.items and second in isolated.items and racer.exists()
    other.unlink()
    isolated.refresh()
    assert not isolated.items


@pytest.mark.parametrize(
    "value",
    (
        "",
        r"\\network\folder\game.exe",
        r"C:\Windows\System32\calc.exe",
        "../Game.exe",
        "program.bat",
        "game.exe --launch",
        "game.exe:stream",
    ),
)
def test_only_plain_local_program_files(isolated, value):
    with pytest.raises(ValueError):
        isolated.local.add(value, "", isolated)


def test_api_add_and_remove_never_returns_absolute_path_or_executes_files(
    tmp_path, monkeypatch, isolated
):
    monkeypatch.setattr(server, "Library", lambda *_: isolated)
    app = server.create_app(Path(__file__).resolve().parents[1], tmp_path, hardware=False)
    exe = tmp_path / "My local game.exe"
    exe.write_text("fixture, never executed")
    headers = {"X-DSAny-Token": app.state.token}
    with TestClient(app) as c:
        assert c.post("/api/library/add", json={"path": str(exe)}).status_code == 403
        resp = c.post(
            "/api/library/add", headers=headers, json={"path": str(exe), "title": "Adventure"}
        )
        assert resp.status_code == 200
        assert tmp_path.name not in resp.text
        key = resp.json()["selected"]
        assert resp.json()["games"][0]["custom"]
        assert (
            c.post("/api/routing", headers=headers, json={"key": key, "style": "melee"}).status_code
            == 200
        )
        assert c.get("/api/library").json()["games"][0]["style"] == "melee"
        app.state.router.current = key
        assert c.post("/api/library/remove", headers=headers, json={"key": key}).status_code == 409
        app.state.router.current = None
        removed = c.post("/api/library/remove", headers=headers, json={"key": key})
        assert removed.status_code == 200 and not removed.json()["games"]
        assert exe.read_text() == "fixture, never executed"
