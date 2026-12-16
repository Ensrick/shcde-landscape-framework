using System;
using System.Collections;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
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
/// "-batchmode -nosound --landscape-verify-editor &lt;absolute empty folder&gt;" through the self-test runner.
/// It opens a disposable editor map (never saved), selects landscapes through the
/// real dropdown handler and tools through the real tool buttons, and issues clicks
/// on the engine thread at the point the game issues them
/// (EditorDirector.preDLLCallActions). Checks and screenshots go to the folder.
/// </summary>
internal sealed class EditorSelfTest
{
    private const string Flag = LaunchFlags.VerifyEditor;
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

    private EditorSelfTest(WorldPlacement world, EditorUi ui, ManualLogSource log, string output)
    { this.world = world; this.ui = ui; this.log = log; this.output = output; }

    internal static void StartIfRequested(WorldPlacement world, EditorUi ui, ManualLogSource log)
    {
        string[] args = Environment.GetCommandLineArgs();
        int index = Array.IndexOf(args, Flag);
        if (index < 0) return;
        if (!BatchTestAudio.TryPrepare(args, log, "LF_TEST")) return;
        try { Schedule(world, ui, log, args, index); }
        catch (Exception error) { BatchTestAudio.Refuse(args, log, "LF_TEST", error.Message); }
    }

    private static void Schedule(WorldPlacement world, EditorUi ui, ManualLogSource log, string[] args, int index)
    {
        if (index + 1 >= args.Length || !Path.IsPathRooted(args[index + 1]))
            throw new ArgumentException(Flag + " requires an absolute output folder");
        string output = Path.GetFullPath(args[index + 1]);
        Directory.CreateDirectory(output);
        if (Directory.EnumerateFileSystemEntries(output).Any()) throw new IOException("output folder must be empty");
        var test = new EditorSelfTest(world, ui, log, output);
        var context = System.Threading.SynchronizationContext.Current ?? throw new InvalidOperationException("Unity synchronization context unavailable.");
        // The game's startup sweep destroys new scene objects; start after it.
        context.Post(_ => context.Post(__ => test.Begin(), null), null);
        log.LogInfo("LF_TEST stage=scheduled output=" + output + " exit=" + (RunnerOwnsExit ? "runner" : "self"));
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
        catch (Exception error) { Fail("could not start: " + error); Finish(); }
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

    private void Click(string tool, int x, int y, int size)
    {
        // Same arguments as EditorDirector.preDLLCallActions case 1 (press) and
        // case 3 (release) for CurrentAction 3, the action every MAPPER tool sets.
        engineQueue.Enqueue(() => EngineInterface.PlaceMapperItem(MainControls.instance.CurrentSubAction, x, y, size, EditorDirector.instance.ActivePlayerID,
            !global::CrusaderDE.MainViewModel.Instance.IsMapEditorMode, constructingOnly: false, 1));
        // A held button (state 2, EditorDirector.performEditorConstantAction) is what
        // places animals; a real click on an animal tool lasts at least one held tick.
        bool hold = Core.EuropeanTools.IsAnimal(tool);
        if (hold) engineQueue.Enqueue(() => EngineInterface.PlaceMapperItem(MainControls.instance.CurrentSubAction, x, y, size, EditorDirector.instance.ActivePlayerID,
            !global::CrusaderDE.MainViewModel.Instance.IsMapEditorMode, constructingOnly: false, 2));
        engineQueue.Enqueue(() => EngineInterface.PlaceMapperItem(MainControls.instance.CurrentSubAction, x, y, size, EditorDirector.instance.ActivePlayerID,
            !global::CrusaderDE.MainViewModel.Instance.IsMapEditorMode, constructingOnly: false, 3));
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
                    Note("main menu reached; creating a disposable editor map (never saved)");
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
                    Next(3, 60, 3000); return true;
                // Screens: switch in one tick, capture in a later one (a capture
                // runs at the end of the frame it was requested in).
                case 3: Shot("01-crusader-texture-menu"); Next(4, 60, 400); return true;
                case 4: vm.HUDmain.SetupNewMEScreen(5); Next(5, 60, 1000); return true;
                case 5: Shot("02-crusader-vegetation-menu"); Next(6, 60, 400); return true;
                case 6:
                    Check("dropdown selects European through its handler", ui.SelectForTest(1) && ui.SelectedId == WorldPlacement.European, ui.SelectedId);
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
                    Check("dropdown returns to Crusader", ui.SelectForTest(0) && ui.SelectedId == Core.Identity.NativeLandscape, ui.SelectedId);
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
                    Check("dropdown selects European again", ui.SelectForTest(1) && ui.SelectedId == WorldPlacement.European, ui.SelectedId);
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
                    Check("dropdown selects European for the mirrored brushes", ui.SelectForTest(1) && ui.SelectedId == WorldPlacement.European, ui.SelectedId);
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
                    Finish(); return false;
            }
            return true;
        }
        catch (Exception error) { Fail(error.ToString()); Finish(); return false; }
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
    private void Fail(string detail) { failures++; Note("FAIL " + detail); }
    private void Shot(string name)
    {
        string path = Path.Combine(output, name + ".jpg");
        shots.Add(name);
        driver?.Capture(path, message => Note("shot " + name + " " + message));
    }

    private void Finish()
    {
        if (finished) return; finished = true;
        try { preDll?.Dispose(); spawnSubscription?.Dispose(); } catch (Exception error) { Note("cleanup: " + error.Message); }
        bool success = failures == 0 && passes > 0;
        report.Insert(0, (success ? "PASS" : "FAIL") + " passes=" + passes + " failures=" + failures + " elapsed_s=" + clock.ElapsedMilliseconds / 1000 + "\n");
        File.WriteAllText(Path.Combine(output, "result.txt"), report.ToString());
        var json = new { schema = 1, success, passes, failures, shots, unity = Application.unityVersion, batchmode = Application.isBatchMode,
            screen = Screen.width + "x" + Screen.height, clicks = world.Clicks, brushes = world.Brushes, european_ground_cells = world.GroundAccepted,
            european_trees = world.TreesAccepted, routed_tiles = world.RoutedTiles, routed_objects = world.RoutedObjects,
            feature_cells = world.FeatureCells, european_units = world.UnitsAccepted, routed_units = world.RoutedUnits,
            routed_structures = world.RoutedStructures, unmapped_structures = world.UnmappedStructures, building_records = world.BuildingRecords,
            wall_records = world.WallRecords, named = world.NamedSummary };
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
