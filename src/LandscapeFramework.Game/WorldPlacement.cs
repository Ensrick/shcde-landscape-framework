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
using MonoMod.RuntimeDetour;
using R3;
using SHCDESE.API;
using SHCDESE.API.LowLevel;
using SHCDESE.EventAPI;
using SHCDESE.EventAPI.MapEditor;
using SHCDESE.EventAPI.Units;
using SHCDESE.Interop;
using SHCDESE.Interop.Enums;
using UnityEngine;
using UnityEngine.Tilemaps;

namespace LandscapeFramework.Game;

internal sealed partial class WorldPlacement
{
    internal const string European = "sh1de:european";
    internal const string ManagedHash = "bc8b6a395f01d48557db413600c8dd8d1fdfd3abdf97bfbbb68a3c56b04fd789";
    private sealed class Frame { internal int Group, Image; }
    private sealed class Scope { internal string? Landscape; internal string Command = ""; internal int Kind; internal EditorAction? Action; }
    private const int ClickScope = 0, BrushScope = 1, VegetationScope = 2, AnimalScope = 3;
    // The last editor click, recorded where the game issues it: EditorDirector.preDLLCallActions
    // runs inside EngineInterface.run on the engine thread ("Stronghold1Engine"), not on
    // Unity's thread. Native brushes paint later in that engine tick, outside PlaceMapperItem.
    private sealed class EditorAction { internal string Command = ""; internal string? Landscape; internal long Stamp; internal int Thread, X, Y; internal PlacementState? Scene; }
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
    private readonly object featureGate = new();
    private byte[]? invalidMetadata;
    private PlacementIl? managed;
    private AcceptedTerrainHook? native;
    // 0.3.9: APIShared's shared accepted-cell observation (TerrainCellEditBroker, APIShared #203) when the
    // installed APIShared provides it; otherwise the private hook below. Never both.
    private IDisposable? sharedCells;
    private volatile WorldArt? art;
    private volatile WorldArtLoad? loading;
    private Exception? loadFailure;
    private int refreshAfterLoad = -1;
    internal event Action<string>? PreparationChanged;
    internal bool Loading => loading != null;
    internal string PreparationStatus => loading?.Status ?? "European resources are ready.";
    internal int PreparedFrames { get; private set; }
    internal int PreparationSlices { get; private set; }
    internal double PreparationMaximumSlice { get; private set; }
    internal byte[] DiagnosticIdentities() => invalidMetadata ?? state.Save();
    private volatile bool editor, missionActive;
    private bool warned;
    private bool groundReported, treeReported, tileReported, spriteReported;
    private int sceneEpoch, metadataEpoch;
    // 0.3.11: the shared broker registration counts as the accepted-cell observer (0.3.9/0.3.10 required the
    // private hook, so with the broker every European tool fell back to "native-hooks-not-ready").
    internal bool Ready => managed != null && (native != null || sharedCells != null) && invalidMetadata == null;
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
                        var loaded = PlacementState.Load(bytes);
                        ResetFeatureState(loaded, invalid: null);
                        metadataEpoch++;
                        log.LogInfo("Landscape identities loaded: " + state.TerrainCount + " terrain, " + state.ObjectCount + " objects.");
                        unityContext.Post(_ => {
                            if (!missionActive || !ReferenceEquals(state, loaded) || !loaded.HasRecords) return;
                            RestoreMapArt(loaded);
                        }, null);
                    }
                    catch (Exception error) { ResetFeatureState(new PlacementState(), (byte[])bytes.Clone()); Warn(error); }
                }, () => { editor = false; missionActive = false; ResetFeatureState(new PlacementState(), invalid: null); deleting.Clear(); dirty.Clear(); sceneEpoch++; }))
                throw new InvalidOperationException("Placement save handler is already registered.");
            subscriptions.Add(VegetationR3EventHooks.OnVegetationCreate.Observable.Subscribe(e => {
              try {
                if (e.Phase != EventHookPhase.Post || invalidMetadata != null || !TrySlot(e.ReturnValue, out var vegetation)) return;
                if (vegetation.r_TilePositionX != e.TileX || vegetation.r_TilePositionY != e.TileY || vegetation.r_VegetationType != e.VegetationType) return;
                Scope? scope = Current;
                string? landscape = scope?.Landscape;
                if (scope == null && outsideTreeLines < 5)
                { outsideTreeLines++; log.LogInfo("LF_PLACE tree-created outside placement scope kind=" + e.VegetationType + " at=" + e.TileX + "," + e.TileY); }
                if (landscape != null && EuropeanTools.IsVegetation(scope!.Command))
                {
                    state.AcceptObject(e.TileX, e.TileY, (ushort)e.VegetationType, vegetation.r_GlobalId, landscape);
                    Interlocked.Increment(ref identityEpoch);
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
            subscriptions.Add(MapEditorR3EventHooks.OnSetTileType.Observable.Subscribe(e => Brush(e.Phase, "set-" + (int)e.TileType, e)));
            subscriptions.Add(MapEditorR3EventHooks.OnSetTileTypeToNone.Observable.Subscribe(e => Brush(e.Phase, "none")));
            subscriptions.Add(MapEditorR3EventHooks.OnVegetationPlace.Observable.Subscribe(e => Vegetation(e.Phase, (int)e.Mappers)));
            // 0.3.8: animals keep the landscape chosen when placed, for life.
            subscriptions.Add(MapEditorR3EventHooks.OnAnimalPlace.Observable.Subscribe(e => Animal(e.Phase, (int)e.MappersValue, e.ReturnValue, e.WorldTileX, e.WorldTileY)));
            subscriptions.Add(UnitR3EventHooks.OnUnitCreate.Observable.Subscribe(UnitCreated));
            // The engine-tick detour for feature tools is installed at editor entry
            // (SetMission), not here: the engine calls preDLLCallActions from the front end on.
            CrusaderLibrary.Instance.LibraryLoaded += NativeLoaded;
        }
        catch { managed.Dispose(); managed = null; throw; }
    }
    private void NativeLoaded(CrusaderLibraryLoadContext context)
    {
        try
        {
            if (TryUseSharedCells(out string sharedReason))
            {
                log.LogInfo("Landscape accepted-cell observation ready through APIShared TerrainCellEditBroker; no private patch.");
                return;
            }
            if (sharedReason.Length != 0) log.LogInfo("Landscape accepted-cell observation: APIShared broker not used (" + sharedReason + "); private hook.");
            string path = Path.Combine(Paths.GameRootPath, "Stronghold Crusader Definitive Edition_Data/Plugins/x86_64/CrusaderDE.dll");
            native = new AcceptedTerrainHook(context, path, Accepted, Warn);
            log.LogInfo("Landscape accepted-cell observation ready; native brush and existing refresh hooks preserved.");
        }
        catch (Exception error) { Warn(error); }
    }
    // Separate, non-inlined: an APIShared build without the broker fails only this call's JIT.
    private bool TryUseSharedCells(out string reason)
    {
        try { return RegisterSharedCells(out reason); }
        catch (Exception error) when (error is TypeLoadException || error is MissingMethodException || error is MissingFieldException)
        { reason = string.Empty; return false; } // Older APIShared: keep the private hook silently.
    }
    [MethodImpl(MethodImplOptions.NoInlining)]
    private bool RegisterSharedCells(out string reason)
    {
        // Only the after-observed-write phase: Landscape records the accepted tile; it reads no terrain byte.
        if (!APIShared.WorldMutations.TerrainCellEditBroker.TryRegister(FrameworkPlugin.Guid, "accepted-cells", 0, null,
                (in APIShared.WorldMutations.TerrainCellEdit edit) => Accepted(edit.TileId, edit.Y,
                    edit.Kind == APIShared.WorldMutations.TerrainCellEditKind.Clear),
                out var registration, out reason)) return false;
        registration.SetEnabled(true);
        sharedCells = registration;
        return true;
    }
    private static Scope? Current => scopes != null && scopes.Count > 0 ? scopes.Peek() : null;
    internal bool Enter(int mapper, int x, int y, int size, bool inGame, bool constructingOnly, int mouseState)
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
            lastAction = new EditorAction { Command = scope.Command, Landscape = scope.Landscape, Stamp = Stopwatch.GetTimestamp(), Thread = Thread.CurrentThread.ManagedThreadId, X = x, Y = y, Scene = state };
            if (allow && scope.Landscape != null && EuropeanTools.IsFeature(scope.Command))
            {
                watchBig = scope.Command.StartsWith("MAPPER_BIGROCK", StringComparison.Ordinal);
                watchGround = scope.Command == "MAPPER_MARSH" || scope.Command == "MAPPER_OIL";
                StartWatch(x, y, size, scope.Landscape);
            }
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
        if (choice != European) return DecideRegisteredGround(choice, command, out landscape, out result);
        var loaded = art;
        // Terrain and named rocks are published together. Waiting here keeps a
        // European stroke from drawing Crusader art until a later refresh.
        if (loaded == null && (command == "MAPPER_ROCKY" || command == "MAPPER_BOULDERS" || (loading != null && EuropeanCandidates.Contains(command))))
        { result = loading != null ? "blocked-loading" : "blocked-no-art"; return false; }
        if (Ready && loaded != null && loaded.Commands.Contains(command)) { landscape = European; result = "european"; return true; }
        // 0.3.8: rocks, animals and every vegetation tool record European even where
        // no European art exists yet; the art follows from installed content.
        if (Ready && EuropeanTools.IsTracked(command)) { landscape = European; result = "european-tracked"; return true; }
        // Structures, height/eraser/back and tools without European art run
        // natively with no identity, instead of being blocked.
        result = Ready ? "native" : "native-hooks-not-ready";
        return true;
    }
    // Native brush and vegetation calls run on the engine thread after the click
    // that requested them. Their SE events bracket exactly the native writes.
    private void Brush(EventHookPhase phase, string kind, BrushSetTileTypeEventArgs? edit = null)
    {
        try
        {
            if (phase == EventHookPhase.Pre)
            {
                var scope = new Scope { Kind = BrushScope };
                var action = lastAction;
                long ticks = action == null ? -1 : Stopwatch.GetTimestamp() - action.Stamp;
                if (editor && action != null && action.Thread == Thread.CurrentThread.ManagedThreadId && ticks >= 0 && ticks < ActionLifetime)
                { scope.Command = action.Command; scope.Landscape = action.Landscape; scope.Action = action; }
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
                if (scopes != null && scopes.Count > 0 && scopes.Peek().Kind == BrushScope)
                {
                    var scope = scopes.Pop();
                    if (edit != null) RepaintRockStyle(scope, edit);
                }
                Flush();
            }
        }
        catch (Exception error) { Warn(error); }
    }
    // Native Rocky/Boulders can accept the brush and keep all geometry bytes
    // identical. A style stroke still applies to the matching live feature.
    // The exact post call, packed GFX group, and property together exclude
    // empty soil and a rejected or unrelated brush.
    private void RepaintRockStyle(Scope scope, BrushSetTileTypeEventArgs edit)
    {
        var action = scope.Action;
        string? landscape = scope.Landscape;
        if (!editor || !Ready || action == null || !ReferenceEquals(action, lastAction) || landscape == null
            || edit.ReturnValue != 1 || (int)edit.TileType != 0 || edit.CenterTileY != action.Y
            || edit.BrushSize != 1) return;
        int group;
        TilePropertyFlag marker;
        if (scope.Command == "MAPPER_ROCKY") { group = 56; marker = TilePropertyFlag.ImpassableEdge; }
        else if (scope.Command == "MAPPER_BOULDERS") { group = 12; marker = TilePropertyFlag.HasStone; }
        else return;
        if (edit.TileProperty != marker) return;
        var tiles = GameTileManagerAPI.Instance;
        if (!tiles.IsTileInsideMapBounds(action.X, action.Y) || tiles.GetTileId(action.X, action.Y) != edit.CenterTileId) return;

        // ReturnValue is for the whole brush. Only a one-cell stroke proves
        // the accepted footprint when the engine leaves its geometry unchanged.
        int tile = edit.CenterTileId;
        var graphics = tiles.GetGfxLayer();
        var structures = tiles.GetStructureLayer();
        if (tile < 0 || tile >= graphics.Length || tile >= structures.Length || structures[tile] != 0 ||
            (graphics[tile] >> 16) != group || !tiles.HasTilePropertyFlag(tile, marker)) return;

        lock (featureGate)
        {
            if (!ReferenceEquals(action.Scene, state) || state.Ground(action.X, action.Y) == landscape) return;
            int cell = action.X | (action.Y << 16);
            featureCandidates.TryRemove(cell, out _);
            changedCells.TryRemove(cell, out _);
            state.AcceptGround(action.X, action.Y, landscape);
            Interlocked.Increment(ref featureCells);
            dirty.Add(cell);
        }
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
    internal bool RecordTerrainDiagnostics { get; set; }
    // Draw diagnostics are written and read on the Unity thread. The metadata
    // epoch also fences an archive callback that can run on the engine thread.
    private readonly Dictionary<int, (int Epoch, string Frame, string Art)> routedFrames = new();
    internal string FrameAt(int x, int y) => routedFrames.TryGetValue(x | (y << 16), out var frame)
        && frame.Epoch == metadataEpoch ? frame.Frame : "none";
    internal string TerrainArtAt(int x, int y) => routedFrames.TryGetValue(x | (y << 16), out var frame)
        && frame.Epoch == metadataEpoch ? frame.Art : "";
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
    internal void Exit()
    {
        if (scopes != null && scopes.Count > 0 && scopes.Peek().Kind == ClickScope) scopes.Pop();
        try { if (watches.Count > 0) DiffWatches(); Flush(); } catch (Exception error) { Warn(error); }
    }
    internal void SetMission(bool active, bool editorMode)
    {
        missionActive = active; editor = active && editorMode;
        if (!active) routedFrames.Clear();
        // Unity thread, editor map open: the same point the in-game self-test detours this method.
        if (editor && engineTick == null)
            try { engineTick = new Hook(typeof(EditorDirector).GetMethod(nameof(EditorDirector.preDLLCallActions))!, new PreDllHook(EngineTick)); }
            catch (Exception error) { Warn(error); }
        if (active && state.HasRecords) RestoreMapArt(state);
    }
    internal bool Supports(string landscape, string command) => Ready && (landscape == European
        ? art != null && (art.Commands.Contains(command) || EuropeanTools.IsIdentityNeutral(command))
        : registeredTerrain.TryGetValue(landscape, out var registered) && registered.Art != null && registered.Pack.Supports(command));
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
            var named = content.SpritesNamed(name => NamedFamilies.Family(name) != null);
            loading = new WorldArtLoad(content.EditorPackDirectory, content.WorldDefinitionHash, ManagedHash, content.CreateImageReader(), message => log.LogInfo(message), named);
            try { LandscapeLoadDriver.Begin(PumpArt, StopArt); }
            catch { StopArt(); throw; }
        }
        return false;
    }
    private bool PumpArt()
    {
        var job = loading; if (job == null) return false;
        bool keep = job.Pump();
        bool changed = false;
        if (art == null && job.Result != null)
        {
            // Ground and trees publish first; named families keep loading into the same art.
            art = job.Result; changed = true;
            PreparedFrames = job.Count; PreparationSlices = job.Slices; PreparationMaximumSlice = job.MaximumSliceMilliseconds;
            if (missionActive && refreshAfterLoad == sceneEpoch)
                try { TilemapManager.instance?.triggerTMFullRefresh(); } catch (Exception error) { Warn(error); }
            refreshAfterLoad = -1;
        }
        if (!keep)
        {
            loadFailure = job.Failure; loading = null; NamedReady = job.NamedComplete;
            if (art == null) changed = true;
            // Structures, rocks and features now have their SH1 frames: redraw once.
            else if (missionActive) try { TilemapManager.instance?.triggerTMFullRefresh(); } catch (Exception error) { Warn(error); }
            refreshAfterLoad = -1;
        }
        if (changed) try { PreparationChanged?.Invoke(European); } catch (Exception error) { Warn(error); }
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
        if (cleanup ? scope.Command != "MAPPER_LAND" : scope.Landscape != Identity.NativeLandscape
            && (scope.Command == "MAPPER_LAND" || !TerrainPack.IsGroundBrush(scope.Command))) return;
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
        var frame = frames.GetValue(tile, _ => new Frame());
        bool changed = frame.Group != group || frame.Image != image;
        frame.Group = group; frame.Image = image;
        if (changed && !featureCandidates.IsEmpty) TagFeature(tile.gameMapX, tile.gameMapY, group);
    }
    private void TagFeature(int x, int y, int group, FeatureWatch? layerChange = null)
    {
        if (x < 0 || y < 0 || x >= PlacementState.Extent || y >= PlacementState.Extent) return;
        int key = x | (y << 16);
        if (!featureCandidates.TryGetValue(key, out var candidate) ||
            (layerChange != null && !ReferenceEquals(layerChange, candidate))) return;
        // Commit and retire the candidate together. A delayed Unity redraw
        // must not restore a palette the engine has since painted over.
        lock (featureGate)
        {
            if (!featureCandidates.TryGetValue(key, out var current) || !ReferenceEquals(current, candidate) ||
                !ReferenceEquals(candidate.Scene, state)) return;
            if (changedCells.TryGetValue(key, out var change) && ReferenceEquals(change, candidate))
                changedCells.TryRemove(key, out _);
            if (Stopwatch.GetTimestamp() > candidate.Until) { featureCandidates.TryRemove(key, out _); return; }
            if (!candidate.AnyFrame && group != 12 && group != 56) return;
            featureCandidates.TryRemove(key, out _);
            state.AcceptGround(x, y, candidate.Landscape);
            Interlocked.Increment(ref featureCells);
        }
    }
    internal void RouteTile(Vector3Int location, ref TileData output)
    {
        var european = art;
        if ((european == null && !hasRegisteredArt) || GameMap.instance == null || output.sprite == null) return;
        try
        {
            var tile = GameMap.instance.getMapTile(location.x, location.y);
            if (tile == null || tile.debugTileImage != null) return;
            int cellX = tile.gameMapX, cellY = tile.gameMapY;
            int cell = cellX | (cellY << 16);
            bool recordRoute = RecordTerrainDiagnostics && location.z == 0;
            if (recordRoute) routedFrames.Remove(cell);
            Sprite? imported = null;
            frames.TryGetValue(tile, out var frame);
            if (location.z <= 1 && missionActive)
            {
                // 0.3.8: a building's cells (every frame and chevron on its footprint)
                // follow the building; a wall's cells (its tile_walls sides and walkway)
                // follow the wall. Decided once, then remembered in the map.
                string? style = null;
                int building = StructureId(cellX, cellY);
                if (building > 0)
                {
                    if (european == null) return;
                    style = BuildingStyle(building);
                }
                else if (IsWallCell(tile, cellX, cellY)) style = StructureLandscape(cellX, cellY);
                else if (location.z == 0 && wallsSeen && state.WallAt(cellX, cellY) != null) state.RemoveWall(cellX, cellY); // that wall is gone
                if (style != null)
                {
                    if (style != European || european == null) return;
                    imported = location.z == 0 ? (frame != null ? european.For(frame.Group, frame.Image) : null) ?? european.For(output.sprite) : european.For(output.sprite);
                    if (imported == null) { unmappedStructures++; return; }
                    output.sprite = imported; if (location.z == 0) tile.mirrorTileImage = imported;
                    routedStructures++;
                    return;
                }
            }
            // A cell the layer diff found changed, whose rock frame was set before the diff ran.
            string styleId = state.Ground(cellX, cellY);
            if (location.z == 0 && frame != null && !featureCandidates.IsEmpty && changedCells.TryGetValue(cell, out var layerChange))
            {
                TagFeature(cellX, cellY, frame.Group, layerChange);
                styleId = state.Ground(cellX, cellY);
            }
            if (styleId == Identity.NativeLandscape) return;
            WorldArt? groundArt = styleId == European ? european
                : hasRegisteredArt && registeredTerrain.TryGetValue(styleId, out var registered) ? registered.Art : null;
            if (groundArt == null) return;
            if (location.z == 0 && frame != null) imported = groundArt.For(frame.Group, frame.Image) ?? groundArt.For(output.sprite);
            else if (styleId == European && location.z == 1) imported = groundArt.For(tile.lastChevronFile, tile.lastChevronImage) ?? groundArt.For(output.sprite);
            if (imported != null)
            {
                output.sprite = imported; if (location.z == 0) tile.mirrorTileImage = imported;
                routedTiles++;
                if (recordRoute && frame != null && routedFrames.Count < 4096)
                    routedFrames[cell] = (metadataEpoch, frame.Group + "/" + frame.Image, imported.name);
                if (styleId == European && !tileReported) { tileReported = true; log.LogInfo("Landscape first stored European terrain sprite routed."); }
            }
            else if (styleId == European && location.z == 0 && frames.TryGetValue(tile, out var missing) && (missing.Group == 2 || missing.Group == 12 || missing.Group == 55 || missing.Group == 60))
                Warn(new InvalidOperationException("European ground frame unavailable; identity retained: " + missing.Group + "/" + missing.Image));
        }
        catch (Exception error) { Warn(error); }
    }
    internal void DrawObject(SpriteRenderer renderer, int file, int image, int colour, bool alternate, int chopFeet, int transparency, GameMap map, int drawId, int x, int y)
    {
        SpriteMapping.SetBodySprite(renderer, file, image, colour, alternate, chopFeet, transparency);
        Bind(renderer, file, image, map, drawId, x, y, NamedFamilies.IsVegetationFile(file) ? LandscapeWorldSprite.Vegetation
            : NamedFamilies.IsFeatureFile(file) ? LandscapeWorldSprite.Feature : -1);
    }
    /// <summary>Unit body sprites (addUpdateChimp): animals keep the landscape recorded at placement.</summary>
    internal void DrawUnit(SpriteRenderer renderer, int file, int image, int colour, bool alternate, int chopFeet, int transparency, GameMap map, int drawId, int x, int y)
    {
        SpriteMapping.SetBodySprite(renderer, file, image, colour, alternate, chopFeet, transparency);
        Bind(renderer, file, image, map, drawId, x, y, NamedFamilies.IsAnimalFile(file) ? LandscapeWorldSprite.Unit
            : NamedFamilies.IsFeatureFile(file) ? LandscapeWorldSprite.Feature : -1);
    }
    private void Bind(SpriteRenderer renderer, int file, int image, GameMap map, int drawId, int x, int y, int kind)
    {
        renderer.TryGetComponent<LandscapeWorldSprite>(out var binding);
        if (kind < 0) { if (binding != null) binding.Owner = null; return; }
        binding ??= renderer.gameObject.AddComponent<LandscapeWorldSprite>();
        binding.Kind = kind;
        bool newLifetime = !ReferenceEquals(binding.Owner, this) || binding.SceneEpoch != sceneEpoch || binding.DrawId != drawId || binding.File != file;
        binding.Owner = this; binding.Renderer = renderer; binding.Map = map;
        binding.X = x; binding.Y = y; binding.File = file; binding.Frame = image; binding.DrawId = drawId;
        binding.SceneEpoch = sceneEpoch;
        if (newLifetime || binding.MetadataEpoch != metadataEpoch || binding.IdentityEpoch != identityEpoch) CaptureObjectStyle(binding);
        binding.AppliedSprite = null;
    }
    internal void DetachObject(GameSprite value)
    {
        if (value?.sprRenderer == null) return;
        var binding = value.sprRenderer.GetComponent<LandscapeWorldSprite>(); if (binding != null) binding.Owner = null;
    }
    private void CaptureObjectStyle(LandscapeWorldSprite binding)
    {
        binding.MetadataEpoch = metadataEpoch; binding.IdentityEpoch = identityEpoch; binding.Landscape = Identity.NativeLandscape;
        if (binding.Kind == LandscapeWorldSprite.Unit)
        {
            // The draw list object id of a unit is its native unit id (checked by the self-test).
            if (missionActive && TryUnit(binding.DrawId, out var unit)) binding.Landscape = state.UnitLandscape(binding.DrawId, unit.r_GlobalId) ?? Identity.NativeLandscape;
            return;
        }
        var tile = binding.Map?.getMapTile(binding.X, binding.Y); if (tile == null) return;
        if (binding.Kind == LandscapeWorldSprite.Feature) { binding.Landscape = GroundAround(tile.gameMapX, tile.gameMapY); return; }
        binding.Landscape = state.ObjectAtCell(tile.gameMapX, tile.gameMapY)?.Landscape ?? Identity.NativeLandscape;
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
            if (binding.MetadataEpoch != metadataEpoch || binding.IdentityEpoch != identityEpoch) CaptureObjectStyle(binding);
            if (binding.Landscape != European)
            {
                if (binding.AppliedSprite != null && binding.Renderer.sprite == binding.AppliedSprite)
                { binding.Renderer.sprite = binding.PreviousSprite; binding.Renderer.sharedMaterial = binding.PreviousMaterial; binding.Renderer.color = binding.PreviousColor; }
                binding.AppliedSprite = null; return;
            }
            var renderer = binding.Renderer;
            if (renderer.sprite != binding.AppliedSprite || binding.AppliedSprite == null)
            { binding.PreviousSprite = renderer.sprite; binding.PreviousMaterial = renderer.sharedMaterial; binding.PreviousColor = renderer.color; }
            bool tree = binding.File == 70 || binding.File == 30 || binding.File == 31;
            // Trees use the frame-keyed world art; other families map the native sprite by name.
            Sprite? sprite = tree ? art.For(binding.File, EuropeanTools.ObjectFrame(binding.File, binding.Frame)) : art.For(binding.PreviousSprite);
            if (sprite == null)
            {
                if (tree) Warn(new InvalidOperationException("European object frame unavailable; identity retained: " + binding.File + "/" + binding.Frame));
                else unmappedObjects++;
                return;
            }
            renderer.sprite = sprite; renderer.sharedMaterial = art.Material;
            renderer.color = new Color(1, 1, 1, binding.PreviousColor.a); binding.AppliedSprite = sprite;
            routedObjects++;
            if (binding.Kind == LandscapeWorldSprite.Unit) routedUnits++;
            else if (binding.Kind == LandscapeWorldSprite.Feature) routedFeatures++;
            if (!spriteReported) { spriteReported = true; log.LogInfo("Landscape first stored European object sprite routed before camera draw."); }
        }
        catch (Exception error) { Warn(error); }
    }
    // ---- 0.3.8: animals ----------------------------------------------------------
    private volatile int identityEpoch;
    private int unitsAccepted, routedUnits, routedFeatures, routedStructures, unmappedStructures, unmappedObjects, featureCells, unitLines;
    internal int UnitsAccepted => unitsAccepted;
    internal int RoutedUnits => routedUnits;
    internal int RoutedFeatures => routedFeatures;
    internal int RoutedStructures => routedStructures;
    internal int UnmappedStructures => unmappedStructures;
    internal int UnmappedObjects => unmappedObjects;
    internal int FeatureCells => featureCells;
    internal bool NamedReady { get; private set; }
    internal string NamedSummary
    {
        get
        {
            var current = art; if (current == null) return "art not loaded";
            var text = new System.Text.StringBuilder("named_frames=" + current.NamedFrames);
            foreach (var pair in current.NamedStats) text.Append(' ').Append(pair.Key).Append('=').Append(pair.Value[0]).Append('/').Append(pair.Value[1]).Append('/').Append(pair.Value[2]);
            return text.ToString();
        }
    }
    internal string? UnitLandscapeAt(int id) => TryUnit(id, out var unit) ? state.UnitLandscape(id, unit.r_GlobalId) : null;
    internal string? BuildingLandscapeAt(int id) => TryBuilding(id, out var building) ? state.BuildingLandscape(id, building.r_GlobalId) : null;
    internal string? WallLandscapeAt(int x, int y) => state.WallAt(x, y);
    internal string? VegetationAt(int x, int y) => state.ObjectAtCell(x, y)?.Landscape;
    internal int StructureIdAt(int x, int y) => StructureId(x, y);
    internal int UnitRecords => state.UnitCount;
    internal int BuildingRecords => state.BuildingCount;
    internal int WallRecords => state.WallCount;
    /// <summary>Self-test: the drawn tile frame (group/image) and whether it is a structure frame, at a game cell.</summary>
    internal string TileFrameAt(int x, int y)
    {
        var tile = MapTile(x, y);
        if (tile == null) return "none";
        return (frames.TryGetValue(tile, out var frame) ? frame.Group + "/" + frame.Image : "none") + (tile.lastChevronFile > 0 ? " chevron " + tile.lastChevronFile + "/" + tile.lastChevronImage : "");
    }
    private static readonly HashSet<int> AnimalTypes = BuildAnimalTypes();
    private static HashSet<int> BuildAnimalTypes()
    {
        var result = new HashSet<int>();
        foreach (string name in new[] { "DEER", "LION", "RABBIT", "CAMEL", "CROW", "SEAGULL", "GOAT", "HYENA", "CROCODILE", "CONDOR" })
            if (Enum.TryParse<eChimps>("CHIMP_TYPE_" + name, out var value)) result.Add((int)value);
        return result;
    }
    private int animalLines;
    private void Animal(EventHookPhase phase, int mapper, long result, int x, int y)
    {
        try
        {
            if (animalLines < 20)
            { animalLines++; log.LogInfo("LF_PLACE animal-place phase=" + phase + " mapper=" + (Enums.eMappers)mapper + " at=" + x + "," + y + " result=" + result + " scope=" + (Current?.Landscape ?? "none")); }
            if (phase == EventHookPhase.Pre)
            {
                var scope = new Scope { Kind = AnimalScope, Command = ((Enums.eMappers)mapper).ToString() };
                if (editor) Decide(scope.Command, out scope.Landscape, out _);
                (scopes ??= new Stack<Scope>()).Push(scope);
            }
            else if (scopes != null && scopes.Count > 0 && scopes.Peek().Kind == AnimalScope) scopes.Pop();
        }
        catch (Exception error) { Warn(error); }
    }
    private void UnitCreated(UnitCreateEventArgs e)
    {
        try
        {
            // Native unit memory is read only while a map runs.
            if (e.Phase == EventHookPhase.Post && editor && unitLines < 20 && (Current?.Kind == AnimalScope || AnimalTypes.Contains((int)e.UnitType)))
            { unitLines++; log.LogInfo("LF_PLACE unit-create type=" + e.UnitType + " result=" + e.ReturnValue + " at=" + e.WorldTileX + "," + e.WorldTileY + " scope=" + (Current?.Command ?? "none")); }
            if (e.Phase != EventHookPhase.Post || !missionActive || e.ReturnValue <= 0 || e.ReturnValue > int.MaxValue || invalidMetadata != null) return;
            int id = (int)e.ReturnValue;
            if (!TryUnit(id, out var unit)) return;
            // Any new unit retires a record left by an earlier lifetime of this id.
            state.ForgetStaleUnit(id, unit.r_GlobalId);
            if (!AnimalTypes.Contains((int)e.UnitType)) return;
            Scope? scope = Current;
            string? landscape = scope != null && (scope.Kind == AnimalScope || EuropeanTools.IsAnimal(scope.Command)) ? scope.Landscape : null;
            bool born = false;
            // Animals born on the map take their parent's landscape: the nearest
            // recorded animal of the same kind within three tiles.
            if (landscape == null) { landscape = Offspring(unit); born = landscape != null; }
            if (landscape == null) return;
            state.AcceptUnit(id, unit.r_GlobalId, (ushort)unit.r_UnitChimp, landscape);
            Interlocked.Increment(ref identityEpoch);
            if (landscape == European) Interlocked.Increment(ref unitsAccepted);
            if (unitLines < 20)
            {
                unitLines++;
                log.LogInfo("LF_PLACE unit id=" + id + " global=" + unit.r_GlobalId + " type=" + unit.r_UnitChimp + " at=" + e.WorldTileX + "," + e.WorldTileY
                    + " landscape=" + landscape + (born ? " inherited=true" : "") + " command=" + (scope?.Command ?? "none"));
            }
        }
        catch (Exception error) { Warn(error); }
    }
    private string? Offspring(GameUnit unit)
    {
        if (state.UnitCount == 0) return null;
        foreach (var record in state.SnapshotUnits())
        {
            if (record.Kind != (ushort)unit.r_UnitChimp || !TryUnit(record.Id, out var parent) || parent.r_GlobalId != record.GlobalId) continue;
            if (Math.Abs(parent.r_CurrentTilePositionX - unit.r_CurrentTilePositionX) <= 3 && Math.Abs(parent.r_CurrentTilePositionY - unit.r_CurrentTilePositionY) <= 3)
                return record.Landscape;
        }
        return null;
    }
    private static bool TryUnit(int id, out GameUnit unit)
    {
        unit = default;
        var span = GameUnitManagerAPI.Instance.GetUnitsAsSpan();
        if (id < 1 || id > span.Length) return false;
        unit = span[id - 1]; // native ids are one-based (GameUnitManagerAPI.TryGetUnitById)
        return unit.r_GlobalId != 0 && unit.r_AliveState != AliveState.None && unit.r_AliveState != AliveState.MarkedForDeletion;
    }

    // ---- 0.3.8: buildings and walls -------------------------------------------------
    private bool wallsSeen;
    private int structureLines;
    private static bool TryBuilding(int id, out GameBuilding building)
    {
        building = default;
        var span = GameBuildingManagerAPI.Instance.GetBuildingsAsSpan();
        if (id < 1 || id > span.Length) return false;
        building = span[id - 1]; // one-based (GameBuildingManagerAPI.TryGetBuildingById)
        return building.r_GlobalId != 0 && building.r_AliveState != AliveState.None && building.r_AliveState != AliveState.MarkedForDeletion;
    }
    private static int StructureId(int x, int y)
    {
        if (x < 0 || y < 0 || x >= PlacementState.Extent || y >= PlacementState.Extent) return 0;
        var tiles = GameTileManagerAPI.Instance;
        int tileId = tiles.GetTileId(x, y);
        var layer = tiles.GetStructureLayer();
        return tileId >= 0 && tileId < layer.Length ? layer[tileId] : 0;
    }
    private static GameMapTile? MapTile(int x, int y)
    {
        var map = GameMap.instance; if (map == null) return null;
        map.mapGameTileToTilemapCoord(x, y, out int tx, out int ty);
        var tile = map.getMapTile(tx, ty);
        return tile != null && tile.gameMapX == x && tile.gameMapY == y ? tile : null;
    }
    /// <summary>A wall cell: no building, and tile_walls sides (chevron file 10) or a castle/wall frame.</summary>
    private bool IsWallCell(GameMapTile tile, int x, int y) =>
        (tile.lastChevronFile == 10 || (frames.TryGetValue(tile, out var frame) && NamedFamilies.IsStructureGroup(frame.Group))) && StructureId(x, y) == 0;
    private bool IsWallCell(int x, int y) { var tile = MapTile(x, y); return tile != null && IsWallCell(tile, x, y); }
    // Runtime only: a European building with any piece SH1 lacks draws wholly Crusader.
    private readonly Dictionary<int, (uint Global, bool Complete)> buildingArt = new();
    private int incompleteLines;
    /// <summary>Landscape a building's cells draw with (Unity thread), or null when no live building.</summary>
    private string? BuildingStyle(int id)
    {
        if (!TryBuilding(id, out var building)) return null;
        string style = StructureLandscape(building.r_TilePositionXBegin, building.r_TilePositionYBegin, id, building);
        if (style != European) return style;
        if (buildingArt.TryGetValue(id, out var known) && known.Global == building.r_GlobalId) return known.Complete ? style : Identity.NativeLandscape;
        int size = (int)building.r_OccupyTileGridSize; if (size < 1 || size > 32) size = 1;
        string? missing = null;
        for (int dx = 0; dx < size && missing == null; dx++)
            for (int dy = 0; dy < size && missing == null; dy++)
            {
                int x = building.r_TilePositionXBegin + dx, y = building.r_TilePositionYBegin + dy;
                var tile = MapTile(x, y); if (tile == null) continue;
                if (frames.TryGetValue(tile, out var frame) && art!.For(frame.Group, frame.Image) == null && art.For(NativeTileSprite(frame.Group, frame.Image)) == null
                    && NamedFamilies.IsStructureGroup(frame.Group)) missing = frame.Group + "/" + frame.Image;
                else if (tile.lastChevronFile == 10 && art!.For(spriteLoader.instance.GetGMSprite((Enums.GM)10, tile.lastChevronImage)) == null) missing = "10/" + tile.lastChevronImage + " (chevron)";
            }
        buildingArt[id] = (building.r_GlobalId, missing == null);
        if (missing != null && incompleteLines < 20)
        { incompleteLines++; log.LogInfo("LF_PLACE building id=" + id + " type=" + building.r_BuildingType + " is European but SH1 lacks frame " + missing + "; drawn Crusader"); }
        return missing == null ? style : Identity.NativeLandscape;
    }
    /// <summary>The native tile sprite setGenericBuildingTileGraphic shows for a structure frame.</summary>
    private static Sprite? NativeTileSprite(int group, int image)
    {
        if (group == 6) { if (image >= 3 && image <= 4) image = 1; if (image >= 7 && image <= 8) image = 5; }
        return group is 6 or 7 or 10 or 12 or 52 or 56 ? spriteLoader.instance.GetGMSprite((Enums.GM)group, image) : null;
    }
    internal bool BuildingDrawsEuropean(int id) => TryBuilding(id, out var b) && buildingArt.TryGetValue(id, out var known) && known.Global == b.r_GlobalId && known.Complete
        && state.BuildingLandscape(id, b.r_GlobalId) == European;
    /// <summary>Landscape of the building or wall drawn at a cell (Unity thread).</summary>
    private string StructureLandscape(int x, int y)
    {
        int id = StructureId(x, y);
        if (id > 0 && TryBuilding(id, out var building)) return StructureLandscape(x, y, id, building);
        return WallLandscape(x, y);
    }
    private string StructureLandscape(int x, int y, int id, GameBuilding building)
    {
        {
            string? known = state.BuildingLandscape(id, building.r_GlobalId);
            if (known != null) return known;
            int size = (int)building.r_OccupyTileGridSize; if (size < 1 || size > 32) size = 1;
            string decided = EuropeanTools.RingMajority(state.Ground, building.r_TilePositionXBegin, building.r_TilePositionYBegin, size, size, Identity.NativeLandscape);
            state.AcceptBuilding(id, building.r_GlobalId, (ushort)building.r_BuildingType, decided);
            if (structureLines < 30)
            {
                structureLines++;
                log.LogInfo("LF_PLACE building id=" + id + " type=" + building.r_BuildingType + " begin=" + building.r_TilePositionXBegin + "," + building.r_TilePositionYBegin
                    + " size=" + size + " cell=" + x + "," + y + " landscape=" + decided);
            }
            return decided;
        }
    }
    private string WallLandscape(int x, int y)
    {
        string? wall = state.WallAt(x, y);
        if (wall != null) return wall;
        // A newly seen wall: take the whole connected group of undecided wall cells
        // at once, so a long new segment decides together (EuropeanTools.WallGroup).
        var group = new List<(int X, int Y)>(); var seen = new HashSet<int>(); var queue = new Queue<(int X, int Y)>();
        queue.Enqueue((x, y)); seen.Add(x | (y << 16));
        while (queue.Count > 0 && group.Count < 4096)
        {
            var cell = queue.Dequeue(); group.Add(cell);
            for (int dx = -1; dx <= 1; dx++)
                for (int dy = -1; dy <= 1; dy++)
                {
                    int nx = cell.X + dx, ny = cell.Y + dy;
                    if ((dx == 0 && dy == 0) || nx < 0 || ny < 0 || nx >= PlacementState.Extent || ny >= PlacementState.Extent || !seen.Add(nx | (ny << 16))) continue;
                    if (state.WallAt(nx, ny) == null && IsWallCell(nx, ny)) queue.Enqueue((nx, ny));
                }
        }
        string style = EuropeanTools.WallGroup(group, state.WallAt, state.Ground, Identity.NativeLandscape);
        foreach (var cell in group) state.AcceptWall(cell.X, cell.Y, style);
        wallsSeen = true;
        if (structureLines < 30)
        { structureLines++; log.LogInfo("LF_PLACE wall cells=" + group.Count + " first=" + x + "," + y + " landscape=" + style); }
        return style;
    }
    /// <summary>Ground rule for one-tile features: the 3x3 block around the cell votes, majority wins.</summary>
    private string GroundAround(int x, int y)
    {
        int european = 0, total = 0;
        for (int dx = -1; dx <= 1; dx++)
            for (int dy = -1; dy <= 1; dy++)
            {
                int nx = x + dx, ny = y + dy;
                if (nx < 0 || ny < 0 || nx >= PlacementState.Extent || ny >= PlacementState.Extent) continue;
                total++; if (state.Ground(nx, ny) == European) european++;
            }
        return european * 2 > total ? European : Identity.NativeLandscape;
    }

    // ---- 0.3.8: feature tools (rocks, boulders, iron, marsh, oil) ------------------
    private sealed class FeatureWatch { internal int X0, Y0, X1, Y1, Ticks; internal PlacementState? Scene; internal bool AnyFrame; internal string Landscape = ""; internal long Until; internal int[] Values = null!; }
    // Engine thread finds changed cells; Unity thread tags only those that now draw a rock or
    // stone frame (groups 12, 56), so a rock never brings a patch of ground with it. Marsh
    // and oil are ground, so their changed cells are tagged whatever they draw.
    private readonly System.Collections.Concurrent.ConcurrentDictionary<int, FeatureWatch> featureCandidates = new();
    private readonly System.Collections.Concurrent.ConcurrentDictionary<int, FeatureWatch> changedCells = new();
    private void ResetFeatureState(PlacementState replacement, byte[]? invalid)
    {
        lock (featureGate)
        {
            state = replacement;
            invalidMetadata = invalid;
            featureCandidates.Clear();
            changedCells.Clear();
            lastAction = null;
        }
    }
    private readonly List<FeatureWatch> watches = new(); // engine thread only
    private bool watchBig, watchGround;
    private delegate void PreDllOrig(EditorDirector self, ref int x, ref int y);
    private delegate void PreDllHook(PreDllOrig orig, EditorDirector self, ref int x, ref int y);
    private Hook? engineTick;
    private void EngineTick(PreDllOrig orig, EditorDirector self, ref int x, ref int y)
    {
        if (watches.Count > 0) { try { DiffWatches(); Flush(); } catch (Exception error) { Warn(error); } }
        orig(self, ref x, ref y);
    }
    private void StartWatch(int x, int y, int size, string landscape)
    {
        if (watches.Count >= 64) return;
        // Only the brush area (size n paints a (2n-1)-wide square; big rocks span up to
        // three tiles around the click). Edge blending outside it keeps its own landscape.
        int radius = Math.Max(0, size - 1) + (watchBig ? 2 : 1);
        var watch = new FeatureWatch { X0 = Math.Max(0, x - radius), Y0 = Math.Max(0, y - radius),
            X1 = Math.Min(PlacementState.Extent - 1, x + radius), Y1 = Math.Min(PlacementState.Extent - 1, y + radius), Ticks = 4, Scene = state, Landscape = landscape, AnyFrame = !watchBig && watchGround };
        watch.Values = new int[(watch.X1 - watch.X0 + 1) * (watch.Y1 - watch.Y0 + 1) * 4];
        // Arm every brush cell: big rocks are rock objects whose tile layers need not change,
        // so a cell is also tagged when its drawn frame changes to a rock frame (RememberFrame).
        watch.Until = Stopwatch.GetTimestamp() + Stopwatch.Frequency * 5;
        lock (featureGate)
        {
            if (!ReferenceEquals(watch.Scene, state)) return;
            if (changedCells.Count > 4096) changedCells.Clear();
            if (featureCandidates.Count > 16384) featureCandidates.Clear();
            for (int cy = watch.Y0; cy <= watch.Y1; cy++)
                for (int cx = watch.X0; cx <= watch.X1; cx++)
                {
                    int cell = cx | (cy << 16);
                    featureCandidates[cell] = watch;
                    changedCells.TryRemove(cell, out _);
                }
        }
        Sample(watch, compare: false);
        watches.Add(watch);
    }
    private void DiffWatches()
    {
        for (int i = watches.Count - 1; i >= 0; i--)
        {
            var watch = watches[i];
            if (!ReferenceEquals(watch.Scene, state)) { watches.RemoveAt(i); continue; }
            Sample(watch, compare: true);
            if (--watch.Ticks <= 0) watches.RemoveAt(i);
        }
    }
    /// <summary>Graphic, logic, macro and height layers of the watched cells; a changed cell takes the tool's landscape.</summary>
    private void Sample(FeatureWatch watch, bool compare)
    {
        var tiles = GameTileManagerAPI.Instance;
        var gfx = tiles.GetGfxLayer(); var logic = tiles.GetLogicLayer(); var macro = tiles.GetMacroLayer(); var height = tiles.GetHeightLayer();
        int index = 0;
        for (int y = watch.Y0; y <= watch.Y1; y++)
            for (int x = watch.X0; x <= watch.X1; x++, index += 4)
            {
                int id = tiles.GetTileId(x, y);
                bool valid = id >= 0 && id < gfx.Length && id < logic.Length && id < macro.Length && id < height.Length;
                int a = valid ? gfx[id] : 0, b = valid ? logic[id] : 0, c = valid ? macro[id] : 0, d = valid ? height[id] : 0;
                if (compare && valid && (watch.Values[index] != a || watch.Values[index + 1] != b || watch.Values[index + 2] != c || watch.Values[index + 3] != d))
                {
                    lock (featureGate)
                    {
                        int cell = x | (y << 16);
                        if (ReferenceEquals(watch.Scene, state) && featureCandidates.TryGetValue(cell, out var candidate) &&
                            ReferenceEquals(watch, candidate) && state.Ground(x, y) != watch.Landscape)
                        {
                            changedCells[cell] = watch;
                            dirty.Add(cell);
                        }
                    }
                }
                watch.Values[index] = a; watch.Values[index + 1] = b; watch.Values[index + 2] = c; watch.Values[index + 3] = d;
            }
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
        // Units and buildings: same native id and type after load keeps the record.
        foreach (var value in state.SnapshotUnits())
            if (TryUnit(value.Id, out var unit) && (ushort)unit.r_UnitChimp == value.Kind && unit.r_GlobalId != value.GlobalId)
                state.RebindUnit(value.Id, value.GlobalId, unit.r_GlobalId);
        foreach (var value in state.SnapshotBuildings())
            if (TryBuilding(value.Id, out var building) && (ushort)building.r_BuildingType == value.Kind && building.r_GlobalId != value.GlobalId)
                state.RebindBuilding(value.Id, value.GlobalId, building.r_GlobalId);
        Interlocked.Increment(ref identityEpoch);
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
