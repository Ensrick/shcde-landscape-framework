using System;

namespace LandscapeFramework.Game;

/// <summary>
/// SH1:DE sprite families drawn in place of the Crusader frame with the same
/// name. A frame is used only when the native frame exists and has exactly the
/// same pixel size; any other frame keeps its Crusader art (counted, logged).
/// Frame sets were compared offline 2026-11-09: castle, buildings, walls and
/// rocks differ in coverage (name+size decides per frame); deer, rabbit, crow,
/// seagull, shrubs, tunnels, killing pits and pitch ditches are identical sets.
/// </summary>
internal static class NamedFamilies
{
    internal static readonly (string Prefix, int Group)[] All =
    {
        ("tile_castle ", 52), ("tile_buildings1 ", 6), ("tile_buildings2 ", 7), ("tile_walls ", 10),
        ("tile_rocks8 ", 56), ("killing_pits ", 139), ("pitch_ditches ", 140),
        ("anim_tunnelors_guild ", 105), ("anim_tunnels-", 130),
        ("body_deer-", 91), ("body_rabbit-", 93), ("body_crow-", 168), ("body_seagull-", 167),
        ("tree_shrub1-", 71), ("tree_shrub2-", 72),
    };

    /// <summary>Tile groups drawn by buildings and walls: these follow the structure rules.</summary>
    internal static bool IsStructureGroup(int group) => group == 6 || group == 7 || group == 10 || group == 52;

    /// <summary>Body-sprite files of world features that follow the ground under them (tunnel holes, guild anims).</summary>
    internal static bool IsFeatureFile(int file) => file == 130 || file == 105;

    /// <summary>Vegetation body files (trees, shrubs, cacti).</summary>
    internal static bool IsVegetationFile(int file) => file is 29 or 30 or 31 or 70 or 71 or 72 or 200;

    /// <summary>Animal body files: deer, lion, rabbit, camel, seagull, crow, wolf, goat, hyena, condor, crocodile.</summary>
    internal static bool IsAnimalFile(int file) => file is 91 or 92 or 93 or 94 or 167 or 168 or 203 or 221 or 222 or 223 or 224;

    internal static string? Family(string name)
    {
        foreach (var (prefix, _) in All)
        {
            if (!name.StartsWith(prefix, StringComparison.Ordinal)) continue;
            string rest = name.Substring(prefix.Length);
            bool dash = prefix.EndsWith("-", StringComparison.Ordinal);
            if (dash && rest.EndsWith("x", StringComparison.Ordinal)) rest = rest.Substring(0, rest.Length - 1);
            if (rest.Length == 0 || rest.Length > 5) return null;
            foreach (char c in rest) if (c < '0' || c > '9') return null;
            return prefix.Trim(' ', '-');
        }
        return null;
    }
}
