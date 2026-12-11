using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using LandscapeFramework.Core;

namespace LandscapeFramework.Game;

internal sealed partial class WorldPlacement
{
    // A pack can register before a map exists. The immutable declaration and
    // published art are visible to paint/render callbacks; load state is Unity-only.
    private sealed class RegisteredTerrain
    {
        internal readonly TerrainPack Pack;
        internal volatile WorldArt? Art;
        internal Exception? Failure;
        internal bool Requested;
        internal int RefreshEpoch = -1;
        internal RegisteredTerrain(TerrainPack pack) => Pack = pack;
    }

    private readonly ConcurrentDictionary<string, RegisteredTerrain> registeredTerrain = new(StringComparer.Ordinal);
    private readonly Queue<RegisteredTerrain> terrainLoadQueue = new();
    private RegisteredTerrain? loadingTerrain;
    private WorldArtLoad? terrainLoad;
    private bool terrainDriverActive;
    private volatile bool hasRegisteredArt;
    private long registeredTextureBytes;

    internal void RegisterTerrain(TerrainPack pack)
    {
        if (!registeredTerrain.TryAdd(pack.Palette.Id, new RegisteredTerrain(pack)))
            throw new InvalidOperationException("Terrain is already registered: " + pack.Palette.Id);
    }

    private bool DecideRegisteredGround(string choice, string command, out string? landscape, out string result)
    {
        landscape = null;
        if (!registeredTerrain.TryGetValue(choice, out var registered))
        {
            result = "native-unknown-choice";
            return true;
        }
        if (!registered.Pack.Supports(command))
        {
            // An unsupported surface tool performs native repaint. Height and
            // other identity-neutral tools do not stamp the brush selection.
            if (Ready && TerrainPack.IsGroundBrush(command)) landscape = Identity.NativeLandscape;
            result = "native";
            return true;
        }
        if (!Ready || registered.Art == null)
        {
            result = "blocked-pack-not-ready";
            return false;
        }
        landscape = choice;
        result = "registered-terrain";
        return true;
    }

    internal bool Prepare(string landscape)
    {
        if (landscape == European) return Prepare();
        if (!registeredTerrain.TryGetValue(landscape, out var registered)) return true;
        return PrepareRegisteredTerrain(registered);
    }

    internal string TerrainPreparationStatus(string landscape)
    {
        if (landscape == European) return PreparationStatus;
        return loadingTerrain?.Pack.Palette.Id == landscape && terrainLoad != null
            ? terrainLoad.Status : "Preparing landscape resources.";
    }

    private bool PrepareRegisteredTerrain(RegisteredTerrain registered)
    {
        if (!Ready) throw new InvalidOperationException("Placement hooks or saved identity data are unavailable.");
        if (registered.Pack.RequiresSh1De && SteamContentAccess.Denial() is string reason)
            throw new InvalidOperationException(reason);
        if (registered.Art != null) return true;
        if (registered.Failure != null)
            throw new InvalidOperationException("Terrain resources could not be prepared: " + registered.Pack.Palette.Id, registered.Failure);
        if (registered.Requested) return false;
        if (!terrainDriverActive)
        {
            LandscapeLoadDriver.Begin(PumpRegisteredTerrain, StopRegisteredTerrain);
            terrainDriverActive = true;
        }
        registered.Requested = true;
        terrainLoadQueue.Enqueue(registered);
        return false;
    }

    private bool PumpRegisteredTerrain()
    {
        if (loadingTerrain == null)
        {
            if (terrainLoadQueue.Count == 0) { terrainDriverActive = false; return false; }
            loadingTerrain = terrainLoadQueue.Dequeue();
        }
        var registered = loadingTerrain;
        try
        {
            if (terrainLoad == null)
            {
                if (spriteLoader.instance == null || !spriteLoader.instance.spritesLoaded) return true;
                if (registeredTextureBytes + registered.Pack.TextureBytes > 256L * 1024 * 1024)
                    throw new InvalidOperationException("The registered terrain texture budget for this process is full.");
                terrainLoad = new WorldArtLoad(registered.Pack, message => log.LogInfo(message));
            }
            if (terrainLoad.Pump()) return true;
            if (terrainLoad.Failure != null) throw terrainLoad.Failure;
            registered.Art = terrainLoad.Result ?? throw new InvalidOperationException("Terrain loader returned no art.");
            registeredTextureBytes += registered.Pack.TextureBytes;
            hasRegisteredArt = true;
            if (missionActive && registered.RefreshEpoch == sceneEpoch) TilemapManager.instance?.triggerTMFullRefresh();
        }
        catch (Exception error)
        {
            registered.Failure = error;
            if (registered.Art == null) terrainLoad?.Result?.Dispose();
            log.LogWarning("Landscape " + registered.Pack.Palette.Id + " preparation failed: " + error.Message);
        }
        terrainLoad?.Dispose(); terrainLoad = null; loadingTerrain = null;
        registered.Requested = false; registered.RefreshEpoch = -1;
        try { PreparationChanged?.Invoke(registered.Pack.Palette.Id); } catch (Exception error) { Warn(error); }
        if (terrainLoadQueue.Count != 0) return true;
        terrainDriverActive = false;
        return false;
    }

    private void StopRegisteredTerrain()
    {
        terrainLoad?.Dispose();
        terrainLoad?.Result?.Dispose();
        terrainLoad = null;
        if (loadingTerrain != null) loadingTerrain.Requested = false;
        loadingTerrain = null;
        while (terrainLoadQueue.Count != 0) terrainLoadQueue.Dequeue().Requested = false;
        terrainDriverActive = false;
    }

    private void RestoreMapArt(PlacementState loaded)
    {
        try { RebindLoadedObjects(); } catch (Exception error) { Warn(error); }
        bool european = loaded.HasNonTerrainLandscape(European);
        bool redraw = false;
        foreach (string id in loaded.SnapshotTerrainLandscapes())
        {
            if (id == European) { european = true; continue; }
            if (!registeredTerrain.TryGetValue(id, out var registered))
            {
                log.LogWarning("Saved landscape pack unavailable; keeping terrain identities for " + id + ".");
                continue;
            }
            registered.RefreshEpoch = sceneEpoch;
            try { redraw |= PrepareRegisteredTerrain(registered); }
            catch (Exception error) { Warn(error); }
        }
        if (european)
            try { if (Prepare(true)) redraw = false; } catch (Exception error) { Warn(error); }
        if (redraw)
            try { TilemapManager.instance?.triggerTMFullRefresh(); } catch (Exception error) { Warn(error); }
    }
}
