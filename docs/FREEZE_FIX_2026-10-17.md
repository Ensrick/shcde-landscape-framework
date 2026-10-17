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
`-batchmode`. It waits for real native sprite readiness and Steam ownership, runs
the actual Unity preparation, checks repeat cache access and identity retention,
writes a result and quits. It never opens a map or operates the GUI. Unity
documents batch mode as headless with no display or input in its
[Player command-line reference](https://docs.unity3d.com/2019.4/Documentation/Manual/PlayerCommandLineArguments.html).
The probe is inert without its explicit argument. Runtime results must be
recorded separately; this document does not pre-claim that probe's success.

Local evidence is under `local/freeze-investigation-20261017/`, including the
original freeze logs. Independent review, GUI behavior, actual mixed painting,
save/reload, rendering and coexistence acceptance remain pending.
