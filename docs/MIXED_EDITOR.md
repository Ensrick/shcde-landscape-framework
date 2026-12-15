# European mixed editor adapter, 0.2.0

Status: implemented development candidate, built and tested offline. The 0.3
candidate is now installed and file-verified locally through scripts; **in-game
behavior remains unverified.** See [the unattended setup record](UNATTENDED_SETUP_2026-10-15.md).
Independent review and owner acceptance
remain open. This supersedes the placement-disabled 0.1 GUI prototype. Related:
LF-001, LF-004, LF-005, LF-010, LF-011, LF-012, LF-013.

## Implemented path

The framework dropdown offers Crusader and the locally prepared European pack.
It changes editor icons/text and the template captured by subsequent placement
calls. Selection itself does not change stored terrain/objects, replace a native
sprite bank, or queue a world refresh.

The first native adapter enables earth, earth/stones, grass, oak, pine and
chestnut. 0.3.5 adds scrub, thick scrub, driven sand and beach (art already
covered by the loaded groups) and keeps height tools, the eraser and Back usable
under European without recording an identity; see the 0.3.5 changelog entry.
Supported tools retain native placement/occupancy/gameplay rules.
Since 0.3.6 no tool or menu is disabled: under European, structures and tools
without European art place natively and record no identity. Crusader restores
native controls/bindings. Native accepted painting can overwrite a previously
European cell without changing its neighbours' identities.

**Where clicks happen (0.3.7).** The editor issues every click on the engine
thread: `EngineInterface.run` takes the engine lock, calls
`EditorDirector.preDLLCallActions` (press/held/release switch, which calls
`PlaceMapperItem`), then `DLL_RunTick`, where the native brush writes cells.
The tool decision is therefore made on the engine thread, and native writes are
scoped by the Script Extender's `MapEditorR3EventHooks` (`OnSetTileType`,
`OnSetTileTypeToNone`, `OnVegetationPlace`, Pre/Post on the same thread) with
the tool and landscape of the click that requested them. 0.3.5/0.3.6 required
Unity's thread and recorded nothing.

**Editor icons (0.3.7).** At HUD load the framework reads the installed Crusader
`HUD_Main` and the player's imported SH1:DE `HUD_Main`, and under European every
editor button whose click places European or identical art shows SH1:DE's four
icon states for the same command (`EditorSkin`). Tools that still place Crusader
art (birch, animals, bushes, cactus) keep Crusader icons so an icon never shows
something the click does not place. Nothing derived from either HUD is stored in
the repository.

**Windowless self-test (0.3.7).** The installed build runs with
`-batchmode -nosound --landscape-verify-editor <folder>` through the Byzantine self-test
runner: `shcde-byzantine-mod/tools/selftest/run_headless.ps1 -Scenario L1`
(private desktop, install lock, WORK_LOG claim, memory floors, restore; its
CONVENTIONS.md section 10). Follow the [quiet test checks](../CONTRIBUTING.md#quiet-game-tests).
`tools/verify_editor_ingame.ps1`, which launched the
game itself, is retired and only refuses. `EditorSelfTest` opens a disposable
editor map, uses the real dropdown handler and tool buttons, issues clicks at the
engine's own click point, checks recorded identities and draw routing, places a
building under European, and saves result.txt, result.json and screenshots to
the runner's run folder (`lf-out`). Run it and inspect the screenshots before any
build goes to the owner.

## Structures and special buildings (0.3.8)

Every object a European placement can produce is either drawn European or
listed here as a tracked gap. Identity and art are separate: a placement records
the landscape chosen (or decided by rule) even where no European art exists yet,
so a later content pack (for example Smokelot's) applies without re-placing.

| Object | How its landscape is decided | European art today |
| --- | --- | --- |
| Ground tools (grass, earth, earth and stones, scrub, thick scrub, driven sand, beach) | Dropdown at paint time, per cell | SH1 `tile_land_macros` etc. (complete) |
| Rock tools (big rocks 1-5, rocks, boulders, iron, marsh, oil) | Dropdown at placement; brush cells that come to draw a rock/stone frame (marsh, oil: any frame), found by layer diff and frame watch | `tile_land3` (complete), `tile_rocks8` 1-544 (545-740 Crusader-only) |
| Trees: oak, pine, chestnut | Dropdown, per tree | SH1 trees (complete) |
| Shrubs 1A, 2A | Dropdown, per bush | SH1 `tree_shrub1/2` (identical sets) |
| Birch, cactus bushes 3A-3D | Dropdown, recorded | None yet (LF-027) |
| Deer, rabbit, crow, seagull | Dropdown, per animal for life; offspring inherit from a recorded parent within three tiles | SH1 bodies (identical sets) |
| Lion, camel slots | Recorded | SH1 puts wolf and bear here; animation mapping open (LF-025) |
| Goat, hyena, condor, crocodile | Recorded | No SH1 counterpart (content packs) |
| Buildings and towers (every structure with a building id; all frames and chevrons on the footprint) | Tiles bordering the footprint vote, tie = Crusader (adapter proposal) | `tile_castle`, `tile_buildings1/2` by frame name; a building with any piece SH1 lacks draws wholly Crusader (`LF_PLACE building ... SH1 lacks frame`), e.g. Arabian-only buildings |
| Walls (sides = `tile_walls` chevrons, walkway = ground frame) | The style of the wall the new wall joins (majority of touching walls, tie = Crusader); an unconnected new wall group follows the ground under and around it (owner rule) | `tile_walls` (all 35 Crusader frames), walkway via ground art |
| Tunnel holes (`anim_tunnels`), tunnellers' guild animation | Ground in the 3x3 block around the object | SH1 frames (identical sets) |
| Killing pits, pitch ditches | Ground of the cell | SH1 frames (identical sets) |
| Building overlays (flags, castle/drawbridge/goods/workshop animations) | Not routed yet | Crusader (LF-028) |

Decisions for buildings and walls are stored in the map (save metadata version 2),
so repainting ground later never restyles a standing building or wall. The
self-test places a tower on European and one on Crusader ground, a wall on
Crusader ground, a second wall extending it onto European ground (stays
Crusader) and a third wall alone on European ground (European).

Birch is deliberately unavailable: SH1 has 73 birch frames, Crusader has 148.
The other three tree families each have 148 names in both installed catalogs.
Guessing a pose correspondence would make wind/fall/rotation change appearance
unpredictably. The imported birch frames remain accessible as resources for a
future verified mapping.

The expanded European profile contains 3,966 inputs in the audited build:
1,648 macro terrain sprites, slope/transition/stone/cliff graphics, four tree
families and five GUI inputs. Source/target catalogs confirm complete name
coverage for the nine enabled native frame families; 75 birch names are absent
from SH1. This is frame coverage, not visual or animation acceptance.

## Native acceptance and preservation

The brush functions still execute their own footprint, random/rejection tests
and writes. Two read-only RedBird context observers run after acceptance:

| Audited native RVA | Meaning | Captured values |
| --- | --- | --- |
| `0x7082e` | Surface write after all rejection tests, including same-type repaint | native tile ID in RBP, row in R12 |
| `0x7aff0` | Accepted earth/cleanup write, after native surface writes | native tile ID in RBP, row already loaded in RDX |

These sites are distinct from the Byzantine reference's refresh helper and
`0x707db` observer. Snapshot and live bytes must both match before patching;
an already modified site is refused. Register values/flags and original native
instructions are preserved. No terrain type, fertility, occupancy or resource
value is written by the framework.

The supported managed assembly SHA-256 is
`bc8b6a395f01d48557db413600c8dd8d1fdfd3abdf97bfbbb68a3c56b04fd789`;
the native DLL SHA-256 is
`fbcb93195fc7efca9bdac5204852efdd76f9818f59a6711750d77c9cef2831e2`.
Unsupported managed builds fail before placement IL is changed. Unsupported
native builds/sites keep imported placement unavailable.

A finally-protected scope wraps the public `EngineInterface.PlaceMapperItem`.
It captures the landscape once, excludes hover/gameplay calls, blocks unsupported
imported commands and restores nested contexts even on exceptions/early returns.
Only accepted cells are tagged; nested surface cleanup does not recolor rejected
cells. Neighbour refreshes carry no new identity. No extra native brush detour or
SE-private brush-wrapper reflection is used.

Vegetation creation/deletion uses public Extender R3 notifications. Creation is
recorded only after a live native slot, global ID, coordinates and vegetation
kind all validate. The native allocator returns an array slot; the installed
`TryGetVegetationById` subtracts one and cannot be used for that return value.
The adapter reads the public vegetation span at the native slot after ABI/bounds
checks. Rejected placement cannot stamp an existing tree. Stale deletes cannot
erase a replacement with another global identity.

## Drawing and persistence

Managed IL composition captures native tile frame arguments and routes
`gameTile.GetTileData` output using the tile's saved logical coordinates. It does
not replace `GameMapTile`'s native source image or global sprite arrays. Native
building sprites do not inherit a landscape merely because they cover its soil.

World object sprite calls in `addUpdateOrg`, `addUpdatePixie` and `addUpdateFly`
forward to the original `SpriteMapping.SetBodySprite` exactly once. A renderer
binding applies the recorded style in Unity's camera callback after ordinary
draw modifiers. This avoids another detour on the Extender-owned body renderer
or reflection into GameMap's private dictionaries. The two direct cursor sprite
calls in `processTestMap` use the current editor selection instead of stored
world identity. Existing trees never consult the current dropdown selection.
Renderer lifetimes capture their style; a later placement at the same coordinate
does not restyle an already bound renderer. Pool enable/disable and public delete
paths retire bindings. Map/metadata epochs permit deliberate reload rebinding.

Imported images preserve source pivots and use the matching native sprite scale.
Textures/sprites are prepared on the Unity loading thread, cached privately and
retained for the process. World draw callbacks perform no file I/O or image
decoding. Complete coverage is required before tools become usable. Performance
and GPU/material behaviour still need measurement/visual review.

`PlacementState` persists sparse terrain IDs and object identities in versioned
LFSP v1 bytes. ModSaveDataAPI stores these in the map/save archive under
`Ensrick.LandscapeFramework.Placements`. The payload contains identities, never
graphics. Load is transactional; unknown landscape IDs survive, and corrupt or
future bytes are retained unchanged with imported editing disabled. Unload
clears per-map state. Saved-map gameplay also prepares imported rendering without
requiring the editor dropdown to be visible.
Object coordinates/kinds are the persistent anchors. Stored native global IDs
are lifetime hints; after load, unambiguous matching live objects rebind those
hints without changing style. Pooled render IDs are never persistent identities.

## Byzantine reference audit and compatibility

The owner identified the reference as **Byzantine Landscape for the expansion**.
The local `shcde-landscape-themes` reference was inspected at its frozen R5
placement implementation (`6bf5088`, `runtime/releases/tree_identity_r5`) and
its L-18 failure reviews. Those records establish the intended future-placement
workflow and document the earlier terrain-loader and tree-slot failures. Its
own full in-game acceptance was still open; it is not proof of this adapter.

No Byzantine art or private implementation is imported into the framework.
Existing Byzantine placements retain their renderer/metadata owners; this
adapter changes only cells/objects bearing its own saved IDs. Its separate legacy
dropdown has not been consolidated into the new framework. Set that older
selector to its native choice when testing this candidate's Crusader choice.
Combined Greek registration, hook ordering, shadows and rendering with that
plugin require live acceptance. No blanket compatibility claim is made.

## Build, local preparation and test setup

Use the [local installer workflow](LOCAL_INSTALLER.md) to build a fresh European
profile. A 0.1 starter library lacks the new world definition/graphics and is
rejected for imported placement. Rebuilding creates a new immutable revision and
preserves earlier ones. Do not hand-edit an old revision.

Build the code-only package from committed source with `tools/build_editor.ps1`.
No game/dependency binaries or generated graphics are copied into it. Its receipt
now also pins tilemap, MonoMod/Cecil, R3, RedBird and native game dependencies.
The host has Cecil 0.10.4 while several installed references name 0.11.4; MSBuild
reports MSB3277. The exact installed IL libraries pass the .NET Framework harness
below, but Unity binding must still be checked in game. No shared dependencies
were changed to hide that warning.

The receipt-based installer has installed the selected APIShared 0.9.2 dependency
and the 0.3.2 framework locally under the owner's unattended-testing authorization.
The existing 21 dependency files remain pinned. Actual headless Unity resource
preparation passed; visible painting/rendering acceptance is separate. See
[the freeze correction](FREEZE_FIX_2026-10-17.md) for exact results and limits.

After dependencies and the staged framework are deliberately installed, both
flags in `BepInEx/config/Ensrick.LandscapeFramework.cfg` are required:

```ini
[Prototype]
EnableEditorPresentation = true
EnableMixedPlacement = true
```

Both default to false. This is an experimental candidate, not a release tag.
Keep the entire installer folder together. Removal requires unchanged installed
files/receipt and retains the generated local library and all other plugins.

## Recorded offline checks

```powershell
py -3 -m unittest discover -s tests
dotnet run --project tests/Core.Tests/Core.Tests.csproj -c Release
dotnet run --project tests/Placement.Adapter.Tests/Placement.Adapter.Tests.csproj -c Release '-p:GameDir=PATH/TO/SHCDE' -- 'PATH/TO/Managed/Assembly-CSharp.dll'
local/python/Scripts/python.exe tools/verify_native_placement.py --native 'PATH/TO/CrusaderDE.dll' --out local/CHOOSE-FRESH-REPORT.json
```

The optional native audit uses pinned `tools/native-audit-requirements.txt`.
It executes the shipped acceptance kernels in Unicorn: 21 accepted/rejected/
same-type cases, plus allocator slots 1, 7 and 3999. Random/update helpers are
inert; the allocation visual callback is skipped after field writes. Footprint
iteration, live hook relocation, concurrency, Unity and Steam are not emulated.
The production hook guard bytes are checked against that DLL.

The managed adapter harness compiles the production IL adapter and installs its
hooks only on original synthetic methods. It checks normal/nested/throwing/early
return/rejected scopes, tile-return branches and exactly-once body forwarding.
It also rewrites the real wrapper in memory and audits real draw signatures;
the game assembly is never loaded/executed or written back. Pure tests cover
mixed identities, explicit native repaint, stale deletes, pooled reuse,
serialization, unknown packs and corrupt/truncated/future payloads.

## Owner acceptance still required

Use a disposable map and retain the original before testing:

1. Paint native terrain and plant native trees. Select European: existing content
   must retain its appearance; verify GUI names/icons and cursor preview.
2. Paint adjacent European grass/earth/stones, including repainting the same
   semantic type. Return to Crusader and repaint one cell only.
3. Place each enabled European tree beside native/Byzantine trees. Click occupied
   cells and map edges: rejected attempts must not change existing identities.
4. Change selections repeatedly; rotate the view. Inspect transitions, elevation,
   tree offsets, wind, shadows, transparency and any other active renderer mods.
5. Save/reload both map and savegame; play the saved map; enter a different map.
   Existing styles must survive and must not leak into the next map.
6. Check removal/missing-library behaviour on copies, then confirm the original
   native editor still works with the framework disabled.

Native undo/redo, clipboard/mass edits, arbitrary scenery/buildings, birch pose
conversion, replacement-object growth inheritance and multiplayer are not yet
supported. Existing-ID growth draws retain identity; a growth operation creating
a new global ID is not guessed as the old object. These need dedicated adapters
and acceptance before a general playable release. Independent review and the
owner's visible in-game verdict remain open.
