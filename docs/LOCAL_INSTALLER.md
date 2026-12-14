# Guided player-side content installer (0.3)

The installer builds a shared local SH1:DE graphics/source media library for Landscape
Framework and dependent mods. Framework/mod downloads contain code, resource IDs
and mappings. They must not contain generated SH1 graphics, atlases, screens or
local catalogs. Windows Steam installations of both games are required (app IDs
2140020 and 3024040). No Steam credentials are requested.

**Development candidate:** European GUI and mixed placement are off on first
installation unless explicitly enabled in setup. Native rendering/persistence
acceptance is pending. Original maps and some audio are source data needing
conversion. Playable campaigns, the audio selector and Lord/Swordsman/Knight
appearance selectors are still in development. See [compatibility scope](SH1_COMPATIBILITY.md).
Independent review, packaged GUI review and owner in-game acceptance remain open.

## Unattended setup

`Install-LandscapeFramework.ps1` in the extracted release runs the packaged EXE
hidden, waits for completion and returns its exit code. No Python installation,
GUI, browser, prompts, Steam login or game launch is involved:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install-LandscapeFramework.ps1 -Action check
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install-LandscapeFramework.ps1 -Editor enable
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install-LandscapeFramework.ps1 -Action verify
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install-LandscapeFramework.ps1 -Action update
```

Both games and the bundled framework package are detected automatically. If a
game has multiple installations, specify `-Sh1Root` and/or `-ShcRoot`. The default
setup imports all supported graphics and source media. `-Profile european` is a
smaller editor import. `-Library PATH` reuses a selected revision, checking every
file before installation. `-Store PATH` selects storage for conversion; it cannot
be combined with `-Library`. `-Action remove` removes only the receipt-verified
framework; it preserves libraries, settings, backups and shared dependencies.

`-Action update` replaces only receipt-verified framework code, with a rollback
backup outside BepInEx. It preserves the exact connected-library pointer and
editor configuration. It checks dependency/selection metadata without importing
or rescanning all art; its result explicitly reports `content_integrity_verified:
false`. Use `verify` separately for a full resource scan. Update refuses edited
plugin files and does not change shared dependencies.

The EXE accepts the same operations directly as `--headless setup|check|verify|remove|update`.
Flags include `--editor keep|enable|disable`, `--sh1-root`, `--shc-root`, `--store`,
`--library`, `--framework-package`, `--profile`, `--catalog`, `--requirements`,
`--graphics-only`, `--log-file` and `--result-file`. With no arguments it opens
the existing GUI. Headless dispatch does not import Tk or GUI modules.

Current installer source also supports `--headless inventory` and the
**View installed content** action. Inventory reads the selected library's
manifests and reports the available formats and conversion requirements.
Use `--shc-root` for the library connected to an installed game, `--store`
for a local store's current revision, or `--library` for a specific revision.
The report uses metadata only. The separate `verify` action reads and hashes
the asset files.

### Export embedded audio

The source installer can export one imported single-stream FSB5 Vorbis bank to
PCM16 WAV. Select the source asset `id` from `sources/pack.json`, then give the
installer the official Windows x64 `vgmstream-win64.zip` from release `r2168`.
The exporter verifies the archive and the selected bank against their SHA-256
digests. It keeps the exported WAV in the directory you choose outside both
games and the library. [Official vgmstream archive](https://github.com/vgmstream/vgmstream/releases/expanded_assets/r2168)

```powershell
local/python/Scripts/python.exe tools/landscape_installer.py --headless export-audio `
  --store 'C:/path/to/content-store' --asset-id 'sh1de:resource-v1/audioclip/RESOURCE-ID' `
  --vgmstream-archive 'C:/path/to/vgmstream-win64.zip' --out 'C:/exports/sound.wav'
```

The export preserves sample rate and channels and checks the decoded frame count.
Its receipt gives the source ID, hashes and WAV format. `se_wav_format_compatible`
indicates compatibility with Script Extender's 44.1 kHz PCM16 WAV reader. A mod
still needs to load the file and attach it to an in-game sound. This command is
available in source builds with the exporter.

To export every eligible bank from the selected library in one run, pass
`--all-banks --out-dir` in place of `--asset-id --out`. Use an existing folder
outside the games and content library. The exporter prepares the decoder once,
then converts and verifies one bank at a time. Each bank gets an `audio.wav` and
a `receipt.json` in a directory named by the SHA-256 of its stable asset ID.
Run the same command again to verify and reuse completed exports. The report
lists any banks that failed, and each successful export remains available.

Each run writes an activity log and atomic JSON result under
`%LOCALAPPDATA%/LandscapeFramework/Logs`, or the supplied `-LogFile`/`-ResultFile`.
The result records success, exit code, paths, installed source commit, resource
counts and editor flags. Exit codes: **0** success; **1** failed operation or
unready requirements; **2** invalid arguments; **3** framework installed with an
editor configuration warning. A direct call to a windowed EXE must be waited for
to observe completion; the PowerShell launcher handles this.

The optional `-ApiSharedArchive PATH` / `--apishared-archive PATH` installs the
separately downloaded [official APIShared 0.9.2 release](https://github.com/SHCDE-APIShared/APIShared/releases/tag/APIShared/v0.9.2)
during setup. The archive and plugin DLL must match pinned SHA-256 hashes. All 16
plugin files are installed together, including patches and maintenance files;
Workshop publisher tools are unnecessary. A matching installation is reused;
an edited/partial/different installation is preserved and setup stops.
The plugin is staged before publication; failed staging leaves it absent.
No dependency is downloaded or bundled. BepInEx and SE are checked and must
already match the supported build. Other requirements are checked before an
opted-in APIShared installation. Once installed, APIShared is a shared dependency
and is retained even if a later conversion fails or the framework is removed.
Its complete hash inventory is recorded in a successful setup result.

## Player workflow

1. Install both games through Steam, then close them before setup.
2. Run `LandscapeFrameworkInstaller.exe` from its complete extracted folder.
   It detects Steam libraries; browse to either game if detection misses it.
3. On **Games & requirements**, review every check. BepInEx, its startup loader,
   SE 2.14.1, APIShared 0.9.2 and target game files are checked against the supported
   build. Use the official links for missing requirements, install those separately,
   then **Recheck setup**. Setup does not replace shared dependencies.
4. On **Content & editor**, choose all supported graphics/GUI (default), European
   editor resources, or a mod's requirements JSON. Additional original maps, music,
   videos, text and embedded audio source data are included by default. Full
   conversion can consume considerable time and several GB of storage.
5. Choose storage outside both games. The default is
   `%LOCALAPPDATA%/LandscapeFramework/Content`. Keep it available to SHC. The
   experimental editor can be explicitly enabled/disabled here, or its current
   settings preserved (default; off on first install).
6. Click **Convert content & install**. Setup rechecks dependencies and closed
   games, converts/verifies the library, installs or safely updates this
   framework, then applies the selected editor setting. View progress and errors
   on **Activity**. No generated-library path needs to be entered manually.
7. Start/restart Crusader through Steam. The library is connected; content needs
   its corresponding runtime adapter. Original SH1 maps are not installed as
   playable Crusader missions. A conversion receipt is not gameplay acceptance.
8. Build additional mods' requirements into the same store: previous required
   IDs are retained. The connected store selects the new revision on the next
   game launch; resource-only updates do not rewrite plugin files.

Steam manifests and game files identify installations, **not account ownership**.
In the already initialized SHC client the runtime checks the current app ID,
`BIsSubscribedApp` and `BIsAppInstalled` for both games before opening the library
and before each resource lookup. SH1 GUI preview uses the same gate. It never
initializes Steam itself, sets a fake app ID or launches a game. Subscription
status is an access check, not proof of permanent purchase or tamper-proof DRM.
Consumers must follow the local-reference distribution model; this API cannot
police arbitrary third-party code. See Valve's
[ISteamApps documentation](https://partner.steamgames.com/doc/api/ISteamApps).

Local conversion avoids distributing copied SH1 resources in mod downloads.
Owning both games alone does **not** establish permission for cross-game reuse.
Applicable Firefly game-specific terms/permission remain unverified; do not
advertise a legal compliance guarantee. The
[Steam Subscriber Agreement](https://store.steampowered.com/subscriber_agreement/)
reserves rights and restricts modification/distribution subject to applicable
terms and law. No publication is authorized by this prototype.

## Mod consumer contract

Provider: `sh1de:graphics-v1`. IDs use
`sh1de:resource-v1/<type>/<name-slug>-<hash>`. The hash derives from exact source
container, type and name, **not** Unity path IDs. Renames/moves need alias review;
ambiguous semantic sources are rejected. Local `recipe.json` and `pack/pack.json`
provide the ID catalog. Share reviewed reference metadata, never local graphics.

A mod ships requirements (replace the placeholder with an actual generated ID):

```json
{
  "schema": 1,
  "provider": "sh1de:graphics-v1",
  "assets": ["sh1de:resource-v1/sprite/replace-with-reviewed-resource-id"]
}
```

On the Unity loading thread after Steam is ready:

```csharp
if (!LandscapeFrameworkApi.TryResolveSh1DeAsset(
        MyPluginGuid, assetId, out var resource, out var reason))
{
    Logger.LogWarning(reason);
    return; // Keep content unavailable and preserve stored identities.
}
// Load resource.FilePath using your verified rendering adapter.
// Width/Height, PivotX/PivotY and PixelsPerUnit preserve sprite metadata.
```

The API works with the editor prototype disabled. Missing IDs, invalid hashes,
unavailable licences and wrong-thread calls return explicit diagnostics. Lookup
checks the file: load/cache once, never call from a render loop. Paths are local;
maps/plugins persist resource IDs. XAML exports are data/audit inputs; imported
screens are never automatically executed.

The optional source pack also exposes original maps, music, video, text and
embedded audio payloads. `TryGetSh1DeAssetIds` lists IDs by category; resolve each
ID before loading. `ImportedResource.Format`, `Category` and
`RequiresConversion` distinguish portable media from source maps/FSB banks and
opaque data. IDs for loose files use `sh1de:file-v1/<slug>-<path-hash>`; embedded
audio/data use the existing semantic object identity. See
[the full content contract](SH1_COMPATIBILITY.md). No imported source code,
HTML or XAML is automatically executed.

The shared editor pack registers when HUD_Main is first processed. If Steam is
not ready then, it logs a diagnostic and stays unavailable for that process.
Restart after correcting the condition. There is no per-frame retry or live
library refresh; restart SHC after building/selecting a new revision.

## Storage, installation and removal

Immutable `revisions/<recipe-and-target-hashes>` directories contain a source
catalog, recipe, imported pack, GUI reference pack, optional `sources` pack and
`library.json`. Source media and loose-file fingerprints also identify a revision.
`current.json` pins the library manifest, which pins the pack manifest; assets
carry individual SHA-256 hashes. Failed conversions preserve the old selection.
Existing revisions are verified before reuse. New requirements retain prior IDs
and fail explicitly if source updates removed one. Old revisions remain for
deliberate rollback/storage management; no automatic garbage collection exists.

Conversions use `.library-lock`. After a crash, close the installer before manually
removing a stale lock. Sources remain read-only. No artwork upload or game download
occurs. Shared dependencies are preserved except for the explicit APIShared archive
option described above. Cached catalogs require a complete
source inventory/hash check. Source renames/moves need explicit mapping review.

Code installs into `BepInEx/plugins/LandscapeFramework` with a file/hash receipt.
The same installation is idempotent. Different framework builds/stores can
replace an unchanged receipt-verified installation. The previous directory is
atomically moved to `<SHCDE>/LandscapeFrameworkBackups/<unique-id>` outside
BepInEx's recursive plugin loader. If committing the new directory
fails, setup restores the previous directory. Unexpected or edited files stop
automatic updates/removal. Backups are retained for owner review and rollback.

The explicit editor option updates only the two `[Prototype]` flags in
`BepInEx/config/Ensrick.LandscapeFramework.cfg`. Existing configuration is backed
up before an atomic replacement; other sections/comments remain. Keeping current
settings writes nothing. Failure to save this setting is reported separately
after a successful code install. Other plugins and shared dependencies are kept.

Use **Remove framework** in the GUI, or from a source environment:

```powershell
local/python/Scripts/python.exe tools/local_installer.py remove --shc-root 'C:/path/to/SHCDE'
```

The packaged executable supports the same CLI with `--cli` prefixed. Removal
requires unchanged recorded files and no extras; otherwise it refuses deletion
so user changes can be reviewed. Only exact recorded files and this directory
are removed; libraries/settings/backups/other mods remain. Linked target paths
and running games are rejected. To manually restore a verified backup, close both
games and preserve the current plugin directory before moving the chosen backup
back to its original plugin path. Never place backups under `BepInEx/plugins`.
The windowed executable writes CLI diagnostics to
`%TEMP%/LandscapeFrameworkInstaller-cli.log`; place `--log-file PATH` immediately
after `--cli` to choose a separate append-only log for a verification run.
The GUI automatically keeps activity in
`%LOCALAPPDATA%/LandscapeFramework/Logs/setup-*.log` and can save a copy from
Activity. Logs contain local paths and diagnostics; no Steam account IDs.

The packaged CLI also supports `check --package PATH` (read-only) and `setup`
with `--package`, `--sh1-root`, `--shc-root` and `--store`. Setup defaults to all
graphics plus source media, like the GUI; `--profile european` selects the smaller
editor import and `--graphics-only` omits new source imports. Existing source
resources are retained for earlier consumers. `--editor keep|enable|disable`
controls explicit editor activation. These use the GUI's same workflow.

To prepare a library for mod development without installing framework code, use
the packaged import-only command with the two Steam game folders and a separate
content store. The builder changes `current.json` in the specified store on
success. Choose a fresh store if the library connected to your game should stay
selected. Reuse an existing `all` library when it already contains the resources
you need.

```text
LandscapeFrameworkInstaller.exe --cli build --sh1-root "C:/path/to/SH1DE" --shc-root "C:/path/to/SHCDE" --store "C:/path/to/staged-library" --profile all --include-sources
```

## Developer build and validation

Use isolated Python 3.13 on Windows (observed 3.13.5), installing
`tools/installer-requirements.txt`. This includes pinned UnityPy dependencies and
PyInstaller 6.22.3. Commit source, build with `tools/build_editor.ps1`, then package
that same commit:

```powershell
local/python/Scripts/python.exe tools/build_installer.py --framework-package local/editor-builds/COMMIT --out local/installer-builds/COMMIT
```

Distribute the entire `LandscapeFrameworkInstaller` folder, including its Python
runtime, import libraries/notices and only this framework's DLLs. Steam, game
DLLs, shared mod dependencies and game graphics are excluded. No elevated launch
is requested; protected game folders need separately granted write permission.
Receipts record source/dependency/file hashes. Publication is not implemented.
The frozen application excludes the FMOD decoding backend. Source audio import
retains FSB payloads with a conversion-required flag. The optional single-bank
WAV export reads a separately supplied decoder archive.

For read-only-source validation without game installation:

```powershell
local/python/Scripts/python.exe tools/local_installer.py detect
local/python/Scripts/python.exe tools/local_installer.py build --sh1-root 'C:/path/to/SH1DE' --shc-root 'C:/path/to/SHCDE' --store local/content --profile european
```

`--catalog` reuses a fully hash-verified catalog. `--profile all` selects every
supported Sprite, Texture2D and audited Noesis XAML input; `required` also takes
`--requirements`. Engine-generated textures without source pixels remain
catalog-only. Embedded font data is included with source media. Materials,
shaders and arbitrary MonoBehaviours need separately verified adapters. Graphics
access does not port game mechanics.

Synthetic Python tests cover discovery/manifests, stable/ambiguous IDs, multiple
mod requirements, failed conversion and guarded installation/removal. Pure C#
tests inject entitlement state and check revocation, missing IDs, integrity,
paths and pivots. They do not exercise native Steam or rendering. A real local
initial 0.1 conversion contained 1,653 resources; the 0.2 European profile has
3,966 inputs and a 7-slot/1,336-crop GUI pack. See [MIXED_EDITOR.md](MIXED_EDITOR.md)
for enabled tools, native acceptance tests and current placement limitations.
Packaged GUI interaction, native Steam checks and game
behavior need verification before release. Routine checks do not install or
launch the game.

Packaging regression: the first frozen conversion failed because archspec's CPU
JSON tables were absent from the bundle. Texture decoding requires those tables;
importing Python modules alone did not detect the omission. Packaging now includes
archspec data explicitly. Preserve the failed package/log and rerun the same real
starter conversion with the rebuilt executable before accepting an installer
build. Source-environment tests alone do not cover this failure.
