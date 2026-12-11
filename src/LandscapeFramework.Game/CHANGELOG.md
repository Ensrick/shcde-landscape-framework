# Landscape Framework game adapter

## Unreleased

- Keep the selected terrain brush active when switching landscapes. The next
  stroke uses the newly selected landscape.
- Prepare mapped European rock sprites before the European rock tools become
  usable. A one-cell Rocky or Boulders stroke can change the landscape of the
  same native feature while leaving its geometry intact.
- Registered editor packs can supply their own ground frame bindings. Maps can
  use those bindings alongside the European palette and retain both landscape
  identities in the existing map metadata.
- Added Moorland, an original flat-grass reference pack, and an opt-in editor
  test that saves and reopens a disposable map using both palettes.

## 0.3.14 candidate (2026-12-08; rig only, not installed)

- Editor self-test only; the runtime paths are unchanged from 0.3.11. From the 0.3.13 rig run (47 of 49 checks):
  - The moat checks read the tile's IsMoat property flag (`GameTileManagerAPI.HasTilePropertyFlag`), the state
    Bugfixes and QoL also tests. 0.3.13 read the moat work-task index, which the editor's clear-moat tool leaves
    in place (5 before and after the removal) while it clears the moat and the soil comes back. The index is
    still reported.
  - Open, not changed here: with Bugfixes and QoL loaded, wall C (a wall alone on European ground) stays
    undecided, since the tilemap never draws its cells through `RouteTile` within 15 s. Walls A and B are decided.
    Without Bugfixes and QoL the same check passed (0.3.11 rig run of 2026-12-04).

## 0.3.13 candidate (2026-12-07; rig only, not installed)

- Editor self-test only; the runtime paths are unchanged from 0.3.11. Fixes from the first rig run of 0.3.12
  (40 of 50 checks):
  - The mirror and moat spots now lie inside the map, which is the diamond |x - 400| + |y - 400| <= size / 2
    (Script Extender `IsTileInsideMapBounds`). 0.3.12 used corners of the bounding square, where the brushes
    write nothing. A new check requires every brush cell of the spots inside the map, and the spots sit on the
    side of the map centre away from the area the earlier checks paint.
  - The moat tools are recognised by the sub-action the engine assigns: MAPPER_MOAT selects MAPPER_DUGMOAT (45),
    MAPPER_ANTIMOAT selects MAPPER_UNDUGMOAT (44).
  - The wall checks wait up to 15 s until the walls are decided. Walls decide when the tilemap draws their
    cells, and in a slow batch-mode run wall C was still undrawn when 0.3.12 checked it.
  - The clear-moat and Bugfixes and QoL checks can no longer pass vacuously: the moat must have existed, and the
    soil byte must be non-zero before the moat and changed by it.

## 0.3.12 candidate (2026-12-07; rig only, not installed)

- Editor self-test only; the runtime paths are unchanged from 0.3.11. New co-install checks for the shared
  APIShared TerrainCellEditBroker (APIShared PR #203):
  - Mirrored brushes: the test switches the Script Extender's editor mirror tool to vertical tile-type
    mirroring, paints European grass and European land (the clear brush), and checks that both the clicked
    and the mirrored cells record European. The mirror tool is restored afterwards.
  - Moat restoration: European grass, an editor moat over it (MAPPER_MOAT), then the clear-moat tool
    (MAPPER_ANTIMOAT). The test reads the cell's soil byte and moat task on the engine thread before, with and
    after the moat. With Bugfixes and QoL loaded it requires the grass soil byte back after the removal.
- The class, files and exit rules of the self-test are unchanged; the checks run after the existing ones.

## 0.3.11 candidate (2026-12-04; rig only, not installed)

- Fix (0.3.9/0.3.10 regression): with the APIShared TerrainCellEditBroker in use, placement readiness still
  required the private accepted-cell hook, which is never created on that path. Every European tool therefore
  ran natively as "native-hooks-not-ready" and the editor self-test stopped at "placement hooks not ready"
  (rig run-20261204-092137). The broker registration now counts as the accepted-cell observer.
- The editor self-test START line names the plugin version (the assembly version stays 0.3.3.0).

## 0.3.10 candidate (2026-12-04; rig only, not installed)

- Editor self-test under the Byzantine self-test runner: when the command line carries `-byz-selftest`,
  the test writes result.txt/result.json and logs `LF_TEST stage=finished` but leaves the exit to the
  runner's driver (it no longer calls `QuitAfterShots`/`Application.Quit`). Argument and output-folder
  refusals log `LF_TEST stage=refused reason=...` and also leave the exit to the runner. The
  `stage=scheduled` line now names the exit owner. Standalone runs quit as before.

## 0.3.9 candidate (2026-12-04; rig only, not installed)

- When the installed APIShared provides `TerrainCellEditBroker` (APIShared draft PR #203), the
  accepted-cell observation uses it instead of patching 0x7082E/0x7AFF0 itself. It registers one
  `afterObservedWrite` observer that feeds the existing `Accepted(tileId, y, clear)` path; Landscape
  records the accepted tile and reads no terrain byte in the callback. Bugfixes and QoL's moat
  restoration can then share the paint site through the same broker.
- With an APIShared build that lacks the broker, the private hook installs exactly as in 0.3.8. If the
  broker refuses (for example, another owner holds a span), the reason is logged and the private hook
  is tried, which refuses in the same case as before.
- Not gameplay-tested. Acceptance: paint, clear, mirrored brushes and moat restoration with Bugfixes
  and QoL on the same APIShared build.

## 0.3.8 (2026-11-09)

**Owner test of 0.3.7 (2026-11-09):** ground and trees work. Open: the status text under the dropdown covers the landscape/buildings switch; animals still spawn Crusader; many rocks are still desert; a tower on European ground stays Crusader. Owner additions: special buildings such as tunneller holes must follow the landscape rule, with coverage tracked; walls take the style of the wall they join. The session log confirms the cause: `MAPPER_TOWER2`, `MAPPER_BIGROCK2`, the shrubs and every animal tool decided `result=native` (no identity).

Changes:
- The status text is no longer shown under the dropdown.
- Rock tools (big rocks 1-5, rocks, boulders, iron, marsh, oil) record the selected landscape for the brush cells that come to draw a rock or stone frame (groups 12 and 56; marsh and oil: any frame). Cells are found by a tile-layer diff over four engine ticks and by watching each brush cell's drawn frame for five seconds (big rocks are rock objects whose layers need not change). Ground around a rock keeps its own landscape, so a European rock on desert brings no patch of SH1 ground.
- Every animal and vegetation tool records the selected landscape for life: animals by native unit id and lifetime, offspring from a recorded parent of the same kind within three tiles. Deer, rabbit, crow, seagull and the two shrubs SH1 shares draw SH1 frames. Lion, camel, goat, hyena, condor, crocodile, birch and the cactus bushes are recorded but keep Crusader art: SH1 has no counterpart (goat, hyena, condor, crocodile, cacti), or its counterpart uses another animation layout (lion slot = wolf, camel slot = bear, birch 73 of 148 frames). Their icons stay Crusader.
- Buildings take a landscape from the tiles bordering their footprint (majority; a tie stays Crusader). This exact rule is the adapter's proposal; the owner asked for "the landscape rule" without fixing the details. Walls take the style of the wall they join; a new wall group that joins no wall follows the ground under and around it (owner rule). Tunnel holes and the tunnellers' guild animation follow the ground around them. Decisions are stored, so repainting ground later does not restyle a standing building or wall.
- SH1 frames for castle pieces, buildings, walls, rocks, killing pits, pitch ditches, tunnels, deer, rabbit, crow, seagull and shrubs load from the local library by exact frame name with SH1's own pivot, as ground and trees do (7,317 of 7,633 SH1 names have a Crusader frame; 162 MiB). Ground and trees publish first; these follow. A European building with any piece SH1 lacks draws wholly Crusader (logged), never a patchwork.
- Walls draw their sides as `tile_walls` chevrons and their walkway as a ground frame; the wall rule covers both.
- Save metadata version 2 adds units, buildings and walls; version 1 still loads.
- The engine-tick detour is installed at editor entry from Unity's thread. The first 0.3.8 self-test, which installed it at plugin load, ended without a report right after the main menu.

The in-game self-test found five further faults before the build reached the owner: the 10,000-row sanity cap counted the new frames (European art failed to load at all); an exact-size rule rejected every deer frame and parts of each tower (patchwork); wall records were dropped because walls are chevrons; rock tags spread to the surrounding ground; big rocks were missed. All fixed. Self-test of the installed build `0c9fa03` (2026-11-09, `local/ingame-tests/20261109-204640`): OVERALL PASS, 35 checks, screenshots inspected. The new checks: big rock, rocks, boulders and iron record European cells; shrubs 1A and 2A record European; a deer and rabbit herd (30 animals) records European and draws SH1 bodies; a tower on European ground is European and draws only SH1 pieces, a tower on desert stays Crusader; wall A on desert is Crusader, wall B extending it onto European ground stays Crusader, wall C alone on European ground is European. Owner in-game acceptance is open.

## 0.3.7 (2026-11-09)

**0.3.6 failed in the owner's test (2026-11-09):** painted grass and the editor GUI were still Crusader. Cause, from the log and the decompiled game: the editor issues every click on the engine thread (`EngineInterface.run` -> `EditorDirector.preDLLCallActions` -> `PlaceMapperItem`), and the native brush paints later in that engine tick. `WorldPlacement.Enter` required Unity's thread, so it ignored every real click (no `LF_PLACE decision` line in the log), and the paint observer saw no scope (`scope_command=none`).

Changes: clicks are decided on the engine thread; native brush and vegetation calls are scoped by the Script Extender's `MapEditorR3EventHooks` (`OnSetTileType`, `OnSetTileTypeToNone`, `OnVegetationPlace`) with the tool and landscape of the click that requested them. Every editor tool whose click places European or identical art now shows SH1:DE's icon for the same command (bound at HUD load from the installed Crusader HUD and the player's imported SH1:DE HUD; nothing derived from either game is stored here). Tools that still place Crusader art (birch, animals, bushes, cactus) keep their Crusader icons. Scrub, thick scrub and driven sand have no SH1 button, so their icon is drawn at run time from the European tile each paints (premultiplied for Noesis). New windowless in-game self-test (`tools/verify_editor_ingame.ps1`, `EditorSelfTest`) paints, plants and builds on a disposable editor map and saves screenshots, so builds are checked before the owner tests them.

Self-test of the installed build `4b357fe` (2026-11-09, `local/ingame-tests/20261109-181159`): OVERALL PASS, 20 checks. Every European ground tool records European and draws SH1 frames (grass 55/491, earth 55/333, earth and stones 55/186, scrub 55/839, thick scrub 55/1311, driven sand 55/725, beach 55/915); Crusader grass painted after switching back records Crusader; European oak, pine and chestnut are recorded and drawn with SH1 frames; a hovel places with European selected; 37 editor buttons show their European icons. Screenshots were inspected. Owner in-game acceptance is still open.

## 0.3.6 (2026-11-09)

**0.3.5 failed in the owner's test (2026-11-09):** after choosing European, the building options vanished, nothing in the landscape menu could be clicked, the tools still looked Crusader, and the log shows no European cell or tree was ever recorded. Causes, from the code and log: (1) while European art loaded (about 9.4 s after selection), `Refresh` disabled both editor menus (`BuildMenuGrid`, `MEMenuGrid`); (2) once loaded, `GateTools` disabled every `MAPPER_`/`STRUCT_` button without European art, including all structures and the `STRUCT_MENU_RETURN_*` navigation buttons; (3) `Enter` rejected every unsupported command, so structures could not be placed even when reached; (4) only 7 of about 60 editor buttons receive SH1 icons, and SH1's terrain/tree icons resemble Crusader's.

Changes: no editor button or menu is ever disabled. Under European, tools with European art paint European; structures, height/eraser/back and all tools without European art run natively and record no identity. European art starts loading when the editor opens. A European tool used before loading finishes still waits, so it never paints Crusader cells by accident. Bounded `LF_PLACE` log lines record each change of tool decision, every change in the scope of observed paint cells, and trees created outside a placement scope, so the next test shows where painting stops. Still open: why 0.3.5 recorded no European cell (the new lines decide it), the full SH1 editor GUI, European buildings/walls on European ground, and the remaining landscape families.

## 0.3.5 (2026-11-09)

Fix European tree frames: the game draws tree files 29-31, 70-72, 97 and 200 as `gmSprites[file][image - 1]` (`SpriteMapping.getBodyImage`), and those arrays hold the zero-based names `Tree_Oak-0` and up (`spriteLoader.addGMFile`, offset 0). Placed trees and the cursor preview looked up `image`, so every European tree showed the next pose, and the last pose (`image = 148`) found no European frame and fell back to the Crusader sprite. Both lookups now use `EuropeanTools.ObjectFrame`.

Enable European Scrub, Thick Scrub, Driven Sand and Beach. They draw only native groups 2, 3, 9, 12, 55 and 60, whose European coverage the loader already requires, so no library rebuild is needed; accepted cells are tagged European like grass and earth. The SH1 art in those slots is SH1's own: golden grass (Driven Sand), dry grass (Scrub), sandy gravel (Beach). Brush dispatch through the audited surface observer is unverified for these four; a cell that is not observed keeps its Crusader look.

Height tools (raise, lower, hill, mountain, min, equalise, mid/high plain), the eraser and Back stay usable while European is selected. They run natively and record no landscape identity.

Game assembly identity remains 0.3.3.0 for existing consumers. Core adds `EuropeanTools` with seven maintained checks. Installed 2026-11-09 from `a28a44e` with the packaged `-Action update` (exit 0; installed Game/Core/info.json match the build; 0.3.4 backed up outside BepInEx; library pointer and editor settings preserved). Owner in-game acceptance is open.

## 0.3.4 (2026-10-21)

Add bounded catalog diagnostics for captured-byte read/hash/encoding/parse and record publication, including identities from the loaded runtime, parser and actual hash provider. Each service captures and publishes at most two attempts and 22 additional bounded lines. Diagnostic failures preserve catalog results, retries and original exceptions.

Keep existing entitlement checks, resource/public API identities and Core unchanged. Package/file version is 0.3.4; Game assembly identity remains 0.3.3.0 for existing consumers. Add 22 actual-source fault cases to the maintained Core harness. This is an observability candidate; production qualification, installed Mono measurements and owner acceptance remain separate gates. Instrumentation can affect the existing elapsed measurement.

## 0.3.3 (2026-10-20)

Read metadata once, verify and parse the same bounded buffer, and avoid the normal UTF-8 manifest's UTF-16 copy. Preserve legacy decoding, validation and resource identities. Validate world metadata before publishing a reopened registry.

Add focused reader/reopen checks and record the already-referenced UnityEngine facade in build receipts. The committed candidate builds and passes static compatibility checks against the installed baseline. It is not installed: dependency currency, a rebuild against the approved current stack, guarded installation and actual silent launch/performance verification remain open. See [loading evidence](../../docs/FREEZE_FIX_2026-10-17.md#2026-10-20-catalog-read-correction).
