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
