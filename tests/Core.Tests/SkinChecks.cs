using System;
using System.Linq;
using LandscapeFramework.Game;

/// <summary>Synthetic HUD fixtures only; no game XAML is stored in this repository.</summary>
static class SkinChecks
{
    private static int assertions;
    private static void Check(bool value, string message)
    { if (!value) throw new Exception(message); assertions++; }
    private const string Head = "<Grid xmlns=\"http://schemas.microsoft.com/winfx/2006/xaml/presentation\" xmlns:x=\"http://schemas.microsoft.com/winfx/2006/xaml\" xmlns:local=\"clr-namespace:CrusaderDE\">";
    private static string Button(string name, string command, string key, bool radio = false, bool xName = false) =>
        "<" + (radio ? "RadioButton" : "Button") + " " + (xName ? "x:Name" : "Name") + "=\"" + name + "\" CommandParameter=\"" + command + "\""
        + string.Concat(Enumerable.Range(1, 4).Select(i => " local:PropEx.Sprite" + i + "=\"{StaticResource " + key + " " + i + "}\"")) + " />";

    internal static void Run()
    {
        string native = Head
            + Button("NativeGrass", "MAPPER_GRASS", "N-G", radio: true)
            + Button("NativeBear", "MAPPER_BEAR", "N-B")
            + Button("NativeScrub", "MAPPER_SCRUB", "N-S")
            + Button("NativeShield", "MAPPER_MP_KEEP1", "N-K")
            + Button("NativeIronA", "MAPPER_IRON", "N-I") + Button("NativeIronB", "MAPPER_IRON", "N-I")
            + Button("NativeRaise", "MAPPER_RAISE", "N-R", xName: true)
            + "</Grid>";
        string sh1 = Head
            + Button("SourceGrass", "MAPPER_GRASS", "S-G", radio: true)
            + Button("SourceBear", "MAPPER_BEAR", "S-B")
            + Button("SourceIron", "MAPPER_IRON", "S-I")
            + Button("SourceRaise", "MAPPER_RAISE", "S-R")
            + Button("SourcePebbles", "MAPPER_PEBBLES", "S-P")
            + "</Grid>";
        var buttons = EditorSkin.Buttons(native);
        Check(buttons.ContainsKey("MAPPER_GRASS") && buttons["MAPPER_GRASS"].Name == "NativeGrass", "radio buttons are read by command");
        Check(buttons["MAPPER_RAISE"].Name == "NativeRaise", "x:Name is read like Name");
        Check(!buttons.ContainsKey("MAPPER_MP_KEEP1"), "player shields are never reskinned");
        Check(!buttons.ContainsKey("MAPPER_IRON"), "a command on two native buttons is ambiguous and dropped");
        Check(buttons["MAPPER_GRASS"].Sprites.SequenceEqual(new[] { "N-G 1", "N-G 2", "N-G 3", "N-G 4" }), "four icon states are read in order");

        var slots = EditorSkin.Bind(native, sh1, key => true);
        var grass = slots.Single(s => s.Command == "MAPPER_GRASS");
        Check(grass.Element == "NativeGrass" && grass.IconKeys.SequenceEqual(new[] { "S-G 1", "S-G 2", "S-G 3", "S-G 4" }), "native button gets SH1's icons for the same command");
        Check(slots.Any(s => s.Command == "MAPPER_RAISE"), "identity-neutral tools take SH1 icons");
        Check(!slots.Any(s => s.Command == "MAPPER_BEAR"), "a tool that still places Crusader art keeps its Crusader icon");
        var scrub = slots.Single(s => s.Command == "MAPPER_SCRUB");
        Check(scrub.IconKeys.Count == 0 && scrub.TileGroup == 55 && scrub.TileFrame == 790 && scrub.Element == "NativeScrub", "a Crusader-only ground tool gets an icon drawn from the European tile it paints");
        Check(!slots.Any(s => s.Command == "MAPPER_PEBBLES"), "SH1-only commands have no native button");
        Check(EditorSkin.Bind(native, sh1, key => key != "S-G 3").All(s => s.Command != "MAPPER_GRASS"), "a missing atlas crop skips the button instead of half-skinning it");
        Check(EditorSkin.KeepsCrusaderIcon("MAPPER_BIRCH") && !EditorSkin.KeepsCrusaderIcon("MAPPER_OAK"), "birch keeps Crusader, oak takes SH1");
        bool rejected = false;
        try { EditorSkin.Buttons("<!DOCTYPE x [<!ENTITY a \"b\">]>" + native); } catch (System.Xml.XmlException) { rejected = true; }
        Check(rejected, "DTDs are rejected");
        Console.WriteLine("Editor skin checks passed: " + assertions + " assertions.");
    }
}
