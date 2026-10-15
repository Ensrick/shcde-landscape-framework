# 0001: Independent framework, consumer packs and local SH1:DE import

Date: 2026-10-15. Status: owner-confirmed product boundary; initial implementation.

## Context

The owner wants a framework for new SHCDE landscapes, with SH1:DE graphical
resources available to players and modders who own that game. They explicitly
clarified that Smokelot's custom resources will be a consumer plugin/pack and
that this framework is their independent project supporting his work.

## Decision

- Reuse this repository as the generic framework. Keep consumer packs separate.
- Supply a local SH1:DE catalog/import tool and European reference pack path.
  Distribute framework code/metadata, with source game graphics generated locally.
- Separate build-specific Unity locators from public logical asset identities.
  Pack manifests pin source file hashes; source updates require reviewed mappings.
- Selection changes later placements. Persist the identity per cell/object;
  global sprite overrides and a single map-wide appearance flag cannot meet this.
- Implement the pure terrain identity model before native rendering hooks. Keep
  missing template IDs in save data and return explicit missing-resolution results.
- Treat graphics reuse and gameplay behavior as separate adapter responsibilities.

## Alternatives and consequences

A standalone SH1 bridge repository was considered during discussion; the owner
chose this framework. Assigning framework ownership/publication to Smokelot was
explicitly superseded. No custom artwork was edited or imported by this work.

Reusing native art IDs as cross-game semantics would be simpler but cannot safely
represent version changes or distinct game entity enums. Explicit mapping creates
more metadata work while retaining reviewable, stable identities.

The first C# library has no native hooks and the importer exports data only. This
does not yet deliver an in-game landscape dropdown. The Expansion reference,
exact shared API services and owner gameplay acceptance remain open gates.

## Verification

See [implementation evidence](../IMPLEMENTATION_2026-10-15.md). Tests use synthetic
assets; real game catalogs and extracted graphics stay local and out of Git.
