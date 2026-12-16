using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Threading;
using LandscapeFramework.Game;

internal static class Program
{
    private static int assertions;
    private static void Check(bool value, string message) { if (!value) throw new Exception(message); assertions++; }
    private static void Until(Func<bool> condition)
    { if (!SpinWait.SpinUntil(condition, 5000)) throw new TimeoutException("Offline harness timed out."); }
    private static void Queues()
    {
        using var entered = new ManualResetEventSlim(); using var release = new ManualResetEventSlim();
        IEnumerable<int> Slow()
        { entered.Set(); release.Wait(); yield return 1; }
        using (var job = new BackgroundLoad<int>(Slow))
        {
            Check(entered.Wait(5000), "Producer did not start");
            var clock = Stopwatch.StartNew(); job.Pump(_ => throw new Exception("No data should be ready"));
            Check(clock.ElapsedMilliseconds < 100 && job.Consumed == 0 && !job.Complete, "UI pump blocked on file worker");
            release.Set(); Until(() => job.Pending == 1);
            int thread = Thread.CurrentThread.ManagedThreadId;
            job.Pump(_ => Check(Thread.CurrentThread.ManagedThreadId == thread, "Consumer thread changed"));
            Until(() => job.Complete); Check(job.Consumed == 1 && job.Failure == null, "Successful load did not finish");
        }
        IEnumerable<int> Many() { for (int i = 0; i < 100; i++) yield return i; }
        using (var job = new BackgroundLoad<int>(Many, 2))
        {
            Until(() => job.Pending == 2); Check(job.Pending == 2, "Read-ahead queue is unbounded");
            job.Pump(_ => Thread.Sleep(8), maximumItems: 4, milliseconds: 3);
            Check(job.Consumed == 1, "Frame time budget did not stop further image work");
            job.Pump(_ => { }, maximumItems: 1, milliseconds: 100);
            Check(job.Consumed == 2, "Frame item cap was ignored");
        }
        using var stopped = new ManualResetEventSlim();
        IEnumerable<int> Cancelled()
        { try { for (int i = 0; i < 100; i++) yield return i; } finally { stopped.Set(); } }
        var cancelled = new BackgroundLoad<int>(Cancelled, 1); Until(() => cancelled.Pending == 1);
        cancelled.Dispose(); cancelled.Dispose();
        Check(stopped.Wait(5000), "Cancellation did not release a blocked producer");
        IEnumerable<int> Broken() { yield return 7; throw new IOException("original synthetic read failure"); }
        using (var broken = new BackgroundLoad<int>(Broken))
        {
            Until(() => { broken.Pump(_ => { }); return broken.Complete; });
            Check(broken.Consumed == 1 && broken.Failure is IOException, "Producer failure was hidden");
        }
    }
    // Exercise launch gating and the listener readback. Only the external
    // playback meter can check the actual game process on a Windows host.
    private static void BatchAudio()
    {
        var log = new BepInEx.Logging.ManualLogSource();
        string[] quiet = { "game", "-batchmode", "-nosound" };
        float original = UnityEngine.AudioListener.volume;
        bool Allowed(string[] args) => BatchTestAudio.TryPrepare(args, log, "probe");
        Check(!Allowed(quiet) && UnityEngine.Application.ExitCode == null, "Interactive game accepted a batch request or quit");
        UnityEngine.Application.isBatchMode = true;
        Check(!Allowed(new[] { "game", "-batchmode", "-nosound-extra" }) && UnityEngine.Application.ExitCode == 2,
            "Standalone batch without the exact switch failed to stop");
        UnityEngine.Application.ExitCode = null;
        Check(UnityEngine.AudioListener.volume == original && log.Last == null, "Refused launch changed audio or reported success");
        UnityEngine.AudioListener.IgnoreWrites = true;
        Check(!Allowed(new[] { "game", "-batchmode", "-nosound", "-byz-selftest", "run" }) &&
            UnityEngine.Application.ExitCode == null && log.Last == null && log.Errors == 3,
            "Listener readback failure was accepted or interrupted the runner");
        UnityEngine.AudioListener.IgnoreWrites = false;
        UnityEngine.AudioListener.Unavailable = true;
        Check(!Allowed(quiet) && UnityEngine.Application.ExitCode == 2 && log.Last == null &&
            UnityEngine.AudioListener.volume == original, "Unavailable listener left an unattended batch running");
        UnityEngine.AudioListener.Unavailable = false;
        UnityEngine.Application.ExitCode = null;
        Check(Allowed(quiet) && UnityEngine.AudioListener.volume == 0 && log.Last != null &&
            UnityEngine.Application.ExitCode == null, "Batch listener was not silenced and logged");
        BatchTestAudio.Refuse(quiet, log, "probe", "Invalid output");
        Check(UnityEngine.Application.ExitCode == 2, "Setup failure after mute left a standalone batch running");
        UnityEngine.Application.ExitCode = null;
        UnityEngine.AudioListener.volume = original;
        UnityEngine.Application.isBatchMode = false;
    }

    private static void DiagnosticStartup()
    {
        var log = new BepInEx.Logging.ManualLogSource();
        float original = UnityEngine.AudioListener.volume;
        bool entered = false;
        bool Initialize(BatchTestAudio.Diagnostic target) { entered = true; return true; }
        string[] Args(params string[] options) => new[] { "game", "-batchmode", "-nosound" }.Concat(options).ToArray();
        BatchTestAudio.Startup(Args(LaunchFlags.VerifyCampaign), log, Initialize);
        Check(!entered && UnityEngine.Application.ExitCode == null && UnityEngine.AudioListener.volume == original,
            "Interactive diagnostic changed audio, scheduled work or quit");
        UnityEngine.Application.isBatchMode = true;
        BatchTestAudio.Startup(Args(LaunchFlags.Campaign, "manifest.json", LaunchFlags.Profile, "local"), log, Initialize);
        Check(entered && UnityEngine.AudioListener.volume == original && UnityEngine.Application.ExitCode == null,
            "Ordinary campaign startup was treated as a diagnostic");
        foreach (var conflict in new[] { LaunchFlags.VerifyWorld, LaunchFlags.VerifyEditor, LaunchFlags.VerifyCampaign,
                                         LaunchFlags.Profile, LaunchFlags.Campaign + "=manifest.json" })
        {
            entered = false;
            UnityEngine.AudioListener.volume = original;
            UnityEngine.Application.ExitCode = null;
            BatchTestAudio.Startup(Args(LaunchFlags.VerifyEditor, conflict), log, Initialize);
            Check(!entered && UnityEngine.Application.ExitCode == 2 && UnityEngine.AudioListener.volume == 0,
                "Conflicting or repeated options allowed startup");
        }
        foreach (string flag in new[] { LaunchFlags.VerifyEditor, LaunchFlags.VerifyWorld, LaunchFlags.VerifyCampaign })
        {
            UnityEngine.AudioListener.volume = original;
            UnityEngine.Application.ExitCode = null;
            bool quietWhenInitializing = false;
            BatchTestAudio.Startup(Args(flag), log, target =>
            {
                quietWhenInitializing = UnityEngine.AudioListener.volume == 0;
                return false; // Feature disabled
            });
            Check(quietWhenInitializing && UnityEngine.Application.ExitCode == 2 && log.Last == null,
                "Disabled diagnostic made it past startup or reported that scheduling was ready");
        }
        UnityEngine.Application.ExitCode = null;
        int errors = log.Errors;
        BatchTestAudio.Startup(Args(LaunchFlags.VerifyCampaign, "-byz-selftest", "run"), log,
            _ => throw new IOException("Configuration unavailable"));
        Check(UnityEngine.Application.ExitCode == null && log.Errors == errors + 1,
            "Early exception bypassed refusal or interrupted the runner");
        BatchTestAudio.Startup(Args(LaunchFlags.VerifyWorld), log, target =>
        {
            UnityEngine.AudioListener.volume = original; // Simulate a mixer reset during initialization.
            return target == BatchTestAudio.Diagnostic.World && BatchTestAudio.TryPrepare(Args(), log, "probe");
        });
        Check(UnityEngine.Application.ExitCode == null && log.Last != null && UnityEngine.AudioListener.volume == 0,
            "Listener was not rechecked at scheduling");
        UnityEngine.AudioListener.volume = original;
        UnityEngine.Application.isBatchMode = false;
    }
    public static int Main(string[] args)
    {
        UnityEngine.Object.ThreadId = Thread.CurrentThread.ManagedThreadId;
        BatchAudio();
        DiagnosticStartup();
        Queues();
        if (args.Length == 4 && args[0] == "--library" && args[2] == "--report") ActualLibrary(args[1], args[3]);
        else if (args.Length != 0) throw new ArgumentException("Use --library POINTER --report FRESH.json");
        Console.WriteLine($"World loading contracts passed: {assertions} assertions. Offline stand-ins; no game/GUI launched.");
        return 0;
    }
    private static void ActualLibrary(string pointer, string report)
    {
        if (File.Exists(report)) throw new IOException("Choose a new evidence file.");
        var clock = Stopwatch.StartNew(); var library = new ContentLibrary(() => null); library.Open(pointer);
        long metadata = clock.ElapsedMilliseconds;
        var read = library.CreateImageReader();
        string editor = library.EditorPackDirectory!;
        using (var world = JsonDocument.Parse(File.ReadAllText(Path.Combine(editor, "world.json"))))
            foreach (var row in world.RootElement.GetProperty("resources").EnumerateArray()) spriteLoader.instance.GetSprite(row.GetProperty("native_name").GetString()!);
        int baseline = UnityEngine.Object.Live;
        const string gameHash = "bc8b6a395f01d48557db413600c8dd8d1fdfd3abdf97bfbbb68a3c56b04fd789";
        clock.Restart(); var serialData = new WorldArtData();
        using (var serial = new EuropeanWorldArt())
        {
            foreach (var row in serialData.Read(editor, library.WorldDefinitionHash!, gameHash, read)) serial.Add(row);
            serial.Complete(serialData.Commands);
            Check(serial.For(55, 1) != null && serial.For(70, 0) != null, "Actual ground/tree coverage absent");
        }
        long serialMilliseconds = clock.ElapsedMilliseconds;
        Check(UnityEngine.Object.Live == baseline, "Serial path leaked candidate objects");
        var events = new List<string>();
        clock.Restart();
        using var loading = new WorldArtLoad(editor, library.WorldDefinitionHash!, gameHash, read, events.Add);
        long requestMilliseconds = clock.ElapsedMilliseconds;
        Check(loading.Result == null, "A partial candidate was published at request time");
        var slices = new List<double>();
        while (true)
        {
            var slice = Stopwatch.StartNew(); bool keep = loading.Pump(); slices.Add(slice.Elapsed.TotalMilliseconds);
            if (!keep) break;
            if (loading.Result != null) throw new Exception("A partially loaded candidate escaped");
            Thread.Sleep(1); // Harness frame boundary; the product uses Unity Update.
        }
        Check(loading.Failure == null && loading.Result != null && loading.Count == serialData.Total, "Actual world load failed");
        Check(events.Any(e => e.StartsWith("LF_LOAD stage=world-start")) && events.Any(e => e.StartsWith("LF_LOAD stage=world-ready")), "Diagnostic lifecycle incomplete");
        Check(loading.Result!.For(55, 1) != null && loading.Result.Commands.Contains("MAPPER_GRASS"), "Completed mappings not published");
        int decoded = UnityEngine.ImageConversion.Decoded;
        Check(!loading.Pump() && UnityEngine.ImageConversion.Decoded == decoded, "Completed load repeated decode work");
        loading.Result.Dispose(); Check(UnityEngine.Object.Live == baseline, "Completed objects did not release");
        int calls = 0;
        (ImportedResource, byte[]) Fail(string id) { if (++calls == 3) throw new IOException("original synthetic injected read failure"); return read(id); }
        using var failed = new WorldArtLoad(editor, library.WorldDefinitionHash!, gameHash, Fail, _ => { });
        Until(() => !failed.Pump());
        Check(failed.Result == null && failed.Failure != null && UnityEngine.Object.Live == baseline, "Partial failure leaked/published graphics");
        using var pending = new WorldArtLoad(editor, library.WorldDefinitionHash!, gameHash, read, _ => { });
        pending.Dispose(); pending.Dispose();
        Check(pending.Result == null && UnityEngine.Object.Live == baseline, "Cancellation leaked/published graphics");
        slices.Sort();
        File.WriteAllText(report, JsonSerializer.Serialize(new {
            schema = 1, resource_count = library.Count, world_frames = loading.Count, metadata_ms = metadata,
            synchronous_baseline_ms = serialMilliseconds, new_request_ms = requestMilliseconds,
            slices = slices.Count, slice_p95_ms = slices[(int)(slices.Count * .95)], slice_max_ms = slices.Last(),
            bytes_verified_and_decoded = serialData.Bytes, assertions,
            decoder = "System.Drawing forced pixel decode in original Unity stand-ins",
            unity_gpu_steam_or_game_acceptance = false, events
        }, new JsonSerializerOptions { WriteIndented = true }) + "\n");
        Console.WriteLine($"Actual local PNGs: {loading.Count}; serial {serialMilliseconds} ms; request {requestMilliseconds} ms; p95 frame slice {slices[(int)(slices.Count * .95)]:F2} ms. Report: {report}");
    }
}
