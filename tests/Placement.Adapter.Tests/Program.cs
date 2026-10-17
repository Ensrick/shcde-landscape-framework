using System;
using System.Runtime.CompilerServices;
using LandscapeFramework.Game;
using UnityEngine;
using UnityEngine.Tilemaps;
using Mono.Cecil;
using Mono.Cecil.Cil;
using MonoMod.Cil;
using System.IO;
using System.Linq;
using System.Reflection;

static class Program
{
    private static int count;
    private static void Check(bool value, string name) { if (!value) throw new Exception(name); count++; }
    public static int Main(string[] args)
    {
        CheckManagedAssemblyPaths();
        var runtime = new WorldPlacement();
        if (args.Length == 1)
        {
            using var resolver = new DefaultAssemblyResolver(); resolver.AddSearchDirectory(Path.GetDirectoryName(Path.GetFullPath(args[0])));
            resolver.AddSearchDirectory(AppDomain.CurrentDomain.BaseDirectory);
            using var module = ModuleDefinition.ReadModule(args[0], new ReaderParameters { AssemblyResolver = resolver });
            var method = module.Types.Single(t => t.Name == "EngineInterface").Methods.Single(m => m.Name == "PlaceMapperItem");
            int originalHandlers = method.Body.ExceptionHandlers.Count;
            using (var context = new ILContext(method) { ReferenceBag = new RuntimeILReferenceBag() }) context.Invoke(il => PlacementIl.Scope(il, runtime));
            Check(method.Body.ExceptionHandlers.Count == originalHandlers + 1, "Actual game wrapper finally");
            Check(method.Body.Instructions.Count(i => i.OpCode == OpCodes.Ret) == 2, "Actual wrapper return rewrite and guarded rejection");
            foreach (string name in new[] { "addUpdateOrg", "addUpdatePixie", "addUpdateFly" })
            {
                var draw = module.Types.Single(t => t.Name == "GameMap").Methods.Single(m => m.Name == name);
                int calls = draw.Body.Instructions.Count(i => i.Operand is MethodReference target && target.DeclaringType.Name == "SpriteMapping" && target.Name == "SetBodySprite");
                Check(calls > 0 && draw.Parameters[1].ParameterType.FullName == "System.Int32" && draw.Parameters[2].ParameterType.FullName == "System.Int32", "Actual world renderer signature");
                Console.WriteLine($"Audited {name}: {calls} body sprite calls.");
            }
            var gameMap = module.Types.Single(t => t.Name == "GameMap");
            var cursorMethod = gameMap.Methods.Single(m => m.Name == "processTestMap");
            Check(cursorMethod.Body.Instructions.Count(i => i.Operand is MethodReference target && target.DeclaringType.Name == "SpriteMapping" && target.Name == "SetBodySprite") == 2, "Actual cursor call sites");
            foreach (string family in new[] { "Org", "Pixie", "Fly" })
                Check(gameMap.Methods.Any(m => m.Name == "delete" + family && m.Parameters.Count == 2 && m.Parameters[0].ParameterType.Name == family && m.Parameters[1].ParameterType.FullName == "System.Boolean"), "Actual pooled lifetime cleanup");
            using var encoded = new MemoryStream(); module.Write(encoded);
            Check(encoded.Length > 0, "Transformed game metadata could not encode");
            Console.WriteLine("Actual game IL audit passed; metadata parsed/rewritten in memory, never loaded or executed.");
        }
        using (var hooks = new PlacementIl(runtime))
        {
            EngineInterface.PlaceMapperItem(0, 10, 20, 1, 0, false, false, 2);
            Check(runtime.Entries == 1 && runtime.Exits == 1 && runtime.Depth == 0, "Normal placement scope");
            try { EngineInterface.PlaceMapperItem(2, 10, 20, 1, 0, false, false, 2); }
            catch (InvalidOperationException) { }
            Check(runtime.Entries == 2 && runtime.Exits == 2 && runtime.Depth == 0, "Throwing native operation leaks scope");
            EngineInterface.PlaceMapperItem(3, 10, 20, 1, 0, false, false, 2);
            Check(runtime.Entries == 4 && runtime.Exits == 4 && runtime.Depth == 0 && runtime.MaximumDepth == 2, "Nested placement scope");
            EngineInterface.PlaceMapperItem(4, 10, 20, 1, 0, false, false, 2);
            Check(runtime.Entries == 5 && runtime.Exits == 5 && runtime.Depth == 0, "Early return leaks scope");
            int callsBeforeRejection = EngineInterface.NativeCalls;
            EngineInterface.PlaceMapperItem(1, 10, 20, 1, 0, false, false, 2);
            Check(runtime.Entries == 6 && runtime.Exits == 6 && runtime.Depth == 0 && EngineInterface.NativeCalls == callsBeforeRejection, "Unsupported command reaches native placement or leaks scope");
            SpriteMapping.setGenericBuildingTileGraphic(new GameMapTile(), 55, 4, 0);
            Check(runtime.Remembered == 1, "Native tile frame capture");
            var tile = new gameTile(); var output = new TileData();
            tile.GetTileData(new Vector3Int { x = -1 }, new ITilemap(), ref output);
            tile.GetTileData(new Vector3Int { x = 10 }, new ITilemap(), ref output);
            Check(runtime.Tiles == 2, "Return branch skipped render routing");
            var map = new GameMap();
            map.addUpdateOrg(1, 10, 20); map.addUpdatePixie(2, 11, 21); map.addUpdateFly(3, 12, 22);
            Check(runtime.Objects == 3 && SpriteMapping.Bodies == 3 && runtime.X == 12 && runtime.Y == 22, "World draw forwards original exactly once");
            map.processTestMap();
            Check(runtime.Ghosts == 2 && SpriteMapping.Bodies == 5, "Cursor draw forwards original exactly once");
            map.deleteOrg(new Org(), true);
            Check(runtime.Detached == 1, "Pooled world lifetime cleanup");
        }
        EngineInterface.PlaceMapperItem(0, 0, 0, 0, 0, false, false, 2);
        Check(runtime.Entries == 6, "Disposal did not restore stub methods");
        Console.WriteLine($"Managed placement IL contracts passed: {count} assertions. Synthetic methods only; no game launched.");
        return 0;
    }
    private static void CheckManagedAssemblyPaths()
    {
        string root = Path.Combine(Path.GetTempPath(), "lf-managed-path-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        string path = Path.Combine(root, "Assembly-CSharp.dll");
        try
        {
            void WriteAssembly(string name)
            {
                using var fixture = AssemblyDefinition.CreateAssembly(new AssemblyNameDefinition(name, new Version(1, 0, 0, 0)), name, ModuleKind.Dll);
                fixture.Write(path);
            }
            void Reject(Action action, string message)
            {
                try { action(); } catch (InvalidOperationException) { Check(true, message); return; }
                throw new Exception(message);
            }
            WriteAssembly("Assembly-CSharp");
            var loaded = Assembly.Load(File.ReadAllBytes(path));
            Check(string.IsNullOrEmpty(loaded.Location), "Synthetic memory-loaded assembly must reproduce the empty-location failure");
            Check(ManagedGameAssembly.InstalledFile(loaded, root) == path, "Resolve installed module when loaded Location is empty");
            Reject(() => ManagedGameAssembly.InstalledFile(loaded, ""), "Missing managed directory must fail explicitly");
            Reject(() => ManagedGameAssembly.InstalledFile(typeof(Program).Assembly, root), "Wrong loaded assembly must be rejected");
            WriteAssembly("Assembly-CSharp");
            Reject(() => ManagedGameAssembly.InstalledFile(loaded, root), "Same name/version with a different MVID must be rejected");
            WriteAssembly("UnrelatedFixture");
            Reject(() => ManagedGameAssembly.InstalledFile(loaded, root), "Wrong installed assembly must be rejected");
        }
        finally
        {
            if (File.Exists(path)) File.Delete(path);
            Directory.Delete(root);
        }
    }
}

public static class EngineInterface
{
    public static int NativeCalls;
    private static readonly object gate = new();
    [MethodImpl(MethodImplOptions.NoInlining)]
    public static void PlaceMapperItem(int mapper, int x, int y, int size, int player, bool inGame, bool constructing, int mouse)
    {
        lock (gate)
        {
            NativeCalls++;
            if (mapper == 2) throw new InvalidOperationException("Synthetic rejected operation");
            if (mapper == 3) PlaceMapperItem(0, x, y, size, player, inGame, constructing, mouse);
            if (mapper == 4) return;
            GC.KeepAlive(gate);
        }
    }
}
public class GameMapTile { }
public class GameSprite { }
public class Org : GameSprite { }
public class Pixie : GameSprite { }
public class Fly : GameSprite { }
public static class SpriteMapping
{
    public static int Bodies;
    [MethodImpl(MethodImplOptions.NoInlining)]
    public static void setGenericBuildingTileGraphic(GameMapTile tile, int file, int image, int light) { GC.KeepAlive(tile); }
    [MethodImpl(MethodImplOptions.NoInlining)]
    public static void SetBodySprite(SpriteRenderer renderer, int file, int image, int colour, bool alternate, int chop, int transparency) { Bodies++; }
}
public class gameTile
{
    [MethodImpl(MethodImplOptions.NoInlining)]
    public void GetTileData(Vector3Int location, ITilemap map, ref TileData data) { if (location.x < 0) return; data.sprite = 1; }
}
public class GameMap
{
    private readonly SpriteRenderer renderer = new();
    [MethodImpl(MethodImplOptions.NoInlining)] public void addUpdateOrg(int id, int x, int y) => SpriteMapping.SetBodySprite(renderer, 70, 1, 0, false, 0, 0);
    [MethodImpl(MethodImplOptions.NoInlining)] public void addUpdatePixie(int id, int x, int y) => SpriteMapping.SetBodySprite(renderer, 70, 1, 0, false, 0, 0);
    [MethodImpl(MethodImplOptions.NoInlining)] public void addUpdateFly(int id, int x, int y) => SpriteMapping.SetBodySprite(renderer, 70, 1, 0, false, 0, 0);
    [MethodImpl(MethodImplOptions.NoInlining)] public void processTestMap()
    { SpriteMapping.SetBodySprite(renderer, 70, 1, 0, false, 0, 0); SpriteMapping.SetBodySprite(renderer, 70, 2, 0, false, 0, 0); }
    [MethodImpl(MethodImplOptions.NoInlining)] public void deleteOrg(Org value, bool remove) { GC.KeepAlive(value); }
    [MethodImpl(MethodImplOptions.NoInlining)] public void deletePixie(Pixie value, bool remove) { GC.KeepAlive(value); }
    [MethodImpl(MethodImplOptions.NoInlining)] public void deleteFly(Fly value, bool remove) { GC.KeepAlive(value); }
}
namespace UnityEngine { public class SpriteRenderer { } public struct Vector3Int { public int x, y, z; } }
namespace UnityEngine.Tilemaps { public class ITilemap { } public struct TileData { public int sprite; } }
namespace LandscapeFramework.Game
{
    internal sealed class WorldPlacement
    {
        internal int Entries, Exits, Depth, MaximumDepth, Remembered, Tiles, Objects, X, Y, Ghosts, Detached;
        internal bool Enter(int mapper, bool game, bool constructing, int mouse) { Entries++; Depth++; MaximumDepth = Math.Max(MaximumDepth, Depth); return mapper != 1; }
        internal void Exit() { Exits++; Depth--; }
        internal void RememberFrame(GameMapTile tile, int file, int image, int light) { Remembered++; }
        internal void RouteTile(Vector3Int location, ref TileData output) { Tiles++; }
        internal void DrawObject(SpriteRenderer renderer, int file, int image, int colour, bool alternate, int chop, int transparency, GameMap map, int id, int x, int y)
        { SpriteMapping.SetBodySprite(renderer, file, image, colour, alternate, chop, transparency); Objects++; X = x; Y = y; }
        internal void DrawGhost(SpriteRenderer renderer, int file, int image, int colour, bool alternate, int chop, int transparency)
        { SpriteMapping.SetBodySprite(renderer, file, image, colour, alternate, chop, transparency); Ghosts++; }
        internal void DetachObject(GameSprite value) { Detached++; }
    }
}
