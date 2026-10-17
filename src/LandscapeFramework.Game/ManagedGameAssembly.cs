using System;
using System.IO;
using System.Reflection;
using Mono.Cecil;

namespace LandscapeFramework.Game;

internal static class ManagedGameAssembly
{
    internal static string InstalledFile(Assembly loaded, string managedDirectory)
    {
        const string name = "Assembly-CSharp";
        if (loaded == null || loaded.GetName().Name != name)
            throw new InvalidOperationException("Expected the loaded Assembly-CSharp game assembly.");
        if (string.IsNullOrWhiteSpace(managedDirectory))
            throw new InvalidOperationException("BepInEx did not provide the game's managed directory.");
        // Preloaders can load patched assembly bytes, leaving Assembly.Location
        // empty. Use BepInEx's installed managed directory, and verify the loaded
        // module identity before the caller applies its existing disk hash gate.
        string path = Path.Combine(Path.GetFullPath(managedDirectory), name + ".dll");
        using var module = ModuleDefinition.ReadModule(path);
        if (module.Assembly == null || module.Assembly.Name.FullName != loaded.GetName().FullName ||
            module.Mvid != loaded.ManifestModule.ModuleVersionId)
            throw new InvalidOperationException("Loaded game assembly does not match the installed managed module; restart or use a supported build.");
        return path;
    }
}
