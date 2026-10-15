# Runtime source

`LandscapeFramework.Core` targets .NET Standard 2.1. It implements immutable
template bindings, stable namespaced IDs, selection, sparse per-cell identities,
undo/redo, deterministic LFMP v1 persistence and explicit missing-pack results.
It has no Unity, BepInEx, Script Extender, APIShared or artwork dependencies.

Build and exercise the core with .NET SDK 9.0.311:

```powershell
dotnet run --project tests/Core.Tests/Core.Tests.csproj --configuration Release
```

The game adapter will be a separate BepInEx plugin on SHCDE Script Extender,
consuming applicable APIShared services. No such adapter, editor UI, runtime
asset loader or installation command exists yet. The core does not prove native
painting, game undo/redo or in-game persistence.

Keep reusable logic separate from SH1:DE import recipes, custom packs and native
adapters. See [the architecture](../docs/ARCHITECTURE.md) and
[dependency policy](../docs/DEPENDENCIES.md).
