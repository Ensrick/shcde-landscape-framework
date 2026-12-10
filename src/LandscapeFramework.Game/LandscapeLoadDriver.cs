using System;
using UnityEngine;

namespace LandscapeFramework.Game;

// A process-owned component, independent of the disposable BepInEx entry shell.
// Enabled only during loading. File work never runs in Update.
internal sealed class LandscapeLoadDriver : MonoBehaviour
{
    private Func<bool>? pump;
    private Action? stop;
    internal static void Begin(Func<bool> pump, Action stop)
    {
        var owner = CreateOwner("LandscapeFramework.AssetLoading");
        var driver = owner.AddComponent<LandscapeLoadDriver>();
        driver.pump = pump; driver.stop = stop;
    }
    internal static GameObject CreateOwner(string name)
    {
        var owner = new GameObject(name);
        DontDestroyOnLoad(owner);
        return owner;
    }
    private void Update()
    {
        if (pump != null && pump()) return;
        pump = null; stop = null; enabled = false; Destroy(gameObject);
    }
    private void OnDestroy() { stop?.Invoke(); stop = null; pump = null; }
}
