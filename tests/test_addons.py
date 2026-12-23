import hashlib
import zipfile
from pathlib import Path

import pytest

from dsany import addons


@pytest.fixture
def manager(tmp_path, monkeypatch):
    monkeypatch.setattr(addons, "running", lambda path, appid: False)
    monkeypatch.setattr(addons, "_fixed_drives", lambda: (Path(tmp_path.anchor),))
    app = tmp_path / "app"
    runtime = tmp_path / "runtime"
    game = tmp_path / "game"
    game.mkdir()
    for _, exe, directory, _, names, _ in addons.SPECS.values():
        path = game / exe
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        source = app / "adapters" / directory
        source.mkdir(parents=True)
        for name in names:
            (source / name).parent.mkdir(exist_ok=True, parents=True)
            (source / name).write_bytes(b"unit test plugin")
    return addons.Addons(app, runtime), game


def dependency_file(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"unit test dependency")


def story(manager, monkeypatch):
    mod, game = manager
    mod.archive.parent.mkdir(parents=True)
    data = {"dinput8.dll": b"loader", "ScriptHookRDR2.dll": b"story"}
    with zipfile.ZipFile(mod.archive, "w") as z:
        for name, body in data.items():
            z.writestr("bin/" + name, body)
        z.writestr("bin/NativeTrainer.asi", b"never copy")
        z.writestr("../unexpected", b"never copy")
    monkeypatch.setattr(addons, "STORY_SHA", addons.digest(mod.archive))
    monkeypatch.setattr(
        addons, "STORY_FILES", {n: hashlib.sha256(v).hexdigest() for n, v in data.items()}
    )


def test_preserve_cet_and_telemetry(manager):
    mod, game = manager
    cet = game / "bin/x64/plugins/cyber_engine_tweaks.asi"
    dependency_file(cet)
    mod.apply("cyberpunk", game, "install")
    assert addons.installed("cyberpunk", game)
    folder = game / addons.MOD_RELATIVE
    (folder / "telemetry.json").write_text("untouched")
    mod.apply("cyberpunk", game, "remove")
    assert not addons.installed("cyberpunk", game)
    assert (folder / "telemetry.json").read_text() == "untouched" and cet.exists()
    assert len(list(mod.runtime.rglob("*.lua"))) == 2


@pytest.mark.parametrize("kind", list(addons.SPECS))
def test_missing_precondition_and_running_game_are_read_only(manager, kind, monkeypatch):
    mod, game = manager
    before = list(game.rglob("*"))
    with pytest.raises(ValueError, match="前置组件"):
        mod.apply(kind, game, "install", offline=True)
    monkeypatch.setattr(addons, "running", lambda p, i: True)
    with pytest.raises(ValueError, match="退出游戏"):
        mod.apply(kind, game, "install", offline=True)
    assert list(game.rglob("*")) == before


@pytest.mark.parametrize("kind", ["sts1", "sts2", "re4"])
def test_local_offline_adapters_install_remove_and_protect_game_files(manager, monkeypatch, kind):
    mod, game = manager
    if kind == "sts1":
        dependency_file(game / "ModTheSpire.jar")
        dependency_file(game / "desktop-1.0.jar")
        dependency_file(game / "mods/BaseMod.jar")
    elif kind == "sts2":
        dependency_file(game / addons.STS2_GAME)
        assert not addons.prerequisites(kind, game)
        monkeypatch.setattr(addons, "STS2_SHA", addons.digest(game / addons.STS2_GAME))
    else:
        dependency_file(game / "dinput8.dll")
        dependency_file(game / "reframework/autorun/other.lua")
    before = {path: path.read_bytes() for path in game.rglob("*") if path.is_file()}
    assert addons.prerequisites(kind, game)
    if kind != "sts1":
        with pytest.raises(ValueError, match="单人离线"):
            mod.apply(kind, game, "install")
    mod.apply(kind, game, "install", offline=True)
    assert addons.installed(kind, game) and mod.describe(kind, game)["installed"]
    mod.apply(kind, game, "remove")
    assert not addons.installed(kind, game)
    assert before == {p: p.read_bytes() for p in game.rglob("*") if p.is_file()}


def test_sts1_workshop_files_only_and_bundled_jre_guard(manager, monkeypatch):
    mod, base = manager
    game = base / "steamapps/common/SlayTheSpire"
    shop = base / "steamapps/workshop/content/646570"
    dependency_file(shop / "1605060445/ModTheSpire.jar")
    dependency_file(game / "SlayTheSpire.exe")
    dependency_file(game / "desktop-1.0.jar")
    assert not addons.prerequisites("sts1", game)
    dependency_file(shop / "1605833019/BaseMod.jar")
    assert addons.prerequisites("sts1", game)
    monkeypatch.setattr(addons, "running", lambda path, appid: path.name == "javaw.exe")
    with pytest.raises(ValueError, match="ModTheSpire"):
        mod.apply("sts1", game, "install")
    assert not (game / "mods").exists()


def test_exact_hollowknight_api_and_changed_mod(manager, monkeypatch):
    mod, game = manager
    api = game / addons.HK_MANAGED / "Assembly-CSharp.dll"
    dependency_file(api)
    with pytest.raises(ValueError):
        mod.apply("hollowknight", game, "install")
    monkeypatch.setattr(addons, "HK_API_SHA", addons.digest(api))
    mod.apply("hollowknight", game, "install")
    assert mod.describe("hollowknight", game)["installed"]
    target = game / addons.HK_MOD / "DS4AnyGame.HollowKnight.dll"
    target.write_bytes(b"user change")
    for action in ("install", "remove"):
        with pytest.raises(ValueError, match="不同版本"):
            mod.apply("hollowknight", game, action)
    assert target.read_bytes() == b"user change"


def test_story_requires_explicit_confirmation_and_does_not_copy_training_tools(manager, monkeypatch):
    mod, game = manager
    story(manager, monkeypatch)
    assert mod.describe("rdr2", game)["story_cached"]
    with pytest.raises(ValueError, match="离线"):
        mod.apply("rdr2", game, "install", include_runtime=True)
    mod.apply("rdr2", game, "install", offline=True, include_runtime=True)
    assert addons.installed("rdr2", game) and mod.describe("rdr2", game)["story_owned"]
    assert not (game / "NativeTrainer.asi").exists() and not (game.parent / "unexpected").exists()
    extra = game / "third_party.asi"
    extra.touch()
    with pytest.raises(ValueError, match="其他 ASI"):
        mod.apply("rdr2", game, "remove", include_runtime=True)
    assert (game / "dinput8.dll").is_file()
    extra.unlink()
    mod.apply("rdr2", game, "remove", include_runtime=True)
    assert not any(game.glob("*.dll")) and not any(game.glob("*.asi"))
    assert len(list(mod.runtime.rglob("*.dll"))) == 2 and (game / "RDR2.exe").exists()


def test_failed_story_install_rolls_back_created_files(manager, monkeypatch):
    mod, game = manager
    story(manager, monkeypatch)
    place = addons.place

    def fail_on_plugin(path, data):
        if path.suffix == ".asi":
            raise PermissionError("blocked")
        place(path, data)

    monkeypatch.setattr(addons, "place", fail_on_plugin)
    with pytest.raises(PermissionError):
        mod.apply("rdr2", game, "install", offline=True, include_runtime=True)
    assert not any(game.glob("*.dll")) and not any(game.glob("*.asi"))


def test_preexisting_dependencies_never_belong_to_installer(manager):
    mod, game = manager
    for name in addons.STORY_FILES:
        dependency_file(game / name)
    mod.apply("rdr2", game, "install", offline=True)
    assert not mod.describe("rdr2", game)["story_owned"]
    with pytest.raises(ValueError):
        mod.apply("rdr2", game, "remove", include_runtime=True)
    mod.apply("rdr2", game, "remove")
    assert (game / "dinput8.dll").read_bytes() == b"unit test dependency"


def test_invalid_archive_or_unknown_program_never_loads(manager):
    mod, game = manager
    mod.archive.parent.mkdir(parents=True)
    mod.archive.write_bytes(b"not the upstream file")
    assert not mod.describe("rdr2", game)["story_cached"]
    with pytest.raises(ValueError):
        mod.apply("rdr2", game, "install", offline=True, include_runtime=True)
    assert not any(game.glob("*.dll"))
    with pytest.raises(ValueError):
        mod.apply("other", game, "install")


def test_ror2_solo_only_known_game_and_existing_loader_required(manager, monkeypatch):
    mod, game = manager
    target = game / addons.ROR2_MOD / "DS4AnyGame.RoR2.dll"
    dependency_file(game / addons.ROR2_GAME)
    dependency_file(game / addons.ROR2_CORE)
    with pytest.raises(ValueError, match="前置组件"):
        mod.apply("ror2", game, "install", offline=True)
    assert not target.exists()
    monkeypatch.setattr(addons, "ROR2_GAME_SHA", addons.digest(game / addons.ROR2_GAME))
    with pytest.raises(ValueError, match="单人离线"):
        mod.apply("ror2", game, "install")
    mod.apply("ror2", game, "install", offline=True)
    assert target.is_file() and addons.installed("ror2", game)
    (game / addons.ROR2_GAME).write_bytes(b"new game version")
    assert not addons.installed("ror2", game)
    mod.apply("ror2", game, "remove")
    assert not target.exists() and (game / addons.ROR2_CORE).is_file()
    assert (game / addons.ROR2_GAME).read_bytes() == b"new game version"


@pytest.mark.parametrize("kind", ["wukong", "titanfall2"])
def test_optional_game_scripts_require_environment_and_never_change_it(manager, kind):
    mod, root = manager
    for file in addons.SINGLE_PLAYER[kind]:
        dependency_file(root / file)
    control = root / (
        "b1/Binaries/Win64/ue4ss/Mods/mods.txt" if kind == "wukong" else "R2Northstar/enabledmods.json"
    )
    control.write_text("example")
    original = {f: f.read_bytes() for f in root.rglob("*") if f.is_file()}
    assert addons.prerequisites(kind, root)
    with pytest.raises(ValueError, match="离线"):
        mod.apply(kind, root, "install")
    with pytest.raises(ValueError, match="前置"):
        mod.apply(kind, root, "install", offline=True, include_runtime=True)
    assert not mod.describe(kind, root)["installed"]
    mod.apply(kind, root, "install", offline=True)
    assert mod.describe(kind, root)["installed"]
    _, _, _, dest, names, _ = addons.SPECS[kind]
    written = [root / dest / name for name in names]
    assert all(file.read_bytes() == b"unit test plugin" for file in written)
    user = root / dest / "local-note.txt"
    user.write_text("keep")
    mod.apply(kind, root, "remove")
    assert user.read_text() == "keep" and not any(f.exists() for f in written)
    assert all(p.read_bytes() == b for p, b in original.items())


@pytest.mark.parametrize("kind", ["wukong", "titanfall2"])
def test_optional_script_conflict_prevents_partial_install(manager, kind):
    mod, root = manager
    for file in addons.SINGLE_PLAYER[kind]:
        dependency_file(root / file)
    _, _, _, dest, names, _ = addons.SPECS[kind]
    last = root / dest / names[-1]
    last.parent.mkdir(parents=True, exist_ok=True)
    last.write_text("owned elsewhere")
    with pytest.raises(ValueError, match="不同版本"):
        mod.apply(kind, root, "install", offline=True)
    assert not (root / dest / names[0]).exists()
    assert last.read_text() == "owned elsewhere"


def legacy_install(manager, kind, monkeypatch):
    _, root = manager
    for file in addons.SINGLE_PLAYER[kind]:
        dependency_file(root / file)
    _, _, _, dest, names, _ = addons.SPECS[kind]
    old = {}
    for name in names:
        target = root / dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        old[target] = ("earlier version of " + name).encode()
        target.write_bytes(old[target])
    monkeypatch.setitem(addons.PREVIOUS_SCRIPTS, kind, tuple(addons.digest(p) for p in old))
    return old


@pytest.mark.parametrize("kind", ["wukong", "titanfall2"])
@pytest.mark.parametrize("action", ["update", "remove"])
def test_only_complete_verified_script_sets_can_be_updated_or_removed(
    manager, monkeypatch, kind, action
):
    mod, root = manager
    old = legacy_install(manager, kind, monkeypatch)
    snapshot = mod.describe(kind, root)
    assert snapshot["installed"] and snapshot["legacy"] and not snapshot["conflict"]
    with pytest.raises(ValueError, match="更新操作"):
        mod.apply(kind, root, "install", offline=True)
    with pytest.raises(ValueError, match="离线"):
        mod.apply(kind, root, "update")
    mod.apply(kind, root, action, offline=True)
    (directory,) = (mod.runtime / "backups").iterdir()
    for p, expected in old.items():
        assert (directory / p.relative_to(root)).read_bytes() == expected
        if action == "update":
            assert p.read_bytes() == b"unit test plugin"
        else:
            assert not p.exists()
    assert mod.describe(kind, root)["installed"] == (action == "update")
    assert not mod.describe(kind, root)["legacy"]
    with pytest.raises(ValueError):
        mod.apply(kind, root, "update", offline=True)


@pytest.mark.parametrize("kind", ["wukong", "titanfall2"])
def test_script_upgrade_rollback_and_foreign_mod_protection(manager, monkeypatch, kind):
    mod, root = manager
    old = legacy_install(manager, kind, monkeypatch)
    first, last = old
    place = addons.place

    def fail(target, data):
        if target == last and data == b"unit test plugin":
            raise OSError("install failed")
        place(target, data)

    monkeypatch.setattr(addons, "place", fail)
    with pytest.raises(OSError):
        mod.apply(kind, root, "update", offline=True)
    assert all(p.read_bytes() == expected for p, expected in old.items())
    first.write_bytes(b"user edit")
    status = mod.describe(kind, root)
    assert not status["legacy"] and status["conflict"]
    for action in ("update", "remove"):
        with pytest.raises(ValueError):
            mod.apply(kind, root, action, offline=True)
    assert first.read_bytes() == b"user edit" and last.read_bytes() == old[last]
    with pytest.raises(ValueError, match="无效"):
        mod.apply("rdr2", root, "update", offline=True)
