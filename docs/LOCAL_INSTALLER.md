# Player-side content installer prototype

The installer builds a shared local SH1:DE graphics library for Landscape
Framework and dependent mods. Framework/mod downloads contain code, resource IDs
and mappings. They must not contain generated SH1 graphics, atlases, screens or
local catalogs. Windows Steam installations of both games are required (app IDs
2140020 and 3024040). No Steam credentials are requested.

**Development prototype:** European GUI and the mixed placement adapter remain
disabled by default; native rendering/persistence acceptance is pending. This is not
a finished playable expansion. Independent review, packaged GUI review and owner
in-game acceptance remain open.

## Player workflow

1. Install both games through Steam. Install the documented BepInEx,
   SHCDE Script Extender 2.14.1 and APIShared 0.9.2 separately. Close both games
   before installing/removing framework code.
2. Run `LandscapeFrameworkInstaller.exe` from its complete extracted folder.
   It detects Steam libraries; browse to either game if detection misses it.
3. Choose storage outside both games. The default is
   `%LOCALAPPDATA%/LandscapeFramework/Content`. Keep it available to SHC.
4. Select European starter (3,966 terrain/tree/GUI inputs for the 0.2 adapter in
   the inspected build), all supported graphics/GUI, or a mod's requirements JSON.
   Full conversion can consume considerable time and storage; its complete
   decoding still needs validation.
5. Click **Build local library**. Source inventory and hashes are checked before
   and after conversion. A revision appears only after complete validation.
6. Click **Install framework** to install the bundled code and a store pointer.
   Dependencies/game hashes must match its build receipt. Shared dependencies,
   other plugins and existing configuration are untouched.
7. Build additional mods' requirements into the same store: previous required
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

The shared editor pack registers when HUD_Main is first processed. If Steam is
not ready then, it logs a diagnostic and stays unavailable for that process.
Restart after correcting the condition. There is no per-frame retry or live
library refresh; restart SHC after building/selecting a new revision.

## Storage, installation and removal

Immutable `revisions/<recipe-and-target-hashes>` directories contain a source
catalog, recipe, imported pack, GUI reference pack and `library.json`.
`current.json` pins the library manifest, which pins the pack manifest; assets
carry individual SHA-256 hashes. Failed conversions preserve the old selection.
Existing revisions are verified before reuse. New requirements retain prior IDs
and fail explicitly if source updates removed one. Old revisions remain for
deliberate rollback/storage management; no automatic garbage collection exists.

Conversions use `.library-lock`. After a crash, close the installer before manually
removing a stale lock. Sources remain read-only. No artwork upload, game download
or shared dependency installation occurs. Cached catalogs require a complete
source inventory/hash check. Source renames/moves need explicit mapping review.

Code installs only into `BepInEx/plugins/LandscapeFramework` with a file/hash
receipt. The same install is idempotent; different builds/stores are refused.
Removal from a source environment:

```powershell
local/python/Scripts/python.exe tools/local_installer.py remove --shc-root 'C:/path/to/SHCDE'
```

The packaged executable supports the same CLI with `--cli` prefixed. Removal
requires unchanged recorded files and no extras; otherwise it refuses deletion
so user changes can be reviewed. Only exact recorded files and this directory
are removed; libraries/other mods remain. Linked target paths and running games
are rejected. Remove the recorded build before installing a different build.
The windowed executable writes CLI diagnostics to
`%TEMP%/LandscapeFrameworkInstaller-cli.log`; place `--log-file PATH` immediately
after `--cli` to choose a separate append-only log for a verification run.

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
The frozen graphics-only application excludes the unused FMOD/audio backend;
an explicit runtime boundary rejects audio conversion instead of downloading it.

For read-only-source validation without game installation:

```powershell
local/python/Scripts/python.exe tools/local_installer.py detect
local/python/Scripts/python.exe tools/local_installer.py build --sh1-root 'C:/path/to/SH1DE' --shc-root 'C:/path/to/SHCDE' --store local/content --profile european
```

`--catalog` reuses a fully hash-verified catalog. `--profile all` selects every
supported Sprite, Texture2D and audited Noesis XAML input; `required` also takes
`--requirements`. Fonts, materials, shaders and arbitrary MonoBehaviours need
separate exporters. Graphics access does not port game mechanics.

Synthetic Python tests cover discovery/manifests, stable/ambiguous IDs, multiple
mod requirements, failed conversion and guarded installation/removal. Pure C#
tests inject entitlement state and check revocation, missing IDs, integrity,
paths and pivots. They do not exercise native Steam or rendering. A real local
initial 0.1 conversion contained 1,653 resources; the 0.2 European profile has
3,966 inputs and a 7-slot/1,336-crop GUI pack. See [MIXED_EDITOR.md](MIXED_EDITOR.md)
for enabled tools, native acceptance tests and current placement limitations.
Full-library decoding, packaged GUI interaction, native Steam checks and game
behavior need verification before release. Routine checks do not install or
launch the game.

Packaging regression: the first frozen conversion failed because archspec's CPU
JSON tables were absent from the bundle. Texture decoding requires those tables;
importing Python modules alone did not detect the omission. Packaging now includes
archspec data explicitly. Preserve the failed package/log and rerun the same real
starter conversion with the rebuilt executable before accepting an installer
build. Source-environment tests alone do not cover this failure.
