using System;
using SHCDESE.API;
using SHCDESE.Interop;

namespace LandscapeFramework.Game;

// The caller holds SyncRoot on the game thread for an authenticated standalone
// P1 attempt. Only the delivery transition owns permission to spend once.
internal static class CampaignAleStock
{
    private const int Player = 1, Amount = 20;
    private const eGoods Ale = eGoods.STORED_FOOD_ALE;

    private static void RequireCurrent(Func<bool> isCurrent)
    {
        if (!isCurrent()) throw new InvalidOperationException("Campaign world changed during ale delivery.");
    }

    internal static int Read(Func<bool> isCurrent)
    {
        RequireCurrent(isCurrent);
        int balance = GamePlayerManagerAPI.Instance.GetGoodAmount(Player, Ale);
        var buildings = GameBuildingManagerAPI.Instance;
        long stored = 0;
        foreach (int id in buildings.GetAllAliveBuildings())
        {
            if (buildings.GetType(id) != eStructs.STRUCT_GOODS_YARD || buildings.GetOwner(id) != Player)
                continue;
            int barrels = buildings.GetLocalStorage(id, Ale);
            if (barrels < 0) throw new InvalidOperationException($"Invalid ale in goods yard {id}.");
            stored += barrels;
        }
        RequireCurrent(isCurrent);
        if (stored != balance)
            throw new InvalidOperationException($"P1 ale balance {balance} disagrees with {stored} in the goods yards.");
        return balance;
    }

    internal static void Take(Func<bool> isCurrent, int before)
    {
        if (before < Amount || Read(isCurrent) != before)
            throw new InvalidOperationException("Insufficient or changed ale before campaign delivery.");

        // The contiguous inventory includes gold. Skip the null slot and the
        // negative horse requirement, neither of which is a stored good.
        var players = GamePlayerManagerAPI.Instance;
        var expected = new int[(int)eGoods.Count];
        for (int i = 1; i < expected.Length; i++)
            expected[i] = players.GetGoodAmount(Player, (eGoods)i);
        if (expected[(int)Ale] != before)
            throw new InvalidOperationException("Ale changed while reading the campaign inventory.");
        expected[(int)Ale] -= Amount;

        // RemoveGood can invoke callbacks and returns no result. Revalidate
        // before touching the world again. A failed check is terminal.
        RequireCurrent(isCurrent);
        players.RemoveGood(Player, Ale, Amount);
        int after = Read(isCurrent);
        for (int i = 1; i < expected.Length; i++)
        {
            var good = (eGoods)i;
            int actual = good == Ale ? after : players.GetGoodAmount(Player, good);
            if (actual != expected[i])
                throw new InvalidOperationException($"P1 {good} after delivery was {actual}, expected {expected[i]}.");
        }
        RequireCurrent(isCurrent);
    }
}
