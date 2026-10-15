using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;
using System.Xml.Linq;
using LandscapeFramework.Core;
using LandscapeFramework.Game;

static class EditorChecks
{
    private static int assertions;
    private static void Check(bool value, string message)
    { if (!value) throw new Exception(message); assertions++; }
    private static void Throws<T>(Action action) where T : Exception
    { try { action(); } catch (T) { assertions++; return; } throw new Exception("Expected " + typeof(T).Name); }
    private static void Write(string path, object value) => File.WriteAllText(path, JsonSerializer.Serialize(value));

    internal static void Run()
    {
        var objects = new[] { new EditorObjectDefinition("fixture:european/oak", "NativeOak", "MAPPER_OAK", "Oak",
            new[] { "Oak1", "Oak2", "Oak3", "Oak1" }) };
        var session = new EditorPaletteSession();
        session.Register(new EditorPaletteDefinition("fixture:european", "European", objects));
        session.Register(new EditorPaletteDefinition("fixture:greek", "Greek", new[] {
            new EditorObjectDefinition("fixture:greek/palm", "NativeOak", "MAPPER_OAK", "Palm", new[] { "A", "B", "C", "A" }) }));
        var map = new TerrainMap(2, 2, new TemplateRegistry());
        using var before = new MemoryStream(); map.Save(before);
        session.Select("fixture:european");
        var intent = session.Capture("fixture:european/oak");
        session.Select("fixture:greek");
        Check(intent.PaletteId == "fixture:european" && intent.ObjectId == "fixture:european/oak", "Intent changes with selection");
        using var after = new MemoryStream(); map.Save(after);
        Check(before.ToArray().SequenceEqual(after.ToArray()), "GUI selection changed a map");
        Throws<InvalidOperationException>(() => session.Capture("fixture:european/oak"));
        Throws<ArgumentException>(() => session.Register(new EditorPaletteDefinition("fixture:greek", "Duplicate", objects)));
        session.Select(Identity.NativeLandscape);
        Check(session.SelectedPalette == null, "Native palette should retain native GUI");
        Throws<ArgumentException>(() => new EditorObjectDefinition("fixture:exit", "Exit", "EXIT_GAME", "Exit", new[] { "A", "B", "C", "A" }));
        string xml = "<UserControl xmlns='http://schemas.microsoft.com/winfx/2006/xaml/presentation' xmlns:x='http://schemas.microsoft.com/winfx/2006/xaml'><Grid x:Name='LayoutRoot'><Button Name='KeepMe' Tag='Original'/></Grid></UserControl>";
        string patched = EditorXaml.Inject(xml);
        Check(EditorXaml.Inject(patched) == patched, "XAML anchor must be idempotent");
        var doc = XDocument.Parse(patched);
        Check(doc.Descendants().Single(e => (string?)e.Attribute("Name") == "KeepMe").Attribute("Tag")!.Value == "Original", "Existing GUI changed during injection");
        Check(doc.Descendants().Count(e => (string?)e.Attribute(XName.Get("Name", "http://schemas.microsoft.com/winfx/2006/xaml")) == EditorXaml.Anchor) == 1, "Duplicate anchor");
        Throws<FormatException>(() => EditorXaml.Inject("<Grid xmlns='http://schemas.microsoft.com/winfx/2006/xaml/presentation'/>"));
        Throws<System.Xml.XmlException>(() => EditorXaml.Inject("<!DOCTYPE x [<!ENTITY a 'x'>]><x>&a;</x>"));

        string root = Path.Combine(Path.GetTempPath(), "LandscapeFrameworkTests-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try
        {
            Directory.CreateDirectory(Path.Combine(root, "Imported"));
            string imported = Path.Combine(root, "Imported");
            File.WriteAllText(Path.Combine(imported, "atlas.png"), "original synthetic byte fixture");
            string dictionary = "<ResourceDictionary xmlns='http://schemas.microsoft.com/winfx/2006/xaml/presentation' xmlns:x='http://schemas.microsoft.com/winfx/2006/xaml'><BitmapImage x:Key='Atlas' UriSource='FixtureAtlas.png'/><CroppedBitmap x:Key='Oak1' Source='{StaticResource Atlas}' SourceRect='1,2,10,12'/></ResourceDictionary>";
            File.WriteAllText(Path.Combine(imported, "gui.xaml"), dictionary);
            void Manifest() => Write(Path.Combine(imported, "pack.json"), new {
                schema = 1, assets = new[] {
                    new Dictionary<string, object> { ["id"] = "fixture:texture", ["path"] = "atlas.png", ["sha256"] = PackReader.Hash(Path.Combine(imported, "atlas.png")), ["source_type"] = "Texture2D", ["source_name"] = "FixtureAtlas" },
                    new Dictionary<string, object> { ["id"] = "fixture:dictionary", ["path"] = "gui.xaml", ["sha256"] = PackReader.Hash(Path.Combine(imported, "gui.xaml")), ["source_type"] = "MonoBehaviour", ["xaml_root"] = "ResourceDictionary" } } });
            Manifest();
            Write(Path.Combine(root, "landscape.json"), new { schema = 1, id = "fixture:european", label = "European", imported_pack = "Imported", native_assembly_sha256 = "fixture-build",
                editor_objects = new[] { new { id = "fixture:european/oak", native_element = "NativeOak", native_command = "MAPPER_OAK", label = "Oak", icons = new[] { "Oak1", "Oak1", "Oak1", "Oak1" } } } });
            var pack = PackReader.Read(root, "fixture-build");
            Check(pack.Palette.Objects.Count == 1 && pack.Crops["Oak1"].Height == 12, "Pack import/GUI crop mismatch");
            Throws<FormatException>(() => PackReader.Read(root, "different-build"));
            Throws<FormatException>(() => PackReader.Inside(root, "../escape"));
            File.WriteAllText(Path.Combine(imported, "atlas.png"), "changed fixture");
            Throws<FormatException>(() => PackReader.Read(root, "fixture-build"));
            File.WriteAllText(Path.Combine(imported, "gui.xaml"), dictionary.Replace("FixtureAtlas.png", "https://example.invalid/texture.png"));
            Manifest();
            Throws<FormatException>(() => PackReader.Read(root, "fixture-build"));
            File.WriteAllText(Path.Combine(imported, "gui.xaml"), dictionary.Replace("1,2,10,12", "1,2,0,12"));
            Manifest();
            Throws<FormatException>(() => PackReader.Read(root, "fixture-build"));
        }
        finally { Directory.Delete(root, recursive: true); }
        Console.WriteLine($"Editor/packs contracts passed: {assertions} assertions.");
    }
}
