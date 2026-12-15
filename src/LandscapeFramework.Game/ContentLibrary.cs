using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using System.Security.Cryptography;
using LandscapeFramework.Core;

namespace LandscapeFramework.Game;

/// <summary>A verified local resource. Load it once on the consumer's loading path.
/// XAML is data, never automatically executed. Sprite pivots use source normalized coordinates.</summary>
public sealed class ImportedResource
{
    public string Id { get; }
    public string FilePath { get; }
    public string Sha256 { get; }
    public string SourceType { get; }
    public string SourceName { get; }
    public string Format { get; }
    /// <summary>The catalog's declared category, including legacy labels on older libraries.</summary>
    public string Category { get; }
    /// <summary>Original SH1 maps, FSB banks and opaque data need a verified
    /// adapter/decoder before use. Resolving a path does not convert gameplay.</summary>
    public bool RequiresConversion { get; }
    public int Width { get; }
    public int Height { get; }
    public float PivotX { get; }
    public float PivotY { get; }
    public float PixelsPerUnit { get; }
    internal string RelativePath { get; }
    internal bool IsLegacyLooseAudio => Category == "data" && SourceType == "SourceFile"
        && !RequiresConversion && (Format is "wav" or "ogg" or "mp3");
    internal ImportedResource(JsonElement row, string root)
    {
        Id = Identity.Check(Text(row, "id")); RelativePath = Text(row, "path"); FilePath = PackReader.RelativePath(root, RelativePath);
        Sha256 = Text(row, "sha256"); SourceType = Text(row, "source_type"); SourceName = Text(row, "source_name");
        if (Sha256.Length != 64 || System.Linq.Enumerable.Any(Sha256, c => !(c >= '0' && c <= '9') && !(c >= 'a' && c <= 'f')))
            throw new FormatException("Invalid local resource hash.");
        string extension = Path.GetExtension(FilePath);
        Format = row.TryGetProperty("format", out var format) ? format.GetString() ?? "" : "png";
        Category = row.TryGetProperty("category", out var category) ? category.GetString() ?? "data" : "graphics";
        RequiresConversion = row.TryGetProperty("requires_conversion", out var conversion) && conversion.GetBoolean();
        bool sourceFile = SourceType == "SourceFile" && (
            (extension == ".map" && Format == "sh1-map" && RequiresConversion) ||
            (Array.IndexOf(new[] { ".wav", ".ogg", ".mp3", ".png", ".jpg", ".jpeg", ".webm", ".html", ".css", ".ttf", ".txt", ".tex", ".mlb" }, extension) >= 0 && Format == extension.Substring(1)));
        bool audio = SourceType == "AudioClip" && (
            (extension == ".ogg" && Format == "ogg") || (extension == ".wav" && Format == "wav") ||
            (extension == ".m4a" && Format == "m4a") ||
            (extension == ".fsb" && Format == "fmod-bank" && RequiresConversion) ||
            (extension == ".audioclip" && Format == "unity-audio-source" && RequiresConversion));
        if (!((SourceType == "Sprite" || SourceType == "Texture2D") && extension == ".png") &&
            !(SourceType == "MonoBehaviour" && extension == ".xaml" && Format == "noesis-xaml") &&
            !sourceFile && !audio && !(SourceType == "TextAsset" && extension == ".bytes" && Format == "unity-text-source" && RequiresConversion) &&
            !(SourceType == "Font" && extension == ".ttf" && Format == "truetype"))
            throw new FormatException("Unsupported local resource format.");
        if (row.TryGetProperty("image_size", out var size))
        { Width = size[0].GetInt32(); Height = size[1].GetInt32(); if (Width <= 0 || Height <= 0) throw new FormatException("Invalid resource dimensions."); }
        if (row.TryGetProperty("pivot", out var pivot)) { PivotX = pivot[0].GetSingle(); PivotY = pivot[1].GetSingle(); }
        if (row.TryGetProperty("pixels_per_unit", out var scale)) PixelsPerUnit = scale.GetSingle();
    }
    internal static string Text(JsonElement row, string key) => row.GetProperty(key).GetString() ?? throw new FormatException("Missing " + key);
}

// Pure file/entitlement boundary, linked into offline tests with an injected guard.
internal sealed class ContentLibrary
{
    private readonly Func<string?> accessDenied;
    private Dictionary<string, ImportedResource> assets = new(StringComparer.Ordinal);
    private string libraryRoot = "";
    private Dictionary<string, string> locations = new(StringComparer.Ordinal);
    internal string? EditorPackDirectory { get; private set; }
    internal string? WorldDefinitionHash { get; private set; }
    internal int Count => assets.Count;
    internal ContentOpenDiagnostics? LastOpenDiagnostics { get; private set; }
    internal ContentLibrary(Func<string?> accessDenied) { this.accessDenied = accessDenied; }
    private readonly Func<ContentOpenDiagnostics?>? diagnosticsFactory;
    internal int DiagnosticCaptureFailures { get; private set; }
    internal ContentLibrary(Func<string?> accessDenied, Func<ContentOpenDiagnostics?> diagnosticsFactory)
    { this.accessDenied=accessDenied; this.diagnosticsFactory=diagnosticsFactory; }
    private ContentOpenDiagnostics? StartDiagnostics()
    {
        try { return diagnosticsFactory==null?ContentOpenDiagnostics.CreateDefault():diagnosticsFactory(); }
        catch (Exception) { if (DiagnosticCaptureFailures<int.MaxValue) DiagnosticCaptureFailures++; return null; }
    }

    private void CheckAccess()
    { string? reason = accessDenied(); if (reason != null) throw new InvalidOperationException(reason); }
    private static readonly System.Text.UTF8Encoding StrictUtf8 = new(false, true);
    private static byte[] ReadBytes(Stream file)
    {
        long length = file.Length;
        if (length > 256L * 1024 * 1024) throw new FormatException("Local library metadata exceeds 256 MiB.");
        byte[] bytes = new byte[checked((int)length)];
        int offset = 0;
        while (offset < bytes.Length)
        {
            int count = file.Read(bytes, offset, bytes.Length - offset);
            if (count == 0) throw new EndOfStreamException("Local library metadata changed while reading.");
            offset += count;
        }
        if (file.ReadByte() != -1) throw new IOException("Local library metadata changed while reading.");
        return bytes;
    }
    private static JsonDocument Read(string path, string? expectedHash = null, string? mismatch = null)
    { return ReadCore(path, expectedHash, mismatch, null, "standalone"); }
    private static JsonDocument ReadCore(string path, string? expectedHash, string? mismatch, ContentOpenDiagnostics? diagnostics, string role)
    {
        using var profileRead = diagnostics?.Read(role);
        byte[] bytes;
        using (var file = File.OpenRead(path)) bytes = ReadBytes(file);
        profileRead?.AfterBytes(bytes.Length);
        if (expectedHash != null)
        {
            using var sha = SHA256.Create();
            profileRead?.Provider(sha);
            string hash = BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-", "").ToLowerInvariant();
            if (hash != expectedHash) throw new FormatException(mismatch);
        }
        profileRead?.AfterHash();
        var options = new JsonDocumentOptions { MaxDepth = 32 };
        // Hash the original bytes, including any BOM. Normal installer metadata
        // is UTF-8; retain File.ReadAllText's legacy decoding for other BOMs and
        // replacement-decoded UTF-8 without allocating a UTF-16 copy otherwise.
        bool otherBom = bytes.Length >= 2 && ((bytes[0] == 0xff && bytes[1] == 0xfe) ||
            (bytes[0] == 0xfe && bytes[1] == 0xff)) ||
            bytes.Length >= 4 && bytes[0] == 0 && bytes[1] == 0 && bytes[2] == 0xfe && bytes[3] == 0xff;
        int start = bytes.Length >= 3 && bytes[0] == 0xef && bytes[1] == 0xbb && bytes[2] == 0xbf ? 3 : 0;
        if (!otherBom)
        {
            try { StrictUtf8.GetCharCount(bytes, start, bytes.Length - start); }
            catch (System.Text.DecoderFallbackException) { otherBom = true; }
        }
        profileRead?.AfterEncoding(otherBom);
        if (otherBom)
        {
            using var reader = new StreamReader(new MemoryStream(bytes, false), System.Text.Encoding.UTF8, true);
            JsonDocument legacyResult = JsonDocument.Parse(reader.ReadToEnd(), options);
            profileRead?.AfterParse();
            return legacyResult;
        }
        JsonDocument normalResult = JsonDocument.Parse(new ReadOnlyMemory<byte>(bytes, start, bytes.Length - start), options);
        profileRead?.AfterParse();
        return normalResult;
    }
    internal void Open(string pointerPath)
    {
        LastOpenDiagnostics = null;
        ContentOpenDiagnostics? diagnostics = StartDiagnostics();
        try
        {
        CheckAccess();
        using var pointer = ReadCore(pointerPath, null, null, diagnostics, "pointer");
        var config = pointer.RootElement;
        if (config.GetProperty("schema").GetInt32() != 1) throw new FormatException("Unsupported content pointer.");
        string root;
        string expectedManifestHash;
        if (config.TryGetProperty("library_store", out var storeValue))
        {
            string store = storeValue.GetString() ?? throw new FormatException("Missing library store.");
            if (!Path.IsPathRooted(store)) throw new FormatException("Local library store must be absolute.");
            using var selection = ReadCore(PackReader.Inside(store, ImportedResource.Text(config, "selection")), null, null, diagnostics, "selection");
            if (selection.RootElement.GetProperty("schema").GetInt32() != 1) throw new FormatException("Unsupported local library selection.");
            root = PackReader.Inside(store, ImportedResource.Text(selection.RootElement, "library"));
            expectedManifestHash = ImportedResource.Text(selection.RootElement, "manifest_sha256");
        }
        else
        {
            root = ImportedResource.Text(config, "library_root");
            expectedManifestHash = ImportedResource.Text(config, "library_manifest_sha256");
        }
        if (!Path.IsPathRooted(root)) throw new FormatException("Local library root must be absolute.");
        string manifestPath = PackReader.Inside(root, "library.json");
        using var library = ReadCore(manifestPath, expectedManifestHash, "Local library manifest changed; rerun the installer.", diagnostics, "library-manifest");
        var definition = library.RootElement;
        if (definition.GetProperty("schema").GetInt32() != 1 || ImportedResource.Text(definition, "provider") != "sh1de:graphics-v1" || ImportedResource.Text(definition, "source_game") != "sh1de")
            throw new FormatException("Unsupported local content provider.");
        string relativePack = ImportedResource.Text(definition, "pack");
        string packRoot = PackReader.Inside(root, relativePack);
        string packPath = PackReader.Inside(packRoot, "pack.json");
        using var pack = ReadCore(packPath, ImportedResource.Text(definition, "pack_manifest_sha256"), "Local resource manifest changed.", diagnostics, "graphics-manifest");
        var metadata = pack.RootElement;
        if (metadata.GetProperty("schema").GetInt32() != 1 || ImportedResource.Text(metadata, "pack_id") != "sh1de:graphics-v1" ||
            ImportedResource.Text(metadata, "source_game") != "sh1de" || ImportedResource.Text(metadata, "source_fingerprint") != ImportedResource.Text(definition, "source_fingerprint"))
            throw new FormatException("Local resource source mismatch.");
        var selected = new Dictionary<string, ImportedResource>(StringComparer.Ordinal);
        var selectedLocations = new Dictionary<string, string>(StringComparer.Ordinal);
        using (var graphicsRows = diagnostics?.Rows("graphics"))
        {
        foreach (var row in metadata.GetProperty("assets").EnumerateArray())
        {
            var resource = new ImportedResource(row, packRoot);
            if (selected.ContainsKey(resource.Id)) throw new FormatException("Duplicate local resource ID.");
            selected.Add(resource.Id, resource);
            selectedLocations.Add(resource.Id, relativePack);
        }
        graphicsRows?.Complete(selected.Count);
        }
        if (selected.Count == 0) throw new FormatException("Empty local library.");
        if (definition.TryGetProperty("source_pack", out var sourcePack))
        {
            string sourceRelative = sourcePack.GetString() ?? throw new FormatException("Missing source pack path.");
            string sourceRoot = PackReader.Inside(root, sourceRelative);
            string sourcePath = PackReader.Inside(sourceRoot, "pack.json");
            using var source = ReadCore(sourcePath, ImportedResource.Text(definition, "source_pack_manifest_sha256"), "Local source media manifest changed.", diagnostics, "sources-manifest");
            var sourceMetadata = source.RootElement;
            if (sourceMetadata.GetProperty("schema").GetInt32() != 1 || ImportedResource.Text(sourceMetadata, "pack_id") != "sh1de:sources-v1" ||
                ImportedResource.Text(sourceMetadata, "source_game") != "sh1de" || ImportedResource.Text(sourceMetadata, "source_fingerprint") != ImportedResource.Text(definition, "source_fingerprint"))
                throw new FormatException("Local source media provider mismatch.");
            int beforeSources = selected.Count;
            using (var sourceRows = diagnostics?.Rows("sources"))
            {
            foreach (var row in sourceMetadata.GetProperty("assets").EnumerateArray())
            {
                var resource = new ImportedResource(row, sourceRoot);
                if (selected.ContainsKey(resource.Id)) throw new FormatException("Duplicate local source media ID.");
                selected.Add(resource.Id, resource);
                selectedLocations.Add(resource.Id, sourceRelative);
            }
            sourceRows?.Complete(selected.Count - beforeSources);
            }
        }
        string editor = PackReader.Inside(root, ImportedResource.Text(definition, "editor_pack"));
        string? worldDefinitionHash = definition.TryGetProperty("world_definition_sha256", out var worldHash) ? worldHash.GetString() : null;
        // Publish only after every record is validated; a failed open changes no state.
        assets = selected; locations = selectedLocations;
        libraryRoot = root;
        EditorPackDirectory = editor;
        WorldDefinitionHash = worldDefinitionHash;
        diagnostics?.MarkPublished();
        }
        finally { diagnostics?.Finish(); LastOpenDiagnostics = diagnostics; }
    }
    internal ImportedResource Resolve(string id)
    {
        CheckAccess();
        Identity.Check(id);
        if (!assets.TryGetValue(id, out var asset)) throw new InvalidOperationException("Resource is not installed. Run the installer with this mod's requirements: " + id);
        // Check again on every load, including paths altered since metadata was read.
        PackReader.Inside(libraryRoot, locations[id] + "/" + asset.RelativePath);
        if (PackReader.Hash(asset.FilePath) != asset.Sha256) throw new FormatException("Local resource changed: " + id);
        return asset;
    }
    // Obtain on the entitled Unity thread. The immutable snapshot is used only
    // by one finite loading job; public resource access still checks each call.
    internal Func<string, (ImportedResource Resource, byte[] Bytes)> CreateImageReader()
    {
        CheckAccess();
        var snapshot = assets; var paths = locations; string root = libraryRoot;
        return id => {
            Identity.Check(id);
            if (!snapshot.TryGetValue(id, out var asset) || asset.SourceType != "Sprite") throw new InvalidOperationException("World sprite is not installed: " + id);
            string path = PackReader.Inside(root, paths[id] + "/" + asset.RelativePath);
            using var file = File.OpenRead(path);
            if (file.Length > 16 * 1024 * 1024) throw new FormatException("World PNG exceeds 16 MiB.");
            byte[] bytes = new byte[checked((int)file.Length)]; int offset = 0;
            while (offset < bytes.Length) { int count = file.Read(bytes, offset, bytes.Length - offset); if (count == 0) throw new EndOfStreamException(); offset += count; }
            if (file.ReadByte() != -1) throw new FormatException("World PNG changed while reading.");
            using var sha = SHA256.Create();
            if (BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-", "").ToLowerInvariant() != asset.Sha256) throw new FormatException("Local resource changed: " + id);
            return (asset, bytes);
        };
    }
    /// <summary>IDs of installed resources with this exact source type and name; no file access.</summary>
    internal IReadOnlyList<string> FindIds(string sourceType, string sourceName)
    {
        CheckAccess();
        var result = new List<string>();
        foreach (var pair in assets)
            if (pair.Value.SourceType == sourceType && pair.Value.SourceName == sourceName) result.Add(pair.Key);
        result.Sort(StringComparer.Ordinal);
        return result.AsReadOnly();
    }
    /// <summary>Installed sprites whose source name passes the filter, as (id, name), sorted by name.
    /// A name that occurs twice is ambiguous and left out. No file access.</summary>
    internal IReadOnlyList<(string Id, string Name)> SpritesNamed(Func<string, bool> accept)
    {
        CheckAccess();
        var byName = new Dictionary<string, string?>(StringComparer.Ordinal);
        foreach (var pair in assets)
        {
            if (pair.Value.SourceType != "Sprite" || !accept(pair.Value.SourceName)) continue;
            byName[pair.Value.SourceName] = byName.ContainsKey(pair.Value.SourceName) ? null : pair.Key;
        }
        var result = new List<(string Id, string Name)>();
        foreach (var pair in byName) if (pair.Value != null) result.Add((pair.Value, pair.Key));
        result.Sort((a, b) => string.CompareOrdinal(a.Name, b.Name));
        return result.AsReadOnly();
    }
    internal IReadOnlyList<string> ListIds(string? category)
    {
        CheckAccess();
        var result = new List<string>();
        foreach (var pair in assets)
        {
            // The initial source importer listed loose speech under data. Keep
            // its original category and data query results while offering it to
            // audio consumers of libraries already on disk.
            if (category == null || pair.Value.Category == category || (category == "audio" && pair.Value.IsLegacyLooseAudio))
                result.Add(pair.Key);
        }
        result.Sort(StringComparer.Ordinal);
        return result.AsReadOnly();
    }
}
