using System;
using System.IO;
using System.Linq;
using System.Security.Cryptography;

namespace LandscapeFramework.Game;

// Only an admitted, explicitly enabled mission8 attempt can provide this view.
// One call to Observe runs on Unity with the engine monitor held. Each operation
// must reject a replaced world, including replacement during a callback.
internal interface IAleDeliveryWorld
{
    int[][] ReadRows();
    int ReadStock();
    void TakeTwenty(int before);
    void SetDate(int index, int year, int month);
    void ApplyEvent(int index, int[] row);
}

// The first SPECIAL1 pays for help. The second is automatic and must never
// collect ale. A completed trigger observed for the first time on load is
// ambiguous. Only a pending -> done transition inside this attempt, or
// evidence of that exact transition saved before payment, can pay.
internal sealed class CampaignAleDelivery
{
    internal enum Phase { New, Waiting, Applying, Delivered, AlreadySpent, Held }
    internal Phase State { get; private set; }
    internal int TriggerIndex { get; private set; } = -1;
    internal const int RowCount = 25, Words = 57;
    internal const int WitnessSize = 4 + 32;
    private const int Ale = 0x010e0014, Enabled = 0x01000000;
    private const int Event = 3, Special = 23, Auto = 0x0a000001;
    private const int SlotSeven = 14, SlotEight = 15;
    private const int Done = 1, Due = 1 << 16;
    private static readonly int[] Offsets = { 5, 5, 5, 5, 10, 11 };

    private static void Require(bool valid, string reason)
    {
        if (!valid) throw new InvalidOperationException(reason);
    }

    // Match the full record, allowing only the two independent progress words.
    // The game can move earlier invasions through the list during play.
    private static int Locate(int[][] rows, int[] pattern)
    {
        int found = -1;
        for (int i = 0; i < rows.Length; i++)
        {
            int[] row = rows[i];
            int word = 0;
            while (word < Words && (word == 3 || row[word] == pattern[word])) word++;
            if (word != Words) continue;
            Require(found < 0, "Duplicate campaign event.");
            found = i;
        }
        Require(found >= 0, "Missing or changed campaign event.");
        return found;
    }

    private static int[] Row(params int[] header)
    {
        var row = new int[Words];
        header.CopyTo(row, 0);
        return row;
    }

    private static int[][] LateRows()
    {
        var message = Row(5, 1500, 2, 0, 40, 10);
        message[23] = 1139;
        message[24] = 2;
        var invasion = Row(10, 1500, 1, 0, 143, 50, 0, 70);
        invasion[13] = 16;
        invasion[14] = 3;
        invasion[18] = 4;
        invasion[39] = 1500;
        var last = Row(11, 1500, Event, 0, 67, 2, Auto);
        last[SlotEight] = Enabled;
        return new[] {
            message, Row(5, 1500, Event, 0, 0, Special, Auto, Enabled),
            Row(5, 1500, Event, 0, (2 << 16) | 1, 32, Auto, Enabled),
            Row(5, 1500, Event, 0, (10 << 16) | 1, 32, Auto, Enabled),
            invasion, last
        };
    }

    private static void CheckRows(int[][] expected, int[][] actual)
    {
        Require(actual.Length == expected.Length, "Campaign event count changed.");
        for (int i = 0; i < expected.Length; ++i)
            Require(expected[i].SequenceEqual(actual[i]), "Unexpected change in campaign event " + i);
    }

    private static int FindTrigger(int[][] rows)
    {
        Require(rows.Length == RowCount && rows.All(row => row.Length == Words), "Wrong campaign timeline size.");
        var trigger = Row(11, 1134, Event, 0, 0, Special, Auto);
        trigger[SlotSeven] = Ale;
        return Locate(rows, trigger);
    }

    // Only recognize the complete, already paid schedule, including on a
    // cold load. An expired trigger alone is not evidence of payment. The
    // calendar is zero based, and late payment can cross a year boundary.
    internal static int AssistanceMonth(int[][] rows, bool arrived)
    {
        Require(rows[FindTrigger(rows)][3] == (Due | Done), "Missing spent delivery.");
        var goal = Row(11, 1134, Event, 0, 0, 0, 1);
        goal[SlotEight] = Enabled;
        Require(rows[Locate(rows, goal)][3] == Due, "Missing paid objective.");
        var late = LateRows();
        int[]? first = null;
        foreach (var row in rows)
        {
            if (row[2] != Event || row[4] != late[2][4] || row[5] != late[2][5]) continue;
            Require(first == null, "Ambiguous reinforcement date.");
            first = row;
        }
        if (first == null || first[0] < 0 || first[0] >= 12 || first[1] < 1135 || first[1] >= 1500)
            throw new InvalidOperationException("No scheduled help.");
        int month = first[1] * 12 + first[0];
        Require(month >= 1135 * 12 + 4 && month < 1499 * 12 + 5, "Invalid reinforcement date.");
        int previous = -1;
        for (int i = 0; i < late.Length; ++i)
        {
            int due = month + Offsets[i] - Offsets[0];
            late[i][0] = due % 12;
            late[i][1] = due / 12;
            int index = Locate(rows, late[i]);
            Require(i == 0 || index == previous + 1, "Reinforcement schedule changed order.");
            previous = index;
            int flags = rows[index][3];
            bool valid = due != month ? flags == 0 :
                arrived ? flags == (Due | Done) : flags == 0 || flags == Due;
            Require(valid, "Unexpected reinforcement progress.");
        }
        return month;
    }

    internal enum ArrivalStep { Capture, Wait, Issue }

    // Native idle controls stopped being reliable between +32 and +64.
    // Bound both the time since the monthly transition and the gap
    // between the two reads. Queued callbacks may see the same map tick.
    internal static ArrivalStep ArrivalWindow(int lastBefore, int arrivedAt, int tick)
    {
        Require(lastBefore > 0 && tick > lastBefore, "No earlier pre-arrival tick.");
        int first = arrivedAt < 0 ? tick : arrivedAt;
        Require(first > lastBefore && first - lastBefore <= 32, "Late reinforcement observation.");
        if (arrivedAt < 0) return ArrivalStep.Capture;
        Require(tick >= arrivedAt, "Reversed reinforcement clock.");
        Require(tick - lastBefore <= 48, "Expired pre-arrival observation.");
        Require(tick - arrivedAt <= 32, "Expired reinforcement observation.");
        return tick == arrivedAt ? ArrivalStep.Wait : ArrivalStep.Issue;
    }

    // This witness is only for the gap between the native event and the
    // queued Unity callback. It confers no authority on another campaign,
    // another save tick, a different inventory or an edited timeline.
    // The archive version and entry name identify this fixed little-endian
    // format. The checksum binds state, it does not authenticate a save.
    private static byte[] Witness(byte[] marker, int tick, int year, int month, int stock, int[][] rows)
    {
        using var input = new MemoryStream();
        using var writer = new BinaryWriter(input);
        writer.Write("LF/mission8/ale-pending/1");
        writer.Write(marker.Length);
        writer.Write(marker);
        writer.Write(tick);
        writer.Write(year);
        writer.Write(month);
        writer.Write(stock);
        foreach (var row in rows)
            foreach (int word in row) writer.Write(word);
        writer.Flush();
        input.Position = 0;
        using var sha = SHA256.Create();
        var result = new byte[WitnessSize];
        BitConverter.GetBytes(tick).CopyTo(result, 0);
        sha.ComputeHash(input).CopyTo(result, 4);
        return result;
    }

    internal static bool MatchesLoadTick(byte[] bytes, int tick) =>
        bytes.Length == WitnessSize && BitConverter.ToInt32(bytes, 0) == tick;

    internal byte[]? CapturePending(IAleDeliveryWorld world, byte[] marker, int tick, int year, int month)
    {
        if (State != Phase.Waiting) return null;
        var rows = world.ReadRows();
        if (rows[FindTrigger(rows)][3] != (Due | Done)) return null;
        int stock = world.ReadStock();
        return stock >= 20 && State == Phase.Waiting ? Witness(marker, tick, year, month, stock, rows) : null;
    }

    // A receipt may be supplied only after the exact NativeLoaded tick was
    // matched for the admitted save. Never compare the later UI frame tick.
    internal void Observe(IAleDeliveryWorld world, int year, int month, byte[]? marker = null, byte[]? pendingSave = null)
    {
        if (State != Phase.New && State != Phase.Waiting) return;
        bool armed = State == Phase.Waiting;
        // A callback may reenter. Never repeat a debit after an exception or
        // partial native result, even if the original state is still visible.
        State = Phase.Applying;
        try
        {
            var rows = world.ReadRows();
            TriggerIndex = FindTrigger(rows);
            int flags = rows[TriggerIndex][3];
            Require((flags & ~(Due | Done)) == 0, "Unknown delivery flags.");
            int? witnessedStock = null;
            if (!armed && (flags & Done) != 0)
            {
                if (marker != null && pendingSave?.Length == WitnessSize)
                {
                    int stock = world.ReadStock();
                    if (Witness(marker, BitConverter.ToInt32(pendingSave, 0), year, month, stock, rows)
                        .SequenceEqual(pendingSave)) witnessedStock = stock;
                }
                if (!witnessedStock.HasValue)
                {
                    State = Phase.AlreadySpent;
                    return;
                }
            }

            var win = Row(11, 1134, Event, 0, 0, 0, 1);
            win[SlotSeven] = Ale;
            win[SlotEight] = Enabled;
            int goal = Locate(rows, win);
            Require((rows[goal][3] & ~Due) == 0, "Victory is no longer pending.");
            var pending = LateRows();
            var slots = new int[pending.Length];
            for (int i = 0; i < slots.Length; ++i)
            {
                slots[i] = Locate(rows, pending[i]);
                Require(rows[slots[i]][3] == 0 && (i == 0 || slots[i] == slots[i - 1] + 1),
                        "Late events already active or out of order.");
            }
            if ((flags & Done) == 0)
            {
                State = Phase.Waiting;
                return;
            }
            Require(flags == (Due | Done) && rows[goal][3] == Due && month >= 0 && month < 12
                    && year < 1499 && (year > 1134 || year == 1134 && month == 11),
                    "Delivery outside the active objective window.");

            int before = witnessedStock ?? world.ReadStock();
            Require(before >= 20, "Insufficient ale for the campaign delivery.");
            world.TakeTwenty(before);
            Require(world.ReadStock() == before - 20, "Campaign delivery was not charged exactly once.");
            CheckRows(rows, world.ReadRows());

            for (int i = 0; i < slots.Length; ++i)
            {
                int slot = slots[i], due = month + Offsets[i];
                rows[slot][0] = due % 12;
                rows[slot][1] = year + due / 12;
                world.SetDate(slot, rows[slot][1], rows[slot][0]);
                CheckRows(rows, world.ReadRows());
            }
            // The date setter does not sort. Apply the paid objective once to
            // re-sort and retire only the inventory requirement. Condition 8
            // still requires the actual enemy and all invasions to be gone.
            rows[goal][SlotSeven] = 0;
            world.ApplyEvent(goal, (int[])rows[goal].Clone());
            CheckRows(rows.OrderBy(row => row[1]).ThenBy(row => row[0]).ToArray(), world.ReadRows());
            Require(world.ReadStock() == before - 20, "Inventory changed during campaign scheduling.");
            State = Phase.Delivered;
        }
        catch
        {
            State = Phase.Held;
            throw;
        }
    }
}
