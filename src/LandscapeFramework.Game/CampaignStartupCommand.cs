using System;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Threading;
using BepInEx.Logging;
using UnityEngine;

namespace LandscapeFramework.Game;

/// <summary>Owns one explicit campaign startup request on Unity's main thread.</summary>
internal sealed class CampaignStartupCommand : MonoBehaviour
{
    private const double MaximumSeconds = 120;
    private const float PollSeconds = 0.5f;

    // The retained CampaignRuntime initializes once. Claim any play flag,
    // including an invalid play request, before the separate verification path.
    internal static bool StartIfRequested(CampaignRuntime runtime, ManualLogSource log) =>
        StartFromArguments(runtime, log, Environment.GetCommandLineArgs());

    // The runner-owned diagnostic also uses this entry with a synthetic argv and
    // its own shorter readiness budget. On Unity, completion reports actual entry.
    internal static bool StartFromArguments(CampaignRuntime runtime, ManualLogSource log, IReadOnlyList<string> arguments,
        double maximumSeconds = MaximumSeconds, Action<bool>? completed = null)
    {
        if (!CampaignStartupArguments.TryRead(arguments, out var request, out var rejection))
            return false;
        if (request == null)
        {
            log.LogWarning("Campaign startup refused. " + rejection);
            completed?.Invoke(false);
            return true;
        }
        var context = SynchronizationContext.Current
            ?? throw new InvalidOperationException("The Unity context is unavailable for campaign startup.");
        // The stock startup sweep can destroy the plugin entry component.
        // Create the retained command owner after the same sweep as other drivers.
        context.Post(_ => context.Post(__ => Begin(runtime, request, log, maximumSeconds, completed), null), null);
        return true;
    }

    private static void Begin(CampaignRuntime runtime, CampaignStartupArguments request, ManualLogSource log,
        double maximumSeconds, Action<bool>? completed)
    {
        GameObject? owner = null;
        try
        {
            owner = LandscapeLoadDriver.CreateOwner("LandscapeFramework.CampaignStartup");
            var command = owner.AddComponent<CampaignStartupCommand>();
            command.StartCoroutine(command.WaitForFrontEnd(runtime, request, log, maximumSeconds, completed));
        }
        catch (Exception error)
        {
            if (owner != null) Destroy(owner);
            log.LogWarning("Campaign startup could not be scheduled. " + Bounded(error.Message));
            completed?.Invoke(false);
        }
    }

    private IEnumerator WaitForFrontEnd(CampaignRuntime runtime, CampaignStartupArguments request, ManualLogSource log,
        double maximumSeconds, Action<bool>? completed)
    {
        bool entered = false;
        try
        {
            var clock = Stopwatch.StartNew();
            while (clock.Elapsed.TotalSeconds < maximumSeconds)
            {
                if (TryFinish(runtime, request, log, out entered)) yield break;
                yield return new WaitForSecondsRealtime(PollSeconds);
            }
            log.LogWarning("Campaign startup timed out waiting for the standalone front end.");
        }
        finally
        {
            Destroy(gameObject);
            completed?.Invoke(entered);
        }
    }

    // A true result means the single request is finished. The real launcher
    // rechecks front-end state and owns the synchronous stock mission entry.
    private static bool TryFinish(CampaignRuntime runtime, CampaignStartupArguments request, ManualLogSource log, out bool entered)
    {
        entered = false;
        try
        {
            if (!runtime.ReadyForStartup(out bool occupied))
            {
                if (!occupied) return false;
                log.LogWarning("Campaign startup canceled because a mission or campaign operation is active.");
            }
            else
            {
                entered = runtime.TryContinue(request.ManifestPath, request.ProfileId, out string reason);
                if (entered) log.LogInfo("Campaign startup entered the selected invasion.");
                else log.LogWarning("Campaign startup refused. " + Bounded(reason));
            }
        }
        catch (Exception error) { log.LogWarning("Campaign startup failed. " + Bounded(error.Message)); }
        return true;
    }

    private static string Bounded(string message) => message.Length <= 512 ? message : message.Substring(0, 512);
}
