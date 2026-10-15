# Runtime source

`LandscapeFramework.Core` targets .NET Standard 2.0. It implements immutable
template bindings, stable namespaced IDs, selection, sparse per-cell identities,
undo/redo, deterministic LFMP v1 persistence and explicit missing-pack results.
It has no Unity, BepInEx, Script Extender, APIShared or artwork dependencies.

Build and exercise the core with .NET SDK 9.0.311:

```powershell
dotnet run --project tests/Core.Tests/Core.Tests.csproj --configuration Release
```

`LandscapeFramework.Game` is the initial .NET Framework 4.8.1 BepInEx adapter. It
consumes APIShared mission lifecycle and public SE UI binding/text processing.
It builds an additive dropdown, validates GUI pack hashes and game bindings,
loads atlas textures under private Noesis keys and adapts editor slot icons/text.
Imported placement/render adapters and native persistence are still pending.
See [editor prototype](../docs/EDITOR_PROTOTYPE.md) for build and verification.

The core targets Standard 2.0 because the game's .NET Framework runtime cannot
consume a Standard 2.1 assembly. The core does not prove native painting, game
undo/redo or in-game persistence. No automatic installation command is provided.

Keep reusable logic separate from SH1:DE import recipes, custom packs and native
adapters. See [the architecture](../docs/ARCHITECTURE.md) and
[dependency policy](../docs/DEPENDENCIES.md).
