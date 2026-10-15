# Implementation backlog

Scope clarified by the owner on 2026-10-15: an independent landscape framework,
an SH1:DE local graphics importer and European reference palette, with Smokelot's
custom-resource work as a separate consumer. Partial/offline work does not close
the in-game acceptance gates. See [implementation evidence](IMPLEMENTATION_2026-10-15.md).

| ID | Work | Acceptance evidence | State |
| --- | --- | --- | --- |
| LF-001 | Audit the intended Expansion dropdown and painting integration | Exact reference project/version, source or runtime entry points, lifetime/thread rules and a reproducible integration check | Open |
| LF-002 | Define the SH1:DE European reference pack and general pack boundary | Owner confirmed scope; full native terrain mapping and object behavior still need evidence | Scope confirmed; mapping open |
| LF-003 | Establish BepInEx/SE project and applicable APIShared adapters | Clean consumer build, explicit dependencies, recorded versions/hashes; no vendored DLLs or art | Open |
| LF-004 | Implement template registry, selection and painting routing | Pure C# contracts tested; game dropdown, painting hooks and owner mixed-map verification pending | Partial, offline only |
| LF-005 | Implement object behavior and persistent identity | LFMP v1 terrain identities tested; native save/undo and objects pending | Partial, offline only |
| LF-006 | Verify compatibility, performance and failure behavior | Recorded matrix, bounded diagnostics, shared-hook coexistence and measured hot paths | Open |
| LF-007 | Build reproducible code-only and local final-mod packages | Reviewed commit, manifests/hashes, exclusions, installation and rollback checks | Open |
| LF-008 | Publish accepted framework independently of consumer packs | Framework release destinations/accounts selected by project owner; each pack author publishes their own pack | Open |
| LF-009 | Catalog and import SH1:DE graphical resources from the player's installation | Complete local catalog; sprite/texture exporter; preserved pivots; source/output hashes; failure tests | Sprite/texture tooling implemented; runtime consumption open |
| LF-010 | Add European to installed landscape choices | Desert, Greek where available and European coexist; saved cells preserve each identity; ownership-based local import works | Open |
| LF-011 | Expose reusable graphics to dependent mods | Validated runtime asset registry, stable IDs, dependency declarations and missing-asset diagnostics | Import manifest implemented; game API open |
