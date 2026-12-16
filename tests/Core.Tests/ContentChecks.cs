using System;
using System.IO;
using System.Linq;
using System.Text.Json;
using LandscapeFramework.Game;

static class ContentChecks
{
    private static int count;
    private static void Check(bool value) { if (!value) throw new Exception("Local content contract failed."); count++; }
    private static void Throws<T>(Action action) where T : Exception
    { try { action(); } catch (T) { count++; return; } throw new Exception("Expected " + typeof(T).Name); }
    private static void Write(string path, object value) => File.WriteAllText(path, JsonSerializer.Serialize(value));
    internal static void Run()
    {
        string store = Path.Combine(Path.GetTempPath(), "LandscapeContent-" + Guid.NewGuid().ToString("N"));
        string root = Path.Combine(store, "revisions", "fixture");
        Directory.CreateDirectory(Path.Combine(root, "pack"));
        try
        {
            string file = Path.Combine(root, "pack", "fixture.png");
            File.WriteAllText(file, "original synthetic graphic stand-in");
            string id = "sh1de:resource-v1/sprite/fixture";
            string relative = "fixture.png";
            void Manifest()
            {
                Write(Path.Combine(root, "pack", "pack.json"), new { schema = 1, pack_id = "sh1de:graphics-v1", source_game = "sh1de", source_fingerprint = "fixture",
                    assets = new[] { new { id, path = relative, sha256 = PackReader.Hash(file), source_type = "Sprite", source_name = "OriginalFixture", image_size = new[] { 4, 8 }, pivot = new[] { 0.25, 0.75 }, pixels_per_unit = 100 } } });
                Write(Path.Combine(root, "library.json"), new { schema = 1, provider = "sh1de:graphics-v1", source_game = "sh1de", source_fingerprint = "fixture", pack = "pack",
                    pack_manifest_sha256 = PackReader.Hash(Path.Combine(root, "pack", "pack.json")), editor_pack = "Editor/European" });
                Write(Path.Combine(root, "pointer.json"), new { schema = 1, library_root = root, library_manifest_sha256 = PackReader.Hash(Path.Combine(root, "library.json")) });
            }
            Manifest();
            bool entitled = false;
            var library = new ContentLibrary(() => entitled ? null : "Both Steam licences required");
            Throws<InvalidOperationException>(() => library.Open(Path.Combine(root, "pointer.json")));
            entitled = true;
            library.Open(Path.Combine(root, "pointer.json"));
            var asset = library.Resolve(id);
            Check(asset.FilePath == file && asset.PivotX == 0.25f && asset.PivotY == 0.75f && asset.Height == 8);
            var imageReader = library.CreateImageReader();
            var readImage = System.Threading.Tasks.Task.Run(() => imageReader(id)).GetAwaiter().GetResult();
            Check(readImage.Resource.Id == id && System.Text.Encoding.UTF8.GetString(readImage.Bytes) == "original synthetic graphic stand-in");
            Write(Path.Combine(store, "current.json"), new { schema = 1, library = "revisions/fixture", manifest_sha256 = PackReader.Hash(Path.Combine(root, "library.json")) });
            Write(Path.Combine(root, "store-pointer.json"), new { schema = 1, library_store = store, selection = "current.json" });
            var shared = new ContentLibrary(() => null);
            shared.Open(Path.Combine(root, "store-pointer.json"));
            Check(shared.Resolve(id).FilePath == file && shared.Count == 1);
            entitled = false;
            Throws<InvalidOperationException>(() => library.Resolve(id));
            Throws<InvalidOperationException>(() => library.CreateImageReader());
            entitled = true;
            Throws<InvalidOperationException>(() => library.Resolve("fixture:absent"));
            File.WriteAllText(file, "changed resource");
            Throws<FormatException>(() => library.Resolve(id));
            Throws<FormatException>(() => imageReader(id));
            // Metadata hash pins prevent a new manifest silently changing IDs/paths.
            File.AppendAllText(Path.Combine(root, "pack", "pack.json"), " ");
            Throws<FormatException>(() => new ContentLibrary(() => null).Open(Path.Combine(root, "pointer.json")));
            relative = "../outside.png"; Manifest();
            Throws<FormatException>(() => library.Open(Path.Combine(root, "pointer.json")));
            relative = "fixture.png"; Manifest();
            // Metadata indexing need not stat every resource. Both lookup paths
            // must still reject a linked asset directory before opening bytes.
            string outside = Path.Combine(store, "linked-target"); Directory.CreateDirectory(outside);
            File.Copy(file, Path.Combine(outside, "fixture.png"));
            string link = Path.Combine(root, "pack", "linked");
            if (OperatingSystem.IsWindows())
            {
                var command = new System.Diagnostics.ProcessStartInfo("powershell.exe") { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true };
                command.Environment["LF_TEST_LINK_PATH"] = link; command.Environment["LF_TEST_TARGET_PATH"] = outside;
                foreach (string arg in new[] { "-NoProfile", "-NonInteractive", "-Command", "New-Item -ItemType Junction -Path $env:LF_TEST_LINK_PATH -Target $env:LF_TEST_TARGET_PATH -ErrorAction Stop | Out-Null" }) command.ArgumentList.Add(arg);
                using var process = System.Diagnostics.Process.Start(command)!;
                if (!process.WaitForExit(5000)) { process.Kill(); throw new TimeoutException("Fixture junction creation timed out."); }
                if (process.ExitCode != 0) throw new Exception(process.StandardError.ReadToEnd());
            }
            else Directory.CreateSymbolicLink(link, outside);
            try
            {
                relative = "linked/fixture.png"; Manifest(); library.Open(Path.Combine(root, "pointer.json"));
                Throws<FormatException>(() => library.Resolve(id));
                var linkedReader = library.CreateImageReader();
                Throws<FormatException>(() => linkedReader(id));
            }
            finally { Directory.Delete(link); }
            relative = "fixture.png"; Manifest(); library.Open(Path.Combine(root, "pointer.json"));
            // Maps and FSB audio are accessible by stable ID but retain an
            // explicit conversion boundary. Their source pack is hash pinned.
            Directory.CreateDirectory(Path.Combine(root, "sources"));
            string map = Path.Combine(root, "sources", "fixture.map");
            string bank = Path.Combine(root, "sources", "fixture.fsb");
            string font = Path.Combine(root, "sources", "fixture.ttf");
            string voice = Path.Combine(root, "sources", "voice.wav");
            File.WriteAllText(map, "original synthetic map stand-in");
            File.WriteAllText(bank, "original synthetic audio source stand-in");
            File.WriteAllText(font, "original synthetic font source stand-in");
            File.WriteAllText(voice, "original synthetic loose voice stand-in");
            string mapId = "sh1de:file-v1/map-fixture";
            string audioId = "sh1de:resource-v1/audioclip/fixture";
            string voiceId = "sh1de:file-v1/voice-fixture";
            string fontId = "sh1de:resource-v1/font/fixture";
            bool requiresConversion = true;
            void Sources()
            {
                Write(Path.Combine(root, "sources", "pack.json"), new { schema = 1, pack_id = "sh1de:sources-v1", source_game = "sh1de", source_fingerprint = "fixture",
                    assets = new[] {
                        new { id = mapId, path = "fixture.map", sha256 = PackReader.Hash(map), source_type = "SourceFile", source_name = "OriginalFixture.map", format = "sh1-map", category = "map", requires_conversion = requiresConversion },
                        new { id = audioId, path = "fixture.fsb", sha256 = PackReader.Hash(bank), source_type = "AudioClip", source_name = "OriginalAudioFixture", format = "fmod-bank", category = "audio", requires_conversion = true },
                        new { id = fontId, path = "fixture.ttf", sha256 = PackReader.Hash(font), source_type = "Font", source_name = "OriginalFontFixture", format = "truetype", category = "data", requires_conversion = false },
                        new { id = voiceId, path = "voice.wav", sha256 = PackReader.Hash(voice), source_type = "SourceFile", source_name = "OriginalVoiceFixture", format = "wav", category = "data", requires_conversion = false }
                    } });
                Write(Path.Combine(root, "library.json"), new { schema = 1, provider = "sh1de:graphics-v1", source_game = "sh1de", source_fingerprint = "fixture", pack = "pack",
                    pack_manifest_sha256 = PackReader.Hash(Path.Combine(root, "pack", "pack.json")), editor_pack = "Editor/European",
                    source_pack = "sources", source_pack_manifest_sha256 = PackReader.Hash(Path.Combine(root, "sources", "pack.json")) });
                Write(Path.Combine(root, "pointer.json"), new { schema = 1, library_root = root, library_manifest_sha256 = PackReader.Hash(Path.Combine(root, "library.json")) });
            }
            Sources(); library.Open(Path.Combine(root, "pointer.json"));
            Check(library.Count == 5 && library.Resolve(mapId).RequiresConversion && library.Resolve(mapId).FilePath == map);
            Check(library.Resolve(audioId).Format == "fmod-bank" && library.Resolve(audioId).RequiresConversion);
            Check(library.ListIds("map").Count == 1 && library.ListIds("map")[0] == mapId && library.ListIds(null).Count == 5);
            Check(library.Resolve(fontId).Format == "truetype" && !library.Resolve(fontId).RequiresConversion);
            Check(library.ListIds("audio").SequenceEqual(new[] { voiceId, audioId }));
            Check(library.ListIds("data").SequenceEqual(new[] { voiceId, fontId }) && library.Resolve(voiceId).Category == "data");
            entitled = false;
            Throws<InvalidOperationException>(() => library.ListIds(null));
            entitled = true;
            File.WriteAllText(map, "changed fixture map");
            Throws<FormatException>(() => library.Resolve(mapId));
            Sources();
            File.AppendAllText(Path.Combine(root, "sources", "pack.json"), " ");
            Throws<FormatException>(() => library.Open(Path.Combine(root, "pointer.json")));
            requiresConversion = false; Sources();
            Throws<FormatException>(() => library.Open(Path.Combine(root, "pointer.json")));
            // A rejected reopen retains the last valid registry.
            Check(library.ListIds("map").Count == 1);
            Console.WriteLine($"Local content contracts passed: {count} assertions.");
            ContentReadChecks.Run();
        }
        finally { Directory.Delete(store, true); }
    }
}
