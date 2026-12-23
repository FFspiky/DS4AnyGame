"""Counter-Strike 2 Game State Integration, using only local-player deltas."""

import json
import re
import secrets
from dataclasses import dataclass
from pathlib import Path

from .events import SemanticEffects, decode_event

APPID = 730
GAME = "cs2"
URL_PATH = "/integration/cs2"
EXE = "game/bin/win64/cs2.exe"
DESTINATION = Path("game/csgo/cfg")
FILENAME = "gamestate_integration_ds4anygame.cfg"
LIMIT = 32 * 1024
# Only the local player's provider, identity, health and inventory are needed.
# Steam IDs are compared in the frame parser and never stored or returned.
_CONFIG = b""""DS4AnyGame"
{
    "uri"       "http://127.0.0.1:26760/integration/cs2"
    "timeout"   "1.0"
    "buffer"    "0.0"
    "throttle"  "0.025"
    "heartbeat" "0.4"
    "auth"
    {
        "token" "__TOKEN__"
    }
    "data"
    {
        "provider"       "1"
        "player_id"      "1"
        "player_state"   "1"
        "player_weapons" "1"
    }
}
"""
_KINDS = {
    "pistol": ("pistol", 0.49, 90),
    "submachinegun": ("smg", 0.33, 69),
    "smg": ("smg", 0.33, 69),
    "rifle": ("rifle", 0.55, 88),
    "machinegun": ("rifle", 0.61, 94),
    "shotgun": ("shotgun", 0.93, 150),
    "sniperrifle": ("sniper", 0.87, 142),
}


def configuration(token=None):
    if token is None:
        token = secrets.token_hex(24)
    if not re.fullmatch("[a-f0-9]{48}", token):
        raise ValueError("invalid integration key")
    return _CONFIG.replace(b"__TOKEN__", token.encode("ascii"))


def key_from_file(path):
    try:
        if not path.is_file() or path.is_symlink() or path.stat().st_size > 2048:
            return None
        data = path.read_bytes()
        match = re.search(rb'"token" "([0-9a-f]{48})"', data)
        if match:
            token = match[1].decode("ascii")
            if secrets.compare_digest(data, configuration(token)):
                return token
    except OSError:
        pass
    return None


def _object(pairs):
    row = dict(pairs)
    if len(row) != len(pairs):
        raise ValueError("ambiguous frame")
    return row


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _count(n, limit):
    return n if type(n) is int and 0 <= n <= limit else None


@dataclass(frozen=True, slots=True)
class Frame:
    stamp: int
    health: int = 0
    name: str = ""
    kind: str = ""
    clip: int | None = None
    loading: bool = False


def parse(data, token):
    if not token or not data or len(data) > LIMIT:
        raise ValueError("no active integration")
    try:
        payload = _mapping(json.loads(data.decode("utf-8"), object_pairs_hook=_object))
    except (RecursionError, UnicodeError, ValueError):
        raise ValueError("invalid integration data") from None
    auth = _mapping(payload.get("auth")).get("token")
    if not isinstance(auth, str) or not auth.isascii() or not secrets.compare_digest(auth, token):
        raise ValueError("untrusted integration")
    provider = _mapping(payload.get("provider"))
    stamp = _count(provider.get("timestamp"), 2**40)
    if type(provider.get("appid")) is not int or provider["appid"] != APPID or not stamp:
        raise ValueError("invalid provider")
    player = _mapping(payload.get("player"))
    health = _count(_mapping(player.get("state")).get("health"), 1000)
    identity = provider.get("steamid")
    if (
        not isinstance(identity, str)
        or not re.fullmatch("[1-9][0-9]{15,19}", identity)
        or identity != player.get("steamid")
        or not health
        or player.get("activity") != "playing"
    ):
        return Frame(stamp)
    weapons = _mapping(player.get("weapons"))
    active = [
        w
        for k, w in weapons.items()
        if re.fullmatch("weapon_[0-9]+", k)
        and isinstance(w, dict)
        and w.get("state") in ("active", "reloading")
    ]
    if len(active) != 1:
        return Frame(stamp, health)
    weapon = active[0]
    name, label = weapon.get("name"), weapon.get("type")
    if (
        not isinstance(name, str)
        or not re.fullmatch("weapon_[a-z0-9_]{1,48}", name)
        or not isinstance(label, str)
    ):
        return Frame(stamp, health)
    kind = label.lower().replace(" ", "")
    clip = _count(weapon.get("ammo_clip"), 500)
    cap = _count(weapon.get("ammo_clip_max"), 500)
    if kind not in _KINDS or clip is None or (cap is not None and clip > cap):
        return Frame(stamp, health)
    return Frame(stamp, health, name, kind, clip, weapon["state"] == "reloading")


def _event(kind, **kw):
    return decode_event(json.dumps(dict(game=GAME, event=kind, **kw)).encode())


class GameState:
    def __init__(self):
        self.frame = None
        self.last = None
        self.received = 0
        self.shots = 0

    def feed(self, frame, effects: SemanticEffects, now):
        before = self.frame
        if self.last is not None and now - self.last >= effects.TTL:
            before = None
        if before and frame.stamp < before.stamp:
            return False
        self.frame, self.last = frame, now
        self.received += 1
        same_weapon = bool(
            before and frame.name and before.name == frame.name and before.kind == frame.kind
        )
        if not frame.health or not same_weapon:
            effects.accept(_event("reset"), now)
        if not frame.health:
            return True
        category, force, duration = _KINDS.get(frame.kind, ("unarmed", 0.0, 0))
        usable = frame.clip and not frame.loading
        effects.accept(_event("state", weapon=category if usable else "unarmed"), now)
        if before and before.health > frame.health:
            loss = before.health - frame.health
            effects.accept(
                _event("damage", intensity=min(0.95, 0.19 + loss / 85), duration_ms=155), now
            )
        if not same_weapon:
            return True
        # Compare adjacent full frames. Never replay the "previously" object or
        # infer shots from the trigger, a reload, a new weapon or a stale frame.
        if frame.loading and not before.loading:
            effects.accept(_event("reload", weapon=category, intensity=0.34, duration_ms=165), now)
        elif not frame.loading and not before.loading and frame.clip < before.clip:
            count = before.clip - frame.clip
            self.shots += count
            effects.accept(
                _event(
                    "fire",
                    weapon=category,
                    intensity=min(1, force + 0.055 * (count - 1)),
                    duration_ms=min(195, duration + 16 * (count - 1)),
                ),
                now,
            )
        return True

    def status(self, now):
        fresh = self.last is not None and now - self.last < SemanticEffects.TTL
        frame = self.frame if fresh else None
        return dict(
            received=self.received,
            active=fresh,
            playing=bool(frame and frame.health),
            shots=self.shots,
            clip=frame.clip if frame else None,
            loading=bool(frame and frame.loading),
        )
