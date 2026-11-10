using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Xml;

namespace LandscapeFramework.Game;

// This file contains no Unity or Noesis calls and is linked into the offline tests.

/// <summary>One native editor button and the SH1:DE icon states it shows under European.</summary>
public sealed class EditorSkinSlot
{
    public string Element { get; }
    public string Command { get; }
    public IReadOnlyList<string> IconKeys { get; }
    /// <summary>Native ground frame (group 55) shown as the icon when SH1 has no button for this command; 0 when unused.</summary>
    public int TileGroup { get; }
    public int TileFrame { get; }
    internal EditorSkinSlot(string element, string command, IReadOnlyList<string> keys, int tileGroup = 0, int tileFrame = 0)
    { Element = element; Command = command; IconKeys = keys; TileGroup = tileGroup; TileFrame = tileFrame; }
}

/// <summary>
/// Derives the European editor skin at run time from the player's own HUD files:
/// the installed Crusader HUD_Main (button names and commands) and the imported
/// SH1:DE HUD_Main (which icons SH1 shows for the same command). Nothing derived
/// from either game is stored in this repository.
/// </summary>
public static class EditorSkin
{
    /// <summary>
    /// Tools that still place Crusader art under European keep their Crusader icon,
    /// so the icon always shows what the click places (owner rule, decision 0006).
    /// 0.3.8: deer (SH1 deer art), and the shrubs SH1 shares, now draw European.
    /// Still Crusader: birch (Cherry Palm; SH1 has 73 of its 148 frames), lion and
    /// camel (SH1 puts wolf and bear in these slots, whose animations differ), the
    /// Crusader-only goat, hyena, condor and crocodile, and the cactus bushes.
    /// </summary>
    private static readonly HashSet<string> keepCrusader = new(StringComparer.Ordinal)
    {
        "MAPPER_BIRCH", "MAPPER_BEAR", "MAPPER_LION", "MAPPER_WOLF", "MAPPER_GOAT", "MAPPER_HYENA",
        "MAPPER_CONDOR", "MAPPER_CROCODILE", "MAPPER_SHRUB3A", "MAPPER_SHRUB3B", "MAPPER_SHRUB3C", "MAPPER_SHRUB3D",
    };
    public static bool KeepsCrusaderIcon(string command) => keepCrusader.Contains(command);

    /// <summary>
    /// Crusader-only ground tools paint European art SH1:DE has no editor button for.
    /// Their icon is drawn at run time from the European tile the tool paints
    /// (native group 55 frame the self-test recorded under each tool, 2026-11-09):
    /// scrub = dry grass, thick scrub = olive grass with stones, driven sand = golden grass.
    /// </summary>
    private static readonly Dictionary<string, (int Group, int Frame)> tileIcons = new(StringComparer.Ordinal)
    {
        ["MAPPER_SCRUB"] = (55, 790), ["MAPPER_SCRUBGRASS"] = (55, 1225), ["MAPPER_DUNES"] = (55, 643),
    };

    public sealed class Button
    {
        public string Name = "", Command = "";
        public string?[] Sprites = new string?[4];
    }

    /// <summary>Editor placement buttons (MAPPER_*) of a HUD file, keyed by command. Ambiguous commands are dropped.</summary>
    public static Dictionary<string, Button> Buttons(string xaml)
    {
        var settings = new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null, MaxCharactersInDocument = 16 * 1024 * 1024 };
        var result = new Dictionary<string, Button>(StringComparer.Ordinal);
        var ambiguous = new HashSet<string>(StringComparer.Ordinal);
        using var reader = XmlReader.Create(new StringReader(xaml), settings);
        while (reader.Read())
        {
            if (reader.NodeType != XmlNodeType.Element || (reader.LocalName != "Button" && reader.LocalName != "RadioButton")) continue;
            string? command = reader.GetAttribute("CommandParameter");
            if (command == null || !command.StartsWith("MAPPER_", StringComparison.Ordinal) || command.StartsWith("MAPPER_MP_", StringComparison.Ordinal)) continue;
            var button = new Button { Command = command };
            for (bool more = reader.MoveToFirstAttribute(); more; more = reader.MoveToNextAttribute())
            {
                if (reader.LocalName == "Name") button.Name = reader.Value;
                else if (reader.LocalName.StartsWith("PropEx.Sprite", StringComparison.Ordinal)
                    && int.TryParse(reader.LocalName.Substring("PropEx.Sprite".Length), out int state) && state >= 1 && state <= 4)
                    button.Sprites[state - 1] = StaticResource(reader.Value);
            }
            reader.MoveToElement();
            if (button.Name.Length == 0) continue;
            if (result.ContainsKey(command)) { ambiguous.Add(command); continue; }
            result.Add(command, button);
        }
        foreach (string command in ambiguous) result.Remove(command);
        return result;
    }

    private static string? StaticResource(string value)
    {
        const string prefix = "{StaticResource ";
        return value.StartsWith(prefix, StringComparison.Ordinal) && value.EndsWith("}", StringComparison.Ordinal)
            ? value.Substring(prefix.Length, value.Length - prefix.Length - 1).Trim() : null;
    }

    /// <summary>
    /// SH1 icons by command: a native button gets the four icon states SH1:DE shows
    /// for the same command, when every state exists in the imported atlas crops.
    /// </summary>
    public static IReadOnlyList<EditorSkinSlot> Bind(string crusaderHud, string sh1Hud, Func<string, bool> cropExists)
    {
        var native = Buttons(crusaderHud);
        var source = Buttons(sh1Hud);
        var slots = new List<EditorSkinSlot>();
        foreach (var pair in native.OrderBy(p => p.Key, StringComparer.Ordinal))
        {
            if (keepCrusader.Contains(pair.Key)) continue;
            if (tileIcons.TryGetValue(pair.Key, out var tile) && !source.ContainsKey(pair.Key))
            { slots.Add(new EditorSkinSlot(pair.Value.Name, pair.Key, Array.Empty<string>(), tile.Group, tile.Frame)); continue; }
            if (!source.TryGetValue(pair.Key, out var sh1)) continue;
            if (sh1.Sprites.Any(key => key == null || !cropExists(key))) continue;
            slots.Add(new EditorSkinSlot(pair.Value.Name, pair.Key, sh1.Sprites.Select(key => key!).ToArray()));
        }
        return slots;
    }
}
