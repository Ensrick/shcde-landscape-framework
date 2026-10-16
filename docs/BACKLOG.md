# Implementation backlog

Scope clarified by the owner on 2026-10-15: an independent landscape framework,
an SH1:DE local graphics importer and European reference palette, with Smokelot's
custom-resource work as a separate consumer. Partial/offline work does not close
the in-game acceptance gates. See [implementation evidence](IMPLEMENTATION_2026-10-15.md).

| ID | Work | Acceptance evidence | State |
| --- | --- | --- | --- |
| LF-001 | Audit the intended Expansion dropdown and painting integration | Owner identified Byzantine Landscape; frozen R5 source/failure audit, distinct native sites and wrapper contracts recorded | Source audited; live coexistence open |
| LF-002 | Define the SH1:DE European reference pack and general pack boundary | Owner confirmed scope; full native terrain mapping and object behavior still need evidence | Scope confirmed; mapping open |
| LF-003 | Establish BepInEx/SE project and applicable APIShared adapters | .NET 4.8.1 consumer builds with SE 2.14.1/APIShared 0.9.2; exact build receipt; no vendored DLLs or art | Built; not installed or accepted |
| LF-004 | Implement template registry, selection and painting routing | Accepted native cells, finally-scoped placement and renderer routing; owner mixed-map verification pending | Native candidate built; live acceptance open |
| LF-005 | Implement object behavior and persistent identity | Validated vegetation creation/deletion, LFSP archive integration, map isolation and pure persistence checks | Candidate built; broader lifecycle/undo and live acceptance open |
| LF-006 | Verify compatibility, performance and failure behavior | Recorded matrix, bounded diagnostics, shared-hook coexistence and measured hot paths | Open |
| LF-007 | Build reproducible code-only and local final-mod packages | Reviewed commit, manifests/hashes, exclusions, installation and rollback checks | Open |
| LF-008 | Publish accepted framework independently of consumer packs | Framework release destinations/accounts selected by project owner; each pack author publishes their own pack | Open |
| LF-009 | Catalog and import SH1:DE graphical resources from the player's installation | Complete local catalog; sprite/texture exporter; preserved pivots; source/output hashes; failure tests | Sprite/texture tooling implemented; runtime consumption open |
| LF-010 | Add European to installed landscape choices | Crusader/European candidate; 3 ground tools and oak/pine/chestnut; per-placement identity; Greek integration separate | Built offline; installation/owner acceptance open |
| LF-011 | Expose reusable graphics to dependent mods | Validated runtime asset registry, stable IDs, dependency declarations and missing-asset diagnostics | Local library/lookup API built; native Steam and game acceptance open |
| LF-012 | Adapt selected landscape GUI with local SH1:DE resources | Counted Noesis extraction; two atlases and dictionaries; 7 audited tool bindings, 1,336 GUI crops; reversible editor presentation | Built and offline-verified; visual QA open |
| LF-013 | Provide player-side installer requiring both games | Steam discovery, local shared store, source/output integrity, code-only package, access checks and receipt removal | Prototype implemented; native Steam, GUI, independent review and publisher terms gates open |
