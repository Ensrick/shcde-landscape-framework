using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Linq;

namespace LandscapeFramework.Core;

/// <summary>Presentation for one existing editor slot. Resource keys are pack-local.</summary>
public sealed class EditorObjectDefinition
{
    public string Id { get; }
    public string NativeElement { get; }
    public string NativeCommand { get; }
    public string Label { get; }
    public IReadOnlyList<string> IconKeys { get; }
    public EditorObjectDefinition(string id, string element, string command, string label, IEnumerable<string> icons)
    {
        Id = Identity.Check(id);
        if (string.IsNullOrWhiteSpace(element) || string.IsNullOrWhiteSpace(command) || string.IsNullOrWhiteSpace(label))
            throw new ArgumentException("Editor element, native command and label are required.");
        if (!command.StartsWith("MAPPER_", StringComparison.Ordinal) && !command.StartsWith("STRUCT_", StringComparison.Ordinal))
            throw new ArgumentException("Only native placement commands can be adapted.");
        var copy = icons?.ToArray() ?? throw new ArgumentNullException(nameof(icons));
        if (copy.Length != 4 || copy.Any(string.IsNullOrWhiteSpace))
            throw new ArgumentException("Exactly four icon states are required.");
        NativeElement = element;
        NativeCommand = command;
        Label = label;
        IconKeys = Array.AsReadOnly(copy);
    }
}

/// <summary>
/// Pack-owned editor presentation. Readiness is supplied by the adapter, never
/// by metadata asserting that unimplemented placement/render hooks work.
/// </summary>
public sealed class EditorPaletteDefinition
{
    public string Id { get; }
    public string Label { get; }
    public IReadOnlyList<EditorObjectDefinition> Objects { get; }
    public EditorPaletteDefinition(string id, string label, IEnumerable<EditorObjectDefinition> objects)
    {
        Id = Identity.Check(id);
        if (id == Identity.NativeLandscape || string.IsNullOrWhiteSpace(label)) throw new ArgumentException("Invalid palette.");
        Label = label;
        var copy = objects?.ToArray() ?? throw new ArgumentNullException(nameof(objects));
        if (copy.Length == 0 || copy.Select(o => o.Id).Distinct().Count() != copy.Length
            || copy.Select(o => o.NativeElement).Distinct().Count() != copy.Length)
            throw new ArgumentException("A palette requires unique object IDs and native slots.");
        Objects = Array.AsReadOnly(copy);
    }
}

/// <summary>
/// Session-only GUI selection. It has no reference to map state or a renderer.
/// Capture a placement intent at action start; later selection cannot alter it.
/// </summary>
public sealed class EditorPaletteSession
{
    private readonly Dictionary<string, EditorPaletteDefinition> palettes = new(StringComparer.Ordinal);
    public string SelectedId { get; private set; } = Identity.NativeLandscape;
    public IReadOnlyList<EditorPaletteDefinition> Palettes => palettes.Values.OrderBy(p => p.Id, StringComparer.Ordinal).ToArray();
    public event Action? SelectionChanged;
    public void Register(EditorPaletteDefinition palette) => palettes.Add(palette.Id, palette);
    public void Select(string id)
    {
        Identity.Check(id);
        if (id != Identity.NativeLandscape && !palettes.ContainsKey(id)) throw new InvalidOperationException("Palette unavailable: " + id);
        if (SelectedId == id) return;
        SelectedId = id;
        SelectionChanged?.Invoke();
    }
    public EditorPaletteDefinition? SelectedPalette => palettes.TryGetValue(SelectedId, out var palette) ? palette : null;
    public PlacementIntent Capture(string objectId)
    {
        var definition = SelectedPalette?.Objects.SingleOrDefault(o => o.Id == objectId)
            ?? throw new InvalidOperationException("Object is not in the selected palette.");
        return new PlacementIntent(SelectedId, definition.Id);
    }
}

/// <summary>Immutable appearance identity for a successful future placement.</summary>
public sealed class PlacementIntent
{
    public string PaletteId { get; }
    public string ObjectId { get; }
    public PlacementIntent(string paletteId, string objectId)
    { PaletteId = Identity.Check(paletteId); ObjectId = Identity.Check(objectId); }
}
