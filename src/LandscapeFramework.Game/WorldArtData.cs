using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;

namespace LandscapeFramework.Game;

internal sealed class WorldFrameData
{
    internal string Name = "";
    internal int Group, Frame;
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
    internal IEnumerable<WorldFrameData> Read(string editor, string expectedHash, string gameHash,
        Func<string, (ImportedResource Resource, byte[] Bytes)> read)
    {
        string path = PackReader.Inside(editor, "world.json");
        if (new FileInfo(path).Length > 8 * 1024 * 1024 || PackReader.Hash(path) != expectedHash) throw new FormatException("European world definition changed.");
        using var document = JsonDocument.Parse(File.ReadAllText(path)); var root = document.RootElement;
        if (root.GetProperty("schema").GetInt32() != 1 || root.GetProperty("landscape").GetString() != "sh1de:european" ||
            root.GetProperty("native_assembly_sha256").GetString() != gameHash) throw new FormatException("Unsupported world bindings.");
        foreach (var command in root.GetProperty("commands").EnumerateArray()) Commands.Add(command.GetString()!);
        var rows = root.GetProperty("resources"); Total = rows.GetArrayLength();
        if (Total < 1 || Total > 10000) throw new FormatException("Invalid world resource count.");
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
        reading = "";
    }
}
