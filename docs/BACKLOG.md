# Implementation backlog

Foundation setup is separate from runtime functionality. All entries below remain
open until their acceptance evidence exists. The owner supplies the next detailed
requirements after repository setup.

| ID | Work | Acceptance evidence | State |
| --- | --- | --- | --- |
| LF-001 | Audit the intended Expansion dropdown and painting integration | Exact reference project/version, source or runtime entry points, lifetime/thread rules and a reproducible integration check | Open |
| LF-002 | Define first European Landscape objects and template scope with the owner | Approved behavior, logical asset references and observable examples; artwork stays local | Open |
| LF-003 | Establish BepInEx/SE project and applicable APIShared adapters | Clean consumer build, explicit dependencies, recorded versions/hashes; no vendored DLLs or art | Open |
| LF-004 | Implement template registry, selection and painting routing | Focused tests plus owner verification that dropdown changes future painting and multiple templates coexist | Open |
| LF-005 | Implement object behavior and persistent identity | Object-specific regressions; selection switches, editor re-entry, save/reload and missing-pack tests | Open |
| LF-006 | Verify compatibility, performance and failure behavior | Recorded matrix, bounded diagnostics, shared-hook coexistence and measured hot paths | Open |
| LF-007 | Build reproducible code-only and local final-mod packages | Reviewed commit, manifests/hashes, exclusions, installation and rollback checks | Open |
| LF-008 | Publish accepted final mod under Lord Smokelot's accounts | His Workshop/Nexus listing information, content approval, verified downloads and source tags | Open |
