# Landscape Framework game adapter

## 0.3.5 (2026-11-09)

Fix European tree frames: the game draws tree files 29-31, 70-72, 97 and 200 as `gmSprites[file][image - 1]` (`SpriteMapping.getBodyImage`), and those arrays hold the zero-based names `Tree_Oak-0` and up (`spriteLoader.addGMFile`, offset 0). Placed trees and the cursor preview looked up `image`, so every European tree showed the next pose, and the last pose (`image = 148`) found no European frame and fell back to the Crusader sprite. Both lookups now use `EuropeanTools.ObjectFrame`.

Enable European Scrub, Thick Scrub, Driven Sand and Beach. They draw only native groups 2, 3, 9, 12, 55 and 60, whose European coverage the loader already requires, so no library rebuild is needed; accepted cells are tagged European like grass and earth. The SH1 art in those slots is SH1's own: golden grass (Driven Sand), dry grass (Scrub), sandy gravel (Beach). Brush dispatch through the audited surface observer is unverified for these four; a cell that is not observed keeps its Crusader look.

Height tools (raise, lower, hill, mountain, min, equalise, mid/high plain), the eraser and Back stay usable while European is selected. They run natively and record no landscape identity.

Game assembly identity remains 0.3.3.0 for existing consumers. Core adds `EuropeanTools` with seven maintained checks. Installed 2026-11-09 from `a28a44e` with the packaged `-Action update` (exit 0; installed Game/Core/info.json match the build; 0.3.4 backed up outside BepInEx; library pointer and editor settings preserved). Owner in-game acceptance is open.

## 0.3.4 (2026-10-21)

Add bounded catalog diagnostics for captured-byte read/hash/encoding/parse and record publication, including identities from the loaded runtime, parser and actual hash provider. Each service captures and publishes at most two attempts and 22 additional bounded lines. Diagnostic failures preserve catalog results, retries and original exceptions.

Keep existing entitlement checks, resource/public API identities and Core unchanged. Package/file version is 0.3.4; Game assembly identity remains 0.3.3.0 for existing consumers. Add 22 actual-source fault cases to the maintained Core harness. This is an observability candidate; production qualification, installed Mono measurements and owner acceptance remain separate gates. Instrumentation can affect the existing elapsed measurement.

## 0.3.3 (2026-10-20)

Read metadata once, verify and parse the same bounded buffer, and avoid the normal UTF-8 manifest's UTF-16 copy. Preserve legacy decoding, validation and resource identities. Validate world metadata before publishing a reopened registry.

Add focused reader/reopen checks and record the already-referenced UnityEngine facade in build receipts. The committed candidate builds and passes static compatibility checks against the installed baseline. It is not installed: dependency currency, a rebuild against the approved current stack, guarded installation and actual silent launch/performance verification remain open. See [loading evidence](../../docs/FREEZE_FIX_2026-10-17.md#2026-10-20-catalog-read-correction).
