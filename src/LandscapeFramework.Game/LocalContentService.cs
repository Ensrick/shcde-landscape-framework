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
    private readonly ContentLibrary library;
    private bool opened;
    private ContentOpenDiagnosticsLog? profileLog;
    private bool profileLogDisabled;
    internal int DiagnosticLogFailures { get; private set; }

    internal LocalContentService(string directory, ManualLogSource log)
    {
        pointer = Path.Combine(directory, "content-library.json"); this.log = log;
        library=new ContentLibrary(SteamContentAccess.Denial,BeginProfile);
    }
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
            TryLogProfile();
        }
        catch (Exception error) { log.LogError("LF_LOAD stage=library-index-failed elapsed_ms=" + clock.ElapsedMilliseconds + " error=" + error); TryLogProfile(); throw; }
    }
    private ContentOpenDiagnostics? BeginProfile()
    {
        if (profileLogDisabled) return null;
        if (profileLog==null)
        {
            try { profileLog=new ContentOpenDiagnosticsLog(log.LogInfo); }
            catch (Exception)
            { if (DiagnosticLogFailures<int.MaxValue) DiagnosticLogFailures++; profileLogDisabled=true; return null; }
        }
        // Recorder creation exceptions remain inside ContentLibrary's existing
        // diagnostic-factory containment; successful/failed catalog Open is unchanged.
        return profileLog.BeginOpen();
    }
    private void TryLogProfile()
    {
        if (profileLogDisabled) return;
        try
        {
            if (profileLog==null) return;
            profileLog.Write(library.LastOpenDiagnostics,library.DiagnosticCaptureFailures);
            if (profileLog.Disabled) { profileLogDisabled=true; DiagnosticLogFailures=profileLog.Faults; }
        }
        catch (Exception)
        { if (DiagnosticLogFailures<int.MaxValue) DiagnosticLogFailures++; profileLogDisabled=true; }
    }
    internal string EditorPackDirectory { get { Open(); return library.EditorPackDirectory!; } }
    internal string WorldDefinitionHash { get { Open(); return library.WorldDefinitionHash ?? throw new InvalidOperationException("Rebuild the European library with the placement importer."); } }
    internal ImportedResource Resolve(string id) { Open(); return library.Resolve(id); }
    internal IReadOnlyList<string> ListIds(string? category) { Open(); return library.ListIds(category); }
    internal IReadOnlyList<(string Id, string Name)> SpritesNamed(Func<string, bool> accept) { Open(); return library.SpritesNamed(accept); }
    /// <summary>Text of the one imported SH1:DE Noesis XAML with this source name (hash checked).</summary>
    internal string ReadImportedXaml(string sourceName)
    {
        Open();
        var ids = library.FindIds("MonoBehaviour", sourceName);
        if (ids.Count != 1) throw new InvalidOperationException("Expected one imported " + sourceName + "; found " + ids.Count + ".");
        var resource = library.Resolve(ids[0]);
        if (resource.Format != "noesis-xaml") throw new FormatException("Imported " + sourceName + " is not Noesis XAML.");
        return File.ReadAllText(resource.FilePath);
    }
    internal Func<string, (ImportedResource Resource, byte[] Bytes)> CreateImageReader() { Open(); return library.CreateImageReader(); }
}
