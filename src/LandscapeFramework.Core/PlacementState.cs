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
    public int TerrainCount { get { lock (gate) return terrain.Count; } }
    public int ObjectCount { get { lock (gate) return objects.Count; } }
    private static int Cell(int x, int y)
    {
        if (x < 0 || y < 0 || x >= Extent || y >= Extent) throw new ArgumentOutOfRangeException(nameof(x));
        return y * Extent + x;
    }
    private static long Key(int x, int y, ushort kind) => ((long)Cell(x, y) << 16) | kind;
    public string Ground(int x, int y)
    { lock (gate) return terrain.TryGetValue(Cell(x, y), out var id) ? id : Identity.NativeLandscape; }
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
            if (capturedLandscape != Identity.NativeLandscape)
            {
                if (objects.Count >= 4000) throw new InvalidOperationException("Native vegetation identity capacity reached.");
                objects[key] = new PlacedObject(x, y, kind, globalId, capturedLandscape);
            }
        }
    }
    public void RemoveObject(int x, int y, ushort kind, uint expectedGlobalId)
    {
        long key = Key(x, y, kind);
        lock (gate)
            if (objects.TryGetValue(key, out var record) && record.GlobalId == expectedGlobalId) objects.Remove(key);
    }
    public byte[] Save()
    {
        lock (gate)
        {
            using var output = new MemoryStream(); using var writer = new BinaryWriter(output, Encoding.UTF8, true);
            writer.Write(0x5053464c); writer.Write((ushort)1); writer.Write(terrain.Count); writer.Write(objects.Count);
            foreach (var pair in terrain.OrderBy(p => p.Key)) { writer.Write(pair.Key); WriteId(writer, pair.Value); }
            foreach (var pair in objects.OrderBy(p => p.Key))
            {
                var value = pair.Value; writer.Write(Cell(value.X, value.Y)); writer.Write(value.Kind);
                writer.Write(value.GlobalId); WriteId(writer, value.Landscape);
            }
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
            if (reader.ReadInt32() != 0x5053464c || reader.ReadUInt16() != 1) throw new FormatException("Unsupported placement metadata.");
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
            if (input.Position != input.Length) throw new FormatException("Trailing placement bytes.");
            return result;
        }
        catch (Exception error) when (error is EndOfStreamException || error is ArgumentException || error is DecoderFallbackException)
        { throw new FormatException("Invalid placement metadata.", error); }
    }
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
