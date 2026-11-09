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
    private void PreparationChanged()
    {
        if (!editor || session.SelectedId != WorldPlacement.European) return;
        if (world!.Loading) { if (status != null) status.Text = world.PreparationStatus; }
        else SafeRefresh();
    }
    internal void Add(EditorPack pack)
    {
        if (root != null) throw new InvalidOperationException("Register editor packs before HUD creation; live pack registration is not supported.");
        session.Register(pack.Palette); packs.Add(pack.Palette.Id, pack);
    }
    internal string SelectedId => session.SelectedId;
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
        status = new TextBlock { FontSize = 12, TextWrapping = TextWrapping.Wrap, Margin = new Thickness(0, 4, 0, 0) };
        panel.Children.Add(selector); panel.Children.Add(status); root.Children.Add(panel);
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
            // Change cursor/session state only, never already placed content.
            EditorDirector.instance?.CancelPlacement();
            session.Select(id);
            SafeRefresh();
        }
        catch (Exception error) { RestoreNative(error); }
        finally { log.LogInfo("LF_UI stage=select-end landscape=" + session.SelectedId + " elapsed_ms=" + clock.ElapsedMilliseconds); }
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
            if (world != null && !world.Prepare())
            {
                foreach (string container in new[] { "BuildMenuGrid", "MEMenuGrid" })
                {
                    var panel = GameXAMLManagerAPI.Instance.FindGlobalElement(container);
                    if (panel == null) continue;
                    var state = new SlotState(panel); changedSlots.Add(state); state.Set(UIElement.IsEnabledProperty, false);
                }
                status.Text = world.PreparationStatus;
                return;
            }
        }
        var presentationClock = Stopwatch.StartNew();
        log.LogInfo("LF_UI stage=palette-gui-begin landscape=" + palette.Id);
        foreach (string container in new[] { "BuildMenuGrid", "MEMenuGrid" })
        {
            var panel = GameXAMLManagerAPI.Instance.FindGlobalElement(container);
            if (panel == null) throw new InvalidOperationException("Editor tool container missing: " + container);
            var state = new SlotState(panel); changedSlots.Add(state);
            if (world == null) state.Set(UIElement.IsEnabledProperty, false);
            else GateTools(panel, palette.Id);
        }
        int count = 0;
        foreach (var entry in palette.Objects)
        {
            var control = GameXAMLManagerAPI.Instance.FindGlobalElement(entry.NativeElement);
            if (control == null) throw new InvalidOperationException("Editor slot missing: " + entry.NativeElement);
            if (!(control is Noesis.Button) && !(control is RadioButton)) throw new InvalidOperationException("Editor slot is not a placement button.");
            object parameter = control.GetValue(Noesis.Button.CommandParameterProperty);
            if (!string.Equals(parameter as string, entry.NativeCommand, StringComparison.Ordinal))
                throw new InvalidOperationException("Editor command changed: " + entry.NativeElement);
            var state = new SlotState(control); changedSlots.Add(state);
            var properties = new[] { CrusaderDE.PropEx.Sprite1Property, CrusaderDE.PropEx.Sprite2Property,
                CrusaderDE.PropEx.Sprite3Property, CrusaderDE.PropEx.Sprite4Property };
            for (int i = 0; i < 4; i++) state.Set(properties[i], Icon(pack, entry.IconKeys[i]));
            state.Set(FrameworkElement.TagProperty, entry.Label);
            if (world?.Supports(palette.Id, entry.NativeCommand) != true) state.Set(UIElement.IsEnabledProperty, false);
            count++;
        }
        status.Text = world != null && world.Ready
            ? palette.Label + ": earth, grass, scrub, thick scrub, driven sand, beach, oak, pine and chestnut; height tools and eraser stay available. Existing placements keep their landscapes. Birch pose mapping pending."
            : palette.Label + " GUI preview (" + count + " tools). Enable the mixed placement prototype to paint.";
        log.LogInfo("LF_UI stage=palette-gui-ready tools=" + count + " elapsed_ms=" + presentationClock.ElapsedMilliseconds);
    }
    private void GateTools(DependencyObject root, string landscape)
    {
        if (root is Noesis.Button || root is RadioButton)
        {
            var control = (FrameworkElement)root;
            string? command = control.GetValue(Noesis.Button.CommandParameterProperty) as string;
            if (command != null && (command.StartsWith("MAPPER_", StringComparison.Ordinal) || command.StartsWith("STRUCT_", StringComparison.Ordinal)) && world?.Supports(landscape, command) != true)
            { var state = new SlotState(control); changedSlots.Add(state); state.Set(UIElement.IsEnabledProperty, false); }
        }
        for (int index = 0; index < VisualTreeHelper.GetChildrenCount(root); index++) GateTools(VisualTreeHelper.GetChild(root, index), landscape);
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
        foreach (var slot in changedSlots)
            try { slot.Restore(); }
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
