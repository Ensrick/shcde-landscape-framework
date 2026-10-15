# Architecture and confirmed requirements

## Product contract

Landscape Framework is reusable code for SHCDE landscape packs. It runs as a
BepInEx plugin on SHCDE Script Extender. European Landscape, with Lord Smokelot's
artistic direction and artwork, is the first planned pack.

The owner requires the Expansion mod's editor approach: a dropdown selects the
landscape template used by subsequent painting and placement. Switching the
selection must not recolor or replace existing terrain or objects. Different
landscape templates must coexist on one map. Returning to the native template
must retain normal native painting behavior.

The exact Expansion reference version and dropdown/painting entry points have
not yet been audited. Its mechanism must be traced and tested before adopting
an integration. No equivalent behavior has been implemented in this repository.
The existing Ranger prototype and older landscape theme projects are not proof
that this specific workflow works.

## Intended boundaries

| Area | Responsibility |
| --- | --- |
| Core | Template registration, stable IDs, selection state, validation and placement decisions; no Unity or artwork ownership |
| BepInEx/SE adapter | Dependency readiness, editor integration, painting/placement routing and diagnostics |
| APIShared adapter | Applicable shared lifecycle, settings and hook coordination; use supported consumer APIs |
| Pack metadata | References to externally installed art and object definitions; no image bytes in Git |
| Persistence | Versioned template identity per painted area/object as needed; map selection alone is insufficient |
| Distribution | Code-only source/build artifacts; separate local final-mod assembly for Lord Smokelot's accounts |

These are design boundaries, not a prescribed project hierarchy or implemented
API. Public contracts and the runtime build layout follow concrete feature needs.
Do not impose dependencies between packs merely because they share this framework.

## Required engineering properties

- Template identity is stable and namespaced; UI order and translated names can change.
- Selecting a template changes future operations only. Persistent content records
  enough identity to survive selection changes, editor re-entry and save/reload.
- Missing/invalid packs produce explicit diagnostics and preserve map data;
  never silently substitute an unrelated template or overwrite saved identity.
- Loading local artwork must preserve Lord Smokelot's source files. Engineering
  may supply rendering, placement and object logic; artistic decisions remain his.
- Owned hooks, callbacks, UI objects and caches have documented lifetime/thread
  rules and coexist with the Expansion mod and other consumers.
- Native unsupported builds fail before modification. A visually successful
  paint operation alone does not establish persistence or multiplayer correctness.

## Unresolved before implementation

The owner will provide object-specific behavior and the first template scope.
The Expansion reference audit, actual required APIShared services, tested runtime
versions, per-placement persistence representation, packaging layout and missing
pack UX remain open. Record decisions with evidence rather than inventing APIs.
See [the backlog](BACKLOG.md).
