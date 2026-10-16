# Unattended setup validation, 2026-10-15

Code tested: `93299b13e7b4dcd6a8dc545174b9bd1888761187`.
This is installation/file verification, not Unity gameplay acceptance. No GUI,
browser, desktop automation or game launch was used. Computer Use remains
prohibited unless explicitly requested by the owner.

## Build and automated checks

- 56 Python tests passed, including GUI imports blocked, missing/ambiguous
  installations, structured failures, full setup, repeat setup, verification,
  remove/reinstall, tampering, interrupted publication and dependency safety.
- 74 C# contract assertions passed. The same file provider opened the installed
  pointer, accepted all 86,392 resource records and resolved the imported font.
  That file-only test supplies a test access guard; Steam/Unity access remains
  untested in game.
- The net481 plugin built from the clean tested commit with the recorded SDK and
  21 local dependency hashes. The existing MSB3277 Cecil version warning remains;
  compilation does not establish Unity's actual assembly-binding behavior.
- Repository staged-content/history policy and whitespace checks passed.
- The delivered ZIP was extracted into a fresh directory containing spaces.
  All 1,235 recorded code/runtime/launcher files matched their SHA-256 hashes.
  The archive contains no SH1 graphics or APIShared/game assemblies.

ZIP: `LandscapeFramework-Setup-0.3.0-headless-93299b1.zip` (25,062,388 bytes).
SHA-256: `5be05d22f88915cef90e23b495169fedca1e775c2aafafcbe4b9d83887871107`.

## Actual machine operations

Windows PowerShell 5.1 ran the packaged `Install-LandscapeFramework.ps1`, which
waited for the windowed EXE and propagated its exit code. Every completed run
reported `gui_modules_loaded: false`.

1. Read-only `check`: exit 1, correctly identifying missing APIShared. Both games,
   BepInEx/startup loader, SE and supported game files were ready.
2. `setup` with the smaller verified library and explicit APIShared archive:
   exit 0. Installed the complete official 0.9.2 plugin (16 files) after archive
   and DLL hash verification, then installed Landscape Framework.
3. Same `setup` again: exit 0; reused the matching shared dependency/framework.
4. `remove`: exit 0; removed only the framework plugin. Imported libraries,
   settings and the shared dependency remained available.
5. Provisioned the full previously converted library in persistent local
   `%LOCALAPPDATA%/LFContent`, then ran packaged `setup --library ... --editor enable`:
   exit 0, no warnings. Every imported resource passed integrity checks before
   installation. Both `EnableEditorPresentation` and `EnableMixedPlacement` are
   confirmed true. A later same-volume relocation, described below, gives a final
   canonical maximum resource path of 242 characters.
6. Separate packaged `verify`: exit 0. Reopened the actual installed pointer,
   checked dependencies, receipts, selected metadata and every imported asset,
   and confirmed both editor flags remain enabled. No GUI modules were loaded.

Installed library: **83,394 graphics/GUI + 2,998 source records = 86,392**.
Sources include 173 original maps, 41 music files, 765 embedded audio payloads,
372 videos and 1,647 data/font/text entries. Original maps and FSB payloads remain
source data needing conversion; the import does not make campaigns playable.

The pre-install baseline covered 9,384 original BepInEx/game/other-mod files.
Every recorded SHA-256 remained unchanged during the installation checks. The
only new shared component is explicitly installed APIShared; existing BepInEx,
SE and other mods were preserved. The final BepInEx inventory has exactly the
22 expected new files (16 APIShared, five framework, one config), with no missing
original files or unexpected additions. The previous editor config's backup hash
was confirmed outside the plugin loader. The active library stays outside the
game installations.

## Evidence and storage

Ignored local evidence: `local/live-acceptance-20261015/headless/`:

- `package-verification.json`, `framework-build.log`, `installer-build.log`;
- `01-check-before.json` through `06-verify.json` and matching logs;
- `before.json`, `protected-files-verification.json`, `csharp-provider.log`;
- `library-provision.json`, `library-paths.json` and cleanup scripts/records.

The final installed library and current extracted installer are retained. Obsolete
generated exports and frozen installer runtimes are removed only after matching
their recorded hashes; modified/unrecognized files are preserved. Catalogs,
manifests, recipes, original game assets, source scripts and verification logs
are preserved. No art reviews or disposable render trees were created.

The current extracted setup was initially moved on the same volume into
`%LOCALAPPDATA%/LandscapeFramework/Setup` and all 1,235 recorded files were
verified again there. Inspection then showed Windows had redirected app-data
storage into Codex's private package cache. The library and setup were moved out
of that cache on the same volume, preserving their NTFS directory identities:

- Final content store: `%USERPROFILE%/Games/LFContent`.
- Final setup: `%USERPROFILE%/Games/LandscapeFramework/Setup`.

Only the framework's library pointer and corresponding receipt hash were updated,
with a receipt-verified plugin backup and rollback handling. Selected metadata
hashes remained unchanged. The packaged read-only check and C# provider check
passed again at the final location, accepting all 86,392 records and resolving
the font. No data copy or additional export was made. Canonical resource paths
now measure at most 242 characters. See `cache-relocation.json`,
`final-library-paths.json`, `08-games-folder-check.json` and
`csharp-provider-after-relocation.log`.

The GUI executable is
`LandscapeFrameworkInstaller/LandscapeFrameworkInstaller.exe` beneath that
directory; its adjacent `Install-LandscapeFramework.ps1` remains the unattended
launcher. The ZIP retains its original tested hash.

Cleanup completed without modified-file conflicts. Its parallel pass removed
109,385 additional obsolete payload files (7.83 GiB logical size), beyond the
earlier sequential removals. Catalogs/manifests/recipes/logs remain; no original
game assets, project source, or active library files were deleted. The audit is
`cleanup-generated-content.json`; the interrupted sequential pass and corrected
helper's diagnostics are retained separately.

## Remaining acceptance

The owner will review the GUI and game. Dropdown/brush visuals, native save/reload,
mixed placement preservation and coexistence with other mods still need live
acceptance. Independent native-adapter review remains open. Steam entitlement
checks were not exercised by these file-only tests. Playable map/campaign
conversion and Lord/Swordsman/Knight appearance/music/audio menus are unfinished.
