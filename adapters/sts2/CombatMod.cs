using System;
using System.Collections.Generic;
using Godot;
using MegaCrit.Sts2.Core.Combat;
using MegaCrit.Sts2.Core.Combat.History;
using MegaCrit.Sts2.Core.Combat.History.Entries;
using MegaCrit.Sts2.Core.Context;
using MegaCrit.Sts2.Core.Entities.Cards;
using MegaCrit.Sts2.Core.Entities.Players;
using MegaCrit.Sts2.Core.Modding;
using MegaCrit.Sts2.Core.Multiplayer.Game;
using MegaCrit.Sts2.Core.Nodes;
using MegaCrit.Sts2.Core.Rooms;
using MegaCrit.Sts2.Core.Runs;

[assembly: System.Reflection.AssemblyVersion("1.0.0.0")]

namespace DS4AnyGame.Sts2
{
    [ModInitializer(nameof(Initialize))]
    public static class CombatMod
    {
        private static SceneTree tree;
        private static CombatManager manager;
        private static CombatState combat;
        private static CombatHistory history;
        private static Player player;
        private static readonly Feedback feedback = new Feedback();
        private static readonly HashSet<CombatHistoryEntry> seen = new HashSet<CombatHistoryEntry>();
        private static CombatHistoryEntry tail;
        private static int count;
        private static CombatSide lastSide;
        private static int lastTurn;

        public static void Initialize()
        {
            if (tree != null || !(Engine.GetMainLoop() is SceneTree scene)) return;
            tree = scene;
            tree.ProcessFrame += Frame;
            tree.Root.TreeExiting += Stop;
        }

        private static void Stop()
        {
            End(null);
            if (manager != null)
            {
                manager.CombatBegan -= Begin;
                manager.CombatEnded -= End;
                manager.TurnStarted -= Turn;
                manager = null;
            }
            if (tree != null)
            {
                tree.ProcessFrame -= Frame;
                tree.Root.TreeExiting -= Stop;
                tree = null;
            }
            feedback.Dispose();
        }

        private static void End(CombatRoom room)
        {
            if (history != null) history.Changed -= Changed;
            history = null;
            combat = null;
            player = null;
            lastSide = CombatSide.None;
            lastTurn = 0;
            count = 0;
            tail = null;
            seen.Clear();
            feedback.Reset();
        }

        private static bool SinglePlayer(CombatState state)
        {
            var run = RunManager.Instance;
            return state != null && run != null && run.IsInProgress && !run.IsCleaningUp &&
                   !run.HasRunEnded && !run.IsGameOver && !run.IsAbandoned &&
                   run.NetService?.Type == NetGameType.Singleplayer && state.IsLiveCombat() &&
                   state.Players.Count == 1 && LocalContext.IsMe(state.Players[0]);
        }

        private static void Begin(CombatState state)
        {
            try
            {
                End(null);
                if (!SinglePlayer(state) || ModHelper.GetGameVersion() != "v0.115.0") return;
                player = state.Players[0];
                combat = state;
                history = manager.History;
                Consume(false); // Never replay a pre-existing history on attachment.
                history.Changed += Changed;
            }
            catch (Exception) { End(null); }
        }

        private static bool Playing()
        {
            if (combat == null) return false;
            if (!SinglePlayer(combat) || combat.Players[0] != player || manager.History != history ||
                !manager.IsInProgress || manager.IsOverOrEnding || player.Creature == null ||
                player.Creature.IsDead || player.Creature.CombatState != combat)
            {
                End(null);
                return false;
            }
            var game = NGame.Instance;
            var node = game?.CurrentRunNode;
            var ui = node?.GlobalUi;
            if (tree.Paused || !tree.Root.HasFocus() || manager.IsPaused ||
                RunManager.Instance.IsPaused || RunManager.Instance.IsChangingRooms ||
                !(combat.RunState.CurrentRoom is CombatRoom room) || room.CombatState != combat ||
                game?.Transition?.InTransition != false || node?.CombatRoom == null ||
                ui?.CapstoneContainer == null || ui.CapstoneContainer.CurrentCapstoneScreen != null ||
                ui.Overlays?.ScreenCount != 0 ||
                ui.MapScreen?.IsOpen != false)
            {
                feedback.Reset();
                return false;
            }
            return true;
        }

        private static void Frame()
        {
            try
            {
                // Mod initialization precedes game setup. Bind once the manager exists.
                if (manager == null)
                {
                    manager = CombatManager.Instance;
                    if (manager == null) return;
                    manager.CombatBegan += Begin;
                    manager.CombatEnded += End;
                    manager.TurnStarted += Turn;
                }
                if (Playing()) feedback.Tick(Time.GetTicksMsec());
            }
            catch (Exception) { End(null); }
        }

        private static void Turn(CombatState state)
        {
            try
            {
                if (state == null || state != combat) return;
                bool playing = Playing();
                if (combat == null) return;
                var side = state.CurrentSide;
                if (side != CombatSide.Player && side != CombatSide.Enemy) return;
                int number = side == CombatSide.Player
                    ? player.PlayerCombatState?.TurnNumber ?? 0 : state.RoundNumber;
                if (number <= 0 || (side == lastSide && number == lastTurn)) return;
                lastTurn = number;
                lastSide = side;
                if (playing) feedback.Turn(side == CombatSide.Player);
            }
            catch (Exception) { End(null); }
        }

        private static void Changed()
        {
            try
            {
                bool playing = Playing();
                // Consume even while a menu is open so closing it cannot replay hits.
                if (history != null) Consume(playing);
            }
            catch (Exception) { End(null); }
        }

        private static void Consume(bool emit)
        {
            var entries = history.Entries;
            if (entries is IReadOnlyList<CombatHistoryEntry> list)
            {
                // The common append-only path visits just the new suffix.
                int start = count > 0 && count <= list.Count &&
                    ReferenceEquals(list[count - 1], tail) ? count : 0;
                for (int i = start; i < list.Count; i++) Visit(list[i], emit);
                count = list.Count;
                tail = count == 0 ? null : list[count - 1];
            }
            else
            {
                foreach (var entry in entries) Visit(entry, emit);
            }
        }

        private static void Visit(CombatHistoryEntry entry, bool emit)
        {
            if (entry == null || !seen.Add(entry) || !emit) return;
            var me = player.Creature;
            ulong now = Time.GetTicksMsec();
            if (entry is CardPlayStartedEntry start)
            {
                var play = start.CardPlay;
                if (play?.Player != player || play.Card == null || play.IsAutoPlay ||
                    !play.IsFirstInSeries) return;
                switch (play.Card.Type)
                {
                    case CardType.Attack: feedback.Card("card_attack", 62); break;
                    case CardType.Skill: feedback.Card("card_skill", 34); break;
                    case CardType.Power: feedback.Card("card_power", 48); break;
                    default: feedback.Card("card_other", 30); break;
                }
            }
            else if (entry is BlockGainedEntry block && block.Receiver == me)
                feedback.Block(block.Amount, now);
            else if (entry is DamageReceivedEntry damage)
            {
                var result = damage.Result;
                if (result == null || result.Receiver == null || result.Receiver != damage.Receiver) return;
                if (damage.Receiver == me)
                    feedback.Damage(result.UnblockedDamage, result.BlockedDamage, me.MaxHp, now);
                else if (damage.Dealer == me && damage.Receiver.IsMonster)
                    feedback.Hit(result.UnblockedDamage, now);
            }
        }
    }
}
