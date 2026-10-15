using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;

namespace LandscapeFramework.Core;

/// <summary>
/// Sparse visual identities indexed by native map coordinates. Selection affects
/// later paint operations only; this class never writes terrain gameplay data.
/// All calls belong to one editor thread. The adapter commits identity only after
/// native painting succeeds and must coordinate native undo with this history.
/// </summary>
public sealed class TerrainMap
{
    private const int MaxDimension = 2048;
    private readonly Dictionary<int, string> cells = new();
    private readonly Stack<Change[]> undo = new();
    private readonly Stack<Change[]> redo = new();
    private readonly TemplateRegistry registry;
    public int Width { get; }
    public int Height { get; }
    public string SelectedTemplate { get; private set; } = Identity.NativeLandscape;

    private readonly struct Change
    {
        public readonly int Index;
        public readonly string Before;
        public readonly string After;
        public Change(int index, string before, string after)
        { Index = index; Before = before; After = after; }
    }

    public TerrainMap(int width, int height, TemplateRegistry registry)
    {
        if (width < 1 || height < 1 || width > MaxDimension || height > MaxDimension)
            throw new ArgumentOutOfRangeException(nameof(width));
        Width = width;
        Height = height;
        this.registry = registry ?? throw new ArgumentNullException(nameof(registry));
    }

    private int Index(int x, int y)
    {
        if (x < 0 || y < 0 || x >= Width || y >= Height) throw new ArgumentOutOfRangeException(nameof(x));
        return y * Width + x;
    }
    private string At(int index) => cells.TryGetValue(index, out var id) ? id : Identity.NativeLandscape;
    public string TemplateAt(int x, int y) => At(Index(x, y));
    private void Set(int index, string id)
    {
        if (id == Identity.NativeLandscape) cells.Remove(index);
        else cells[index] = id;
    }

    public void Select(string templateId)
    {
        Identity.Check(templateId);
        if (!registry.Contains(templateId)) throw new InvalidOperationException("Landscape pack is unavailable: " + templateId);
        SelectedTemplate = templateId;
    }

    public void Paint(IEnumerable<(int X, int Y)> coordinates)
    {
        if (coordinates == null) throw new ArgumentNullException(nameof(coordinates));
        var selected = SelectedTemplate;
        // Validate the entire batch before modifying any cell.
        var changes = coordinates.Select(p => Index(p.X, p.Y)).Distinct().OrderBy(i => i)
            .Where(i => At(i) != selected)
            .Select(i => new Change(i, At(i), selected)).ToArray();
        if (changes.Length == 0) return;
        foreach (var change in changes) Set(change.Index, change.After);
        undo.Push(changes);
        redo.Clear();
    }

    public bool Undo()
    {
        if (undo.Count == 0) return false;
        var changes = undo.Pop();
        foreach (var change in changes) Set(change.Index, change.Before);
        redo.Push(changes);
        return true;
    }

    public bool Redo()
    {
        if (redo.Count == 0) return false;
        var changes = redo.Pop();
        foreach (var change in changes) Set(change.Index, change.After);
        undo.Push(changes);
        return true;
    }

    public IReadOnlyList<string> MissingTemplates => cells.Values.Distinct()
        .Where(id => !registry.Contains(id)).OrderBy(id => id, StringComparer.Ordinal).ToArray();

    public FrameResolution Resolve(int x, int y, NativeFrame frame)
    {
        var id = TemplateAt(x, y);
        if (id == Identity.NativeLandscape) return new FrameResolution(ResolutionKind.Native, id);
        if (!registry.TryGet(id, out var template)) return new FrameResolution(ResolutionKind.MissingTemplate, id);
        if (!template!.Frames.TryGetValue(frame, out var asset)) return new FrameResolution(ResolutionKind.MissingBinding, id);
        return new FrameResolution(ResolutionKind.Imported, id, asset);
    }

    /// <summary>
    /// LFMP v1, little endian: magic, version, dimensions, UTF-8 ID table,
    /// sorted sparse (cell index, ID index) records. Selection and undo are
    /// session state. Streams remain open. Output is independent of UI order.
    /// </summary>
    public void Save(Stream output)
    {
        var ids = cells.Values.Distinct().OrderBy(id => id, StringComparer.Ordinal).ToArray();
        var table = ids.Select((id, index) => (id, index)).ToDictionary(p => p.id, p => p.index);
        using var writer = new BinaryWriter(output, Encoding.UTF8, leaveOpen: true);
        writer.Write(new byte[] { 76, 70, 77, 80 });
        writer.Write(1);
        writer.Write(Width);
        writer.Write(Height);
        writer.Write(ids.Length);
        foreach (var id in ids)
        {
            var encoded = Encoding.UTF8.GetBytes(id);
            writer.Write((ushort)encoded.Length);
            writer.Write(encoded);
        }
        writer.Write(cells.Count);
        foreach (var pair in cells.OrderBy(pair => pair.Key))
        { writer.Write(pair.Key); writer.Write(table[pair.Value]); }
    }

    public static TerrainMap Load(Stream input, TemplateRegistry registry)
    {
        try
        {
            using var reader = new BinaryReader(input, new UTF8Encoding(false, true), leaveOpen: true);
            if (!reader.ReadBytes(4).SequenceEqual(new byte[] { 76, 70, 77, 80 }) || reader.ReadInt32() != 1)
                throw new FormatException("Unsupported terrain identity format; preserve the original payload.");
            var map = new TerrainMap(reader.ReadInt32(), reader.ReadInt32(), registry);
            int idCount = reader.ReadInt32();
            if (idCount < 0 || idCount > map.Width * map.Height) throw new FormatException("Invalid ID table size.");
            var ids = new string[idCount];
            var seen = new HashSet<string>(StringComparer.Ordinal);
            for (int i = 0; i < ids.Length; i++)
            {
                int length = reader.ReadUInt16();
                if (length < 1 || length > 128) throw new FormatException("Invalid ID length.");
                var bytes = reader.ReadBytes(length);
                if (bytes.Length != length) throw new EndOfStreamException();
                ids[i] = Identity.Check(new UTF8Encoding(false, true).GetString(bytes));
                if (ids[i] == Identity.NativeLandscape || !seen.Add(ids[i])) throw new FormatException("Duplicate or reserved ID.");
            }
            int count = reader.ReadInt32();
            if (count < 0 || count > map.Width * map.Height) throw new FormatException("Invalid cell count.");
            int previous = -1;
            for (int i = 0; i < count; i++)
            {
                int index = reader.ReadInt32();
                int id = reader.ReadInt32();
                if (index <= previous || index >= map.Width * map.Height || id < 0 || id >= ids.Length)
                    throw new FormatException("Invalid, unsorted or duplicate cell record.");
                map.cells.Add(index, ids[id]);
                previous = index;
            }
            if (input.ReadByte() != -1) throw new FormatException("Unexpected trailing identity data.");
            return map;
        }
        catch (Exception error) when (error is EndOfStreamException || error is ArgumentException || error is DecoderFallbackException)
        {
            throw new FormatException("Malformed terrain identities; preserve the original payload.", error);
        }
    }
}
