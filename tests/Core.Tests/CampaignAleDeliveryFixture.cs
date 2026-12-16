using System;
using System.Linq;
using LandscapeFramework.Game;
using Phase = LandscapeFramework.Game.CampaignAleDelivery.Phase;

internal static class CampaignAleDeliveryFixture
{
    private const int Due = 1 << 16, Ale = 0x010e0014, Enabled = 0x01000000, Auto = 0x0a000001;

    // Synthetic mission 8 timeline. Reads return snapshots, only ApplyEvent sorts.
    private sealed class World : IAleDeliveryWorld
    {
        internal int[][] Rows = Enumerable.Range(0, 25).Select(_ => new int[57]).ToArray();
        internal int Stock = 24, Debit = 20, Charges, Dates, Applied;
        internal Action? OnCharge;
        internal bool FailDate;

        internal World()
        {
            void Row(int slot, params int[] words) => words.CopyTo(Rows[slot], 0);
            Row(15, 11, 1134, 3, Due, 0, 23, Auto);
            Row(17, 11, 1134, 3, Due, 0, 0, 1);
            Rows[15][14] = Rows[17][14] = Ale;
            Rows[17][15] = Enabled;
            Row(18, 0, 1450); // Rescheduling must move the late events ahead of this row.
            Row(19, 5, 1500, 2, 0, 40, 10);
            Rows[19][23] = 1139;
            Rows[19][24] = 2;
            Row(20, 5, 1500, 3, 0, 0, 23, Auto, Enabled);
            Row(21, 5, 1500, 3, 0, 0x20001, 32, Auto, Enabled);
            Row(22, 5, 1500, 3, 0, 0xa0001, 32, Auto, Enabled);
            Row(23, 10, 1500, 1, 0, 143, 50, 0, 70);
            Rows[23][13] = 16;
            Rows[23][14] = 3;
            Rows[23][18] = 4;
            Rows[23][39] = 1500;
            Row(24, 11, 1500, 3, 0, 67, 2, Auto);
            Rows[24][15] = Enabled;
        }

        public int[][] ReadRows() => Rows.Select(row => row.ToArray()).ToArray();
        public int ReadStock() => Stock;
        public void TakeTwenty(int before)
        {
            if (before != Stock) throw new InvalidOperationException("Stale stock");
            Charges++;
            Stock -= Debit;
            OnCharge?.Invoke();
        }
        public void SetDate(int index, int year, int month)
        {
            Rows[index][0] = month;
            Rows[index][1] = year;
            if (++Dates == 2 && FailDate) throw new InvalidOperationException("Interrupted write");
        }
        public void ApplyEvent(int index, int[] row)
        {
            Applied++;
            Rows[index] = row;
            Rows = Rows.OrderBy(r => r[1]).ThenBy(r => r[0]).ToArray();
        }
    }

    internal static void Run(Action<bool, string> check, Action<Action, string> throws)
    {
        var world = new World();
        var initial = new CampaignAleDelivery();
        initial.Observe(world, 1134, 11);
        check(initial.State == Phase.Waiting && world.Charges == 0, "pending delivery leaves ale intact");
        var resumed = new CampaignAleDelivery();
        resumed.Observe(world, 1140, 8);
        (world.Rows[14], world.Rows[15]) = (world.Rows[15], world.Rows[14]);
        world.Rows[14][3] |= 1;
        world.OnCharge = () => resumed.Observe(world, 1140, 8);
        resumed.Observe(world, 1140, 8);
        resumed.Observe(world, 1140, 9);
        check(resumed.State == Phase.Delivered && resumed.TriggerIndex == 14 && world.Stock == 4
            && world.Charges == 1 && world.Applied == 1 && world.Dates == 6, "resumed delivery charges once across reentry");
        check(world.Rows.Where(r => r[1] == 1141).Select(r => r[0]).SequenceEqual(new[] { 1, 1, 1, 1, 6, 7 })
            && world.Rows[^1][1] == 1450, "late delivery rolls all six events into the next year");
        var goal = world.Rows.Single(r => r[6] == 1);
        check(goal[3] == Due && goal[14] == 0 && goal[15] == Enabled, "only ale retires, condition eight remains pending");
        var spent = new CampaignAleDelivery();
        world.Stock = 24;
        spent.Observe(world, 1140, 9);
        check(spent.State == Phase.AlreadySpent && world.Stock == 24 && world.Charges == 1, "reload cannot collect again");
        const int due = 1141 * 12 + 1;
        check(CampaignAleDelivery.AssistanceMonth(world.ReadRows(), false) == due, "paid schedule survives rollover");
        var changed = world.ReadRows();
        changed.Single(r => r[4] == 143)[0]++;
        throws(() => CampaignAleDelivery.AssistanceMonth(changed, false), "shifted invasion is not the paid schedule");
        changed = world.ReadRows();
        changed[0] = changed.Single(r => r[4] == 0x20001).ToArray();
        throws(() => CampaignAleDelivery.AssistanceMonth(changed, false), "ambiguous arrivals cannot be ordered");
        var arrivals = world.Rows.Where(r => r[1] == 1141 && r[0] == 1).ToArray();
        foreach (var row in arrivals) row[3] = Due;
        check(CampaignAleDelivery.AssistanceMonth(world.ReadRows(), false) == due, "armed groups before arrival");
        arrivals[0][3]++;
        throws(() => CampaignAleDelivery.AssistanceMonth(world.ReadRows(), true), "partial arrival");
        foreach (var row in arrivals) row[3] = Due | 1;
        check(CampaignAleDelivery.AssistanceMonth(world.ReadRows(), true) == due, "both groups have arrived");
        check(CampaignAleDelivery.ArrivalWindow(100, -1, 132) == CampaignAleDelivery.ArrivalStep.Capture,
            "first arrival read at the safe limit");
        check(CampaignAleDelivery.ArrivalWindow(100, 132, 132) == CampaignAleDelivery.ArrivalStep.Wait,
            "a second callback on the same tick cannot issue orders");
        check(CampaignAleDelivery.ArrivalWindow(100, 116, 148) == CampaignAleDelivery.ArrivalStep.Issue,
            "distinct observations inside both deadline boundaries");
        throws(() => CampaignAleDelivery.ArrivalWindow(-1, -1, 2), "no prior month");
        throws(() => CampaignAleDelivery.ArrivalWindow(100, -1, 133), "late initial snapshot");
        throws(() => CampaignAleDelivery.ArrivalWindow(100, 132, 149), "expired previous month sample");
        throws(() => CampaignAleDelivery.ArrivalWindow(100, 101, 134), "expired first snapshot");
        throws(() => CampaignAleDelivery.ArrivalWindow(100, 117, 116), "reversed simulation clock");
        throws(() => CampaignAleDelivery.AssistanceMonth(world.ReadRows(), false), "no repeat on cold load after arrival");
        goal[14] = Ale;
        throws(() => CampaignAleDelivery.AssistanceMonth(world.ReadRows(), true), "retained stock objective is not paid");

        void Reject(string name, Action<World> change, int charges = 0, int dates = 0)
        {
            var attempt = new CampaignAleDelivery();
            var broken = new World();
            attempt.Observe(broken, 1134, 11);
            broken.Rows[15][3] |= 1;
            change(broken);
            throws(() => attempt.Observe(broken, 1134, 11), name);
            attempt.Observe(broken, 1134, 11);
            check(attempt.State == Phase.Held && broken.Charges == charges && broken.Dates == dates
                && broken.Applied == 0 && broken.Rows[17][14] == Ale, name + " holds without retry or objective change");
        }
        Reject("duplicate trigger", w => w.Rows[0] = w.Rows[15].ToArray());
        Reject("altered final word", w => w.Rows[21][56] = 1);
        Reject("truncated timeline row", w => w.Rows[1] = new int[56]);
        Reject("unknown trigger flags", w => w.Rows[15][3] |= 2);
        Reject("insufficient ale", w => w.Stock = 19);
        Reject("partial debit", w => w.Debit = 19, 1);
        Reject("interrupted scheduling", w => w.FailDate = true, 1, 2);
        CheckInterruptedSave(check);
    }

    private static void CheckInterruptedSave(Action<bool, string> check)
    {
        var marker = new byte[CampaignSaveMarker.Size];
        var world = new World { Stock = 44 };
        var waiting = new CampaignAleDelivery();
        waiting.Observe(world, 1134, 10);
        check(waiting.CapturePending(world, marker, 400, 1134, 10) == null,
            "saving before the trigger creates no payment witness");
        world.Rows[15][3] |= 1;
        var receipt = waiting.CapturePending(world, marker, 401, 1134, 11)
            ?? throw new InvalidOperationException("missing pending delivery receipt");
        check(world.Stock == 44 && world.Charges == 0 && CampaignAleDelivery.MatchesLoadTick(receipt, 401)
            && !CampaignAleDelivery.MatchesLoadTick(receipt, 402)
            && !CampaignAleDelivery.MatchesLoadTick(receipt[..^1], 401), "receipt capture is passive and tick-bound");

        void Refuse(string name, Action<World, byte[]> change)
        {
            var candidate = new World { Rows = world.ReadRows(), Stock = world.Stock };
            var binding = marker.ToArray();
            change(candidate, binding);
            var load = new CampaignAleDelivery();
            load.Observe(candidate, 1134, 11, binding, receipt);
            load.Observe(candidate, 1134, 11, marker, receipt);
            check(load.State == Phase.AlreadySpent && candidate.Charges == 0 && candidate.Dates == 0
                && candidate.Applied == 0, name);
        }
        Refuse("a previous debit with 24 ale remaining cannot charge again", (w, _) => w.Stock -= 20);
        Refuse("a different campaign cannot inherit payment", (_, b) => b[32] ^= 1);
        Refuse("a changed earlier event invalidates the receipt", (w, _) => w.Rows[0][4]++);

        var recovered = new CampaignAleDelivery();
        world.OnCharge = () => check(recovered.CapturePending(world, marker, 401, 1134, 11) == null,
            "reentrant save while paying cannot authorize another debit");
        recovered.Observe(world, 1134, 11, marker, receipt);
        recovered.Observe(world, 1134, 11, marker, receipt);
        check(recovered.State == Phase.Delivered && world.Charges == 1 && world.Stock == 24
            && world.Applied == 1 && world.Dates == 6, "the matching cold restore charges and schedules exactly once");
    }
}
