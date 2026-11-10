using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using System.Threading;
using BepInEx;
using BepInEx.Logging;
using LandscapeFramework.Core;
using R3;
using SHCDESE.API;
using SHCDESE.API.LowLevel;
using SHCDESE.EventAPI;
using SHCDESE.EventAPI.MapEditor;
using SHCDESE.Interop;
using SHCDESE.Interop.Enums;
using UnityEngine;
using UnityEngine.Tilemaps;

namespace LandscapeFramework.Game;

internal sealed class WorldPlacement
{
    internal const string European = "sh1de:european";
    internal const string ManagedHash = "bc8b6a395f01d48557db413600c8dd8d1fdfd3abdf97bfbbb68a3c56b04fd789";
    private sealed class Frame { internal int Group, Image; }
    private sealed class Scope { internal string? Landscape; internal string Command = ""; internal int Kind; }
    private const int ClickScope = 0, BrushScope = 1, VegetationScope = 2;
    // The last editor click, recorded where the game issues it: EditorDirector.preDLLCallActions
    // runs inside EngineInterface.run on the engine thread ("Stronghold1Engine"), not on
    // Unity's thread. Native brushes paint later in that engine tick, outside PlaceMapperItem.
    private sealed class EditorAction { internal string Command = ""; internal string? Landscape; internal long Stamp; internal int Thread; }
    private volatile EditorAction? lastAction;
    private static readonly long ActionLifetime = Stopwatch.Frequency * 2;
    [ThreadStatic] private static Stack<Scope>? scopes;
    private readonly int unityThread = Thread.CurrentThread.ManagedThreadId;
    private readonly Func<string> selected;
    private readonly ManualLogSource log;
    private readonly SynchronizationContext unityContext;
    private readonly ConditionalWeakTable<GameMapTile, Frame> frames = new();
    private readonly List<IDisposable> subscriptions = new();
    private readonly Dictionary<int, PlacedObject> deleting = new();
    private PlacementState state = new();
    private byte[]? invalidMetadata;
    private PlacementIl? managed;
    private AcceptedTerrainHook? native;
    private volatile EuropeanWorldArt? art;
    private volatile WorldArtLoad? loading;
    private Exception? loadFailure;
    private int refreshAfterLoad = -1;
    internal event Action? PreparationChanged;
    internal bool Loading => loading != null;
    internal string PreparationStatus => loading?.Status ?? "European resources are ready.";
    internal int PreparedFrames { get; private set; }
    internal int PreparationSlices { get; private set; }
    internal double PreparationMaximumSlice { get; private set; }
    internal byte[] DiagnosticIdentities() => invalidMetadata ?? state.Save();
    private bool editor, missionActive, warned;
    private bool groundReported, treeReported, tileReported, spriteReported;
    private int sceneEpoch, metadataEpoch;
    internal bool Ready => managed != null && native != null && invalidMetadata == null;
    internal WorldPlacement(Func<string> selected, ManualLogSource log)
    { this.selected = selected; this.log = log; unityContext = SynchronizationContext.Current ?? throw new InvalidOperationException("Unity synchronization context unavailable."); }
    internal void Register()
    {
        if (PackReader.Hash(ManagedGameAssembly.InstalledFile(typeof(GameMap).Assembly, Paths.ManagedPath)) != ManagedHash)
            throw new InvalidOperationException("Unsupported managed game build; placement IL was not changed.");
        if (typeof(GameTileManagerAPI).Assembly.GetType("SHCDESE.API.GameMapperAPI") != null)
            throw new InvalidOperationException("This Extender provides a newer mapper owner API. Update the adapter to consume it before enabling mixed placement.");
        // Layout gate applies to the installed ABI, not a neighbouring checkout.
        if (Marshal.SizeOf(typeof(GameVegetation)) != 156 || Marshal.OffsetOf(typeof(GameVegetation), nameof(GameVegetation.r_TilePositionX)).ToInt32() != 0x6e)
            throw new InvalidOperationException("Unsupported vegetation ABI.");
        managed = new PlacementIl(this);
        try
        {
            if (!ModSaveDataAPI.Instance.RegisterModDataHandler(FrameworkPlugin.Guid + ".Placements",
                _ => invalidMetadata ?? state.Save(), (bytes, _) => {
                    try
                    {
                        state = PlacementState.Load(bytes); invalidMetadata = null;
                        metadataEpoch++;
                        log.LogInfo("Landscape identities loaded: " + state.TerrainCount + " terrain, " + state.ObjectCount + " objects.");
                        var loaded = state;
                        unityContext.Post(_ => {
                            if (!missionActive || !ReferenceEquals(state, loaded) || loaded.TerrainCount + loaded.ObjectCount == 0) return;
                            try { RebindLoadedObjects(); Prepare(true); } catch (Exception error) { Warn(error); }
                        }, null);
                    }
                    catch (Exception error) { invalidMetadata = (byte[])bytes.Clone(); state = new PlacementState(); Warn(error); }
                }, () => { state = new PlacementState(); invalidMetadata = null; deleting.Clear(); dirty.Clear(); editor = false; missionActive = false; sceneEpoch++; }))
                throw new InvalidOperationException("Placement save handler is already registered.");
            subscriptions.Add(VegetationR3EventHooks.OnVegetationCreate.Observable.Subscribe(e => {
              try {
                if (e.Phase != EventHookPhase.Post || invalidMetadata != null || !TrySlot(e.ReturnValue, out var vegetation)) return;
                if (vegetation.r_TilePositionX != e.TileX || vegetation.r_TilePositionY != e.TileY || vegetation.r_VegetationType != e.VegetationType) return;
                Scope? scope = Current;
                string? landscape = scope?.Landscape;
                if (scope == null && outsideTreeLines < 5)
                { outsideTreeLines++; log.LogInfo("LF_PLACE tree-created outside placement scope kind=" + e.VegetationType + " at=" + e.TileX + "," + e.TileY); }
                if (landscape != null && IsTreeCommand(scope!.Command))
                {
                    state.AcceptObject(e.TileX, e.TileY, (ushort)e.VegetationType, vegetation.r_GlobalId, landscape);
                    if (landscape == European) Interlocked.Increment(ref treesAccepted);
                    if (landscape == European && !treeReported)
                    { treeReported = true; log.LogInfo("Landscape first European tree recorded: slot=" + e.ReturnValue + " global=" + vegetation.r_GlobalId + " kind=" + e.VegetationType); }
                }
                else
                {
                    // World creation cannot inherit a current menu choice. Keep a
                    // growth update to the same native identity, clear stale lifetimes.
                    var previous = state.ObjectAt(e.TileX, e.TileY, (ushort)e.VegetationType);
                    if (previous != null && previous.GlobalId != vegetation.r_GlobalId)
                        state.RemoveObject(previous.X, previous.Y, previous.Kind, previous.GlobalId);
                }
              } catch (Exception error) { Warn(error); }
            }));
            subscriptions.Add(VegetationR3EventHooks.OnVegetationDelete.Observable.Subscribe(e => {
              try {
                if (e.Phase == EventHookPhase.Pre)
                {
                    deleting.Remove(e.VegetationId);
                    if (TrySlot(e.VegetationId, out var vegetation))
                    {
                        var value = state.ObjectAt(vegetation.r_TilePositionX, vegetation.r_TilePositionY, (ushort)vegetation.r_VegetationType);
                        if (value != null && value.GlobalId == vegetation.r_GlobalId) deleting[e.VegetationId] = value;
                    }
                }
                else if (deleting.TryGetValue(e.VegetationId, out var value))
                {
                    deleting.Remove(e.VegetationId);
                    if (!TrySlot(e.VegetationId, out var live) || live.r_GlobalId != value.GlobalId)
                        state.RemoveObject(value.X, value.Y, value.Kind, value.GlobalId);
                }
              } catch (Exception error) { Warn(error); }
            }));
            subscriptions.Add(MapEditorR3EventHooks.OnSetTileType.Observable.Subscribe(e => Brush(e.Phase, "set-" + (int)e.TileType)));
            subscriptions.Add(MapEditorR3EventHooks.OnSetTileTypeToNone.Observable.Subscribe(e => Brush(e.Phase, "none")));
            subscriptions.Add(MapEditorR3EventHooks.OnVegetationPlace.Observable.Subscribe(e => Vegetation(e.Phase, (int)e.Mappers)));
            CrusaderLibrary.Instance.LibraryLoaded += NativeLoaded;
        }
        catch { managed.Dispose(); managed = null; throw; }
    }
    private void NativeLoaded(CrusaderLibraryLoadContext context)
    {
        try
        {
            string path = Path.Combine(Paths.GameRootPath, "Stronghold Crusader Definitive Edition_Data/Plugins/x86_64/CrusaderDE.dll");
            native = new AcceptedTerrainHook(context, path, Accepted, Warn);
            log.LogInfo("Landscape accepted-cell observation ready; native brush and existing refresh hooks preserved.");
        }
        catch (Exception error) { Warn(error); }
    }
    private static Scope? Current => scopes != null && scopes.Count > 0 ? scopes.Peek() : null;
    internal bool Enter(int mapper, bool inGame, bool constructingOnly, int mouseState)
    {
        var scope = new Scope(); (scopes ??= new Stack<Scope>()).Push(scope);
        try
        {
            // 0.3.7: no thread test. The editor issues every click from the engine
            // thread (EngineInterface.run -> EditorDirector.preDLLCallActions); 0.3.6
            // required Unity's thread and so ignored every real click.
            if (!editor || inGame || constructingOnly || mouseState == 0) return true;
            scope.Command = ((Enums.eMappers)mapper).ToString();
            bool allow = Decide(scope.Command, out scope.Landscape, out string result);
            lastAction = new EditorAction { Command = scope.Command, Landscape = scope.Landscape, Stamp = Stopwatch.GetTimestamp(), Thread = Thread.CurrentThread.ManagedThreadId };
            Decision(scope.Command, selected(), result);
            Interlocked.Increment(ref clicks);
            return allow;
        }
        catch (Exception error) { Warn(error); return true; }
    }
    /// <summary>Landscape for the next placement by this tool. False blocks the native call.</summary>
    private bool Decide(string command, out string? landscape, out string result)
    {
        landscape = null;
        string choice = selected();
        if (choice == Identity.NativeLandscape) { if (Ready) landscape = choice; result = "crusader"; return true; }
        if (choice != European) { result = "native-unknown-choice"; return true; }
        var loaded = art;
        if (Ready && loaded != null && loaded.Commands.Contains(command)) { landscape = European; result = "european"; return true; }
        // A European tool used before its art finishes loading waits rather
        // than painting Crusader cells the author did not ask for.
        if (loaded == null && loading != null && EuropeanCandidates.Contains(command)) { result = "blocked-loading"; return false; }
        // Structures, height/eraser/back and tools without European art run
        // natively with no identity, instead of being blocked.
        result = Ready ? "native" : "native-hooks-not-ready";
        return true;
    }
    // Native brush and vegetation calls run on the engine thread after the click
    // that requested them. Their SE events bracket exactly the native writes.
    private void Brush(EventHookPhase phase, string kind)
    {
        try
        {
            if (phase == EventHookPhase.Pre)
            {
                var scope = new Scope { Kind = BrushScope };
                var action = lastAction;
                long ticks = action == null ? -1 : Stopwatch.GetTimestamp() - action.Stamp;
                if (editor && action != null && action.Thread == Thread.CurrentThread.ManagedThreadId && ticks >= 0 && ticks < ActionLifetime)
                { scope.Command = action.Command; scope.Landscape = action.Landscape; }
                (scopes ??= new Stack<Scope>()).Push(scope);
                Interlocked.Increment(ref brushes);
                string key = scope.Command + "|" + scope.Landscape + "|" + kind;
                if (brushLines < 30 && key != lastBrush)
                {
                    brushLines++; lastBrush = key;
                    log.LogInfo("LF_PLACE brush kind=" + kind + " command=" + (scope.Command == "" ? "none" : scope.Command) + " landscape=" + (scope.Landscape ?? "none")
                        + " age_ms=" + (ticks < 0 ? -1 : ticks * 1000 / Stopwatch.Frequency) + " thread=" + Thread.CurrentThread.ManagedThreadId);
                }
            }
            else
            {
                if (scopes != null && scopes.Count > 0 && scopes.Peek().Kind == BrushScope) scopes.Pop();
                Flush();
            }
        }
        catch (Exception error) { Warn(error); }
    }
    private void Vegetation(EventHookPhase phase, int mapper)
    {
        try
        {
            if (phase == EventHookPhase.Pre)
            {
                var scope = new Scope { Kind = VegetationScope, Command = ((Enums.eMappers)mapper).ToString() };
                if (editor) Decide(scope.Command, out scope.Landscape, out _);
                (scopes ??= new Stack<Scope>()).Push(scope);
            }
            else if (scopes != null && scopes.Count > 0 && scopes.Peek().Kind == VegetationScope) scopes.Pop();
        }
        catch (Exception error) { Warn(error); }
    }
    private string lastBrush = "";
    private int brushLines, clicks, brushes, routedTiles, routedObjects, groundAccepted, treesAccepted;
    internal int Clicks => clicks;
    internal int Brushes => brushes;
    internal int RoutedTiles => routedTiles;
    internal int RoutedObjects => routedObjects;
    internal int GroundAccepted => groundAccepted;
    internal int TreesAccepted => treesAccepted;
    internal string GroundAt(int x, int y) => state.Ground(x, y);
    internal string? ObjectLandscapeAt(int x, int y, ushort kind) => state.ObjectAt(x, y, kind)?.Landscape;
    internal int TerrainRecords => state.TerrainCount;
    internal int ObjectRecords => state.ObjectCount;
    internal bool ArtReady => art != null;
    internal Sprite? FrameSprite(int group, int frame) => art?.For(group, frame);
    // Diagnostics: the last European ground frame drawn per cell (Unity thread only).
    private readonly Dictionary<int, string> routedFrames = new();
    internal string FrameAt(int x, int y) => routedFrames.TryGetValue(x | (y << 16), out var frame) ? frame : "none";
    private static readonly HashSet<string> EuropeanCandidates = new(StringComparer.Ordinal)
    {
        "MAPPER_LAND", "MAPPER_DIRT", "MAPPER_GRASS", "MAPPER_OAK", "MAPPER_PINE", "MAPPER_CHESTNUT",
        "MAPPER_SCRUB", "MAPPER_SCRUBGRASS", "MAPPER_DUNES", "MAPPER_BEACH",
    };
    // Bounded diagnostics (0.3.6): log each change of (command, result) and
    // each change of observed-cell scope, at most 60 and 40 lines per process.
    private string lastDecision = "", lastObserved = "";
    private int decisionLines, observedLines, outsideTreeLines;
    private void Decision(string command, string choice, string result)
    {
        string key = command + "|" + choice + "|" + result;
        if (key == lastDecision || decisionLines >= 60) return;
        lastDecision = key; decisionLines++;
        log.LogInfo("LF_PLACE decision command=" + command + " choice=" + choice + " result=" + result + " ready=" + Ready + " art=" + (art != null) + " loading=" + (loading != null));
    }
    private void Observed(Scope? scope, bool cleanup)
    {
        string key = (scope?.Command ?? "none") + "|" + (scope?.Landscape ?? "none") + "|" + cleanup;
        if (key == lastObserved || observedLines >= 40) return;
        lastObserved = key; observedLines++;
        log.LogInfo("LF_PLACE observed-cell scope_command=" + (scope?.Command ?? "none") + " landscape=" + (scope?.Landscape ?? "none") + " cleanup=" + cleanup);
    }
    internal void Exit() { if (scopes != null && scopes.Count > 0 && scopes.Peek().Kind == ClickScope) scopes.Pop(); try { Flush(); } catch (Exception error) { Warn(error); } }
    internal void SetMission(bool active, bool editorMode)
    {
        missionActive = active; editor = active && editorMode;
        if (active && (state.TerrainCount > 0 || state.ObjectCount > 0))
            try { RebindLoadedObjects(); Prepare(true); } catch (Exception error) { Warn(error); }
    }
    internal bool Supports(string landscape, string command) => landscape == European && Ready && art != null
        && (art.Commands.Contains(command) || EuropeanTools.IsIdentityNeutral(command));
    internal bool Prepare(bool refreshLoadedMap = false)
    {
        if (!Ready) throw new InvalidOperationException("Placement hooks or saved identity data are unavailable.");
        string? reason = SteamContentAccess.Denial(); if (reason != null) throw new InvalidOperationException(reason);
        if (art != null) { if (refreshLoadedMap) TilemapManager.instance?.triggerTMFullRefresh(); return true; }
        if (loadFailure != null) throw new InvalidOperationException("European resource preparation failed; see LF_LOAD diagnostics in the game log.", loadFailure);
        if (refreshLoadedMap) refreshAfterLoad = sceneEpoch;
        if (loading == null)
        {
            var content = FrameworkPlugin.Content!;
            loading = new WorldArtLoad(content.EditorPackDirectory, content.WorldDefinitionHash, ManagedHash, content.CreateImageReader(), message => log.LogInfo(message));
            try { LandscapeLoadDriver.Begin(PumpArt, StopArt); }
            catch { StopArt(); throw; }
        }
        return false;
    }
    private bool PumpArt()
    {
        var job = loading; if (job == null) return false;
        bool keep = job.Pump();
        if (!keep)
        {
            art = job.Result; loadFailure = job.Failure; loading = null;
            PreparedFrames = job.Count; PreparationSlices = job.Slices; PreparationMaximumSlice = job.MaximumSliceMilliseconds;
            if (art != null && missionActive && refreshAfterLoad == sceneEpoch)
                try { TilemapManager.instance?.triggerTMFullRefresh(); } catch (Exception error) { Warn(error); }
            refreshAfterLoad = -1;
        }
        try { PreparationChanged?.Invoke(); } catch (Exception error) { Warn(error); }
        return keep;
    }
    private void StopArt()
    {
        loading?.Dispose(); loading = null;
        if (art == null) loadFailure = new OperationCanceledException("European loading owner stopped.");
    }
    private void Accepted(int nativeId, int y, bool cleanup)
    {
        Scope? scope = Current;
        Observed(scope, cleanup);
        if (scope?.Landscape == null || !Ready || y < 0 || y >= PlacementState.Extent) return;
        if (cleanup ? scope.Command != "MAPPER_LAND" : scope.Landscape != Identity.NativeLandscape && scope.Command != "MAPPER_GRASS" && scope.Command != "MAPPER_DIRT"
            && !EuropeanTools.IsCoveredGround(scope.Command)) return;
        var tiles = GameTileManagerAPI.Instance;
        int x = tiles.GetTileXFromTileIdAndY(nativeId, y);
        if (x < 0 || x >= PlacementState.Extent || tiles.GetTileId(x, y) != nativeId) return;
        state.AcceptGround(x, y, scope.Landscape);
        if (scope.Landscape == European) Interlocked.Increment(ref groundAccepted);
        if (scope.Landscape == European && !groundReported)
        { groundReported = true; log.LogInfo("Landscape first accepted European paint cell: " + x + "," + y + "."); }
        // Native paint already schedules semantic updates. Refresh this accepted
        // cell and neighbours only; neighbours receive no new visual identity.
        for (int dx = -1; dx <= 1; dx++) for (int dy = -1; dy <= 1; dy++)
            if (x + dx >= 0 && y + dy >= 0 && x + dx < PlacementState.Extent && y + dy < PlacementState.Extent)
                dirty.Add((x + dx) | ((y + dy) << 16));
    }
    private readonly HashSet<int> dirty = new();
    internal void Flush()
    {
        if (dirty.Count == 0 || GameMap.instance == null) return;
        foreach (int cell in dirty) GameTileManagerAPI.Instance.RefreshTileAreaVisuals(cell & 0xffff, cell >> 16);
        dirty.Clear();
    }
    internal void RememberFrame(GameMapTile tile, int group, int image, int light)
    {
        if (tile == null) return;
        var frame = frames.GetValue(tile, _ => new Frame()); frame.Group = group; frame.Image = image;
    }
    internal void RouteTile(Vector3Int location, ref TileData output)
    {
        if (art == null || GameMap.instance == null || output.sprite == null) return;
        try
        {
            var tile = GameMap.instance.getMapTile(location.x, location.y);
            if (tile == null || tile.debugTileImage != null || state.Ground(tile.gameMapX, tile.gameMapY) != European) return;
            Sprite? imported = null;
            if (location.z == 0 && frames.TryGetValue(tile, out var frame)) imported = art.For(frame.Group, frame.Image);
            else if (location.z == 1) imported = art.For(tile.lastChevronFile, tile.lastChevronImage) ?? art.For(output.sprite);
            if (imported != null)
            {
                output.sprite = imported; if (location.z == 0) tile.mirrorTileImage = imported;
                routedTiles++;
                if (location.z == 0 && frames.TryGetValue(tile, out var drawn) && (routedFrames.Count < 4096 || routedFrames.ContainsKey(tile.gameMapX | (tile.gameMapY << 16))))
                    routedFrames[tile.gameMapX | (tile.gameMapY << 16)] = drawn.Group + "/" + drawn.Image;
                if (!tileReported) { tileReported = true; log.LogInfo("Landscape first stored European terrain sprite routed."); }
            }
            else if (location.z == 0 && frames.TryGetValue(tile, out var missing) && (missing.Group == 2 || missing.Group == 12 || missing.Group == 55 || missing.Group == 60))
                Warn(new InvalidOperationException("European ground frame unavailable; identity retained: " + missing.Group + "/" + missing.Image));
        }
        catch (Exception error) { Warn(error); }
    }
    internal void DrawObject(SpriteRenderer renderer, int file, int image, int colour, bool alternate, int chopFeet, int transparency, GameMap map, int drawId, int x, int y)
    {
        SpriteMapping.SetBodySprite(renderer, file, image, colour, alternate, chopFeet, transparency);
        var binding = renderer.GetComponent<LandscapeWorldSprite>();
        if (file != 70 && file != 30 && file != 31) { if (binding != null) binding.Owner = null; return; }
        binding ??= renderer.gameObject.AddComponent<LandscapeWorldSprite>();
        bool newLifetime = !ReferenceEquals(binding.Owner, this) || binding.SceneEpoch != sceneEpoch || binding.DrawId != drawId || binding.File != file;
        binding.Owner = this; binding.Renderer = renderer; binding.Map = map;
        binding.X = x; binding.Y = y; binding.File = file; binding.Frame = image; binding.DrawId = drawId;
        binding.SceneEpoch = sceneEpoch;
        if (newLifetime || binding.MetadataEpoch != metadataEpoch) CaptureObjectStyle(binding);
        binding.AppliedSprite = null;
    }
    internal void DetachObject(GameSprite value)
    {
        if (value?.sprRenderer == null) return;
        var binding = value.sprRenderer.GetComponent<LandscapeWorldSprite>(); if (binding != null) binding.Owner = null;
    }
    private void CaptureObjectStyle(LandscapeWorldSprite binding)
    {
        binding.MetadataEpoch = metadataEpoch; binding.Landscape = Identity.NativeLandscape;
        var tile = binding.Map?.getMapTile(binding.X, binding.Y); if (tile == null) return;
        ushort kind = binding.File == 70 ? (ushort)2 : binding.File == 30 ? (ushort)3 : (ushort)1;
        binding.Landscape = state.ObjectAt(tile.gameMapX, tile.gameMapY, kind)?.Landscape ?? Identity.NativeLandscape;
    }
    internal void DrawGhost(SpriteRenderer renderer, int file, int image, int colour, bool alternate, int chopFeet, int transparency)
    {
        SpriteMapping.SetBodySprite(renderer, file, image, colour, alternate, chopFeet, transparency);
        if (!editor || art == null || selected() != European) return;
        Sprite? sprite = art.For(file, EuropeanTools.ObjectFrame(file, image)); if (sprite == null) return;
        renderer.sprite = sprite; renderer.sharedMaterial = art.Material;
        renderer.color = new Color(1, 1, 1, renderer.color.a);
    }
    internal void RouteObject(LandscapeWorldSprite binding)
    {
        if (art == null || binding.Renderer == null || binding.Map == null || !ReferenceEquals(binding.Map, GameMap.instance)) return;
        try
        {
            if (binding.SceneEpoch != sceneEpoch) return;
            if (binding.MetadataEpoch != metadataEpoch) CaptureObjectStyle(binding);
            if (binding.Landscape != European)
            {
                if (binding.AppliedSprite != null && binding.Renderer.sprite == binding.AppliedSprite)
                { binding.Renderer.sprite = binding.PreviousSprite; binding.Renderer.sharedMaterial = binding.PreviousMaterial; binding.Renderer.color = binding.PreviousColor; }
                binding.AppliedSprite = null; return;
            }
            Sprite? sprite = art.For(binding.File, EuropeanTools.ObjectFrame(binding.File, binding.Frame));
            if (sprite == null) { Warn(new InvalidOperationException("European object frame unavailable; identity retained: " + binding.File + "/" + binding.Frame)); return; }
            var renderer = binding.Renderer;
            if (renderer.sprite != binding.AppliedSprite)
            { binding.PreviousSprite = renderer.sprite; binding.PreviousMaterial = renderer.sharedMaterial; binding.PreviousColor = renderer.color; }
            renderer.sprite = sprite; renderer.sharedMaterial = art.Material;
            renderer.color = new Color(1, 1, 1, binding.PreviousColor.a); binding.AppliedSprite = sprite;
            routedObjects++;
            if (!spriteReported) { spriteReported = true; log.LogInfo("Landscape first stored European object sprite routed before camera draw."); }
        }
        catch (Exception error) { Warn(error); }
    }
    private static bool IsTreeCommand(string command) => command == "MAPPER_OAK" || command == "MAPPER_PINE" || command == "MAPPER_CHESTNUT";
    private void RebindLoadedObjects()
    {
        // Native allocation/global numbers need not survive map reconstruction.
        // Rebind only explicit saved coordinate/kind records, once at load/start,
        // and never infer a style from the current dropdown or neighbouring soil.
        var live = new Dictionary<(int X, int Y, ushort Kind), uint>();
        var span = GameVegetationManagerAPI.Instance.GetVegetationAsSpan();
        for (int slot = 1; slot < span.Length; slot++)
        {
            var value = span[slot];
            if (value.r_GlobalId == 0 || value.r_AliveState == AliveState.None || value.r_AliveState == AliveState.MarkedForDeletion) continue;
            var key = ((int)value.r_TilePositionX, (int)value.r_TilePositionY, (ushort)value.r_VegetationType);
            if (live.ContainsKey(key)) live[key] = 0; // Ambiguous overlapping objects cannot be guessed.
            else live.Add(key, value.r_GlobalId);
        }
        foreach (var value in state.SnapshotObjects())
            if (live.TryGetValue((value.X, value.Y, value.Kind), out uint global) && global != 0)
                state.RebindObject(value.X, value.Y, value.Kind, value.GlobalId, global);
    }
    private static unsafe bool TrySlot(long nativeSlot, out GameVegetation result)
    {
        result = default;
        var span = GameVegetationManagerAPI.Instance.GetVegetationAsSpan();
        if (nativeSlot < 1 || nativeSlot >= span.Length) return false;
        // The native allocator returns an array slot. Public TryGetVegetationById
        // subtracts one; using that accessor here reads the previous object.
        result = span[(int)nativeSlot];
        return result.r_GlobalId != 0 && result.r_AliveState != AliveState.None && result.r_AliveState != AliveState.MarkedForDeletion;
    }
    private void Warn(Exception error) { if (warned) return; warned = true; log.LogError("Landscape placement unavailable: " + error.Message); }
}
