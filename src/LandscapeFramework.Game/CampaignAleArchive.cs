using System;
using APIShared;
using APIShared.Savegames;
using APIShared.Simulation;

namespace LandscapeFramework.Game;

// Only compiled for the mission8 trial. The base campaign marker and
// pending receipt are written together in the same versioned record.
internal sealed partial class CampaignSaveResume
{
    private const string PendingEntry = "ale-pending";
    private bool retainedUnknown;
    internal static bool IsSaving => activeSave != null;
    internal Func<MissionContext, byte[], byte[]?>? ReadPending;

    private sealed partial class SaveFrame
    {
        internal byte[]? Pending;
    }

    partial void FreezePending(SaveFrame frame)
    {
        if (frame.Path == null || frame.Marker == null || frame.Mission == null) return;
        // The optional observer must never prevent the normal marker from
        // being captured or strand this thread's nested save frame.
        try { frame.Pending = ReadPending?.Invoke(frame.Mission, frame.Marker); }
        catch (Exception) { frame.Pending = null; }
    }

    partial void WritePending(VersionedSaveWriter writer, SaveFrame frame)
    {
        // Older plugins only adopt version 1. The shared writer forbids
        // downgrading when it retains entries that we cannot interpret.
        if (frame.Pending != null)
        {
            writer.UseVersion(2, 2);
            writer.Write(PendingEntry, frame.Pending);
        }
        else if (!retainedUnknown) writer.UseVersion(1, 1);
    }

    partial void LoadPending(VersionedSaveLoad load, LoadWindow? window)
    {
        retainedUnknown = load.KeptEntryCount != 0;
        if (window == null || window.Invalid || retainedUnknown ||
            load.Source != VersionedSaveLoadSource.SaveGame || load.Status != VersionedSaveLoadStatus.Restored ||
            load.RecordVersion != 2 || load.MinimumReaderVersion != 2 || load.Entries.Count != 2) return;
        if (load.Entries.TryGetValue(PendingEntry, out var pending) && pending.Length == CampaignAleDelivery.WitnessSize)
            window.Pending = (byte[])pending.Clone();
    }

    partial void VerifyPending(MissionContext mission, LoadWindow window)
    {
        // NativeLoaded is stopped. A later Unity frame cannot prove freshness.
        var bytes = window.Pending;
        if (bytes == null) return;
        window.Pending = null;
        if (!window.Invalid && SimulationClock.TryGetCurrentTick(mission, out int tick)
            && CampaignAleDelivery.MatchesLoadTick(bytes, tick)) window.Pending = bytes;
    }
}
