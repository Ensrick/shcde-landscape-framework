using System;
using System.Linq;
using System.Collections.Generic;
using LandscapeFramework.Core;

static class PlacementChecks
{
    private static int count;
    private static void Check(bool value) { if (!value) throw new Exception("Placement preservation contract failed."); count++; }
    private static void Reject(Action action) { try { action(); } catch (FormatException) { count++; return; } throw new Exception("Expected rejection."); }
    internal static void Run()
    {
        const string euro = "sh1de:european", greek = "fixture:greek";
        var zeroFrame = new NativeFrame(70, 0);
        var template = new LandscapeTemplate("fixture:trees", "Trees", new[] { new KeyValuePair<NativeFrame, string>(zeroFrame, "fixture:oak") });
        Check(template.Frames.ContainsKey(zeroFrame));
        try { new LandscapeTemplate("fixture:invalid", "Invalid", new[] { new KeyValuePair<NativeFrame, string>(default, "fixture:oak") }); throw new Exception("Default frame accepted"); }
        catch (ArgumentException) { count++; }
        var state = new PlacementState();
        state.AcceptGround(10, 10, euro); state.AcceptGround(11, 10, greek);
        state.AcceptObject(10, 11, 2, 101, euro); state.AcceptObject(11, 11, 2, 102, greek);
        byte[] before = state.Save();
        // Capturing/changing a UI intent has no operation on stored placements.
        string selection = Identity.NativeLandscape; selection = euro;
        Check(before.SequenceEqual(state.Save()) && selection == euro);
        state.AcceptGround(10, 10, greek); // Same semantic native type, new accepted visual paint.
        Check(state.Ground(10, 10) == greek && state.Ground(11, 10) == greek);
        state.AcceptGround(10, 10, Identity.NativeLandscape);
        Check(state.Ground(10, 10) == Identity.NativeLandscape && state.Ground(11, 10) == greek);
        Check(state.ObjectAt(10, 11, 2)!.Landscape == euro);
        state.RemoveObject(10, 11, 2, 999); // Stale delete / reused slot cannot erase new identity.
        Check(state.ObjectAt(10, 11, 2)!.GlobalId == 101);
        state.AcceptObject(10, 11, 3, 103, Identity.NativeLandscape);
        Check(state.ObjectAt(10, 11, 2) == null && state.ObjectAt(11, 11, 2)!.Landscape == greek);
        var loaded = PlacementState.Load(before);
        Check(loaded.Save().SequenceEqual(before) && loaded.ObjectCount == 2 && loaded.TerrainCount == 2);
        Check(loaded.ObjectAt(10, 11, 2)!.GlobalId == 101); // No pooled draw ID is persisted.
        loaded.RebindObject(10, 11, 2, 101, 501);
        Check(loaded.ObjectAt(10, 11, 2)!.GlobalId == 501 && loaded.ObjectAt(10, 11, 2)!.Landscape == euro);
        loaded.RemoveObject(10, 11, 2, 101);
        Check(loaded.ObjectAt(10, 11, 2)!.GlobalId == 501); // Pre-load stale deletes cannot erase rebound objects.
        loaded.AcceptGround(12, 10, "absent:pack");
        Check(PlacementState.Load(loaded.Save()).Ground(12, 10) == "absent:pack");
        Reject(() => PlacementState.Load(before.Take(before.Length - 1).ToArray()));
        Reject(() => PlacementState.Load(before.Concat(new byte[] { 0 }).ToArray()));
        var future = before.ToArray(); future[4] = 99; Reject(() => PlacementState.Load(future));
        // Native trees draw gmSprites[file][image - 1]; imported frames are keyed by name suffix 0..147.
        Check(EuropeanTools.ObjectFrame(70, 1) == 0 && EuropeanTools.ObjectFrame(30, 148) == 147 && EuropeanTools.ObjectFrame(31, 74) == 73);
        Check(EuropeanTools.ObjectFrame(29, 1) == 0 && EuropeanTools.ObjectFrame(200, 5) == 4);
        Check(EuropeanTools.ObjectFrame(55, 761) == 761 && EuropeanTools.ObjectFrame(2, 1) == 1); // Ground keeps its index.
        // Painting brushes and identity-neutral tools never overlap; neutral tools never paint.
        Check(!EuropeanTools.CoveredGround.Intersect(EuropeanTools.IdentityNeutral).Any());
        Check(!EuropeanTools.IsIdentityNeutral("MAPPER_GRASS") && !EuropeanTools.IsIdentityNeutral("MAPPER_LAND") && !EuropeanTools.IsIdentityNeutral(null));
        Check(EuropeanTools.IsCoveredGround("MAPPER_DUNES") && EuropeanTools.IsIdentityNeutral("MAPPER_RAISE") && !EuropeanTools.IsCoveredGround("mapper_dunes"));
        Check(EuropeanTools.CoveredGround.Count == 4 && EuropeanTools.IdentityNeutral.Count == 10);
        Console.WriteLine($"Mixed placement contracts passed: {count} assertions.");
    }
}
