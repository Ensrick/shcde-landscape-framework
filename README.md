# Landscape Framework

A general framework for adding landscapes and graphical resources to
**Stronghold Crusader: Definitive Edition**. The prototype game adapter is a
**BepInEx plugin on SHCDE Script Extender**, using applicable APIShared services.

The intended editor workflow follows the Expansion mod: choose a landscape
template from a dropdown, then paint with that template. The selection applies
to subsequent painting and placement. Existing painted areas and objects retain
their identities, allowing multiple landscapes on one map. This is a core design
requirement; a map-wide terrain reskin does not satisfy it.

**This is the owner's independent framework project.** Lord Smokelot's custom
landscape will be a separate pack/plugin consuming it. His project does not own
the framework or determine its publication accounts.

The first reference integration is **SH1:DE European**: players and modders who
own Stronghold: Definitive Edition generate a local graphics pack from their
installation. Other mods can reference the imported graphics through stable
logical asset IDs. Framework downloads contain code and metadata; game graphics
are imported locally. Custom landscape packs use the same registration model.

**Implemented:** a local Unity graphics catalog/import CLI and a game-independent
C# template registry, per-cell painting identity, undo/redo and versioned
persistence. The inspected SH1:DE installation contains 83,202 sprites and 112
textures; a 1,648-sprite terrain pack has been imported locally.

**Editor prototype:** a BepInEx adapter now builds against the selected game,
Script Extender and APIShared assemblies. Its editor-only dropdown adapts seven
European terrain/tree GUI slots from locally imported SH1:DE resources. The GUI
import includes counted Noesis XAML extraction and two atlas textures; 1,336 icon
crops validate. The prototype is disabled by default. The 0.3 candidate has been
installed and file-verified locally using scripts; visual/gameplay acceptance
remains open.

**Startup correction (0.3.1):** a real 0.3.0 game log exposed an empty loaded
assembly path that prevented editor initialization. All affected build checks now
resolve the installed managed module and compare its identity to the loaded
module before applying their existing hash guards. Regression tests pass;
in-game restart/acceptance is still required. See
[the startup correction](docs/STARTUP_FIX_2026-10-17.md).

**European loading correction (0.3.2):** the owner reported a freeze when choosing
European. The frame loader now reads verified files in the background and creates
textures in bounded Unity frame batches, with progress and stage diagnostics.
Full-data software checks and actual headless Unity/Noesis resource probes pass.
GUI interaction and mixed painting acceptance remain open. Results are
described in [the freeze investigation](docs/FREEZE_FIX_2026-10-17.md).

**Mixed editor candidate (0.2):** accepted-cell observation, per-placement terrain
and tree identity, local renderer routing, cursor previews and map/save metadata
are implemented for three ground tools and oak/pine/chestnut. It remains disabled
by default. The 0.3 candidate is installed locally, with in-game acceptance still
open. Birch, further object
families, undo/clipboard, replacement growth and multiplayer remain open. See
[the mixed editor adapter](docs/MIXED_EDITOR.md) for exact scope and tests.

**Guided installer (0.3):** detects both Steam games, BepInEx and its startup
loader, SE and APIShared; reports all missing/incompatible requirements before
conversion. One action builds a local library and installs/updates the framework.
It can import all graphics/GUI plus original maps, music, videos, text and
embedded audio source data. Updates preserve a receipt-verified backup outside
BepInEx; removal preserves the content library and other mods. Editor activation
is an explicit setup option. No game assets ship in the installer.
See [player-side installation](docs/LOCAL_INSTALLER.md).

**Unattended installation:** the packaged PowerShell launcher and `--headless`
mode support automatic game detection, setup, integrity verification and removal
without importing the GUI or opening prompts. Logs and JSON results record the
outcome and return code. A separately supplied, hash-pinned official APIShared
archive can install that missing dependency explicitly; it is not bundled.
See [the local script validation record](docs/UNATTENDED_SETUP_2026-10-15.md).

**Local content tools:** build a library independently of framework installation
with the packaged importer. Current source also provides a read-only library
inventory and optional WAV export for embedded audio. See
[local import and export commands](docs/LOCAL_INSTALLER.md).

**Expanded target:** playable SH1 maps, invasions and campaigns in Crusader,
separate music/audio choices, and independent European/Crusader appearances for
the Lord, Swordsman and Knight. These gameplay adapters and the in-game options
menu are **not implemented**. Imported original maps and FSB audio remain marked
as needing conversion. See [SH1 compatibility scope](docs/SH1_COMPATIBILITY.md).
Publisher permission for cross-game reuse remains unverified.

## Repositories and distribution

- [GitHub](https://github.com/Ensrick/shcde-landscape-framework): primary development and review.
- [GitLab](https://gitlab.com/ensrick7/shcde-landscape-framework): matching source mirror and CI.
- Framework release ownership belongs to this project. Release destinations and
  listing accounts are not configured. Each pack author manages their own pack.

Both repositories start private. Source code and project documentation use the
[MIT license](LICENSE). Artwork retains its creator's separate rights; see
[NOTICE](NOTICE). A repository license grants no rights to downloaded artwork.

## Development

Git, Python 3.11+ and .NET SDK 9.0.311 are used for development checks. On Windows:

```powershell
git clone https://github.com/Ensrick/shcde-landscape-framework.git
cd shcde-landscape-framework
git remote add gitlab https://gitlab.com/ensrick7/shcde-landscape-framework.git
git config core.hooksPath .githooks
py -3 -m unittest discover -s tests -v
dotnet run --project tests/Core.Tests/Core.Tests.csproj --configuration Release
py -3 tools/check_repository.py --history
```

On other platforms, use `python3` in place of `py -3`. The repository checker
examines staged Git objects; stage intended changes before running it locally.
The pre-push hook checks tracked source and reachable history before a push.
GitHub and GitLab run the same checks. These checks cover repository hygiene;
they do not test game behavior or substitute for a runtime build.

Runtime development will require a legitimate game installation, BepInEx, the
[Script Extender](https://gitlab.com/rawra-stronghold-crusader/shcde-script-extender),
and applicable services from
[Serp's APIShared](https://github.com/SHCDE-APIShared/APIShared).
Game and dependency assemblies are referenced locally and are never vendored.
The runtime toolchain and tested version matrix will be pinned with the first
implementation. See [dependency policy](docs/DEPENDENCIES.md).

## Start here

- [Contributing](CONTRIBUTING.md): engineering, review, verification and completion standards.
- [Architecture](docs/ARCHITECTURE.md): painting contract and ownership boundaries.
- [SH1:DE importer](docs/SH1DE_IMPORT.md): local catalog, graphics recipes and pack checks.
- [Local installer](docs/LOCAL_INSTALLER.md): player workflow, shared resource IDs and ownership checks.
- [Initial implementation](docs/IMPLEMENTATION_2026-10-15.md): verification and open runtime gates.
- [Editor prototype](docs/EDITOR_PROTOTYPE.md): GUI contract, runtime build and pending placement integration.
- [Mixed editor candidate](docs/MIXED_EDITOR.md): accepted painting, object identity, rendering and remaining acceptance.
- [Registered terrain packs](docs/REGISTERED_TERRAIN_PACKS.md): create and register a second editor landscape.
- [Dependencies](docs/DEPENDENCIES.md): Script Extender and APIShared integration.
- [Release process](docs/RELEASING.md): source synchronization, packaging and account ownership.
- [Backlog](docs/BACKLOG.md): planned work and explicit acceptance gates.
