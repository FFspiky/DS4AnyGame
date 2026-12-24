"""Elden Ring observations, not button inference. The same reducer handles replay.

Motion IDs name a pose or phase. Only separate evidence can promote a release
to a projectile, guarding to a block reaction, or a parry to a target reaction.
"""

from .elden_stream import MASK, MAX_AGE, Clip, Sample

NAMES = {
    1: "短剑",
    3: "直剑",
    5: "大剑",
    7: "特大剑",
    9: "曲剑",
    11: "大曲剑",
    13: "刀",
    14: "双头剑",
    15: "刺剑",
    16: "大刺剑",
    17: "斧",
    19: "大斧",
    21: "槌",
    23: "大槌",
    24: "连枷",
    25: "矛",
    28: "大矛",
    29: "戟",
    31: "镰刀",
    35: "拳头",
    37: "爪",
    39: "软鞭",
    41: "特大武器",
    50: "小弓",
    51: "弓",
    53: "大弓",
    55: "弩",
    56: "弩炮",
    57: "杖",
    61: "圣印记",
    65: "小盾",
    67: "中盾",
    69: "大盾",
    87: "火把",
}
STYLES = ("空手", "单手", "双手持左手武器", "双手持右手武器")
HEAVY = {5, 7, 11, 16, 19, 23, 28, 41}
LIGHT = {1, 9, 15, 35, 37, 39}
SHIELDS = {65, 67, 69}
BOWS = {50, 51, 53}
CROSSBOWS = {55, 56}
_BOW_GROUPS = {44, 45, 51, 231}
_CROSS_GROUPS = {46, 233, 235, 236, 935}
_GUARD_GROUPS = {0, 2, 3, 10, 12, 13, 15}
_GUARD_REACT = {
    19200,
    19210,
    19220,
    19250,
    19260,
    19270,
    19300,
    19310,
    19320,
    19400,
    19410,
    19420,
    19450,
    19460,
    19470,
} | {19800 + 10 * i + j for i in range(4) for j in range(3)}
_GUARD_BREAK = {19500, 19510, 19520, 19560, 19561}
_DODGE = {27000, 27010, 27020, 27030} | {27100 + 10 * i + j for i in range(4) for j in range(4)}
_PARRY = {692, 693, 695, 696, 697}
_CHARGE = {30500: 30505, 30501: 30505, 30510: 30515, 32500: 32505, 32501: 32505, 32510: 32515}
_SWING = set(_CHARGE.values())
# Only combinations documented as charged feints and also present in the
# later motion catalogue. Other weapons reuse the suffix for special attacks.
_FEINTS = {
    27: {30950, 30955, 32950},
    145: {30955, 32955},
    147: {30950, 30955, 32950, 32955},
    151: {30950, 30955, 32950, 32955},
}
_FEINT_LINK = {30950: 30505, 30955: 30515, 32950: 32505, 32955: 32515}
_LAUNCH = {36000, 36500, 39700, 32200, 32300}
_DRAW = {36010, 36011, 36510, 36511, 39710, 39711}
_HOLD = {36020, 36025, 36520, 36525, 39720}
_FIRED = {37000, 37100, 37101, 37300, 37500, 37600, 37601, 37800, 39700, 39701}
_RELOAD = {37030, 37130, 37131, 37330, 37530, 37630, 37631, 37830}
_EMPTY = {37040, 37140, 37340, 37540, 37640, 37840}
_SIMPLE = {30000, 30010, 30020, 30030, 30040, 30050, 32000, 32010, 32020, 32030, 32040, 32050}
_EDGES = {
    "feint",
    "landing",
    "break",
    "just",
    "block",
    "parry",
    "swing",
    "counter",
    "shot",
    "empty",
    "reload",
    "light",
}
_HOLDS = {"charge", "draw", "hold"}


def _parts(ident):
    return divmod(ident, 1_000_000)


def wielded(s):
    if s.style == 2:
        return s.left_type, s.left_type
    if s.style == 3:
        return s.right_type, s.right_type
    return (s.left_type, s.right_type) if s.style == 1 else (0, 0)


def _action(ident, sample):
    group, move = _parts(ident)
    if group == 0:
        if move in _DODGE:
            return "evade"
        if 5100 <= move <= 5799 or move in (5800, 5810, 5820):
            return "stagger"
        if 10000 <= move <= 10004:
            return "just" if move == 10004 else "block"
    if group in _GUARD_GROUPS:
        if move in _GUARD_REACT:
            return "block"
        if move in _GUARD_BREAK:
            return "break"
    hands = wielded(sample)
    if group in _PARRY and move in (40000, 40005, 40030, 40035, 40040, 40045):
        return "parry" if SHIELDS.intersection(hands) else ""
    if group in _BOW_GROUPS:
        if any(hands) and not BOWS.intersection(hands):
            return ""
        if move in _DRAW:
            return "draw"
        if move in _HOLD:
            return "hold"
        return "shot" if move in _LAUNCH else ""
    if group in _CROSS_GROUPS:
        if any(hands) and not CROSSBOWS.intersection(hands):
            return ""
        if move in _FIRED:
            return "shot"
        if move in _RELOAD:
            return "reload"
        return "empty" if move in _EMPTY else ""
    # Never decode the suffix alone. NPC, spell and skill animations reuse it.
    if move in _FEINTS.get(group, ()):
        return "feint"
    if 20 <= group <= 399 or group in (832, 839, 852) or 900 <= group <= 959:
        if move in (31270, 33270):
            return "landing"
        if move in _CHARGE:
            return "charge"
        if move in _SWING:
            return "swing"
        if move in (30700, 32700):
            return "counter"
        if move in _SIMPLE:
            return "light"
    return ""


def _parried(ident):
    group, move = _parts(ident)
    return (group == 0 and move in (5800, 5810)) or (group <= 5 and move in (8500, 8501))


def _rate(clip):
    # A normalised phase, never a claim that the full-charge threshold was met.
    return min(1.0, clip.ms / clip.length) if clip.length else 0.0


def _changes(s, p):
    """Use changed queue entries only. Frozen and copied history isn't an onset."""
    old = {}
    for a in p.queue:
        old[a.id] = max(a.ms, old.get(a.id, 0))
    seen = set()
    for back in range(len(s.queue)):
        i = (s.read - back) % len(s.queue)
        a = s.queue[i]
        if not a.id or a.id in seen or (i < len(p.queue) and p.queue[i] == a):
            continue
        if a.length and a.ms > a.length + 50:
            continue
        action = _action(a.id, s)
        if not action:
            continue
        # The queue may rotate the same pose into a different slot. An old pose
        # going backwards is not a new action unless the active clip restarted.
        head = i == s.read
        restart = head and p.queue[p.read].id == a.id and p.queue[p.read].ms >= a.ms + 120 and a.ms < 65
        onset = a.id not in old or restart
        if not onset and a.ms <= old[a.id]:
            continue
        seen.add(a.id)
        yield action, a, onset


def _event(kind, **kwargs):
    return dict(game="eldenring", event=kind, **kwargs)


def _identity(s):
    return (s.left, s.right, s.left_type, s.right_type, s.style)


class Tracker:
    def __init__(self):
        self.previous = None
        self.t = 0
        self._clear()

    def _clear(self):
        self.phase = ""
        self.pose = Clip()
        self.pose_until = -1
        self.parry_target = 0
        self.parry_until = -1
        self.attack_until = -1
        self.recent = {}
        self.retired = set()

    def reset(self):
        self.previous = None
        self.t = 0
        self._clear()

    def _state(self, s):
        left, right = wielded(s)
        return _event(
            "state",
            er_live=True,
            left=left,
            right=right,
            style=s.style,
            guard=bool(s.guard and s.hp and self.phase not in _HOLDS),
            guard_right=s.guard_right,
            attack_right=s.attack_right,
            phase=self.phase,
            progress=1.0 if self.phase == "hold" else _rate(self.pose),
            alive=s.hp > 0,
            target=bool(s.target),
        )

    def observe(self, s: Sample):
        p = self.previous
        self.previous = s
        elapsed = (s.stamp - p.stamp) & MASK if p else 0
        if not p or p.player != s.player or elapsed > MAX_AGE or p.hp == 0:
            self._clear()
            return [_event("reset"), self._state(s)]
        self.t += elapsed
        t = self.t
        changes = []

        def cue(kind, scale=1.0, cooldown=65):
            if t - self.recent.get(kind, -10000) >= cooldown:
                self.recent[kind] = t
                changes.append(_event("er_" + kind, scale=scale))

        swapped = _identity(s) != _identity(p)
        if swapped:
            self._clear()
        self.retired.intersection_update(a.id for a in s.queue)
        if self.pose_until < t:
            self.phase = ""
            self.pose = Clip()
        same_target = s.target and s.target == p.target and s.target_max == p.target_max
        if not same_target:
            self.parry_target = 0
            self.attack_until = -1

        # Cross-fades can advance multiple tracks. A new outcome outranks a
        # continuing wind-up. Do not replay repeated copies of a historical slot.
        updates = [] if swapped or not s.hp else list(_changes(s, p))
        edges = {kind: a for kind, a, onset in reversed(updates) if onset and kind in _EDGES}
        moved = {kind for kind, a, onset in updates if onset}
        if "break" in edges:
            cue("break", cooldown=170)
        elif "just" in edges:
            cue("just", cooldown=100)
        elif "block" in edges and t - self.recent.get("just", -10000) > 100:
            cue("block", 1.14 if s.damage_level >= 3 else 1.0, 100)

        if "parry" in edges:
            cue("parry", cooldown=210)
            self.parry_until = t + 620
            self.parry_target = s.target if same_target else 0
        if (
            same_target
            and self.parry_target == s.target
            and t <= self.parry_until
            and _parried(s.target_anim)
            and not _parried(p.target_anim)
        ):
            cue("deflected", cooldown=220)
            self.parry_target = 0

        phase = self.phase
        if "feint" in edges:
            start_group, start = _parts(self.pose.id)
            end_group, end = _parts(edges["feint"].id)
            if (
                phase == "charge"
                and start_group == end_group
                and _CHARGE.get(start) == _FEINT_LINK[end]
            ):
                cue("feint")
        elif "landing" in edges:
            cue("landing", 1.1 if wielded(s)[1] in HEAVY else 0.90)
        elif "swing" in edges:
            start_group, start = _parts(self.pose.id)
            end_group, end = _parts(edges["swing"].id)
            linked = phase == "charge" and start_group == end_group and _CHARGE.get(start) == end
            mass = 1.10 if wielded(s)[1] in HEAVY else 0.89
            cue(
                "release" if linked else "swing",
                mass * (0.8 + 0.32 * _rate(self.pose) if linked else 1),
            )
        elif "counter" in edges:
            cue("counter")
        elif "light" in edges:
            cue("light", 0.80 if wielded(s)[1] in LIGHT else 1)
        if "empty" in edges:
            cue("empty")
        elif "reload" in edges:
            cue("reload")
        elif "shot" in edges and t - self.recent.get("arrow", -10000) > 110:
            cue("shot")
        if s.arrows and s.arrows != p.arrows:
            # The publisher observed a new player-owned, arrow-class projectile.
            # Replace the quieter motion cue if both are present in the same frame.
            changes = [x for x in changes if x["event"] != "er_shot"]
            cue("arrow", cooldown=45)

        if (
            any(x in edges for x in ("light", "counter", "swing", "shot", "landing", "feint"))
            or s.arrows != p.arrows
        ):
            self.attack_until = t + 500
        interrupted = bool(moved & {"evade", "stagger", "break"})
        ended = bool(edges or interrupted or s.arrows != p.arrows or not s.hp)
        if phase and interrupted and not edges.keys() & {"swing", "shot", "feint", "landing"}:
            cue("interrupt" if phase == "charge" else "lower", 0.75)
        if ended:
            if phase:
                self.retired.add(self.pose.id)
            self.retired.update(a.id for k, a, _ in updates if k in _HOLDS)
            self.phase = ""
            self.pose = Clip()
            self.pose_until = -1
        else:
            for kind, a, onset in updates:
                # Don't resurrect a cancelled wind-up from a blending-out pose.
                restart = onset and a == s.queue[s.read] and a.ms <= 65
                if a.id in self.retired and not restart:
                    continue
                if kind in _HOLDS and (onset or not self.phase or self.phase == kind):
                    self.retired.discard(a.id)
                    self.phase = kind
                    self.pose = a
                    self.pose_until = t + 85
                    break

        if same_target and s.target_hp < p.target_hp:
            amount = (p.target_hp - s.target_hp) / s.target_max
            if s.target_source == 1 and p.target_source != 1:
                cue("source", 0.85 + min(0.33, 2 * amount))
            elif (
                s.target_source == 1
                and t <= self.attack_until
                and (
                    (s.target_damage_id not in (0, MASK) and s.target_damage_id != p.target_damage_id)
                    or (s.target_number and s.target_number != p.target_number)
                )
            ):
                cue("contact", 0.8 + min(0.28, 2 * amount))
            else:
                cue("loss", 0.7)
        if s.max_hp == p.max_hp and s.hp < p.hp:
            new_source = s.source and s.source != p.source
            changed = s.damage_id not in (0, MASK) and s.damage_id != p.damage_id
            impact = new_source or (s.source and (changed or "stagger" in moved))
            cue("hurt" if impact else "hp", 0.78 + min(0.42, 2.5 * (p.hp - s.hp) / s.max_hp), 95)
        # Resource costs are weak cues. Never turn sprint drain into a buzz
        # or a mana cost into a claim that a spell struck a target.
        if not changes and not self.phase and s.hp > 0 and not swapped:
            if 0 < s.max_fp == p.max_fp and p.fp - s.fp >= 3:
                cue("fp", 0.8, 180)
            elif 0 < s.max_stamina == p.max_stamina and p.stamina - s.stamina >= 8:
                cue("stamina", 0.8, 260)
        if not s.hp:
            self._clear()
        return ([_event("reset")] if swapped else []) + [self._state(s), *changes]
