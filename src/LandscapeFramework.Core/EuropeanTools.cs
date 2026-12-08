using System.Collections.Generic;

namespace LandscapeFramework.Core;

/// <summary>
/// Editor tool and frame rules for the European landscape that do not depend on
/// the imported library revision. Library world definitions list the tools whose
/// art they introduced; these sets add tools whose art is already covered by the
/// completeness check, so enabling them needs no re-import.
/// </summary>
public static class EuropeanTools
{
    /// <summary>
    /// Ground brushes that draw only native groups 2, 3, 9, 12, 55 and 60, whose
    /// European coverage is checked complete before any tool is enabled. Their
    /// cells are tagged European exactly like grass and earth.
    /// </summary>
    private static readonly HashSet<string> coveredGround = new(System.StringComparer.Ordinal)
    {
        "MAPPER_SCRUB", "MAPPER_SCRUBGRASS", "MAPPER_DUNES", "MAPPER_BEACH",
    };

    /// <summary>
    /// Height, eraser and back tools carry no landscape art. They run natively
    /// while European is selected and never stamp or change a landscape identity.
    /// </summary>
    private static readonly HashSet<string> identityNeutral = new(System.StringComparer.Ordinal)
    {
        "MAPPER_RAISE", "MAPPER_LOWER", "MAPPER_HILL", "MAPPER_MOUNTAIN", "MAPPER_MIN",
        "MAPPER_EQUALISE", "MAPPER_PLAIN1", "MAPPER_PLAIN2", "MAPPER_DELETE_EDITOR", "MAPPER_BACK",
    };

    /// <summary>
    /// Tile-feature tools (rocks, boulders, iron, marsh, oil). Their native writes
    /// are found by diffing the tile layers around the click; changed cells are
    /// tagged with the selected landscape, so the cell draws that landscape's art.
    /// </summary>
    private static readonly HashSet<string> features = new(System.StringComparer.Ordinal)
    {
        "MAPPER_BIGROCK1", "MAPPER_BIGROCK2", "MAPPER_BIGROCK3", "MAPPER_BIGROCK4", "MAPPER_BIGROCK5",
        "MAPPER_ROCKY", "MAPPER_BOULDERS", "MAPPER_IRON", "MAPPER_MARSH", "MAPPER_OIL",
    };
    private static readonly HashSet<string> animals = new(System.StringComparer.Ordinal)
    {
        "MAPPER_DEER", "MAPPER_LION", "MAPPER_RABBIT", "MAPPER_BEAR", "MAPPER_CROW", "MAPPER_SEAGULL",
        "MAPPER_GOAT", "MAPPER_HYENA", "MAPPER_CONDOR", "MAPPER_CROCODILE",
    };
    public static bool IsFeature(string? command) => command != null && features.Contains(command);
    public static bool IsAnimal(string? command) => command != null && animals.Contains(command);
    public static bool IsVegetation(string? command) => command != null && (command == "MAPPER_OAK" || command == "MAPPER_PINE"
        || command == "MAPPER_CHESTNUT" || command == "MAPPER_BIRCH" || command.StartsWith("MAPPER_SHRUB", System.StringComparison.Ordinal));
    /// <summary>
    /// Tools whose placements record the selected landscape even where no art for
    /// it exists yet. The identity is the author's choice; the art is whatever the
    /// installed content provides (SH1:DE today, later packs such as Smokelot's).
    /// </summary>
    public static bool IsTracked(string? command) => IsFeature(command) || IsAnimal(command) || IsVegetation(command);

    /// <summary>
    /// Building rule: the tiles bordering the footprint vote; the majority wins,
    /// a tie stays Crusader. Footprint cells themselves do not vote.
    /// </summary>
    public static string RingMajority(System.Func<int, int, string> ground, int x0, int y0, int width, int height, string native)
    {
        var votes = new Dictionary<string, int>(System.StringComparer.Ordinal);
        for (int x = x0 - 1; x <= x0 + width; x++)
            for (int y = y0 - 1; y <= y0 + height; y++)
            {
                if (x >= x0 && x < x0 + width && y >= y0 && y < y0 + height) continue;
                if (x < 0 || y < 0 || x >= PlacementState.Extent || y >= PlacementState.Extent) continue;
                string id = ground(x, y); votes[id] = votes.TryGetValue(id, out int n) ? n + 1 : 1;
            }
        return Winner(votes, native);
    }

    /// <summary>
    /// Wall rule for a newly seen connected group of wall cells: if it touches
    /// walls that already have a style, it takes their style (majority; a tie
    /// stays Crusader). Otherwise the ground under and around the group votes.
    /// </summary>
    public static string WallGroup(IReadOnlyCollection<(int X, int Y)> cells, System.Func<int, int, string?> recordedWall,
        System.Func<int, int, string> ground, string native)
    {
        var inside = new HashSet<(int, int)>(cells);
        var touching = new Dictionary<string, int>(System.StringComparer.Ordinal);
        var votes = new Dictionary<string, int>(System.StringComparer.Ordinal);
        var ring = new HashSet<(int, int)>();
        foreach (var (x, y) in cells)
        {
            string under = ground(x, y); votes[under] = votes.TryGetValue(under, out int u) ? u + 1 : 1;
            for (int dx = -1; dx <= 1; dx++)
                for (int dy = -1; dy <= 1; dy++)
                {
                    int nx = x + dx, ny = y + dy;
                    if ((dx == 0 && dy == 0) || nx < 0 || ny < 0 || nx >= PlacementState.Extent || ny >= PlacementState.Extent || inside.Contains((nx, ny))) continue;
                    if (!ring.Add((nx, ny))) continue;
                    string? wall = recordedWall(nx, ny);
                    if (wall != null) touching[wall] = touching.TryGetValue(wall, out int t) ? t + 1 : 1;
                    string id = ground(nx, ny); votes[id] = votes.TryGetValue(id, out int v) ? v + 1 : 1;
                }
        }
        return touching.Count > 0 ? Winner(touching, native) : Winner(votes, native);
    }

    private static string Winner(Dictionary<string, int> votes, string native)
    {
        string best = native; int top = -1; bool tie = false;
        foreach (var pair in votes)
        {
            if (pair.Value > top) { best = pair.Key; top = pair.Value; tie = false; }
            else if (pair.Value == top) tie = true;
        }
        return top <= 0 || tie ? native : best;
    }

    public static IReadOnlyCollection<string> CoveredGround => coveredGround;
    public static IReadOnlyCollection<string> IdentityNeutral => identityNeutral;
    public static bool IsCoveredGround(string? command) => command != null && coveredGround.Contains(command);
    public static bool IsIdentityNeutral(string? command) => command != null && identityNeutral.Contains(command);

    /// <summary>
    /// Native frame index drawn for a body sprite call. SpriteMapping.getBodyImage
    /// draws gmSprites[file][image - 1] for files 29-31, 70-72, 97 and 200, and
    /// those arrays hold the zero-based names "Tree_Oak-0" and up. Imported frames
    /// are keyed by that name suffix, so lookups must use the same index.
    /// </summary>
    public static int ObjectFrame(int file, int image) =>
        file is 29 or 30 or 31 or 70 or 71 or 72 or 97 or 200 ? image - 1 : image;
}
