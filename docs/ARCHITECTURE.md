# Architecture and confirmed requirements

## Product contract

Landscape Framework is the owner's independent, general framework for adding
landscapes to SHCDE. The game adapter will run as a BepInEx plugin on SHCDE Script
Extender. Lord Smokelot's custom-resource work will be a separate consumer plugin
or pack. Other landscape creators use the same public contracts.

The first reference content source is SH1:DE. Players and modders who own SH1:DE
generate a local graphics pack from their installed game. The framework exposes
these graphics for reuse in SHCDE content and maps, and will provide a European
editor palette. Terrain, vegetation, scenery, buildings, units, animation frames
and UI graphics are in the intended library scope. Importing graphics does not
port unit AI, building mechanics, mission scripts or whole maps. Those require
separately verified behavior/format adapters.

The owner subsequently expanded the target to playable SH1 content in Crusader:
maps/invasions, campaigns (potentially as trails), optional original music/audio
and European Lord, Swordsman and Knight appearances. The 0.3 installer preserves
additional source media and exposes it through the local lookup API; this does
not implement those gameplay adapters. Appearance choices are independent of
editor brush selection and each other. SE/APIShared are used where their public
services apply; feature-specific compatibility code belongs here. See
[the conversion scope](SH1_COMPATIBILITY.md).

The owner requires the Expansion mod's editor approach: a dropdown selects the
landscape template used by subsequent painting and placement. Switching the
selection must not recolor or replace existing terrain or objects. Different
landscape templates must coexist on one map. Returning to the native template
must retain normal native painting behavior.

The 2026-10-15 editor requirement also changes GUI icons, rollover text and
placement previews to match the selected landscape. GUI selection is session
state, independent of saved terrain/object identity. Changing selection must
not queue world refreshes. Resource names and native UI bindings are validated;
switching back restores native values and bindings. SH1:DE GUI assets are imported
locally where needed, rather than replacing Crusader's global GUI atlas.

The owner identified the reference as Byzantine Landscape. Its frozen R5
placement implementation and failure audits were inspected. The new native
adapter uses distinct accepted-write sites and public consumers; it does not
copy that implementation or its art. The 0.2 mixed editor path is implemented
and tested offline, but equivalent live behavior and coexistence remain unverified.
See [the adapter audit](MIXED_EDITOR.md).

## Intended boundaries

| Area | Responsibility |
| --- | --- |
| Core | Template registration, stable IDs, selection state, validation and placement decisions; no Unity or artwork ownership |
| BepInEx/SE adapter | Dependency readiness, editor integration, painting/placement routing and diagnostics |
| APIShared adapter | Applicable shared lifecycle, settings and hook coordination; use supported consumer APIs |
| Import tools | Catalog installed SH1:DE resources, generate explicit source-to-logical-ID recipes, export locally and verify hashes |
| Pack metadata | References to locally imported or externally installed art and object definitions; no image bytes in Git |
| Persistence | Versioned template identity per painted area/object as needed; map selection alone is insufficient |
| Distribution | Framework code and metadata; SH1:DE graphics generated locally; each custom pack's publication belongs to its author |

`src/LandscapeFramework.Core` implements the pure registry and terrain identity
contracts. `tools/sh1de_bridge.py` implements catalog and graphics import tooling.
`LandscapeFramework.Game` now supplies the editor presentation prototype and
startup-only pack registration API. A first native placement/render adapter now
stores terrain and tree identity through ModSaveDataAPI; wider object lifecycles
and live game acceptance remain pending. Do not impose
dependencies between packs merely because they share this framework.

## Required engineering properties

- Template identity is stable and namespaced; UI order and translated names can change.
- Selecting a template changes future operations only. Persistent content records
  enough identity to survive selection changes, editor re-entry and save/reload.
- Missing/invalid packs produce explicit diagnostics and preserve map data;
  never silently substitute an unrelated template or overwrite saved identity.
- Loading or importing artwork preserves its source files. Framework code owns
  registration and placement, while each pack author owns their artistic choices.
- Never use Unity object path IDs, numeric SH1 unit IDs or dropdown positions as
  portable semantic identities. Import recipes pin a source fingerprint; the pack
  exposes separately chosen namespaced IDs. Updating source requires mapping review.
- Owned hooks, callbacks, UI objects and caches have documented lifetime/thread
  rules and coexist with the Expansion mod and other consumers.
- Native unsupported builds fail before modification. A visually successful
  paint operation alone does not establish persistence or multiplayer correctness.

## Remaining runtime integration

Source reference audit, coordinate binding, LFSP game archive integration and
a first renderer adapter now exist. Live coexistence, native saves, visual/pose
acceptance, broader object lifecycles, clipboard/undo and multiplayer remain open.
LFMP v1 remains the separate pure terrain contract; LFSP v1 records the native
adapter's terrain/object identities. Neither format contains graphics.
Record decisions with evidence rather than inventing APIs.
See [the backlog](BACKLOG.md).
