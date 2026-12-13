using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using LandscapeFramework.Core;

namespace LandscapeFramework.Game;

/// <summary>Owns campaign input admission and stable progress files for one local manifest.
/// The caller supplies a separate profile directory and all protected game roots.
/// Synchronous file operations belong on the consumer's loading/persistence path.</summary>
internal sealed class CampaignProfileFiles
{
    private const int MaximumJsonBytes = 256 * 1024;
    private const int MaximumBindingBytes = 16 * 1024;
    private const int MaximumMissions = 512;
    private const long MaximumMapBytes = 256L * 1024 * 1024;
    private static readonly UTF8Encoding StrictUtf8 = new(false, true);
    private static readonly Regex ProfileId = new(@"\A[A-Za-z0-9][A-Za-z0-9_.-]{0,127}\z", RegexOptions.CultureInvariant);
    private readonly string manifestFile;
    private readonly string campaignDirectory;
    private readonly string profilesDirectory;

    internal CampaignDefinition Definition { get; }

    private CampaignProfileFiles(CampaignDefinition definition, string manifestFile, string campaignDirectory, string profilesDirectory)
    {
        Definition = definition;
        this.manifestFile = manifestFile;
        this.campaignDirectory = campaignDirectory;
        this.profilesDirectory = profilesDirectory;
    }

    internal static CampaignProfileFiles Open(string manifestPath, string progressDirectory, params string[] gameDirectories) =>
        Open(manifestPath, progressDirectory, provisionProfiles: true, gameDirectories);

    private static CampaignProfileFiles Open(string manifestPath, string progressDirectory, bool provisionProfiles, string[] gameDirectories)
    {
        string manifest = ManifestPath(manifestPath);
        string campaign = Path.GetDirectoryName(manifest) ?? throw new FormatException("Campaign manifest needs a parent directory.");
        string profiles = FullLocalPath(progressDirectory);
        RequireDirectory(campaign);
        if (Overlaps(campaign, profiles))
            throw new FormatException("Campaign profiles need a separate directory outside the campaign and game roots.");
        foreach (string directory in gameDirectories)
        {
            string protectedRoot = FullLocalPath(directory);
            RequireDirectory(protectedRoot);
            if (Overlaps(protectedRoot, profiles))
                throw new FormatException("Campaign profiles need a separate directory outside the campaign and game roots.");
        }

        byte[] bytes = ReadJsonBytes(manifest) ?? throw new FileNotFoundException("Campaign manifest is missing.", manifest);
        using var document = Parse(bytes);
        var root = document.RootElement;
        RequireFields(root, "schema", "campaign_id", "mission_type", "missions");
        RequireSchema(root);
        if (Text(root, "mission_type") != "invasion") throw new FormatException("Campaign missions must be original custom invasions.");
        var rows = root.GetProperty("missions");
        if (rows.ValueKind != JsonValueKind.Array || rows.GetArrayLength() == 0 || rows.GetArrayLength() > MaximumMissions)
            throw new FormatException("Campaign needs an ordered list of 1 to 512 missions.");
        var maps = new List<CampaignMap>(rows.GetArrayLength());
        foreach (var row in rows.EnumerateArray())
        {
            RequireFields(row, "id", "map", "sha256");
            var map = new CampaignMap(Text(row, "id"), Text(row, "map"), Text(row, "sha256"));
            _ = PackReader.RelativePath(campaign, map.RelativeMapPath);
            maps.Add(map);
        }
        // Fingerprint exactly the selected manifest bytes, including a UTF-8 BOM if present.
        var definition = new CampaignDefinition(Text(root, "campaign_id"), maps, Hash(bytes));
        // Provision only after the manifest and all protected roots have passed validation.
        if (provisionProfiles)
        {
            RequireDirectory(profiles, allowMissing: true);
            if (!Directory.Exists(profiles)) Directory.CreateDirectory(profiles);
        }
        RequireDirectory(profiles);
        return new CampaignProfileFiles(definition, manifest, campaign, profiles);
    }

    internal CampaignSaveBinding PrepareSaveBinding(string profileId)
    {
        if (!IsProfileId(profileId)) throw new FormatException("Invalid campaign profile ID.");
        RequireDirectory(profilesDirectory);
        string key = CampaignSaveBinding.SelectionKey(manifestFile, Definition.ManifestFingerprint, Definition.Id, profileId);
        string path = Path.Combine(profilesDirectory, "resume-" + key + ".json");
        var existing = ReadSaveBinding(path, key);
        if (existing != null) return existing;

        var id = Guid.NewGuid();
        byte[] bytes = JsonSerializer.SerializeToUtf8Bytes(new {
            schema = 1, binding_id = id.ToString("N"), manifest_path = manifestFile,
            campaign_sha256 = Definition.ManifestFingerprint, campaign_id = Definition.Id, profile_id = profileId,
        });
        if (bytes.Length > MaximumBindingBytes) throw new FormatException("Campaign save binding exceeds its file budget.");
        string temporary = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
        bool created = false;
        try
        {
            using (var staged = new FileStream(temporary, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                created = true;
                staged.Write(bytes, 0, bytes.Length);
                staged.Flush(flushToDisk: true);
            }
            try { File.Move(temporary, path); }
            catch (IOException) when (File.Exists(path)) { /* Another admission may have published the immutable binding. */ }
            return ReadSaveBinding(path, key) ?? throw new IOException("Campaign save binding could not be read back.");
        }
        finally { if (created) Cleanup(temporary); }
    }

    // Archive-provided data locates one immutable local binding. Only its local
    // selection authorizes the subsequent manifest open. No files are created.
    internal static CampaignProfileFiles? OpenForSave(CampaignSaveMarker marker, string progressDirectory,
        string gameDirectory, out CampaignSaveBinding? binding)
    {
        binding = null;
        string profiles = FullLocalPath(progressDirectory);
        if (Overlaps(profiles, FullLocalPath(gameDirectory)) || !Directory.Exists(profiles)) return null;
        RequireDirectory(profiles);
        var candidate = ReadSaveBinding(Path.Combine(profiles, "resume-" + marker.BindingKey + ".json"), marker.BindingKey);
        if (candidate == null || candidate.Id != marker.BindingId) return null;
        var files = Open(candidate.Manifest, profiles, provisionProfiles: false, new[] { gameDirectory });
        if (files.Definition.ManifestFingerprint != candidate.ManifestHash || files.Definition.Id != candidate.CampaignId)
            return null;
        binding = candidate;
        return files;
    }

    private static CampaignSaveBinding? ReadSaveBinding(string path, string key)
    {
        byte[]? bytes = ReadJsonBytes(path, MaximumBindingBytes);
        if (bytes == null) return null;
        using var document = Parse(bytes);
        var root = document.RootElement;
        RequireFields(root, "schema", "binding_id", "manifest_path", "campaign_sha256", "campaign_id", "profile_id");
        RequireSchema(root);
        string manifest = ManifestPath(Text(root, "manifest_path"));
        string hash = Text(root, "campaign_sha256");
        string campaign = Text(root, "campaign_id");
        string profile = Text(root, "profile_id");
        if (!Guid.TryParseExact(Text(root, "binding_id"), "N", out Guid id) || id == Guid.Empty
            || !IsProfileId(profile) || CampaignSaveBinding.SelectionKey(manifest, hash, campaign, profile) != key)
            throw new FormatException("Campaign save binding does not match its local selection.");
        return new CampaignSaveBinding(key, id, manifest, hash, campaign, profile);
    }

    /// <summary>Holds the admitted source read-only, positioned at byte zero after hashing.
    /// The caller disposes the stream and owns any separately staged map copy.</summary>
    internal FileStream OpenVerifiedMap(CampaignMap map)
    {
        if (map == null) throw new ArgumentNullException(nameof(map));
        if (!Definition.Maps.Any(row => row.Id == map.Id && row.RelativeMapPath == map.RelativeMapPath && row.Sha256 == map.Sha256))
            throw new FormatException("Map is outside the selected campaign manifest.");
        string path = PackReader.RelativePath(campaignDirectory, map.RelativeMapPath);
        RequireDirectory(Path.GetDirectoryName(path)!);
        RequireRegularFile(path);
        var file = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read);
        try
        {
            long length = file.Length;
            if (length <= 0 || length > MaximumMapBytes) throw new FormatException("Campaign map size is outside the supported range.");
            // Limit hashing to the initially observed size even on hosts whose sharing is advisory.
            byte[] buffer = new byte[64 * 1024];
            using var sha = SHA256.Create();
            long remaining = length;
            while (remaining != 0)
            {
                int count = file.Read(buffer, 0, (int)Math.Min(remaining, buffer.Length));
                if (count == 0) throw new IOException("Campaign map changed while reading.");
                sha.TransformBlock(buffer, 0, count, buffer, 0);
                remaining -= count;
            }
            sha.TransformFinalBlock(Array.Empty<byte>(), 0, 0);
            if (file.ReadByte() != -1 || Hex(sha.Hash!) != map.Sha256)
                throw new FormatException("Campaign map SHA-256 does not match its manifest.");
            file.Position = 0;
            return file;
        }
        catch { file.Dispose(); throw; }
    }

    internal CampaignProgressState? LoadProgress(string profileId)
    {
        string path = ProgressPath(profileId);
        byte[]? bytes = ReadJsonBytes(path);
        return bytes == null ? null : ParseProgress(bytes, profileId);
    }

    /// <summary>Compare a validated prior state, then atomically commit one profile file.
    /// Cooperating writers use a persistent lock file with an exclusive, crash-released handle.
    /// Keep previous bytes as a recovery copy if the final replacement cannot be verified.</summary>
    internal void SaveProgress(string profileId, CampaignProgressState? expected, CampaignProgressState next)
    {
        if (next == null) throw new ArgumentNullException(nameof(next));
        string path = ProgressPath(profileId);
        _ = new CampaignProgress(Definition, next);
        if (expected != null) _ = new CampaignProgress(Definition, expected);
        if (next.CompletedMapIds.Count < (expected?.CompletedMapIds.Count ?? 0))
            throw new InvalidOperationException("Campaign progress cannot move backwards.");

        string lockPath = path + ".lock";
        RequireRegularFile(lockPath, allowMissing: true);
        using var gate = new FileStream(lockPath, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
        RequireRegularFile(lockPath);
        byte[]? prior = ReadJsonBytes(path);
        CampaignProgressState? observed = prior == null ? null : ParseProgress(prior, profileId);
        // A retry after an uncertain readback may find the exact proposed state already durable.
        if (SameState(next, observed)) return;
        if (!SameState(expected, observed)) throw new InvalidOperationException("Campaign profile changed since it was read.");

        byte[] planned = JsonSerializer.SerializeToUtf8Bytes(new {
            schema = 1, campaign_id = Definition.Id, campaign_sha256 = Definition.ManifestFingerprint,
            profile_id = profileId, completed = next.CompletedMapIds,
        });
        if (planned.Length > MaximumJsonBytes) throw new FormatException("Campaign progress exceeds its file budget.");
        string suffix = Guid.NewGuid().ToString("N");
        string temporary = path + "." + suffix + ".tmp";
        string recovery = path + "." + suffix + ".previous";
        bool started = false;
        bool readBack = false;
        try
        {
            using (var staged = new FileStream(temporary, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                started = true;
                staged.Write(planned, 0, planned.Length);
                staged.Flush(flushToDisk: true);
            }
            if (!SameBytes(planned, ReadJsonBytes(temporary))) throw new IOException("Staged campaign progress differs from the proposed bytes.");
            if (!SameBytes(prior, ReadJsonBytes(path))) throw new IOException("Campaign profile changed before publication.");
            if (prior == null) File.Move(temporary, path);
            else File.Replace(temporary, path, recovery);
            if (!SameBytes(planned, ReadJsonBytes(path))) throw new IOException("Campaign progress readback failed. Any previous file is retained at " + recovery);
            readBack = true;
        }
        catch (Exception error) when ((error is IOException or FormatException or UnauthorizedAccessException) && File.Exists(recovery))
        {
            throw new IOException("Campaign progress could not be verified. Previous bytes are retained at " + recovery, error);
        }
        finally
        {
            if (started) Cleanup(temporary);
            if (readBack && prior != null) Cleanup(recovery);
        }
    }

    private CampaignProgressState ParseProgress(byte[] bytes, string profileId)
    {
        using var document = Parse(bytes);
        var root = document.RootElement;
        RequireFields(root, "schema", "campaign_id", "campaign_sha256", "profile_id", "completed");
        RequireSchema(root);
        if (Text(root, "profile_id") != profileId) throw new FormatException("Campaign progress belongs to a different profile.");
        var completed = root.GetProperty("completed");
        if (completed.ValueKind != JsonValueKind.Array || completed.GetArrayLength() > Definition.Maps.Count)
            throw new FormatException("Campaign progress must contain an ordered mission prefix.");
        try
        {
            var state = new CampaignProgressState(Text(root, "campaign_id"), Text(root, "campaign_sha256"), completed.EnumerateArray().Select(Text));
            _ = new CampaignProgress(Definition, state);
            return state;
        }
        catch (ArgumentException error) { throw new FormatException("Campaign profile does not match the manifest or its ordered prefix.", error); }
    }

    private string ProgressPath(string profileId)
    {
        if (!IsProfileId(profileId)) throw new FormatException("Invalid campaign profile ID.");
        RequireDirectory(profilesDirectory);
        string key = Hash(StrictUtf8.GetBytes(Definition.Id + "\n" + profileId));
        return Path.Combine(profilesDirectory, "campaign-" + key + ".json");
    }

    private static bool SameState(CampaignProgressState? expected, CampaignProgressState? current) => expected == null
        ? current == null : current != null && expected.CampaignId == current.CampaignId
            && expected.ManifestFingerprint == current.ManifestFingerprint && expected.CompletedMapIds.SequenceEqual(current.CompletedMapIds);

    private static bool SameBytes(byte[]? expected, byte[]? current) => expected == null
        ? current == null : current != null && expected.SequenceEqual(current);

    private static byte[]? ReadJsonBytes(string path, int maxBytes = MaximumJsonBytes)
    {
        if (!RequireRegularFile(path, allowMissing: true)) return null;
        using var file = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read | FileShare.Delete);
        long length = file.Length;
        if (length <= 0 || length > maxBytes)
            throw new FormatException(maxBytes == MaximumJsonBytes ? "Campaign JSON is empty or exceeds 256 KiB."
                : "Campaign save binding is empty or exceeds 16 KiB.");
        byte[] bytes = new byte[(int)length];
        int offset = 0;
        while (offset < bytes.Length)
        {
            int count = file.Read(bytes, offset, bytes.Length - offset);
            if (count == 0) throw new IOException("Campaign JSON changed while reading.");
            offset += count;
        }
        if (file.ReadByte() != -1) throw new IOException("Campaign JSON changed while reading.");
        return bytes;
    }

    private static JsonDocument Parse(byte[] bytes)
    {
        int offset = bytes.Length >= 3 && bytes[0] == 0xef && bytes[1] == 0xbb && bytes[2] == 0xbf ? 3 : 0;
        try
        {
            StrictUtf8.GetCharCount(bytes, offset, bytes.Length - offset);
            return JsonDocument.Parse(new ReadOnlyMemory<byte>(bytes, offset, bytes.Length - offset), new JsonDocumentOptions { MaxDepth = 8 });
        }
        catch (Exception error) when (error is JsonException or DecoderFallbackException)
        { throw new FormatException("Invalid UTF-8 campaign JSON.", error); }
    }

    private static void RequireFields(JsonElement root, params string[] names)
    {
        if (root.ValueKind != JsonValueKind.Object) throw new FormatException("Campaign JSON record must be an object.");
        var remaining = new HashSet<string>(names, StringComparer.Ordinal);
        foreach (var field in root.EnumerateObject())
            if (!remaining.Remove(field.Name)) throw new FormatException("Duplicate or unknown campaign JSON field: " + field.Name);
        if (remaining.Count != 0) throw new FormatException("Missing campaign JSON fields: " + string.Join(", ", remaining));
    }

    private static void RequireSchema(JsonElement root)
    {
        var value = root.GetProperty("schema");
        if (value.ValueKind != JsonValueKind.Number || !value.TryGetInt32(out int schema) || schema != 1)
            throw new FormatException("Unsupported campaign JSON schema.");
    }

    private static string Text(JsonElement root, string name) => Text(root.GetProperty(name));
    private static string Text(JsonElement value) => value.ValueKind == JsonValueKind.String
        ? value.GetString() ?? throw new FormatException("Campaign JSON text is missing.") : throw new FormatException("Campaign JSON field must be text.");

    internal static bool IsProfileId(string? value) => value != null && ProfileId.IsMatch(value);

    internal static string ManifestPath(string path)
    {
        string full = FullLocalPath(path);
        if (!string.Equals(Path.GetExtension(full), ".json", StringComparison.OrdinalIgnoreCase))
            throw new FormatException("Campaign manifest must be a local JSON file.");
        return full;
    }

    private static string FullLocalPath(string path)
    {
        bool windows = Path.DirectorySeparatorChar == '\\';
        bool driveRelative = windows && (path.Length < 3 || path[1] != ':' || (path[2] != '\\' && path[2] != '/'));
        if (!Path.IsPathRooted(path) || driveRelative) throw new FormatException("Campaign paths must be local absolute paths.");
        string full = Path.GetFullPath(path);
        string original = path.Replace(Path.AltDirectorySeparatorChar, Path.DirectorySeparatorChar);
        string root = Path.GetPathRoot(full)!;
        var comparison = windows ? StringComparison.OrdinalIgnoreCase : StringComparison.Ordinal;
        if (!string.Equals(original.TrimEnd(Path.DirectorySeparatorChar), full.TrimEnd(Path.DirectorySeparatorChar), comparison)
            || full.Substring(root.Length).IndexOf(':') >= 0)
            throw new FormatException("Campaign paths require canonical local names without traversal or alternate streams.");
        return full;
    }

    private static bool Overlaps(string first, string second)
    {
        string WithSeparator(string path) => path.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar) + Path.DirectorySeparatorChar;
        string left = WithSeparator(first), right = WithSeparator(second);
        return left.StartsWith(right, StringComparison.OrdinalIgnoreCase) || right.StartsWith(left, StringComparison.OrdinalIgnoreCase);
    }

    private static void RequireDirectory(string path, bool allowMissing = false)
    {
        for (string? part = path; part != null; part = Path.GetDirectoryName(part))
        {
            FileAttributes attributes;
            try { attributes = File.GetAttributes(part); }
            catch (FileNotFoundException) when (allowMissing) { continue; }
            catch (DirectoryNotFoundException) when (allowMissing) { continue; }
            if ((attributes & FileAttributes.Directory) == 0 || (attributes & FileAttributes.ReparsePoint) != 0)
                throw new FormatException("Campaign directories must be existing local directories without links.");
        }
    }

    private static bool RequireRegularFile(string path, bool allowMissing = false)
    {
        FileAttributes attributes;
        try { attributes = File.GetAttributes(path); }
        catch (FileNotFoundException) when (allowMissing) { return false; }
        if ((attributes & (FileAttributes.Directory | FileAttributes.ReparsePoint | FileAttributes.Device)) != 0)
            throw new FormatException("Campaign paths must refer to regular files without links.");
        return true;
    }

    private static string Hash(byte[] bytes) { using var sha = SHA256.Create(); return Hex(sha.ComputeHash(bytes)); }
    private static string Hex(byte[] bytes) => BitConverter.ToString(bytes).Replace("-", "").ToLowerInvariant();

    private static void Cleanup(string path)
    {
        try { File.Delete(path); }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }
}
