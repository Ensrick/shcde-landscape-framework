using System;
using System.Collections;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using BepInEx.Logging;
using MonoMod.RuntimeDetour;
using R3;
using SHCDESE.API;
using SHCDESE.EventAPI;
using UnityEngine;

namespace LandscapeFramework.Game;

/// <summary>
/// Explicit in-game self-test, inert unless the game starts with
/// "-batchmode --landscape-verify-editor &lt;absolute empty folder&gt;" (tools/verify_editor_ingame.ps1).
/// It opens a disposable editor map, selects landscapes through the
/// real dropdown handler and tools through the real tool buttons, and issues clicks
/// on the engine thread at the point the game issues them
/// (EditorDirector.preDLLCallActions). With the original Moorland fixture registered,
/// it also saves only to the runner's own lf-out folder and strictly reloads that map.
/// LF_VERIFY_COLD_OPEN_SPEC optionally authenticates a previous runner-owned map for
/// fresh-process replay. Checks and screenshots go to the new folder; user maps are never used.
/// </summary>
internal sealed class EditorSelfTest
{
    private const string Flag = "--landscape-verify-editor";
    private const string SecondPackFlag = "--landscape-verify-second-pack";
    private const string RegisteredLandscape = "landscape-example:moorland";
    private const string RegisteredArtPrefix = "LandscapeFramework/landscape-example:moorland/grass";
    private const string ColdOpenEnvironment = "LF_VERIFY_COLD_OPEN_SPEC";
    private const string ActiveToolEnvironment = "LF_VERIFY_ACTIVE_TOOL_SWITCH";
    // Under the Byzantine self-test runner (tools/selftest/run_headless.ps1) the runner's driver
    // writes END and quits the game; a self-quit before END is a runner failure.
    private static readonly bool RunnerOwnsExit = Array.IndexOf(Environment.GetCommandLineArgs(), "-byz-selftest") >= 0;
    private delegate void PreDllOrig(EditorDirector self, ref int x, ref int y);
    private delegate void PreDllHook(PreDllOrig orig, EditorDirector self, ref int x, ref int y);
    private readonly WorldPlacement world;
    private readonly EditorUi ui;
    private readonly ManualLogSource log;
    private readonly string output;
    private readonly Stopwatch clock = Stopwatch.StartNew();
    private readonly StringBuilder report = new();
    private readonly ConcurrentQueue<Action> engineQueue = new();
    private readonly List<(string Name, int X, int Y, string Expected)> groundChecks = new();
    private readonly List<string> shots = new();
    private Hook? preDll;
    private SelfTestDriver? driver;
    private int failures, passes, stage;
    private long waitUntil, stageDeadline;
    private volatile int engineDone, engineQueued;
    private int buildings, centreX, centreY;
    private bool finished;
    private IDisposable? spawnSubscription;
    private readonly bool verifyRegisteredPacks;
    private int registeredAX, registeredAY, registeredBX, registeredBY;
    private readonly byte[] registeredSoil = new byte[2];
    private readonly string[] registeredArtBefore = new string[2], registeredArtAfter = new string[2];
    private string registeredPhase = "not-requested", registeredMapPath = "", registeredMapHash = "";
    private bool registeredMapSaved, registeredNativeSentinel, registeredMapReloaded;
    private ColdOpen? coldOpen;
    private bool coldArtUnprepared, coldNativeFallback, coldMapUnchanged, coldHeaderPrepared;
    private string coldNativeSprite = "";
    private bool verifyActiveToolSwitch, activeToolSwitchComplete;
    private int activeToolAction, activeToolSubAction, activeToolX, activeToolY, activeToolBoundaryFailures;
    private int activeToolClicksBefore, activeToolBrushesBefore, activeToolAcceptedBefore;
    private string activeToolBoundaryDetail = "";
    private readonly string[] activeToolIdentities = new string[3], activeToolFrames = new string[3];

    private EditorSelfTest(WorldPlacement world, EditorUi ui, ManualLogSource log, string output, bool verifyRegisteredPacks)
    { this.world = world; this.ui = ui; this.log = log; this.output = output; this.verifyRegisteredPacks = verifyRegisteredPacks; }

    internal static void StartIfRequested(WorldPlacement world, EditorUi ui, ManualLogSource log)
    {
        string[] args = Environment.GetCommandLineArgs();
        int index = Array.IndexOf(args, Flag);
        if (index < 0) return;
        if (!Application.isBatchMode || index + 1 >= args.Length || !Path.IsPathRooted(args[index + 1]))
        { Refuse(log, Flag + " requires -batchmode and an absolute output folder"); return; }
        string output = Path.GetFullPath(args[index + 1]);
        Directory.CreateDirectory(output);
        if (Directory.EnumerateFileSystemEntries(output).Any()) { Refuse(log, "output folder must be empty"); return; }
        int secondPack = Array.IndexOf(args, SecondPackFlag);
        bool registered = ui.HasRegisteredPack(RegisteredLandscape);
        string? coldSpec = Environment.GetEnvironmentVariable(ColdOpenEnvironment);
        string? activeToolFlag = Environment.GetEnvironmentVariable(ActiveToolEnvironment);
        if (!string.IsNullOrEmpty(activeToolFlag) && activeToolFlag != "1")
        { Refuse(log, ActiveToolEnvironment + " must be exactly 1 when set"); return; }
        bool activeToolSwitch = activeToolFlag == "1";
        if (activeToolSwitch && (!string.IsNullOrEmpty(coldSpec) || secondPack >= 0))
        { Refuse(log, "active-tool switching uses only a fresh map and startup-installed packs"); return; }
        if (secondPack >= 0 || registered || !string.IsNullOrEmpty(coldSpec))
        {
            // Persistence is only allowed inside the maintained runner's disposable output.
            // The old standalone, never-save L1 mode remains available without this fixture.
            int runner = Array.IndexOf(args, "-byz-selftest");
            if (!RunnerOwnsExit || runner < 0 || runner + 1 >= args.Length || !Path.IsPathRooted(args[runner + 1]) ||
                !SamePath(output, Path.Combine(Path.GetFullPath(args[runner + 1]), "lf-out")))
            { Refuse(log, "registered-pack persistence requires the runner's own <run>/lf-out folder"); return; }
        }
        if (secondPack >= 0)
        {
            if (secondPack + 1 >= args.Length || !Path.IsPathRooted(args[secondPack + 1]))
            { Refuse(log, SecondPackFlag + " requires an absolute existing pack folder"); return; }
            // This is synchronous startup registration, before the first HUD. The normal
            // L1 runner needs no new argument when the fixture was pre-staged under Packs.
            if (!LandscapeFrameworkApi.TryRegisterEditorPack(FrameworkPlugin.Guid, Path.GetFullPath(args[secondPack + 1]), out string reason))
            { Refuse(log, "second pack registration failed: " + reason); return; }
            registered = ui.HasRegisteredPack(RegisteredLandscape);
            if (!registered) { Refuse(log, "second pack must register " + RegisteredLandscape); return; }
        }
        ColdOpen? cold = null;
        if (!string.IsNullOrEmpty(coldSpec))
        {
            if (secondPack >= 0) { Refuse(log, "cold-open must use startup-installed packs, not the second-pack registration flag"); return; }
            try
            {
                int runner = Array.IndexOf(args, "-byz-selftest");
                cold = ColdOpen.Read(coldSpec!, Path.GetFullPath(args[runner + 1]));
                if (registered != cold.MoorlandPresent) throw new InvalidOperationException("installed Moorland availability does not match cold-open spec");
            }
            catch (Exception error) { cold?.Dispose(); Refuse(log, "cold-open spec refused: " + error.Message); return; }
        }
        EditorSelfTest? test = null;
        try
        {
            // The test owns the retained input before any fallible startup work.
            // Before construction succeeds the local catch still owns the lease.
            test = new EditorSelfTest(world, ui, log, output, registered || cold != null)
                { coldOpen = cold, verifyActiveToolSwitch = activeToolSwitch };
            world.RecordTerrainDiagnostics = true;
            log.LogInfo("LF_TEST stage=scheduled output=" + output + " exit=" + (RunnerOwnsExit ? "runner" : "self"));
            var context = System.Threading.SynchronizationContext.Current ?? throw new InvalidOperationException("Unity synchronization context unavailable.");
            var scheduled = test;
            // The game's startup sweep destroys new scene objects; start after it.
            context.Post(_ => {
                try { context.Post(__ => scheduled.Begin(), null); }
                catch (Exception error) { scheduled.Abort("deferred scheduling failed: " + error); }
            }, null);
        }
        catch (Exception error)
        {
            if (test != null) test.Abort("self-test scheduling failed: " + error);
            else { cold?.Dispose(); Refuse(log, "self-test construction failed: " + error.Message); }
        }
    }

    private void Begin()
    {
        try
        {
            global::CrusaderDE.IntroSequence.forceSkipIntro = true;
            preDll = new Hook(typeof(EditorDirector).GetMethod(nameof(EditorDirector.preDLLCallActions))!, new PreDllHook(PreDll));
            spawnSubscription = BuildingR3EventHooks.OnBuildingSpawn.Observable.Subscribe(e => { if (e.Phase == EventHookPhase.Post && e.ReturnValue > 0) System.Threading.Interlocked.Increment(ref buildings); });
            var owner = new GameObject("LandscapeFramework.SelfTest");
            UnityEngine.Object.DontDestroyOnLoad(owner);
            driver = owner.AddComponent<SelfTestDriver>();
            driver.Tick = Tick;
            Note("START Landscape Framework editor self-test " + FrameworkPlugin.Version + " (assembly " + typeof(EditorSelfTest).Assembly.GetName().Version + ")");
            Next(0, 400);
        }
        catch (Exception error) { Abort("could not start: " + error); }
    }

    // Engine thread, inside EngineInterface.run under the engine lock, at the
    // point where the editor issues its own PlaceMapperItem calls.
    private void PreDll(PreDllOrig orig, EditorDirector self, ref int x, ref int y)
    {
        if (engineQueue.TryDequeue(out var action))
        {
            try { action(); } catch (Exception error) { log.LogError("LF_TEST engine action failed: " + error); }
            System.Threading.Interlocked.Increment(ref engineDone);
        }
        orig(self, ref x, ref y);
    }

    private void Click(string tool, int x, int y, int size, bool guardActiveTool = false)
    {
        // Same arguments as EditorDirector.preDLLCallActions case 1 (press) and
        // case 3 (release) for CurrentAction 3, the action every MAPPER tool sets.
        engineQueue.Enqueue(() => {
            if (guardActiveTool && !ActiveToolAtEngineCall()) return;
            EngineInterface.PlaceMapperItem(MainControls.instance.CurrentSubAction, x, y, size, EditorDirector.instance.ActivePlayerID,
                !global::CrusaderDE.MainViewModel.Instance.IsMapEditorMode, constructingOnly: false, 1);
        });
        // A held button (state 2, EditorDirector.performEditorConstantAction) is what
        // places animals; a real click on an animal tool lasts at least one held tick.
        bool hold = Core.EuropeanTools.IsAnimal(tool);
        if (hold) engineQueue.Enqueue(() => {
            if (guardActiveTool && !ActiveToolAtEngineCall()) return;
            EngineInterface.PlaceMapperItem(MainControls.instance.CurrentSubAction, x, y, size, EditorDirector.instance.ActivePlayerID,
                !global::CrusaderDE.MainViewModel.Instance.IsMapEditorMode, constructingOnly: false, 2);
        });
        engineQueue.Enqueue(() => {
            if (guardActiveTool && !ActiveToolAtEngineCall()) return;
            EngineInterface.PlaceMapperItem(MainControls.instance.CurrentSubAction, x, y, size, EditorDirector.instance.ActivePlayerID,
                !global::CrusaderDE.MainViewModel.Instance.IsMapEditorMode, constructingOnly: false, 3);
        });
        engineQueued += hold ? 3 : 2;
        Note("click tool=" + tool + " at=" + x + "," + y + " size=" + size);
    }

    private bool SelectTool(string command)
    {
        var vm = global::CrusaderDE.MainViewModel.Instance;
        vm.ButtonMECommand.Execute(command);
        bool ok = MainControls.instance.CurrentAction == 3 && ((Enums.eMappers)MainControls.instance.CurrentSubAction).ToString() == command;
        if (!ok) Fail("tool button " + command + " did not select the tool (action " + MainControls.instance.CurrentAction + ", sub " + MainControls.instance.CurrentSubAction + ")");
        return ok;
    }

    private void Paint(string command, int dx, int dy, int size, string expected)
    {
        if (!SelectTool(command)) return;
        int x = centreX + dx, y = centreY + dy;
        Click(command, x, y, size);
        if (expected.Length > 0) groundChecks.Add((command, x, y, expected));
    }
    private void PaintAt(string command, int x, int y, int size)
    {
        if (SelectTool(command)) Click(command, x, y, size);
    }

    // 0.3.12 co-install checks: mirror spots, moat spot and engine-thread cell reads.
    private readonly List<(string Command, int X, int Y, int MX, int MY)> mirrorSpots = new();
    private int moatX, moatY;
    private long wallWaitStart;
    private readonly int[] soil = new int[3], moatTask = new int[3];
    private readonly bool[] moatFlag = new bool[3];
    private object? mirrorTool;
    private System.Reflection.FieldInfo? tileTypeMirror, verticalMirror;
    private bool oldTileTypeMirror, oldVerticalMirror;
    private string mirrorDetail = "";

    /// <summary>
    /// Switches the Script Extender's editor mirror tool (DebugMenuManager._mirrorTool, the
    /// object its Mirror window edits) to vertical tile-type mirroring and back. The members are
    /// resolved by name and type-checked; a changed contract fails the check instead of guessing.
    /// </summary>
    private bool SetMirror(bool on)
    {
        try
        {
            if (mirrorTool == null)
            {
                var managerType = typeof(GameTileManagerAPI).Assembly.GetType("SHCDESE.DebugMenu.DebugMenuManager");
                object? manager = managerType?.GetProperty("Instance", System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.Static)?.GetValue(null);
                var field = managerType?.GetField("_mirrorTool", System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic);
                object? tool = manager == null ? null : field?.GetValue(manager);
                tileTypeMirror = tool?.GetType().GetField("TileTypeMirrorEnabled");
                verticalMirror = tool?.GetType().GetField("VerticalMirrorEnabled");
                if (tool == null || tool.GetType().FullName != "SHCDESE.ImMenu.MapEditor.MirrorTool" || tileTypeMirror?.FieldType != typeof(bool) || verticalMirror?.FieldType != typeof(bool))
                { mirrorDetail = "mirror tool contract not found (manager " + (manager != null) + ", tool " + (tool?.GetType().FullName ?? "none") + ")"; return false; }
                mirrorTool = tool;
                oldTileTypeMirror = (bool)tileTypeMirror.GetValue(tool); oldVerticalMirror = (bool)verticalMirror.GetValue(tool);
            }
            tileTypeMirror!.SetValue(mirrorTool, on ? true : oldTileTypeMirror);
            verticalMirror!.SetValue(mirrorTool, on ? true : oldVerticalMirror);
            mirrorDetail = "tile type " + tileTypeMirror.GetValue(mirrorTool) + ", vertical " + verticalMirror.GetValue(mirrorTool);
            return (bool)tileTypeMirror.GetValue(mirrorTool) == (on || oldTileTypeMirror) && (bool)verticalMirror.GetValue(mirrorTool) == (on || oldVerticalMirror);
        }
        catch (Exception error) { mirrorDetail = error.GetType().Name + ": " + error.Message; return false; }
    }

    // Editor moat and clear-moat: action 5, sent the way EditorDirector.preDLLCallActions sends the
    // moat sub-actions (brush size 0, constructingOnly) for a press, a held tick and the release.
    // placeBuilding stores the engine's answer to StartMapperItem as the sub-action: MAPPER_MOAT
    // (106) selects MAPPER_DUGMOAT (45) and MAPPER_ANTIMOAT (107) selects MAPPER_UNDUGMOAT (44).
    private void Moat(Enums.eMappers mapper, int x, int y)
    {
        EditorDirector.instance.placeBuilding(mapper);
        var expected = mapper == Enums.eMappers.MAPPER_MOAT ? Enums.eMappers.MAPPER_DUGMOAT : Enums.eMappers.MAPPER_UNDUGMOAT;
        if (MainControls.instance.CurrentAction != 5 || MainControls.instance.CurrentSubAction != (int)expected)
        { Fail(mapper + " did not select the moat tool (action " + MainControls.instance.CurrentAction + ", sub " + MainControls.instance.CurrentSubAction + ", expected " + (int)expected + ")"); return; }
        foreach (int state in new[] { 1, 2, 3 })
            engineQueue.Enqueue(() => EngineInterface.PlaceMapperItem(MainControls.instance.CurrentSubAction, x, y, 0, EditorDirector.instance.ActivePlayerID,
                !global::CrusaderDE.MainViewModel.Instance.IsMapEditorMode, constructingOnly: true, state));
        engineQueued += 3;
        Note("place " + mapper + " at " + x + "," + y);
    }

    // Soil byte (Logic2 layer) and moat task index of one cell, read on the engine thread.
    private void ReadCell(int x, int y, int slot)
    {
        engineQueue.Enqueue(() =>
        {
            var tiles = GameTileManagerAPI.Instance;
            soil[slot] = tiles.GetLogic2Layer()[tiles.GetTileId(x, y)];
            moatTask[slot] = tiles.GetMoatWorkTaskIndexAtTile(x, y);
            moatFlag[slot] = tiles.HasTilePropertyFlag(tiles.GetTileId(x, y), global::SHCDESE.Interop.Enums.TilePropertyFlag.IsMoat);
        });
        engineQueued++;
    }

    private bool Tick()
    {
        if (finished) return false;
        try
        {
            long now = clock.ElapsedMilliseconds;
            if (now > 900_000) throw new TimeoutException("whole run over 900 s");
            if (now > stageDeadline) throw new TimeoutException("stage " + stage + " timed out");
            if (now < waitUntil) return true;
            if (engineDone < engineQueued) return true; // engine still consuming scripted clicks
            var vm = global::CrusaderDE.MainViewModel.Instance;
            switch (stage)
            {
                case 0:
                    if (vm == null || !global::CrusaderDE.MainViewModel.viewModelLoaded || vm.HUDmain == null || vm.IngameUI == null
                        || Director.instance == null || EditorDirector.instance == null || GameMap.instance == null) return true;
                    // Windowless starts finish sprite loading later than a normal start.
                    if (spriteLoader.instance == null || !spriteLoader.instance.spritesLoaded) return true;
                    if (Director.instance.SimRunning) throw new InvalidOperationException("a map is already running");
                    if (vm.Intro_Sequence != null) vm.Intro_Sequence.ForceStopVideo();
                    if (coldOpen != null)
                    {
                        registeredAX = 399; registeredAY = 437; registeredBX = 411; registeredBY = 437;
                        coldArtUnprepared = !world.ArtReady && world.TerrainRecords == 0 &&
                            string.IsNullOrEmpty(world.TerrainArtAt(registeredAX, registeredAY)) &&
                            string.IsNullOrEmpty(world.TerrainArtAt(registeredBX, registeredBY));
                        Check("cold-open starts without prior world identities or prepared European art", coldArtUnprepared, "");
                        if (!coldArtUnprepared) { Finish(); return false; }
                        registeredMapPath = coldOpen.MapPath; registeredMapHash = coldOpen.MapHash;
                        Note("main menu reached; cold-opening authenticated prior disposable map " + registeredMapPath);
                        // Exact stock FRONT_EditorSetup Load callback order. Fresh
                        // GameData has no mission text until this parsed header is applied.
                        var header = MapFileManager.Instance.GetFileInfoFromFileName(
                            registeredMapPath.ToLowerInvariant().Replace('/', '\\'), registeredMapPath, 0, false);
                        if (header == null || !header.isMapEditable() || !SamePath(header.filePath, registeredMapPath) || header.utf8MissionText == null)
                            throw new InvalidOperationException("stock header reader refused the pinned editable cold-open map or its mission text");
                        GameData.Instance.SetMissionTextFromHeader(header);
                        coldHeaderPrepared = true;
                        vm.InitNewScene(Enums.SceneIDS.MapEditor);
                        if (!EditorDirector.instance.loadMapIntoEditor(header.filePath, header.standAlone_filename))
                            throw new InvalidOperationException("loadMapIntoEditor refused the cold-open map");
                        registeredPhase = "cold-load-requested";
                        Next(100, 180, 1000); return true;
                    }
                    Note("main menu reached; creating a disposable editor map" +
                        (verifyRegisteredPacks ? " (registered-pack save stays inside the runner output)" : " (never saved)"));
                    vm.InitNewScene(Enums.SceneIDS.MapEditor);
                    EditorDirector.instance.createNewMap(160, Enums.GameModes.BUILD, false, false);
                    Next(1, 180, 2000); return true;
                case 1:
                    if (!vm.IsMapEditorMode || !Director.instance.SimRunning || !ui.Editor) return true;
                    Check("editor map open and the landscape dropdown active", true, "");
                    Next(2, 180); return true;
                case 2:
                    if (!world.Ready) throw new InvalidOperationException("placement hooks not ready");
                    if (!world.Prepare()) return true; // European art still loading (started at editor entry)
                    Check("European art loaded at editor entry", world.ArtReady, "frames=" + world.PreparedFrames);
                    centreX = GameMap.instance.ScreenCentreTileX; centreY = GameMap.instance.ScreenCentreTileY;
                    if (centreX <= 20 || centreY <= 20) { centreX = 80; centreY = 80; }
                    Note("screen centre tile " + centreX + "," + centreY);
                    if (vm.MEMode != 0) vm.MEMode = 0;
                    vm.HUDmain.SetupNewMEScreen(3);
                    // The first camera capture of a run returns a stale front-end frame.
                    Shot("00-warmup");
                    Next(verifyActiveToolSwitch ? 200 : 3, 60, 3000); return true;
                // Screens: switch in one tick, capture in a later one (a capture
                // runs at the end of the frame it was requested in).
                case 3: Shot("01-crusader-texture-menu"); Next(4, 60, 400); return true;
                case 4: vm.HUDmain.SetupNewMEScreen(5); Next(5, 60, 1000); return true;
                case 5: Shot("02-crusader-vegetation-menu"); Next(6, 60, 400); return true;
                case 6:
                    Check("dropdown selects European through its handler", ui.SelectForTest(WorldPlacement.European) && ui.SelectedId == WorldPlacement.European, ui.SelectedId);
                    vm.HUDmain.SetupNewMEScreen(3); Next(7, 60, 1500); return true;
                case 7:
                {
                    var skin = ui.DescribeSkin();
                    int shown = skin.Count(line => line.EndsWith("sh1_icon=True", StringComparison.Ordinal));
                    Check("European editor buttons show SH1 icons", skin.Count > 0 && shown == skin.Count, shown + "/" + skin.Count + " (skinned " + ui.SkinnedSlots + ", missing " + ui.SkinMissing + ")");
                    foreach (string line in skin) Note("  skin " + line);
                    Shot("03-european-texture-menu"); Next(8, 60, 400); return true;
                }
                case 8: vm.HUDmain.SetupNewMEScreen(5); Next(9, 60, 1000); return true;
                case 9: Shot("04-european-vegetation-menu"); Next(10, 60, 400); return true;
                case 10: vm.HUDmain.SetupNewMEScreen(1); Next(11, 60, 1000); return true;
                case 11: Shot("05-european-terrain-menu"); Next(12, 60, 400); return true;
                case 12: vm.HUDmain.SetupNewMEScreen(4); Next(13, 60, 1000); return true;
                case 13: Shot("06-european-water-menu"); Next(14, 60, 400); return true;
                case 14: vm.HUDmain.SetupNewMEScreen(6); Next(15, 60, 1000); return true;
                case 15: Shot("07-european-rocks-menu"); Next(16, 60, 400); return true;
                case 16: vm.HUDmain.SetupNewMEScreen(2); Next(17, 60, 1000); return true;
                case 17: Shot("08-european-animals-menu"); Next(18, 60, 400); return true;
                case 18:
                    vm.HUDmain.SetupNewMEScreen(3);
                    // European paint, one tool per spot around the screen centre.
                    Paint("MAPPER_GRASS", -9, -6, 3, WorldPlacement.European);
                    Next(19, 60, 300); return true;
                case 19: Paint("MAPPER_LAND", -3, -6, 3, WorldPlacement.European); Next(20, 60, 300); return true;
                case 20: Paint("MAPPER_DIRT", 3, -6, 3, WorldPlacement.European); Next(21, 60, 300); return true;
                case 21: Paint("MAPPER_SCRUB", 9, -6, 3, WorldPlacement.European); Next(22, 60, 300); return true;
                case 22: Paint("MAPPER_SCRUBGRASS", -9, 2, 3, WorldPlacement.European); Next(23, 60, 300); return true;
                case 23: Paint("MAPPER_DUNES", -3, 2, 3, WorldPlacement.European); Next(24, 60, 300); return true;
                case 24: Paint("MAPPER_BEACH", 3, 2, 3, WorldPlacement.European); Next(25, 60, 300); return true;
                case 25: Paint("MAPPER_GRASS", 0, 12, 4, WorldPlacement.European); Next(26, 60, 300); return true;
                // Trees need free tiles around them; keep them four tiles apart.
                case 26: Paint("MAPPER_OAK", -4, 12, 1, ""); Next(27, 60, 300); return true;
                case 27: Paint("MAPPER_PINE", 0, 12, 1, ""); Next(28, 60, 300); return true;
                case 28: Paint("MAPPER_CHESTNUT", 4, 12, 1, ""); Next(29, 60, 300); return true;
                case 29:
                    // The same tools with Crusader selected, for comparison.
                    Check("dropdown returns to Crusader", ui.SelectForTest(Core.Identity.NativeLandscape) && ui.SelectedId == Core.Identity.NativeLandscape, ui.SelectedId);
                    Next(30, 60, 500); return true;
                case 30: Paint("MAPPER_GRASS", 9, 2, 3, Core.Identity.NativeLandscape); Next(31, 60, 300); return true;
                case 31: Paint("MAPPER_OAK", 8, 12, 1, ""); Next(32, 60, 2500); return true;
                case 32: Shot("10-map-painted"); Next(33, 60, 600); return true;
                case 33:
                {
                    Note("counters clicks=" + world.Clicks + " brushes=" + world.Brushes + " european_ground_cells=" + world.GroundAccepted
                        + " european_trees=" + world.TreesAccepted + " routed_tiles=" + world.RoutedTiles + " routed_objects=" + world.RoutedObjects
                        + " terrain_records=" + world.TerrainRecords + " object_records=" + world.ObjectRecords);
                    foreach (var check in groundChecks)
                    {
                        string actual = world.GroundAt(check.X, check.Y);
                        Check(check.Name + " at " + check.X + "," + check.Y + " records " + Short(check.Expected), actual == check.Expected,
                            "recorded " + Short(actual) + "; drawn frame " + world.FrameAt(check.X, check.Y));
                    }
                    Check("European trees recorded (oak, pine, chestnut)", world.TreesAccepted >= 3, "trees=" + world.TreesAccepted);
                    Check("European ground drawn with SH1 frames", world.RoutedTiles > 0, "routed tiles=" + world.RoutedTiles);
                    // Objects route when a camera draws them; the shot above drew one frame.
                    Check("European trees drawn with SH1 frames", world.RoutedObjects > 0, "routed objects=" + world.RoutedObjects);
                    Next(34, 60, 300); return true;
                }
                // ---- 0.3.8: rocks, bushes, animals, buildings and walls ----
                case 34:
                    Check("dropdown selects European again", ui.SelectForTest(WorldPlacement.European) && ui.SelectedId == WorldPlacement.European, ui.SelectedId);
                    if (vm.MEMode != 0) vm.MEMode = 0;
                    vm.HUDmain.SetupNewMEScreen(3);
                    Next(35, 60, 800); return true;
                // European ground for one tower and for walls B and C.
                case 35: Paint("MAPPER_GRASS", -18, 2, 5, WorldPlacement.European); Next(36, 60, 300); return true;
                case 36: Paint("MAPPER_GRASS", 23, -8, 4, WorldPlacement.European); Next(37, 60, 300); return true;
                case 37: Paint("MAPPER_GRASS", 23, -16, 4, WorldPlacement.European); Next(38, 60, 300); return true;
                case 38: Feature("MAPPER_BIGROCK2", -10, -14, 1); Next(39, 60, 400); return true;
                case 39: Feature("MAPPER_ROCKY", -4, -14, 2); Next(40, 60, 400); return true;
                case 40: Feature("MAPPER_BOULDERS", 2, -14, 2); Next(41, 60, 400); return true;
                case 41: Feature("MAPPER_IRON", 8, -14, 2); Next(42, 60, 400); return true;
                case 42: Vegetation("MAPPER_SHRUB1A", 4, -22); Next(43, 60, 400); return true;
                case 43: Vegetation("MAPPER_SHRUB2A", 8, -22); Next(44, 60, 400); return true;
                case 44: Paint("MAPPER_DEER", 12, -24, 1, ""); Next(45, 60, 400); return true;
                case 45: Paint("MAPPER_RABBIT", 16, -20, 1, ""); Next(46, 60, 400); return true;
                case 46: Paint("MAPPER_CROW", 12, -18, 1, ""); Next(47, 60, 1500); return true;
                case 47:
                    // Castle, building, rock and animal frames load after ground and trees.
                    if (!world.NamedReady) return true;
                    Note("named families " + world.NamedSummary);
                    vm.MEMode = 1;
                    buildingsBefore = buildings;
                    Next(48, 60, 1000); return true;
                case 48: Structure(Enums.eMappers.MAPPER_TOWER2, -18, 2); Next(49, 60, 1500); return true;
                case 49: Structure(Enums.eMappers.MAPPER_TOWER2, -14, 12); Next(50, 60, 1500); return true;
                // Wall A on Crusader ground; it must render (and decide) before B joins it.
                case 50: Wall(14, -8, 18, -8); Next(51, 60, 2500); return true;
                case 51: Wall(19, -8, 25, -8); Next(52, 60, 1500); return true;
                case 52: Wall(21, -16, 25, -16); Next(53, 60, 3000); return true;
                case 53: Shot("11-structures-features-animals"); Next(54, 60, 1500); return true;
                case 54:
                {
                    // 0.3.13: walls decide when the tilemap draws their cells (RouteTile), which a
                    // slow batch-mode run can reach seconds after the placement; wait up to 15 s.
                    if (wallWaitStart == 0) wallWaitStart = clock.ElapsedMilliseconds;
                    long wallWait = clock.ElapsedMilliseconds - wallWaitStart;
                    if (walls.Any(w => world.WallLandscapeAt(w.X, w.Y) == null) && wallWait < 15_000) return true;
                    Note("walls decided " + walls.Count(w => world.WallLandscapeAt(w.X, w.Y) != null) + "/" + walls.Count + " after " + wallWait + " ms of waiting");
                    Note("counters feature_cells=" + world.FeatureCells + " units=" + world.UnitsAccepted + " unit_records=" + world.UnitRecords
                        + " routed_units=" + world.RoutedUnits + " routed_structures=" + world.RoutedStructures + " unmapped_structures=" + world.UnmappedStructures
                        + " unmapped_objects=" + world.UnmappedObjects + " building_records=" + world.BuildingRecords + " wall_records=" + world.WallRecords
                        + " routed_objects=" + world.RoutedObjects);
                    foreach (var feature in features)
                    {
                        string found = "none";
                        for (int dx = -2; dx <= 2 && found == "none"; dx++)
                            for (int dy = -2; dy <= 2 && found == "none"; dy++)
                                if (world.GroundAt(feature.X + dx, feature.Y + dy) == WorldPlacement.European) found = (feature.X + dx) + "," + (feature.Y + dy) + " frame " + world.TileFrameAt(feature.X + dx, feature.Y + dy);
                        Check(feature.Name + " placed under European records European cells", found != "none", "first European cell " + found + "; click frame " + world.TileFrameAt(feature.X, feature.Y));
                    }
                    Check("rock tools tagged the cells they changed", world.FeatureCells > 0, "cells=" + world.FeatureCells);
                    foreach (var bush in bushes)
                        Check(bush.Name + " records European", world.VegetationAt(bush.X, bush.Y) == WorldPlacement.European, "recorded " + (world.VegetationAt(bush.X, bush.Y) ?? "none"));
                    Check("deer and rabbit placed under European record European", world.UnitsAccepted >= 2, "units=" + world.UnitsAccepted);
                    Check("European animals drawn with SH1 frames", world.RoutedUnits > 0, "routed units=" + world.RoutedUnits);
                    Check("towers placed while European is selected", buildings - buildingsBefore >= 2, "spawned=" + (buildings - buildingsBefore));
                    for (int i = 0; i < towers.Count; i++)
                    {
                        var tower = towers[i]; int id = 0; string cell = "none";
                        for (int dx = -2; dx <= 2 && id == 0; dx++) for (int dy = -2; dy <= 2 && id == 0; dy++)
                            if (world.StructureIdAt(tower.X + dx, tower.Y + dy) > 0) { id = world.StructureIdAt(tower.X + dx, tower.Y + dy); cell = (tower.X + dx) + "," + (tower.Y + dy) + " frame " + world.TileFrameAt(tower.X + dx, tower.Y + dy); }
                        string? style = id > 0 ? world.BuildingLandscapeAt(id) : null;
                        Check("tower " + (i + 1) + " on " + Short(tower.Expected) + " ground is " + Short(tower.Expected), style == tower.Expected,
                            "building " + id + " at " + cell + " decided " + (style == null ? "none" : Short(style)));
                        if (tower.Expected == WorldPlacement.European)
                            Check("European tower draws only SH1 pieces (no patchwork)", id > 0 && world.BuildingDrawsEuropean(id), "building " + id);
                    }
                    Check("European tower drawn with SH1 frames", world.RoutedStructures > 0, "routed structure tiles=" + world.RoutedStructures + ", unmapped=" + world.UnmappedStructures);
                    foreach (var wall in walls)
                    {
                        string? style = world.WallLandscapeAt(wall.X, wall.Y);
                        Check(wall.Name + " is " + Short(wall.Expected), style == wall.Expected,
                            "cell " + wall.X + "," + wall.Y + " recorded " + (style == null ? "none" : Short(style)) + " structure " + world.StructureIdAt(wall.X, wall.Y) + " frame " + world.TileFrameAt(wall.X, wall.Y));
                        for (int dx = -3; dx <= 3; dx++) Note("  wall row " + (wall.X + dx) + "," + wall.Y + " frame " + world.TileFrameAt(wall.X + dx, wall.Y) + " recorded " + (world.WallLandscapeAt(wall.X + dx, wall.Y) ?? "none"));
                    }
                    Next(55, 60, 300); return true;
                }
                // ---- 0.3.12: shared terrain-cell broker co-install checks (APIShared #203) ----
                // Mirrored brushes: the Script Extender's editor mirror tool calls the native
                // tile-type and clear brushes again for the mirrored centre, so the broker reports
                // the mirrored cells too. The vertical mirror of a cell is origin + size - 1 - (y - origin)
                // (SE MirrorTool.ExecuteMirrorAction). The map itself is the diamond |x - 400| + |y - 400|
                // <= size / 2 (GameTileManagerAPI.IsTileInsideMapBounds); 0.3.12 picked spots outside it,
                // where the brushes write nothing. Spots sit on the side of the map centre away from the
                // screen centre the checks above painted around, every brush cell inside the diamond.
                case 55:
                {
                    var tiles = GameTileManagerAPI.Instance;
                    int size = tiles.GetCurrentMapSize(), origin = 400 - size / 2, r = size / 2, side = centreX >= 400 ? -1 : 1;
                    int Mirror(int y) => origin + size - 1 - (y - origin);
                    int ax = 400 + side * (r * 38 / 80), ay = 400 - r * 38 / 80, bx = 400 + side * (r * 32 / 80), by = 400 - r * 44 / 80;
                    mirrorSpots.Add(("MAPPER_GRASS", ax, ay, ax, Mirror(ay)));
                    mirrorSpots.Add(("MAPPER_LAND", bx, by, bx, Mirror(by)));
                    moatX = 400; moatY = 400 - r + 25;
                    Note("map size " + size + " origin " + origin + "; mirror spots " + string.Join(" ", mirrorSpots.Select(s => s.Command + "@" + s.X + "," + s.Y + "->" + s.MX + "," + s.MY)) + "; moat spot " + moatX + "," + moatY);
                    bool inside = true;
                    foreach (var (x, y) in mirrorSpots.SelectMany(s => new[] { (s.X, s.Y), (s.MX, s.MY) }).Append((moatX, moatY)))
                        for (int dx = -1; dx <= 1; dx++) for (int dy = -1; dy <= 1; dy++) if (!tiles.IsTileInsideMapBounds(x + dx, y + dy)) inside = false;
                    Check("mirror and moat spots lie inside the map (brush cells included)", inside, "");
                    bool clean = true;
                    foreach (var spot in mirrorSpots)
                        if (world.GroundAt(spot.X, spot.Y) == WorldPlacement.European || world.GroundAt(spot.MX, spot.MY) == WorldPlacement.European) clean = false;
                    Check("mirror spots carry no European record before the mirrored brushes", clean, "");
                    Check("dropdown selects European for the mirrored brushes", ui.SelectForTest(WorldPlacement.European) && ui.SelectedId == WorldPlacement.European, ui.SelectedId);
                    vm.MEMode = 0;
                    vm.HUDmain.SetupNewMEScreen(3);
                    Check("Script Extender mirror tool set to vertical tile-type mirroring", SetMirror(true), mirrorDetail);
                    Next(56, 60, 800); return true;
                }
                case 56: PaintAt(mirrorSpots[0].Command, mirrorSpots[0].X, mirrorSpots[0].Y, 3); Next(57, 60, 400); return true;
                case 57: PaintAt(mirrorSpots[1].Command, mirrorSpots[1].X, mirrorSpots[1].Y, 3); Next(58, 60, 1500); return true;
                case 58:
                    Check("Script Extender mirror tool restored", SetMirror(false), mirrorDetail);
                    foreach (var spot in mirrorSpots)
                    {
                        Check(spot.Command + " at " + spot.X + "," + spot.Y + " (mirror on) records European", world.GroundAt(spot.X, spot.Y) == WorldPlacement.European,
                            "recorded " + Short(world.GroundAt(spot.X, spot.Y) ?? "none"));
                        Check("mirrored " + spot.Command + " cell " + spot.MX + "," + spot.MY + " records European", world.GroundAt(spot.MX, spot.MY) == WorldPlacement.European,
                            "recorded " + Short(world.GroundAt(spot.MX, spot.MY) ?? "none"));
                    }
                    // Moat restoration: European grass, an editor moat over it, then the clear-moat tool.
                    PaintAt("MAPPER_GRASS", moatX, moatY, 3);
                    Next(59, 60, 800); return true;
                case 59: ReadCell(moatX, moatY, 0); Next(60, 60, 300); return true;
                case 60:
                    Check("European grass at the moat spot records European", world.GroundAt(moatX, moatY) == WorldPlacement.European, "recorded " + Short(world.GroundAt(moatX, moatY) ?? "none"));
                    Check("grass soil byte read before the moat", soil[0] > 0, "soil=0x" + soil[0].ToString("X2") + " moat task " + moatTask[0]);
                    vm.MEMode = 1;
                    Moat(Enums.eMappers.MAPPER_MOAT, moatX, moatY);
                    Next(61, 60, 1500); return true;
                case 61: ReadCell(moatX, moatY, 1); Next(62, 60, 300); return true;
                case 62:
                    Check("editor moat placed over the grass (moat flag set, soil changed)", moatFlag[1] && !moatFlag[0] && soil[1] != soil[0],
                        "moat flag " + moatFlag[0] + "/" + moatFlag[1] + ", soil=0x" + soil[1].ToString("X2") + ", moat work-task index " + moatTask[1]);
                    Moat(Enums.eMappers.MAPPER_ANTIMOAT, moatX, moatY);
                    Next(63, 60, 1500); return true;
                case 63: ReadCell(moatX, moatY, 2); Next(64, 60, 300); return true;
                case 64:
                {
                    Check("editor clear-moat tool removed the moat (moat flag cleared)", moatFlag[1] && !moatFlag[2], "moat flag " + moatFlag[0] + "/" + moatFlag[1] + "/" + moatFlag[2] + ", soil=0x" + soil[2].ToString("X2") + ", moat work-task index " + moatTask[1] + " -> " + moatTask[2]);
                    bool restorer = BepInEx.Bootstrap.Chainloader.PluginInfos.ContainsKey("BugfixesAndQoL_Serp");
                    Note("Bugfixes and QoL loaded: " + restorer + "; soil before moat 0x" + soil[0].ToString("X2") + ", with moat 0x" + soil[1].ToString("X2") + ", after removal 0x" + soil[2].ToString("X2"));
                    if (restorer)
                        Check("co-install: Bugfixes and QoL restored the grass soil byte after the moat removal", soil[0] != 0 && soil[1] != soil[0] && soil[2] == soil[0],
                            "before 0x" + soil[0].ToString("X2") + " after 0x" + soil[2].ToString("X2"));
                    Next(65, 60, 300); return true;
                }
                case 65:
                {
                    if (!verifyRegisteredPacks)
                    { Note("registered-pack round trip not requested: Moorland fixture is not registered"); Finish(); return false; }
                    registeredPhase = "preparing";
                    bool european = world.Prepare(WorldPlacement.European), moorland = world.Prepare(RegisteredLandscape);
                    if (!european || !moorland) return true;
                    registeredAX = centreX - 6; registeredAY = centreY - 1;
                    registeredBX = centreX + 6; registeredBY = centreY - 1;
                    var tiles = GameTileManagerAPI.Instance;
                    if (!tiles.IsTileInsideMapBounds(registeredAX, registeredAY) || !tiles.IsTileInsideMapBounds(registeredBX, registeredBY) ||
                        world.StructureIdAt(registeredAX, registeredAY) != 0 || world.StructureIdAt(registeredBX, registeredBY) != 0)
                        throw new InvalidOperationException("registered-pack grass cells are not empty visible map cells");
                    if (vm.MEMode != 0) vm.MEMode = 0;
                    vm.HUDmain.SetupNewMEScreen(3);
                    SelectRegisteredLandscape(WorldPlacement.European);
                    PaintAt("MAPPER_GRASS", registeredAX, registeredAY, 1);
                    Next(66, 60, 400); return true;
                }
                case 66:
                    SelectRegisteredLandscape(RegisteredLandscape);
                    PaintAt("MAPPER_GRASS", registeredBX, registeredBY, 1);
                    Next(67, 60, 400); return true;
                case 67:
                    SelectRegisteredLandscape(Core.Identity.NativeLandscape);
                    ReadRegisteredSoil();
                    Shot("14-registered-pack-grass");
                    Next(68, 60, 800); return true;
                case 68:
                    if (!RegisteredArtReady()) return true;
                    if (!CheckRegisteredCells(false)) { Finish(); return false; }
                    registeredPhase = "painted";
                    Director.instance.SetPausedState(true);
                    Next(69, 30, 600); return true;
                case 69:
                    if (!Director.instance.Paused) return true;
                    SaveRegisteredMap();
                    Director.instance.SetPausedState(false);
                    // Deliberately change A AFTER the save. A restored European identity
                    // cannot then be explained by retaining the pre-load in-memory state.
                    SelectRegisteredLandscape(Core.Identity.NativeLandscape);
                    PaintAt("MAPPER_GRASS", registeredAX, registeredAY, 1);
                    Next(70, 60, 500); return true;
                case 70:
                    registeredNativeSentinel = world.GroundAt(registeredAX, registeredAY) == Core.Identity.NativeLandscape &&
                        world.GroundAt(registeredBX, registeredBY) == RegisteredLandscape;
                    Check("registered-pack saved cell A is deliberately repainted native before reload", registeredNativeSentinel,
                        "A=" + world.GroundAt(registeredAX, registeredAY) + ", B=" + world.GroundAt(registeredBX, registeredBY));
                    if (!registeredNativeSentinel) { Finish(); return false; }
                    registeredPhase = "native-sentinel";
                    Director.instance.SetPausedState(false);
                    EditorDirector.instance.stopGameSim();
                    Next(71, 30, 300); return true;
                case 71:
                    if (Director.instance.SimRunning) return true;
                    Check("registered-pack disposable editor simulation stopped before reload", true, "");
                    vm.InitNewScene(Enums.SceneIDS.MapEditor);
                    if (!EditorDirector.instance.loadMapIntoEditor(registeredMapPath, Path.GetFileNameWithoutExtension(registeredMapPath)))
                        throw new InvalidOperationException("loadMapIntoEditor refused the owned registered-pack map");
                    registeredPhase = "load-requested";
                    Next(72, 180, 1000); return true;
                case 72:
                {
                    if (!Director.instance.SimRunning || !vm.IsMapEditorMode || !ui.Editor || !world.Ready) return true;
                    if (world.GroundAt(registeredAX, registeredAY) != WorldPlacement.European ||
                        world.GroundAt(registeredBX, registeredBY) != RegisteredLandscape) return true;
                    Director.instance.SetPausedState(false);
                    bool european = world.Prepare(WorldPlacement.European), moorland = world.Prepare(RegisteredLandscape);
                    if (!european || !moorland) return true;
                    SelectRegisteredLandscape(Core.Identity.NativeLandscape);
                    vm.HUDmain.SetupNewMEScreen(3);
                    ReadRegisteredSoil();
                    Shot("15-registered-pack-reloaded");
                    Next(73, 60, 800); return true;
                }
                case 73:
                    if (!RegisteredArtReady()) return true;
                    registeredMapReloaded = CheckRegisteredCells(true);
                    Check("registered-pack reload reads the unchanged owned map", registeredMapSaved && File.Exists(registeredMapPath) &&
                        PackReader.Hash(registeredMapPath) == registeredMapHash, registeredMapPath);
                    registeredPhase = registeredMapReloaded ? "reloaded" : "reload-refused";
                    Finish(); return false;
                // Separate process replay: no paint, dropdown selection or explicit Prepare
                // can supply the missing loaded-world behavior before these observations.
                case 100:
                    if (!Director.instance.SimRunning || !vm.IsMapEditorMode || !ui.Editor || !world.Ready) return true;
                    if (world.GroundAt(registeredAX, registeredAY) != WorldPlacement.European ||
                        world.GroundAt(registeredBX, registeredBY) != RegisteredLandscape) return true;
                    Director.instance.SetPausedState(false);
                    vm.HUDmain.SetupNewMEScreen(3);
                    ReadRegisteredSoil();
                    Shot("16-cold-open-initial");
                    Next(101, 180, 1000); return true;
                case 101:
                    // European routing proves the archive-driven resource preparation has
                    // completed. The missing pack must instead retain its native sprite.
                    if (string.IsNullOrEmpty(world.TerrainArtAt(registeredAX, registeredAY))) return true;
                    if (coldOpen!.MoorlandPresent && !RegisteredArtReady()) return true;
                    registeredMapReloaded = CheckColdCells();
                    coldMapUnchanged = coldOpen.Unchanged();
                    Check("cold-open prior map remains byte-identical", coldMapUnchanged, coldOpen.MapHash);
                    if (!registeredMapReloaded || !coldMapUnchanged) { registeredPhase = "cold-refused"; Finish(); return false; }
                    Shot("17-cold-open-verified");
                    if (coldOpen.MoorlandPresent)
                    { registeredPhase = "cold-present"; Finish(); return false; }
                    // Save As proves that an unavailable pack's unknown identity survives
                    // the ordinary writer, without ever modifying the authenticated seed.
                    Director.instance.SetPausedState(true);
                    Next(102, 30, 600); return true;
                case 102:
                    if (!Director.instance.Paused) return true;
                    SaveRegisteredMap();
                    registeredPhase = "cold-absent-resaved";
                    Check("cold-open absent-pack resave retains both in-memory landscape identities",
                        world.GroundAt(registeredAX, registeredAY) == WorldPlacement.European &&
                        world.GroundAt(registeredBX, registeredBY) == RegisteredLandscape, "");
                    coldMapUnchanged = coldOpen!.Unchanged();
                    Check("cold-open Save As leaves the prior map byte-identical", coldMapUnchanged, coldOpen.MapPath);
                    Director.instance.SetPausedState(false);
                    Finish(); return false;
                case 200:
                    activeToolX = centreX - 6; activeToolY = centreY - 1;
                    if (activeToolX < 1 || activeToolY < 1 || activeToolX >= Core.PlacementState.Extent || activeToolY >= Core.PlacementState.Extent ||
                        world.StructureIdAt(activeToolX, activeToolY) != 0 || world.GroundAt(activeToolX, activeToolY) != Core.Identity.NativeLandscape)
                        throw new InvalidOperationException("active-tool target must be an unoccupied native cell in the fresh map");
                    SelectRegisteredLandscape(WorldPlacement.European);
                    if (!SelectTool("MAPPER_GRASS")) { Finish(); return false; }
                    activeToolAction = MainControls.instance.CurrentAction;
                    activeToolSubAction = MainControls.instance.CurrentSubAction;
                    Check("active-tool initial grass command selects the real native mapper action",
                        activeToolAction == 3 && activeToolSubAction == (int)Enums.eMappers.MAPPER_GRASS,
                        "action=" + activeToolAction + ", sub=" + activeToolSubAction);
                    if (failures != 0) { Finish(); return false; }
                    PaintActiveTool(0);
                    Next(201, 60, 500); return true;
                case 201:
                    if (!CheckActiveToolPaint(0, WorldPlacement.European)) { Finish(); return false; }
                    SelectRegisteredLandscape(Core.Identity.NativeLandscape);
                    Next(202, 60, 400); return true;
                case 202:
                    if (!CheckActiveToolState("after European to Crusader selection")) { Finish(); return false; }
                    PaintActiveTool(1);
                    Next(203, 60, 500); return true;
                case 203:
                    if (!CheckActiveToolPaint(1, Core.Identity.NativeLandscape)) { Finish(); return false; }
                    SelectRegisteredLandscape(WorldPlacement.European);
                    Next(204, 60, 400); return true;
                case 204:
                    if (!CheckActiveToolState("after Crusader to European selection")) { Finish(); return false; }
                    PaintActiveTool(2);
                    Next(205, 60, 500); return true;
                case 205:
                    bool painted = CheckActiveToolPaint(2, WorldPlacement.European);
                    Check("active-tool native action is retained at every actual queued mapper call", activeToolBoundaryFailures == 0, activeToolBoundaryDetail);
                    activeToolSwitchComplete = painted && activeToolBoundaryFailures == 0 && failures == 0;
                    Shot("18-active-tool-switch");
                    Finish(); return false;
            }
            return true;
        }
        catch (Exception error) { Abort(error.ToString()); return false; }
    }
    private static bool SamePath(string a, string b) => StringComparer.OrdinalIgnoreCase.Equals(
        Path.GetFullPath(a).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar),
        Path.GetFullPath(b).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar));

    // Capture the original native action once. Selection is never repaired by the
    // test: both the later Unity frame and every queued engine call must retain it.
    private bool CheckActiveToolState(string phase)
    {
        bool same = MainControls.instance.CurrentAction == activeToolAction && MainControls.instance.CurrentSubAction == activeToolSubAction;
        Check("active-tool grass remains selected " + phase, same,
            "action=" + MainControls.instance.CurrentAction + ", sub=" + MainControls.instance.CurrentSubAction);
        return same;
    }

    private bool ActiveToolAtEngineCall()
    {
        if (MainControls.instance.CurrentAction == activeToolAction && MainControls.instance.CurrentSubAction == activeToolSubAction) return true;
        System.Threading.Interlocked.Increment(ref activeToolBoundaryFailures);
        activeToolBoundaryDetail = "engine action=" + MainControls.instance.CurrentAction + ", sub=" + MainControls.instance.CurrentSubAction;
        return false;
    }

    private void PaintActiveTool(int index)
    {
        activeToolClicksBefore = world.Clicks; activeToolBrushesBefore = world.Brushes; activeToolAcceptedBefore = world.GroundAccepted;
        Click("MAPPER_GRASS", activeToolX, activeToolY, 1, guardActiveTool: true);
        ReadCell(activeToolX, activeToolY, index);
    }

    private bool CheckActiveToolPaint(int index, string expected)
    {
        activeToolIdentities[index] = world.GroundAt(activeToolX, activeToolY);
        activeToolFrames[index] = world.TileFrameAt(activeToolX, activeToolY);
        // The same cell changes European -> native -> European. In particular,
        // the middle native result cannot pass merely because a fresh cell was native.
        bool accepted = activeToolIdentities[index] == expected && activeToolBoundaryFailures == 0 &&
            world.Clicks > activeToolClicksBefore && world.Brushes > activeToolBrushesBefore &&
            (expected != WorldPlacement.European || world.GroundAccepted > activeToolAcceptedBefore);
        bool terrain = soil[index] == 0x10 && IsRegisteredGrass(activeToolFrames[index]);
        Check("active-tool phase " + index + " accepts grass with " + expected + " identity without brush reselection", accepted,
            "at=" + activeToolX + "," + activeToolY + ", identity=" + activeToolIdentities[index] +
            ", click/brush/European-cell deltas=" + (world.Clicks - activeToolClicksBefore) + "/" + (world.Brushes - activeToolBrushesBefore) + "/" +
            (world.GroundAccepted - activeToolAcceptedBefore) + "; " + activeToolBoundaryDetail);
        Check("active-tool phase " + index + " retains native grass terrain", terrain,
            activeToolFrames[index] + ", soil=0x" + soil[index].ToString("X2"));
        return accepted && terrain && CheckActiveToolState("after paint " + index);
    }

    // Deliberately scoped to the witnessed two-cell smoke map. This is not a
    // user-map loader: both source and receipt must be in an older sibling run.
    private sealed class ColdOpen : IDisposable
    {
        internal readonly string SpecPath, SpecHash, PreviousResultHash, MapPath, MapHash;
        internal readonly bool MoorlandPresent;
        private readonly FileStream map;
        private ColdOpen(string specPath, string specHash, string resultHash, string mapPath, string mapHash, bool present, FileStream map)
        { SpecPath = specPath; SpecHash = specHash; PreviousResultHash = resultHash; MapPath = mapPath; MapHash = mapHash; MoorlandPresent = present; this.map = map; }
        internal static ColdOpen Read(string specPath, string currentRun)
        {
            string evidence = Path.GetDirectoryName(currentRun) ?? throw new InvalidOperationException("runner has no evidence parent");
            NoReparse(currentRun, evidence); NoReparse(Path.Combine(currentRun, "lf-out"), evidence);
            if (!Path.IsPathRooted(specPath) || !SamePath(Path.GetDirectoryName(Path.GetFullPath(specPath))!, evidence))
                throw new InvalidOperationException("cold-open spec must be directly in the runner evidence parent");
            NoReparse(specPath, evidence);
            byte[] specBytes = ReadSmall(specPath, 8192);
            using var specDocument = JsonDocument.Parse(specBytes);
            var spec = specDocument.RootElement;
            string[] keys = spec.EnumerateObject().Select(p => p.Name).ToArray();
            if (keys.Length != 5 || keys.Distinct(StringComparer.Ordinal).Count() != 5 ||
                keys.Except(new[] { "schema", "previous_run", "previous_result_sha256", "map_sha256", "moorland_present" }).Any() ||
                spec.GetProperty("schema").GetInt32() != 1)
                throw new InvalidOperationException("unsupported cold-open spec schema");
            string previous = spec.GetProperty("previous_run").GetString() ?? "";
            if (!Path.IsPathRooted(previous)) throw new InvalidOperationException("previous run must be absolute");
            previous = Path.GetFullPath(previous).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar);
            if (!SamePath(Path.GetDirectoryName(previous)!, evidence) ||
                StringComparer.Ordinal.Compare(Path.GetFileName(previous), Path.GetFileName(currentRun)) >= 0 ||
                !Path.GetFileName(previous).StartsWith("run-", StringComparison.Ordinal) ||
                !Path.GetFileName(currentRun).StartsWith("run-", StringComparison.Ordinal))
                throw new InvalidOperationException("cold-open needs distinct sibling disposable runner paths");
            string resultPath = Path.Combine(previous, "lf-out", "result.json");
            string mapPath = Path.Combine(previous, "lf-out", "registered-packs.map");
            NoReparse(resultPath, evidence); NoReparse(mapPath, evidence);
            string resultHash = Digest(spec.GetProperty("previous_result_sha256").GetString());
            string mapHash = Digest(spec.GetProperty("map_sha256").GetString());
            byte[] resultBytes = ReadSmall(resultPath, 256 * 1024);
            if (Hash(resultBytes) != resultHash) throw new InvalidOperationException("previous result SHA-256 differs");
            using var resultDocument = JsonDocument.Parse(resultBytes);
            var result = resultDocument.RootElement;
            var saved = result.GetProperty("registered_packs");
            if (!result.GetProperty("success").GetBoolean() || result.GetProperty("failures").GetInt32() != 0 ||
                !saved.GetProperty("requested").GetBoolean() || !saved.GetProperty("map_saved").GetBoolean() ||
                saved.GetProperty("fixture").GetString() != RegisteredLandscape ||
                !SamePath(saved.GetProperty("map_path").GetString() ?? "", mapPath) ||
                Digest(saved.GetProperty("map_sha256").GetString()) != mapHash)
                throw new InvalidOperationException("previous successful result does not authenticate the saved map");
            var cells = saved.GetProperty("cells");
            if (cells.GetArrayLength() != 2 || cells[0].GetProperty("x").GetInt32() != 399 || cells[0].GetProperty("y").GetInt32() != 437 ||
                cells[0].GetProperty("expected").GetString() != WorldPlacement.European ||
                cells[1].GetProperty("x").GetInt32() != 411 || cells[1].GetProperty("y").GetInt32() != 437 ||
                cells[1].GetProperty("expected").GetString() != RegisteredLandscape)
                throw new InvalidOperationException("previous result is not the witnessed two-cell fixture");
            // Retain the same read-only handle through load and optional Save As.
            // FileShare.Read prevents a normal writer/replacement of this seed.
            var stream = new FileStream(mapPath, FileMode.Open, FileAccess.Read, FileShare.Read);
            try
            {
                if (stream.Length < 1 || stream.Length > 256L * 1024 * 1024 || Hash(stream) != mapHash)
                    throw new InvalidOperationException("prior map size or SHA-256 differs");
                return new ColdOpen(Path.GetFullPath(specPath), Hash(specBytes), resultHash, mapPath, mapHash,
                    spec.GetProperty("moorland_present").GetBoolean(), stream);
            }
            catch { stream.Dispose(); throw; }
        }
        private static string Digest(string? value)
        {
            if (value == null || value.Length != 64 || value.Any(c => !(c >= '0' && c <= '9') && !(c >= 'a' && c <= 'f')))
                throw new InvalidOperationException("expected lowercase SHA-256");
            return value;
        }
        private static byte[] ReadSmall(string path, int maximum)
        {
            using var stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read);
            if (stream.Length < 1 || stream.Length > maximum) throw new InvalidOperationException("JSON input size exceeds bound");
            var bytes = new byte[(int)stream.Length];
            int count = 0;
            while (count < bytes.Length)
            { int read = stream.Read(bytes, count, bytes.Length - count); if (read == 0) throw new EndOfStreamException(); count += read; }
            if (stream.ReadByte() != -1) throw new IOException("JSON input grew while reading");
            return bytes;
        }
        internal static void NoReparse(string path, string stop)
        {
            string current = Path.GetFullPath(path);
            while (true)
            {
                if ((File.GetAttributes(current) & FileAttributes.ReparsePoint) != 0) throw new IOException("reparse cold-open path refused");
                if (SamePath(current, stop)) return;
                current = Path.GetDirectoryName(current) ?? throw new IOException("cold-open path escaped evidence root");
            }
        }
        private static string Hash(byte[] bytes) { using var hash = SHA256.Create(); return Hex(hash.ComputeHash(bytes)); }
        private static string Hash(Stream stream) { stream.Position = 0; using var hash = SHA256.Create(); return Hex(hash.ComputeHash(stream)); }
        private static string Hex(byte[] bytes) => BitConverter.ToString(bytes).Replace("-", "").ToLowerInvariant();
        internal bool Unchanged() => Hash(map) == MapHash;
        public void Dispose() => map.Dispose();
    }

    private bool CheckColdCells()
    {
        bool present = coldOpen!.MoorlandPresent;
        bool identities = world.GroundAt(registeredAX, registeredAY) == WorldPlacement.European &&
            world.GroundAt(registeredBX, registeredBY) == RegisteredLandscape;
        string artA = world.TerrainArtAt(registeredAX, registeredAY), artB = world.TerrainArtAt(registeredBX, registeredBY);
        registeredArtAfter[0] = artA; registeredArtAfter[1] = artB;
        string frameA = world.TileFrameAt(registeredAX, registeredAY), frameB = world.TileFrameAt(registeredBX, registeredBY);
        bool native = frameA == "55/478" && frameB == "55/484" && registeredSoil[0] == 0x10 && registeredSoil[1] == 0x10;
        bool european = !string.IsNullOrEmpty(artA) && !artA.StartsWith(RegisteredArtPrefix, StringComparison.Ordinal);
        bool moorland = !string.IsNullOrEmpty(artB) && artB.StartsWith(RegisteredArtPrefix, StringComparison.Ordinal) && artA != artB;
        var map = GameMap.instance;
        map.mapGameTileToTilemapCoord(registeredBX, registeredBY, out int tx, out int ty);
        var tile = map.getMapTile(tx, ty);
        var expectedNative = spriteLoader.instance.GetGMSprite((Enums.GM)55, 484);
        coldNativeFallback = !present && tile != null && tile.gameMapX == registeredBX && tile.gameMapY == registeredBY &&
            expectedNative != null && tile.mirrorTileImage == expectedNative && string.IsNullOrEmpty(artB);
        coldNativeSprite = tile?.mirrorTileImage?.name ?? "";
        Check("cold-open restores both exact landscape identities without painting or selection", identities,
            "A=" + world.GroundAt(registeredAX, registeredAY) + ", B=" + world.GroundAt(registeredBX, registeredBY));
        Check("cold-open retains the witnessed native grass frames and soil", native, "A=" + frameA + ", B=" + frameB +
            "; soil=" + registeredSoil[0].ToString("X2") + "/" + registeredSoil[1].ToString("X2"));
        Check("cold-open automatically routes saved European art", european, artA);
        Check(present ? "cold-open automatically routes distinct saved Moorland art" : "cold-open unavailable Moorland draws the actual native sprite while retaining its identity",
            present ? moorland : coldNativeFallback, "routed=" + artB + "; mirror=" + coldNativeSprite);
        return identities && native && european && (present ? moorland : coldNativeFallback);
    }

    private void SelectRegisteredLandscape(string id)
    {
        bool selected = ui.SelectForTest(id) && ui.SelectedId == id;
        Check("registered-pack dropdown selects " + id, selected, ui.SelectedId);
        if (!selected) throw new InvalidOperationException("registered-pack dropdown selection was refused");
    }

    private void ReadRegisteredSoil()
    {
        engineQueue.Enqueue(() => {
            var tiles = GameTileManagerAPI.Instance;
            registeredSoil[0] = tiles.GetLogic2Layer()[tiles.GetTileId(registeredAX, registeredAY)];
            registeredSoil[1] = tiles.GetLogic2Layer()[tiles.GetTileId(registeredBX, registeredBY)];
        });
        engineQueued++;
    }

    // The original fixture deliberately covers the audited native grass macro family.
    // This checks the native source family, not equality of different grass variants.
    private static bool IsRegisteredGrass(string frame)
    {
        int slash = frame.IndexOf('/');
        return slash > 0 && int.TryParse(frame.Substring(0, slash), out int group) && group == 55 &&
            int.TryParse(frame.Substring(slash + 1), out int image) && image >= 457 && image <= 608;
    }

    private bool RegisteredArtReady() => !string.IsNullOrEmpty(world.TerrainArtAt(registeredAX, registeredAY)) &&
        !string.IsNullOrEmpty(world.TerrainArtAt(registeredBX, registeredBY));

    private bool CheckRegisteredCells(bool reloaded)
    {
        string phase = reloaded ? "after reload" : "before save";
        string a = world.GroundAt(registeredAX, registeredAY), b = world.GroundAt(registeredBX, registeredBY);
        string artA = world.TerrainArtAt(registeredAX, registeredAY), artB = world.TerrainArtAt(registeredBX, registeredBY);
        string frameA = world.FrameAt(registeredAX, registeredAY), frameB = world.FrameAt(registeredBX, registeredBY);
        (reloaded ? registeredArtAfter : registeredArtBefore)[0] = artA;
        (reloaded ? registeredArtAfter : registeredArtBefore)[1] = artB;
        bool identities = a == WorldPlacement.European && b == RegisteredLandscape;
        bool nativeGrass = IsRegisteredGrass(frameA) && IsRegisteredGrass(frameB);
        bool distinctArt = !string.IsNullOrEmpty(artA) && !string.IsNullOrEmpty(artB) && artA != artB &&
            !artA.StartsWith(RegisteredArtPrefix, StringComparison.Ordinal) && artB.StartsWith(RegisteredArtPrefix, StringComparison.Ordinal);
        Check("registered-pack separate grass cells retain both landscape identities " + phase, identities, "A=" + a + ", B=" + b);
        Check("registered-pack both cells use matching native grass terrain " + phase, nativeGrass,
            "A=" + frameA + ", B=" + frameB + "; soil=0x" + registeredSoil[0].ToString("X2") + "/0x" + registeredSoil[1].ToString("X2"));
        Check("registered-pack actual routed grass resources are distinct " + phase, distinctArt, "A=" + artA + ", B=" + artB);
        return identities && nativeGrass && distinctArt;
    }

    private void SaveRegisteredMap()
    {
        // Recheck the existing destination at the writer boundary, including the
        // current run and evidence parent; lexical ownership alone is insufficient.
        string run = Path.GetDirectoryName(output) ?? throw new IOException("output has no runner parent");
        ColdOpen.NoReparse(output, Path.GetDirectoryName(run) ?? throw new IOException("runner has no evidence parent"));
        registeredMapPath = Path.Combine(output, "registered-packs.map");
        if (!SamePath(Path.GetDirectoryName(registeredMapPath)!, output) || File.Exists(registeredMapPath))
            throw new InvalidOperationException("registered-pack map output is not a fresh owned path");
        DateTime started = DateTime.UtcNow;
        // The stock editor SaveMap route, as used by the existing S3 fixture maker.
        EngineInterface.GameAction(Enums.GameActionCommand.Set_AI_Patrolling, 1, 1);
        EditorDirector.instance.SaveSaveGameOrMap(registeredMapPath, Path.GetFileName(registeredMapPath), false, false, true);
        var file = new FileInfo(registeredMapPath);
        if (!file.Exists || file.Length == 0 || file.LastWriteTimeUtc < started.AddSeconds(-2))
            throw new InvalidOperationException("editor SaveSaveGameOrMap wrote no fresh registered-pack map");
        var header = MapFileManager.Instance.GetFileInfoFromFileName(registeredMapPath.ToLowerInvariant().Replace('/', '\\'), registeredMapPath, 0, false);
        if (header == null) throw new InvalidOperationException("stock map header reader refused the registered-pack map");
        registeredMapHash = PackReader.Hash(registeredMapPath); registeredMapSaved = true; registeredPhase = "saved";
        Check("registered-pack editor map saved only inside the runner output and parsed by the stock reader", true,
            file.Length + " bytes, sha256=" + registeredMapHash + ", world=" + header.world_size);
    }

    private int buildingsBefore;
    private readonly List<(string Name, int X, int Y)> features = new();
    private readonly List<(string Name, int X, int Y)> bushes = new();
    private readonly List<(int X, int Y, string Expected)> towers = new();
    private readonly List<(string Name, int X, int Y, string Expected)> walls = new();
    private void Feature(string command, int dx, int dy, int size)
    { Paint(command, dx, dy, size, ""); features.Add((command, centreX + dx, centreY + dy)); }
    private void Vegetation(string command, int dx, int dy)
    { Paint(command, dx, dy, 1, ""); bushes.Add((command, centreX + dx, centreY + dy)); }
    private void Structure(Enums.eMappers mapper, int dx, int dy)
    {
        EditorDirector.instance.placeBuilding(mapper);
        int x = centreX + dx, y = centreY + dy;
        if (MainControls.instance.CurrentAction != 5) Fail(mapper + " did not select a building tool (action " + MainControls.instance.CurrentAction + ")");
        engineQueue.Enqueue(() => EngineInterface.PlaceMapperItem(MainControls.instance.CurrentSubAction, x, y, 0, EditorDirector.instance.ActivePlayerID,
            !global::CrusaderDE.MainViewModel.Instance.IsMapEditorMode, constructingOnly: false, 1));
        engineQueued++;
        towers.Add((x, y, towers.Count == 0 ? WorldPlacement.European : Core.Identity.NativeLandscape));
        Note("place " + mapper + " at " + x + "," + y);
    }
    // Walls: the editor sends press, hold and release with constructingOnly (EditorDirector.preDLLCallActions).
    private void Wall(int dx0, int dy0, int dx1, int dy1)
    {
        EditorDirector.instance.placeBuilding(Enums.eMappers.MAPPER_WALL);
        int x0 = centreX + dx0, y0 = centreY + dy0, x1 = centreX + dx1, y1 = centreY + dy1;
        foreach (var (x, y, state) in new[] { (x0, y0, 1), (x1, y1, 2), (x1, y1, 3) })
            engineQueue.Enqueue(() => EngineInterface.PlaceMapperItem(MainControls.instance.CurrentSubAction, x, y, 0, EditorDirector.instance.ActivePlayerID,
                !global::CrusaderDE.MainViewModel.Instance.IsMapEditorMode, constructingOnly: true, state));
        engineQueued += 3;
        string name = walls.Count == 0 ? "wall A on Crusader ground" : walls.Count == 1 ? "wall B extending wall A onto European ground" : "wall C alone on European ground";
        string expected = walls.Count == 2 ? WorldPlacement.European : Core.Identity.NativeLandscape;
        walls.Add((name, (x0 + x1) / 2, (y0 + y1) / 2, expected));
        Note("wall from " + x0 + "," + y0 + " to " + x1 + "," + y1);
    }
    private static string Short(string landscape) => landscape == WorldPlacement.European ? "European" : landscape == Core.Identity.NativeLandscape ? "Crusader" : landscape;

    private void Next(int next, int timeoutSeconds, int delayMs = 0)
    { stage = next; waitUntil = clock.ElapsedMilliseconds + delayMs; stageDeadline = clock.ElapsedMilliseconds + timeoutSeconds * 1000L; }
    private void Note(string line) { report.AppendLine(line); log.LogInfo("LF_TEST " + line); }
    private void Check(string name, bool ok, string detail)
    { if (ok) passes++; else failures++; Note((ok ? "PASS " : "FAIL ") + name + (detail.Length > 0 ? " (" + detail + ")" : "")); }
    private static void Refuse(ManualLogSource log, string reason)
    {
        log.LogError("LF_TEST stage=refused reason=" + reason);
        if (!RunnerOwnsExit) Application.Quit(2);
    }
    private void Fail(string detail) { failures++; Note("FAIL " + detail); }
    private void Abort(string detail) { try { Fail(detail); } finally { Finish(); } }
    private void Shot(string name)
    {
        string path = Path.Combine(output, name + ".jpg");
        shots.Add(name);
        driver?.Capture(path, message => Note("shot " + name + " " + message));
    }

    private void Finish()
    {
        if (finished) return; finished = true;
        // Dispose the input before logging/cleanup can itself fail. Abort guarantees
        // this boundary even when the original failure came from the log sink.
        try { coldOpen?.Dispose(); }
        catch (Exception error) { failures++; report.AppendLine("FAIL cold-open input handle cleanup: " + error.Message); }
        try { preDll?.Dispose(); spawnSubscription?.Dispose(); } catch (Exception error) { Note("cleanup: " + error.Message); }
        bool success = failures == 0 && passes > 0;
        report.Insert(0, (success ? "PASS" : "FAIL") + " passes=" + passes + " failures=" + failures + " elapsed_s=" + clock.ElapsedMilliseconds / 1000 + "\n");
        File.WriteAllText(Path.Combine(output, "result.txt"), report.ToString());
        var json = new { schema = 1, success, passes, failures, shots, unity = Application.unityVersion, batchmode = Application.isBatchMode,
            screen = Screen.width + "x" + Screen.height, clicks = world.Clicks, brushes = world.Brushes, european_ground_cells = world.GroundAccepted,
            european_trees = world.TreesAccepted, routed_tiles = world.RoutedTiles, routed_objects = world.RoutedObjects,
            feature_cells = world.FeatureCells, european_units = world.UnitsAccepted, routed_units = world.RoutedUnits,
            routed_structures = world.RoutedStructures, unmapped_structures = world.UnmappedStructures, building_records = world.BuildingRecords,
            wall_records = world.WallRecords, named = world.NamedSummary,
            registered_packs = new { requested = verifyRegisteredPacks, fixture = RegisteredLandscape, phase = registeredPhase,
                map_saved = registeredMapSaved, native_sentinel_observed = registeredNativeSentinel, map_reloaded = registeredMapReloaded,
                map_path = registeredMapPath, map_sha256 = registeredMapHash,
                cells = new[] { new { x = registeredAX, y = registeredAY, expected = WorldPlacement.European, before_art = registeredArtBefore[0], after_art = registeredArtAfter[0] },
                    new { x = registeredBX, y = registeredBY, expected = RegisteredLandscape, before_art = registeredArtBefore[1], after_art = registeredArtAfter[1] } },
                same_resource_names_across_reload = registeredMapReloaded && registeredArtBefore.SequenceEqual(registeredArtAfter) },
            cold_open = new { requested = coldOpen != null, spec_path = coldOpen?.SpecPath, spec_sha256 = coldOpen?.SpecHash,
                previous_result_sha256 = coldOpen?.PreviousResultHash, source_map_path = coldOpen?.MapPath, source_map_sha256 = coldOpen?.MapHash,
                moorland_present = coldOpen?.MoorlandPresent, art_unprepared_before_open = coldArtUnprepared, stock_header_prepared = coldHeaderPrepared,
                source_map_unchanged = coldMapUnchanged, actual_native_fallback = coldNativeFallback, actual_mirror_sprite = coldNativeSprite,
                saved_recovery_map = coldOpen != null && registeredMapSaved },
            active_tool_switch = new { requested = verifyActiveToolSwitch, complete = activeToolSwitchComplete,
                x = activeToolX, y = activeToolY, action = activeToolAction, subaction = activeToolSubAction,
                identities = activeToolIdentities, native_frames = activeToolFrames,
                engine_boundary_failures = activeToolBoundaryFailures, engine_boundary_detail = activeToolBoundaryDetail } };
        File.WriteAllText(Path.Combine(output, "result.json"), JsonSerializer.Serialize(json, new JsonSerializerOptions { WriteIndented = true }) + "\n");
        log.LogInfo("LF_TEST stage=finished success=" + success + " passes=" + passes + " failures=" + failures);
        if (RunnerOwnsExit) return; // results are written; the runner's driver quits
        // Let pending screenshots finish, then quit.
        driver?.QuitAfterShots(success ? 0 : 1);
        if (driver == null) Application.Quit(success ? 0 : 1);
    }
}

/// <summary>Self-test frame owner: per-frame tick and end-of-frame screenshots.</summary>
internal sealed class SelfTestDriver : MonoBehaviour
{
    internal Func<bool>? Tick;
    private int pending;
    private int quitCode = -1;
    private void Update()
    {
        if (Tick != null && !Tick()) Tick = null;
        if (quitCode >= 0 && pending == 0) { int code = quitCode; quitCode = -1; Application.Quit(code); }
    }
    internal void QuitAfterShots(int code) => quitCode = code;
    internal void Capture(string path, Action<string> done) { pending++; StartCoroutine(CaptureRoutine(path, done)); }
    private IEnumerator CaptureRoutine(string path, Action<string> done)
    {
        yield return new WaitForEndOfFrame();
        string message;
        try
        {
            // Batch mode presents no frame (ScreenCapture returns null), so render
            // every camera, Noesis HUD included, into one texture in depth order.
            int width = Math.Max(Screen.width, 640), height = Math.Max(Screen.height, 480);
            var target = RenderTexture.GetTemporary(width, height, 24, RenderTextureFormat.ARGB32);
            foreach (var camera in Camera.allCameras.OrderBy(c => c.depth))
            {
                var previous = camera.targetTexture; camera.targetTexture = target; camera.Render(); camera.targetTexture = previous;
            }
            var active = RenderTexture.active; RenderTexture.active = target;
            var texture = new Texture2D(width, height, TextureFormat.RGB24, false);
            texture.ReadPixels(new Rect(0, 0, width, height), 0, 0); texture.Apply();
            RenderTexture.active = active; RenderTexture.ReleaseTemporary(target);
            File.WriteAllBytes(path, texture.EncodeToJPG(88));
            Destroy(texture);
            message = "cameras " + Camera.allCameras.Length + " " + width + "x" + height;
        }
        catch (Exception error) { message = "camera-render-failed " + error.Message; }
        pending--;
        done(message);
    }
}
