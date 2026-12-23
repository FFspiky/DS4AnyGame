"""Offline StS 1 adapter checks. No game, loader, controller, UDP or installed game files."""

import importlib.util
import json
import os
import subprocess
import tempfile
import zipfile
from pathlib import Path

import pytest

from dsany.events import SemanticEffects, decode_event
from dsany.protocol import OFF

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("build_sts1", ROOT / "scripts/build-sts1.py")
build = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(build)


def test_shipped_jar_is_java8_project_code_only():
    with zipfile.ZipFile(build.OUTPUT) as jar:
        assert jar.testzip() is None
        assert sorted(jar.namelist()) == [
            "ModTheSpire.json",
            "ds4anygame/sts1/Loopback.class",
            "ds4anygame/sts1/Sts1Mod.class",
        ]
        meta = json.loads(jar.read("ModTheSpire.json"))
        assert meta["modid"] == "ds4anygame_sts1" and meta["dependencies"] == ["basemod"]
        for name in jar.namelist()[1:]:
            data = jar.read(name)
            assert data[:8] == bytes.fromhex("cafebabe00000034")
            for forbidden in (b"SpirePatch", b"java/lang/reflect", b"javassist", b"java/lang/Process"):
                assert forbidden not in data
            assert b"steamapps" not in data.lower() and b"Users\\" not in data
        mod = jar.read("ds4anygame/sts1/Sts1Mod.class")
        assert b"SpireInitializer" in mod
        assert b"OnPlayerDamagedSubscriber" not in mod and b"OnPlayerLoseBlockSubscriber" not in mod


def test_sender_only_targets_local_event_port():
    source = (build.SRC / "Loopback.java").read_text(encoding="utf-8")
    assert "new byte[] {127, 0, 0, 1}" in source
    assert "new InetSocketAddress(local, 26761)" in source
    assert "new InetSocketAddress(local, 0)" in source
    assert "configureBlocking(false)" in source
    assert source.count(".send(") == 1 and ".receive(" not in source
    assert "StandardCharsets.UTF_8" in source


# Tiny hand-written test doubles model only the public data touched by the
# delivered observer. The harness classpath never includes a game or mod API JAR.
def fake_api():
    game = "com.megacrit.cardcrawl."
    mts = "com.evacipated.cardcrawl.modthespire."
    api = {
        mts + "lib.SpireInitializer": "@interface SpireInitializer {}",
        mts + "Loader": "class Loader { public static ModInfo[] MODINFOS; }",
        mts + "ModInfo": "class ModInfo { public String ID; public ModInfo(String id) { ID=id; } }",
        "basemod.interfaces.ISubscriber": "interface ISubscriber {}",
        "basemod.BaseMod": """class BaseMod {
            public static int calls;
            public static void subscribe(basemod.interfaces.ISubscriber listener) { calls++; }
        }""",
        game + "core.Settings": "class Settings { public static boolean isDailyRun; }",
        game + "core.CardCrawlGame": """class CardCrawlGame {
            public enum GameMode { GAMEPLAY, CHAR_SELECT }
            public static GameMode mode = GameMode.GAMEPLAY;
        }""",
        game + "characters.AbstractPlayer": """class AbstractPlayer {
            public int currentHealth=75, currentBlock;
            public boolean isDead, isDying, isEscaping;
        }""",
        game + "cards.AbstractCard": """class AbstractCard {
            public enum CardType { ATTACK, SKILL, POWER, CURSE, STATUS }
            public CardType type; public boolean upgraded;
            public AbstractCard(CardType t) { type=t; }
        }""",
        game + "monsters.MonsterGroup": """class MonsterGroup {
            public boolean defeated, escaping;
            public boolean areMonstersBasicallyDead() { return defeated; }
            public boolean isMonsterEscaping() { return escaping; }
        }""",
        game + "rooms.AbstractRoom": """class AbstractRoom {
            public enum RoomPhase { COMBAT, COMPLETE }
            public RoomPhase phase = RoomPhase.COMBAT;
            public boolean isBattleOver;
            public com.megacrit.cardcrawl.monsters.MonsterGroup monsters =
                new com.megacrit.cardcrawl.monsters.MonsterGroup();
        }""",
        game + "map.MapRoomNode": """class MapRoomNode {
            public com.megacrit.cardcrawl.rooms.AbstractRoom room;
            public com.megacrit.cardcrawl.rooms.AbstractRoom getRoom() { return room; }
        }""",
        game + "dungeons.AbstractDungeon": """class AbstractDungeon {
            public static com.megacrit.cardcrawl.map.MapRoomNode currMapNode;
            public static com.megacrit.cardcrawl.characters.AbstractPlayer player;
            public static boolean isScreenUp;
        }""",
    }
    for name, signature in {
        "OnStartBattle": f"receiveOnBattleStart({game}rooms.AbstractRoom room)",
        "OnPlayerTurnStart": "receiveOnPlayerTurnStart()",
        "OnCardUse": f"receiveCardUsed({game}cards.AbstractCard card)",
        "PostUpdate": "receivePostUpdate()",
        "PostBattle": f"receivePostBattle({game}rooms.AbstractRoom room)",
        "PostDeath": "receivePostDeath()",
        "StartGame": "receiveStartGame()",
    }.items():
        api["basemod.interfaces." + name + "Subscriber"] = (
            f"interface {name}Subscriber extends ISubscriber {{ void {signature}; }}"
        )
    return api


HARNESS = """
package ds4anygame.sts1;
import basemod.BaseMod;
import com.evacipated.cardcrawl.modthespire.*;
import com.megacrit.cardcrawl.cards.AbstractCard;
import com.megacrit.cardcrawl.cards.AbstractCard.CardType;
import com.megacrit.cardcrawl.characters.AbstractPlayer;
import com.megacrit.cardcrawl.core.*;
import com.megacrit.cardcrawl.dungeons.AbstractDungeon;
import com.megacrit.cardcrawl.map.MapRoomNode;
import com.megacrit.cardcrawl.rooms.AbstractRoom;

public class Replay {
    static long ms;
    static void tick(Sts1Mod mod, long t) { ms=t; mod.receivePostUpdate(); }

    public static void main(String[] args) {
        ModInfo base=new ModInfo("basemod"), self=new ModInfo("ds4anygame_sts1");
        ModInfo[] allowed={base,self};
        ModInfo[] unknown={self,base,new ModInfo("extra_network_mod")};
        Sts1Mod.initialize();
        Loader.MODINFOS=unknown;
        Sts1Mod.initialize();
        Loader.MODINFOS=new ModInfo[] {base,new ModInfo(null)};
        Sts1Mod.initialize();
        if (BaseMod.calls!=0) throw new AssertionError();
        Loader.MODINFOS=allowed;
        Sts1Mod.initialize();
        Sts1Mod.initialize();
        if (BaseMod.calls!=1) throw new AssertionError();

        Sts1Mod m = new Sts1Mod(json -> System.out.println(ms+" "+json), () -> ms);
        AbstractPlayer p = new AbstractPlayer();
        AbstractRoom room = new AbstractRoom();
        AbstractCard hit = new AbstractCard(CardType.ATTACK);
        AbstractDungeon.player=p;
        AbstractDungeon.currMapNode=new MapRoomNode();
        AbstractDungeon.currMapNode.room=room;
        m.receiveCardUsed(hit);
        Settings.isDailyRun=true;
        m.receiveOnBattleStart(room);
        m.receiveCardUsed(hit);
        m.receiveOnPlayerTurnStart();
        tick(m, 10);
        Settings.isDailyRun=false;
        m.receiveOnBattleStart(room);
        m.receiveOnPlayerTurnStart();
        m.receiveOnPlayerTurnStart();
        ms=100;
        m.receiveCardUsed(hit);
        m.receiveCardUsed(hit);
        ms=250;
        hit.upgraded=true;
        m.receiveCardUsed(hit);
        ms=400;
        m.receiveCardUsed(new AbstractCard(CardType.SKILL));
        p.currentBlock=12;
        tick(m, 415);
        p.currentBlock=16;
        tick(m, 425);
        p.currentBlock=4; // fully blocked hit
        tick(m, 480);
        p.currentBlock=0;
        p.currentHealth=67;
        tick(m, 530);
        m.receiveCardUsed(new AbstractCard(CardType.POWER));
        tick(m, 555);
        p.currentHealth=72;
        tick(m, 670);
        ms=700;
        m.receiveCardUsed(new AbstractCard(CardType.POWER));
        m.receiveCardUsed(new AbstractCard(CardType.CURSE));
        m.receiveCardUsed(new AbstractCard(CardType.STATUS));
        m.receiveCardUsed(null);
        for (int i=701; i<1200; i++) tick(m, i);

        p.currentBlock=8;
        tick(m, 1200);
        AbstractDungeon.isScreenUp=true;
        tick(m, 1220);
        m.receiveCardUsed(hit);
        p.currentHealth=20;
        p.currentBlock=30;
        tick(m, 1260);
        AbstractDungeon.isScreenUp=false;
        tick(m, 1400); // resume with a new baseline
        room.phase=AbstractRoom.RoomPhase.COMPLETE;
        room.isBattleOver=true;
        tick(m, 1500);
        room.monsters.defeated=true;
        ms=1510;
        m.receivePostBattle(new AbstractRoom());
        m.receivePostBattle(room);
        m.receivePostBattle(room);
        m.receiveCardUsed(hit);
        tick(m, 1730);

        room.isBattleOver=false;
        room.phase=AbstractRoom.RoomPhase.COMBAT;
        m.receiveOnBattleStart(room);
        p.isEscaping=true;
        ms=1800;
        m.receivePostBattle(room);
        p.isEscaping=false;
        m.receiveOnBattleStart(room);
        ms=1900;
        m.receivePostDeath();
        m.receivePostDeath();
        m.receivePostBattle(room);
        m.receiveOnBattleStart(room);
        ms=2000;
        m.receiveStartGame();
        m.receiveOnBattleStart(room);
        Loader.MODINFOS=unknown;
        tick(m, 2100);
        m.receiveCardUsed(hit);
        Loader.MODINFOS=allowed;
        m.receiveOnBattleStart(room);
        AbstractDungeon.player=new AbstractPlayer();
        tick(m, 2200);
        m.receiveCardUsed(hit);
        m.receiveOnBattleStart(room);
        CardCrawlGame.mode=CardCrawlGame.GameMode.CHAR_SELECT;
        tick(m, 2300);
        tick(m, 2340);
        m.receiveCardUsed(hit);
        if (p.currentHealth!=20 || p.currentBlock!=30 || !hit.upgraded) throw new AssertionError();
    }
}
"""


@pytest.fixture(scope="module")
def replay():
    javac = build.compiler()
    if not javac or not javac.is_file():
        pytest.skip("Java callback replay needs a JDK")
    build.WORK.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=build.WORK) as temp:
        root = Path(temp)
        classes = root / "classes"
        files = []
        for qualified, body in fake_api().items():
            package, name = qualified.rsplit(".", 1)
            source = root / (name + ".java")
            source.write_text(f"package {package}; public {body}", encoding="utf-8")
            files.append(source)
        harness = root / "Replay.java"
        harness.write_text(HARNESS, encoding="utf-8")
        build.compile_java(javac, [*files, harness], [build.OUTPUT], classes)
        lines = subprocess.check_output(
            [
                str(javac.with_name("java" + javac.suffix)), "-XX:-UsePerfData",
                "-Djava.io.tmpdir=" + str(root), "-Duser.home=" + str(root),
                "-cp", os.pathsep.join(map(str, [classes, build.OUTPUT])), "ds4anygame.sts1.Replay",
            ],
            text=True, encoding="utf-8", env=build.java_env(), cwd=root, timeout=20,
        ).splitlines()
    result = []
    for line in lines:
        ms, data = line.split(" ", 1)
        raw = json.loads(data)
        assert raw.keys() <= {"game", "event", "weapon", "side", "duration_ms", "intensity"}
        assert raw["game"] == "sts1"
        result.append((int(ms), decode_event(data.encode())))
    return result


def test_edges_only_and_no_synthetic_damage(replay):
    assert [(ms, e["event"]) for ms, e in replay] == [
        (10, "impact"), (100, "melee"), (250, "melee"), (400, "impact"), (415, "block"),
        (530, "damage"), (530, "impact"), (555, "state"), (700, "impact"),
        (1200, "block"), (1220, "reset"),
        (1500, "reset"), (1510, "impact"), (1800, "reset"), (1900, "reset"),
        (2000, "reset"), (2100, "reset"), (2200, "reset"), (2300, "reset"),
    ]
    events = dict(replay)
    assert events[100]["intensity"] < events[250]["intensity"]
    assert events[10]["side"] == "left" and events[400]["side"] == "right"
    assert [e["intensity"] for _, e in replay if e["event"] == "damage"] == pytest.approx([.37])
    assert events[1510]["duration_ms"] == 210


def test_receiver_tags_are_unambiguous_and_controls_are_untagged(replay):
    assert [(e["event"], e["weapon"]) for _, e in replay if e["weapon"]] == [
        ("impact", "turn_player"), ("melee", "card_attack"), ("melee", "card_attack"),
        ("impact", "card_skill"), ("block", "block_gain"), ("damage", "hp_loss"),
        ("impact", "card_power"), ("impact", "card_power"),
        ("block", "block_gain"), ("impact", "victory"),
    ]
    assert all(not e["weapon"] for _, e in replay if e["event"] in ("state", "reset"))


def test_controller_protocol_layers_and_release(replay):
    engine = SemanticEffects()
    for ms, e in replay:
        t = ms / 1000
        engine.accept(e, t)
        if e["event"] == "reset":
            assert not engine.active(t)
            continue
        # Hand feel is shared by the two games. Test the event contract here,
        # without freezing any particular motor balance or trigger curve.
        effect = engine.render(t + .005)
        assert effect.left == effect.right == OFF
        assert max(effect.amplitude_l, effect.amplitude_r) > 0
        if ms == 1200:
            assert engine.snapshot(t)["kind"] == "block"
            assert not engine.active(t + .15)
        if ms == 555:
            assert engine.snapshot(t)["kind"] == "damage"
        if ms == 1510:
            assert not engine.active(t + .22)
