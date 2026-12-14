using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using LandscapeFramework.Core;

/// <summary>Building ring rule, wall connection rule, tracked tools and the version 2 save.</summary>
static class RuleChecks
{
    private static int assertions;
    private static void Check(bool value, string message)
    { if (!value) throw new Exception(message); assertions++; }
    private const string Euro = "sh1de:european";
    private static readonly string Native = Identity.NativeLandscape;

    internal static void Run()
    {
        // Ground: European for x >= 10, Crusader below.
        Func<int, int, string> ground = (x, y) => x >= 10 ? Euro : Native;
        Check(EuropeanTools.RingMajority(ground, 12, 5, 3, 3, Native) == Euro, "a footprint inside European ground is European");
        Check(EuropeanTools.RingMajority(ground, 2, 5, 3, 3, Native) == Native, "a footprint inside Crusader ground is Crusader");
        // Footprint x 9..11: ring x 8..12 -> columns 8,9 Crusader (5+2=7), 10,11,12 European (2+2+5=9).
        Check(EuropeanTools.RingMajority(ground, 9, 5, 3, 3, Native) == Euro, "the border majority wins");
        // Footprint x 9..10 (2x2): ring x 8..11, 4 rows: x8 4, x9 2 Crusader = 6; x10 2, x11 4 European = 6 -> tie.
        Check(EuropeanTools.RingMajority(ground, 9, 5, 2, 2, Native) == Native, "a tie stays Crusader");
        Check(EuropeanTools.RingMajority((x, y) => Euro, 9, 5, 2, 2, Native) == Euro, "footprint cells do not vote, the ring does");

        var walls = new Dictionary<(int, int), string>();
        Func<int, int, string?> recorded = (x, y) => walls.TryGetValue((x, y), out var id) ? id : null;
        // A desert wall on Crusader ground, then an extension running into European ground.
        var first = new[] { (5, 20), (6, 20), (7, 20) };
        string firstStyle = EuropeanTools.WallGroup(first, recorded, ground, Native);
        Check(firstStyle == Native, "a new wall on Crusader ground is Crusader");
        foreach (var cell in first) walls[cell] = firstStyle;
        var extension = new[] { (8, 20), (9, 20), (10, 20), (11, 20), (12, 20), (13, 20), (14, 20) };
        Check(EuropeanTools.WallGroup(extension, recorded, ground, Native) == Native, "a wall extending a desert wall stays desert on European ground");
        var isolated = new[] { (12, 30), (13, 30), (14, 30) };
        Check(EuropeanTools.WallGroup(isolated, recorded, ground, Native) == Euro, "an unconnected wall on European ground is European");
        walls[(20, 40)] = Euro;
        Check(EuropeanTools.WallGroup(new[] { (5, 41) , (6, 41) }, (x, y) => x == 7 && y == 40 ? Euro : null, ground, Native) == Euro,
            "a wall placed next to a European wall (diagonal touch) is European even on Crusader ground");
        Check(EuropeanTools.WallGroup(new[] { (9, 50) }, (x, y) => x == 8 ? Euro : x == 10 ? Native : null, ground, Native) == Native,
            "a wall joining a European and a Crusader wall (tie) stays Crusader");

        Check(EuropeanTools.IsTracked("MAPPER_DEER") && EuropeanTools.IsTracked("MAPPER_BIGROCK2") && EuropeanTools.IsTracked("MAPPER_SHRUB3D"), "animals, rocks and bushes record the selected landscape");
        Check(!EuropeanTools.IsTracked("MAPPER_TOWER2") && !EuropeanTools.IsTracked("MAPPER_RAISE"), "structures and height tools do not record the selection");

        var state = new PlacementState();
        state.AcceptGround(3, 4, Euro);
        state.AcceptObject(7, 8, 5, 77, Euro);
        state.AcceptUnit(12, 9001, 44, Euro);
        state.AcceptBuilding(3, 501, 111, Euro); state.AcceptBuilding(4, 502, 111, Native);
        state.AcceptWall(10, 20, Native); state.AcceptWall(11, 20, Euro);
        var copy = PlacementState.Load(state.Save());
        Check(copy.Ground(3, 4) == Euro && copy.ObjectAtCell(7, 8)!.Landscape == Euro, "version 2 keeps ground and vegetation");
        Check(copy.UnitLandscape(12, 9001) == Euro && copy.UnitLandscape(12, 9002) == null, "units round-trip and a reused unit id is not European");
        Check(copy.BuildingLandscape(3, 501) == Euro && copy.BuildingLandscape(4, 502) == Native, "building decisions round-trip, Crusader ones included");
        Check(copy.WallAt(10, 20) == Native && copy.WallAt(11, 20) == Euro && copy.WallAt(12, 20) == null, "wall decisions round-trip");
        Check(copy.Save().SequenceEqual(state.Save()), "save is deterministic");
        copy.RemoveUnit(12, 9001); copy.RemoveWall(11, 20);
        Check(copy.UnitLandscape(12, 9001) == null && copy.WallAt(11, 20) == null, "removals apply");

        // Repainting every ground cell must not suppress art for saved European objects.
        const string registered = "fixture:moorland";
        Action<PlacementState>[] placeEuropean = {
            map => map.AcceptObject(7, 8, 5, 77, Euro),
            map => map.AcceptUnit(12, 9001, 44, Euro),
            map => map.AcceptBuilding(3, 501, 111, Euro),
            map => map.AcceptWall(11, 20, Euro),
        };
        foreach (var place in placeEuropean)
        {
            var objectOnly = new PlacementState();
            place(objectOnly);
            var restored = PlacementState.Load(objectOnly.Save());
            Check(restored.HasRecords && restored.HasNonTerrainLandscape(Euro), "a saved object alone requires European art");
            objectOnly.AcceptGround(3, 4, registered);
            restored = PlacementState.Load(objectOnly.Save());
            Check(restored.SnapshotTerrainLandscapes().SequenceEqual(new[] { registered }) && restored.HasNonTerrainLandscape(Euro),
                "a saved object still requires European art when all ground uses a registered pack");
        }

        // A version 1 file (0.3.7 and earlier) still loads.
        using (var stream = new MemoryStream())
        using (var writer = new BinaryWriter(stream, Encoding.UTF8, true))
        {
            writer.Write(0x5053464c); writer.Write((ushort)1); writer.Write(1); writer.Write(0);
            writer.Write(4 * PlacementState.Extent + 3);
            byte[] id = Encoding.UTF8.GetBytes(Euro); writer.Write((ushort)id.Length); writer.Write(id);
            writer.Flush();
            var old = PlacementState.Load(stream.ToArray());
            Check(old.Ground(3, 4) == Euro && old.UnitCount == 0 && old.WallCount == 0, "version 1 metadata loads");
        }
        Console.WriteLine("Landscape rule checks passed: " + assertions + " assertions.");
    }
}
