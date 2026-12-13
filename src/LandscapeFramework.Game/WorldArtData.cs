using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;

namespace LandscapeFramework.Game;

internal sealed class WorldFrameData
{
    internal string Name = "";
    internal int Group, Frame;
    /// <summary>Named-family rows carry their family. PhaseEnd marks when the editor terrain art can be published.</summary>
    internal string Family = "";
    internal const int NamedRow = -1, PhaseEnd = -2;
    internal ImportedResource Resource = null!;
    internal byte[] Bytes = null!;
}

// No Unity or Steam calls. Hash the bytes that will actually be decoded, with a
// bounded read-ahead queue in BackgroundLoad. Do not retain every PNG in memory.
internal sealed class WorldArtData
{
    internal readonly HashSet<string> Commands = new(StringComparer.Ordinal);
    internal int Total { get; private set; }
    internal long Bytes { get; private set; }
    private volatile string reading = "";
    internal string Reading => reading;
    internal int NamedTotal { get; private set; }
    internal IEnumerable<WorldFrameData> Read(string editor, string expectedHash, string gameHash,
        Func<string, (ImportedResource Resource, byte[] Bytes)> read, IReadOnlyList<(string Id, string Name)>? named = null)
    {
        string path = PackReader.Inside(editor, "world.json");
        if (new FileInfo(path).Length > 8 * 1024 * 1024 || PackReader.Hash(path) != expectedHash) throw new FormatException("European world definition changed.");
        using var document = JsonDocument.Parse(File.ReadAllText(path)); var root = document.RootElement;
        if (root.GetProperty("schema").GetInt32() != 1 || root.GetProperty("landscape").GetString() != "sh1de:european" ||
            root.GetProperty("native_assembly_sha256").GetString() != gameHash) throw new FormatException("Unsupported world bindings.");
        foreach (var command in root.GetProperty("commands").EnumerateArray()) Commands.Add(command.GetString()!);
        var rows = root.GetProperty("resources"); Total = rows.GetArrayLength() + (named?.Count ?? 0);
        NamedTotal = named?.Count ?? 0;
        int worldRows = rows.GetArrayLength();
        if (worldRows < 1 || worldRows > 10000 || NamedTotal > 20000) throw new FormatException("Invalid world resource count.");
        var names = new HashSet<string>(StringComparer.Ordinal); var frames = new HashSet<long>();
        foreach (var row in rows.EnumerateArray())
        {
            string name = row.GetProperty("native_name").GetString()!;
            int group = row.GetProperty("native_group").GetInt32(), frame = row.GetProperty("native_frame").GetInt32();
            if (group < 0 || group > 233 || frame < 0 || frame > 10000 || !names.Add(name) || !frames.Add(((long)group << 32) | (uint)frame)) throw new FormatException("Invalid or duplicate native frame binding.");
            reading = name;
            var loaded = read(row.GetProperty("id").GetString()!); var resource = loaded.Resource;
            if (resource.SourceType != "Sprite" || resource.SourceName != name || resource.Width > 2048 || resource.Height > 2048 || resource.Width < 1 || resource.Height < 1)
                throw new FormatException("World source binding mismatch or excessive image dimensions.");
            Bytes += loaded.Bytes.Length;
            yield return new WorldFrameData { Name = name, Group = group, Frame = frame, Resource = resource, Bytes = loaded.Bytes };
        }
        // Rocky terrain needs its same-named art before the first European stroke.
        if (named != null)
            foreach (var row in ReadNamedFrames(named, read, rockyTerrain: true)) yield return row;
        yield return new WorldFrameData { Group = WorldFrameData.PhaseEnd };
        if (named != null)
            foreach (var row in ReadNamedFrames(named, read, rockyTerrain: false)) yield return row;
        reading = "";
    }

    private IEnumerable<WorldFrameData> ReadNamedFrames(IReadOnlyList<(string Id, string Name)> named,
        Func<string, (ImportedResource Resource, byte[] Bytes)> read, bool rockyTerrain)
    {
        foreach (var (id, name) in named)
        {
            string? family = NamedFamilies.Family(name);
            if (family == null || (family == "tile_rocks8") != rockyTerrain) continue;
            reading = name;
            var loaded = read(id); var resource = loaded.Resource;
            if (resource.SourceType != "Sprite" || resource.SourceName != name || resource.Width > 2048 || resource.Height > 2048 || resource.Width < 1 || resource.Height < 1)
                throw new FormatException("Named source binding mismatch or excessive image dimensions: " + name);
            Bytes += loaded.Bytes.Length;
            yield return new WorldFrameData { Name = name, Group = WorldFrameData.NamedRow, Family = family, Resource = resource, Bytes = loaded.Bytes };
        }
    }
}
