namespace LandscapeFramework.Game;

// Startup admission and the individual drivers must recognize the same argv tokens.
internal static class LaunchFlags
{
    internal const string Campaign = "--landscape-play-campaign";
    internal const string Profile = "--landscape-play-profile";
    internal const string VerifyCampaign = "--landscape-verify-campaign";
    internal const string VerifyEditor = "--landscape-verify-editor";
    internal const string VerifyWorld = "--landscape-verify-world";
}
