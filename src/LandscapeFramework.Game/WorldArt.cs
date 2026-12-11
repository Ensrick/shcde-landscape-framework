using System;
using System.Collections.Generic;
using System.Linq;
using UnityEngine;

namespace LandscapeFramework.Game;

internal sealed class WorldArt : IDisposable
{
    private readonly Dictionary<string, Sprite> sprites = new(StringComparer.Ordinal);
    private readonly Dictionary<Sprite, Sprite> sources = new();
    private readonly Dictionary<long, Sprite> nativeFrames = new();
    private readonly Dictionary<string, Texture2D>? packTextures;
    internal readonly HashSet<string> Commands = new(StringComparer.Ordinal);
    private readonly List<UnityEngine.Object> allocated = new();
    private bool disposed;
    internal Material Material { get; }
    internal WorldArt(bool registeredTerrain = false)
    {
        if (spriteLoader.instance == null || !spriteLoader.instance.spritesLoaded) throw new InvalidOperationException("Wait until the game sprite loader is ready.");
        Material = new Material(Shader.Find("Sprites/Default") ?? throw new InvalidOperationException("Sprite shader unavailable."));
        Material.hideFlags = HideFlags.HideAndDontSave;
        allocated.Add(Material);
        if (registeredTerrain) packTextures = new Dictionary<string, Texture2D>(StringComparer.Ordinal);
    }
    internal void Add(WorldFrameData row)
    {
        Sprite native = spriteLoader.instance.GetSprite(row.Name);
        if (native == null)
        {
            if (packTextures != null) throw new FormatException("Registered native terrain frame is unavailable: " + row.Name);
            return; // Extra SH1 frames are never invented as native slots.
        }
        if (packTextures != null && spriteLoader.instance.GetGMSprite((Enums.GM)row.Group, row.Frame) != native)
            throw new FormatException("Registered terrain name does not match its native slot: " + row.Name);
        var resource = row.Resource;
        if (packTextures == null || !packTextures.TryGetValue(resource.Id, out var texture))
        {
            texture = Decode(row, native);
            packTextures?.Add(resource.Id, texture);
        }
        var sprite = Sprite.Create(texture, new Rect(0, 0, texture.width, texture.height), new Vector2(resource.PivotX, resource.PivotY), native.pixelsPerUnit, 0, SpriteMeshType.FullRect);
        sprite.name = "LandscapeFramework/" + resource.Id; allocated.Add(sprite); sprites.Add(row.Name, sprite);
        sprite.hideFlags = HideFlags.HideAndDontSave;
        if (packTextures == null) sources.Add(native, sprite);
        nativeFrames.Add(((long)row.Group << 32) | (uint)row.Frame, sprite);
    }
    private Texture2D Decode(WorldFrameData row, Sprite native)
    {
        var texture = new Texture2D(2, 2, TextureFormat.RGBA32, false);
        allocated.Add(texture);
        texture.hideFlags = HideFlags.HideAndDontSave;
        if (!ImageConversion.LoadImage(texture, row.Bytes, true)
            || texture.width != row.Resource.Width || texture.height != row.Resource.Height)
            throw new FormatException("World PNG decode/dimensions failed: " + row.Name);
        texture.filterMode = native.texture.filterMode;
        texture.wrapMode = TextureWrapMode.Clamp;
        return texture;
    }
    /// <summary>Per named family: frames drawn European, of those with a different pixel size, SH1 names Crusader lacks.</summary>
    internal readonly SortedDictionary<string, int[]> NamedStats = new(StringComparer.Ordinal);
    internal int NamedFrames { get; private set; }
    internal readonly List<string> NamedMismatchSamples = new();
    internal void AddNamed(WorldFrameData row, string family)
    {
        if (!NamedStats.TryGetValue(family, out var stats)) NamedStats.Add(family, stats = new int[3]);
        Sprite native = spriteLoader.instance.GetSprite(row.Name);
        if (native == null) { stats[2]++; return; }
        if (sources.ContainsKey(native)) return;
        var resource = row.Resource;
        // The frame name is the game's slot; each game's sprite of that name is its art for the
        // slot, cropped and anchored by its own pivot (as for ground and trees). A deer is not a
        // gazelle, so sizes differ; the size difference is counted, not rejected (0.3.8 self-test).
        int width = (int)Math.Round(native.rect.width), height = (int)Math.Round(native.rect.height);
        if (width != resource.Width || height != resource.Height)
        {
            stats[1]++;
            if (NamedMismatchSamples.Count < 12) NamedMismatchSamples.Add(row.Name + " native=" + width + "x" + height + " sh1=" + resource.Width + "x" + resource.Height);
        }
        var texture = Decode(row, native);
        var sprite = Sprite.Create(texture, new Rect(0, 0, texture.width, texture.height), new Vector2(resource.PivotX, resource.PivotY), native.pixelsPerUnit, 0, SpriteMeshType.FullRect);
        sprite.name = "LandscapeFramework/" + resource.Id; allocated.Add(sprite);
        sprite.hideFlags = HideFlags.HideAndDontSave;
        sources.Add(native, sprite);
        stats[0]++; NamedFrames++;
    }
    internal void Complete(IEnumerable<string> commands)
    {
        foreach (string command in commands) Commands.Add(command);
        // Registered packs declare exact, possibly partial, native frame coverage.
        // Their loader rejects any declared frame that cannot be bound.
        if (packTextures != null) return;
        // Publish only with complete native coverage; birch remains excluded.
        foreach (var family in new[] { (2,512), (12,195), (55,1648), (60,512), (3,512), (9,65), (70,148), (30,148), (31,148) })
            if (nativeFrames.Keys.Count(key => key >> 32 == family.Item1) != family.Item2)
                throw new FormatException("European frame coverage is incomplete for native group " + family.Item1 + ". Rebuild the European profile.");
        // Ground brushes drawing only the groups checked above need no new art.
        foreach (string command in LandscapeFramework.Core.EuropeanTools.CoveredGround) Commands.Add(command);
    }
    public void Dispose()
    {
        if (disposed) return; disposed = true;
        foreach (var item in allocated) UnityEngine.Object.Destroy(item);
        allocated.Clear(); sprites.Clear(); sources.Clear(); nativeFrames.Clear(); Commands.Clear(); NamedStats.Clear();
        packTextures?.Clear();
    }
    internal Sprite? For(Sprite? native) => native != null && sources.TryGetValue(native, out var imported) ? imported : null;
    internal Sprite? For(int group, int frame) => nativeFrames.TryGetValue(((long)group << 32) | (uint)frame, out var sprite) ? sprite : null;
}
