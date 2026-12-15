using System;
using BepInEx.Logging;
using UnityEngine;

namespace LandscapeFramework.Game;

/// <summary>Only for explicitly requested diagnostics on Unity's startup thread.</summary>
internal static class BatchTestAudio
{
    // Request silence at launch with -nosound. Unity can still open
    // a playback session. Silence its listener for the test process lifetime
    // without pausing the audio clock or touching persisted volume settings.
    // The external runner must independently monitor actual playback.
    internal static bool TryPrepare(string[] args, ManualLogSource log, string marker)
    {
        if (!Application.isBatchMode || Array.IndexOf(args, "-nosound") < 0)
            return Refuse("Verification requires -batchmode and -nosound.");
        bool quiet;
        try
        {
            AudioListener.volume = 0f;
            quiet = AudioListener.volume == 0f;
        }
        catch (Exception error) { return Refuse("Listener unavailable: " + error.GetType().Name); }
        if (!quiet) return Refuse("Could not silence the Unity listener.");
        log.LogInfo(marker + " stage=quiet listenerVolume=0 batch=true");
        return true;

        bool Refuse(string reason)
        {
            log.LogError(marker + " stage=refused reason=" + reason);
            // No scheduled test will be there to quit a standalone batch.
            // Never close an interactive game or take over the runner's exit.
            if (Application.isBatchMode && Array.IndexOf(args, "-byz-selftest") < 0)
                Application.Quit(2);
            return false;
        }
    }
}
