using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;

namespace LandscapeFramework.Core;

/// <summary>Persistent visual identities. Call only for accepted native writes or
/// validated object creation. Selection is deliberately absent from this type.</summary>
public sealed class PlacementState
{
    public const int Extent = 800;
    private readonly object gate = new();
    private readonly Dictionary<int, string> terrain = new();
    private readonly Dictionary<long, PlacedObject> objects = new();
    private readonly Dictionary<int, long> objectCells = new();
    // Version 2 (0.3.8): animals by native unit id + lifetime, buildings by native
    // building id + lifetime, walls by cell. Buildings and walls keep their
    // Crusader decisions too, so a decision is never re-read from changed ground.
    private readonly Dictionary<int, PlacedRecord> units = new();
    private readonly Dictionary<int, PlacedRecord> buildings = new();
    private readonly Dictionary<int, string> walls = new();
    public const int MaximumUnits = 65536, MaximumBuildings = 65536;
    public int TerrainCount { get { lock (gate) return terrain.Count; } }
    public int ObjectCount { get { lock (gate) return objects.Count; } }
    public int UnitCount { get { lock (gate) return units.Count; } }
    public int BuildingCount { get { lock (gate) return buildings.Count; } }
    public int WallCount { get { lock (gate) return walls.Count; } }
    /// <summary>Whether this map stores any placement records, including native structure decisions.</summary>
    public bool HasRecords
    { get { lock (gate) return terrain.Count != 0 || objects.Count != 0 || units.Count != 0 || buildings.Count != 0 || walls.Count != 0; } }
    private static int Cell(int x, int y)
    {
        if (x < 0 || y < 0 || x >= Extent || y >= Extent) throw new ArgumentOutOfRangeException(nameof(x));
        return y * Extent + x;
    }
    private static long Key(int x, int y, ushort kind) => ((long)Cell(x, y) << 16) | kind;
    public string Ground(int x, int y)
    { lock (gate) return terrain.TryGetValue(Cell(x, y), out var id) ? id : Identity.NativeLandscape; }
    /// <summary>Distinct ground styles in this map, copied under the state lock for load-time resource preparation.</summary>
    public IReadOnlyList<string> SnapshotTerrainLandscapes()
    { lock (gate) return terrain.Values.Distinct(StringComparer.Ordinal).ToArray(); }
    /// <summary>Whether a saved vegetation, unit, building or wall record uses this style, independently of ground styles.</summary>
    public bool HasNonTerrainLandscape(string landscape)
    {
        lock (gate)
            return objects.Values.Any(value => value.Landscape == landscape) || units.Values.Any(value => value.Landscape == landscape)
                || buildings.Values.Any(value => value.Landscape == landscape) || walls.ContainsValue(landscape);
    }
    public void AcceptGround(int x, int y, string capturedLandscape)
    {
        Identity.Check(capturedLandscape);
        int cell = Cell(x, y);
        lock (gate)
        {
            if (capturedLandscape == Identity.NativeLandscape) terrain.Remove(cell);
            else terrain[cell] = capturedLandscape;
        }
    }
    public PlacedObject? ObjectAt(int x, int y, ushort kind)
    { lock (gate) return objects.TryGetValue(Key(x, y, kind), out var value) ? value : null; }
    /// <summary>The one vegetation record at a cell, whatever its native kind.</summary>
    public PlacedObject? ObjectAtCell(int x, int y)
    { lock (gate) return objectCells.TryGetValue(Cell(x, y), out long key) && objects.TryGetValue(key, out var value) ? value : null; }

    public void AcceptUnit(int id, uint globalId, ushort type, string capturedLandscape)
    {
        if (id <= 0 || globalId == 0) throw new ArgumentException("A live native unit identity is required.");
        Identity.Check(capturedLandscape);
        lock (gate)
        {
            if (capturedLandscape == Identity.NativeLandscape) { units.Remove(id); return; }
            if (!units.ContainsKey(id) && units.Count >= MaximumUnits) throw new InvalidOperationException("Unit identity capacity reached.");
            units[id] = new PlacedRecord(id, globalId, type, capturedLandscape);
        }
    }
    /// <summary>Recorded landscape of a live unit, or null when the id now holds another lifetime.</summary>
    public string? UnitLandscape(int id, uint globalId)
    { lock (gate) return units.TryGetValue(id, out var value) && value.GlobalId == globalId ? value.Landscape : null; }
    /// <summary>Drops a record whose unit id now holds a different lifetime.</summary>
    public void ForgetStaleUnit(int id, uint liveGlobalId)
    { lock (gate) if (units.TryGetValue(id, out var value) && value.GlobalId != liveGlobalId) units.Remove(id); }
    public void RemoveUnit(int id, uint globalId)
    { lock (gate) if (units.TryGetValue(id, out var value) && value.GlobalId == globalId) units.Remove(id); }
    public IReadOnlyList<PlacedRecord> SnapshotUnits()
    { lock (gate) return units.OrderBy(pair => pair.Key).Select(pair => pair.Value).ToArray(); }
    public void RebindUnit(int id, uint expectedSavedId, uint loadedNativeId)
    {
        if (loadedNativeId == 0) throw new ArgumentException("A live native identity is required.");
        lock (gate)
            if (units.TryGetValue(id, out var value) && value.GlobalId == expectedSavedId)
                units[id] = new PlacedRecord(id, loadedNativeId, value.Kind, value.Landscape);
    }

    public void AcceptBuilding(int id, uint globalId, ushort type, string decidedLandscape)
    {
        if (id <= 0 || globalId == 0) throw new ArgumentException("A live native building identity is required.");
        Identity.Check(decidedLandscape);
        lock (gate)
        {
            if (!buildings.ContainsKey(id) && buildings.Count >= MaximumBuildings) throw new InvalidOperationException("Building identity capacity reached.");
            buildings[id] = new PlacedRecord(id, globalId, type, decidedLandscape);
        }
    }
    public string? BuildingLandscape(int id, uint globalId)
    { lock (gate) return buildings.TryGetValue(id, out var value) && value.GlobalId == globalId ? value.Landscape : null; }
    public IReadOnlyList<PlacedRecord> SnapshotBuildings()
    { lock (gate) return buildings.OrderBy(pair => pair.Key).Select(pair => pair.Value).ToArray(); }
    public void RebindBuilding(int id, uint expectedSavedId, uint loadedNativeId)
    {
        if (loadedNativeId == 0) throw new ArgumentException("A live native identity is required.");
        lock (gate)
            if (buildings.TryGetValue(id, out var value) && value.GlobalId == expectedSavedId)
                buildings[id] = new PlacedRecord(id, loadedNativeId, value.Kind, value.Landscape);
    }

    public string? WallAt(int x, int y)
    { lock (gate) return walls.TryGetValue(Cell(x, y), out var id) ? id : null; }
    public void AcceptWall(int x, int y, string decidedLandscape)
    { Identity.Check(decidedLandscape); int cell = Cell(x, y); lock (gate) walls[cell] = decidedLandscape; }
    public void RemoveWall(int x, int y) { int cell = Cell(x, y); lock (gate) walls.Remove(cell); }
    public IReadOnlyList<PlacedObject> SnapshotObjects()
    { lock (gate) return objects.OrderBy(pair => pair.Key).Select(pair => pair.Value).ToArray(); }
    public void RebindObject(int x, int y, ushort kind, uint expectedSavedId, uint loadedNativeId)
    {
        if (loadedNativeId == 0) throw new ArgumentException("A live native identity is required.");
        long key = Key(x, y, kind);
        lock (gate)
            if (objects.TryGetValue(key, out var value) && value.GlobalId == expectedSavedId)
                objects[key] = new PlacedObject(x, y, kind, loadedNativeId, value.Landscape);
    }
    public void AcceptObject(int x, int y, ushort kind, uint globalId, string capturedLandscape)
    {
        if (globalId == 0 || kind == 0) throw new ArgumentException("A live native object identity is required.");
        Identity.Check(capturedLandscape);
        long key = Key(x, y, kind);
        lock (gate)
        {
            // A replacement at this coordinate starts a new lifetime. Old object
            // kinds cannot reappear after a delete/replant or pooled-slot reuse.
            foreach (long old in objects.Keys.Where(k => k >> 16 == key >> 16).ToArray()) objects.Remove(old);
            objectCells.Remove((int)(key >> 16));
            if (capturedLandscape != Identity.NativeLandscape)
            {
                if (objects.Count >= 4000) throw new InvalidOperationException("Native vegetation identity capacity reached.");
                objects[key] = new PlacedObject(x, y, kind, globalId, capturedLandscape);
                objectCells[(int)(key >> 16)] = key;
            }
        }
    }
    public void RemoveObject(int x, int y, ushort kind, uint expectedGlobalId)
    {
        long key = Key(x, y, kind);
        lock (gate)
            if (objects.TryGetValue(key, out var record) && record.GlobalId == expectedGlobalId)
            { objects.Remove(key); objectCells.Remove((int)(key >> 16)); }
    }
    public byte[] Save()
    {
        lock (gate)
        {
            using var output = new MemoryStream(); using var writer = new BinaryWriter(output, Encoding.UTF8, true);
            writer.Write(0x5053464c); writer.Write((ushort)2); writer.Write(terrain.Count); writer.Write(objects.Count);
            foreach (var pair in terrain.OrderBy(p => p.Key)) { writer.Write(pair.Key); WriteId(writer, pair.Value); }
            foreach (var pair in objects.OrderBy(p => p.Key))
            {
                var value = pair.Value; writer.Write(Cell(value.X, value.Y)); writer.Write(value.Kind);
                writer.Write(value.GlobalId); WriteId(writer, value.Landscape);
            }
            foreach (var table in new[] { units, buildings })
            {
                writer.Write(table.Count);
                foreach (var pair in table.OrderBy(p => p.Key))
                { writer.Write(pair.Key); writer.Write(pair.Value.GlobalId); writer.Write(pair.Value.Kind); WriteId(writer, pair.Value.Landscape); }
            }
            writer.Write(walls.Count);
            foreach (var pair in walls.OrderBy(p => p.Key)) { writer.Write(pair.Key); WriteId(writer, pair.Value); }
            writer.Flush(); return output.ToArray();
        }
    }
    private static void WriteId(BinaryWriter writer, string id)
    { byte[] bytes = Encoding.UTF8.GetBytes(id); writer.Write((ushort)bytes.Length); writer.Write(bytes); }
    private static string ReadId(BinaryReader reader)
    {
        int length = reader.ReadUInt16();
        if (length < 3 || length > 128) throw new FormatException("Invalid landscape ID length.");
        byte[] bytes = reader.ReadBytes(length);
        if (bytes.Length != length) throw new EndOfStreamException();
        return Identity.Check(new UTF8Encoding(false, true).GetString(bytes));
    }
    public static PlacementState Load(byte[] bytes)
    {
        if (bytes == null || bytes.Length > 128 * 1024 * 1024) throw new FormatException("Placement metadata size.");
        var result = new PlacementState();
        try
        {
            using var input = new MemoryStream(bytes, false); using var reader = new BinaryReader(input, Encoding.UTF8);
            if (reader.ReadInt32() != 0x5053464c) throw new FormatException("Unsupported placement metadata.");
            ushort version = reader.ReadUInt16();
            if (version != 1 && version != 2) throw new FormatException("Unsupported placement metadata.");
            int groundCount = reader.ReadInt32(), objectCount = reader.ReadInt32();
            if (groundCount < 0 || groundCount > Extent * Extent || objectCount < 0 || objectCount > 4000) throw new FormatException("Placement record count.");
            for (int i = 0; i < groundCount; i++)
            {
                int cell = reader.ReadInt32(); if (cell < 0 || cell >= Extent * Extent || result.terrain.ContainsKey(cell)) throw new FormatException("Duplicate/invalid ground cell.");
                string id = ReadId(reader); if (id == Identity.NativeLandscape) throw new FormatException("Redundant native record.");
                result.terrain.Add(cell, id);
            }
            var occupied = new HashSet<int>();
            for (int i = 0; i < objectCount; i++)
            {
                int cell = reader.ReadInt32(); ushort kind = reader.ReadUInt16(); uint global = reader.ReadUInt32();
                string id = ReadId(reader);
                if (cell < 0 || cell >= Extent * Extent || !occupied.Add(cell) || kind == 0 || global == 0 || id == Identity.NativeLandscape) throw new FormatException("Invalid object identity.");
                result.AcceptObject(cell % Extent, cell / Extent, kind, global, id);
            }
            if (version >= 2)
            {
                foreach (var (table, limit, nativeAllowed) in new[] { (result.units, MaximumUnits, false), (result.buildings, MaximumBuildings, true) })
                {
                    int count = reader.ReadInt32(); if (count < 0 || count > limit) throw new FormatException("Placement record count.");
                    for (int i = 0; i < count; i++)
                    {
                        int id = reader.ReadInt32(); uint global = reader.ReadUInt32(); ushort kind = reader.ReadUInt16(); string landscape = ReadId(reader);
                        if (id <= 0 || global == 0 || table.ContainsKey(id) || (!nativeAllowed && landscape == Identity.NativeLandscape)) throw new FormatException("Invalid unit/building identity.");
                        table.Add(id, new PlacedRecord(id, global, kind, landscape));
                    }
                }
                int wallCount = reader.ReadInt32(); if (wallCount < 0 || wallCount > Extent * Extent) throw new FormatException("Placement record count.");
                for (int i = 0; i < wallCount; i++)
                {
                    int cell = reader.ReadInt32(); if (cell < 0 || cell >= Extent * Extent || result.walls.ContainsKey(cell)) throw new FormatException("Duplicate/invalid wall cell.");
                    result.walls.Add(cell, ReadId(reader));
                }
            }
            if (input.Position != input.Length) throw new FormatException("Trailing placement bytes.");
            return result;
        }
        catch (Exception error) when (error is EndOfStreamException || error is ArgumentException || error is DecoderFallbackException)
        { throw new FormatException("Invalid placement metadata.", error); }
    }
}

/// <summary>A unit or building identity: native id, native lifetime, native type.</summary>
public sealed class PlacedRecord
{
    public int Id { get; }
    public uint GlobalId { get; }
    public ushort Kind { get; }
    public string Landscape { get; }
    internal PlacedRecord(int id, uint global, ushort kind, string landscape)
    { Id = id; GlobalId = global; Kind = kind; Landscape = landscape; }
}

public sealed class PlacedObject
{
    public int X { get; }
    public int Y { get; }
    public ushort Kind { get; }
    public uint GlobalId { get; }
    public string Landscape { get; }
    internal PlacedObject(int x, int y, ushort kind, uint global, string landscape)
    { X = x; Y = y; Kind = kind; GlobalId = global; Landscape = landscape; }
}
