# Landscape Framework game adapter

## 0.3.4 (2026-10-21)

Add bounded catalog diagnostics for captured-byte read/hash/encoding/parse and record publication, including identities from the loaded runtime, parser and actual hash provider. Each service captures and publishes at most two attempts and 22 additional bounded lines. Diagnostic failures preserve catalog results, retries and original exceptions.

Keep existing entitlement checks, resource/public API identities and Core unchanged. Package/file version is 0.3.4; Game assembly identity remains 0.3.3.0 for existing consumers. Add 22 actual-source fault cases to the maintained Core harness. This is an observability candidate; production qualification, installed Mono measurements and owner acceptance remain separate gates. Instrumentation can affect the existing elapsed measurement.

## 0.3.3 (2026-10-20)

Read metadata once, verify and parse the same bounded buffer, and avoid the normal UTF-8 manifest's UTF-16 copy. Preserve legacy decoding, validation and resource identities. Validate world metadata before publishing a reopened registry.

Add focused reader/reopen checks and record the already-referenced UnityEngine facade in build receipts. The committed candidate builds and passes static compatibility checks against the installed baseline. It is not installed: dependency currency, a rebuild against the approved current stack, guarded installation and actual silent launch/performance verification remain open. See [loading evidence](../../docs/FREEZE_FIX_2026-10-17.md#2026-10-20-catalog-read-correction).
