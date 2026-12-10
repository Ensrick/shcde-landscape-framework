using System;
using System.Collections.Generic;
using System.IO;

namespace LandscapeFramework.Game;

internal sealed class CampaignStartupArguments
{
    internal const string ManifestFlag = "--landscape-play-campaign";
    internal const string ProfileFlag = "--landscape-play-profile";
    internal const string VerificationFlag = "--landscape-verify-campaign";

    private CampaignStartupArguments(string manifestPath, string profileId)
    { ManifestPath = manifestPath; ProfileId = profileId; }

    internal string ManifestPath { get; }
    internal string ProfileId { get; }

    // Reads the complete process argv, including the executable at argument zero.
    // False means absent. True means either a complete request or a rejection.
    // Manifest file and profile ownership are checked later by the campaign runtime.
    internal static bool TryRead(IReadOnlyList<string> arguments, out CampaignStartupArguments? request,
        out string? rejection)
    {
        request = null;
        rejection = null;
        string? manifest = null, profile = null;
        bool verification = false;
        for (int index = 1; index < arguments.Count; index++)
        {
            string arg = arguments[index];
            if (arg == VerificationFlag)
            {
                verification = true;
                continue;
            }
            if (arg.StartsWith(ManifestFlag + "=", StringComparison.Ordinal)
                || arg.StartsWith(ProfileFlag + "=", StringComparison.Ordinal))
            {
                rejection = "Supply each campaign launch option as a flag followed by a separate value.";
                return true;
            }
            if (arg != ManifestFlag && arg != ProfileFlag) continue;
            if (index + 1 >= arguments.Count || string.IsNullOrWhiteSpace(arguments[index + 1])
                || arguments[index + 1].StartsWith("-", StringComparison.Ordinal))
            {
                rejection = "Both campaign launch flags require a value.";
                return true;
            }
            string value = arguments[++index];
            if (arg == ManifestFlag && manifest == null) manifest = value;
            else if (arg == ProfileFlag && profile == null) profile = value;
            else
            {
                rejection = "Supply each campaign launch flag once.";
                return true;
            }
        }
        if (manifest == null && profile == null) return false;
        if (verification)
        {
            rejection = "Use campaign play or campaign verification in a single game session.";
            return true;
        }
        if (manifest == null || profile == null || !CampaignProfileFiles.IsProfileId(profile))
        {
            rejection = "Supply both a campaign manifest and a valid campaign profile ID.";
            return true;
        }
        try { request = new CampaignStartupArguments(CampaignProfileFiles.ManifestPath(manifest), profile); }
        catch (Exception error) when (error is ArgumentException or FormatException or NotSupportedException or PathTooLongException)
        { rejection = "Supply a canonical local absolute path to a campaign JSON manifest."; }
        return true;
    }
}
