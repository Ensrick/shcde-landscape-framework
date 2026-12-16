using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.Json;
using APIShared;
using BepInEx;
using BepInEx.Logging;
using CrusaderDE;
using LandscapeFramework.Core;
using UnityEngine;

namespace LandscapeFramework.Game;

/// <summary>
/// Dormant, runner-owned diagnostic of the real imported-campaign entry path.
/// No command flag means no registration, polling, file access or game object.
/// It neither creates outcomes nor writes campaign progress itself.
/// </summary>
internal sealed class CampaignSelfTest
{
    private const string Flag = CampaignStartupArguments.VerificationFlag;
    private const string StockRestartFlag = "--landscape-campaign-stock-restart";
    private const double MaximumSeconds = 180;
    private const double StartupCommandSeconds = 10;
    private static bool scheduled;
    private readonly ManualLogSource log;
    private readonly string manifest, profile, expectedMission, expectedOutcome, result, profiles;
    private readonly Stopwatch clock = Stopwatch.StartNew();
    private readonly List<string> notes = new();
    private string phase = "front-end", manifestHash = "", selectedMapHash = "";
    private string[] beforeCompleted = Array.Empty<string>(), afterCompleted = Array.Empty<string>();
    private bool beforePresent, afterPresent, briefingObserved, continueUsed, finished, introSkipUsed;
    private long? profileReadbackSession;
    private bool startupCommandObserved;
    private readonly bool verifyStockRestart;
    private bool restartConfirmationUsed, restartBriefingObserved, restartContinueUsed, restartAdopted, restartVerified;
    private long firstSession, restartSession, restartedFromSession;
    private Guid firstAttempt, restartAttempt;
    private int firstOutcome, restartOutcome;
    private double nextFrontEndObservation;
    private string frontEndLastState = "";
    private readonly List<string> frontEndObservations = new();
    private const int MaximumCalendarSamples = 192;
    private readonly List<CalendarObservation> calendarSamples = new();
    private IMissionLifecycleCapability? calendarLifecycle;
    private GameData.Scenarios? calendarScenario;
    private double nextCalendarSample;
    private bool calendarSamplesTruncated;
    private int calendarReadFailures;

    // Diagnostic values copied from one managed-published PlayState. No packet,
    // native pointer or reusable game object is retained in a sample.
    private sealed class CalendarObservation
    {
        public double elapsed_seconds { get; }
        public string boundary { get; }
        public string phase { get; }
        public long session_id { get; }
        public int game_time { get; }
        public int month { get; }
        public int year { get; }
        public int app_mode { get; }
        public int app_sub_mode { get; }
        public int force_app_mode { get; }
        public int population { get; }
        public int housing_cap { get; }

        internal CalendarObservation(double elapsed, string boundary, string phase, long session,
            EngineInterface.PlayState state)
        {
            elapsed_seconds = elapsed; this.boundary = boundary; this.phase = phase;
            session_id = session; game_time = state.game_time; month = state.month; year = state.year;
            app_mode = state.app_mode; app_sub_mode = state.app_sub_mode; force_app_mode = state.force_app_mode;
            population = state.population; housing_cap = state.housing_cap;
        }
    }
    private long session;
    private int outcome, passes, failures;
    private GameObject? owner;

    private CampaignSelfTest(ManualLogSource log, string manifest, string profile, string mission,
        string expectedOutcome, string result, string profiles, bool verifyStockRestart)
    {
        this.log = log; this.manifest = manifest; this.profile = profile;
        expectedMission = mission; this.expectedOutcome = expectedOutcome;
        this.result = result; this.profiles = profiles; this.verifyStockRestart = verifyStockRestart;
    }

    /// <summary>
    /// Invoke once from the campaign service's Unity startup path, passing that
    /// service's exact profile directory. The explicit profile may be advanced by
    /// the production service after a real victory; use a runner-owned test profile.
    /// The Byzantine runner owns termination. A standalone batch with no
    /// runner requests exit code 2 if the diagnostic cannot start.
    /// </summary>
    internal static void StartIfRequested(ManualLogSource log, string profileDirectory)
    {
        string[] args = Environment.GetCommandLineArgs();
        if (Array.IndexOf(args, Flag) < 0) return;
        try
        {
            if (scheduled) throw new InvalidOperationException("The campaign diagnostic was already scheduled.");
            if (!BatchTestAudio.TryPrepare(args, log, "LF_CAMPAIGN_TEST")) return;
            string run = PlainDirectory(Value(args, "-byz-selftest"));
            string manifest = CanonicalPath(Value(args, Flag));
            string profile = Identifier(Value(args, "--landscape-campaign-profile"));
            string mission = Identifier(Value(args, "--landscape-campaign-mission"));
            string expected = Value(args, "--landscape-campaign-outcome");
            if (expected != "victory" && expected != "defeat")
                throw new ArgumentException("Expected outcome must be victory or defeat.");
            int restartFlag = Array.IndexOf(args, StockRestartFlag);
            bool stockRestart = restartFlag >= 0;
            if (stockRestart && (Array.LastIndexOf(args, StockRestartFlag) != restartFlag || expected != "defeat"))
                throw new ArgumentException("Stock Restart verification requires one flag and an expected defeat fixture.");
            string result = CanonicalPath(Value(args, "--landscape-campaign-result"));
            string profiles = PlainDirectory(profileDirectory);
            string output = Path.GetDirectoryName(result)!;
            if (Path.GetFileName(result) != "result.json"
                || !string.Equals(Path.GetDirectoryName(output), run, StringComparison.OrdinalIgnoreCase)
                || Overlaps(output, profiles) || Overlaps(output, Path.GetDirectoryName(manifest)!)
                || Overlaps(output, Paths.GameRootPath))
                throw new ArgumentException("Result must name result.json in a separate direct child of the runner's directory.");
            foreach (string arg in args)
            {
                if (arg.StartsWith("--landscape-campaign-", StringComparison.Ordinal)
                    && arg != "--landscape-campaign-profile" && arg != "--landscape-campaign-mission"
                    && arg != "--landscape-campaign-outcome" && arg != "--landscape-campaign-result" && arg != StockRestartFlag)
                    throw new ArgumentException("Unknown campaign diagnostic argument: " + arg);
            }
            if (Directory.Exists(output))
            {
                PlainDirectory(output);
                using var entries = Directory.EnumerateFileSystemEntries(output).GetEnumerator();
                if (entries.MoveNext()) throw new IOException("Campaign diagnostic output must be empty.");
            }
            else Directory.CreateDirectory(output);
            PlainDirectory(output);
            var context = System.Threading.SynchronizationContext.Current;
            if (context == null || context.GetType().FullName != "UnityEngine.UnitySynchronizationContext")
                throw new InvalidOperationException("Schedule campaign verification on Unity.");
            var test = new CampaignSelfTest(log, manifest, profile, mission, expected, result, profiles, stockRestart);
            scheduled = true;
            log.LogInfo("LF_CAMPAIGN_TEST stage=scheduled output=" + output + " exit=runner");
            // As with the existing editor diagnostic, wait past the startup sweep.
            context.Post(_ => context.Post(__ => test.Begin(), null), null);
        }
        catch (Exception error)
        { BatchTestAudio.Refuse(args, log, "LF_CAMPAIGN_TEST", Bounded(error.Message)); }
    }

    private void Begin()
    {
        try
        {
            // Match the existing runner/editor diagnostic: never start an intro
            // video in this explicitly requested, runner-owned batch process.
            IntroSequence.forceSkipIntro = true;
            owner = new GameObject("LandscapeFramework.CampaignDiagnostic");
            UnityEngine.Object.DontDestroyOnLoad(owner);
            owner.AddComponent<CampaignDiagnosticDriver>().StartCoroutine(GuardedRun());
        }
        catch (Exception error) { Failure(error); Finish(); }
    }

    // Catch iterator exceptions explicitly so a Unity coroutine error cannot
    // leave a missing result that looks like an indefinitely running test.
    private IEnumerator GuardedRun()
    {
        var steps = Run();
        while (true)
        {
            object? value = null;
            bool more = false;
            Exception? failure = null;
            try { more = steps.MoveNext(); if (more) value = steps.Current; }
            catch (Exception error) { failure = error; }
            if (failure != null) { Failure(failure); Finish(); yield break; }
            if (!more) { Finish(); yield break; }
            yield return value;
        }
    }

    private IEnumerator Run()
    {
        Deadline();
        var api = ApiShared.ForMod(FrameworkPlugin.Guid);
        Require(api.TryGetMissionLifecycle(out var lifecycle, out var diagnostic),
            "mission lifecycle available: " + diagnostic.Reason);
        while (!FrontEndReady() || lifecycle.Current != null)
        {
            ObserveFrontEnd(lifecycle);
            AdvanceIntro(lifecycle);
            Deadline(); yield return null;
        }
        ObserveFrontEnd(lifecycle, force: true);
        Note("front end ready");
        var files = CampaignProfileFiles.Open(manifest, profiles, Paths.GameRootPath);
        var before = files.LoadProgress(profile);
        beforePresent = before != null;
        beforeCompleted = Copy(before?.CompletedMapIds);
        var progress = new CampaignProgress(files.Definition, before);
        var map = progress.CurrentMap ?? throw new InvalidOperationException("The selected campaign is already complete.");
        Require(map.Id == expectedMission, "expected next mission selected");
        manifestHash = files.Definition.ManifestFingerprint;
        selectedMapHash = map.Sha256;
        string selectedFile;
        using (var input = files.OpenVerifiedMap(map)) selectedFile = input.Name;
        Deadline();
        phase = "startup-command";
        var runtime = FrameworkPlugin.Campaigns ?? throw new InvalidOperationException("The imported campaign service is unavailable.");
        var playArguments = new[] { "campaign-selftest", CampaignStartupArguments.ManifestFlag, manifest,
            CampaignStartupArguments.ProfileFlag, profile };
        bool? entered = null;
        double startupDeadline = clock.Elapsed.TotalSeconds + StartupCommandSeconds + 2;
        Require(CampaignStartupCommand.StartFromArguments(runtime, log, playArguments, StartupCommandSeconds,
            admitted => entered = admitted), "shared startup command recognized the explicit play options");
        while (!entered.HasValue)
        {
            if (clock.Elapsed.TotalSeconds >= startupDeadline)
                throw new InvalidOperationException("Shared startup command did not acknowledge the entry attempt in time.");
            Deadline(); yield return new WaitForSecondsRealtime(0.1f);
        }
        Require(entered == true, "shared startup command admitted the selected invasion");
        var current = lifecycle.Current;
        Require(current != null && !current.IsEditor && !current.IsSave
            && current.MapType == MissionMapType.Invasion && !string.IsNullOrEmpty(current.FilePath)
            && string.Equals(Path.GetFullPath(current.FilePath), selectedFile, StringComparison.OrdinalIgnoreCase),
            "managed invasion session matches the selected map");
        session = current!.SessionId;
        Require(session > 0, "positive mission session identity");
        startupCommandObserved = true;
        if (verifyStockRestart)
        {
            firstSession = session;
            Require(runtime.TryReadAdmittedAttempt(session, out firstAttempt, out bool active) && active,
                "first session has an active admitted campaign attempt");
        }
        var scenario = GameData.scenario ?? throw new InvalidOperationException("The loaded scenario is unavailable.");
        Require(scenario.getGameOverState() == 0, "new scenario has no prior outcome");

        phase = "briefing";
        while (!MainViewModel.Instance.Show_HUD_Briefing || !MainViewModel.Instance.BriefingFromStory)
        { SameScenario(lifecycle, scenario); Deadline(); yield return null; }
        SameScenario(lifecycle, scenario);
        Require(Director.instance.Paused, "stock opening briefing paused the simulation");
        briefingObserved = true;
        Note("stock opening briefing observed for session " + session);
        Deadline();
        SameScenario(lifecycle, scenario);
        SampleCalendar(lifecycle, scenario, force: true, boundary: "before-continue");
        MainViewModel.Instance.ButtonBriefingResume(null!);
        continueUsed = true;
        phase = "playing";
        SampleCalendar(lifecycle, scenario, force: true, boundary: "after-continue");
        while (MainViewModel.Instance.Show_HUD_Briefing || Director.instance.Paused)
        { SameScenario(lifecycle, scenario); Deadline(); yield return null; }
        SameScenario(lifecycle, scenario);
        Require(Director.instance.SimRunning, "normal briefing Continue resumed the simulation");
        while (scenario.getGameOverState() <= 0)
        {
            SameScenario(lifecycle, scenario);
            Deadline(); yield return null;
        }
        SameScenario(lifecycle, scenario);
        outcome = scenario.getGameOverState();
        SampleCalendar(lifecycle, scenario, force: true, boundary: "terminal");
        Note("actual scenario outcome " + outcome);
        phase = "profile-readback";
        // Result notification and synchronous profile commit finish on Unity;
        // observe persistence on a later frame, never write or retry it here.
        yield return null;
        Deadline();
        SameScenario(lifecycle, scenario);
        var reread = CampaignProfileFiles.Open(manifest, profiles, Paths.GameRootPath);
        Require(reread.Definition.ManifestFingerprint == manifestHash, "manifest remained byte-identical");
        var after = reread.LoadProgress(profile);
        afterPresent = after != null;
        afterCompleted = Copy(after?.CompletedMapIds);
        // Preserve the observed credit even on an unexpected result. An
        // unread profile and a missing profile must be distinguishable.
        profileReadbackSession = session;
        Require(expectedOutcome == "victory" ? outcome == 1 : outcome > 1,
            "actual scenario outcome is " + outcome + " (expected " + expectedOutcome + ")");
        if (expectedOutcome == "victory")
        {
            Require(afterPresent && afterCompleted.Length == beforeCompleted.Length + 1,
                "victory persisted exactly one additional mission");
            for (int i = 0; i < beforeCompleted.Length; i++)
                Require(afterCompleted[i] == beforeCompleted[i], "prior completed mission retained");
            Require(afterCompleted[afterCompleted.Length - 1] == expectedMission,
                "persisted advancement belongs to the expected mission");
        }
        else Require(beforePresent == afterPresent && Equal(beforeCompleted, afterCompleted),
            "defeat left persisted campaign progress unchanged");
        using (var input = reread.OpenVerifiedMap(map))
            Require(string.Equals(input.Name, selectedFile, StringComparison.OrdinalIgnoreCase), "selected map remained hash-verified");
        if (verifyStockRestart)
        {
            firstOutcome = outcome;
            Require(firstOutcome > 1, "first native defeat observed before stock retry");
            Require(runtime.TryReadAdmittedAttempt(session, out Guid defeatedAttempt, out bool firstActive)
                && !firstActive && defeatedAttempt == firstAttempt,
                "first defeat retired only its admitted campaign attempt");
            SameScenario(lifecycle, scenario);
            var vm = MainViewModel.Instance;
            var restart = vm.HUDIngameMenu.restartMapInfo;
            Require(GameData.Instance.game_type != 0 && GameData.Instance.game_type != 3
                && restart != null && restart.missionType == Enums.StartUpUIPanels.Invasion
                && restart.selectedHeader != null
                && string.Equals(Path.GetFullPath(restart.selectedHeader.filePath), selectedFile, StringComparison.OrdinalIgnoreCase),
                "stock restart owner still names this exact standalone invasion");
            Require(!vm.Show_HUD_Confirmation && !vm.Show_HUD_ConfirmationMP
                && !vm.Show_HUD_ConfirmationSM && !vm.Show_HUD_ConfirmationSands,
                "no unrelated confirmation is open before restart");
            phase = "restart-confirmation";
            vm.HUDIngameMenu.ButtonIngameMenuFunction(5);
            Require(vm.Show_HUD_Confirmation, "stock Restart opened its normal confirmation");
            // Stock popup instances share mutable callbacks. Confirm our own
            // synchronous popup before yielding to another frame/notification.
            Deadline(); SameScenario(lifecycle, scenario);
            var popup = vm.HUDConfirmationPopup ?? throw new InvalidOperationException("The stock Restart popup is unavailable.");
            var restartHeader = restart?.selectedHeader;
            Require(vm.Show_HUD_Confirmation && restartHeader != null
                && ReferenceEquals(vm.HUDIngameMenu.restartMapInfo, restart)
                && string.Equals(Path.GetFullPath(restartHeader.filePath), selectedFile, StringComparison.OrdinalIgnoreCase),
                "restart confirmation still belongs to the unchanged source session and map");
            popup.ConfirmationClicked(1);
            restartConfirmationUsed = true;
            phase = "restart-ready";
            double readyDeadline = clock.Elapsed.TotalSeconds + 30;
            while (lifecycle.Current == null)
            {
                if (clock.Elapsed.TotalSeconds >= readyDeadline)
                    throw new TimeoutException("Stock Restart did not publish a ready session within 30 seconds.");
                Deadline(); yield return null;
            }
            var next = lifecycle.Current;
            Require(next != null && next.SessionId > firstSession && next.IsRestart
                && next.RestartedFromSessionId == firstSession && !next.IsEditor && !next.IsSave
                && next.MapType == MissionMapType.Invasion && !string.IsNullOrEmpty(next.FilePath)
                && string.Equals(Path.GetFullPath(next.FilePath), selectedFile, StringComparison.OrdinalIgnoreCase),
                "stock restart produced the exact linked fresh invasion session");
            restartSession = session = next!.SessionId;
            restartedFromSession = next.RestartedFromSessionId!.Value;
            scenario = GameData.scenario ?? throw new InvalidOperationException("Restarted scenario unavailable.");
            Require(scenario.getGameOverState() == 0, "restart initialized an unresolved native scenario");
            Require(runtime.TryReadAdmittedAttempt(session, out restartAttempt, out bool restartActive)
                && restartActive && restartAttempt != Guid.Empty && restartAttempt != firstAttempt,
                "managed campaign runtime adopted the fresh restart attempt");
            restartAdopted = true;
            using (var input = reread.OpenVerifiedMap(map))
                Require(string.Equals(input.Name, selectedFile, StringComparison.OrdinalIgnoreCase),
                    "same restart map remains hash-verified");
            phase = "restart-briefing";
            while (!vm.Show_HUD_Briefing || !vm.BriefingFromStory)
            { SameScenario(lifecycle, scenario); Deadline(); yield return null; }
            SameScenario(lifecycle, scenario);
            Require(Director.instance.Paused, "stock restart briefing paused the simulation");
            restartBriefingObserved = true;
            SampleCalendar(lifecycle, scenario, force: true, boundary: "before-restart-continue");
            vm.ButtonBriefingResume(null!);
            restartContinueUsed = true;
            phase = "restart-playing";
            SampleCalendar(lifecycle, scenario, force: true, boundary: "after-restart-continue");
            while (vm.Show_HUD_Briefing || Director.instance.Paused)
            { SameScenario(lifecycle, scenario); Deadline(); yield return null; }
            SameScenario(lifecycle, scenario);
            Require(Director.instance.SimRunning, "normal restart briefing Continue resumed simulation");
            while (scenario.getGameOverState() <= 0)
            { SameScenario(lifecycle, scenario); Deadline(); yield return null; }
            SameScenario(lifecycle, scenario);
            restartOutcome = outcome = scenario.getGameOverState();
            SampleCalendar(lifecycle, scenario, force: true, boundary: "restart-terminal");
            yield return null;
            Deadline(); SameScenario(lifecycle, scenario);
            phase = "restart-profile-readback";
            var finalFiles = CampaignProfileFiles.Open(manifest, profiles, Paths.GameRootPath);
            Require(finalFiles.Definition.ManifestFingerprint == manifestHash, "restart manifest remained byte-identical");
            var finalProgress = finalFiles.LoadProgress(profile);
            afterPresent = finalProgress != null;
            afterCompleted = Copy(finalProgress?.CompletedMapIds);
            profileReadbackSession = session;
            Require(restartOutcome > 1, "second legitimate native defeat observed");
            Require(runtime.TryReadAdmittedAttempt(session, out Guid secondDefeated, out bool secondActive)
                && !secondActive && secondDefeated == restartAttempt,
                "second defeat retired the adopted restart attempt");
            Require(beforePresent == afterPresent && Equal(beforeCompleted, afterCompleted),
                "both defeats left exact durable progress and profile presence unchanged");
            using (var input = finalFiles.OpenVerifiedMap(map))
                Require(string.Equals(input.Name, selectedFile, StringComparison.OrdinalIgnoreCase),
                    "map remained hash-verified after the second defeat");
            restartVerified = true;
        }
        phase = "complete";
    }

    private void SameScenario(IMissionLifecycleCapability lifecycle, GameData.Scenarios scenario)
    {
        if (lifecycle.Current?.SessionId != session || !ReferenceEquals(scenario, GameData.scenario))
            throw new InvalidOperationException("The selected mission session or scenario is no longer current.");
        SampleCalendar(lifecycle, scenario);
    }

    private void SampleCalendar(IMissionLifecycleCapability lifecycle, GameData.Scenarios scenario,
        bool force = false, string boundary = "periodic")
    {
        calendarLifecycle = lifecycle;
        calendarScenario = scenario;
        SampleCalendar(force, boundary);
    }

    // The explicit self-test runs on Unity. Capture scalar observations at most
    // once per second, plus named boundaries, without changing game state. Missing
    // or replaced context grants no sample; telemetry failure cannot change the
    // existing launch/outcome/profile verdict. A timeout still retains prior data.
    private void SampleCalendar(bool force, string boundary)
    {
        double elapsed = clock.Elapsed.TotalSeconds;
        if (!force && elapsed < nextCalendarSample) return;
        nextCalendarSample = elapsed + 1;
        if (!force && calendarSamples.Count >= MaximumCalendarSamples)
        { calendarSamplesTruncated = true; return; }
        var lifecycle = calendarLifecycle;
        var scenario = calendarScenario;
        try
        {
            if (lifecycle == null || scenario == null || session <= 0
                || lifecycle.Current?.SessionId != session || !ReferenceEquals(scenario, GameData.scenario)) return;
            var state = GameData.Instance.lastGameState;
            if (state == null) return;
            var sample = new CalendarObservation(elapsed, boundary, phase, session, state);
            if (lifecycle.Current?.SessionId != session || !ReferenceEquals(scenario, GameData.scenario)) return;
            if (calendarSamples.Count == MaximumCalendarSamples)
            {
                // Keep the first observation and latest forced terminal/failure
                // boundary without growing the bounded report.
                calendarSamplesTruncated = true;
                calendarSamples[MaximumCalendarSamples - 1] = sample;
            }
            else calendarSamples.Add(sample);
        }
        catch { if (calendarReadFailures < MaximumCalendarSamples) calendarReadFailures++; }
    }

    private static bool FrontEndReady()
    {
        if (!MainViewModel.viewModelLoaded) return false; // Instance is a lazy constructor.
        var vm = MainViewModel.Instance;
        return vm != null && vm.HUDRoot != null && vm.HUDIngameMenu != null && vm.IngameUI != null && !vm.Show_BlackOut
            && vm.Show_Frontend && vm.Show_FrontMenus && !vm.Show_IntroSequence && FatControler.instance != null
            && FatControler.currentScene == Enums.SceneIDS.FrontEnd
            && Director.instance != null && !Director.instance.SimRunning && !Director.instance.MultiplayerGame
            && EditorDirector.instance != null && GameMap.instance != null && GameData.Instance != null
            && MapFileManager.Instance != null && MapFileManager.Instance.fileListComplete;
    }

    // First startup enters Intro and FrontEnd directly through FatControler,
    // without GoToScreen updating CurrentScreenNo. Observe the real scene and UI
    // instead; never set either to make the readiness check pass.
    private void AdvanceIntro(IMissionLifecycleCapability lifecycle)
    {
        if (introSkipUsed || lifecycle.Current != null || !MainViewModel.viewModelLoaded) return;
        var vm = MainViewModel.Instance;
        if (vm == null || vm.Intro_Sequence == null || !vm.Show_IntroSequence
            || FatControler.instance == null || FatControler.currentScene != Enums.SceneIDS.Intro
            || Director.instance == null || Director.instance.SimRunning || Director.instance.MultiplayerGame
            || spriteLoader.instance == null || !spriteLoader.instance.spritesLoaded
            || !ConfigSettings.SettingsFileExisted || vm.EnterYourNameVis) return;
        // This is the stock KeyManager intro-escape path. Existing settings are
        // required: do not create a user/avatar or dismiss first-run setup here.
        introSkipUsed = true;
        vm.Intro_Sequence.ForceStopVideo();
        // Stopping media can invoke callbacks. Do not enter another scene or
        // dismiss a newly displayed setup prompt if that changed the state.
        if (lifecycle.Current == null && FatControler.currentScene == Enums.SceneIDS.Intro
            && vm.Show_IntroSequence && !vm.EnterYourNameVis && ConfigSettings.SettingsFileExisted
            && !Director.instance.SimRunning && !Director.instance.MultiplayerGame)
            vm.Intro_Sequence.ButtonClicked(fromClick: false);
        Note("stock intro escape requested once after sprites loaded");
    }

    private void ObserveFrontEnd(IMissionLifecycleCapability lifecycle, bool force = false)
    {
        double seconds = clock.Elapsed.TotalSeconds;
        if (!force && seconds < nextFrontEndObservation) return;
        nextFrontEndObservation = seconds + 10;
        var state = new StringBuilder();
        state.Append("t=").Append(seconds.ToString("F1", System.Globalization.CultureInfo.InvariantCulture))
            .Append(" loaded=").Append(MainViewModel.viewModelLoaded)
            .Append(" scene=").Append(FatControler.currentScene)
            .Append(" controller=").Append(FatControler.instance != null)
            .Append(" session=").Append(lifecycle.Current?.SessionId ?? 0);
        // Instance lazily constructs the VM; diagnostics must not initialize it.
        if (MainViewModel.viewModelLoaded)
        {
            var vm = MainViewModel.Instance;
            state.Append(" vm=").Append(vm != null);
            if (vm != null) state.Append(" screen=").Append(vm.CurrentScreenNo)
                .Append(" hud=").Append(vm.HUDRoot != null).Append(" menu=").Append(vm.HUDIngameMenu != null)
                .Append(" ui=").Append(vm.IngameUI != null).Append(" blackout=").Append(vm.Show_BlackOut)
                .Append(" frontend=").Append(vm.Show_Frontend).Append(" menus=").Append(vm.Show_FrontMenus)
                .Append(" intro=").Append(vm.Show_IntroSequence).Append(" intro_object=").Append(vm.Intro_Sequence != null)
                .Append(" enter_name=").Append(vm.EnterYourNameVis);
        }
        state.Append(" sprites=").Append(spriteLoader.instance != null && spriteLoader.instance.spritesLoaded)
            .Append(" settings=").Append(ConfigSettings.SettingsFileExisted)
            .Append(" director=").Append(Director.instance != null);
        if (Director.instance != null) state.Append(" sim=").Append(Director.instance.SimRunning)
            .Append(" multiplayer=").Append(Director.instance.MultiplayerGame);
        state.Append(" editor=").Append(EditorDirector.instance != null).Append(" game_map=").Append(GameMap.instance != null)
            .Append(" game_data=").Append(GameData.Instance != null).Append(" file_manager=").Append(MapFileManager.Instance != null);
        if (MapFileManager.Instance != null) state.Append(" files_loaded=").Append(MapFileManager.Instance.fileListLoaded)
            .Append(" files_complete=").Append(MapFileManager.Instance.fileListComplete);
        frontEndLastState = Bounded(state.ToString());
        if (frontEndObservations.Count < 20) frontEndObservations.Add(frontEndLastState);
        log.LogInfo("LF_CAMPAIGN_TEST stage=front-end-state " + frontEndLastState);
    }

    private void Deadline()
    {
        if (clock.Elapsed.TotalSeconds > MaximumSeconds)
            throw new TimeoutException("Campaign diagnostic timed out in " + phase + ".");
    }

    private void Require(bool condition, string observation)
    {
        if (!condition) throw new InvalidOperationException(observation);
        passes++;
    }

    private void Note(string observation) { if (notes.Count < 24) notes.Add(Bounded(observation)); }
    private void Failure(Exception error)
    {
        SampleCalendar(force: true, boundary: "failure");
        failures++;
        Note(phase + ": " + error.GetType().Name + ": " + error.Message);
    }

    private void Finish()
    {
        if (finished) return;
        finished = true;
        bool success = failures == 0 && phase == "complete" && passes > 0;
        try
        {
            PlainDirectory(Path.GetDirectoryName(result)!);
            var data = new {
                schema = 1, kind = "landscape-campaign-selftest", success, passes, failures,
                shots = Array.Empty<string>(), phase, elapsed_seconds = clock.Elapsed.TotalSeconds,
                profile_id = profile, expected_mission = expectedMission, expected_outcome = expectedOutcome,
                actual_outcome = outcome, session_id = session, manifest_sha256 = manifestHash, map_sha256 = selectedMapHash,
                profile_before_present = beforePresent, profile_after_present = afterPresent,
                profile_readback_session_id = profileReadbackSession,
                completed_before = beforeCompleted, completed_after = afterCompleted, notes,
                shared_startup_command_observed = startupCommandObserved,
                stock_restart_requested = verifyStockRestart, stock_restart_verified = restartVerified,
                stock_restart_confirmation_used = restartConfirmationUsed, runtime_restart_adopted = restartAdopted,
                restart_briefing_observed = restartBriefingObserved, normal_restart_briefing_continue_used = restartContinueUsed,
                first_session_id = firstSession, restart_session_id = restartSession, restart_from_session_id = restartedFromSession,
                first_attempt_id = firstAttempt.ToString("D"), restart_attempt_id = restartAttempt.ToString("D"),
                first_outcome = firstOutcome, restart_outcome = restartOutcome,
                briefing_observed = briefingObserved, normal_briefing_continue_used = continueUsed,
                stock_intro_escape_used = introSkipUsed, front_end_last_state = frontEndLastState,
                front_end_observations = frontEndObservations,
                calendar_source = "managed-published-PlayState",
                calendar_samples = calendarSamples,
                calendar_samples_truncated = calendarSamplesTruncated,
                calendar_read_failures = calendarReadFailures,
                exit_owner = "runner", campaign_entry_outcome_and_profile_verified = success
            };
            byte[] json = JsonSerializer.SerializeToUtf8Bytes(data, new JsonSerializerOptions { WriteIndented = true });
            if (json.Length > 256 * 1024) throw new IOException("Campaign result exceeded its output budget.");
            string text = (success ? "PASS" : "FAIL") + " passes=" + passes + " failures=" + failures + "\n"
                + string.Join("\n", notes) + "\n";
            using (var report = new FileStream(Path.ChangeExtension(result, ".txt"), FileMode.CreateNew, FileAccess.Write, FileShare.Read))
            { byte[] bytes = Encoding.UTF8.GetBytes(text); report.Write(bytes, 0, bytes.Length); }
            string temporary = result + ".tmp";
            using (var output = new FileStream(temporary, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            { output.Write(json, 0, json.Length); output.Flush(flushToDisk: true); }
            File.Move(temporary, result); // no replacement of an existing runner result
            log.LogInfo("LF_CAMPAIGN_TEST stage=finished success=" + success + " passes=" + passes + " failures=" + failures + " exit=runner");
        }
        catch (Exception error) { log.LogError("LF_CAMPAIGN_TEST stage=result-failed reason=" + Bounded(error.Message)); }
        if (owner != null) UnityEngine.Object.Destroy(owner);
    }

    private static string Value(string[] args, string key)
    {
        int index = Array.IndexOf(args, key);
        if (index < 0 || index + 1 >= args.Length || Array.LastIndexOf(args, key) != index
            || args[index + 1].StartsWith("-", StringComparison.Ordinal))
            throw new ArgumentException("Supply exactly one " + key + " value.");
        return args[index + 1];
    }

    private static string Identifier(string value)
    {
        if (value.Length == 0 || value.Length > 128
            || !(value[0] >= 'a' && value[0] <= 'z' || value[0] >= 'A' && value[0] <= 'Z' || value[0] >= '0' && value[0] <= '9'))
            throw new ArgumentException("Campaign/profile IDs need an alphanumeric first character and at most 128 ASCII characters.");
        foreach (char c in value)
            if (!(c >= 'a' && c <= 'z' || c >= 'A' && c <= 'Z' || c >= '0' && c <= '9' || c == '.' || c == '_' || c == '-'))
                throw new ArgumentException("Unsupported campaign/profile ID character.");
        return value;
    }

    private static string CanonicalPath(string value)
    {
        if (string.IsNullOrWhiteSpace(value) || !Path.IsPathRooted(value)) throw new ArgumentException("Use an absolute local path.");
        string path = Path.GetFullPath(value), root = Path.GetPathRoot(path)!;
        if (path.StartsWith(@"\\", StringComparison.Ordinal) || path.Substring(root.Length).IndexOf(':') >= 0
            || !string.Equals(path, value.Replace('/', Path.DirectorySeparatorChar), StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException("Use a canonical local path without traversal or alternate streams.");
        return path;
    }

    private static string PlainDirectory(string value)
    {
        string path = CanonicalPath(value);
        for (string? part = path; part != null; part = Path.GetDirectoryName(part))
            if ((File.GetAttributes(part) & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != FileAttributes.Directory)
                throw new IOException("Campaign diagnostic directories must be ordinary existing directories.");
        return path;
    }

    private static bool Overlaps(string left, string right)
    {
        left = Path.GetFullPath(left).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
        right = Path.GetFullPath(right).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
        return left.StartsWith(right, StringComparison.OrdinalIgnoreCase) || right.StartsWith(left, StringComparison.OrdinalIgnoreCase);
    }

    private static string[] Copy(IReadOnlyList<string>? ids)
    { if (ids == null) return Array.Empty<string>(); var result = new string[ids.Count]; for (int i = 0; i < result.Length; i++) result[i] = ids[i]; return result; }
    private static bool Equal(string[] left, string[] right)
    { if (left.Length != right.Length) return false; for (int i = 0; i < left.Length; i++) if (left[i] != right[i]) return false; return true; }
    private static string Bounded(string value) => value.Length <= 2048 ? value : value.Substring(0, 2048);
}

internal sealed class CampaignDiagnosticDriver : MonoBehaviour { }
