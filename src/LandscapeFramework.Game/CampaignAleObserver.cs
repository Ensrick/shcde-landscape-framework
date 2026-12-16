using System;
using System.Threading;
using APIShared;
using APIShared.GameModes;
using APIShared.Simulation;
using CrusaderDE;
using SHCDESE.API;

namespace LandscapeFramework.Game;

internal sealed partial class CampaignRuntime
{
    private string trialHash = "";
    private SynchronizationContext? deliveryContext;
    private bool deliveryRegistered;
    private DeliveryAttempt? watching;

    internal void EnableDeliveryTrial(SynchronizationContext context, string hash)
    {
        deliveryContext = context;
        trialHash = hash;
    }

    partial void ObserveDelivery(CampaignMissionRequest request)
    {
        // The hash comes from the verified, read-leased map. Never use a file
        // name, save path or trigger resemblance alone to authorize a charge.
        if (request.Map.Id != "mission8" || request.Map.Sha256 != trialHash || deliveryContext == null ||
            request.StartReceipt == null || !ReferenceEquals(request, current)) return;
        try
        {
            // Admission is after native initialization, including on a cold load.
            var api = ApiShared.ForMod(FrameworkPlugin.Guid);
            if (!api.TryGetNativeWorldReads(out var reads, out var diagnostic))
                throw new InvalidOperationException(diagnostic.Reason);
            if (!deliveryRegistered)
            {
                if (!SimulationTickEvents.TryRegister(FrameworkPlugin.Guid, "mission8-ale", SampleDelivery, out string reason))
                    throw new InvalidOperationException(reason);
                deliveryRegistered = true;
            }
            Volatile.Write(ref watching, new DeliveryAttempt(this, request, deliveryContext, reads));
        }
        catch (Exception error) { ReportSaveResume("Mission8 delivery unavailable: " + error.Message); }
    }

    partial void RetireDelivery(CampaignMissionRequest request)
    {
        var attempt = Volatile.Read(ref watching);
        if (attempt != null && ReferenceEquals(attempt.Request, request))
            Interlocked.CompareExchange(ref watching, null, attempt);
    }

    // Never access Unity or mutate the timeline during the simulation callback.
    private void SampleDelivery(int tick)
    {
        var attempt = Volatile.Read(ref watching);
        if (attempt != null && (tick % 16 == 0 || attempt.WatchingArrivals)) attempt.Queue();
    }

    // The managed save prefix can read evidence, never run the charge.
    // A busy engine or a retired/replaced attempt leaves no receipt.
    private byte[]? ReadPendingDelivery(MissionContext mission, byte[] marker)
    {
        var attempt = Volatile.Read(ref watching);
        return attempt != null && ReferenceEquals(mission, attempt.Request.StartReceipt)
            ? attempt.CapturePending(mission, marker) : null;
    }

    private sealed partial class DeliveryAttempt : IAleDeliveryWorld
    {
        internal readonly CampaignMissionRequest Request;
        private readonly CampaignRuntime owner;
        private readonly SynchronizationContext context;
        private readonly NativeWorldReadClient reads;
        private readonly SendOrPostCallback observe;
        private readonly Func<bool> stillCurrent;
        private readonly CampaignAleDelivery delivery = new();
        private NativeWorldReadSnapshot world;
        private int queued;

        internal DeliveryAttempt(CampaignRuntime owner, CampaignMissionRequest request,
            SynchronizationContext context, NativeWorldReadClient reads)
        {
            this.owner = owner;
            Request = request;
            this.context = context;
            this.reads = reads;
            observe = Observe;
            stillCurrent = Current;
        }

        internal void Queue()
        {
            if (Interlocked.CompareExchange(ref queued, 1, 0) != 0) return;
            try { context.Post(observe, null); }
            catch
            {
                Interlocked.CompareExchange(ref owner.watching, null, this);
                throw;
            }
        }

        private bool Current() =>
            owner.OnUnity() && ReferenceEquals(Volatile.Read(ref owner.watching), this) &&
            reads.TryReadCurrent(world, out var fresh, out _) &&
            ReferenceEquals(fresh.Mission, Request.StartReceipt) &&
            ReferenceEquals(fresh.Mission, owner.lifecycle.Current) &&
            fresh.Mission.MapType == MissionMapType.Invasion && !fresh.Mission.IsEditor &&
            fresh.Mode.Kind == GameModeKind.StandaloneMission && !fresh.Mode.IsRealMultiplayer &&
            fresh.Mission.LocalPlayerId == 1 && GameData.Instance.playerID == 1 &&
            !Director.instance.MultiplayerGame && GameData.scenario?.getGameOverState() == 0 &&
            ReferenceEquals(Request, owner.current) && ReferenceEquals(Request, owner.retainedMap) &&
            !Request.StartRetired && Request.VerifiedInput?.CanRead == true &&
            Request.Progress.HasActiveAttempt && !Request.Progress.VictoryPending;

        private void Check()
        {
            if (!Current()) throw new InvalidOperationException("Campaign delivery lost its original standalone world.");
        }

        // These Unity callbacks are neither simulation nor initialization
        // callbacks. Read the SDK clock only inside the validated live world
        // under the engine monitor. This particular delivery occurs well
        // after map start, so zero (also returned on SDK failure) is unsafe.
        private bool ReadTrialTick(out int tick)
        {
            tick = 0;
            if (!Monitor.IsEntered(reads.SyncRoot) || !Current()) return false;
            tick = GameTimeManagerAPI.Instance.GetElapsedMapTicks();
            return tick > 0 && Current();
        }

        internal byte[]? CapturePending(MissionContext mission, byte[] marker)
        {
            if (!owner.OnUnity() || delivery.State != CampaignAleDelivery.Phase.Waiting) return null;
            object monitor = reads.SyncRoot;
            if (!Monitor.TryEnter(monitor)) return null;
            try
            {
                if (!ReferenceEquals(Request.StartReceipt, mission) || !ReadTrialTick(out int tick)) return null;
                var clock = GameTimeManagerAPI.Instance;
                int year = checked((int)clock.GetCurrentYear());
                int month = checked((int)clock.GetCurrentMonth());
                if (year < 1134 || year == 1134 && month < 11) return null;
                var witness = delivery.CapturePending(this, marker, tick, year, month);
                return witness != null && ReadTrialTick(out int end)
                    && end == tick ? witness : null;
            }
            finally { Monitor.Exit(monitor); }
        }

        private void Observe(object? _state)
        {
            if (!ReferenceEquals(Volatile.Read(ref owner.watching), this)) return;
            try
            {
                if (!owner.OnUnity()) throw new InvalidOperationException("Expected the campaign thread.");
                if (CampaignSaveResume.IsSaving) return;
                bool first = delivery.State is CampaignAleDelivery.Phase.New or CampaignAleDelivery.Phase.Waiting;
                bool watchingMarch = false;
                string? marchResult = null;
                object monitor = reads.SyncRoot;
                if (!Monitor.TryEnter(monitor))
                {
                    if (WatchingArrivals) busy++;
                    return;
                }
                try
                {
                    if (world.WorldId == 0 && !reads.TryReadCurrent(out world, out var reason))
                        throw new InvalidOperationException(reason);
                    Check();
                    var clock = GameTimeManagerAPI.Instance;
                    int year = checked((int)clock.GetCurrentYear());
                    int month = checked((int)clock.GetCurrentMonth());
                    // A pending trigger can move when an earlier invasion fires.
                    // Read the whole table on first use or any changed identity.
                    if (delivery.State == CampaignAleDelivery.Phase.Waiting &&
                        (year < 1134 || year == 1134 && month < 11 || StillPending(delivery.TriggerIndex))) return;
                    var pending = Request.PendingDelivery;
                    Request.PendingDelivery = null;
                    delivery.Observe(this, year, month, Request.SaveMarker, pending);
                    if (owner.reinforcementTrial && delivery.State is
                        CampaignAleDelivery.Phase.Delivered or CampaignAleDelivery.Phase.AlreadySpent)
                        watchingMarch = ObserveMarch(year, month, out marchResult);
                }
                finally { Monitor.Exit(monitor); }
                if (delivery.State != CampaignAleDelivery.Phase.Waiting)
                {
                    if (!watchingMarch) owner.RetireDelivery(Request);
                    if (first) owner.log.LogInfo("LF_CAMPAIGN mission8 delivery=" + delivery.State);
                    if (marchResult != null)
                    {
                        owner.log.LogInfo($"LF_ESCORT due={dueMonth} month={observedMonth} baseline={baselineAt} " +
                            $"before={lastBefore} arrival={arrivedAt} tick={observedTick} busy={busy}");
                        owner.log.LogInfo("LF_CAMPAIGN mission8 march=" + marchResult);
                    }
                }
            }
            catch (Exception error)
            {
                owner.RetireDelivery(Request);
                owner.ReportSaveResume("Mission8 delivery stopped: " + error.Message);
            }
            finally { Volatile.Write(ref queued, 0); }
        }

        private static unsafe bool StillPending(int index)
        {
            int* row = stackalloc int[CampaignAleDelivery.Words];
            return EngineInterface.DLL_GetScenarioEvent(index, (byte*)row)
                && row[0] == 11 && row[1] == 1134 && row[2] == 3 && row[3] == 65536 && row[5] == 23;
        }

        // Use the full fixed-width record for all three native row kinds.
        // The typed message wrapper alone cannot preserve the invasion payload.
        public unsafe int[][] ReadRows()
        {
            Check();
            if (EngineInterface.GetScenarioOverview().entries.Count != CampaignAleDelivery.RowCount)
                throw new InvalidOperationException("Unexpected scenario row count.");
            var rows = new int[CampaignAleDelivery.RowCount][];
            for (int i = 0; i < rows.Length; ++i)
            {
                rows[i] = new int[CampaignAleDelivery.Words];
                fixed (int* p = rows[i])
                    if (!EngineInterface.DLL_GetScenarioEvent(i, (byte*)p))
                        throw new InvalidOperationException("Unreadable campaign event " + i);
            }
            Check();
            return rows;
        }

        public int ReadStock() => CampaignAleStock.Read(stillCurrent);
        public void TakeTwenty(int before) => CampaignAleStock.Take(stillCurrent, before);

        public void SetDate(int index, int year, int month)
        {
            Check();
            EngineInterface.UpdateScenarioActionDate(index, year, month);
            Check();
        }

        public unsafe void ApplyEvent(int index, int[] row)
        {
            Check();
            if (row.Length != CampaignAleDelivery.Words) throw new InvalidOperationException("Wrong event size.");
            fixed (int* p = row)
                if (!EngineInterface.DLL_ApplyScenarioEvent(index, (byte*)p))
                    throw new InvalidOperationException("Campaign event update refused.");
            Check();
        }
    }
}
