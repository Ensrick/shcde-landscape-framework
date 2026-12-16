using System;
using System.Threading;
using UnityEngine;

namespace LandscapeFramework.Game;

internal sealed partial class CampaignRuntime
{
    // An unattended driver can guarantee there is no unprocessed player
    // input. The public SDK cannot establish that for an interactive game.
    private bool reinforcementTrial;

    internal void EnableReinforcementTrial()
    {
        if (!OnUnity() || !Application.isBatchMode)
            throw new InvalidOperationException("Reinforcement orders require a controlled batch.");
        reinforcementTrial = true;
    }

    private sealed partial class DeliveryAttempt
    {
        private CampaignAleMarch? march;
        private int dueMonth, lastBefore = -1, arrivedAt = -1;
        private int baselineAt = -1, observedMonth, observedTick, busy;

        // The simulation callback only reads this flag. Once the preceding
        // month's roster is stable, give each tick a chance to enqueue one
        // Unity observation. Retirement ends the higher sampling rate.
        internal bool WatchingArrivals => Volatile.Read(ref baselineAt) >= 0;

        // Unity holds the engine monitor. Use the actual map tick here, not
        // the tick that queued this callback. Dispatch can be delayed.
        private bool ObserveMarch(int year, int month, out string? result)
        {
            result = null;
            try
            {
                if (month < 0 || month >= 12) throw new InvalidOperationException("Unexpected calendar.");
                int now = checked(year * 12 + month);
                observedMonth = now;
                if (dueMonth == 0) dueMonth = CampaignAleDelivery.AssistanceMonth(ReadRows(), false);
                if (now < dueMonth - 1 && march == null) return true;
                if (now > dueMonth || now < dueMonth - 1 || !ReadTrialTick(out int tick))
                    throw new InvalidOperationException("Missed reinforcement window.");
                observedTick = tick;
                if (now == dueMonth - 1 && arrivedAt < 0)
                {
                    if (march == null)
                    {
                        march = new CampaignAleMarch();
                        march.CaptureBefore(stillCurrent);
                        Volatile.Write(ref baselineAt, tick);
                    }
                    if (tick < lastBefore) throw new InvalidOperationException("Reversed map clock.");
                    lastBefore = tick;
                    return true;
                }

                // Do not infer arrivals from a save taken after the spawn.
                // In the no-input control they are idle for 32 ticks but
                // already moving by 64. Require two distinct live snapshots.
                if (now != dueMonth) throw new InvalidOperationException("Reinforcement month reversed.");
                if (march == null) throw new InvalidOperationException("Missing pre-arrival roster.");
                var step = CampaignAleDelivery.ArrivalWindow(lastBefore, arrivedAt, tick);
                if (CampaignAleDelivery.AssistanceMonth(ReadRows(), true) != dueMonth)
                    throw new InvalidOperationException("Reinforcement date changed.");
                if (step == CampaignAleDelivery.ArrivalStep.Capture)
                {
                    march.CaptureArrivals(stillCurrent);
                    arrivedAt = tick;
                    return true;
                }
                if (step == CampaignAleDelivery.ArrivalStep.Wait) return true;
                march.March(stillCurrent);
                result = "Issued";
            }
            catch (Exception error)
            {
                // Movement can fail independently after a verified delivery.
                // Do not retry a partial pair or misreport the charge.
                result = "Stopped " + error.Message;
            }
            return false;
        }
    }
}
