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
| LF-010 | Add European to installed landscape choices | Crusader/European candidate; 3 ground tools and oak/pine/chestnut (0.3.5: +scrub, thick scrub, driven sand, beach; height/eraser pass-through; tree frame index fix); per-placement identity; Greek integration separate | 0.3.5 installed 2026-11-09; owner acceptance open |
| LF-011 | Expose reusable graphics to dependent mods | Validated runtime asset registry, stable IDs, dependency declarations and missing-asset diagnostics | Local library/lookup API built; native Steam and game acceptance open |
| LF-012 | Adapt selected landscape GUI with local SH1:DE resources | Counted Noesis extraction; two atlases and dictionaries; 7 audited tool bindings, 1,336 GUI crops; reversible editor presentation | Built and offline-verified; visual QA open |
| LF-013 | Provide player-side installer requiring both games | Steam discovery, local shared store, source/output integrity, code-only package, access checks and receipt removal | Prototype implemented; native Steam, GUI, independent review and publisher terms gates open |
| LF-014 | Guided setup and safe updates | Component checks, one-action conversion/install, explicit editor activation, backups and failed-update rollback | Implemented in 0.3; packaged GUI/owner review open |
| LF-015 | Import source maps/music/audio/media | Versioned IDs, source hashes, source-only flags and Steam-gated enumeration/lookup | Implemented in 0.3; playback/gameplay adapters separate |
| LF-016 | Convert SH1 maps, invasions and objectives | Source/target readers, explicit mappings, separate converted outputs and mission equivalence | Open |
| LF-017 | Play SH1 campaigns, potentially as trails | Ordered inventory, briefings, rules, unlocks, progress and per-mission gameplay acceptance | Open |
| LF-018 | European Lord/Swordsman/Knight appearance choices | Independent cosmetic settings, complete verified animation/owner-colour mappings, native fallback and saved-state tests | Open |
| LF-019 | Independent Crusader/SH1 music and audio choices | Decoding, event routing, lifecycle, playback and fallback tests through supported public services | Open |
| LF-020 | In-game compatibility options menu | Registered settings/menu controls for the implemented appearance/audio adapters; feature availability shown accurately | Open |
| LF-021 | Reduce eager local catalog loading memory and validate one captured manifest buffer | Installed0.3.3 uses bounded captured bytes and atomic reopen validation. 0.3.4 adds bounded phase/runtime/provider diagnostics with two-attempt/22-line service limits; private reader/fault/catalog parity checks pass. See [loading correction](FREEZE_FIX_2026-10-17.md#2026-10-21-bounded-catalog-diagnostics-candidate). | Source candidate; committed production/package/cohort qualification, installation/Mono measurements and owner acceptance remain separate gates |
| LF-022 | SH1:DE-style editor GUI for every landscape, terrain and animal tool (editor only; decision 0006) | Each enabled European tool shows an icon matching what it places; SH1 art where a verified match exists, original icons otherwise; gameplay HUD stays Crusader | In progress (0.3.7): 34 tools take SH1 icons by command, scrub/thick scrub/driven sand get icons drawn from their European tile, birch/animals/bushes keep Crusader icons until they place European art; self-tested 2026-11-09, owner acceptance open |
| LF-023 | Gameplay HUD swap moved to a separate mod (decision 0006) | Not framework scope; research plan steps 2-3 in docs/research/SH1_VISUALS_HUD_SCOPE_2026-11-09.md carry over | Moved out |
