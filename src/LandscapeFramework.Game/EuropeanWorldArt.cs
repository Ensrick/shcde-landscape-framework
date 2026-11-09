using System;
using System.Collections.Generic;
using System.Linq;
using UnityEngine;

namespace LandscapeFramework.Game;

internal sealed class EuropeanWorldArt : IDisposable
{
    private readonly Dictionary<string, Sprite> sprites = new(StringComparer.Ordinal);
    private readonly Dictionary<Sprite, Sprite> sources = new();
    private readonly Dictionary<long, Sprite> nativeFrames = new();
    internal readonly HashSet<string> Commands = new(StringComparer.Ordinal);
    private readonly List<UnityEngine.Object> allocated = new();
    private bool disposed;
    internal Material Material { get; }
    internal EuropeanWorldArt()
    {
        if (spriteLoader.instance == null || !spriteLoader.instance.spritesLoaded) throw new InvalidOperationException("Wait until the game sprite loader is ready.");
        Material = new Material(Shader.Find("Sprites/Default") ?? throw new InvalidOperationException("Sprite shader unavailable."));
        Material.hideFlags = HideFlags.HideAndDontSave;
        allocated.Add(Material);
    }
    internal void Add(WorldFrameData row)
    {
        Sprite native = spriteLoader.instance.GetSprite(row.Name);
        if (native == null) return; // Extra SH1 frames are never invented as native slots.
        var resource = row.Resource;
        var texture = new Texture2D(2, 2, TextureFormat.RGBA32, false); allocated.Add(texture);
        texture.hideFlags = HideFlags.HideAndDontSave;
        if (!ImageConversion.LoadImage(texture, row.Bytes, true) || texture.width != resource.Width || texture.height != resource.Height)
            throw new FormatException("World PNG decode/dimensions failed: " + row.Name);
        texture.filterMode = native.texture.filterMode; texture.wrapMode = TextureWrapMode.Clamp;
        var sprite = Sprite.Create(texture, new Rect(0, 0, texture.width, texture.height), new Vector2(resource.PivotX, resource.PivotY), native.pixelsPerUnit, 0, SpriteMeshType.FullRect);
        sprite.name = "LandscapeFramework/" + resource.Id; allocated.Add(sprite); sprites.Add(row.Name, sprite);
        sprite.hideFlags = HideFlags.HideAndDontSave;
        sources.Add(native, sprite);
        nativeFrames.Add(((long)row.Group << 32) | (uint)row.Frame, sprite);
    }
    internal void Complete(IEnumerable<string> commands)
    {
        // Publish only with complete native coverage; birch remains excluded.
        foreach (var family in new[] { (2,512), (12,195), (55,1648), (60,512), (3,512), (9,65), (70,148), (30,148), (31,148) })
            if (nativeFrames.Keys.Count(key => key >> 32 == family.Item1) != family.Item2)
                throw new FormatException("European frame coverage is incomplete for native group " + family.Item1 + ". Rebuild the European profile.");
        foreach (string command in commands) Commands.Add(command);
        // Ground brushes drawing only the groups checked above need no new art.
        foreach (string command in LandscapeFramework.Core.EuropeanTools.CoveredGround) Commands.Add(command);
    }
    public void Dispose()
    {
        if (disposed) return; disposed = true;
        foreach (var item in allocated) UnityEngine.Object.Destroy(item);
        allocated.Clear(); sprites.Clear(); sources.Clear(); nativeFrames.Clear(); Commands.Clear();
    }
    internal Sprite? For(Sprite? native) => native != null && sources.TryGetValue(native, out var imported) ? imported : null;
    internal Sprite? For(int group, int frame) => nativeFrames.TryGetValue(((long)group << 32) | (uint)frame, out var sprite) ? sprite : null;
}
