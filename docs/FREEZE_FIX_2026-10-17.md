# European selection freeze investigation

The owner reported a freeze specifically when selecting European in 0.3.1.
The retained BepInEx/Player logs show successful hook registration and entry into
the editor, but no selection/loading timings or freeze stack. Those logs cannot
identify the precise stalled sub-operation. Installation receipts and synthetic
hook tests were insufficient to establish a usable editor.

The selection callback synchronously loaded 3,961 frame resources, including
path/hash verification, repeated Steam checks, PNG decoding and Unity sprite
creation. Version 0.3.2 moves verified file reads to a worker with eight queued
images maximum. A process-owned Unity component creates at most four images per
frame with a 3 ms target budget. A single Unity operation cannot be preempted;
slow decode operations have a watchdog diagnostic. The candidate is published
only after complete frame coverage. Errors/cancellation release partial objects.

While loading, European placement is blocked and the dropdown remains usable.
Switching to Crusader restores native controls. Loading does not stamp terrain,
replace existing identities or trigger a map refresh from the dropdown. Restoring
saved European identities requests a refresh only for the same active map epoch.

Metadata indexing also performed filesystem checks for all 86,392 resources.
The local software harness measured that at 25,593 ms. Metadata now validates
lexical paths and pinned manifests, deferring filesystem/reparse checks to actual
resource use. Lookup and the finite background image reader both recheck paths
and hashes before returning bytes. A junction regression checks both paths.
The background reader uses an immutable metadata snapshot obtained after a
main-thread ownership check; it does not call Steam or Unity from its worker.
Painting and public lookups retain their ownership checks.

`LF_UI` logs selection begin/end, HUD registration and GUI atlas adaptation.
`LF_LOAD` logs metadata indexing, loading progress/current reads, elapsed times,
maximum main-thread slice, successful publication and full failures. A decode
watchdog reports the current native frame if the main thread stalls for two
seconds, capped at 30 reports. Loading has a two-minute timeout.

The Windows software harness links the production loader and uses original
Unity stand-ins with System.Drawing pixel decoding against the owner's files.
It verifies queue limits, non-blocking requests, budgets, cancellation, failure
cleanup, complete coverage and caching. The local full-data pass decoded all
3,961 PNGs (64,364,860 compressed bytes); request time was 1 ms, p95 main-thread
slice 3.41 ms, maximum 8.88 ms. Metadata indexing fell to 1,630 ms. These are
software measurements, not Unity/GPU or visual acceptance.

The optional `--landscape-verify-world ABSOLUTE_FRESH_JSON` diagnostic requires
`-batchmode -nosound` in current builds. See the [quiet test checks](../CONTRIBUTING.md#quiet-game-tests).
It waits for real native sprite readiness and Steam ownership, runs
the actual Unity preparation, checks repeat cache access and identity retention,
writes a result and quits. It never opens a map or operates the GUI. Unity
documents batch mode as headless with no display or input in its
[Player command-line reference](https://docs.unity3d.com/2019.4/Documentation/Manual/PlayerCommandLineArguments.html).
The probe is inert without its explicit argument. Runtime results must be
recorded separately from gameplay acceptance.

## Actual game results

The Unity 2021.3.45f2 headless runs exercised the installed game with its existing
mods and real Steam ownership checks. Run 01 failed because startup cleanup
destroyed the diagnostic owner. Deferring creation until after startup corrected
the probe. Runs 02, 03 and 04 then completed and exited normally without forced
termination. Native hook guards and complete native frame coverage passed.

Run 03 also loaded all 28 Noesis icon states. The 8192x4096 GUI atlas took 1,189 ms
on first use, so those resources now warm during HUD construction before editor
interaction. Run 04 confirmed that later icon resource access took **0 ms**.
It prepared **3,961 frames / 64,364,860 PNG bytes** in **5,724 ms**, spread across
1,611 frame slices. The maximum observed slice was **27.68 ms**; the 3 ms target
is not a hard real-time guarantee for one indivisible Unity call or scheduling.
Earlier runs observed maximum slices of 6.07 and 10.26 ms. No landscape selection
or saved identity change was made by these resource probes.

Actual Unity metadata indexing still took roughly 5.4 seconds during HUD loading;
GUI prewarming added about 1.3 seconds there. These operations remain loading-time
work. The selection callback no longer performs the full frame load or first GUI
atlas decode. Headless probes do not establish visible control layout, mixed
painting, placed-map preservation or save/reload acceptance.

The final installer checks also found that its default storage field could point
to a second library. Inspection now returns the receipt-verified connected store.
The GUI adopts it when the field is still automatic, preserving a user's custom
choice; unattended setup uses it when no store is supplied. Changed selection
metadata blocks setup rather than silently creating a different library.

Checks passed: 58 Python tests, 79 core/content/persistence assertions, 27 managed
adapter assertions, 21 emulated native cell cases and three allocator cases. The
Windows loader harness passed 19 full-data assertions. The installed build uses
the existing 21 dependency files; none were upgraded. The Cecil version warning
remains recorded. The code-only update preserved the library pointer, selection
and manifest. BepInEx updated only the config's generated version comment;
both editor settings remain enabled. The current installer bundle is rebuilt
from committed source and its receipt is verified before publication locally.

Local evidence is under `local/freeze-investigation-20261017/`, including the
original freeze logs. Independent review, GUI behavior, actual mixed painting,
save/reload, rendering and coexistence acceptance remain pending.
## 2026-10-20 catalog read correction

LF-021 tracks the remaining eager catalog cost. A current 0.3.2 normal-graphics startup records 4,553 ms of indexing inside a 4,996 ms HUD-pack operation for 86,392 resources. The graphics manifest is about 65.4 MB. These are nested intervals and must not be added. This work is separate from LandscapeThemes and from the unit atlas capture/hash pauses tracked by the Expansion mod.

The 0.3.3 source reads each metadata file once into a bounded buffer, verifies that exact buffer, then parses UTF-8 without a full UTF-16 copy. Legacy BOM and replacement-decoding behavior, the 256 MiB/depth32 limits, entitlement checks, record validation and lookup/path semantics remain. World-hash type validation now precedes publication, fixing a failed-reopen case that could partly replace the current registry. Work is not shifted onto the first editor action.

Private whole-catalog comparison matches all 86,392 resource fields, IDs and category order on both net9 and net481 using the installed parser dependencies. The old shipping-parser control records 17 PASS and two expected failures; the correction records 23 PASS. Final committed-test drafts pass the existing 22 plus 24 new assertions. Source and test drafts passed independent review. A shared negative-zero fixture mistake was corrected against the same runtime's legacy reader; its original failures are retained.

One offline desktop-CLR pair measured Open 1,829.888 to 1,582.060 ms and peak working set 397.9 to 267.7 MB. A separate net9 pair reduced Open allocations from 671.8 to 401.0 MB. Cache/order effects are uncontrolled; neither pair establishes Unity/Mono launch improvement. Local compact evidence is `local/content-loading-20261020/CLOSED_READBACK.json`; full private job evidence remains in the Expansion working evidence.

The source also bumps the Game/plugin/package version to 0.3.3 and adds the already-referenced UnityEngine facade to the build receipt. Production committed-source build, compatibility checks, a guarded installation with verified rollback and actual silent G0 measurement remain pending. No new game or dependency files were changed by this source admission; broader editor/mixed-map/save/visual acceptance remains open.
### Committed build and deployment hold

Exact committed source `266d29ba` passes all required repository checks: 58 Python tests, 103 full Core assertions, owned diff checks and intended-index/history policy. The maintained production build emits Game 0.3.3 (`2433010a`, 98,304 bytes) and Core 1.0.0 (`7d3d452a`, 26,624 bytes). SDK 9.0.311 produces zero errors and the existing Mono.Cecil conflict warning. Both candidate targets pass static ABI/native checks against the installed environment, with no errors or warnings and all 370 SE patterns located. The ordinary receipt records 22 declared dependencies, including the UnityEngine facade.

A fresh official currency check still reports installed SE 2.14.2 as outdated versus 2.14.3. This blocks promotion; the candidate is explicitly `deployable=false`. No installation or game launch occurred for this candidate. After dependency approval/update it must be rebuilt and revalidated against that exact stack, then installed with a lock, verified backups/rollback and actual silent G0 measurement before owner testing. The unchanged installed Framework remains 0.3.2.

Compact production and nonpromotable-candidate receipts are under `local/content-loading-20261020/`. They preserve the initial missing-cache build failure and the corrected child-cache selection, exact rollback preimages, stable inputs and unchanged User/Machine environment values/types. No global environment or dependency files were changed.
### Qualified against staged SE 2.14.3

A separate ordinary project build from clean `9f975568` targets the staged official SE 2.14.3 explicitly through `ExtenderDir`, retaining current game/APIShared inputs. Game 0.3.3 is `a969c7f5` (98,304 bytes); Core 1.0.0 is `840ef049` (26,624 bytes). The existing Cecil warning remains, with zero errors. Both targets pass static ABI/native checks against exact staged SE `5cb1c33b`: zero errors/warnings and all 370 SE patterns located. The official archive and selected compiler members match the reviewed package.

This qualifies two DLLs for the newer stack; the future candidate remains `deployable=false`. Exact currency, version approval, complete package/whole-cohort gates, locked rollback and actual silent launch/measurement remain required. The old-baseline build is separate; no installed files or pending13 bundle changed. Compact staged-build receipts are under `local/content-loading-20261020/`.
### Complete native offline package

The staged-SE qualification now has all seven native package files (134,122
bytes), including exact qualified Game/Core DLLs, info, notices and build
receipt. No rebuild occurred. Its22actual compiler dependencies and compiled
source9f975568 remain recorded; later971aae87 changed only documentation.

Native package integrity passes. Its read-only dependency gate correctly
refuses liveSE2.14.2. Review2efeeaaf retains installed preimages/pointer/config
hashes with `deployable=false`; closed42844405 is under
`local/content-loading-20261020/`. No installer/livewrite/pending13 change
occurred. Version approval, current coordinated stack/whole-cohort/rollback
checks and actual silent launch of the installed correction remain pending.

## 2026-10-21 bounded catalog diagnostics candidate

The current local installation is Game 0.3.3 (`a969c7f5`) with Core 1.0.0 (`840ef049`). The 0.3.4 source adds observation of captured-byte read, hash, encoding, parse and row-publication stages, plus loaded runtime/core/parser and actual hash-object identities. It keeps entitlement decisions, captured-byte validation, IDs, paths and catalog publication behavior. It adds no new catalog cache or loading optimization.

One service permits two capture attempts and two diagnostic publications, with at most 22 additional lines. Recorder-local publication markers suppress repeat A/B/A publication; fresh failed Opens, write-only records and unavailable notices share the same publication budget. Disabled/exhausted diagnostics return before recorder construction or formatting. Observer/sink faults do not replace original catalog exceptions or retries. Existing service log statements remain; observer overhead can change their elapsed result.

Private net481 execution with the installed parser passed 23 reader cases, 22 diagnostic fault cases and all-field/category parity for 86,392 resources. The first fixture launch failed before cases because the executable directory exceeded legacy MAX_PATH; its evidence is preserved. The authorized correction copied the exact emitted executable/dependencies into a short owned directory without rebuilding. The corrected readback is `f4d2de17`; final private capsule is `37918d26`. These are desktop CLR results, not Steam/Unity service integration or Mono performance evidence.

The 22 fault cases are now maintained in `tests/Core.Tests`, linked to the actual reader and diagnostic helper, with explicit nonzero failure handling. That net9 harness uses its own parser/runtime and an approximate process allocation counter; its coverage is distinct from the installed-parser net481 run. Production committed-source build, public API/body review, static candidate/cohort compatibility, a separately authorized installation and actual silent startup/Mono observation remain separate records. Game assembly identity remains 0.3.3.0, with package/file version 0.3.4; Core remains unchanged. Mixed painting, visual/gameplay and owner acceptance remain open.
