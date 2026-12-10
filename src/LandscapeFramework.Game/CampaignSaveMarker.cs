using System;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using LandscapeFramework.Core;

namespace LandscapeFramework.Game;

// Local selection metadata. The archive carries its opaque identity only.
internal sealed class CampaignSaveBinding
{
    internal string Key { get; }
    internal Guid Id { get; }
    internal string Manifest { get; }
    internal string ManifestHash { get; }
    internal string CampaignId { get; }
    internal string ProfileId { get; }

    internal CampaignSaveBinding(string key, Guid id, string manifest, string manifestHash, string campaignId, string profileId)
    {
        Key = key;
        Id = id;
        Manifest = manifest;
        ManifestHash = manifestHash;
        CampaignId = campaignId;
        ProfileId = profileId;
    }

    internal static string SelectionKey(string manifest, string manifestHash, string campaignId, string profileId)
    {
        using var bytes = new MemoryStream();
        using var frame = new BinaryWriter(bytes, new UTF8Encoding(false, true));
        frame.Write("LandscapeFramework.CampaignResume.1");
        frame.Write(Path.DirectorySeparatorChar == '\\' ? manifest.ToUpperInvariant() : manifest);
        frame.Write(manifestHash);
        frame.Write(campaignId);
        frame.Write(profileId);
        frame.Flush();
        bytes.Position = 0;
        using var sha = SHA256.Create();
        return CampaignSaveMarker.Hex(sha.ComputeHash(bytes));
    }
}

// Version 1 archive payload contains no local paths or profile names.
internal sealed class CampaignSaveMarker
{
    internal const int Size = 83;
    private const int IdOffset = 32, OrdinalOffset = 48, PresenceOffset = 50, MapOffset = 51;
    internal string BindingKey { get; }
    internal Guid BindingId { get; }
    internal int MissionOrdinal { get; }
    internal bool PriorWasPresent { get; }
    internal string MapHash { get; }

    private CampaignSaveMarker(string key, Guid id, int ordinal, bool present, string mapHash)
    {
        BindingKey = key;
        BindingId = id;
        MissionOrdinal = ordinal;
        PriorWasPresent = present;
        MapHash = mapHash;
    }

    internal static CampaignSaveMarker Create(CampaignSaveBinding binding, CampaignProgressState? prior, CampaignMap map)
    {
        int ordinal = prior?.CompletedMapIds.Count ?? 0;
        if (ordinal >= 512 || binding.Id == Guid.Empty)
            throw new InvalidOperationException("Campaign save binding has an invalid identity or mission ordinal.");
        return new CampaignSaveMarker(binding.Key, binding.Id, ordinal, prior != null, map.Sha256);
    }

    internal byte[] Encode()
    {
        var result = new byte[Size];
        for (int i = 0; i < 32; i++)
        {
            result[i] = Convert.ToByte(BindingKey.Substring(i * 2, 2), 16);
            result[MapOffset + i] = Convert.ToByte(MapHash.Substring(i * 2, 2), 16);
        }
        BindingId.ToByteArray().CopyTo(result, IdOffset);
        result[OrdinalOffset] = (byte)(MissionOrdinal & 255);
        result[OrdinalOffset + 1] = (byte)(MissionOrdinal >> 8);
        result[PresenceOffset] = PriorWasPresent ? (byte)1 : (byte)0;
        return result;
    }

    internal static CampaignSaveMarker? Read(byte[] bytes)
    {
        if (bytes.Length != Size || bytes[PresenceOffset] > 1) return null;
        int ordinal = bytes[OrdinalOffset] | bytes[OrdinalOffset + 1] << 8;
        bool present = bytes[PresenceOffset] == 1;
        if (ordinal >= 512 || (!present && ordinal != 0)) return null;
        var idBytes = new byte[16];
        Buffer.BlockCopy(bytes, IdOffset, idBytes, 0, idBytes.Length);
        var id = new Guid(idBytes);
        if (id == Guid.Empty) return null;
        return new CampaignSaveMarker(Hex(bytes, 0, 32), id, ordinal, present, Hex(bytes, MapOffset, 32));
    }

    internal bool Matches(CampaignProgress progress, CampaignProgressState? prior) =>
        PriorWasPresent == (prior != null) &&
        MissionOrdinal == progress.State.CompletedMapIds.Count &&
        progress.CurrentMap?.Sha256 == MapHash;

    internal static string Hex(byte[] data) => Hex(data, 0, data.Length);

    private static string Hex(byte[] data, int offset, int length) =>
        BitConverter.ToString(data, offset, length).Replace("-", "").ToLowerInvariant();
}
