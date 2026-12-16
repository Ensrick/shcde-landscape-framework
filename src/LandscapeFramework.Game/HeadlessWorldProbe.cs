using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text.Json;
using BepInEx.Logging;
using UnityEngine;

namespace LandscapeFramework.Game;

// Explicit diagnostic CLI, inert during ordinary play. Uses the real Unity
// loader without opening maps, simulating input or changing editor selection.
internal sealed class HeadlessWorldProbe
{
    private readonly WorldPlacement world;
    private readonly ManualLogSource log;
    private readonly string output;
    private readonly Stopwatch clock = Stopwatch.StartNew();
    private long nextReport;
    private bool requested, finished;
    private int guiResources;
    private long guiMilliseconds;
    private byte[] before = Array.Empty<byte>();
    private HeadlessWorldProbe(WorldPlacement world, ManualLogSource log, string output)
    { this.world = world; this.log = log; this.output = output; }
    internal static void StartIfRequested(WorldPlacement world, ManualLogSource log)
    {
        string[] args = Environment.GetCommandLineArgs();
        int index = Array.IndexOf(args, LaunchFlags.VerifyWorld);
        if (index < 0) return;
        if (!BatchTestAudio.TryPrepare(args, log, "LF_PROBE")) return;
        try { Schedule(world, log, args, index); }
        catch (Exception error) { BatchTestAudio.Refuse(args, log, "LF_PROBE", error.Message); }
    }
    private static void Schedule(WorldPlacement world, ManualLogSource log, string[] args, int index)
    {
        if (index + 1 >= args.Length || !Path.IsPathRooted(args[index + 1]))
            throw new InvalidOperationException("World verification requires a fresh absolute JSON output path.");
        string output = Path.GetFullPath(args[index + 1]);
        if (File.Exists(output) || Directory.Exists(output) || !Directory.Exists(Path.GetDirectoryName(output)))
            throw new IOException("World verification output must be a fresh file in an existing directory.");
        var probe = new HeadlessWorldProbe(world, log, output);
        // The game's startup sweep destroys newly created scene components,
        // including the BepInEx shells. Create this test owner after that sweep.
        var context = System.Threading.SynchronizationContext.Current ?? throw new InvalidOperationException("Unity synchronization context unavailable.");
        context.Post(_ => context.Post(__ => {
            try
            {
                log.LogInfo("LF_PROBE stage=start");
                LandscapeLoadDriver.Begin(probe.Tick, () => probe.Finish(false, "Probe owner stopped."));
            }
            catch (Exception error) { probe.Finish(false, error.ToString()); }
        }, null), null);
        log.LogInfo("LF_PROBE stage=scheduled batchmode=true output=" + output);
    }
    private bool Tick()
    {
        try
        {
            if (clock.ElapsedMilliseconds > 150000) { Finish(false, "Timed out waiting for native sprite readiness or world loading."); return false; }
            if (clock.ElapsedMilliseconds >= nextReport)
            {
                nextReport = clock.ElapsedMilliseconds + 5000;
                log.LogInfo("LF_PROBE stage=waiting requested=" + requested + " hooks=" + world.Ready + " sprites=" + (spriteLoader.instance != null && spriteLoader.instance.spritesLoaded) + " elapsed_ms=" + clock.ElapsedMilliseconds);
            }
            if (!requested)
            {
                if (spriteLoader.instance == null || !spriteLoader.instance.spritesLoaded) return true;
                string? denial = SteamContentAccess.Denial(); if (denial != null) { Finish(false, denial); return false; }
                before = world.DiagnosticIdentities(); requested = true;
                world.Prepare(); return true;
            }
            if (world.Loading) return true;
            if (!world.Prepare()) throw new InvalidOperationException("World loading did not publish a completed candidate.");
            string selection = LandscapeFrameworkApi.SelectedLandscape;
            var guiClock = Stopwatch.StartNew();
            guiResources = FrameworkPlugin.Runtime!.VerifyEuropeanResourcesForProbe();
            guiMilliseconds = guiClock.ElapsedMilliseconds;
            if (selection != LandscapeFrameworkApi.SelectedLandscape) throw new InvalidOperationException("Resource verification changed the editor selection.");
            if (!before.SequenceEqual(world.DiagnosticIdentities())) throw new InvalidOperationException("Resource preparation changed saved landscape identities.");
            Finish(true, "Real Unity world preparation, cached request and Noesis icon resource loading passed; map painting/GUI interaction not exercised.");
            return false;
        }
        catch (Exception error) { Finish(false, error.ToString()); return false; }
    }
    private void Finish(bool success, string detail)
    {
        if (finished) return;
        finished = true;
        // A failed CreateNew must not leave a silent process running forever.
        try { WriteResult(success, detail); }
        catch (Exception error)
        {
            success = false;
            log.LogError("LF_PROBE stage=result-failed reason=" + error.Message);
        }
        Application.Quit(success ? 0 : 1);
    }
    private void WriteResult(bool success, string detail)
    {
        var result = new { schema = 1, success, detail, batchmode = Application.isBatchMode,
            unity = Application.unityVersion, elapsed_ms = clock.ElapsedMilliseconds,
            native_hooks_ready = world.Ready, frames = world.PreparedFrames, slices = world.PreparationSlices,
            max_slice_ms = world.PreparationMaximumSlice, identities_preserved = success,
            gui_resources = guiResources, gui_resources_ms = guiMilliseconds,
            gui_or_map_painting_verified = false };
        using (var file = new FileStream(output, FileMode.CreateNew, FileAccess.Write, FileShare.Read))
        { byte[] bytes = System.Text.Encoding.UTF8.GetBytes(JsonSerializer.Serialize(result, new JsonSerializerOptions { WriteIndented = true }) + "\n"); file.Write(bytes, 0, bytes.Length); }
        log.LogInfo("LF_PROBE stage=finished success=" + success + " detail=" + detail);
    }
}
