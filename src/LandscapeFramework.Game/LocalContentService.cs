using System;
using System.IO;
using System.Collections.Generic;
using System.Threading;
using System.Diagnostics;
using BepInEx.Logging;
using Steamworks;

namespace LandscapeFramework.Game;

internal static class SteamContentAccess
{
    internal static string? Denial()
    {
        try
        {
            // Use SHC's already initialized client. Never initialize Steam, set an
            // app ID or touch SteamManager.Initialized (its getter creates a GameObject).
            if (SteamUtils.GetAppID().m_AppId != 3024040) return "Start SHC:DE through Steam to access the SH1:DE library.";
            foreach (uint id in new uint[] { 2140020, 3024040 })
            {
                var app = new AppId_t(id);
                if (!SteamApps.BIsSubscribedApp(app)) return "The active Steam account needs licences for both SH1:DE and SHC:DE.";
                if (!SteamApps.BIsAppInstalled(app)) return "Keep both SH1:DE and SHC:DE installed to use imported resources.";
            }
            return null;
        }
        catch (Exception) { return "Steam ownership checks are unavailable. Start both licensed games through Steam, then restart SHC:DE."; }
    }
}

internal sealed class LocalContentService
{
    private readonly int unityThread = Thread.CurrentThread.ManagedThreadId;
    private readonly string pointer;
    private readonly ManualLogSource log;
    private readonly ContentLibrary library = new(SteamContentAccess.Denial);
    private bool opened;
    internal LocalContentService(string directory, ManualLogSource log) { pointer = Path.Combine(directory, "content-library.json"); this.log = log; }
    private void Open()
    {
        if (Thread.CurrentThread.ManagedThreadId != unityThread) throw new InvalidOperationException("Resolve local assets on the Unity loading thread.");
        if (opened) return;
        if (!File.Exists(pointer)) throw new InvalidOperationException("No SH1:DE library is connected. Run Landscape Framework Installer.");
        var clock = Stopwatch.StartNew(); log.LogInfo("LF_LOAD stage=library-index-begin");
        try
        {
            library.Open(pointer); opened = true;
            log.LogInfo("LF_LOAD stage=library-index-ready resources=" + library.Count + " elapsed_ms=" + clock.ElapsedMilliseconds);
        }
        catch (Exception error) { log.LogError("LF_LOAD stage=library-index-failed elapsed_ms=" + clock.ElapsedMilliseconds + " error=" + error); throw; }
    }
    internal string EditorPackDirectory { get { Open(); return library.EditorPackDirectory!; } }
    internal string WorldDefinitionHash { get { Open(); return library.WorldDefinitionHash ?? throw new InvalidOperationException("Rebuild the European library with the placement importer."); } }
    internal ImportedResource Resolve(string id) { Open(); return library.Resolve(id); }
    internal IReadOnlyList<string> ListIds(string? category) { Open(); return library.ListIds(category); }
    internal Func<string, (ImportedResource Resource, byte[] Bytes)> CreateImageReader() { Open(); return library.CreateImageReader(); }
}
