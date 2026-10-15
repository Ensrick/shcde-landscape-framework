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

The exact Expansion reference version and dropdown/painting entry points have
not yet been audited. Its mechanism must be traced and tested before adopting
an integration. Offline selection and painting identities are implemented;
equivalent in-game behavior has not been implemented in this repository.
The existing Ranger prototype and older landscape theme projects are not proof
that this specific workflow works.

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
startup-only pack registration API. Native placement/render adapters, object
lifecycle routing and game save integration remain pending. Do not impose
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

The Expansion reference audit, actual required APIShared services, tested runtime
versions, terrain frame/semantics mapping, native coordinate binding, game save
integration, object lifecycles, packaging and missing-pack UX remain open. LFMP v1
persists pure per-cell identity; its use inside game archives is not implemented.
Record decisions with evidence rather than inventing APIs.
See [the backlog](BACKLOG.md).
