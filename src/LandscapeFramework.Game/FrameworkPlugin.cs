using System;
using System.IO;
using System.Collections.Generic;
using System.Threading;
using System.Diagnostics;
using APIShared;
using BepInEx;
using BepInEx.Logging;
using SHCDESE.API;

namespace LandscapeFramework.Game;

[BepInPlugin(Guid, "Landscape Framework", Version)]
[BepInDependency("000shcdese", "2.14.1")]
[BepInDependency("APIShared_Serp", "0.9.2")]
public sealed class FrameworkPlugin : BaseUnityPlugin
{
    public const string Guid = "Ensrick.LandscapeFramework";
    public const string Version = "0.3.14";
    // SHCDE can destroy the entry component during startup. Runtime state and
    // callback owners therefore remain rooted independently for the process.
    private static EditorRuntime? runtime;
    private static WorldPlacement? world;
    internal static CampaignRuntime? Campaigns { get; private set; }
    internal static LocalContentService? Content { get; private set; }
    internal static EditorRuntime? Runtime => runtime;
    private void Awake()
    {
        if (runtime != null) return;
        BatchTestAudio.Startup(Environment.GetCommandLineArgs(), Logger, Initialize);
    }

    private bool Initialize(BatchTestAudio.Diagnostic target)
    {
        Content ??= new LocalContentService(Path.GetDirectoryName(Info.Location)!, Logger);
        if (!InitializeCampaigns() && target == BatchTestAudio.Diagnostic.Campaign) return false;
        bool needsWorld = target == BatchTestAudio.Diagnostic.Editor || target == BatchTestAudio.Diagnostic.World;
        if (!Config.Bind("Prototype", "EnableEditorPresentation", false,
            "Enable the experimental editor dropdown and imported GUI. Mixed painting additionally requires EnableMixedPlacement.").Value)
        {
            Logger.LogInfo("Landscape Framework editor prototype is disabled. No UI or placement hooks registered.");
            return !needsWorld;
        }
        try
        {
            bool placements = Config.Bind("Prototype", "EnableMixedPlacement", false,
                "Enable the version-guarded European terrain and oak/pine/chestnut editor adapter. Requires a rebuilt local library; owner in-game acceptance is pending.").Value;
            if (placements)
            {
                world = new WorldPlacement(() => Runtime?.SelectedId ?? Core.Identity.NativeLandscape, Logger);
                world.Register();
            }
            runtime = new EditorRuntime(Path.GetDirectoryName(Info.Location)!, Logger,
                SynchronizationContext.Current ?? throw new InvalidOperationException("Unity synchronization context unavailable."), world);
            runtime.Register();
            if (world != null) { HeadlessWorldProbe.StartIfRequested(world, Logger); EditorSelfTest.StartIfRequested(world, runtime.Ui, Logger); }
            return !needsWorld || world != null;
        }
        catch (Exception error)
        {
            Logger.LogError("Landscape Framework editor prototype could not initialize: " + error);
            return !needsWorld;
        }
    }

    private bool InitializeCampaigns()
    {
        // A repeated plugin initialization must never schedule a second diagnostic.
        if (Campaigns != null) return true;
        if (!Config.Bind("Campaigns", "EnableImportedCampaigns", false,
                "Enable progression for explicitly selected local invasion manifests.").Value) return false;
        try
        {
            string fallback = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                "Ensrick", "LandscapeFramework", "CampaignProfiles");
            string profiles = Config.Bind("Campaigns", "ProfilesDirectory", fallback,
                "Directory for campaign progress, outside the game and campaign input folders.").Value;
            var context = SynchronizationContext.Current ?? throw new InvalidOperationException("Unity synchronization context unavailable.");
            Campaigns = new CampaignRuntime(Logger, context, profiles);
#if ALE_DELIVERY_PILOT
            Campaigns.EnableDeliveryTrial(context, Config.Bind("Campaigns", "PreparedAleDeliverySha256", "",
                "Private mission8 test only. Exact lowercase SHA-256 of the locally prepared map. Empty disables it.").Value);
#endif
            if (!CampaignStartupCommand.StartIfRequested(Campaigns, Logger))
                CampaignSelfTest.StartIfRequested(Logger, profiles);
            return true;
        }
        catch (Exception error)
        {
            Logger.LogError("Imported campaigns could not initialize: " + error);
            return false;
        }
    }
}

internal sealed class EditorRuntime
{
    private readonly ManualLogSource log;
    private readonly string directory;
    private readonly SynchronizationContext unityContext;
    private readonly int unityThread;
    private readonly EditorUi ui;
    private readonly ModApiClient api;
    private readonly WorldPlacement? world;
    private bool failedPatch;
    private bool registered;
    private bool sharedPackAttempted;
    private long latestSession;
    private long nextNotification;
    private long latestAppliedNotification;
    internal EditorRuntime(string directory, ManualLogSource log, SynchronizationContext context, WorldPlacement? world)
    {
        this.directory = directory; this.log = log; unityContext = context;
        unityThread = Thread.CurrentThread.ManagedThreadId;
        api = ApiShared.ForMod(FrameworkPlugin.Guid);
        this.world = world;
        ui = new EditorUi(log, world);
    }
    internal void Register()
    {
        if (!api.TryGetMissionLifecycle(out var missions, out var diagnostic) ||
            !missions.TryRegisterObserver("editor-ui", OnMission, OnMission, OnMission, out diagnostic))
            throw new InvalidOperationException("Mission lifecycle unavailable: " + diagnostic.Reason);
        string packs = Path.Combine(directory, "Packs");
        string gameHash = PackReader.Hash(ManagedGameAssembly.InstalledFile(typeof(EngineInterface).Assembly, Paths.ManagedPath));
        if (Directory.Exists(packs))
            foreach (string packDirectory in Directory.GetDirectories(packs))
            {
                try { ui.Add(PackReader.Read(packDirectory, gameHash)); }
                catch (Exception error) { log.LogWarning("Landscape pack rejected (" + Path.GetFileName(packDirectory) + "): " + error.Message); }
            }
        GameXAMLManagerAPI.Instance.RegisterBinding(EditorXaml.Anchor, ui);
        GameAssetManagerAPI.Instance.OnTextFileAssetProcess += Patch;
        registered = true;
        log.LogInfo("Landscape editor registered. Mixed placement adapter: " + (world == null ? "disabled" : "requested; native readiness is separately guarded") + ".");
    }
    internal bool TryRegisterPack(string owner, string path, out string reason)
    {
        reason = "";
        if (!registered) { reason = "Editor presentation did not finish initialization."; return false; }
        if (Thread.CurrentThread.ManagedThreadId != unityThread) { reason = "Register editor packs on the Unity startup thread."; return false; }
        if (string.IsNullOrWhiteSpace(owner)) { reason = "An owning plugin GUID is required."; return false; }
        try
        {
            ui.Add(PackReader.Read(path, PackReader.Hash(ManagedGameAssembly.InstalledFile(typeof(EngineInterface).Assembly, Paths.ManagedPath))));
            log.LogInfo("Landscape pack registered for " + owner + ".");
            return true;
        }
        catch (Exception error) { reason = error.Message; return false; }
    }
    internal string SelectedId => ui.SelectedId;
    internal EditorUi Ui => ui;
    internal int VerifyEuropeanResourcesForProbe() => ui.VerifyPaletteResources(WorldPlacement.European);
    private void Patch(string path, ref string text)
    {
        if (failedPatch || !path.Replace('\\', '/').EndsWith("/HUD_Main.xaml", StringComparison.OrdinalIgnoreCase)) return;
        try
        {
            var clock = Stopwatch.StartNew();
            log.LogInfo("LF_UI stage=hud-pack-begin");
            if (!sharedPackAttempted)
            {
                sharedPackAttempted = true;
                try { ui.Add(PackReader.Read(FrameworkPlugin.Content!.EditorPackDirectory, PackReader.Hash(ManagedGameAssembly.InstalledFile(typeof(EngineInterface).Assembly, Paths.ManagedPath)))); }
                catch (Exception error) { log.LogWarning("Shared European editor pack unavailable: " + error.Message); }
                // Whole-editor SH1 icons, bound by command from the installed Crusader
                // HUD and the player's imported SH1:DE HUD (0.3.7).
                try
                {
                    string sh1Hud = FrameworkPlugin.Content!.ReadImportedXaml("HUD_Main");
                    var slots = EditorSkin.Bind(text, sh1Hud, key => ui.HasCrop(WorldPlacement.European, key));
                    ui.SetSkin(WorldPlacement.European, slots);
                    log.LogInfo("LF_UI stage=skin-ready slots=" + slots.Count);
                }
                catch (Exception error) { log.LogWarning("European editor skin unavailable: " + error.Message); }
            }
            text = EditorXaml.Inject(text);
            log.LogInfo("LF_UI stage=hud-pack-ready elapsed_ms=" + clock.ElapsedMilliseconds);
        }
        catch (Exception error) { failedPatch = true; log.LogError("Landscape editor anchor failed: " + error.Message); }
    }
    private void OnMission(MissionLifecycleNotification notification)
    {
        bool visible = notification.Kind == MissionLifecycleKind.Start && notification.Context.IsEditor;
        long session = notification.Context.SessionId;
        long sequence = Interlocked.Increment(ref nextNotification);
        Action apply = () => {
            try
            {
                if (session < latestSession || sequence < latestAppliedNotification) return;
                latestSession = session;
                latestAppliedNotification = sequence;
                world?.SetMission(notification.Kind == MissionLifecycleKind.Start, notification.Context.IsEditor);
                ui.SetEditor(visible);
            }
            catch (Exception error) { log.LogError("Landscape editor lifecycle failed: " + error.Message); }
        };
        if (Thread.CurrentThread.ManagedThreadId == unityThread) apply();
        else unityContext.Post(_ => apply(), null);
    }
}

/// <summary>
/// Startup-only, Unity-thread consumer API. Pack authors retain their own content
/// and plugin ownership. Registration supplies presentation, not placement support.
/// </summary>
public static class LandscapeFrameworkApi
{
    /// <summary>Unity loading thread only, after Steam is ready. Categories:
    /// graphics, map, music, audio, video, data; null returns all IDs. These are
    /// catalog entries: resolve each ID to verify its file before loading it.
    /// Imported SH1 maps and raw audio may still require conversion.</summary>
    public static bool TryGetSh1DeAssetIds(string ownerGuid, string? category, out IReadOnlyList<string> ids, out string reason)
    {
        ids = Array.Empty<string>(); reason = "";
        if (string.IsNullOrWhiteSpace(ownerGuid)) { reason = "An owning plugin GUID is required."; return false; }
        try
        {
            var content = FrameworkPlugin.Content ?? throw new InvalidOperationException("Landscape Framework has not initialized.");
            ids = content.ListIds(category); return true;
        }
        catch (Exception error) { reason = error.Message; return false; }
    }
    /// <summary>Unity loading thread only. No exceptions escape; missing resources
    /// and unavailable Steam licences return a diagnostic. Hashes are checked per
    /// call; retain loaded resources instead of calling this from a render loop.</summary>
    public static bool TryResolveSh1DeAsset(string ownerGuid, string assetId, out ImportedResource? resource, out string reason)
    {
        resource = null; reason = "";
        if (string.IsNullOrWhiteSpace(ownerGuid)) { reason = "An owning plugin GUID is required."; return false; }
        try
        {
            var content = FrameworkPlugin.Content ?? throw new InvalidOperationException("Landscape Framework has not initialized.");
            resource = content.Resolve(assetId); return true;
        }
        catch (Exception error) { reason = error.Message; return false; }
    }
    public static string SelectedLandscape => FrameworkPlugin.Runtime?.SelectedId ?? Core.Identity.NativeLandscape;
    public static bool TryRegisterEditorPack(string ownerGuid, string packDirectory, out string reason)
    {
        var runtime = FrameworkPlugin.Runtime;
        if (runtime == null) { reason = "Editor presentation is disabled or not initialized."; return false; }
        return runtime.TryRegisterPack(ownerGuid, packDirectory, out reason);
    }
}
