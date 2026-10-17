using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using System.Linq;
using BepInEx;
using UnityEngine;

namespace LandscapeFramework.Game;

internal sealed class EuropeanWorldArt
{
    private readonly Dictionary<string, Sprite> sprites = new(StringComparer.Ordinal);
    private readonly Dictionary<Sprite, Sprite> sources = new();
    private readonly Dictionary<long, Sprite> nativeFrames = new();
    internal readonly HashSet<string> Commands = new(StringComparer.Ordinal);
    internal Material Material { get; }
    internal EuropeanWorldArt(LocalContentService content)
    {
        if (spriteLoader.instance == null || !spriteLoader.instance.spritesLoaded) throw new InvalidOperationException("Wait until the game sprite loader is ready.");
        string path = PackReader.Inside(content.EditorPackDirectory, "world.json");
        if (PackReader.Hash(path) != content.WorldDefinitionHash) throw new FormatException("European world definition changed.");
        using var document = JsonDocument.Parse(File.ReadAllText(path)); var root = document.RootElement;
        if (root.GetProperty("schema").GetInt32() != 1 || root.GetProperty("landscape").GetString() != WorldPlacement.European ||
            root.GetProperty("native_assembly_sha256").GetString() != PackReader.Hash(ManagedGameAssembly.InstalledFile(typeof(GameMap).Assembly, Paths.ManagedPath))) throw new FormatException("Unsupported world bindings.");
        Material = new Material(Shader.Find("Sprites/Default") ?? throw new InvalidOperationException("Sprite shader unavailable."));
        Material.hideFlags = HideFlags.HideAndDontSave;
        var allocated = new List<UnityEngine.Object>(); allocated.Add(Material);
        try
        {
            foreach (var command in root.GetProperty("commands").EnumerateArray()) Commands.Add(command.GetString()!);
            foreach (var row in root.GetProperty("resources").EnumerateArray())
            {
                string name = row.GetProperty("native_name").GetString()!;
                Sprite native = spriteLoader.instance.GetSprite(name);
                if (native == null) continue; // Extra SH1 frames are never invented as native slots.
                var resource = content.Resolve(row.GetProperty("id").GetString()!);
                if (resource.SourceType != "Sprite" || resource.SourceName != name) throw new FormatException("World source binding mismatch.");
                var texture = new Texture2D(2, 2, TextureFormat.RGBA32, false); allocated.Add(texture);
                texture.hideFlags = HideFlags.HideAndDontSave;
                if (!ImageConversion.LoadImage(texture, File.ReadAllBytes(resource.FilePath), true)) throw new FormatException("World PNG decode failed: " + name);
                texture.filterMode = native.texture.filterMode; texture.wrapMode = TextureWrapMode.Clamp;
                var sprite = Sprite.Create(texture, new Rect(0, 0, texture.width, texture.height), new Vector2(resource.PivotX, resource.PivotY), native.pixelsPerUnit, 0, SpriteMeshType.FullRect);
                sprite.name = "LandscapeFramework/" + resource.Id; allocated.Add(sprite); sprites.Add(name, sprite);
                sprite.hideFlags = HideFlags.HideAndDontSave;
                sources.Add(native, sprite);
                int group = row.GetProperty("native_group").GetInt32(), frame = row.GetProperty("native_frame").GetInt32();
                if (group < 0 || group > 233 || frame < 0 || frame > 10000) throw new FormatException("Invalid native frame binding.");
                nativeFrames.Add(((long)group << 32) | (uint)frame, sprite);
            }
            // Complete native frame coverage for enabled tools, including rotation,
            // wind and fall frames. Birch is excluded until its 73->148 mapping is audited.
            foreach (var family in new[] { (2,512), (12,195), (55,1648), (60,512), (3,512), (9,65), (70,148), (30,148), (31,148) })
                if (nativeFrames.Keys.Count(key => key >> 32 == family.Item1) != family.Item2)
                    throw new FormatException("European frame coverage is incomplete for native group " + family.Item1 + ". Rebuild the European profile.");
        }
        catch { foreach (var item in allocated) UnityEngine.Object.Destroy(item); throw; }
    }
    internal Sprite? For(Sprite? native) => native != null && sources.TryGetValue(native, out var imported) ? imported : null;
    internal Sprite? For(int group, int frame) => nativeFrames.TryGetValue(((long)group << 32) | (uint)frame, out var sprite) ? sprite : null;
}

/// <summary>Camera callback after all normal world-draw modifiers. No file I/O,
/// allocation, selection lookup or native mutation occurs on this render path.</summary>
internal sealed class LandscapeWorldSprite : MonoBehaviour
{
    internal WorldPlacement? Owner;
    internal SpriteRenderer? Renderer;
    internal GameMap? Map;
    internal int X, Y, File, Frame, DrawId, SceneEpoch, MetadataEpoch;
    internal string Landscape = LandscapeFramework.Core.Identity.NativeLandscape;
    internal Sprite? AppliedSprite, PreviousSprite;
    internal Material? PreviousMaterial;
    internal Color PreviousColor;
    private void OnEnable() { Owner = null; }
    private void OnDisable() { Owner = null; }
    private void OnWillRenderObject() { if (Owner != null) Owner.RouteObject(this); }
}
