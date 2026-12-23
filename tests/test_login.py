"""All startup tests write inside pytest's disposable directory only."""

import sys
from pathlib import Path

import pytest

from dsany.login import LoginShortcut


def fixture(tmp_path):
    return LoginShortcut(Path(sys.executable), tmp_path / "startup", tmp_path / "local")


@pytest.mark.skipif(sys.platform != "win32", reason="IShellLinkW")
def test_explicit_shortcut_creation_and_uninstall(tmp_path):
    start = fixture(tmp_path)
    assert not start.status()["enabled"]
    assert not start.link.exists()
    start.set(True)
    assert start.status()["enabled"]
    payload = start.link.read_bytes()
    assert "--no-browser".encode("utf-16-le") in payload
    assert "--authorize".encode("utf-16-le") not in payload
    assert not (int.from_bytes(payload[20:24], "little") & 0x2000)  # no RunAsUser
    start.set(True)
    assert start.link.read_bytes() == payload
    start.set(False)
    assert not start.status()["enabled"]
    assert not start.link.exists() and not start.receipt.exists()


def test_unrecognized_entry_is_not_overwritten_or_removed(tmp_path):
    start = fixture(tmp_path)
    start.link.parent.mkdir()
    start.link.write_bytes(b"other")
    assert not start.status()["available"]
    for enabled in (False, True):
        with pytest.raises(ValueError):
            start.set(enabled)
    assert start.link.read_bytes() == b"other"


@pytest.mark.parametrize("activate_new", [True, False])
def test_move_of_portable_folder_can_retarget_or_remove_an_owned_link(
    tmp_path, monkeypatch, activate_new
):
    from dsany import login

    monkeypatch.setattr(
        login, "_write_shortcut", lambda path, target: path.write_bytes(str(target).encode())
    )
    old = fixture(tmp_path)
    old.set(True)
    fresh = LoginShortcut(tmp_path / "v2" / "DS4AnyGame.exe", old.link.parent, tmp_path / "local")
    assert fresh.status()["moved"] and fresh.status()["enabled"]
    fresh.set(activate_new)
    assert not fresh.status()["moved"] and fresh.status()["enabled"] == activate_new
    if activate_new:
        assert fresh.link.read_bytes() == str(fresh.executable).encode()
    else:
        assert not fresh.link.exists() and not fresh.receipt.exists()


@pytest.mark.parametrize("existing", [True, False])
def test_receipt_failure_never_leaves_an_untracked_login_item(tmp_path, monkeypatch, existing):
    from dsany import login

    monkeypatch.setattr(
        login, "_write_shortcut", lambda path, target: path.write_bytes(str(target).encode())
    )
    old = fixture(tmp_path)
    if existing:
        old.set(True)
    fresh = LoginShortcut(tmp_path / "v2" / "DS4AnyGame.exe", old.link.parent, tmp_path / "local")
    replace = Path.replace

    def fail_meta(path, dest):
        if dest == fresh.receipt:
            raise PermissionError("test")
        return replace(path, dest)

    monkeypatch.setattr(Path, "replace", fail_meta)
    with pytest.raises(ValueError, match="无法更改"):
        fresh.set(True)
    assert old.status()["enabled"] == existing
    assert fresh.link.exists() == fresh.receipt.exists() == existing
    if existing:
        assert fresh.status()["moved"]
    assert len(list(fresh.link.parent.iterdir())) == int(existing)
