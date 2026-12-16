using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using LandscapeFramework.Core;

static class Program
{
    private static int count;
    private static readonly NativeFrame Ground = new(55, 1);
    private const string European = "fixture:european";
    private const string Greek = "fixture:greek";
    private static void Check(bool value, string name)
    { if (!value) throw new Exception(name); count++; }
    private static void Throws<T>(Action action, string name) where T : Exception
    {
        try { action(); } catch (T) { count++; return; }
        throw new Exception("Expected " + typeof(T).Name + ": " + name);
    }
    private static LandscapeTemplate Template(string id) => new(id, id,
        new[] { new KeyValuePair<NativeFrame, string>(Ground, id + "/grass") });
    private static byte[] Save(TerrainMap map)
    { using var stream = new MemoryStream(); map.Save(stream); return stream.ToArray(); }
    private static TerrainMap Load(byte[] bytes, TemplateRegistry registry) => TerrainMap.Load(new MemoryStream(bytes), registry);

    private static void ContentDiagnostics()
    {
        string owned = Path.Combine(Path.GetTempPath(), "LandscapeContentDiagnostics-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(owned);
        try
        {
            var report = ObserverFaultCases.Run(owned);
            Console.WriteLine(System.Text.Json.JsonSerializer.Serialize(report));
            if (ObserverFaultCases.FailureCount != 0) throw new Exception("Content diagnostics fault cases failed.");
        }
        finally
        {
            // Preserve any unexpected partial fixture for failure investigation.
            if (Directory.Exists(owned) && !Directory.EnumerateFileSystemEntries(owned).Any()) Directory.Delete(owned);
        }
    }

    public static int Main(string[] args)
    {
        var registry = new TemplateRegistry();
        registry.Register(Template(European));
        registry.Register(Template(Greek));
        Throws<ArgumentException>(() => registry.Register(Template(European)), "duplicate template");
        Throws<ArgumentException>(() => Identity.Check("fixture:../escape"), "traversal ID");
        Throws<ArgumentException>(() => Identity.Check("fixture:foo//bar"), "empty ID segment");
        var map = new TerrainMap(4, 3, registry);
        map.Select(European);
        map.Paint(new[] { (0, 0), (1, 0), (0, 0) });
        map.Select(Greek);
        Check(map.TemplateAt(0, 0) == European, "selection leaves previous paint intact");
        map.Paint(new[] { (2, 0) });
        map.Select(Identity.NativeLandscape);
        Check(map.TemplateAt(0, 0) == European && map.TemplateAt(2, 0) == Greek, "three palettes coexist");
        Check(map.Resolve(0, 0, Ground).AssetId == European + "/grass", "resolve stored identity");
        Check(map.Resolve(3, 0, Ground).Kind == ResolutionKind.Native, "untouched native frame");
        Check(map.Resolve(0, 0, new NativeFrame(55, 2)).Kind == ResolutionKind.MissingBinding, "no silent binding fallback");
        map.Paint(new[] { (0, 0) });
        Check(map.TemplateAt(0, 0) == Identity.NativeLandscape, "explicit native overpaint");
        Check(map.Undo() && map.TemplateAt(0, 0) == European, "undo restores European");
        map.Select(Greek);
        Check(map.Redo() && map.TemplateAt(0, 0) == Identity.NativeLandscape, "redo independent of current selection");
        var before = Save(map);
        Throws<ArgumentOutOfRangeException>(() => map.Paint(new[] { (3, 1), (4, 1) }), "invalid batch");
        Check(Save(map).SequenceEqual(before), "invalid batch is atomic");
        Throws<InvalidOperationException>(() => map.Select("absent:pack"), "missing selection");
        var loaded = Load(before, registry);
        Check(Save(loaded).SequenceEqual(before), "deterministic round trip");
        Check(loaded.SelectedTemplate == Identity.NativeLandscape && !loaded.Undo(), "session selection and history are not persisted");
        var missing = Load(before, new TemplateRegistry());
        Check(missing.MissingTemplates.SequenceEqual(new[] { European, Greek }), "report unavailable packs");
        Check(missing.Resolve(1, 0, Ground).Kind == ResolutionKind.MissingTemplate, "explicit missing resolution");
        Check(Save(missing).SequenceEqual(before), "missing pack identities survive save");
        Check(loaded.TemplateAt(1, 0) == European && loaded.TemplateAt(2, 0) == Greek, "mixed map reload");
        var version = before.ToArray(); version[4] = 99;
        Throws<FormatException>(() => Load(version, registry), "future version");
        Throws<FormatException>(() => Load(before.Take(before.Length - 1).ToArray(), registry), "truncation");
        Throws<FormatException>(() => Load(before.Concat(new byte[] { 0 }).ToArray(), registry), "trailing data");
        map.Undo();
        map.Select(Greek);
        map.Paint(new[] { (3, 2) });
        Check(!map.Redo(), "new paint invalidates redo");
        CampaignChecks.Run(Check);
        CampaignAleDeliveryFixture.Run(Check, Throws<InvalidOperationException>);
        CampaignProfileFilesFixture.Run(Check);
        CampaignStartupArgumentsFixture.Run(Check);
        Console.WriteLine($"Core contracts passed: {count} assertions.");
        EditorChecks.Run();
        SkinChecks.Run();
        RuleChecks.Run();
        ContentChecks.Run();
        ContentDiagnostics();
        PlacementChecks.Run();
        if (args.Length == 2)
        {
            var pack = LandscapeFramework.Game.PackReader.Read(args[0], LandscapeFramework.Game.PackReader.Hash(args[1]));
            Console.WriteLine($"Installed-data editor pack validated: {pack.Palette.Objects.Count} tools, {pack.Crops.Count} GUI crops.");
        }
        else if (args.Length == 3 && args[0] == "--library")
        {
            var library = new LandscapeFramework.Game.ContentLibrary(() => null);
            library.Open(args[1]);
            var resource = library.Resolve(args[2]);
            Console.WriteLine($"Installed-data shared library validated: {library.Count} resources; {resource.Id}, {resource.Width}x{resource.Height}.");
        }
        return 0;
    }
}
