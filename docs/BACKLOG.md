# Implementation backlog

Scope clarified by the owner on 2026-10-15: an independent landscape framework,
an SH1:DE local graphics importer and European reference palette, with Smokelot's
custom-resource work as a separate consumer. Partial/offline work does not close
the in-game acceptance gates. See [implementation evidence](IMPLEMENTATION_2026-10-15.md).

| ID | Work | Acceptance evidence | State |
| --- | --- | --- | --- |
| LF-001 | Audit the intended Expansion dropdown and painting integration | Exact reference project/version, source or runtime entry points, lifetime/thread rules and a reproducible integration check | Open |
| LF-002 | Define the SH1:DE European reference pack and general pack boundary | Owner confirmed scope; full native terrain mapping and object behavior still need evidence | Scope confirmed; mapping open |
| LF-003 | Establish BepInEx/SE project and applicable APIShared adapters | .NET 4.8.1 consumer builds with SE 2.14.1/APIShared 0.9.2; exact build receipt; no vendored DLLs or art | Built; not installed or accepted |
| LF-004 | Implement template registry, selection and painting routing | Pure contracts and dropdown/GUI code tested; native painting and owner mixed-map verification pending | Partial, GUI prototype built |
| LF-005 | Implement object behavior and persistent identity | LFMP v1 terrain identities tested; native save/undo and objects pending | Partial, offline only |
| LF-006 | Verify compatibility, performance and failure behavior | Recorded matrix, bounded diagnostics, shared-hook coexistence and measured hot paths | Open |
| LF-007 | Build reproducible code-only and local final-mod packages | Reviewed commit, manifests/hashes, exclusions, installation and rollback checks | Open |
| LF-008 | Publish accepted framework independently of consumer packs | Framework release destinations/accounts selected by project owner; each pack author publishes their own pack | Open |
| LF-009 | Catalog and import SH1:DE graphical resources from the player's installation | Complete local catalog; sprite/texture exporter; preserved pivots; source/output hashes; failure tests | Sprite/texture tooling implemented; runtime consumption open |
| LF-010 | Add European to installed landscape choices | Desert, Greek where available and European coexist; saved cells preserve each identity; ownership-based local import works | Open |
| LF-011 | Expose reusable graphics to dependent mods | Validated runtime asset registry, stable IDs, dependency declarations and missing-asset diagnostics | Local library/lookup API built; native Steam and game acceptance open |
| LF-012 | Adapt selected landscape GUI with local SH1:DE resources | Counted Noesis extraction; two atlases and dictionaries; 7 audited tool bindings, 1,336 GUI crops; reversible editor presentation | Built and offline-verified; visual QA open |
| LF-013 | Provide player-side installer requiring both games | Steam discovery, local shared store, source/output integrity, code-only package, access checks and receipt removal | Prototype implemented; native Steam, GUI, independent review and publisher terms gates open |
