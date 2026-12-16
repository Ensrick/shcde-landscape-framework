using System;
using BepInEx.Logging;
using UnityEngine;

namespace LandscapeFramework.Game;

/// <summary>Only for explicitly requested diagnostics on Unity's startup thread.</summary>
internal static class BatchTestAudio
{
    internal enum Diagnostic { None, Campaign, Editor, World }

    // Called on the Unity thread before configuration or optional runtime setup.
    // A disabled feature cannot leave a standalone diagnostic playing the intro.
    internal static void Startup(string[] args, ManualLogSource log, Func<Diagnostic, bool> initialize)
    {
        Diagnostic target = Diagnostic.None;
        bool conflict = false;
        for (int i = 1; i < args.Length; ++i)
        {
            Diagnostic next = args[i] switch
            {
                LaunchFlags.VerifyCampaign => Diagnostic.Campaign,
                LaunchFlags.VerifyEditor => Diagnostic.Editor,
                LaunchFlags.VerifyWorld => Diagnostic.World,
                _ => Diagnostic.None
            };
            if (next == Diagnostic.None) continue;
            if (target != Diagnostic.None) conflict = true;
            else target = next;
        }
        if (target == Diagnostic.None)
        {
            initialize(target);
            return;
        }
        string marker = target == Diagnostic.Campaign ? "LF_CAMPAIGN_TEST" :
            target == Diagnostic.Editor ? "LF_TEST" : "LF_PROBE";
        if (!Silence(args, log, marker)) return;
        foreach (string arg in args)
        {
            if (arg == LaunchFlags.Campaign || arg == LaunchFlags.Profile ||
                arg.StartsWith(LaunchFlags.Campaign + "=", StringComparison.Ordinal) ||
                arg.StartsWith(LaunchFlags.Profile + "=", StringComparison.Ordinal))
                conflict = true;
        }
        if (conflict)
        {
            Refuse(args, log, marker, "Use one verification request without campaign play options.");
            return;
        }
        try
        {
            if (!initialize(target)) Refuse(args, log, marker, "Diagnostic feature unavailable.");
        }
        catch (Exception error)
        {
            Refuse(args, log, marker, "Diagnostic startup failed: " + error.GetType().Name);
        }
    }

    // Recheck just before scheduling. A startup mute does not prove the
    // driver was reached or that subsequent game initialization kept it.
    internal static bool TryPrepare(string[] args, ManualLogSource log, string marker)
    {
        if (!Silence(args, log, marker)) return false;
        log.LogInfo(marker + " stage=quiet listenerVolume=0 batch=true");
        return true;
    }

    // Request silence at launch with -nosound. Unity can still open
    // a playback session. Silence its listener for the test process lifetime
    // without pausing the audio clock or touching persisted volume settings.
    // The external runner must independently monitor actual playback.
    private static bool Silence(string[] args, ManualLogSource log, string marker)
    {
        if (!Application.isBatchMode || Array.IndexOf(args, "-nosound") < 0)
            return Refuse(args, log, marker, "Verification requires -batchmode and -nosound.");
        bool quiet;
        try
        {
            AudioListener.volume = 0f;
            quiet = AudioListener.volume == 0f;
        }
        catch (Exception error) { return Refuse(args, log, marker, "Listener unavailable: " + error.GetType().Name); }
        if (!quiet) return Refuse(args, log, marker, "Could not silence the Unity listener.");
        return true;
    }

    // The same ownership rule applies when audio succeeded but setup did not.
    // No scheduled test will be there to quit a standalone batch.
    internal static bool Refuse(string[] args, ManualLogSource log, string marker, string reason)
    {
        log.LogError(marker + " stage=refused reason=" + reason);
        if (Application.isBatchMode && Array.IndexOf(args, "-byz-selftest") < 0)
            Application.Quit(2);
        return false;
    }
}
