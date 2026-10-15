# Initial SH1:DE tooling and landscape core

Date: 2026-10-15. Branch: `feature/sh1de-asset-packs`.
Related work: LF-002, LF-004, LF-005, LF-009, LF-011.

## Scenario and acceptance boundary

The framework owner wants modders and players to reuse SH1:DE graphical resources
from their own installation and add landscape packs to SHCDE. European will be a
reference palette; Smokelot's custom resources will be an independent consumer.
Choosing a landscape must affect subsequent placements while existing content
retains its appearance, including mixed landscapes saved on the same map.

This change supplies an offline importer and pure terrain identity model. Its
acceptance criteria are a complete local catalog, explicit import recipes,
preserved sprite geometry metadata, source/output hash validation, independent
palette selection/paint identity, versioned round trips and retained missing-pack
identities. The in-game scenario remains open; this is not a runtime release.

## Implemented

- `tools/sh1de_bridge.py`: scan, find, recipe, import and verify commands.
  SHA-256 source fingerprinting includes resource companions and StreamingAssets.
  Recipes bind explicit logical IDs to exact source locators. Imports export
  sprites/textures into PNGs and preserve source sprite pivots, rectangles, borders
  and pixels per unit. Staging prevents failed decodes from producing partial packs.
- `LandscapeFramework.Core`: immutable template bindings, stable IDs, selection
  and sparse per-cell painting, explicit native/missing/imported resolution,
  identity undo/redo and deterministic LFMP v1 persistence. Batch coordinates are
  validated before mutation. Native/default painting removes explicit overrides.
- Scope, ownership and release documents now distinguish the owner's framework,
  the SH1:DE reference integration and Smokelot's consumer work.

The core owns no native hooks, Unity sprites, filesystem loaders or gameplay
terrain data. Undo/redo applies only to its identity state; a game adapter must
coordinate it with native editing. Selection/history are session state and reset
after loading. All calls belong to one editor thread. Pack registration copies
bindings and rejects duplicate IDs. Saved data is little endian, dimension-bounded
and rejects unknown versions, duplicate/invalid IDs, invalid cells and truncation.

## Local evidence

Environment: Windows, Python 3.13, UnityPy 1.25.4 and the pinned importer
requirements; .NET SDK 9.0.311. Core output: .NET Standard 2.1, Release.

| Check | Result |
| --- | --- |
| Python unit suite | 20 tests passed (8 repository-policy, 12 importer contracts) |
| C# contract harness | 24 assertions passed |
| Installed SH1:DE scan | 457 source files, 87,965 Unity objects, no scan/name errors |
| Supported graphics inventory | 83,202 sprites and 112 Texture2D objects |
| Local terrain import | 1,648 `tile_land_macros` sprites, 7,967,833 PNG bytes |
| Local terrain verification | All 1,648 graphics hashes passed; every sprite has pivot metadata |
| Representative non-terrain import | 6 sprites (archer, bear, oak, buildings, castle, shoreline) and 2 textures imported and hash-verified |
| Full graphics recipe | 83,314 entries; qualified IDs disambiguate duplicate texture names |
| Full graphics extraction | Not run |
| Game files or shared dependencies modified | None |
| Game launched or desktop controlled | No |
| Native/runtime build, install or in-game acceptance | Not performed; adapter absent |
| Independent review | Not available; pending, self-review is not independent review |
| Remote CI | Configured; this change has not been pushed or remotely verified |

Source fingerprint:
`151a2f8782366cf7d567866e1df21fbae78070ec8f7dbed0ba768e14159d222d`.
It identifies the catalog's file table, not a portable game version or proof of
ownership. Local evidence is under ignored `local/sh1de/`: `catalog.json`,
`terrain-recipe.json`, `terrain-pack/pack.json`, `all-graphics-recipe.json`,
`representative-recipe.json`, `representative-pack/pack.json`.
No extracted graphics, complete game catalog or game binaries are staged in Git.

Verification commands, from repository root:

```powershell
py -3 -m unittest discover -s tests -v
dotnet run --project tests/Core.Tests/Core.Tests.csproj --configuration Release
local/python/Scripts/python.exe tools/sh1de_bridge.py verify --pack local/sh1de/terrain-pack
git diff --check
py -3 tools/check_repository.py --history
```

The repository policy reads staged Git objects; intended paths must be staged
before that last command. Committed-source checks are repeated after committing.

## Remaining runtime gates

1. Identify/audit the exact Expansion landscape mod, Greek dropdown integration,
   hook owner and supported versions. The reference has not been identified.
2. Map the full SH1 terrain set to Crusader semantic roles and render frames.
   Names or matching array indices alone are not evidence of compatibility.
3. Build the BepInEx/SE consumer with applicable APIShared services and real
   dependency hashes. Register locally generated resources without global swaps.
4. Bind native paint transactions and map coordinates to the pure cell identities;
   resolve appearance per cell, including heights, slopes, shoreline and shadows.
5. Connect LFMP metadata to native map/save archives. Verify re-entry, rotation,
   copy/paste, native undo/redo, absent packs and failed or cancelled placements.
6. Add vegetation/object/building lifecycle identity and public resource APIs.
   Imported graphics do not supply SH1-only gameplay semantics.
7. Independently review the implementation, test real mixed landscapes with the
   owner, and establish packaging/install/rollback. Multiplayer needs separate
   deterministic verification and is not advertised.

Removing the uninstalled local tools/core is sufficient rollback for this change;
there is no game installation to roll back. Retain generated pack receipts and
the source game unchanged. Pending runtime gates remain visible in the backlog.
