# Editor dropdown and SH1:DE GUI prototype

This document records the 0.1 presentation-only milestone. The 0.2 native
placement candidate supersedes its placement limitations; see
[MIXED_EDITOR.md](MIXED_EDITOR.md). Neither milestone has owner in-game acceptance.

Historical 0.1 status: source implemented and consumer build successful; not installed, launched
or visually accepted in game. Related work: LF-003, LF-004, LF-012.

## Behavior

The finished workflow is one in-editor landscape dropdown controlling the icons,
names, previews and appearance of subsequent placements. Saved terrain and placed
objects retain their identities, so map authors can freely mix palettes.

This milestone implements the dropdown and GUI adaptation path. Crusader restores
native icon properties, labels and bindings. European uses locally imported SH1
GUI atlas crops for earth/stones, earth, grass, pine, oak, chestnut and birch slots.
Source and target controls match by exact symbolic mapper command; the runtime
verifies each target command again. That establishes a GUI slot binding, not
gameplay or sprite-family equivalence.

Selection cancels the old placement cursor and changes only editor presentation.
It calls no world renderer or map write method. The pure session captures immutable
`(palette ID, object ID)` placement intents. Runtime imported placements are not
implemented: European placement panels remain disabled and the prototype labels
its GUI preview. It is disabled by default in the BepInEx config:
`Prototype.EnableEditorPresentation=false`.

The adapter adds one anchor in `HUD_Main.LayoutRoot` using the SE's public text
asset processing and `RegisterBinding` / `INoesisElementBindingAware` APIs.
APIShared mission lifecycle gates visibility and clears selection before loads/end.
Callbacks dispatch through the captured Unity synchronization context when needed.
There is no per-frame UI search or private ViewModel reflection. Switching back or
unloading restores native bindings and values. Atlas textures use unique Noesis
keys (`LandscapeFramework/<hash>.png`) and process-owned lifetimes. The global game
atlas and sprite banks are preserved.

## Build from committed source

Use PowerShell 7, .NET SDK 9.0.311, the installed game/BepInEx/SE and the APIShared
0.9.2 release assembly. No dependency assembly is vendored or installed:

```powershell
./tools/build_editor.ps1 -GameDir 'C:/Program Files (x86)/Steam/steamapps/common/Stronghold Crusader Definitive Edition' -ApiSharedDir 'PATH/TO/APIShared_Serp' -OutputDirectory 'local/editor-builds/CHOOSE-A-NEW-NAME'
```

The script requires a clean committed tree. Its fresh output contains the two
project DLLs, plugin metadata, LICENSE/NOTICE, README and a receipt with source
commit, SDK, reference hashes and output hashes. It refuses output inside the
game. It does not install, launch the game or change shared dependencies.

## Prepare the local European GUI reference pack

Use the tool environment from [SH1DE_IMPORT.md](SH1DE_IMPORT.md). Generate a new
catalog with the current scanner, because the initial catalog predates Noesis
recognition. Every output must have a fresh name when repeating these commands:

```powershell
$sh1 = 'C:/Program Files (x86)/Steam/steamapps/common/Stronghold Definitive Edition'
$shc = 'C:/Program Files (x86)/Steam/steamapps/common/Stronghold Crusader Definitive Edition'
local/python/Scripts/python.exe tools/sh1de_bridge.py scan --game-root $sh1 --out local/sh1de/catalog-with-gui.json
local/python/Scripts/python.exe tools/prepare_sh1de_editor.py recipe --catalog local/sh1de/catalog-with-gui.json --out local/sh1de/gui-recipe.json
local/python/Scripts/python.exe tools/sh1de_bridge.py import --game-root $sh1 --catalog local/sh1de/catalog-with-gui.json --recipe local/sh1de/gui-recipe.json --out local/sh1de/gui-pack
local/python/Scripts/python.exe tools/prepare_sh1de_editor.py prepare --gui-pack local/sh1de/gui-pack --crusader-root $shc --out local/editor-prototype/Packs/European
```

The five selected inputs are two atlas textures, their two resource dictionaries
and SH1 `HUD_Main` as a binding-audit input. The preparation tool validates hashes,
decodes the installed Crusader HUD, audits seven target slots and pins
`Assembly-CSharp.dll`. It copies only texture/dictionary resources into the new
local reference pack, excluding the SH1 screen. `landscape.json` records each
logical object, native element/command, label and four icon states.

At runtime dictionaries are read as XML crop metadata. The adapter does not
execute an SH1 game screen or load its bindings/assemblies. External texture URIs,
entities, invalid paths, wrong game bindings, duplicate IDs and changed files fail
validation. Prepared graphics stay local and separate from code-only packages.

Custom pack plugins can declare the framework BepInEx dependency and call
`LandscapeFrameworkApi.TryRegisterEditorPack(ownerGuid, packDirectory, out reason)`
from their Unity-thread startup before HUD creation. Registration is process-lived;
live replacement is unsupported. Packs under the framework's `Packs/` directory
use the same reader. Presentation registration does not declare placement support.
Pack authors retain their own ownership and distribution.

## Verification and open gates

- .NET Framework 4.8.1 consumer build: zero warnings/errors against installed SHCDE
  2.8.0.2, BepInEx 5, SHCDE-SE 2.14.1 and published APIShared 0.9.2.
- Core harness: 24 existing assertions plus 17 editor/pack assertions, covering
  immutable intents, no map mutation on GUI selection, native choice, idempotent
  XAML injection, existing-control preservation and invalid pack/build/hash/path/
  crop/URI rejection. Noesis rendering is not exercised by these tests.
- Python suite: 23 tests passed, including exact Noesis string framing, hostile
  XML rejection, source-to-target GUI slot bindings and missing icon-state failures.
- Local prepared GUI pack: four resources, seven tool bindings, 1,336 GUI crops.
  Source/output checks include actual game data; extracted graphics remain ignored.
- Native brush inspection: the public brush events expose operation parameters,
  not every accepted cell. Inferring identities from changed semantic values misses
  same-type repaint, so that shortcut is not implemented.
- The intended Expansion mod/version remains unidentified and its audit is open.
  This independent UI path uses inspected installed SE APIs. Coexistence with the
  Greek palette remains unverified in game.
- Accepted native placement identity, world rendering, object lifecycles, ghost
  previews, native saves/undo/redo and clipboard remain open. No game installation
  or visible launch occurred. Independent review and owner gameplay acceptance
  remain pending; multiplayer is not advertised.

With accepted-cell and object identity hooks, placement adapters can enable the
tools while retaining this separation between GUI selection and saved world data.
