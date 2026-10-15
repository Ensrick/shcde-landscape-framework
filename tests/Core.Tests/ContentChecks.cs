using System;
using System.IO;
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
            Write(Path.Combine(store, "current.json"), new { schema = 1, library = "revisions/fixture", manifest_sha256 = PackReader.Hash(Path.Combine(root, "library.json")) });
            Write(Path.Combine(root, "store-pointer.json"), new { schema = 1, library_store = store, selection = "current.json" });
            var shared = new ContentLibrary(() => null);
            shared.Open(Path.Combine(root, "store-pointer.json"));
            Check(shared.Resolve(id).FilePath == file && shared.Count == 1);
            entitled = false;
            Throws<InvalidOperationException>(() => library.Resolve(id));
            entitled = true;
            Throws<InvalidOperationException>(() => library.Resolve("fixture:absent"));
            File.WriteAllText(file, "changed resource");
            Throws<FormatException>(() => library.Resolve(id));
            // Metadata hash pins prevent a new manifest silently changing IDs/paths.
            File.AppendAllText(Path.Combine(root, "pack", "pack.json"), " ");
            Throws<FormatException>(() => new ContentLibrary(() => null).Open(Path.Combine(root, "pointer.json")));
            relative = "../outside.png"; Manifest();
            Throws<FormatException>(() => library.Open(Path.Combine(root, "pointer.json")));
            Console.WriteLine($"Local content contracts passed: {count} assertions.");
        }
        finally { Directory.Delete(store, true); }
    }
}
