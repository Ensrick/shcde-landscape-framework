using System;
using System.Collections.Generic;
using System.IO;
using LandscapeFramework.Core;

/// <summary>Pure ordering, identity, lifecycle and durable-handoff regressions; no native/game access.</summary>
static class CampaignChecks
{
    private static readonly string HashA = new('a', 64);
    private static readonly string HashB = new('b', 64);
    private static CampaignMap Map(string id) => new(id, "maps/" + id + ".map", HashA);
    private static CampaignDefinition Definition() => new("OriginalCampaign",
        new[] { Map("mission-10"), Map("mission-2"), Map("mission-1") }, HashB);

    private static void Reject<T>(Action action, Action<bool, string> check, string label) where T : Exception
    {
        try { action(); }
        catch (T) { check(true, label); return; }
        check(false, label);
    }

    internal static void Run(Action<bool, string> check)
    {
        Models(check);
        AdmissionAndDefeat(check);
        PersistenceAndRetry(check);
        RetirementAndRestore(check);
    }

    private static void Models(Action<bool, string> check)
    {
        foreach (string id in new[] { "", "../escape", "bad:name", "has space", ".hidden" })
            Reject<ArgumentException>(() => Map(id), check, "campaign rejects invalid mission identity");
        foreach (string path in new[] { "/absolute.map", "C:/absolute.map", "a/../escape.map", "a//b.map", "a\\b.map",
                                       "CON.map", "COM1/one.map", "a./b.map", "a /b.map", "stream.map:ads", "save.msv" })
            Reject<ArgumentException>(() => new CampaignMap("one", path, HashA), check, "campaign rejects nonportable/traversing map path");
        Reject<ArgumentException>(() => new CampaignMap("one", "one.map", HashA.ToUpperInvariant()), check, "campaign requires lowercase SHA-256");
        Reject<ArgumentException>(() => new CampaignDefinition("Original", Array.Empty<CampaignMap>(), HashA), check, "campaign requires explicit mission list");
        Reject<ArgumentException>(() => new CampaignDefinition("Original", new[] { Map("one"), Map("one") }, HashA), check, "campaign refuses duplicate mission IDs");
        Reject<ArgumentException>(() => new CampaignDefinition("Original", new[] { Map("one") }, "short"), check, "campaign fingerprint validated");
        var maps = new List<CampaignMap> { Map("mission-10"), Map("mission-2") };
        var definition = new CampaignDefinition("Original", maps, HashA);
        maps.Clear();
        check(definition.Maps.Count == 2 && definition.Maps[0].Id == "mission-10" && definition.Maps[1].Id == "mission-2",
              "campaign copies explicit order rather than sorting numeric names");
        Reject<NotSupportedException>(() => ((IList<CampaignMap>)definition.Maps).Clear(), check, "campaign map collection immutable");
        var completed = new List<string> { "mission-10" };
        var state = new CampaignProgressState("Original", HashA, completed);
        completed.Clear();
        check(state.CompletedMapIds.Count == 1, "progress snapshot copies caller collection");
        Reject<NotSupportedException>(() => ((IList<string>)state.CompletedMapIds).Clear(), check, "progress snapshot immutable");
        check(new CampaignMap("Unicode", "maps/Möbius.map", HashA).RelativeMapPath == "maps/Möbius.map", "portable map path spelling preserved");
        check(new CampaignDefinition("Repeat", new[] { new CampaignMap("first", "same.map", HashA), new CampaignMap("second", "same.map", HashA) }, HashB).Maps.Count == 2,
              "distinct explicit mission IDs may intentionally reuse a verified map");
    }

    private static void AdmissionAndDefeat(Action<bool, string> check)
    {
        var campaign = Definition();
        var progress = new CampaignProgress(campaign);
        var attempt = Guid.NewGuid();
        var initial = progress.State;
        check(!progress.TryAdmitAttempt(campaign.Maps[1], 7, attempt), "future map cannot bind");
        check(!progress.TryAdmitAttempt(new CampaignMap(campaign.Maps[0].Id, "different.map", HashA), 7, attempt), "wrong path cannot bind");
        check(!progress.TryAdmitAttempt(new CampaignMap(campaign.Maps[0].Id, campaign.Maps[0].RelativeMapPath, HashB), 7, attempt), "wrong map bytes cannot bind");
        Reject<ArgumentOutOfRangeException>(() => progress.TryAdmitAttempt(campaign.Maps[0], 0, attempt), check, "admission requires positive real session ID");
        Reject<ArgumentException>(() => progress.TryAdmitAttempt(campaign.Maps[0], 7, Guid.Empty), check, "admission requires attempt identity");
        check(!progress.HasActiveAttempt && ReferenceEquals(initial, progress.State), "refused admission preserves state");
        var equivalent = new CampaignMap(campaign.Maps[0].Id, campaign.Maps[0].RelativeMapPath, HashA);
        check(progress.TryAdmitAttempt(equivalent, 7, attempt), "equivalent exact admitted file descriptor binds");
        check(!progress.TryAdmitAttempt(equivalent, 7, attempt), "duplicate admission cannot replace active attempt");
        check(!progress.TryConsumeOutcome(8, attempt, CampaignOutcome.Victory), "different native session result ignored");
        check(!progress.TryConsumeOutcome(7, Guid.NewGuid(), CampaignOutcome.Victory), "different attempt result ignored");
        Reject<ArgumentOutOfRangeException>(() => progress.TryConsumeOutcome(7, attempt, (CampaignOutcome)99), check, "invalid outcome preserves bound state");
        check(progress.TryConsumeOutcome(7, attempt, CampaignOutcome.Defeat), "matching defeat consumed once");
        check(!progress.TryConsumeOutcome(7, attempt, CampaignOutcome.Victory), "later result from defeated attempt ignored");
        check(!progress.HasActiveAttempt && !progress.VictoryPending && ReferenceEquals(initial, progress.State), "defeat leaves mission locked and prefix unchanged");
        check(!progress.TryAdmitAttempt(equivalent, 7, attempt), "defeated identity cannot be rebound");
        check(progress.TryAdmitAttempt(equivalent, 7, Guid.NewGuid()), "fresh retry attempt binds same current map");
    }

    private static void PersistenceAndRetry(Action<bool, string> check)
    {
        var campaign = Definition();
        var progress = new CampaignProgress(campaign);
        var attempt = Guid.NewGuid();
        var initial = progress.State;
        check(progress.TryAdmitAttempt(campaign.Maps[0], 41, attempt), "victory fixture admitted");
        check(progress.TryConsumeOutcome(41, attempt, CampaignOutcome.Victory), "matching victory delivered once");
        check(progress.VictoryPending && progress.HasActiveAttempt && ReferenceEquals(initial, progress.State)
              && ReferenceEquals(progress.CurrentMap, campaign.Maps[0]), "victory does not unlock before persistence");
        check(!progress.TryConsumeOutcome(41, attempt, CampaignOutcome.Victory)
              && !progress.TryConsumeOutcome(41, attempt, CampaignOutcome.Defeat), "duplicate or contradictory terminal result cannot change pending victory");
        CampaignProgressState? proposal = null;
        int calls = 0;
        check(!progress.TryCommitVictory(next =>
        {
            calls++;
            proposal = next;
            check(next.CompletedMapIds.Count == 1 && next.CompletedMapIds[0] == campaign.Maps[0].Id,
                  "store receives proposed exact completed prefix");
            check(ReferenceEquals(progress.State, initial) && ReferenceEquals(progress.CurrentMap, campaign.Maps[0]),
                  "in-memory state stays locked while store is running");
            check(!progress.TryAdmitAttempt(campaign.Maps[0], 42, Guid.NewGuid())
                  && !progress.TryConsumeOutcome(41, attempt, CampaignOutcome.Victory)
                  && !progress.TryRetireAttempt(41, attempt)
                  && !progress.TryCommitVictory(_ => throw new Exception("Reentrant store must not run")),
                  "store callback cannot reenter progress mutation");
            return false;
        }), "false store result does not commit");
        check(calls == 1 && ReferenceEquals(progress.State, initial) && progress.VictoryPending,
              "failed store leaves state and pending victory retryable");
        var failure = new IOException("original store failure");
        try
        {
            progress.TryCommitVictory(next =>
            {
                check(ReferenceEquals(next, proposal), "retry receives identical immutable proposal");
                throw failure;
            });
            check(false, "throwing store propagated");
        }
        catch (IOException error) { check(ReferenceEquals(error, failure), "original store exception propagated"); }
        check(ReferenceEquals(progress.State, initial) && progress.VictoryPending && progress.HasActiveAttempt,
              "throwing store preserves locked state");
        check(!progress.TryRetireAttempt(41, attempt), "unload cannot discard delivered pending victory");
        check(progress.TryCommitVictory(next =>
        {
            check(ReferenceEquals(next, proposal), "durable retry commits same proposal");
            check(progress.State.CompletedMapIds.Count == 0, "store commits before in-memory advance");
            return true;
        }), "durable store success commits");
        check(ReferenceEquals(progress.State, proposal) && progress.State.CompletedMapIds.Count == 1
              && ReferenceEquals(progress.CurrentMap, campaign.Maps[1]) && !progress.HasActiveAttempt && !progress.VictoryPending,
              "successful commit unlocks exactly next explicit mission");
        check(!progress.TryCommitVictory(_ => throw new Exception("Duplicate store must not run")), "duplicate commit cannot advance again");
        check(!progress.TryAdmitAttempt(campaign.Maps[1], 41, attempt), "committed attempt cannot be reused for next mission");
        check(!progress.TryConsumeOutcome(41, attempt, CampaignOutcome.Victory), "late prior-session victory cannot progress next mission");
    }

    private static void RetirementAndRestore(Action<bool, string> check)
    {
        var campaign = Definition();
        var progress = new CampaignProgress(campaign);
        var attempt = Guid.NewGuid();
        check(progress.TryAdmitAttempt(campaign.Maps[0], 71, attempt), "retirement fixture admitted");
        check(!progress.TryRetireAttempt(72, attempt), "unrelated unload does not retire attempt");
        check(progress.TryRetireAttempt(71, attempt) && !progress.HasActiveAttempt && progress.State.CompletedMapIds.Count == 0,
              "matching unload retires unresolved attempt without progress");
        check(!progress.TryRetireAttempt(71, attempt) && !progress.TryConsumeOutcome(71, attempt, CampaignOutcome.Victory),
              "retired attempt results and duplicate retirement ignored");
        check(!progress.TryAdmitAttempt(campaign.Maps[0], 71, attempt), "retired identity cannot bind again");
        Reject<ArgumentException>(() => new CampaignProgress(campaign, new CampaignProgressState(campaign.Id, HashA, Array.Empty<string>())), check, "changed manifest fingerprint cannot restore");
        Reject<ArgumentException>(() => new CampaignProgress(campaign, new CampaignProgressState("Other", HashB, Array.Empty<string>())), check, "different campaign cannot restore");
        Reject<ArgumentException>(() => new CampaignProgress(campaign, new CampaignProgressState(campaign.Id, HashB, new[] { campaign.Maps[1].Id })), check, "out-of-order completed mission cannot restore");
        var restored = new CampaignProgress(campaign, new CampaignProgressState(campaign.Id, HashB, new[] { campaign.Maps[0].Id }));
        check(ReferenceEquals(restored.CurrentMap, campaign.Maps[1]) && !restored.HasActiveAttempt, "restore unlocks only exact next map with no persisted native binding");
        for (int i = 1; i < campaign.Maps.Count; i++)
        {
            var id = Guid.NewGuid();
            check(restored.TryAdmitAttempt(campaign.Maps[i], 100 + i, id), "remaining explicit mission admitted");
            check(restored.TryConsumeOutcome(100 + i, id, CampaignOutcome.Victory), "remaining explicit victory consumed");
            check(restored.TryCommitVictory(_ => true), "remaining explicit progress durably committed");
        }
        check(restored.CurrentMap == null && restored.State.CompletedMapIds.Count == campaign.Maps.Count,
              "campaign completes after exactly all ordered missions");
        check(!restored.TryAdmitAttempt(campaign.Maps[0], 200, Guid.NewGuid())
              && !restored.TryCommitVictory(_ => throw new Exception("Complete campaign must not store")),
              "completed campaign refuses further attempts and advancement");
    }
}
