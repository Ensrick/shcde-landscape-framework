using System;
using System.IO;
using LandscapeFramework.Game;

internal static class CampaignStartupArgumentsFixture
{
    internal static void Run(Action<bool, string> check)
    {
        const string play = "--landscape-play-campaign", profile = "--landscape-play-profile",
            verify = "--landscape-verify-campaign";
        string manifest = Path.Combine(Path.GetTempPath(), "Synthetic Campaign", "ordered.json");
        check(!CampaignStartupArguments.TryRead(new[] { "game", "-batchmode" }, out var selection, out var error)
            && selection == null && error == null, "ordinary game startup has no campaign play request");
        check(!CampaignStartupArguments.TryRead(new[] { "game", verify, manifest }, out selection, out error)
            && selection == null && error == null, "verification flags do not request production campaign launch");
        check(CampaignStartupArguments.TryRead(new[] { "game", profile, "deck.run_1", "-logFile", "other.log", play, manifest },
                out selection, out error)
            && selection != null && selection.ManifestPath == manifest && selection.ProfileId == "deck.run_1" && error == null,
            "launch accepts the exact manifest path with spaces and a separate profile flag in either order");

        Refuses(check, new[] { "game", play, manifest }, "play requires an explicit profile");
        Refuses(check, new[] { "game", profile, "player" }, "profile alone never selects a manifest");
        Refuses(check, new[] { "game", play, profile, "player" }, "a separate flag cannot satisfy a missing value");
        Refuses(check, new[] { "game", play, manifest, profile }, "the final value may not be omitted");
        Refuses(check, new[] { "game", play, manifest, profile, "player", play, manifest }, "duplicate manifest flags refuse");
        Refuses(check, new[] { "game", profile, "one", play, manifest, profile, "two" }, "duplicate profile flags refuse");
        Refuses(check, new[] { "game", play + "=" + manifest, profile, "player" }, "assignment-form play flag refuses");
        Refuses(check, new[] { "game", play, "relative.json", profile, "player" }, "relative manifest paths refuse");
        Refuses(check, new[] { "game", play, Path.ChangeExtension(manifest, ".map"), profile, "player" }, "map path does not qualify as a manifest");
        Refuses(check, new[] { "game", play, Path.Combine(Path.GetDirectoryName(manifest)!, "..", "ordered.json"), profile, "player" },
            "manifest path traversal refuses rather than selecting a normalized file");
        if (OperatingSystem.IsWindows())
        {
            Refuses(check, new[] { "game", play, @"C:drive-relative.json", profile, "player" }, "drive-relative manifest refuses");
            Refuses(check, new[] { "game", play, @"\\server\share\ordered.json", profile, "player" }, "Windows network manifest refuses");
        }
        Refuses(check, new[] { "game", play, manifest, profile, "../other" }, "profile cannot be a path");
        Refuses(check, new[] { "game", play, manifest, profile, new string('p', 129) }, "profile exceeds its bounded ID limit");
        Refuses(check, new[] { "game", verify, manifest, play, manifest, profile, "player" },
            "mixed launch and verification options refuse before either campaign path");
        Refuses(check, new[] { "game", play, manifest, profile, "player", verify, manifest },
            "verification cannot take over an earlier play request");
    }

    private static void Refuses(Action<bool, string> check, string[] args, string description) =>
        check(CampaignStartupArguments.TryRead(args, out var request, out var rejection)
            && request == null && !string.IsNullOrEmpty(rejection), description);
}
