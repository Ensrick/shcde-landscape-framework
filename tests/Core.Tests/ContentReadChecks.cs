using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.ExceptionServices;
using System.Text;
using System.Text.Json;
using LandscapeFramework.Game;

static class ContentReadChecks
{
    private static readonly List<object> results = new();
    internal static int Failures;
    private static readonly MethodInfo Read = typeof(ContentLibrary).GetMethod("Read", BindingFlags.Static | BindingFlags.NonPublic)!;
    private static readonly MethodInfo ReadBytes = typeof(ContentLibrary).GetMethod("ReadBytes", BindingFlags.Static | BindingFlags.NonPublic)
        ?? throw new InvalidOperationException("The bounded metadata reader is missing.");
    private static object? Invoke(MethodInfo method, params object?[] arguments)
    {
        try { return method.Invoke(null, arguments); }
        catch (TargetInvocationException error) { ExceptionDispatchInfo.Capture(error.InnerException!).Throw(); throw; }
    }
    private static JsonDocument Document(string path, string? hash = null) =>
        (JsonDocument)Invoke(Read, Read.GetParameters().Length == 1 ? new object?[] { path } : new object?[] { path, hash, "fixture pin mismatch" })!;
    private static bool Throws<T>(Action action) where T : Exception
    { try { action(); return false; } catch (T) { return true; } }
    private static void Check(string name, bool value)
    { results.Add(new { name, pass = value }); if (!value) Failures++; }
    private static void Write(string path, object value) => File.WriteAllText(path, JsonSerializer.Serialize(value));
    internal static void Run()
    {
        string temporary = Path.Combine(Path.GetTempPath(), "LandscapeContentRead-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(temporary);
        try
        {
            string file = Path.Combine(temporary, "metadata.json");
            const string text = "{\"text\":\"naïve Я 世界 😄\"}";
            foreach (Encoding encoding in new Encoding[] { new UTF8Encoding(false), new UTF8Encoding(true), new UnicodeEncoding(false, true), new UnicodeEncoding(true, true), new UTF32Encoding(false, true), new UTF32Encoding(true, true) })
            {
                File.WriteAllBytes(file, encoding.GetPreamble().Concat(encoding.GetBytes(text)).ToArray());
                using var document = Document(file, PackReader.Hash(file));
                Check("legacy encoding " + encoding.WebName + " bom=" + encoding.GetPreamble().Length, document.RootElement.GetProperty("text").GetString() == "naïve Я 世界 😄");
            }
            File.WriteAllBytes(file, new byte[] { 123,34,120,34,58,34,0xc0,0xaf,34,125 });
            using (var document = Document(file, PackReader.Hash(file))) Check("legacy invalid UTF8 replacement", document.RootElement.GetProperty("x").GetString() == "��");
            File.WriteAllText(file, "[" + new string('[', 31) + "0" + new string(']', 31) + "]");
            using (var document = Document(file, PackReader.Hash(file))) Check("depth32 accepted", document.RootElement.ValueKind == JsonValueKind.Array);
            File.WriteAllText(file, new string('[', 33) + "0" + new string(']', 33));
            Check("depth33 refused", Throws<JsonException>(() => Document(file, PackReader.Hash(file)).Dispose()));
            File.WriteAllText(file, "{\"truncated\":");
            Check("truncated JSON refused", Throws<JsonException>(() => Document(file, PackReader.Hash(file)).Dispose()));
            File.WriteAllText(file, "{\"value\":1}");
            string oldHash = PackReader.Hash(file);
            File.WriteAllText(file, "{\"value\":");
            Check("verified read rejects changed bytes before parse", Throws<FormatException>(() => Document(file, oldHash).Dispose()));
            {
                Check("declared cap before read/allocation", Throws<FormatException>(() => Invoke(ReadBytes, new LengthStream(256L * 1024 * 1024 + 1, Array.Empty<byte>()))));
                Check("short read refused", Throws<EndOfStreamException>(() => Invoke(ReadBytes, new LengthStream(3, Encoding.UTF8.GetBytes("{}")))));
                Check("growth beyond snapshot refused", Throws<IOException>(() => Invoke(ReadBytes, new LengthStream(2, Encoding.UTF8.GetBytes("{} ")))));
                Check("partial reads completed", ((byte[])Invoke(ReadBytes, new LengthStream(2, Encoding.UTF8.GetBytes("{}"), true))!).SequenceEqual(Encoding.UTF8.GetBytes("{}")));
            }
            string root = Path.Combine(temporary, "library");
            Directory.CreateDirectory(Path.Combine(root, "pack"));
            string image = Path.Combine(root, "pack", "fixture.png"); File.WriteAllText(image, "original synthetic bytes");
            object Row(string id, string name) => new { id, path = "fixture.png", sha256 = PackReader.Hash(image), source_type = "Sprite", source_name = name, image_size = new[] { 4,8 }, pivot = new[] { -0.0,1.0e-25 }, pixels_per_unit = 100.0 };
            string manifest = Path.Combine(root, "pack", "pack.json"), libraryPath = Path.Combine(root, "library.json"), pointer = Path.Combine(root, "pointer.json");
            void Library(object[] rows, object? world, string editorPath = "Editor/European")
            {
                Write(manifest, new { schema = 1, pack_id = "sh1de:graphics-v1", source_game = "sh1de", source_fingerprint = "fixture", assets = rows });
                Write(libraryPath, new { schema = 1, provider = "sh1de:graphics-v1", source_game = "sh1de", source_fingerprint = "fixture", pack = "pack", pack_manifest_sha256 = PackReader.Hash(manifest), editor_pack = editorPath, world_definition_sha256 = world });
                Write(pointer, new { schema = 1, library_root = root, library_manifest_sha256 = PackReader.Hash(libraryPath) });
            }
            const string first = "fixture:first", second = "fixture:second";
            Library(new[] { Row(first, "quoted\"λ") }, "first-world");
            var library = new ContentLibrary(() => null); library.Open(pointer);
            var snapshot = library.CreateImageReader();
            var original = library.Resolve(first);
            using (var legacy = JsonDocument.Parse(File.ReadAllText(manifest)))
            {
                var pivot = legacy.RootElement.GetProperty("assets")[0].GetProperty("pivot");
                Check("numeric fields retain legacy parser bits", BitConverter.ToInt32(BitConverter.GetBytes(original.PivotX), 0) == BitConverter.ToInt32(BitConverter.GetBytes(pivot[0].GetSingle()), 0) &&
                    BitConverter.ToInt32(BitConverter.GetBytes(original.PivotY), 0) == BitConverter.ToInt32(BitConverter.GetBytes(pivot[1].GetSingle()), 0));
            }
            object Before(string name) => typeof(ContentLibrary).GetField(name, BindingFlags.Instance | BindingFlags.NonPublic)!.GetValue(library)!;
            object previousAssets = Before("assets"), previousLocations = Before("locations"), previousRoot = Before("libraryRoot");
            string? previousEditor = library.EditorPackDirectory;
            Library(new[] { Row(second, "second") }, 42, "Editor/Replaced");
            Check("wrong world hash type refused", Throws<InvalidOperationException>(() => library.Open(pointer)));
            Check("wrong world hash reopen retains all published fields", ReferenceEquals(previousAssets, Before("assets")) &&
                ReferenceEquals(previousLocations, Before("locations")) && Equals(previousRoot, Before("libraryRoot")) &&
                library.EditorPackDirectory == previousEditor && library.WorldDefinitionHash == "first-world" &&
                library.ListIds(null).SequenceEqual(new[] { first }) && ReferenceEquals(original, library.Resolve(first)));
            Check("fresh worker snapshot after failed reopen keeps old data", library.CreateImageReader()(first).Resource.Id == first);
            Check("prior worker snapshot survives failed reopen", snapshot(first).Resource.Id == first);
            Library(new[] { Row(second, "second") }, "second-world"); library.Open(pointer);
            Check("successful reopen replaces registry", library.ListIds(null).SequenceEqual(new[] { second }) && library.WorldDefinitionHash == "second-world");
            Check("prior worker snapshot survives successful reopen", snapshot(first).Resource.Id == first);
            Library(new[] { Row(second, "a"), Row(second, "b") }, "third-world");
            Check("duplicate resource ID refused", Throws<FormatException>(() => library.Open(pointer)));
            Check("duplicate failed reopen remains atomic", library.ListIds(null).SequenceEqual(new[] { second }) && library.WorldDefinitionHash == "second-world");
            if (Failures != 0) throw new Exception("Local content read contract failures: " + Failures);
            Console.WriteLine($"Local content read contracts passed: {results.Count} assertions.");
        }
        finally { Directory.Delete(temporary, true); }
    }
    private sealed class LengthStream : MemoryStream
    {
        private readonly long declared;
        private readonly bool single;
        internal LengthStream(long declared, byte[] bytes, bool single = false) : base(bytes, false) { this.declared = declared; this.single = single; }
        public override long Length => declared;
        public override int Read(byte[] buffer, int offset, int count) => base.Read(buffer, offset, single ? Math.Min(1,count) : count);
    }
}
