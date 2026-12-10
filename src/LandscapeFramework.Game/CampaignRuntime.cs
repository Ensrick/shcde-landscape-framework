using System;
using System.IO;
using System.Threading;
using APIShared;
using APIShared.Presentation;
using BepInEx;
using BepInEx.Logging;
using LandscapeFramework.Core;

namespace LandscapeFramework.Game;

/// <summary>Starts the next unlocked original invasion from a local campaign manifest.</summary>
public static class ImportedCampaigns
{
    /// <summary>Call from the standalone front end on Unity. The game presents its normal invasion briefing.</summary>
    public static bool TryContinue(string manifestPath, string profileId, out string reason)
    {
        var runtime = FrameworkPlugin.Campaigns;
        if (runtime != null) return runtime.TryContinue(manifestPath, profileId, out reason);
        reason = "The imported campaign service is unavailable.";
        return false;
    }

    /// <summary>Retry a pending victory's profile write on Unity.</summary>
    public static bool TrySavePendingVictory(out string reason)
    {
        var runtime = FrameworkPlugin.Campaigns;
        if (runtime != null) return runtime.TrySavePendingVictory(out reason);
        reason = "The imported campaign service is unavailable.";
        return false;
    }
}

internal sealed class CampaignRuntime
{
    private sealed class CampaignMissionRequest
    {
        internal CampaignMissionRequest(CampaignProfileFiles files, string profileId,
            CampaignProgressState? previous, CampaignProgress progress, CampaignMap map, string file)
        {
            Files = files;
            ProfileId = profileId;
            Previous = previous;
            Progress = progress;
            Map = map;
            File = file;
        }

        internal readonly CampaignProfileFiles Files;
        internal readonly string ProfileId;
        internal readonly CampaignProgress Progress;
        internal readonly CampaignMap Map;
        internal readonly string File;
        internal readonly Guid Attempt = Guid.NewGuid();
        internal CampaignProgressState? Previous;
        internal long SessionId;
        // Start notifications can run inside a stock load which later fails.
        // These receipts are provisional until the launcher returns success.
        internal MissionContext? StartReceipt;
        internal bool StartRetired;
        internal GameData.Scenarios? DeferredScenario;
        internal int DeferredResult;
    }

    private readonly ManualLogSource log;
    private readonly CampaignInvasionLauncher launcher;
    private readonly string profileDirectory;
    private readonly int unityThread;
    private readonly IMissionLifecycleCapability lifecycle;
    private CampaignMissionRequest? launching;
    private CampaignMissionRequest? current;

    internal CampaignRuntime(ManualLogSource log, SynchronizationContext context, string profileDirectory)
    {
        this.log = log;
        this.profileDirectory = profileDirectory;
        unityThread = Thread.CurrentThread.ManagedThreadId;
        launcher = new CampaignInvasionLauncher(context);
        var api = ApiShared.ForMod(FrameworkPlugin.Guid);
        if (!api.TryGetMissionLifecycle(out lifecycle, out var diagnostic))
            throw new InvalidOperationException("Campaign mission lifecycle is unavailable: " + diagnostic.Reason);
        if (!lifecycle.TryRegisterObserver("imported-campaign", OnMissionStart, OnMissionEnd, null, out diagnostic))
            throw new InvalidOperationException("Campaign mission observation failed: " + diagnostic.Reason);
        if (!MissionOverEvents.TryRegister(MissionOverOperation.State, FrameworkPlugin.Guid, "imported-campaign",
                null, OnMissionResult, out var reason))
            throw new InvalidOperationException("Campaign result observation failed: " + reason);
    }

    private bool OnUnity() => Thread.CurrentThread.ManagedThreadId == unityThread;

    internal bool ReadyForStartup(out bool occupied)
    {
        if (!OnUnity()) throw new InvalidOperationException("Check campaign startup readiness on Unity.");
        occupied = lifecycle.Current != null || launching != null || current?.Progress.VictoryPending == true;
        return !occupied && launcher.ReadyForStartup();
    }

    internal bool TryContinue(string manifestPath, string profileId, out string reason)
    {
        if (!OnUnity() || lifecycle.Current != null || launching != null)
        {
            reason = "Continue a campaign from the standalone front end on Unity.";
            return false;
        }
        if (current?.Progress.VictoryPending == true)
        {
            reason = "Save the pending campaign victory before continuing.";
            return false;
        }
        try { return Continue(manifestPath, profileId, out reason); }
        catch (Exception error)
        {
            reason = error.Message;
            log.LogWarning("Campaign could not start: " + reason);
            return false;
        }
        finally { launching = null; }
    }

    private bool Continue(string manifestPath, string profileId, out string reason)
    {
        var files = CampaignProfileFiles.Open(manifestPath, profileDirectory, Paths.GameRootPath);
        var previous = files.LoadProgress(profileId);
        var progress = new CampaignProgress(files.Definition, previous);
        var map = progress.CurrentMap;
        if (map == null)
        {
            reason = "This campaign is complete.";
            return false;
        }
        CampaignMissionRequest? request = null;
        bool admitted = false;
        try
        {
            // Hold the exact hashed input through the stock loader. Complete
            // disposal before admission, so any I/O failure still refuses cleanly.
            using (var input = files.OpenVerifiedMap(map))
            {
                request = new CampaignMissionRequest(files, profileId, previous, progress, map, input.Name);
                launching = request;
                if (!launcher.TryStart(request.File, out reason)) return false;
            }
            var receipt = request.StartReceipt;
            if (receipt == null || request.StartRetired || !ReferenceEquals(lifecycle.Current, receipt)
                || !request.Progress.TryAdmitAttempt(request.Map, receipt.SessionId, request.Attempt))
            {
                reason = "The game did not retain the requested invasion's confirmed managed session.";
                return false;
            }
            request.SessionId = receipt.SessionId;
            current = request;
            admitted = true;
            // Admission is now committed. As with an isolated lifecycle observer,
            // a diagnostic/result delivery error must not report a failed start
            // after publishing the admitted request. Pending saves remain retryable.
            try { log.LogInfo("LF_CAMPAIGN admitted mission=" + request.Map.Id + " session=" + request.SessionId); }
            catch { } // diagnostics cannot suppress a genuine deferred outcome
            try
            {
                if (request.DeferredScenario != null)
                    ConsumeResult(request, request.DeferredScenario, request.DeferredResult);
            }
            catch (Exception error)
            {
                try { log.LogError("Campaign post-admission observation failed: " + error.Message); }
                catch { } // do not let a logging listener change the committed start result
            }
            reason = "";
            return true;
        }
        finally
        {
            if (request != null)
            {
                request.DeferredScenario = null;
                request.DeferredResult = 0;
                if (!admitted)
                {
                    request.StartRetired = true;
                    request.StartReceipt = null;
                }
            }
        }
    }

    private void OnMissionStart(MissionLifecycleNotification notification)
    {
        var candidate = launching;
        var mission = notification.Context;
        if (!OnUnity() || candidate == null || candidate.StartRetired || notification.IsReplay
            || mission.SessionId <= 0 || mission.IsEditor || mission.IsSave
            || mission.MapType != MissionMapType.Invasion || string.IsNullOrEmpty(mission.FilePath) ||
            !string.Equals(Path.GetFullPath(mission.FilePath), candidate.File, StringComparison.OrdinalIgnoreCase))
            return;
        // Latch the FIRST matching receipt even if an earlier observer already
        // replaced it. Skipping that stale notice could wrongly bind a later
        // same-path replacement to this request. Never admit in the callback.
        if (candidate.StartReceipt == null) candidate.StartReceipt = mission;
        if (!ReferenceEquals(candidate.StartReceipt, mission) || !ReferenceEquals(lifecycle.Current, mission))
            candidate.StartRetired = true;
    }

    private void OnMissionEnd(MissionLifecycleNotification notification)
    {
        if (!OnUnity()) return;
        var provisional = launching;
        if (provisional?.StartReceipt?.SessionId == notification.Context.SessionId)
        {
            provisional.StartRetired = true;
            provisional.DeferredScenario = null;
            provisional.DeferredResult = 0;
        }
        var mission = current;
        if (mission == null || mission.SessionId != notification.Context.SessionId) return;
        mission.Progress.TryRetireAttempt(mission.SessionId, mission.Attempt);
        if (!mission.Progress.VictoryPending) current = null;
    }

    private void OnMissionResult(MissionOverPostEventArgs observation)
    {
        if (!OnUnity()) return;
        var provisional = launching;
        var mission = provisional != null && !provisional.StartRetired && provisional.StartReceipt != null
            && ReferenceEquals(lifecycle.Current, provisional.StartReceipt) ? provisional : current;
        if (mission == null || !ReferenceEquals(lifecycle.Current, mission.StartReceipt) ||
            !observation.OriginalCompleted || observation.OriginalResult <= 0 ||
            observation.OriginalResult != observation.Result ||
            observation.Receiver is not GameData.Scenarios scenario ||
            !ReferenceEquals(scenario, GameData.scenario) ||
            scenario.getGameOverState() != observation.OriginalResult)
            return;

        if (!ReferenceEquals(current, mission))
        {
            // A genuine synchronous terminal callback may precede launcher return.
            // Retain only the first validated result, with no progress or file write.
            if (mission.DeferredScenario == null)
            {
                mission.DeferredScenario = scenario;
                mission.DeferredResult = observation.OriginalResult;
            }
            return;
        }
        ConsumeResult(mission, scenario, observation.OriginalResult);
    }

    private void ConsumeResult(CampaignMissionRequest mission, GameData.Scenarios scenario, int result)
    {
        // Revalidate a staged result after the stock call returns: a later end,
        // replacement or scenario change must not turn old evidence into a win.
        if (!ReferenceEquals(current, mission) || !ReferenceEquals(lifecycle.Current, mission.StartReceipt)
            || lifecycle.Current?.SessionId != mission.SessionId || !ReferenceEquals(scenario, GameData.scenario)
            || result <= 0 || scenario.getGameOverState() != result) return;
        var outcome = result == 1 ? CampaignOutcome.Victory : CampaignOutcome.Defeat;
        if (!mission.Progress.TryConsumeOutcome(mission.SessionId, mission.Attempt, outcome)) return;
        try { log.LogInfo("LF_CAMPAIGN outcome mission=" + mission.Map.Id + " state=" + result); }
        catch { } // a listener cannot prevent the already-delivered victory's save
        if (outcome == CampaignOutcome.Victory && !TrySavePendingVictory(out string reason))
            log.LogError("Campaign victory is waiting for a profile write: " + reason);
    }

    internal bool TrySavePendingVictory(out string reason)
    {
        var mission = current;
        if (!OnUnity() || mission == null || !mission.Progress.VictoryPending)
        {
            reason = "No campaign victory is waiting to be saved on this thread.";
            return false;
        }
        string failure = "";
        bool saved = mission.Progress.TryCommitVictory(next =>
        {
            try
            {
                mission.Files.SaveProgress(mission.ProfileId, mission.Previous, next);
                mission.Previous = next;
                return true;
            }
            catch (Exception error)
            {
                failure = error.Message;
                return false;
            }
        });
        reason = saved ? "" : failure;
        if (saved)
        {
            try { log.LogInfo("LF_CAMPAIGN persisted mission=" + mission.Map.Id); }
            catch { } // persistence succeeded; finish the matching-session cleanup
            if (lifecycle.Current?.SessionId != mission.SessionId) current = null;
        }
        return saved;
    }
}
