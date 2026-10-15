# 0003: Player-side import and shared content store

Status: implemented prototype; independent review and game acceptance pending.

## Context

The owner requires both games and local conversion. Dependent mods should ship
references instead of SH1:DE graphics. Steam manifests identify installations,
not current-account entitlement.

## Decision

Ship a code-only Windows installer using the local converter. Validate both Steam
installations. Build immutable source/selection/target-pinned revisions outside
either game. Additive requirements retain previous resource IDs. Atomically select
a completed revision with `current.json`. Install a stable store pointer so
resource-only updates need a restart without changing plugin files.

Version source IDs by exact container/type/name, independently of Unity path IDs.
Reject ambiguity; source renames/moves need mapping review. Pin catalogs/recipes
to source hashes and verify output hashes. Imported graphics alone do not provide
native object/terrain behavior.

Expose a loading API independently of the editor enable flag. Use SHC's already
initialized Steam client to check current app ID and both subscriptions/installations
before access. Fail closed with diagnostics, without initializing Steam or asking
for credentials. Gate SH1 GUI preview too; custom packs remain separate.

Install only our own files after dependency/hash checks while games are closed.
Refuse different existing builds; remove using exact recorded files/hashes,
preserving libraries/other plugins. Do not enable experimental placement.

## Alternatives and consequences

Bundling art defeats the requested model; per-mod extraction multiplies copies
and identities. Presence alone does not verify account access. A standalone Steam
login would need separate integration/credentials; use the game client instead.

Receipts protect integrity, not publisher authorization or tamper-proof DRM.
Cross-game permission remains unverified. Full conversion can consume substantial
storage. Old revisions remain; automatic cleanup is absent. Only Windows Steam
is supported. Native licensing, UI and game behavior require manual acceptance.

## Verification

See [installer contracts](../LOCAL_INSTALLER.md). Synthetic tests exercise
discovery, IDs, additive requirements, failure isolation, access revocation,
integrity and removal. Read-only-source validation generated 1,653 local resources.
Game files, shared dependencies and desktop state were not modified for checks.
