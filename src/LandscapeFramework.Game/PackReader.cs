using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text.Json;
using System.Xml;
using System.Xml.Linq;
using LandscapeFramework.Core;

namespace LandscapeFramework.Game;

// This file contains no Unity or Noesis calls and is linked into the offline tests.
public sealed class EditorPack
{
    public EditorPaletteDefinition Palette { get; }
    public IReadOnlyDictionary<string, GuiCrop> Crops { get; }
    public bool RequiresSh1De { get; }
    internal TerrainPack? Terrain { get; }
    internal EditorPack(EditorPaletteDefinition palette, Dictionary<string, GuiCrop> crops, bool requiresSh1De, TerrainPack? terrain)
    {
        Palette = palette; Crops = new ReadOnlyDictionary<string, GuiCrop>(crops);
        RequiresSh1De = requiresSh1De; Terrain = terrain;
    }
}

// Pack-local immutable bindings. The game owns the native brush and acceptance;
// a binding only selects art for a particular native ground frame.
internal sealed class TerrainPack
{
    internal readonly EditorPaletteDefinition Palette;
    internal readonly bool RequiresSh1De;
    internal readonly string ResourceRoot;
    internal readonly long TextureBytes;
    internal readonly IReadOnlyList<(int Group, int Frame, string Name, ImportedResource Asset)> Frames;
    private readonly HashSet<string> commands;
    internal bool Supports(string command) => commands.Contains(command);
    internal static bool IsGroundBrush(string command) => command == "MAPPER_GRASS" || command == "MAPPER_DIRT"
        || command == "MAPPER_LAND" || EuropeanTools.IsCoveredGround(command);

    internal TerrainPack(EditorPaletteDefinition palette, bool requiresSh1De, string resourceRoot, JsonElement assets,
        JsonElement definition, string gameHash)
    {
        Palette = palette; RequiresSh1De = requiresSh1De; ResourceRoot = resourceRoot;
        if (definition.GetProperty("schema").GetInt32() != 1 || PackReader.Text(definition, "landscape") != palette.Id
            || PackReader.Text(definition, "native_assembly_sha256") != gameHash)
            throw new FormatException("World bindings do not match the editor pack and game assembly.");
        commands = new HashSet<string>(StringComparer.Ordinal);
        var paletteCommands = new HashSet<string>(palette.Objects.Select(item => item.NativeCommand), StringComparer.Ordinal);
        foreach (var entry in definition.GetProperty("commands").EnumerateArray())
        {
            string command = entry.GetString() ?? "";
            if (!IsGroundBrush(command) || !paletteCommands.Contains(command) || !commands.Add(command))
                throw new FormatException("World command must be a unique ground brush in the editor palette: " + command);
        }
        if (commands.Count == 0) throw new FormatException("At least one mapped ground brush is required.");
        var sprites = new Dictionary<string, JsonElement>(StringComparer.Ordinal);
        foreach (var asset in assets.EnumerateArray())
            if (PackReader.Text(asset, "source_type") == "Sprite") sprites.Add(PackReader.Text(asset, "id"), asset);
        var bindings = definition.GetProperty("resources");
        if (bindings.GetArrayLength() < 1 || bindings.GetArrayLength() > 10000)
            throw new FormatException("Invalid registered terrain frame count.");
        var frames = new List<(int, int, string, ImportedResource)>();
        var knownAssets = new Dictionary<string, ImportedResource>(StringComparer.Ordinal);
        var slots = new HashSet<(int, int)>();
        var names = new HashSet<string>(StringComparer.Ordinal);
        foreach (var binding in bindings.EnumerateArray())
        {
            int group = binding.GetProperty("native_group").GetInt32(), frame = binding.GetProperty("native_frame").GetInt32();
            string name = PackReader.Text(binding, "native_name"), id = Identity.Check(PackReader.Text(binding, "id"));
            if ((group != 2 && group != 3 && group != 9 && group != 12 && group != 55 && group != 60)
                || frame < 0 || frame > 10000 || string.IsNullOrWhiteSpace(name) || name.Any(char.IsControl)
                || !slots.Add((group, frame)) || !names.Add(name))
                throw new FormatException("Invalid or duplicate native terrain frame binding.");
            if (!knownAssets.TryGetValue(id, out var resource))
            {
                if (!sprites.TryGetValue(id, out var asset)) throw new FormatException("World sprite is not in this pack: " + id);
                resource = new ImportedResource(asset, resourceRoot);
                if (resource.Width < 1 || resource.Width > 2048 || resource.Height < 1 || resource.Height > 2048
                    || !(resource.PivotX >= 0 && resource.PivotX <= 1 && resource.PivotY >= 0 && resource.PivotY <= 1))
                    throw new FormatException("Invalid terrain sprite size or pivot: " + id);
                TextureBytes += (long)resource.Width * resource.Height * 4;
                if (TextureBytes > 128L * 1024 * 1024)
                    throw new FormatException("Registered terrain textures exceed 128 MiB of decoded RGBA art.");
                knownAssets.Add(id, resource);
            }
            frames.Add((group, frame, name, resource));
        }
        Frames = frames.AsReadOnly();
    }
}

public sealed class GuiCrop
{
    public string TexturePath { get; }
    public string TextureSha256 { get; }
    public int X { get; }
    public int Y { get; }
    public int Width { get; }
    public int Height { get; }
    internal GuiCrop(string path, string hash, int x, int y, int width, int height)
    { TexturePath = path; TextureSha256 = hash; X = x; Y = y; Width = width; Height = height; }
}

public static class PackReader
{
    private static readonly XNamespace Xaml = "http://schemas.microsoft.com/winfx/2006/xaml";
    private static readonly XNamespace Presentation = "http://schemas.microsoft.com/winfx/2006/xaml/presentation";
    public static string Hash(string path)
    {
        using var file = File.OpenRead(path);
        using var sha = SHA256.Create();
        return BitConverter.ToString(sha.ComputeHash(file)).Replace("-", "").ToLowerInvariant();
    }

    // Metadata may index tens of thousands of names. Validate lexical paths
    // without stat calls; Inside must still be used immediately before file use.
    internal static string RelativePath(string root, string path)
    {
        if (string.IsNullOrWhiteSpace(path) || path.Contains("\\") || path.Contains(":") || path.StartsWith("/")
            || path.Split('/').Any(p => p == "" || p == "." || p == ".." || p.Any(char.IsControl)))
            throw new FormatException("Unsafe pack-relative path.");
        string fullRoot = Path.GetFullPath(root).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
        string full = Path.GetFullPath(Path.Combine(root, path));
        if (!full.StartsWith(fullRoot, StringComparison.OrdinalIgnoreCase)) throw new FormatException("Path escapes pack.");
        return full;
    }
    public static string Inside(string root, string path)
    {
        if ((File.GetAttributes(root) & FileAttributes.ReparsePoint) != 0) throw new FormatException("Linked pack roots are not supported.");
        string full = RelativePath(root, path);
        string fullRoot = Path.GetFullPath(root).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
        // Reject reparse points on every component; do not follow a pack symlink.
        for (string? cursor = full; cursor != null && cursor.Length >= fullRoot.Length; cursor = Path.GetDirectoryName(cursor))
            if ((File.Exists(cursor) || Directory.Exists(cursor)) && (File.GetAttributes(cursor) & FileAttributes.ReparsePoint) != 0)
                throw new FormatException("Linked pack resources are not supported.");
        return full;
    }

    private static JsonDocument Json(string path)
    {
        if (new FileInfo(path).Length > 8 * 1024 * 1024) throw new FormatException("Pack metadata exceeds 8 MiB.");
        return JsonDocument.Parse(File.ReadAllText(path), new JsonDocumentOptions { MaxDepth = 32 });
    }
    internal static string Text(JsonElement element, string key) => element.GetProperty(key).GetString()
        ?? throw new FormatException("Missing text: " + key);

    internal static byte[] ReadVerified(string path, string expectedHash, int limit, string description)
    {
        using var file = File.OpenRead(path);
        if (file.Length > limit) throw new FormatException(description + " exceeds the permitted size.");
        byte[] bytes = new byte[checked((int)file.Length)];
        for (int offset = 0; offset < bytes.Length;)
        {
            int count = file.Read(bytes, offset, bytes.Length - offset);
            if (count == 0) throw new EndOfStreamException(description + " changed while reading.");
            offset += count;
        }
        if (file.ReadByte() != -1) throw new FormatException(description + " changed while reading.");
        using var sha = SHA256.Create();
        if (BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-", "").ToLowerInvariant() != expectedHash)
            throw new FormatException(description + " has changed.");
        return bytes;
    }

    public static EditorPack Read(string root, string nativeAssemblyHash)
    {
        using var config = Json(Inside(root, "landscape.json"));
        var definition = config.RootElement;
        if (definition.GetProperty("schema").GetInt32() != 1) throw new FormatException("Unsupported landscape schema.");
        if (Text(definition, "native_assembly_sha256") != nativeAssemblyHash) throw new FormatException("Editor bindings require a different game assembly.");
        string importedRoot = Inside(root, Text(definition, "imported_pack"));
        using var manifest = Json(Inside(importedRoot, "pack.json"));
        if (manifest.RootElement.GetProperty("schema").GetInt32() != 1) throw new FormatException("Unsupported graphics schema.");
        var records = manifest.RootElement.GetProperty("assets").EnumerateArray().ToArray();
        var ids = new HashSet<string>(StringComparer.Ordinal);
        var textures = new Dictionary<string, (string Path, string Hash)>(StringComparer.Ordinal);
        var dictionaries = new List<string>();
        foreach (var asset in records)
        {
            if (!ids.Add(Identity.Check(Text(asset, "id")))) throw new FormatException("Duplicate graphics ID.");
            string path = Inside(importedRoot, Text(asset, "path"));
            string hash = Text(asset, "sha256");
            if (Hash(path) != hash) throw new FormatException("Graphic hash mismatch: " + Text(asset, "id"));
            if (Text(asset, "source_type") == "Texture2D")
                textures.Add(Text(asset, "source_name") + ".png", (path, hash));
            else if (asset.TryGetProperty("xaml_root", out var kind) && kind.GetString() == "ResourceDictionary")
                dictionaries.Add(path);
        }
        var crops = ReadCrops(dictionaries, textures);
        var objects = new List<EditorObjectDefinition>();
        foreach (var entry in definition.GetProperty("editor_objects").EnumerateArray())
        {
            var keys = entry.GetProperty("icons").EnumerateArray().Select(v => v.GetString() ?? "").ToArray();
            if (keys.Any(k => !crops.ContainsKey(k))) throw new FormatException("Editor icon missing from imported resources.");
            objects.Add(new EditorObjectDefinition(Text(entry, "id"), Text(entry, "native_element"),
                Text(entry, "native_command"), Text(entry, "label"), keys));
        }
        bool requiresSh1De = manifest.RootElement.TryGetProperty("source_game", out var sourceGame) && sourceGame.GetString() == "sh1de";
        var palette = new EditorPaletteDefinition(Text(definition, "id"), Text(definition, "label"), objects);
        TerrainPack? terrain = null;
        if (definition.TryGetProperty("world_definition_sha256", out var worldHash))
        {
            if (palette.Id == "sh1de:european") throw new FormatException("European terrain is supplied by the local SH1:DE library.");
            byte[] bytes = ReadVerified(Inside(root, "world.json"), worldHash.GetString() ?? "", 8 * 1024 * 1024, "World definition");
            int start = bytes.Length >= 3 && bytes[0] == 0xef && bytes[1] == 0xbb && bytes[2] == 0xbf ? 3 : 0;
            using var world = JsonDocument.Parse(new ReadOnlyMemory<byte>(bytes, start, bytes.Length - start), new JsonDocumentOptions { MaxDepth = 32 });
            terrain = new TerrainPack(palette, requiresSh1De, importedRoot, manifest.RootElement.GetProperty("assets"), world.RootElement, nativeAssemblyHash);
        }
        return new EditorPack(palette, crops, requiresSh1De, terrain);
    }

    private static Dictionary<string, GuiCrop> ReadCrops(IEnumerable<string> dictionaries,
        Dictionary<string, (string Path, string Hash)> textures)
    {
        var crops = new Dictionary<string, GuiCrop>(StringComparer.Ordinal);
        foreach (string path in dictionaries)
        {
            var settings = new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null, MaxCharactersInDocument = 8 * 1024 * 1024 };
            using var reader = XmlReader.Create(path, settings);
            var root = XElement.Load(reader);
            if (root.Name != Presentation + "ResourceDictionary") throw new FormatException("Expected a resource dictionary.");
            var bitmaps = new Dictionary<string, (string Path, string Hash)>(StringComparer.Ordinal);
            foreach (var image in root.Elements(Presentation + "BitmapImage"))
            {
                string filename = (string?)image.Attribute("UriSource") ?? "";
                // Only an exact imported atlas basename is accepted. No external URI/XAML execution.
                if (!textures.TryGetValue(filename, out var texture)) throw new FormatException("Atlas texture not imported: " + filename);
                bitmaps.Add((string?)image.Attribute(Xaml + "Key") ?? "", texture);
            }
            foreach (var crop in root.Elements(Presentation + "CroppedBitmap"))
            {
                string source = (string?)crop.Attribute("Source") ?? "";
                const string prefix = "{StaticResource ";
                if (!source.StartsWith(prefix, StringComparison.Ordinal) || !source.EndsWith("}", StringComparison.Ordinal)
                    || !bitmaps.TryGetValue(source.Substring(prefix.Length, source.Length - prefix.Length - 1), out var texture))
                    throw new FormatException("Unsupported crop source.");
                int[] rect = ((string?)crop.Attribute("SourceRect") ?? "").Split(',')
                    .Select(v => int.Parse(v.Trim(), NumberStyles.None, CultureInfo.InvariantCulture)).ToArray();
                if (rect.Length != 4 || rect[0] < 0 || rect[1] < 0 || rect[2] < 1 || rect[3] < 1)
                    throw new FormatException("Invalid GUI crop rectangle.");
                string key = (string?)crop.Attribute(Xaml + "Key") ?? throw new FormatException("Missing crop key.");
                crops.Add(key, new GuiCrop(texture.Path, texture.Hash, rect[0], rect[1], rect[2], rect[3]));
            }
        }
        return crops;
    }
}
