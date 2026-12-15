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
/// "-batchmode --landscape-verify-editor &lt;absolute empty folder&gt;" (tools/verify_editor_ingame.ps1).
/// It opens a disposable editor map (never saved), selects landscapes through the
/// real dropdown handler and tools through the real tool buttons, and issues clicks
/// on the engine thread at the point the game issues them
/// (EditorDirector.preDLLCallActions). Checks and screenshots go to the folder.
/// </summary>
internal sealed class EditorSelfTest
{
    private const string Flag = "--landscape-verify-editor";
    private const string ActiveToolEnvironment = "LF_VERIFY_ACTIVE_TOOL_SWITCH";
    private const string RockEnvironment = "LF_VERIFY_ROCK_REPAINT";
    private const string RockSaveEnvironment = "LF_VERIFY_ROCK_SAVE_RELOAD";
    // The maintained L1 runner writes END and owns the process exit.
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
    private bool verifyActiveToolSwitch, activeToolSwitchComplete;
    private int activeToolAction, activeToolSubAction, activeToolX, activeToolY, activeToolBoundaryFailures;
    private int activeToolClicksBefore, activeToolBrushesBefore, activeToolAcceptedBefore;
    private string activeToolBoundaryDetail = "";
    private readonly string[] activeToolIdentities = new string[3], activeToolFrames = new string[3];

    private readonly byte[] activeToolSoil = new byte[3];
    private bool verifyRockRepaint, rockRepaintComplete;
    private IDisposable? rockSubscription;
    private readonly int[] rockX = new int[4], rockY = new int[4];
    private readonly List<RockSample[]> rockReadbacks = new();
    private RockSample[]? pendingRockReadback, savedRockReadback;
    private bool pendingRockReadbackComplete, verifyRockSaveReload, rockMapSaved, rockMapSentinel, rockMapReloaded, rockMapHeaderPrepared;
    private string rockMapPath = "", rockMapHash = "", rockReloadGate = "not-observed";
    private int rockReloadGateReports;
    private readonly ConcurrentQueue<string> rockBrushPosts = new();
    private int rockBrushPostCount, rockCallX, rockCallY;
    private string rockPhase = "not-requested";

    private sealed class RockSample
    {
        public string Phase { get; set; } = "";
        public string Cell { get; set; } = "";
        public int X { get; set; }
        public int Y { get; set; }
        public int TileId { get; set; }
        public int[] Layers { get; set; } = new int[5]; // gfx, logic, logic2, macro, height
        public bool ImpassableEdge { get; set; }
        public bool HasStone { get; set; }
        public string Identity { get; set; } = "";
        public string Frame { get; set; } = "";
        public string NativeSprite { get; set; } = "";
        public string MirrorSprite { get; set; } = "";
        public string EuropeanSprite { get; set; } = "";
        public bool MirrorIsNative { get; set; }
        public bool MirrorIsEuropean { get; set; }
        public bool PhysicalDataChanged { get; set; }
    }

    private EditorSelfTest(WorldPlacement world, EditorUi ui, ManualLogSource log, string output)
    { this.world = world; this.ui = ui; this.log = log; this.output = output; }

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
        string? mode = Environment.GetEnvironmentVariable(ActiveToolEnvironment);
        if (!string.IsNullOrEmpty(mode) && mode != "1") { Refuse(log, ActiveToolEnvironment + " must be exactly 1 when set"); return; }
        bool activeToolSwitch = mode == "1";
        string? rockMode = Environment.GetEnvironmentVariable(RockEnvironment);
        if (!string.IsNullOrEmpty(rockMode) && rockMode != "1") { Refuse(log, RockEnvironment + " must be exactly 1 when set"); return; }
        bool rockRepaint = rockMode == "1";
        string? rockSaveMode = Environment.GetEnvironmentVariable(RockSaveEnvironment);
        if (!string.IsNullOrEmpty(rockSaveMode) && rockSaveMode != "1") { Refuse(log, RockSaveEnvironment + " must be exactly 1 when set"); return; }
        bool rockSaveReload = rockSaveMode == "1";
        if (rockSaveReload && !rockRepaint) { Refuse(log, "rock save/reload requires rock repaint mode"); return; }
        if (activeToolSwitch && rockRepaint) { Refuse(log, "focused verification modes are mutually exclusive"); return; }
        if (activeToolSwitch || rockRepaint)
        {
            int runner = Array.IndexOf(args, "-byz-selftest");
            if (!RunnerOwnsExit || runner + 1 >= args.Length || !Path.IsPathRooted(args[runner + 1]) ||
                !string.Equals(output, Path.GetFullPath(Path.Combine(args[runner + 1], "lf-out")), StringComparison.OrdinalIgnoreCase))
            { Refuse(log, "active-tool verification requires the runner's own <run>/lf-out folder"); return; }
        }
        var test = new EditorSelfTest(world, ui, log, output) { verifyActiveToolSwitch = activeToolSwitch, verifyRockRepaint = rockRepaint, verifyRockSaveReload = rockSaveReload };
        log.LogInfo("LF_TEST stage=scheduled output=" + output + " exit=" + (RunnerOwnsExit ? "runner" : "self"));
        var context = System.Threading.SynchronizationContext.Current ?? throw new InvalidOperationException("Unity synchronization context unavailable.");
        // The game's startup sweep destroys new scene objects; start after it.
        context.Post(_ => context.Post(__ => test.Begin(), null), null);
    }

    private void Begin()
    {
        try
        {
            global::CrusaderDE.IntroSequence.forceSkipIntro = true;
            preDll = new Hook(typeof(EditorDirector).GetMethod(nameof(EditorDirector.preDLLCallActions))!, new PreDllHook(PreDll));
            spawnSubscription = BuildingR3EventHooks.OnBuildingSpawn.Observable.Subscribe(e => { if (e.Phase == EventHookPhase.Post && e.ReturnValue > 0) System.Threading.Interlocked.Increment(ref buildings); });
            if (verifyRockRepaint)
                rockSubscription = MapEditorR3EventHooks.OnSetTileType.Observable.Subscribe(e => {
                    if (e.Phase != EventHookPhase.Post) return;
                    int ordinal = System.Threading.Interlocked.Increment(ref rockBrushPostCount);
                    if (ordinal <= 128)
                        rockBrushPosts.Enqueue("ordinal=" + ordinal + " phase=" + rockPhase +
                            " command=" + ((Enums.eMappers)MainControls.instance.CurrentSubAction) + " requested=" + rockCallX + "," + rockCallY +
                            " brush=" + e.BrushSize + " centerTileId=" + e.CenterTileId + " centerY=" + e.CenterTileY +
                            " TileProperty=0x" + ((uint)e.TileProperty).ToString("X8") + " TileType=" + e.TileType + " ReturnValue=" + e.ReturnValue);
                });
            var owner = new GameObject("LandscapeFramework.SelfTest");
            UnityEngine.Object.DontDestroyOnLoad(owner);
            driver = owner.AddComponent<SelfTestDriver>();
            driver.Tick = Tick;
            Note("START Landscape Framework editor self-test " + typeof(EditorSelfTest).Assembly.GetName().Version);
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

    private void Click(string tool, int x, int y, int size, bool guardActiveTool = false)
    {
        // Same arguments as EditorDirector.preDLLCallActions case 1 (press) and
        // case 3 (release) for CurrentAction 3, the action every MAPPER tool sets.
        engineQueue.Enqueue(() => {
            if (guardActiveTool && !ActiveToolAtEngineCall()) return;
            if (verifyRockRepaint) { rockCallX = x; rockCallY = y; }
            EngineInterface.PlaceMapperItem(MainControls.instance.CurrentSubAction, x, y, size, EditorDirector.instance.ActivePlayerID,
                !global::CrusaderDE.MainViewModel.Instance.IsMapEditorMode, constructingOnly: false, 1);
        });
        // A held button (state 2, EditorDirector.performEditorConstantAction) is what
        // places animals; a real click on an animal tool lasts at least one held tick.
        bool hold = Core.EuropeanTools.IsAnimal(tool);
        if (hold) engineQueue.Enqueue(() => {
            if (guardActiveTool && !ActiveToolAtEngineCall()) return;
            if (verifyRockRepaint) { rockCallX = x; rockCallY = y; }
            EngineInterface.PlaceMapperItem(MainControls.instance.CurrentSubAction, x, y, size, EditorDirector.instance.ActivePlayerID,
                !global::CrusaderDE.MainViewModel.Instance.IsMapEditorMode, constructingOnly: false, 2);
        });
        engineQueue.Enqueue(() => {
            if (guardActiveTool && !ActiveToolAtEngineCall()) return;
            if (verifyRockRepaint) { rockCallX = x; rockCallY = y; }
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

    private bool Tick()
    {
        if (finished) return false;
        try
        {
            long now = clock.ElapsedMilliseconds;
            if (now > 900_000) throw new TimeoutException("whole run over 900 s");
            if (now > stageDeadline) throw new TimeoutException("stage " + stage + " timed out" +
                (stage == 316 ? "; last reload observations: " + rockReloadGate : ""));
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
                    Next(verifyRockRepaint ? 300 : verifyActiveToolSwitch ? 200 : 3, 60, 3000); return true;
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
                case 55:
                    Finish(); return false;
                case 200:
                    activeToolX = centreX - 6; activeToolY = centreY - 1;
                    if (activeToolX < 1 || activeToolY < 1 || activeToolX >= Core.PlacementState.Extent || activeToolY >= Core.PlacementState.Extent ||
                        world.StructureIdAt(activeToolX, activeToolY) != 0 || world.GroundAt(activeToolX, activeToolY) != Core.Identity.NativeLandscape)
                        throw new InvalidOperationException("active-tool target must be an unoccupied native cell in the fresh map");
                    SelectActiveToolLandscape(WorldPlacement.European);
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
                    SelectActiveToolLandscape(Core.Identity.NativeLandscape);
                    Next(202, 60, 400); return true;
                case 202:
                    if (!CheckActiveToolState("after European to Crusader selection")) { Finish(); return false; }
                    PaintActiveTool(1);
                    Next(203, 60, 500); return true;
                case 203:
                    if (!CheckActiveToolPaint(1, Core.Identity.NativeLandscape)) { Finish(); return false; }
                    SelectActiveToolLandscape(WorldPlacement.European);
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
                // First isolate warm rendering/repaint from the separate first-load art issue.
                // No palette toggle or forced refresh is allowed before the initial readback.
                case 300:
                    if (!world.NamedReady) return true;
                    rockX[0] = centreX - 6; rockY[0] = centreY - 1; // ROCKY target
                    rockX[1] = centreX + 3; rockY[1] = centreY - 1; // BOULDERS target
                    rockX[2] = centreX - 9; rockY[2] = centreY - 1; // untouched adjacent ROCKY
                    rockX[3] = centreX - 9; rockY[3] = centreY + 2; // untouched native ground
                    for (int cell = 0; cell < 4; cell++)
                        if (!GameTileManagerAPI.Instance.IsTileInsideMapBounds(rockX[cell], rockY[cell]) ||
                            world.StructureIdAt(rockX[cell], rockY[cell]) != 0 || world.GroundAt(rockX[cell], rockY[cell]) != Core.Identity.NativeLandscape)
                            throw new InvalidOperationException("rock fixture needs fresh unoccupied in-map native cells");
                    SelectActiveToolLandscape(WorldPlacement.European);
                    SelectRockTool("MAPPER_ROCKY"); rockPhase = "seed-rocky";
                    Click("MAPPER_ROCKY", rockX[2], rockY[2], 1, guardActiveTool: true);
                    Click("MAPPER_ROCKY", rockX[0], rockY[0], 1, guardActiveTool: true);
                    Next(301, 60, 400); return true;
                case 301:
                    SelectRockTool("MAPPER_BOULDERS"); rockPhase = "seed-boulders";
                    Click("MAPPER_BOULDERS", rockX[1], rockY[1], 1, guardActiveTool: true);
                    QueueRockReadback("initial-before-switch"); Next(302, 60, 600); return true;
                case 302:
                    CompleteRockReadback();
                    CheckRockSurface(0, WorldPlacement.European, 56);
                    CheckRockSurface(1, WorldPlacement.European, 12);
                    CheckRockSurface(2, WorldPlacement.European, 56);
                    Check("rock fixture native empty control remains native", pendingRockReadback![3].Identity == Core.Identity.NativeLandscape && pendingRockReadback[3].MirrorIsNative, "");
                    // The following calls deliberately keep each rock brush active.
                    SelectRockTool("MAPPER_ROCKY");
                    SelectActiveToolLandscape(Core.Identity.NativeLandscape);
                    QueueRockReadback("rocky-palette-only"); Next(303, 60, 400); return true;
                case 303:
                    CompleteRockReadback(); CheckRockPaletteOnly();
                    PaintRockTarget(0, "MAPPER_ROCKY");
                    QueueRockReadback("rocky-native-repaint"); Next(304, 60, 600); return true;
                case 304:
                    CompleteRockReadback(); CheckRockSurface(0, Core.Identity.NativeLandscape, 56); CheckRockUntouched(0);
                    SelectActiveToolLandscape(WorldPlacement.European);
                    Next(305, 60, 400); return true;
                case 305:
                    PaintRockTarget(0, "MAPPER_ROCKY");
                    QueueRockReadback("rocky-european-repaint"); Next(306, 60, 600); return true;
                case 306:
                    CompleteRockReadback(); CheckRockSurface(0, WorldPlacement.European, 56); CheckRockUntouched(0);
                    SelectRockTool("MAPPER_BOULDERS");
                    SelectActiveToolLandscape(Core.Identity.NativeLandscape);
                    QueueRockReadback("boulders-palette-only"); Next(307, 60, 400); return true;
                case 307:
                    CompleteRockReadback(); CheckRockPaletteOnly();
                    PaintRockTarget(1, "MAPPER_BOULDERS");
                    QueueRockReadback("boulders-native-repaint"); Next(308, 60, 600); return true;
                case 308:
                    CompleteRockReadback(); CheckRockSurface(1, Core.Identity.NativeLandscape, 12); CheckRockUntouched(1);
                    SelectActiveToolLandscape(WorldPlacement.European);
                    Next(309, 60, 400); return true;
                case 309:
                    PaintRockTarget(1, "MAPPER_BOULDERS");
                    QueueRockReadback("boulders-european-repaint"); Next(310, 60, 600); return true;
                case 310:
                    CompleteRockReadback(); CheckRockSurface(1, WorldPlacement.European, 12); CheckRockUntouched(1);
                    Check("rock native tool state is retained at all queued calls", activeToolBoundaryFailures == 0, activeToolBoundaryDetail);
                    Check("rock fixture observed bounded real native brush Post contexts", rockBrushPostCount > 0 && rockBrushPostCount <= 128, "posts=" + rockBrushPostCount);
                    rockRepaintComplete = failures == 0;
                    Shot("19-rock-repaint");
                    if (!rockRepaintComplete || !verifyRockSaveReload) { Finish(); return false; }
                    rockRepaintComplete = false;
                    // Save a mixed map: Rocky European, Boulders native.
                    SelectActiveToolLandscape(Core.Identity.NativeLandscape);
                    Next(311, 60, 400); return true;
                case 311:
                    PaintRockTarget(1, "MAPPER_BOULDERS");
                    QueueRockReadback("save-mixed-palettes"); Next(312, 60, 600); return true;
                case 312:
                    CompleteRockReadback(); CheckRockSurface(0, WorldPlacement.European, 56);
                    CheckRockSurface(1, Core.Identity.NativeLandscape, 12); CheckRockUntouched(1);
                    if (failures != 0) { Finish(); return false; }
                    savedRockReadback = pendingRockReadback;
                    Director.instance.SetPausedState(true);
                    Next(313, 30, 600); return true;
                case 313:
                    if (!Director.instance.Paused) return true;
                    SaveRockMap();
                    Director.instance.SetPausedState(false);
                    // A post-save native sentinel prevents retained metadata from
                    // masquerading as successful restoration of European Rocky.
                    SelectRockTool("MAPPER_ROCKY");
                    PaintRockTarget(0, "MAPPER_ROCKY");
                    QueueRockReadback("post-save-native-sentinel"); Next(314, 60, 600); return true;
                case 314:
                    CompleteRockReadback(); CheckRockSurface(0, Core.Identity.NativeLandscape, 56); CheckRockUntouched(0);
                    rockMapSentinel = pendingRockReadback![0].Identity == Core.Identity.NativeLandscape && pendingRockReadback[0].MirrorIsNative;
                    if (failures != 0 || !rockMapSentinel) { Finish(); return false; }
                    Director.instance.SetPausedState(false);
                    EditorDirector.instance.stopGameSim();
                    Next(315, 30, 300); return true;
                case 315:
                    if (Director.instance.SimRunning) return true;
                    ValidateRockMapPath();
                    if (PackReader.Hash(rockMapPath) != rockMapHash) throw new IOException("rock map changed before reload");
                    var rockHeader = MapFileManager.Instance.GetFileInfoFromFileName(rockMapPath.ToLowerInvariant().Replace('/', '\\'), rockMapPath, 0, false);
                    if (rockHeader == null || !rockHeader.isMapEditable() || rockHeader.utf8MissionText == null ||
                        !string.Equals(Path.GetFullPath(rockHeader.filePath), rockMapPath, StringComparison.OrdinalIgnoreCase))
                        throw new InvalidOperationException("stock header reader refused the owned rock map");
                    GameData.Instance.SetMissionTextFromHeader(rockHeader); rockMapHeaderPrepared = true;
                    vm.InitNewScene(Enums.SceneIDS.MapEditor);
                    if (!EditorDirector.instance.loadMapIntoEditor(rockHeader.filePath, rockHeader.standAlone_filename))
                        throw new InvalidOperationException("stock editor refused the owned rock map");
                    Next(316, 30, 1000); return true;
                case 316:
                    string reloadGate = "sim=" + Director.instance.SimRunning + " paused=" + Director.instance.Paused +
                        " vmEditor=" + vm.IsMapEditorMode + " uiEditor=" + ui.Editor + " ready=" + world.Ready +
                        " records=" + world.TerrainRecords + " selected=" + ui.SelectedId +
                        " P=" + world.GroundAt(rockX[0], rockY[0]) + "/" + world.TileFrameAt(rockX[0], rockY[0]) +
                        " mirror=" + RockReloadMirror(0) +
                        " Q=" + world.GroundAt(rockX[1], rockY[1]) + "/" + world.TileFrameAt(rockX[1], rockY[1]) +
                        " mirror=" + RockReloadMirror(1);
                    if (reloadGate != rockReloadGate)
                    {
                        rockReloadGate = reloadGate;
                        if (rockReloadGateReports++ < 12) Note("rock reload readiness " + reloadGate);
                    }
                    // Readiness is independent of the result we intend to verify.
                    // Wrong restored identities must be captured and FAIL at 317,
                    // rather than remaining hidden in a success-shaped wait predicate.
                    if (!Director.instance.SimRunning || !vm.IsMapEditorMode || !ui.Editor || !world.Ready) return true;
                    Director.instance.SetPausedState(false);
                    QueueRockReadback("stock-save-reloaded"); Next(317, 60, 800); return true;
                case 317:
                    CompleteRockReadback(); CheckRockSurface(0, WorldPlacement.European, 56);
                    CheckRockSurface(1, Core.Identity.NativeLandscape, 12); CheckRockSurface(2, WorldPlacement.European, 56);
                    var reloaded = pendingRockReadback!;
                    for (int cell = 0; cell < 4; cell++)
                        Check("rock save/reload preserves semantic topology and palette routing at " + reloaded[cell].Cell,
                            SameSavedRockSemantics(savedRockReadback![cell], reloaded[cell]),
                            "saved gfx/macro/frame=" + savedRockReadback![cell].Layers[0] + "/" + savedRockReadback[cell].Layers[3] + "/" + savedRockReadback[cell].Frame +
                            "; reopened=" + reloaded[cell].Layers[0] + "/" + reloaded[cell].Layers[3] + "/" + reloaded[cell].Frame +
                            "; saved/reopened mirror=" + savedRockReadback[cell].MirrorSprite + "/" + reloaded[cell].MirrorSprite);
                    Check("rock reload reads the unchanged owned saved file", PackReader.Hash(rockMapPath) == rockMapHash, rockMapHash);
                    rockMapReloaded = failures == 0; rockRepaintComplete = rockMapReloaded;
                    Shot("20-rock-save-reloaded"); Finish(); return false;
            }
            return true;
        }
        catch (Exception error) { Fail(error.ToString()); Finish(); return false; }
    }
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
        ReadActiveToolSoil(index);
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
        bool terrain = activeToolSoil[index] == 0x10 && IsActiveToolGrass(activeToolFrames[index]);
        Check("active-tool phase " + index + " accepts grass with " + expected + " identity without brush reselection", accepted,
            "at=" + activeToolX + "," + activeToolY + ", identity=" + activeToolIdentities[index] +
            ", click/brush/European-cell deltas=" + (world.Clicks - activeToolClicksBefore) + "/" + (world.Brushes - activeToolBrushesBefore) + "/" +
            (world.GroundAccepted - activeToolAcceptedBefore) + "; " + activeToolBoundaryDetail);
        Check("active-tool phase " + index + " retains native grass terrain", terrain,
            activeToolFrames[index] + ", soil=0x" + activeToolSoil[index].ToString("X2"));
        return accepted && terrain && CheckActiveToolState("after paint " + index);
    }

    private void SelectActiveToolLandscape(string id)
    {
        // This legacy adapter exposes only the stock native/European index seam.
        // Verify the ID after the real dropdown handler; never treat its label as identity.
        int index = id == WorldPlacement.European ? 1 : id == Core.Identity.NativeLandscape ? 0 : -1;
        bool selected = index >= 0 && ui.SelectForTest(index) && ui.SelectedId == id;
        Check("active-tool dropdown selects " + id, selected, ui.SelectedId);
        if (!selected) throw new InvalidOperationException("active-tool landscape selection was refused");
    }

    private void ReadActiveToolSoil(int index)
    {
        engineQueue.Enqueue(() => {
            var tiles = GameTileManagerAPI.Instance;
            activeToolSoil[index] = tiles.GetLogic2Layer()[tiles.GetTileId(activeToolX, activeToolY)];
        });
        engineQueued++;
    }

    private static bool IsActiveToolGrass(string frame)
    {
        int slash = frame.IndexOf('/');
        return slash > 0 && int.TryParse(frame.Substring(0, slash), out int group) && group == 55 &&
            int.TryParse(frame.Substring(slash + 1), out int image) && image >= 457 && image <= 608;
    }

    private void SelectRockTool(string command)
    {
        if (!SelectTool(command)) throw new InvalidOperationException("native rock command was refused");
        activeToolAction = MainControls.instance.CurrentAction; activeToolSubAction = MainControls.instance.CurrentSubAction;
        if (activeToolAction != 3) throw new InvalidOperationException("rock tool did not enter native terrain action");
    }

    private void PaintRockTarget(int cell, string command)
    {
        bool same = MainControls.instance.CurrentAction == activeToolAction && MainControls.instance.CurrentSubAction == activeToolSubAction;
        Check("rock brush remains active across palette switch for " + command, same,
            "action=" + MainControls.instance.CurrentAction + ", sub=" + MainControls.instance.CurrentSubAction);
        if (!same) throw new InvalidOperationException("rock fixture refuses to dispatch a changed native tool");
        Click(command, rockX[cell], rockY[cell], 1, guardActiveTool: true);
    }

    private void QueueRockReadback(string phase)
    {
        rockPhase = phase;
        var rows = new RockSample[4];
        string[] names = { "rocky-target", "boulders-target", "untouched-rocky", "untouched-native" };
        for (int i = 0; i < rows.Length; i++) rows[i] = new RockSample { Phase = phase, Cell = names[i], X = rockX[i], Y = rockY[i] };
        pendingRockReadback = rows; pendingRockReadbackComplete = false;
        // Feature watches sample four engine ticks. Let those complete before
        // reading the same genuine native layers, without requesting a redraw.
        for (int i = 0; i < 5; i++) { engineQueue.Enqueue(() => { }); engineQueued++; }
        engineQueue.Enqueue(() => {
            var tiles = GameTileManagerAPI.Instance;
            var gfx = tiles.GetGfxLayer(); var logic = tiles.GetLogicLayer(); var logic2 = tiles.GetLogic2Layer();
            var macro = tiles.GetMacroLayer(); var height = tiles.GetHeightLayer();
            foreach (var row in rows)
            {
                int id = tiles.GetTileId(row.X, row.Y); row.TileId = id;
                row.Layers = new[] { (int)gfx[id], (int)logic[id], (int)logic2[id], (int)macro[id], (int)height[id] };
                row.ImpassableEdge = tiles.HasTilePropertyFlag(id, global::SHCDESE.Interop.Enums.TilePropertyFlag.ImpassableEdge);
                row.HasStone = tiles.HasTilePropertyFlag(id, global::SHCDESE.Interop.Enums.TilePropertyFlag.HasStone);
            }
            pendingRockReadbackComplete = true;
        });
        engineQueued++;
    }

    private void CompleteRockReadback()
    {
        var rows = pendingRockReadback ?? throw new InvalidOperationException("rock readback was not queued");
        if (!pendingRockReadbackComplete) throw new InvalidOperationException("native rock readback failed; default values are not observations");
        foreach (var row in rows)
        {
            row.Identity = world.GroundAt(row.X, row.Y); row.Frame = world.TileFrameAt(row.X, row.Y);
            GameMap.instance.mapGameTileToTilemapCoord(row.X, row.Y, out int tx, out int ty);
            var tile = GameMap.instance.getMapTile(tx, ty);
            if (tile == null || tile.gameMapX != row.X || tile.gameMapY != row.Y) throw new InvalidOperationException("rock drawn cell lookup disagrees");
            var native = tile.tileImage; var mirror = tile.mirrorTileImage;
            row.NativeSprite = native?.name ?? ""; row.MirrorSprite = mirror?.name ?? "";
            string[] frame = row.Frame.Split(' ')[0].Split('/');
            Sprite? european = frame.Length == 2 && int.TryParse(frame[0], out int group) && int.TryParse(frame[1], out int image)
                ? world.FrameSprite(group, image) : null;
            // Named families use the production source-sprite lookup when no
            // direct native group/frame mapping exists.
            if (european == null && native != null) european = world.FrameSprite(native);
            row.EuropeanSprite = european?.name ?? "";
            row.MirrorIsNative = native != null && mirror == native;
            row.MirrorIsEuropean = european != null && mirror == european;
            if (rockReadbacks.Count > 0)
            {
                var old = rockReadbacks[rockReadbacks.Count - 1].Single(x => x.Cell == row.Cell);
                row.PhysicalDataChanged = !old.Layers.SequenceEqual(row.Layers) || old.Frame != row.Frame ||
                    old.ImpassableEdge != row.ImpassableEdge || old.HasStone != row.HasStone;
            }
            Note("rock readback " + row.Phase + " " + row.Cell + " at=" + row.X + "," + row.Y + " tile=" + row.TileId +
                " layers=" + string.Join(",", row.Layers) + " flags=" + row.ImpassableEdge + "/" + row.HasStone +
                " identity=" + row.Identity + " frame=" + row.Frame + " mirror=" + row.MirrorSprite + " physicalChanged=" + row.PhysicalDataChanged);
        }
        rockReadbacks.Add(rows);
    }

    private void CheckRockSurface(int cell, string expected, int group)
    {
        var row = pendingRockReadback![cell];
        bool solid = row.Frame.StartsWith(group + "/", StringComparison.Ordinal) && (group == 56 ? row.ImpassableEdge : row.HasStone);
        Check("rock " + row.Phase + " has a validated solid native footprint at " + row.Cell, solid, row.Frame + " flags=" + row.ImpassableEdge + "/" + row.HasStone);
        Check("rock " + row.Phase + " records requested palette at " + row.Cell, row.Identity == expected, row.Identity);
        Check("rock " + row.Phase + " displays requested palette at " + row.Cell,
            expected == WorldPlacement.European ? row.MirrorIsEuropean : row.MirrorIsNative,
            "native=" + row.NativeSprite + "; mirror=" + row.MirrorSprite + "; European=" + row.EuropeanSprite);
        // A same-type native no-op is reported as such, not called an accepted
        // write. The identity/render assertions express the user's repaint contract.
    }

    private static bool SameRockCell(RockSample a, RockSample b) => a.TileId == b.TileId && a.Layers.SequenceEqual(b.Layers) &&
        a.Frame == b.Frame && a.Identity == b.Identity && a.MirrorSprite == b.MirrorSprite &&
        a.ImpassableEdge == b.ImpassableEdge && a.HasStone == b.HasStone;

    // Save/reload preserves placement identity and semantic terrain, not the
    // raw variant chosen by the native renderer. Record both GFX/macro values
    // above; their observed changes alone do not prove stock normalization.
    // Same-session strokes and untouched controls still use SameRockCell.
    private static bool SameSavedRockSemantics(RockSample a, RockSample b)
    {
        int slashA = a.Frame.IndexOf('/'), slashB = b.Frame.IndexOf('/');
        if (slashA <= 0 || slashB <= 0 || !int.TryParse(a.Frame.Substring(0, slashA), out int groupA) ||
            !int.TryParse(b.Frame.Substring(0, slashB), out int groupB)) return false;
        return a.Cell == b.Cell && a.X == b.X && a.Y == b.Y && a.TileId == b.TileId &&
            a.Layers.Length == 5 && b.Layers.Length == 5 &&
            a.Layers[1] == b.Layers[1] && a.Layers[2] == b.Layers[2] && a.Layers[4] == b.Layers[4] &&
            a.ImpassableEdge == b.ImpassableEdge && a.HasStone == b.HasStone &&
            groupA == groupB && (a.Layers[0] >> 16) == groupA && (b.Layers[0] >> 16) == groupB &&
            a.Identity == b.Identity && DisplaysSavedPalette(a) && DisplaysSavedPalette(b);
    }

    private static bool DisplaysSavedPalette(RockSample row) => row.Identity == WorldPlacement.European
        ? row.MirrorIsEuropean && !string.IsNullOrEmpty(row.EuropeanSprite) && row.MirrorSprite == row.EuropeanSprite
        : row.Identity == Core.Identity.NativeLandscape && row.MirrorIsNative &&
            !string.IsNullOrEmpty(row.NativeSprite) && row.MirrorSprite == row.NativeSprite;

    private void CheckRockPaletteOnly()
    {
        var before = rockReadbacks[rockReadbacks.Count - 2]; var after = pendingRockReadback!;
        Check("rock palette selection alone changes no existing cell identity, native data or displayed sprite", before.Zip(after, SameRockCell).All(x => x), rockPhase);
    }

    private void CheckRockUntouched(int edited)
    {
        var before = rockReadbacks[rockReadbacks.Count - 2]; var after = pendingRockReadback!;
        for (int i = 0; i < 4; i++)
            if (i != edited) Check("rock " + rockPhase + " preserves outside-footprint " + after[i].Cell, SameRockCell(before[i], after[i]),
                "at=" + after[i].X + "," + after[i].Y + " identity=" + after[i].Identity + " mirror=" + after[i].MirrorSprite);
    }

    private string RockReloadMirror(int cell)
    {
        // Diagnostics only: an unavailable/stale tile never counts as a valid
        // readback. CompleteRockReadback still requires its exact coordinate.
        try
        {
            var map = GameMap.instance; if (map == null) return "<no map>";
            map.mapGameTileToTilemapCoord(rockX[cell], rockY[cell], out int tx, out int ty);
            var tile = map.getMapTile(tx, ty);
            if (tile == null || tile.gameMapX != rockX[cell] || tile.gameMapY != rockY[cell]) return "<no matching tile>";
            return tile.mirrorTileImage?.name ?? "<none>";
        }
        catch (Exception error) { return "<diagnostic unavailable: " + error.GetType().Name + ">"; }
    }

    private void ValidateRockMapPath()
    {
        string run = Path.GetDirectoryName(output) ?? throw new IOException("rock output lacks a runner parent");
        string evidence = Path.GetDirectoryName(run) ?? throw new IOException("rock runner lacks an evidence parent");
        if (!string.Equals(Path.GetFullPath(output), Path.GetFullPath(Path.Combine(run, "lf-out")), StringComparison.OrdinalIgnoreCase))
            throw new IOException("rock output is not the runner's lf-out");
        string current = File.Exists(rockMapPath) ? rockMapPath : output;
        while (true)
        {
            if ((File.GetAttributes(current) & FileAttributes.ReparsePoint) != 0) throw new IOException("reparse rock output refused");
            if (string.Equals(Path.GetFullPath(current), Path.GetFullPath(evidence), StringComparison.OrdinalIgnoreCase)) break;
            current = Path.GetDirectoryName(current) ?? throw new IOException("rock output escaped evidence root");
        }
    }

    private void SaveRockMap()
    {
        rockMapPath = Path.GetFullPath(Path.Combine(output, "rock-repaint.map"));
        ValidateRockMapPath();
        if (File.Exists(rockMapPath)) throw new IOException("rock map output must be fresh");
        DateTime started = DateTime.UtcNow;
        EngineInterface.GameAction(Enums.GameActionCommand.Set_AI_Patrolling, 1, 1);
        EditorDirector.instance.SaveSaveGameOrMap(rockMapPath, Path.GetFileName(rockMapPath), false, false, true);
        var file = new FileInfo(rockMapPath);
        if (!file.Exists || file.Length == 0 || file.LastWriteTimeUtc < started.AddSeconds(-2)) throw new IOException("stock editor wrote no fresh rock map");
        var header = MapFileManager.Instance.GetFileInfoFromFileName(rockMapPath.ToLowerInvariant().Replace('/', '\\'), rockMapPath, 0, false);
        if (header == null) throw new InvalidOperationException("stock header reader refused the saved rock map");
        rockMapHash = PackReader.Hash(rockMapPath); rockMapSaved = true;
        Check("rock map saved only inside the runner output and parsed by the stock reader", true, file.Length + " bytes sha256=" + rockMapHash);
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
    private void Shot(string name)
    {
        string path = Path.Combine(output, name + ".jpg");
        shots.Add(name);
        driver?.Capture(path, message => Note("shot " + name + " " + message));
    }

    private void Finish()
    {
        if (finished) return; finished = true;
        try { preDll?.Dispose(); spawnSubscription?.Dispose(); rockSubscription?.Dispose(); } catch (Exception error) { Note("cleanup: " + error.Message); }
        if (verifyRockRepaint) foreach (string post in rockBrushPosts) Note("rock brush Post " + post);
        bool success = failures == 0 && passes > 0;
        report.Insert(0, (success ? "PASS" : "FAIL") + " passes=" + passes + " failures=" + failures + " elapsed_s=" + clock.ElapsedMilliseconds / 1000 + "\n");
        File.WriteAllText(Path.Combine(output, "result.txt"), report.ToString());
        var json = new { schema = 1, success, passes, failures, shots, unity = Application.unityVersion, batchmode = Application.isBatchMode,
            screen = Screen.width + "x" + Screen.height, clicks = world.Clicks, brushes = world.Brushes, european_ground_cells = world.GroundAccepted,
            european_trees = world.TreesAccepted, routed_tiles = world.RoutedTiles, routed_objects = world.RoutedObjects,
            feature_cells = world.FeatureCells, european_units = world.UnitsAccepted, routed_units = world.RoutedUnits,
            routed_structures = world.RoutedStructures, unmapped_structures = world.UnmappedStructures, building_records = world.BuildingRecords,
            wall_records = world.WallRecords, named = world.NamedSummary,
            active_tool_switch = new { requested = verifyActiveToolSwitch, complete = activeToolSwitchComplete,
                x = activeToolX, y = activeToolY, action = activeToolAction, subaction = activeToolSubAction,
                identities = activeToolIdentities, native_frames = activeToolFrames,
                engine_boundary_failures = activeToolBoundaryFailures, engine_boundary_detail = activeToolBoundaryDetail },
            rock_repaint = new { requested = verifyRockRepaint, complete = rockRepaintComplete, phase = rockPhase,
                layer_order = new[] { "gfx", "logic", "logic2", "macro", "height" }, readbacks = rockReadbacks,
                brush_post_count = rockBrushPostCount, brush_posts = rockBrushPosts.ToArray(),
                engine_boundary_failures = activeToolBoundaryFailures, engine_boundary_detail = activeToolBoundaryDetail,
                native_per_cell_acceptance_claimed = false, first_load_readiness_qualified = false,
                save_reload = new { requested = verifyRockSaveReload, saved = rockMapSaved, native_sentinel = rockMapSentinel,
                    stock_header_prepared = rockMapHeaderPrepared, reloaded = rockMapReloaded, map_path = rockMapPath, map_sha256 = rockMapHash,
                    last_reload_gate = rockReloadGate } } };
        File.WriteAllText(Path.Combine(output, "result.json"), JsonSerializer.Serialize(json, new JsonSerializerOptions { WriteIndented = true }) + "\n");
        log.LogInfo("LF_TEST stage=finished success=" + success + " passes=" + passes + " failures=" + failures);
        if (RunnerOwnsExit) return; // results are written; the runner waits for declared shots and writes END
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
