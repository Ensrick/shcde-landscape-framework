using System;
using System.IO;
using System.Threading;
using APIShared;
using APIShared.GameModes;
using APIShared.Savegames;

namespace LandscapeFramework.Game;

// Optional stock save transport. Pending archive state is owned by one Unity
// load operation, and the save frame is confined to its synchronous caller.
internal sealed partial class CampaignSaveResume
{
    private const string Observer = "imported-campaign-save-resume";
    private const string SaveEntry = "resume";
    private readonly IMissionLifecycleCapability lifecycle;
    private readonly Func<MissionContext, byte[]?> readActiveMarker;
    private readonly int unityThread = Thread.CurrentThread.ManagedThreadId;
    private bool enabled;
    private LoadWindow? loading;
    private MissionContext? loadedMarkerMission;
    [ThreadStatic] private static SaveFrame? activeSave;

    // The private mission8 build extends this transport. All four calls
    // compile away in the standard build, which retains its version 1 reader.
    partial void FreezePending(SaveFrame frame);
    partial void WritePending(VersionedSaveWriter writer, SaveFrame frame);
    partial void LoadPending(VersionedSaveLoad load, LoadWindow? window);
    partial void VerifyPending(MissionContext mission, LoadWindow window);

    internal CampaignSaveResume(IMissionLifecycleCapability lifecycle, Func<MissionContext, byte[]?> readActiveMarker)
    { this.lifecycle = lifecycle; this.readActiveMarker = readActiveMarker; }

    internal bool TryRegister(string owner, out string reason)
    {
#if ALE_DELIVERY_PILOT
        var registration = new VersionedSaveDataRegistration(owner, "LF_ImportedCampaignResume", 2, 1,
            new[] { SaveEntry, PendingEntry }, Capture, OnArchiveLoaded) { Scope = VersionedSaveScope.SaveGames };
#else
        var registration = new VersionedSaveDataRegistration(owner, "LF_ImportedCampaignResume", 1, 1,
            new[] { SaveEntry }, Capture, OnArchiveLoaded) { Scope = VersionedSaveScope.SaveGames };
#endif
        if (!VersionedSaveData.TryRegister(registration, out _, out reason) ||
            !ManagedSaveEvents.TryRegister(owner, Observer, BeginSave, EndSave, out reason))
            return false;
        enabled = true;
        return true;
    }

    private bool OnUnity() => Thread.CurrentThread.ManagedThreadId == unityThread;

    private object? BeginSave(ManagedSaveCall call)
    {
        if (!enabled || !OnUnity()) return null;
        var parent = activeSave;
        var mission = lifecycle.Current;
        byte[]? marker = mission != null && !call.MapSave ? readActiveMarker(mission) : null;
        bool removeMarker = mission != null && !call.MapSave && marker == null
            && ReferenceEquals(loadedMarkerMission, mission);
        string? path = marker != null || removeMarker ? SavePath(call.Path) : null;
        if (path == null && parent == null) return null;
        // A nested call has its own frame even if it cannot capture a marker.
        var frame = activeSave = new SaveFrame(this, parent, mission, path, marker, removeMarker);
        FreezePending(frame);
        return frame;
    }

    private void EndSave(ManagedSaveCompletion completion, object? state)
    {
        if (state is SaveFrame frame && ReferenceEquals(activeSave, frame)) activeSave = frame.Parent;
    }

    private bool Capture(VersionedSaveWriter writer)
    {
        var frame = activeSave;
        if (!enabled || frame == null || !ReferenceEquals(frame.Owner, this)
            || !writer.IsSaveFile || writer.IsMapEditorSave || !ReferenceEquals(lifecycle.Current, frame.Mission)
            || !SamePath(frame.Path, SavePath(writer.FilePath))) return false;
        WritePending(writer, frame);
        if (frame.Marker != null)
        {
            writer.Write(SaveEntry, frame.Marker);
            return true;
        }
        // APIShared keeps existing data on a false return. Omit our known
        // entry from a successful capture only for its exact restored world.
        return frame.RemoveMarker && ReferenceEquals(loadedMarkerMission, frame.Mission);
    }

    internal void OnInitializing(MissionLifecycleNotification note)
    {
        if (!enabled || !OnUnity()) return;
        var mission = note.Context;
        var window = loading;
        if (note.Phase == MissionInitializationPhase.BeforeLoad)
        {
            if (window != null && window.Session == mission.SessionId)
            {
                window.Invalid = true;
                return;
            }
            string? path = IsLocalSave(mission) ? SavePath(mission.FilePath) : null;
            loading = path == null ? null : new LoadWindow(mission.SessionId, path);
        }
        else if (note.Phase == MissionInitializationPhase.NativeLoaded && window != null && window.Session == mission.SessionId)
        {
            if (window.NativeReady || !window.ArchiveSeen || !IsInvasionSave(mission)
                || !SamePath(window.Path, SavePath(mission.FilePath))) window.Invalid = true;
            VerifyPending(mission, window);
            window.NativeReady = true;
        }
    }

    private void OnArchiveLoaded(VersionedSaveLoad load)
    {
        if (!enabled || !OnUnity()) return;
        var window = loading;
        if (window == null || load.MissionSessionId != window.Session)
        {
            LoadPending(load, null);
            return;
        }
        if (window.ArchiveSeen || window.NativeReady || !SamePath(window.Path, SavePath(load.FilePath)))
            window.Invalid = true;
        window.ArchiveSeen = true;
        LoadPending(load, window);
        if (window.Invalid || load.Source != VersionedSaveLoadSource.SaveGame ||
            load.Status != VersionedSaveLoadStatus.Restored || !load.Entries.TryGetValue(SaveEntry, out var bytes)) return;
#if ALE_DELIVERY_PILOT
        if (load.RecordVersion != 1 && load.RecordVersion != 2) return;
#else
        if (load.RecordVersion != 1) return;
#endif
        window.Marker = CampaignSaveMarker.Read(bytes);
    }

    internal CampaignSaveMarker? TakeReady(MissionLifecycleNotification note, out byte[]? pending)
    {
        pending = null;
        var window = loading;
        var mission = note.Context;
        if (!enabled || !OnUnity() || window == null || window.Session != mission.SessionId || note.IsReplay)
            return null;
        loading = null;
        if (window.Invalid || !window.ArchiveSeen || !window.NativeReady || window.Marker == null || !IsInvasionSave(mission)
            || !ReferenceEquals(lifecycle.Current, mission) || !SamePath(window.Path, SavePath(mission.FilePath)))
            return null;
        // Archive ownership is independent of whether profile adoption succeeds.
        loadedMarkerMission = mission;
        pending = window.Pending;
        return window.Marker;
    }

    internal void Retire(long session)
    {
        if (loading?.Session == session) loading = null;
        if (loadedMarkerMission?.SessionId == session) loadedMarkerMission = null;
    }

    private static bool IsLocalSave(MissionContext mission) =>
        mission.SessionId > 0 && mission.IsSave && !mission.IsEditor && !mission.Mode.IsRealMultiplayer
        && mission.StartKind == MissionStartKind.LoadedSave && mission.Mode.Kind == GameModeKind.StandaloneMission;

    private static bool IsInvasionSave(MissionContext mission) =>
        IsLocalSave(mission) && mission.MapType == MissionMapType.Invasion && mission.LocalPlayerId == 1;

    private static bool SamePath(string? left, string? right) =>
        left != null && right != null && string.Equals(left, right, StringComparison.OrdinalIgnoreCase);

    private static string? SavePath(string? path)
    {
        if (path == null || path.Length == 0) return null;
        try
        {
            string full = Path.GetFullPath(path);
            return Path.IsPathRooted(path) && !full.StartsWith(@"\\", StringComparison.Ordinal)
                && full.IndexOf(':', 2) < 0
                && string.Equals(full, path.Replace('/', Path.DirectorySeparatorChar), StringComparison.OrdinalIgnoreCase)
                && string.Equals(Path.GetExtension(full), ".sav", StringComparison.OrdinalIgnoreCase) ? full : null;
        }
        catch (ArgumentException) { return null; }
        catch (NotSupportedException) { return null; }
        catch (PathTooLongException) { return null; }
    }

    private sealed partial class SaveFrame
    {
        internal readonly CampaignSaveResume Owner;
        internal readonly SaveFrame? Parent;
        internal readonly MissionContext? Mission;
        internal readonly string? Path;
        internal readonly byte[]? Marker;
        internal readonly bool RemoveMarker;

        internal SaveFrame(CampaignSaveResume owner, SaveFrame? parent, MissionContext? mission,
            string? path, byte[]? marker, bool removeMarker)
        { Owner = owner; Parent = parent; Mission = mission; Path = path; Marker = marker; RemoveMarker = removeMarker; }
    }

    private sealed class LoadWindow
    {
        internal readonly long Session;
        internal readonly string Path;
        internal bool ArchiveSeen, NativeReady, Invalid;
        internal CampaignSaveMarker? Marker;
        internal byte[]? Pending { get; set; }

        internal LoadWindow(long session, string path) { Session = session; Path = path; }
    }
}
