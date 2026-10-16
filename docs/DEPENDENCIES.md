# Dependency policy

## Runtime stack

The eventual runtime is a BepInEx plugin using the
[SHCDE Script Extender](https://gitlab.com/rawra-stronghold-crusader/shcde-script-extender).
Use [Serpens66's APIShared](https://github.com/SHCDE-APIShared/APIShared) where
its public services match the feature. Landscape-specific behavior stays in this
consumer; shared hook ownership stays with the service that already owns it.

APIShared can be consumed without SerpsModsHost. Reference `APIShared.dll` with
`Private=false`, declare its actual required plugin version, and use one centrally
installed copy under `BepInEx/plugins/APIShared_Serp`. Register with this plugin's
own stable GUID. Follow upstream readiness, thread and process-lifetime contracts.
Never compile its implementation into this assembly or add competing detours.

Useful upstream references:

- [API catalog](https://github.com/SHCDE-APIShared/APIShared/blob/main/docs/API_CATALOG.md)
- [Third-party integration guide](https://github.com/SHCDE-APIShared/APIShared/blob/main/docs/THIRD_PARTY_GUIDE.md)
- [Consumer examples](https://github.com/SHCDE-APIShared/APIShared/tree/main/examples/ThirdPartyMod)
- [MIT license](https://github.com/SHCDE-APIShared/APIShared/blob/main/LICENSE)

The inspected catalog offers lifecycle/settings/coordination services; it does
not establish a ready-made landscape painter. Audit the exact service and
published assembly used by each feature. A development checkout may expose APIs
that its latest published release does not contain.

## Evidence recorded at setup (2026-10-15)

| Evidence | Value |
| --- | --- |
| APIShared local source inspected | `07089d1e944d155adeb2a519af7c07734abe2206` |
| Published release checked | [APIShared/v0.9.2](https://github.com/SHCDE-APIShared/APIShared/releases/tag/APIShared/v0.9.2) |
| Release source commit | `c7b210f007035ff8edaf4d359a21f7bfbcbe479d` |
| Published ZIP SHA-256 reported by GitHub | `a83714eb5ffaf24b6042cae4c972f0037c11169fdf25d3a1fe912e0d08c53097` |

This is source/release metadata evidence, not a tested runtime dependency lock.
The ZIP was not installed or executed. No minimum Landscape Framework dependency
versions are claimed yet. The selected APIShared release notes require Script
Extender 2.14.0 or newer; our own tested combination will be established before
the first runtime release.

## Build and upgrade contract

The implemented pure core targets .NET Standard 2.0 with C# 10, built using
.NET SDK 9.0.311 pinned by `global.json`. The executable contract harness targets
.NET 9 and uses no test packages. Standard 2.0 is required for the .NET Framework
4.8.1 game adapter; Standard 2.1 cannot be consumed by that runtime. GitHub and
GitLab CI are configured to run the pure contracts;
remote execution of this change has not been observed.

The optional offline graphics importer uses UnityPy 1.25.4 in an isolated local
Python environment. Its resolved dependencies are pinned in
`tools/import-requirements.txt`. Unit tests do not require UnityPy or game files.
The recorded local import used Python 3.13; other supported Python environments
still need importer validation. This does not install shared game dependencies.

The editor prototype builds against installed SHCDE 2.8.0.2, BepInEx 5,
SHCDE-SE 2.14.1 and the published APIShared 0.9.2 assembly. The APIShared release
archive was downloaded locally and its SHA-256 matches the release evidence
above. It was not installed. Runtime references have copy-local disabled; the
core project reference is this project's own assembly. `tools/build_editor.ps1`
records the source commit and hashes of the actual referenced dependencies.
This is a successful consumer build, not an in-game-tested compatibility matrix.

The local content API also references the game's installed Steamworks.NET
assembly with copy-local disabled. It uses SHC's initialized client for both
subscription/installation checks, never a standalone Steam login or app-ID
override. Native runtime verification remains open. Windows installer packaging
uses Python 3.13.5 and PyInstaller 6.22.3 with the resolved build environment in
`tools/installer-requirements.txt`; importer requirements remain separate.

The 0.2 native candidate also references the installed MonoMod/Cecil, R3, RedBird,
tilemap and logging abstractions, with copy-local disabled. Its exact managed and
native game hashes and the installed Cecil version warning are recorded in
[MIXED_EDITOR.md](MIXED_EDITOR.md). No shared library was changed. The adapter
refuses newer Extenders exposing GameMapperAPI until that supported owner API is
consumed; it does not layer an alternate placement owner over it.

Pin compiler/SDK, target framework, language version, package versions and the
tested game/BepInEx/SE/APIShared matrix when runtime code is introduced. Resolve
game and dependency references from explicit local properties, with copy-local
disabled and useful missing-reference errors. Do not depend on sibling source
checkouts, absolute personal paths or unpublished APIs for a normal consumer build.

Record exact versions and assembly hashes in a release receipt. Keep third-party
binaries and game assemblies outside Git. Upgrades require compatibility analysis,
focused regression tests and a repeat of affected in-game acceptance scenarios.
Do not update a shared game installation during repository setup or CI.
