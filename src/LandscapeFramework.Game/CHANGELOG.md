# Landscape Framework game adapter

## 0.3.6 (2026-11-09)

**0.3.5 failed in the owner's test (2026-11-09):** after choosing European, the building options vanished, nothing in the landscape menu could be clicked, the tools still looked Crusader, and the log shows no European cell or tree was ever recorded. Causes, from the code and log: (1) while European art loaded (about 9.4 s after selection), `Refresh` disabled both editor menus (`BuildMenuGrid`, `MEMenuGrid`); (2) once loaded, `GateTools` disabled every `MAPPER_`/`STRUCT_` button without European art, including all structures and the `STRUCT_MENU_RETURN_*` navigation buttons; (3) `Enter` rejected every unsupported command, so structures could not be placed even when reached; (4) only 7 of about 60 editor buttons receive SH1 icons, and SH1's terrain/tree icons resemble Crusader's.

Changes: no editor button or menu is ever disabled. Under European, tools with European art paint European; structures, height/eraser/back and all tools without European art run natively and record no identity. European art starts loading when the editor opens. A European tool used before loading finishes still waits, so it never paints Crusader cells by accident. Bounded `LF_PLACE` log lines record each change of tool decision, every change in the scope of observed paint cells, and trees created outside a placement scope, so the next test shows where painting stops. Still open: why 0.3.5 recorded no European cell (the new lines decide it), the full SH1 editor GUI, European buildings/walls on European ground, and the remaining landscape families.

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
