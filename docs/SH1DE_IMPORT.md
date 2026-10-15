# SH1:DE local graphics import

The framework provides code and metadata. A player or modder who owns SH1:DE
uses their installed game to generate a local graphics library. No graphics are
included in this repository. The importer does not modify either game or install
a mod. A source directory must contain the expected Unity game data files; this
is installation validation, not an account/DRM ownership check.

## Setup and commands

From the repository root on Windows, with Python 3.11+:

```powershell
py -3 -m venv local/python
local/python/Scripts/python.exe -m pip install -r tools/import-requirements.txt
$sh1 = 'C:/Program Files (x86)/Steam/steamapps/common/Stronghold Definitive Edition'
local/python/Scripts/python.exe tools/sh1de_bridge.py scan --game-root $sh1 --out local/sh1de/catalog.json
local/python/Scripts/python.exe tools/sh1de_bridge.py find --catalog local/sh1de/catalog.json --type Sprite --prefix 'tile_land_macros ' --limit 5
local/python/Scripts/python.exe tools/sh1de_bridge.py recipe --catalog local/sh1de/catalog.json --type Sprite --prefix 'tile_land_macros ' --pack-id sh1de:european --out local/sh1de/terrain-recipe.json
local/python/Scripts/python.exe tools/sh1de_bridge.py import --game-root $sh1 --catalog local/sh1de/catalog.json --recipe local/sh1de/terrain-recipe.json --out local/sh1de/terrain-pack
local/python/Scripts/python.exe tools/sh1de_bridge.py verify --pack local/sh1de/terrain-pack
```

Use new output names for another run: catalogs, recipes and packs are never
overwritten. On POSIX use the virtual environment's `bin/python` instead. The
scanner can also inspect SHCDE with `--game shcde` for mapping research.

To prepare a recipe for **all currently supported graphical types**, use:

```powershell
local/python/Scripts/python.exe tools/sh1de_bridge.py recipe --catalog local/sh1de/catalog.json --graphics --qualified-ids --pack-id sh1de:graphics --out local/sh1de/all-graphics-recipe.json
```

That recipe can be passed to `import` like the terrain recipe. Full-library
extraction has not been run; decompressed PNGs and individual animation frames
may require substantially more disk space than the game's compressed textures.

## Catalog, recipe and output contracts

Catalog schema 1 inventories serialized Unity objects, top-level resource
companions and StreamingAssets. Each file has a relative path, size and SHA-256.
A source fingerprint covers the file table. Every object records its container,
internal serialized file, Unity path ID, type, source name and available exporter.
Failures are explicit; an incomplete catalog cannot generate recipes or imports.
No game code is loaded or executed. UnityPy parses the data offline.

Recipe schema 1 chooses a namespaced `pack_id`, exact source fingerprint and
an array of `{id, source_key}` mappings. Public logical IDs are distinct from
build-specific source locators. Name-based recipes reject ambiguous names;
explicitly edit the mappings or opt into `--qualified-ids` for an unambiguous
library inventory. Qualified IDs use source-locator hashes and should not be
treated as source-version-independent semantic aliases. Updating SH1:DE requires
a new catalog and mapping review, not silently rebinding old IDs by array order.

Pack schema 1 contains `pack_id`, source fingerprint, tool version, asset
records and `runtime_ready: false`. Each asset records its logical ID, source
locator/name/type, relative PNG path and output SHA-256. Sprites retain source
rectangle, normalized pivot, pixels per unit, border and logical image dimensions.
Frame names/numbers remain in the receipt; the importer does not stretch source
images to fit Crusader frames or equate numeric entity IDs between games.

Source hashes and the file inventory are verified before and after decoding,
including companion `.resS` data. Packs are built in a temporary sibling directory
and appear at the output path only after all selected exports succeed. Failures
do not leave an apparently complete pack. `verify` checks IDs, relative paths and
every exported graphic's hash. Keep receipts and graphics in ignored `local/`.

## Current support and remaining work

Sprite and Texture2D PNG export are implemented. Audited Noesis MonoBehaviour
objects also support XAML export via `recipe --ui`: name, source URI and XML are
read from exact counted UTF-8 fields. Other MonoBehaviours, materials, fonts and
shaders remain inventory-only. Whole imported screens are review inputs; the
runtime uses atlas crop data and does not execute an SH1:DE screen. A graphics library is
not automatically a landscape: terrain role/frame bindings, shadows, elevation,
rotations, object lifecycle frames, native rendering and save integration need
their own adapters and validation.

For editor GUI import and reference-pack preparation, see
[the editor prototype](EDITOR_PROTOTYPE.md).

The European importer is a reference content source for the general framework.
Smokelot's custom pack will register its own resources separately. Imported images
are not global replacements of Crusader sprites. The intended runtime resolves
graphics using the template identity recorded for a painted cell or placed object.

UnityPy usage follows its [upstream documentation](https://github.com/K0lb3/UnityPy).
The complete importer environment is pinned in `tools/import-requirements.txt`.
