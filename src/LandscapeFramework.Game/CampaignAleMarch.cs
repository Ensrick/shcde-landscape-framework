#if ALE_DELIVERY_PILOT
using System;
using System.Collections.Generic;
using System.Linq;
using SHCDESE.API;
using SHCDESE.Interop;
using SHCDESE.Interop.Enums;

namespace LandscapeFramework.Game;

// One controlled mission8 attempt. The caller owns the event window and holds
// the simulation monitor on Unity. SE cannot report unprocessed player input.
internal sealed class CampaignAleMarch
{
    private const int Player = 1, Archer = 22, Spearman = 24, Size = 20;
    private enum Step { Before, Arrivals, March, Closed }
    private Step next;
    private Dictionary<uint, (int Slot, int Kind)>? baseline;
    private Group[]? arrivals;

    private static void Require(bool valid, string reason)
    {
        if (!valid) throw new InvalidOperationException(reason);
    }

    private static void CheckWorld(Func<bool> current) =>
        Require(current(), "Mission changed during reinforcement orders.");

    private void Begin(Step step, Func<bool> current)
    {
        // Claim before any callbacks. In particular a partial pair of orders
        // cannot be repeated, even when MoveTo throws after accepting one.
        Require(next == step, "Repeated or out-of-order reinforcement step.");
        next = Step.Closed;
        CheckWorld(current);
    }

    private static Dictionary<uint, (int Slot, int Kind)> Roster()
    {
        var units = GameUnitManagerAPI.Instance;
        var result = new Dictionary<uint, (int, int)>();
        foreach (int slot in units.GetAllAliveUnits())
        {
            if (units.GetOwner(slot) != Player) continue;
            int kind = (int)units.GetType(slot);
            if (kind != Archer && kind != Spearman) continue;
            int id = units.GetGlobalId(slot);
            Require(slot > 0 && id > 0 && !result.ContainsKey((uint)id), "Ambiguous P1 roster.");
            result.Add((uint)id, (slot, kind));
        }
        return result;
    }

    internal void CaptureBefore(Func<bool> current)
    {
        Begin(Step.Before, current);
        baseline = Roster();
        CheckWorld(current);
        next = Step.Arrivals;
    }

    internal void CaptureArrivals(Func<bool> current)
    {
        Begin(Step.Arrivals, current);
        var added = Roster();
        foreach (var prior in baseline!)
        {
            Require(added.TryGetValue(prior.Key, out var unit) && unit == prior.Value,
                "Existing troops changed during reinforcement arrival.");
            added.Remove(prior.Key);
        }
        CheckWorld(current);
        var archers = new Group(Archer, added);
        var spears = new Group(Spearman, added);
        Require(archers.Id != spears.Id && archers.Identity != spears.Identity, "Reinforcement groups overlap.");
        arrivals = new[] { archers, spears };
        Inspect(current);
        next = Step.March;
    }

    private (int Building, SelectedUnitInfo[] Units) Inspect(Func<bool> current, int issued = 0)
    {
        CheckWorld(current);
        Require(GameNetworkAPI.GetLocalPlayerId() == Player, "Uncertain local selection owner.");
        var players = GamePlayerManagerAPI.Instance;
        int building = players.GetSelectedBuildingId();
        var selected = players.GetSelectedChimps().ToArray();
        Require(selected.Length == players.GetSelectedChimpsCount(Player), "Uncertain unit selection.");
        var groups = arrivals!;
        for (int i = 0; i < groups.Length; i++) groups[i].Check(selected, idle: i >= issued);
        CheckWorld(current);
        return (building, selected);
    }

    internal void March(Func<bool> current)
    {
        Begin(Step.March, current);
        var before = Inspect(current);
        var groups = arrivals!;
        for (int i = 0; i < groups.Length; i++)
        {
            try
            {
                bool accepted = GameTribeManagerAPI.Instance.MoveTo(groups[i].Id, 353, 427);
                // A mod callback could change the world, membership or selection.
                // Check both groups again before addressing the other one.
                var after = Inspect(current, i + 1);
                Require(before.Building == after.Building && before.Units.SequenceEqual(after.Units),
                    "Player selection changed during reinforcement orders.");
                Require(accepted, "Reinforcement order refused for tribe " + groups[i].Id);
            }
            catch (Exception error)
            {
                throw new InvalidOperationException($"Order {i+1} of 2 unconfirmed. {error.Message}", error);
            }
        }
    }

    private sealed class Group
    {
        internal readonly int Id;
        internal readonly uint Identity;
        private readonly int kind, leader;
        private readonly Dictionary<int, uint> members;

        internal Group(int kind, Dictionary<uint, (int Slot, int Kind)> added)
        {
            this.kind = kind;
            members = added.Where(p => p.Value.Kind == kind).ToDictionary(p => p.Value.Slot, p => p.Key);
            Require(members.Count == Size, "Expected twenty new troops of type " + kind);
            Id = GameUnitManagerAPI.Instance.GetTribe(members.Keys.First());
            var tribes = GameTribeManagerAPI.Instance;
            Require(Id > 0 && tribes.IsValid(Id), "Missing reinforcement tribe.");
            Require(tribes.TryGetGlobalId(Id, out uint identity) && identity != 0, "Missing tribe identity.");
            Identity = identity;
            leader = tribes.GetLeaderUnitId(Id);
            Require(members.ContainsKey(leader), "Unexpected reinforcement leader.");
        }

        // Only public SDK views. Never retain a pointer across a command or tick.
        internal unsafe void Check(SelectedUnitInfo[] selected, bool idle)
        {
            var tribes = GameTribeManagerAPI.Instance;
            Require(tribes.TryGetTribeById(Id, out var tribe) && tribe != null &&
                tribe->r_AliveState == AliveState.IsAlive && tribe->r_GlobalId == Identity &&
                tribe->r_PlayerIdOwner == Player && tribe->r_LeaderUnitId == leader &&
                tribe->r_UnitsInGroup == Size, "Reinforcement tribe changed.");
            if (idle)
                Require(tribe->r_CurrentPatrolPoints == 0 && tribe->r_FollowTargetTribeId == 0 &&
                    tribe->r_AttackTargetUnitId == 0 && tribe->r_OrderCooldownTicks == 0 &&
                    tribe->r_ObjectiveTargetTileX == 0 && tribe->r_ObjectiveTargetTileY == 0 &&
                    (int)tribe->r_TribeStance == 0, "Reinforcement tribe already has orders.");
            var ids = new List<int>(Size);
            Require(tribes.GetUnits(Id, ids) && ids.Count == Size && new HashSet<int>(ids).SetEquals(members.Keys),
                "Reinforcement membership changed.");
            foreach (var playerUnit in selected)
                Require(!members.ContainsKey(playerUnit.UnitId), "Player selected a reinforcement.");
            var units = GameUnitManagerAPI.Instance;
            foreach (var member in members)
            {
                Require(units.TryGetUnitById(member.Key, out var unit) && unit != null &&
                    unit->r_AliveState == AliveState.IsAlive && unit->r_CurrentHealth > 0 &&
                    unit->r_GlobalId == member.Value && unit->r_ControllableForPlayerId == Player &&
                    (int)unit->r_UnitChimp == kind && unit->r_TribeId == Id &&
                    unit->r_TribeLeaderUnitId == leader && unit->r_UnitSelected == 0,
                    "Reinforcement identity, ownership or selection changed.");
                if (!idle) continue;
                // A native path can appear while all 40 soldiers
                // still occupy the entrance. Report the first conflicting
                // sample once, without retaining the unit or changing orders.
                if (unit->r_CurrentTilePositionX != 454 || unit->r_CurrentTilePositionY != 356 ||
                    unit->r_TargetTilePositionX != 0 || unit->r_TargetTilePositionY != 0 ||
                    unit->r_PathPlanLength != 0 || unit->r_AI_LastIssuedTribeCommand != 0 ||
                    unit->r_AttackMoveToTargetTileX != 0 || unit->r_AttackMoveToTargetTileY != 0 ||
                    unit->r_RangedAttackTargetUnitId != 0 || unit->r_AI_ContextTargetUnitId != 0 ||
                    unit->r_AI_ContextTargetBuildingTileId != 0)
                    throw new InvalidOperationException(
                        $"Reinforcement left its entry or received orders. slot={member.Key} kind={kind} " +
                        $"tile={unit->r_CurrentTilePositionX},{unit->r_CurrentTilePositionY} " +
                        $"target={unit->r_TargetTilePositionX},{unit->r_TargetTilePositionY} " +
                        $"path={unit->r_PathPlanLength} command={unit->r_AI_LastIssuedTribeCommand} " +
                        $"attackMove={unit->r_AttackMoveToTargetTileX},{unit->r_AttackMoveToTargetTileY} " +
                        $"ranged={unit->r_RangedAttackTargetUnitId} unit={unit->r_AI_ContextTargetUnitId} " +
                        $"building={unit->r_AI_ContextTargetBuildingTileId}");
            }
        }
    }
}
#endif
