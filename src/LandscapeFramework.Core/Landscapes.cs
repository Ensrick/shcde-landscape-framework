using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Linq;
using System.Text.RegularExpressions;

namespace LandscapeFramework.Core;

public static class Identity
{
    public const string NativeLandscape = "framework:crusader";
    private static readonly Regex Pattern = new(
        @"\A[a-z0-9][a-z0-9._-]*:[a-z0-9][a-z0-9._/-]*\z",
        RegexOptions.CultureInvariant);

    public static string Check(string id)
    {
        if (id == null || id.Length > 128 || !Pattern.IsMatch(id)
            || id.Split(':')[1].Split('/').Any(p => p == "" || p == "." || p == ".."))
            throw new ArgumentException("Expected a namespaced lowercase ID of at most 128 characters.", nameof(id));
        return id;
    }
}

/// <summary>A Crusader render frame; never a cross-game unit or terrain type ID.</summary>
public readonly struct NativeFrame : IEquatable<NativeFrame>
{
    public int Group { get; }
    public int Image { get; }
    public NativeFrame(int group, int image)
    {
        if (group < 1 || image < 0) throw new ArgumentOutOfRangeException(nameof(image));
        Group = group;
        Image = image;
    }
    public bool Equals(NativeFrame other) => Group == other.Group && Image == other.Image;
    public override bool Equals(object? other) => other is NativeFrame frame && Equals(frame);
    public override int GetHashCode() => unchecked(Group * 397 ^ Image);
}

/// <summary>Immutable, verified bindings supplied by a pack adapter.</summary>
public sealed class LandscapeTemplate
{
    public string Id { get; }
    public string Label { get; }
    public IReadOnlyDictionary<NativeFrame, string> Frames { get; }

    public LandscapeTemplate(string id, string label, IEnumerable<KeyValuePair<NativeFrame, string>> frames)
    {
        Id = Identity.Check(id);
        if (id == Identity.NativeLandscape) throw new ArgumentException("The native landscape is reserved.");
        if (string.IsNullOrWhiteSpace(label)) throw new ArgumentException("A display label is required.");
        Label = label;
        var copy = new Dictionary<NativeFrame, string>();
        foreach (var pair in frames ?? throw new ArgumentNullException(nameof(frames)))
        {
            if (pair.Key.Group < 1 || pair.Key.Image < 0) throw new ArgumentException("Uninitialized native frame.");
            copy.Add(pair.Key, Identity.Check(pair.Value));
        }
        if (copy.Count == 0) throw new ArgumentException("A template requires at least one binding.");
        Frames = new ReadOnlyDictionary<NativeFrame, string>(copy);
    }
}

/// <summary>
/// Owned by the game adapter and called on its editor thread. Register only after
/// assets and frame mappings have been validated. No Unity objects are owned here.
/// </summary>
public sealed class TemplateRegistry
{
    private readonly Dictionary<string, LandscapeTemplate> templates = new(StringComparer.Ordinal);
    public void Register(LandscapeTemplate template)
    {
        if (template == null) throw new ArgumentNullException(nameof(template));
        templates.Add(template.Id, template);
    }
    public bool Contains(string id) => id == Identity.NativeLandscape || templates.ContainsKey(id);
    public bool TryGet(string id, out LandscapeTemplate? template) => templates.TryGetValue(id, out template);
    public IReadOnlyList<LandscapeTemplate> Templates => templates.Values.OrderBy(t => t.Id, StringComparer.Ordinal).ToArray();
}

public enum ResolutionKind { Native, Imported, MissingTemplate, MissingBinding }

public readonly struct FrameResolution
{
    public ResolutionKind Kind { get; }
    public string TemplateId { get; }
    public string? AssetId { get; }
    internal FrameResolution(ResolutionKind kind, string template, string? asset = null)
    { Kind = kind; TemplateId = template; AssetId = asset; }
}
