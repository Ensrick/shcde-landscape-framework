using System;
using System.IO;
using System.Threading;
using BepInEx;
using CrusaderDE;

namespace LandscapeFramework.Game;

/// <summary>
/// Enters the pinned game's ordinary standalone Invasion flow, including its
/// briefing. This is an internal game adapter, not a campaign/progression API.
/// </summary>
internal sealed class CampaignInvasionLauncher
{
    private readonly SynchronizationContext unityContext;
    private readonly int unityThread;
    private bool starting;

    /// <summary>Construct once on the Unity startup thread; retain with the caller.</summary>
    internal CampaignInvasionLauncher(SynchronizationContext context)
    {
        if (context == null || !ReferenceEquals(context, SynchronizationContext.Current)
            || context.GetType().FullName != "UnityEngine.UnitySynchronizationContext")
            throw new InvalidOperationException("Create the invasion launcher on the Unity synchronization context.");
        unityContext = context;
        unityThread = Thread.CurrentThread.ManagedThreadId;
    }

    /// <summary>
    /// Call synchronously on that Unity thread, from the ready front end only.
    /// The caller must verify and retain the selected converted map and its hash
    /// for this load and subsequent stock restart/save operations. No alternate
    /// path or built-in mission ID is selected. This new standalone request uses
    /// the stock Normal difficulty default without changing global settings, and
    /// does not automatically resume the briefing. True means the stock load completed and started its
    /// simulation; mission observation and gameplay verification belong to callers.
    /// A failure after scene entry is reported without attempting unsafe rollback.
    /// </summary>
    internal bool TryStart(string fullMapPath, out string diagnostic)
    {
        diagnostic = "";
        if (Thread.CurrentThread.ManagedThreadId != unityThread
            || !ReferenceEquals(SynchronizationContext.Current, unityContext))
        { diagnostic = "Start the invasion on the captured Unity thread."; return false; }
        if (starting)
        { diagnostic = "An invasion start is already in progress."; return false; }

        bool entered = false;
        starting = true;
        try
        {
            if (PackReader.Hash(ManagedGameAssembly.InstalledFile(typeof(EngineInterface).Assembly, Paths.ManagedPath))
                != WorldPlacement.ManagedHash)
                throw new InvalidOperationException("Unsupported managed game build; no invasion was started.");
            RequireFrontEnd();
            string path = CheckedMapPath(fullMapPath);
            // Keep the exact input protected against writes/replacement through
            // header parsing and the synchronous stock native load. This does not
            // replace the caller's content qualification or longer-lived retention.
            using var input = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read);
            if (input.Length < 35000 || input.Length > 9000000)
                throw new InvalidOperationException("The selected map is outside the pinned header reader's size range.");
            var header = MapFileManager.Instance.GetFileInfoFromFileName(path, path, 0);
            if (header == null || header.headerID != -2 || header.missionMap || header.mapType == 1
                || header.scnMissionType != (int)Enums.GameModes.INVASION || header.scnMissionSiegeOrInvasion != 1)
                throw new InvalidOperationException("Select a verified converted standalone Crusader invasion map.");
            if (!string.Equals(CheckedMapPath(header.filePath), path, StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("The map header did not retain the selected absolute path.");
            if (header.utf8MissionText == null)
                throw new InvalidOperationException("The map has no initialized mission-text header.");
            RequireFrontEnd();

            var restart = new HUD_IngameMenu.RestartMapInfo
            {
                missionType = Enums.StartUpUIPanels.Invasion,
                difficulty = Enums.GameDifficulty.DIFFICULTY_NORMAL,
                selectedHeader = header
            };
            var vm = MainViewModel.Instance;
            // FRONT_StandaloneMission.ButtonClicked("Play") establishes these
            // same restart owners around PreStartMapMission, then calls StartMap.
            // StartMap owns native load, mission text, postLoading and the stock
            // PostStartMapMission briefing. Do not reproduce those operations.
            entered = true;
            vm.PreStartMapMission();
            vm.HUDIngameMenu.restartMapInfo = restart;
            vm.HUDIngameMenu.restartSkirmishMapInfo = null;
            vm.HUDIngameMenu.restartMPInfo = null;
            FRONT_StandaloneMission.StartMap(restart);
            if (!Director.instance.SimRunning)
                throw new InvalidOperationException("The stock invasion loader did not start a simulation.");
            diagnostic = "The selected standalone invasion loaded; the stock briefing remains in control.";
            return true;
        }
        catch (Exception error)
        {
            diagnostic = (entered ? "Invasion entry failed after the stock scene transition; no rollback was attempted: "
                : "Invasion entry refused before scene transition: ") + error.Message;
            return false;
        }
        finally { starting = false; }
    }

    internal bool ReadyForStartup() => !starting && Thread.CurrentThread.ManagedThreadId == unityThread
        && ReferenceEquals(SynchronizationContext.Current, unityContext) && FrontEndFailure() == null;

    private static void RequireFrontEnd()
    {
        string? failure = FrontEndFailure();
        if (failure != null) throw new InvalidOperationException(failure);
    }

    private static string? FrontEndFailure()
    {
        // Instance lazily constructs the view model: refuse before touching it
        // when the real game has not completed UI initialization.
        if (!MainViewModel.viewModelLoaded)
            return "The game view model is not initialized.";
        var vm = MainViewModel.Instance;
        // Stock IntroSequence.EndVideo enters FrontEnd through FatControler
        // directly; CurrentScreenNo is not updated on that legitimate path.
        if (vm == null || vm.HUDRoot == null
            || vm.HUDIngameMenu == null || vm.IngameUI == null || FatControler.instance == null
            || FatControler.currentScene != Enums.SceneIDS.FrontEnd
            || !vm.Show_Frontend || !vm.Show_FrontMenus || vm.Show_IntroSequence || vm.Show_BlackOut
            || Director.instance == null || Director.instance.SimRunning || Director.instance.MultiplayerGame
            || EditorDirector.instance == null || GameMap.instance == null || GameData.Instance == null
            || MapFileManager.Instance == null || !MapFileManager.Instance.fileListComplete)
            return "The standalone front end is not ready, or a simulation/transition is active.";
        return null;
    }

    private static string CheckedMapPath(string fullMapPath)
    {
        if (string.IsNullOrWhiteSpace(fullMapPath) || !Path.IsPathRooted(fullMapPath))
            throw new ArgumentException("Supply the exact absolute path of the verified converted map.");
        string path = Path.GetFullPath(fullMapPath);
        string root = Path.GetPathRoot(path);
        if (path.StartsWith(@"\\", StringComparison.Ordinal) || string.IsNullOrEmpty(root)
            || path.Substring(root.Length).IndexOf(':') >= 0
            || !string.Equals(path, fullMapPath.Replace('/', Path.DirectorySeparatorChar), StringComparison.OrdinalIgnoreCase)
            || !string.Equals(Path.GetExtension(path), ".map", StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException("Select a canonical local .map path without alternate streams or traversal.");
        if ((File.GetAttributes(path) & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != 0)
            throw new IOException("The selected map must be an ordinary file.");
        for (var parent = new DirectoryInfo(Path.GetDirectoryName(path)!); parent != null; parent = parent.Parent)
            if ((parent.Attributes & FileAttributes.ReparsePoint) != 0)
                throw new IOException("The selected map must not traverse a linked directory.");
        return path;
    }
}
