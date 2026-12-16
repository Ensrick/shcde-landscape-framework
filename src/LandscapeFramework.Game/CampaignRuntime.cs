using System;
using System.IO;
using System.Threading;
using APIShared;
using APIShared.GameModes;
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

internal sealed partial class CampaignRuntime
{
    // Compiled out of ordinary builds. Trial observers may only follow an
    // admitted attempt, and never have authority to write campaign progress.
    partial void ObserveDelivery(CampaignMissionRequest request);
    partial void RetireDelivery(CampaignMissionRequest request);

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
        // One read lease follows the actual map session, independently of whether
        // this map can still advance campaign progress (completed replay cannot).
        internal FileStream? VerifiedInput;
        internal byte[]? SaveMarker;
        // One native load only. Never transfer a payment witness to Restart.
        internal byte[]? PendingDelivery;
        internal long ExpectedRestartSession, RestartSourceSession;
    }

    private readonly ManualLogSource log;
    private readonly CampaignInvasionLauncher launcher;
    private readonly string profileDirectory;
    private readonly int unityThread;
    private readonly IMissionLifecycleCapability lifecycle;
    private readonly CampaignSaveResume? saveResume;
    private CampaignMissionRequest? launching;
    private CampaignMissionRequest? current;
    private CampaignMissionRequest? retainedMap;
    private CampaignMissionRequest? restarting;

    internal CampaignRuntime(ManualLogSource log, SynchronizationContext context, string profileDirectory)
    {
        this.log = log;
        this.profileDirectory = profileDirectory;
        unityThread = Thread.CurrentThread.ManagedThreadId;
        launcher = new CampaignInvasionLauncher(context);
        var api = ApiShared.ForMod(FrameworkPlugin.Guid);
        if (!api.TryGetMissionLifecycle(out lifecycle, out var diagnostic))
            throw new InvalidOperationException("Campaign mission lifecycle is unavailable: " + diagnostic.Reason);
        if (!lifecycle.TryRegisterObserver("imported-campaign", OnMissionStart, OnMissionEnd, OnMissionInitializing, out diagnostic))
            throw new InvalidOperationException("Campaign mission observation failed: " + diagnostic.Reason);
        if (!MissionOverEvents.TryRegister(MissionOverOperation.State, FrameworkPlugin.Guid, "imported-campaign",
                null, OnMissionResult, out var reason))
            throw new InvalidOperationException("Campaign result observation failed: " + reason);
        try
        {
            var resume = new CampaignSaveResume(lifecycle, ReadActiveSaveMarker);
#if ALE_DELIVERY_PILOT
            resume.ReadPending = ReadPendingDelivery;
#endif
            if (resume.TryRegister(FrameworkPlugin.Guid, out reason)) saveResume = resume;
            else ReportSaveResume("Campaign save resume unavailable: " + reason);
        }
        catch (Exception error) { ReportSaveResume("Campaign save resume unavailable: " + error.Message); }
    }

    private bool OnUnity() => Thread.CurrentThread.ManagedThreadId == unityThread;

    // Diagnostic readback only, called by the explicit runner-owned batch test.
    // A retained file for a completed/pending replay is NOT an admitted attempt.
    internal bool TryReadAdmittedAttempt(long sessionId, out Guid attempt, out bool active)
    {
        attempt = Guid.Empty;
        active = false;
        var mission = current;
        if (!OnUnity() || mission == null || mission.SessionId != sessionId || sessionId <= 0
            || !ReferenceEquals(retainedMap, mission) || !ReferenceEquals(lifecycle.Current, mission.StartReceipt)
            || mission.StartRetired || mission.VerifiedInput?.CanRead != true) return false;
        attempt = mission.Attempt;
        active = mission.Progress.HasActiveAttempt;
        return true;
    }

    internal bool ReadyForStartup(out bool occupied)
    {
        if (!OnUnity()) throw new InvalidOperationException("Check campaign startup readiness on Unity.");
        occupied = lifecycle.Current != null || launching != null || restarting != null || retainedMap != null
            || current?.Progress.VictoryPending == true;
        return !occupied && launcher.ReadyForStartup();
    }

    internal bool TryContinue(string manifestPath, string profileId, out string reason)
    {
        if (!OnUnity() || lifecycle.Current != null || launching != null || restarting != null || retainedMap != null)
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
        // Ownership passes to the admitted native session; failures close it.
        // FileShare.Read in OpenVerifiedMap excludes writes/replacement on Windows.
        var input = files.OpenVerifiedMap(map);
        CampaignMissionRequest? request = null;
        bool admitted = false;
        try
        {
            request = new CampaignMissionRequest(files, profileId, previous, progress, map, input.Name)
                { VerifiedInput = input };
            launching = request;
            if (!launcher.TryStart(request.File, out reason)) return false;
            var receipt = request.StartReceipt;
            if (receipt == null || request.StartRetired || !ReferenceEquals(lifecycle.Current, receipt)
                || !request.Progress.TryAdmitAttempt(request.Map, receipt.SessionId, request.Attempt))
            {
                reason = "The game did not retain the requested invasion's confirmed managed session.";
                return false;
            }
            request.SessionId = receipt.SessionId;
            retainedMap = current = request;
            admitted = true;
            ObserveAdmission(request);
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
                    request.VerifiedInput = null;
                }
            }
            if (!admitted) input.Dispose();
        }
    }

    private void ObserveAdmission(CampaignMissionRequest request)
    {
        if (saveResume != null && request.SaveMarker == null && request.Progress.HasActiveAttempt
            && ReferenceEquals(lifecycle.Current, request.StartReceipt))
        {
            try
            {
                var binding = request.Files.PrepareSaveBinding(request.ProfileId);
                request.SaveMarker = CampaignSaveMarker.Create(binding, request.Previous, request.Map).Encode();
            }
            catch (Exception error) { ReportSaveResume("Campaign save binding unavailable: " + error.Message); }
        }
        // Admission is committed. A diagnostic listener cannot turn it into a
        // failed start or suppress delivery of a validated synchronous outcome.
        try { log.LogInfo("LF_CAMPAIGN admitted mission=" + request.Map.Id + " session=" + request.SessionId); }
        catch { }
        try
        {
            if (request.DeferredScenario != null)
                ConsumeResult(request, request.DeferredScenario, request.DeferredResult);
        }
        catch (Exception error)
        {
            try { log.LogError("Campaign post-admission observation failed: " + error.Message); }
            catch { }
        }
        finally { request.DeferredScenario = null; request.DeferredResult = 0; }
        if (request.Progress.HasActiveAttempt) ObserveDelivery(request);
    }

    private void OnMissionInitializing(MissionLifecycleNotification notification) => saveResume?.OnInitializing(notification);

    private void OnMissionStart(MissionLifecycleNotification notification)
    {
        if (!OnUnity()) return;
        byte[]? pending = null;
        var saved = saveResume?.TakeReady(notification, out pending);
        if (launching == null && restarting != null)
        {
            AdoptRestart(notification);
            return;
        }
        var candidate = launching;
        var mission = notification.Context;
        if (candidate == null)
        {
            if (saved != null) AdoptSave(mission, saved, pending);
            return;
        }
        if (candidate.StartRetired || notification.IsReplay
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
        saveResume?.Retire(notification.Context.SessionId);
        var pendingRestart = restarting;
        if (pendingRestart?.ExpectedRestartSession == notification.Context.SessionId)
        {
            restarting = null;
            ReleaseMap(pendingRestart);
        }
        var source = retainedMap;
        if (source?.SessionId == notification.Context.SessionId)
        {
            retainedMap = null;
            var replacement = notification.ReplacementContext;
            try
            {
                if (notification.EndReason == MissionEndReason.Replaced && replacement != null
                    && replacement.IsRestart && replacement.RestartedFromSessionId == source.SessionId
                    && replacement.SessionId > source.SessionId && MatchesMapPath(source, replacement)
                    // ReplacementContext precedes the native load. Its subtype
                    // can be Unknown until the ready notification confirms Invasion.
                    && replacement.MapType is MissionMapType.Unknown or MissionMapType.Invasion
                    && source.VerifiedInput?.CanRead == true && restarting == null)
                {
                    restarting = new CampaignMissionRequest(source.Files, source.ProfileId, source.Previous,
                        source.Progress, source.Map, source.File) {
                        VerifiedInput = source.VerifiedInput,
                        SaveMarker = source.SaveMarker,
                        ExpectedRestartSession = replacement.SessionId,
                        RestartSourceSession = source.SessionId
                    };
                    source.VerifiedInput = null; // transfer before the source is retired
                }
            }
            finally { ReleaseMap(source); }
        }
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

    private byte[]? ReadActiveSaveMarker(MissionContext mission)
    {
        var request = current;
        return request != null && request.SaveMarker != null && !request.StartRetired && request.VerifiedInput?.CanRead == true
            && ReferenceEquals(request, retainedMap) && ReferenceEquals(mission, request.StartReceipt)
            && mission.MapType == MissionMapType.Invasion && mission.Mode.Kind == GameModeKind.StandaloneMission
            && mission.LocalPlayerId == 1 && !mission.IsEditor && !mission.Mode.IsRealMultiplayer
            && request.Progress.HasActiveAttempt && !request.Progress.VictoryPending
            && GameData.scenario?.getGameOverState() == 0 ? request.SaveMarker : null;
    }

    private bool MayAdoptSave(MissionContext mission) =>
        ReferenceEquals(lifecycle.Current, mission) && launching == null && restarting == null
        && retainedMap == null && current == null && GameData.scenario?.getGameOverState() == 0;

    private void AdoptSave(MissionContext mission, CampaignSaveMarker marker, byte[]? pending)
    {
        if (!MayAdoptSave(mission)) return;
        // ManagedReady follows the exact native load. Resolve the local binding
        // here so archive callbacks never open a manifest, profile or source map.
        try
        {
            var files = CampaignProfileFiles.OpenForSave(marker, profileDirectory, Paths.GameRootPath, out var binding);
            if (files == null || binding == null)
            {
                ReportSaveResume("Loaded campaign save has no matching local campaign binding.");
                return;
            }
            var prior = files.LoadProgress(binding.ProfileId);
            var progress = new CampaignProgress(files.Definition, prior);
            var map = progress.CurrentMap;
            if (map == null || !marker.Matches(progress, prior))
            {
                ReportSaveResume("Loaded campaign save no longer matches its profile's active mission.");
                return;
            }
            var input = files.OpenVerifiedMap(map);
            bool admitted = false;
            try
            {
                var request = new CampaignMissionRequest(files, binding.ProfileId, prior, progress, map, input.Name) {
                    VerifiedInput = input, SaveMarker = marker.Encode(), StartReceipt = mission, SessionId = mission.SessionId,
                    PendingDelivery = pending
                };
                if (!MayAdoptSave(mission) || !progress.TryAdmitAttempt(map, mission.SessionId, request.Attempt))
                    return;
                retainedMap = current = request;
                admitted = true;
                ObserveAdmission(request);
            }
            finally { if (!admitted) input.Dispose(); }
        }
        catch (Exception error) { ReportSaveResume("Loaded campaign save remains playable without campaign progress: " + error.Message); }
    }

    private void ReportSaveResume(string message)
    {
        try { log.LogWarning(message); }
        catch { }
    }

    private static bool MatchesMapPath(CampaignMissionRequest request, MissionContext mission)
    {
        if (mission.IsEditor || mission.IsSave || string.IsNullOrEmpty(mission.FilePath)) return false;
        try { return string.Equals(Path.GetFullPath(mission.FilePath), request.File, StringComparison.OrdinalIgnoreCase); }
        catch (ArgumentException) { return false; }
        catch (NotSupportedException) { return false; }
        catch (PathTooLongException) { return false; }
    }

    private bool MatchesRestart(CampaignMissionRequest request, MissionContext mission) =>
        mission.SessionId == request.ExpectedRestartSession && mission.IsRestart
        && mission.RestartedFromSessionId == request.RestartSourceSession
        && mission.MapType == MissionMapType.Invasion && MatchesMapPath(request, mission)
        && request.VerifiedInput?.CanRead == true;

    private void AdoptRestart(MissionLifecycleNotification notification)
    {
        var request = restarting!;
        var mission = notification.Context;
        if (notification.IsReplay || mission.SessionId != request.ExpectedRestartSession) return;
        restarting = null;
        if (request.StartRetired || !ReferenceEquals(lifecycle.Current, mission) || !MatchesRestart(request, mission)
            || (request.StartReceipt != null && !ReferenceEquals(request.StartReceipt, mission)))
        { ReleaseMap(request); return; }
        // Ready is published only after the complete stock confirmation action
        // returned successfully. Keep the file even for a completed-map replay.
        request.StartReceipt = mission;
        request.SessionId = mission.SessionId;
        retainedMap = request;
        if (request.Progress.TryAdmitAttempt(request.Map, mission.SessionId, request.Attempt))
        {
            current = request;
            ObserveAdmission(request);
        }
        else
        {
            // A pending victory keeps its original save/CAS owner. A completed
            // map is still playable through stock Restart, but earns no new step.
            request.DeferredScenario = null;
            request.DeferredResult = 0;
        }
    }

    private void ReleaseMap(CampaignMissionRequest request)
    {
        RetireDelivery(request);
        var input = request.VerifiedInput;
        request.VerifiedInput = null;
        request.StartRetired = true;
        request.DeferredScenario = null;
        request.DeferredResult = 0;
        try { input?.Dispose(); }
        catch (Exception error)
        {
            try { log.LogWarning("Campaign map read lease could not close: " + error.Message); }
            catch { }
        }
    }

    private void OnMissionResult(MissionOverPostEventArgs observation)
    {
        if (!OnUnity()) return;
        var provisional = launching ?? restarting;
        // Another start observer can observe a genuine terminal result before
        // our queued Start callback. Current already proves managed readiness.
        var ready = lifecycle.Current;
        if (provisional == restarting && provisional != null && !provisional.StartRetired
            && provisional.StartReceipt == null && ready != null && MatchesRestart(provisional, ready))
            provisional.StartReceipt = ready;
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
        RetireDelivery(mission);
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
