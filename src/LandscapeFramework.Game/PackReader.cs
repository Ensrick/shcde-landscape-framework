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
    internal EditorPack(EditorPaletteDefinition palette, Dictionary<string, GuiCrop> crops, bool requiresSh1De)
    { Palette = palette; Crops = new ReadOnlyDictionary<string, GuiCrop>(crops); RequiresSh1De = requiresSh1De; }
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
    private static string Text(JsonElement element, string key) => element.GetProperty(key).GetString()
        ?? throw new FormatException("Missing text: " + key);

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
        return new EditorPack(new EditorPaletteDefinition(Text(definition, "id"), Text(definition, "label"), objects), crops, requiresSh1De);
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
