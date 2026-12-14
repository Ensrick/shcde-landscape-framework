using System;
using System.Collections.Generic;
using System.Linq;
using System.Diagnostics;
using BepInEx.Logging;
using LandscapeFramework.Core;
using Noesis;
using SHCDESE.API;
using SHCDESE.NoesisUtil;
using UnityEngine;

namespace LandscapeFramework.Game;

/// <summary>Unity-thread presentation only. Selection never calls a world renderer.</summary>
internal sealed class EditorUi : INoesisElementBindingAware
{
    private readonly ManualLogSource log;
    private readonly EditorPaletteSession session = new();
    private readonly Dictionary<string, EditorPack> packs = new(StringComparer.Ordinal);
    private readonly Dictionary<string, Texture2D> textures = new(StringComparer.Ordinal);
    private readonly Dictionary<string, CroppedBitmap> images = new(StringComparer.Ordinal);
    private readonly List<SlotState> changedSlots = new();
    private readonly Dictionary<string, IReadOnlyList<EditorSkinSlot>> skins = new(StringComparer.Ordinal);
    private static readonly DependencyProperty[] SpriteProperties = { CrusaderDE.PropEx.Sprite1Property, CrusaderDE.PropEx.Sprite2Property,
        CrusaderDE.PropEx.Sprite3Property, CrusaderDE.PropEx.Sprite4Property };
    private Grid? root;
    private ComboBox? selector;
    private TextBlock? status;
    private bool editor;
    private bool settingSelection;
    private bool restoreFailureReported;
    private bool europeanGuiWarm;
    private bool warmFailureReported;
    private readonly WorldPlacement? world;
    internal EditorUi(ManualLogSource log, WorldPlacement? world)
    {
        this.log = log; this.world = world;
        if (world != null) world.PreparationChanged += PreparationChanged;
    }
    private void PreparationChanged(string landscape)
    {
        if (!editor || session.SelectedPalette is not EditorPaletteDefinition palette) return;
        var pack = packs[palette.Id];
        if ((pack.Terrain != null ? palette.Id : pack.RequiresSh1De ? WorldPlacement.European : null) != landscape) return;
        SafeRefresh();
    }
    internal void Add(EditorPack pack)
    {
        if (root != null) throw new InvalidOperationException("Register editor packs before HUD creation; live pack registration is not supported.");
        session.Register(pack.Palette); packs.Add(pack.Palette.Id, pack);
        if (pack.Terrain != null) world?.RegisterTerrain(pack.Terrain);
    }
    internal string SelectedId => session.SelectedId;
    /// <summary>Whole-editor SH1 icon skin for a palette, derived from the installed HUD files at HUD load.</summary>
    internal void SetSkin(string paletteId, IReadOnlyList<EditorSkinSlot> slots) => skins[paletteId] = slots;
    internal bool HasCrop(string paletteId, string key) => packs.TryGetValue(paletteId, out var pack) && pack.Crops.ContainsKey(key);
    internal int SkinnedSlots { get; private set; }
    internal int SkinMissing { get; private set; }
    internal bool Editor => editor;
    /// <summary>Self-test: select a landscape through the real dropdown handler.</summary>
    internal bool SelectForTest(int index) { if (selector == null || index < 0 || index >= selector.Items.Count) return false; selector.SelectedIndex = index; return true; }
    internal bool HasRegisteredPack(string id) => packs.ContainsKey(id);
    internal bool SelectForTest(string id)
    {
        if (id == Identity.NativeLandscape) return SelectForTest(0);
        int index = 1;
        foreach (var palette in session.Palettes)
        {
            if (palette.Id == id) return SelectForTest(index);
            index++;
        }
        return false;
    }
    /// <summary>Self-test: element, command and whether each button now shows the expected SH1 icon.</summary>
    internal List<string> DescribeSkin()
    {
        var lines = new List<string>();
        var palette = session.SelectedPalette;
        if (palette == null || !skins.TryGetValue(palette.Id, out var skin)) return lines;
        var pack = packs[palette.Id];
        foreach (var slot in skin)
        {
            var control = GameXAMLManagerAPI.Instance.FindGlobalElement(slot.Element);
            object? value = control?.GetValue(CrusaderDE.PropEx.Sprite1Property);
            var expected = SlotIcons(pack, slot);
            bool shown = value != null && expected != null && ReferenceEquals(value, expected[0]);
            lines.Add(slot.Element + " " + slot.Command + " sh1_icon=" + shown);
        }
        return lines;
    }
    // Resource-only diagnostic; no selection changes or control mutations.
    internal int VerifyPaletteResources(string landscape)
    {
        var pack = packs[landscape]; int count = 0;
        foreach (var entry in pack.Palette.Objects)
            foreach (string key in entry.IconKeys) { Icon(pack, key); count++; }
        return count;
    }

    public void OnNoesisElementBound(FrameworkElement element)
    {
        if (ReferenceEquals(element, root)) return;
        RestoreSlots();
        if (selector != null) selector.SelectionChanged -= Selected;
        if (root != null) { root.Loaded -= Loaded; root.Unloaded -= Unloaded; }
        root = element as Grid ?? throw new InvalidOperationException("Landscape anchor is not a Grid.");
        root.Children.Clear();
        var panel = new StackPanel { Width = 240 };
        selector = new ComboBox { Height = 28, FontSize = 14, ToolTip = "Landscape for subsequent placements. Existing map content keeps its identity." };
        selector.Items.Add(new ComboBoxItem { Content = "Landscape: Crusader" });
        foreach (var palette in session.Palettes) selector.Items.Add(new ComboBoxItem { Content = "Landscape: " + palette.Label });
        selector.SelectedIndex = 0;
        selector.SelectionChanged += Selected;
        // 0.3.8: the status line is no longer shown. It covered the landscape/buildings
        // switch below the dropdown (author, 2026-11-09). It is kept detached for state only.
        status = new TextBlock();
        panel.Children.Add(selector); root.Children.Add(panel);
        root.Loaded += Loaded; root.Unloaded += Unloaded;
        session.Select(Identity.NativeLandscape);
        SafeRefresh();
        // The SH1 atlas is 8192x4096. Prepare its required crops while the HUD
        // is still loading, before the user can select a palette. Later selection
        // must not decode that atlas in a responsive editor callback.
        if (!europeanGuiWarm && packs.ContainsKey(WorldPlacement.European) && SteamContentAccess.Denial() == null)
        {
            try
            {
                var clock = Stopwatch.StartNew(); log.LogInfo("LF_UI stage=gui-prewarm-begin");
                int count = VerifyPaletteResources(WorldPlacement.European); europeanGuiWarm = true;
                log.LogInfo("LF_UI stage=gui-prewarm-ready resources=" + count + " elapsed_ms=" + clock.ElapsedMilliseconds);
            }
            catch (Exception error)
            {
                if (!warmFailureReported) log.LogWarning("LF_UI stage=gui-prewarm-failed error=" + error);
                warmFailureReported = true;
            }
        }
    }
    internal void SetEditor(bool active)
    {
        editor = active;
        settingSelection = true;
        try { session.Select(Identity.NativeLandscape); if (selector != null) selector.SelectedIndex = 0; }
        finally { settingSelection = false; }
        SafeRefresh();
        // Start loading European art as soon as the editor opens, so choosing
        // European later does not wait (0.3.6). Failures are reported once.
        if (active && world != null && world.Ready)
            try { world.Prepare(); }
            catch (Exception error) { log.LogWarning("LF_UI stage=prewarm-failed reason=" + error.Message); }
    }
    private void Loaded(object sender, RoutedEventArgs args) => SafeRefresh();
    private void Unloaded(object sender, RoutedEventArgs args) => RestoreSlots();
    private void Selected(object sender, SelectionChangedEventArgs args)
    {
        if (settingSelection || !editor || selector == null || selector.SelectedIndex < 0) return;
        string id = selector.SelectedIndex == 0 ? Identity.NativeLandscape : session.Palettes[selector.SelectedIndex - 1].Id;
        var clock = Stopwatch.StartNew();
        log.LogInfo("LF_UI stage=select-begin landscape=" + id);
        try
        {
            // Ground brushes use the selected landscape on the next stroke.
            // CancelPlacement clears the native action while leaving the
            // brush button checked, so it must not run for an active brush.
            if (!HasActiveTerrainBrush()) EditorDirector.instance?.CancelPlacement();
            session.Select(id);
            SafeRefresh();
        }
        catch (Exception error) { RestoreNative(error); }
        finally { log.LogInfo("LF_UI stage=select-end landscape=" + session.SelectedId + " elapsed_ms=" + clock.ElapsedMilliseconds); }
    }
    private static bool HasActiveTerrainBrush()
    {
        var controls = MainControls.instance;
        if (controls == null || controls.CurrentAction != 3) return false;
        var mapper = (Enums.eMappers)controls.CurrentSubAction;
        string command = mapper.ToString();
        // The remaining texture, height and water commands use native art,
        // but share the same native terrain action as the imported brushes.
        return TerrainPack.IsGroundBrush(command) || EuropeanTools.IsIdentityNeutral(command) || EuropeanTools.IsFeature(command)
            || mapper is Enums.eMappers.MAPPER_MAX or Enums.eMappers.MAPPER_STONES or Enums.eMappers.MAPPER_PEBBLES
                or Enums.eMappers.MAPPER_SEA or Enums.eMappers.MAPPER_RIVER or Enums.eMappers.MAPPER_FORD
                or Enums.eMappers.MAPPER_FOAM or Enums.eMappers.MAPPER_RIPPLE;
    }
    private void SafeRefresh()
    {
        try { Refresh(); }
        catch (Exception error) { RestoreNative(error); }
    }
    private void RestoreNative(Exception error)
    {
        RestoreSlots();
        settingSelection = true;
        try
        {
            session.Select(Identity.NativeLandscape);
            if (selector != null) selector.SelectedIndex = 0;
            if (status != null) status.Text = "Native tools restored; landscape GUI unavailable.";
        }
        catch (Exception restoreError)
        {
            if (!restoreFailureReported) log.LogError("Landscape GUI control retired during restoration: " + restoreError.Message);
            restoreFailureReported = true;
        }
        finally { settingSelection = false; }
        log.LogError("Landscape GUI adaptation failed; native presentation restored: " + error.Message);
    }
    private void Refresh()
    {
        RestoreSlots();
        if (root == null || status == null) return;
        root.Visibility = editor ? Visibility.Visible : Visibility.Collapsed;
        if (!editor) return;
        var palette = session.SelectedPalette;
        if (palette == null) { status.Text = "Native editor tools"; return; }
        var pack = packs[palette.Id];
        if (pack.RequiresSh1De)
        {
            string? reason = SteamContentAccess.Denial();
            if (reason != null) throw new InvalidOperationException(reason);
        }
        // Keep editor menus usable during preparation. Only a brush declared
        // by a pending terrain pack waits for its art.
        string? terrain = pack.Terrain != null ? palette.Id : pack.RequiresSh1De ? WorldPlacement.European : null;
        if (world != null && terrain != null && !world.Prepare(terrain))
        {
            status.Text = world.TerrainPreparationStatus(terrain);
            return;
        }
        var presentationClock = Stopwatch.StartNew();
        log.LogInfo("LF_UI stage=palette-gui-begin landscape=" + palette.Id);
        // 0.3.6: no tool or menu is disabled. Unsupported tools and all
        // structures run natively (WorldPlacement.Enter), so menus stay usable.
        int count = 0;
        foreach (var entry in palette.Objects)
        {
            // Birch still plants Crusader's tree under European; keep its Crusader icon.
            if (EditorSkin.KeepsCrusaderIcon(entry.NativeCommand)) continue;
            var control = GameXAMLManagerAPI.Instance.FindGlobalElement(entry.NativeElement);
            if (control == null) throw new InvalidOperationException("Editor slot missing: " + entry.NativeElement);
            if (!(control is Noesis.Button) && !(control is RadioButton)) throw new InvalidOperationException("Editor slot is not a placement button.");
            object parameter = control.GetValue(Noesis.Button.CommandParameterProperty);
            if (!string.Equals(parameter as string, entry.NativeCommand, StringComparison.Ordinal))
                throw new InvalidOperationException("Editor command changed: " + entry.NativeElement);
            var state = new SlotState(control); changedSlots.Add(state);
            for (int i = 0; i < 4; i++) state.Set(SpriteProperties[i], Icon(pack, entry.IconKeys[i]));
            state.Set(FrameworkElement.TagProperty, entry.Label);
            count++;
        }
        // 0.3.7: every other editor tool whose click places European or identical
        // art shows SH1's icon for the same command. Tools that still place
        // Crusader art keep Crusader icons. A changed native slot is skipped, not fatal.
        var done = new HashSet<string>(palette.Objects.Select(o => o.NativeElement), StringComparer.Ordinal);
        int skinned = 0, missing = 0;
        if (skins.TryGetValue(palette.Id, out var skin))
            foreach (var slot in skin)
            {
                if (!done.Add(slot.Element)) continue;
                var control = GameXAMLManagerAPI.Instance.FindGlobalElement(slot.Element);
                if ((!(control is Noesis.Button) && !(control is RadioButton))
                    || !string.Equals(control!.GetValue(Noesis.Button.CommandParameterProperty) as string, slot.Command, StringComparison.Ordinal))
                { missing++; continue; }
                var icons = SlotIcons(pack, slot);
                if (icons == null) { missing++; continue; }
                var state = new SlotState(control); changedSlots.Add(state);
                for (int i = 0; i < 4; i++) state.Set(SpriteProperties[i], icons[i]);
                skinned++;
            }
        SkinnedSlots = count + skinned; SkinMissing = missing;
        status.Text = world != null && world.Ready
            ? palette.Label + ": earth, earth and stones, grass, scrub, thick scrub, driven sand, beach, oak, pine and chestnut paint European. Tools with Crusader icons and all buildings still place Crusader style. Existing placements keep their landscapes."
            : palette.Label + " GUI preview (" + SkinnedSlots + " tools). Enable the mixed placement prototype to paint.";
        log.LogInfo("LF_UI stage=palette-gui-ready tools=" + count + " skinned=" + skinned + " skin_missing=" + missing + " elapsed_ms=" + presentationClock.ElapsedMilliseconds);
    }
    private readonly Dictionary<string, ImageSource[]> tileIcons = new(StringComparer.Ordinal);
    /// <summary>Four icon states for a skin slot: SH1 atlas crops, or a European tile drawn as the icon.</summary>
    private ImageSource[]? SlotIcons(EditorPack pack, EditorSkinSlot slot)
    {
        if (slot.IconKeys.Count == 4) return slot.IconKeys.Select(key => (ImageSource)Icon(pack, key)).ToArray();
        if (slot.TileFrame == 0) return null;
        string key = slot.TileGroup + "-" + slot.TileFrame;
        if (tileIcons.TryGetValue(key, out var cached)) return cached;
        var sprite = world?.FrameSprite(slot.TileGroup, slot.TileFrame);
        if (sprite == null) return null; // European art not loaded yet
        var tile = Readable(sprite.texture);
        try
        {
            // Normal, hover (brighter), selected (warm outline); disabled = normal.
            var normal = TileCanvas(tile, 1f, false, key + "-1");
            var states = new ImageSource[] { normal, TileCanvas(tile, 1.18f, false, key + "-2"), TileCanvas(tile, 1.05f, true, key + "-3"), normal };
            tileIcons.Add(key, states);
            return states;
        }
        finally { UnityEngine.Object.Destroy(tile); }
    }
    private static Texture2D Readable(UnityEngine.Texture source)
    {
        // Imported frames are GPU-only; copy one through a render target to read it.
        var target = RenderTexture.GetTemporary(source.width, source.height, 0, RenderTextureFormat.ARGB32);
        Graphics.Blit(source, target);
        var active = RenderTexture.active; RenderTexture.active = target;
        var copy = new Texture2D(source.width, source.height, UnityEngine.TextureFormat.RGBA32, false);
        copy.ReadPixels(new UnityEngine.Rect(0, 0, source.width, source.height), 0, 0); copy.Apply();
        RenderTexture.active = active; RenderTexture.ReleaseTemporary(target);
        return copy;
    }
    private ImageSource TileCanvas(Texture2D tile, float brightness, bool outline, string name)
    {
        const int width = 160, height = 90;
        float scale = Math.Min((width - 12f) / tile.width, (height - 8f) / tile.height);
        int drawnWidth = (int)(tile.width * scale), drawnHeight = (int)(tile.height * scale);
        int left = (width - drawnWidth) / 2, bottom = (height - drawnHeight) / 2;
        var pixels = new Color32[width * height];
        for (int y = 0; y < drawnHeight; y++)
            for (int x = 0; x < drawnWidth; x++)
            {
                UnityEngine.Color c = tile.GetPixelBilinear((x + 0.5f) / drawnWidth, (y + 0.5f) / drawnHeight);
                // Noesis blends premultiplied alpha; imported frames keep colour in
                // transparent texels, which would otherwise add a bright box.
                float a = c.a < 0.02f ? 0f : c.a;
                c.r = Math.Min(1f, c.r * brightness) * a; c.g = Math.Min(1f, c.g * brightness) * a; c.b = Math.Min(1f, c.b * brightness) * a; c.a = a;
                pixels[(bottom + y) * width + left + x] = c;
            }
        if (outline)
        {
            var glow = new Color32(255, 226, 150, 255);
            var source = (Color32[])pixels.Clone();
            for (int y = 1; y < height - 1; y++)
                for (int x = 1; x < width - 1; x++)
                    if (source[y * width + x].a < 40 && (source[y * width + x - 1].a > 120 || source[y * width + x + 1].a > 120
                        || source[(y - 1) * width + x].a > 120 || source[(y + 1) * width + x].a > 120))
                        pixels[y * width + x] = glow;
        }
        var texture = new Texture2D(width, height, UnityEngine.TextureFormat.RGBA32, false) { name = "LandscapeFramework/icon-" + name };
        texture.SetPixels32(pixels); texture.Apply(false, true);
        textures.Add("icon-" + name, texture);
        NoesisTextureProvider.instance.Register("LandscapeFramework/icon-" + name + ".png", texture);
        return new BitmapImage(new Uri("LandscapeFramework/icon-" + name + ".png", UriKind.Relative));
    }
    private CroppedBitmap Icon(EditorPack pack, string key)
    {
        string id = pack.Palette.Id + "/" + key;
        if (images.TryGetValue(id, out var existing)) return existing;
        var crop = pack.Crops[key];
        if (!textures.TryGetValue(crop.TextureSha256, out var texture))
        {
            var clock = Stopwatch.StartNew();
            log.LogInfo("LF_UI stage=gui-atlas-begin sha256=" + crop.TextureSha256);
            if (PackReader.Hash(crop.TexturePath) != crop.TextureSha256) throw new InvalidOperationException("Atlas changed after pack validation.");
            texture = new Texture2D(2, 2, UnityEngine.TextureFormat.RGBA32, false);
            if (!ImageConversion.LoadImage(texture, System.IO.File.ReadAllBytes(crop.TexturePath), true))
            { UnityEngine.Object.Destroy(texture); throw new InvalidOperationException("Atlas PNG decoding failed."); }
            texture.name = "LandscapeFramework/" + crop.TextureSha256;
            textures.Add(crop.TextureSha256, texture);
            NoesisTextureProvider.instance.Register("LandscapeFramework/" + crop.TextureSha256 + ".png", texture);
            log.LogInfo("LF_UI stage=gui-atlas-ready width=" + texture.width + " height=" + texture.height + " elapsed_ms=" + clock.ElapsedMilliseconds);
        }
        if ((long)crop.X + crop.Width > texture.width || (long)crop.Y + crop.Height > texture.height)
            throw new InvalidOperationException("GUI crop exceeds its atlas.");
        var source = new BitmapImage(new Uri("LandscapeFramework/" + crop.TextureSha256 + ".png", UriKind.Relative));
        var image = new CroppedBitmap(source, new Int32Rect(crop.X, crop.Y, crop.Width, crop.Height));
        images.Add(id, image);
        return image;
    }
    private void RestoreSlots()
    {
        // Reverse order: a control set twice gets its original value back last.
        for (int index = changedSlots.Count - 1; index >= 0; index--)
            try { changedSlots[index].Restore(); }
            catch (Exception error)
            {
                if (restoreFailureReported) continue;
                restoreFailureReported = true;
                log.LogError("Landscape GUI restoration failed for a retired control: " + error.Message);
            }
        changedSlots.Clear();
    }
    private sealed class SlotState
    {
        private readonly FrameworkElement target;
        private readonly List<(DependencyProperty Property, BindingBase? Binding, object Value)> values = new();
        internal SlotState(FrameworkElement target) { this.target = target; }
        internal void Set(DependencyProperty property, object value)
        {
            values.Add((property, BindingOperations.GetBindingBase(target, property), target.GetValue(property)));
            target.SetCurrentValue(property, value);
        }
        internal void Restore()
        {
            foreach (var saved in values)
                if (saved.Binding != null) BindingOperations.SetBinding(target, saved.Property, saved.Binding);
                else target.SetCurrentValue(saved.Property, saved.Value);
        }
    }
}
