using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Threading;
using LandscapeFramework.Core;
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
    public static int Main(string[] args)
    {
        UnityEngine.Object.ThreadId = Thread.CurrentThread.ManagedThreadId;
        Queues();
        EuropeanTerrainReadiness();
        if (args.Length == 4 && args[0] == "--library" && args[2] == "--report") ActualLibrary(args[1], args[3]);
        else if (args.Length == 2 && args[0] == "--registered-pack") RegisteredPack(args[1]);
        else if (args.Length != 0) throw new ArgumentException("Use --library POINTER --report FRESH.json or --registered-pack PACK_DIRECTORY");
        Console.WriteLine($"World loading contracts passed: {assertions} assertions. Offline stand-ins; no game/GUI launched.");
        return 0;
    }

    private static void EuropeanTerrainReadiness()
    {
        string root = Directory.CreateTempSubdirectory("LandscapeReadiness-").FullName;
        string world = Path.Combine(root, "world.json");
        const string gameHash = "synthetic-build";
        var first = (Id: "test:terrain", Name: "tile_land_macros 457");
        var named = new[]
        {
            (Id: "test:deer", Name: "body_deer-0"),
            (Id: "test:rock-a", Name: "tile_rocks8 17"),
            (Id: "test:wall", Name: "tile_walls 1"),
            (Id: "test:rock-b", Name: "tile_rocks8 20"),
        };
        var sources = named.Append(first).ToDictionary(binding => binding.Id, binding => binding.Name);
        (ImportedResource, byte[]) Read(string id)
        {
            var asset = JsonSerializer.SerializeToElement(new
            {
                id, path = "synthetic.png", sha256 = new string('0', 64),
                source_type = "Sprite", source_name = sources[id], image_size = new[] { 1, 1 }
            });
            return (new ImportedResource(asset, root), new byte[1]);
        }
        try
        {
            File.WriteAllText(world, JsonSerializer.Serialize(new
            {
                schema = 1, landscape = "sh1de:european", native_assembly_sha256 = gameHash,
                commands = new[] { "MAPPER_GRASS" },
                resources = new[] { new { id = first.Id, native_name = first.Name, native_group = 55, native_frame = 457 } }
            }));
            var data = new WorldArtData();
            var rows = data.Read(root, PackReader.Hash(world), gameHash, Read, named).ToArray();
            int publication = Array.FindIndex(rows, row => row.Group == WorldFrameData.PhaseEnd);
            Check(publication >= 0 && rows.Take(publication).Select(row => row.Name)
                .SequenceEqual(new[] { first.Name, named[1].Name, named[3].Name }),
                "European rocky-terrain sprites must already be available at terrain publication.");
            Check(rows.Skip(publication + 1).Select(row => row.Name).SequenceEqual(new[] { named[0].Name, named[2].Name }),
                "Other named families must remain deferred in their original order.");
            Check(rows.Length == 6 && data.Total == 5 && data.NamedTotal == 4 && data.Bytes == 5,
                "Terrain publication must not drop or duplicate a frame.");
        }
        finally
        {
            File.Delete(world);
            Directory.Delete(root);
        }
    }

    private static void RegisteredPack(string path)
    {
        const string european = "sh1de:european";
        const string moorland = "landscape-example:moorland";
        const string gameHash = "bc8b6a395f01d48557db413600c8dd8d1fdfd3abdf97bfbbb68a3c56b04fd789";
        var editorPack = PackReader.Read(path, gameHash);
        var typedPack = editorPack.Terrain ?? throw new Exception("Registered world bindings were dropped.");
        Check(editorPack.Palette.Id == moorland && !editorPack.RequiresSh1De, "Independent pack was not accepted.");
        Check(typedPack.Supports("MAPPER_GRASS") && !typedPack.Supports("MAPPER_OAK"), "Pack support leaked to a native vegetation tool.");
        Check(typedPack.Frames.Count == 152 && typedPack.Frames.All(f => f.Group == 55), "Flat native grass frame coverage changed.");
        // Run the same bounded production decoder and slot lookup used by the editor.
        foreach (var frame in typedPack.Frames) spriteLoader.instance.SetGMSprite(frame.Group, frame.Frame, frame.Name);
        int initial = UnityEngine.Object.Live, decoded = UnityEngine.ImageConversion.Decoded;
        using var load = new WorldArtLoad(typedPack, _ => { });
        Until(() => !load.Pump());
        var art = load.Result ?? throw new Exception("Registered pack failed to load.", load.Failure);
        Check(load.Failure == null && UnityEngine.ImageConversion.Decoded == decoded + 1, "One resource should supply all registered frames.");
        var first = art.For(55, 457); var last = art.For(55, 608);
        Check(first != null && last != null && ReferenceEquals(first.texture, last.texture), "Mapped sprites do not share their decoded texture.");
        Check(art.For(55, 456) == null && art.For(70, 0) == null, "Unmapped native frames should retain their native art.");
        Check(first!.name == "LandscapeFramework/landscape-example:moorland/grass", "Actual mapped sprite has the wrong resource identity.");

        var map = new PlacementState();
        map.AcceptGround(70, 80, european);
        map.AcceptGround(71, 80, editorPack.Palette.Id);
        var restored = PlacementState.Load(map.Save());
        Check(restored.Ground(70, 80) == european && restored.Ground(71, 80) == moorland
            && restored.Ground(72, 80) == Identity.NativeLandscape, "LFSP mixed and untouched identities changed on reload.");
        Check(restored.SnapshotTerrainLandscapes().ToHashSet().SetEquals(new[] { european, moorland }),
            "Reopening a mixed map must request both packs exactly once.");
        restored.AcceptGround(70, 80, Identity.NativeLandscape);
        Check(restored.Ground(71, 80) == moorland, "A native repaint changed its neighbour's identity.");
        art.Dispose();
        Check(UnityEngine.Object.Live == initial, "Registered pack disposal leaked resources.");

        var chargedResource = typedPack.Frames[0].Asset;
        Check(typedPack.TextureBytes == (long)chargedResource.Width * chargedResource.Height * 4,
            "The texture budget should count a shared sprite once.");
        RegisteredPackPayloads(path, gameHash);

        var firstBinding = typedPack.Frames[0];
        spriteLoader.instance.SetGMSprite(firstBinding.Group, firstBinding.Frame, typedPack.Frames[1].Name);
        using var wrongSlot = new WorldArtLoad(typedPack, _ => { });
        Until(() => !wrongSlot.Pump());
        Check(wrongSlot.Result == null && wrongSlot.Failure is FormatException && UnityEngine.Object.Live == initial,
            "An incorrect name-to-slot binding must fail before publishing or leaking graphics.");
    }
    private static void RegisteredPackPayloads(string fixture, string gameHash)
    {
        // Only the generated Moorland fixture is copied. Keep it read-only while
        // exercising changes in a directory owned by this test.
        string directory = Directory.CreateTempSubdirectory("LandscapePayload-").FullName;
        string[] files = { "landscape.json", "world.json", "Imported/pack.json", "Imported/grass.png", "Imported/icons.xaml" };
        string png = Path.Combine(directory, "Imported", "grass.png");
        string manifest = Path.Combine(directory, "Imported", "pack.json");
        try
        {
            Directory.CreateDirectory(Path.Combine(directory, "Imported"));
            foreach (string file in files) File.Copy(Path.Combine(fixture, file), Path.Combine(directory, file));

            var beforeChange = PackReader.Read(directory, gameHash).Terrain!;
            using (var stream = File.Open(png, FileMode.Append, FileAccess.Write, FileShare.None))
                stream.WriteByte(0x41);
            RejectBeforeDecode(beforeChange, "A sprite changed after pack registration");

            File.Copy(Path.Combine(fixture, "Imported", "grass.png"), png, overwrite: true);
            var definition = JsonNode.Parse(File.ReadAllText(manifest))!.AsObject();
            var sprite = definition["assets"]!.AsArray()
                .Select(asset => asset!.AsObject()).Single(asset => asset["source_type"]!.GetValue<string>() == "Sprite");
            var expectedSize = sprite["image_size"]!.AsArray();
            expectedSize[0] = expectedSize[0]!.GetValue<int>() + 1;
            File.WriteAllText(manifest, definition.ToJsonString());

            var wrongSize = PackReader.Read(directory, gameHash).Terrain!;
            var resource = wrongSize.Frames[0].Asset;
            Check(resource.Width == beforeChange.Frames[0].Asset.Width + 1 && PackReader.Hash(png) == resource.Sha256,
                "Dimension fixture did not retain the verified PNG bytes.");
            RejectBeforeDecode(wrongSize, "A verified PNG with dimensions different from the manifest");
        }
        finally
        {
            foreach (string file in files)
            {
                string path = Path.Combine(directory, file);
                if (File.Exists(path)) File.Delete(path);
            }
            string imported = Path.Combine(directory, "Imported");
            if (Directory.Exists(imported)) Directory.Delete(imported);
            Directory.Delete(directory);
        }
    }

    private static void RejectBeforeDecode(TerrainPack pack, string scenario)
    {
        int live = UnityEngine.Object.Live, decoded = UnityEngine.ImageConversion.Decoded;
        using var load = new WorldArtLoad(pack, _ => { });
        Until(() => !load.Pump());
        Check(load.Result == null && load.Failure?.InnerException is FormatException, scenario + " must fail in the producer.");
        Check(UnityEngine.ImageConversion.Decoded == decoded, scenario + " must be refused before texture decode.");
        Check(UnityEngine.Object.Live == live, scenario + " leaked Unity allocations.");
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
        using (var serial = new WorldArt())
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
