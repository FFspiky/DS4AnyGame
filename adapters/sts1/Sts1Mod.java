package ds4anygame.sts1;

import basemod.BaseMod;
import basemod.interfaces.OnCardUseSubscriber;
import basemod.interfaces.OnPlayerTurnStartSubscriber;
import basemod.interfaces.OnStartBattleSubscriber;
import basemod.interfaces.PostBattleSubscriber;
import basemod.interfaces.PostDeathSubscriber;
import basemod.interfaces.PostUpdateSubscriber;
import basemod.interfaces.StartGameSubscriber;
import com.evacipated.cardcrawl.modthespire.Loader;
import com.evacipated.cardcrawl.modthespire.ModInfo;
import com.evacipated.cardcrawl.modthespire.lib.SpireInitializer;
import com.megacrit.cardcrawl.cards.AbstractCard;
import com.megacrit.cardcrawl.characters.AbstractPlayer;
import com.megacrit.cardcrawl.core.CardCrawlGame;
import com.megacrit.cardcrawl.core.Settings;
import com.megacrit.cardcrawl.dungeons.AbstractDungeon;
import com.megacrit.cardcrawl.rooms.AbstractRoom;
import java.util.function.Consumer;
import java.util.function.LongSupplier;

/** Read-only BaseMod listeners. No patches, actions, input or gameplay setters. */
@SpireInitializer
public final class Sts1Mod implements OnStartBattleSubscriber, OnPlayerTurnStartSubscriber,
        OnCardUseSubscriber, PostUpdateSubscriber, PostBattleSubscriber, PostDeathSubscriber,
        StartGameSubscriber {
    private static boolean subscribed;
    private final Consumer<String> output;
    private final LongSupplier clock;
    private AbstractRoom battle;
    private AbstractPlayer player;
    private boolean sampling;
    private int hp, block;
    private long releaseAt, nextTurn, nextCard, nextDamage;

    public static synchronized void initialize() {
        if (!subscribed && soloMods()) {
            BaseMod.subscribe(new Sts1Mod(new Loopback(), () -> System.nanoTime() / 1_000_000L));
            subscribed = true;
        }
    }

    // The base game is single-player. Unknown mods can add network play, so
    // fail closed, including sideloaded or legacy mods without an ID.
    private static boolean soloMods() {
        if (Loader.MODINFOS == null) return false;
        boolean base = false, self = false;
        for (ModInfo mod : Loader.MODINFOS) {
            String id = mod == null ? null : mod.ID;
            if ("basemod".equals(id)) base = true;
            else if ("ds4anygame_sts1".equals(id)) self = true;
            else if (!"modthespire".equals(id)) return false;
        }
        return base && self;
    }

    Sts1Mod(Consumer<String> output, LongSupplier clock) {
        this.output = output;
        this.clock = clock;
    }

    private boolean sameBattle() {
        return battle != null && player != null && !Settings.isDailyRun
                && CardCrawlGame.mode == CardCrawlGame.GameMode.GAMEPLAY
                && AbstractDungeon.player == player && AbstractDungeon.currMapNode != null
                && AbstractDungeon.currMapNode.getRoom() == battle && soloMods();
    }

    private boolean inCombat() {
        return sameBattle() && !AbstractDungeon.isScreenUp && !battle.isBattleOver
                && battle.phase == AbstractRoom.RoomPhase.COMBAT
                && !player.isDead && !player.isDying && !player.isEscaping && player.currentHealth > 0;
    }

    private void send(String event) {
        output.accept("{\"game\":\"sts1\",\"event\":\"" + event + "\"}");
    }

    private void pulse(String event, String tag, String side, int percent, int duration) {
        output.accept("{\"game\":\"sts1\",\"event\":\"" + event + "\",\"weapon\":\"" + tag
                + "\",\"side\":\"" + side
                + "\",\"intensity\":" + (percent / 100.0) + ",\"duration_ms\":" + duration + "}");
    }

    private void suspend() {
        if (sampling) send("reset");
        sampling = false;
        releaseAt = 0;
        nextTurn = nextCard = nextDamage = Long.MIN_VALUE;
    }

    private void leave() {
        suspend();
        battle = null;
        player = null;
    }

    private void baseline() {
        hp = player.currentHealth;
        block = player.currentBlock;
        sampling = true;
    }

    @Override public void receiveStartGame() { leave(); }
    @Override public void receivePostDeath() { leave(); }

    @Override public void receiveOnBattleStart(AbstractRoom room) {
        leave();
        battle = room;
        player = AbstractDungeon.player;
        if (!sameBattle()) leave();
        else if (inCombat()) baseline();
    }

    @Override public void receivePostUpdate() {
        if (battle == null) return;
        if (!sameBattle()) {
            leave();
            return;
        }
        if (!inCombat()) {
            // Keep the room identity for PostBattle even if the phase changed first.
            suspend();
            return;
        }
        if (!sampling) {
            baseline();
            return;
        }
        long now = clock.getAsLong();
        // OnPlayerDamaged runs BEFORE block. Measure only net HP lost after
        // the update, and never implement a callback returning gameplay values.
        int lost = hp - player.currentHealth;
        int gained = player.currentBlock - block;
        baseline();
        if (lost > 0 && now >= nextDamage) {
            pulse("damage", "hp_loss", "both", 21 + 2 * Math.min(20, lost), 145);
            nextDamage = now + 65;
        }
        if (releaseAt != 0 && now >= releaseAt) {
            send("state"); // Neutral state releases block without cancelling a hit.
            releaseAt = 0;
        } else if (gained > 0 && releaseAt == 0) {
            pulse("block", "block_gain", "left", 20 + 2 * Math.min(18, gained), 140);
            releaseAt = now + 140;
        }
    }

    @Override public void receiveOnPlayerTurnStart() {
        if (!inCombat()) return;
        long now = clock.getAsLong();
        if (now >= nextTurn) {
            pulse("impact", "turn_player", "left", 14, 65);
            nextTurn = now + 65;
        }
    }

    @Override public void receiveCardUsed(AbstractCard card) {
        if (card == null || !inCombat()) return;
        long now = clock.getAsLong();
        if (now < nextCard) return;
        if (card.type == AbstractCard.CardType.ATTACK) {
            pulse("melee", "card_attack", "right", card.upgraded ? 49 : 38, 110);
        } else if (card.type == AbstractCard.CardType.SKILL) {
            pulse("impact", "card_skill", "right", 12, 54);
        } else if (card.type == AbstractCard.CardType.POWER) {
            pulse("impact", "card_power", "both", 23, 105);
        } else {
            return;
        }
        nextCard = now + 60;
    }

    @Override public void receivePostBattle(AbstractRoom room) {
        if (room == null || room != battle) return;
        boolean won = sameBattle() && player.currentHealth > 0 && !player.isDead
                && !player.isDying && !player.isEscaping && room.monsters != null
                && room.monsters.areMonstersBasicallyDead() && !room.monsters.isMonsterEscaping();
        leave();
        // The pulse expires by itself. A same-frame reset after it would erase it.
        if (won) pulse("impact", "victory", "both", 38, 210);
    }
}
