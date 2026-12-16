# SH1:DE compatibility scope

The owner's target is to make SH1:DE content accessible and playable inside
SHC:DE, using a local importer for players with both games. This expands the
landscape framework; Smokelot's resources remain a separate consumer plugin.
This document records requirements, not a claim that the complete port works.

## Player choices

| Control | Intended behavior | Current state |
| --- | --- | --- |
| Editor landscape: Crusader / European / registered packs | Changes GUI, previews and subsequent painting/placement; preserves every existing placement | European 0.2 adapter built for three ground tools and oak/pine/chestnut; in-game acceptance pending |
| Lord appearance: Crusader / European | Uses the original European Lord look, independently of other selections | Mapping, runtime adapter and menu pending |
| Swordsman appearance: Crusader / European | Independent cosmetic selection | Mapping, runtime adapter and menu pending |
| Knight appearance: Crusader / European | Independent cosmetic selection | Mapping, runtime adapter and menu pending |
| Music: Crusader / SH1 | Selects the music source independently of sound effects/voices | Local music import implemented; playback routing and menu pending |
| Audio: Crusader / SH1 | Selects supported effects/voices independently of music | Local media import and FSB5 Vorbis WAV export implemented; in-game routing and menu pending |
| SH1 scenarios and campaigns | Play converted invasions in authored mission order with persistent progress | Private tools support seven numbered routes and two siege trails with explicit side selection. The full game [credited the first six military missions](SH1DE_MAP_PORTING.md#full-game-victory-in-mission6), including a [saved retry after defeat](SH1DE_MAP_PORTING.md#victory-after-a-defeat-and-a-saved-retry). A separate two-map profile [earned mission7 credit and opened mission8 in a new process](SH1DE_MAP_PORTING.md#full-game-victory-in-mission7). [Mission8 recovered a pending payment after a cold reload](SH1DE_MAP_PORTING.md#a-pending-mission8-payment-after-reload) and deducted 20 barrels once. The [reinforcements reached the keep after reload](SH1DE_MAP_PORTING.md#reinforcement-travel-after-reload) under explicit orders. A different two-map profile [won mission8 after a saved retry and opened mission9](SH1DE_MAP_PORTING.md#full-game-victory-in-mission8) without charging for the delivery again. Full-game automatic travel remains unverified. Native checks confirmed [victory and defeat in mission9](SH1DE_MAP_PORTING.md#native-victory-in-mission9) and the [mission19 gold payment after reload](SH1DE_MAP_PORTING.md#opening-gold). Later campaign credit, reload timing, custom scripts and some placements remain open. |

Appearance selectors must map idle, movement, attack, death, facing, owner colour
and previews correctly. They must preserve Crusader unit identities, combat
behavior and saved state. A matching sprite name or equal frame count does not
establish a valid animation mapping. Source Lord appearance is a cosmetic choice;
it is independent of lord/AI behavior and the landscape selected in the editor.

Use SE and Serp's applicable public services for lifecycle, shared hooks,
settings/menu coordination and saves. Do not require an unrelated mod host or
copy another framework's internals. Audit released APIs before adding a hook.

## Import implemented in 0.3

The [standalone SH1:DE importer](SH1DE_IMPORTER.md) also prepares the same
library independently of the framework installer. It can inventory a connected
or staged library and export supported embedded audio banks to WAV.

The guided Windows setup detects both Steam games, the BepInEx startup loader,
BepInEx core, SE, APIShared and the game files pinned by its build receipt. It
defaults to all supported SH1 graphics/GUI and additional source media, with a
smaller European editor profile available. Shared dependency installation remains
separate, with official links and a recheck action. No account credentials or
game launch are requested by setup.

Sprites/textures with stored pixels and Noesis resources use the source-verified
graphics exporter. Runtime-generated zero-data textures stay in the catalog with
an explicit unavailable reason; no bitmap is invented for them. Additional source media is imported from the game's loose `Assets`,
data `Assets` and `StreamingAssets` directories, using an explicit format
allowlist. Embedded AudioClip payloads, the TextAsset and actual font bytes are
extracted without running the SH1 engine. Unknown files are listed as excluded; executable code,
Unity engine assemblies and shaders are not treated as portable game content.
FSB banks are retained as source bytes. The optional exporter decodes
single-stream FSB5 Vorbis banks using a separately supplied decoder archive.
WAV/Ogg/M4A payloads retain their original encodings.

All source content is namespaced. SH1 resources do not overwrite Crusader files;
mods use verified resource IDs and load the local paths through their appropriate
adapters. Both games and Steam access checks remain required. Identical-looking
content is retained until equivalence is verified; a common filename alone is
not grounds for dropping assets.

`TryGetSh1DeAssetIds(ownerGuid, category, out ids, out reason)` lists installed
IDs (`graphics`, `map`, `music`, `audio`, `video`, `data`, or null for all).
`TryResolveSh1DeAsset` checks the file hash and current access before returning
its path, `Format`, `Category` and `RequiresConversion`. Listing is metadata
discovery; resolve before loading. Both calls run on the Unity loading thread
after Steam is ready. Imported XAML/HTML/data are inert; no automatic execution.

Source maps use format `sh1-map` with `RequiresConversion=true`. Raw FSB and
opaque data also require conversion. Importing them does not register playable
maps, invasions, campaigns, unit appearances or audio playback in Crusader.

## Gameplay conversion acceptance

See the [map and scenario porting guide](SH1DE_MAP_PORTING.md) for supported
terrain, placements, objectives, campaign startup and native acceptance results.

Map conversion needs explicit source/target format readers, version detection,
validated terrain/object/building/unit mappings and target serialization. Preserve
the source map, emit a separate converted file and a conversion report, and reject
unsupported records without pretending that a partial map is playable. Prove
equivalent positions, heights, terrain, ownership, economy, units, buildings,
invasions, triggers, events and objectives on representative scenarios.

A campaign/trail adapter additionally needs a source mission inventory, ordering,
briefings, victory/failure rules, unlocks and persistent progress. Validate
content/entitlements for the selected source edition and installed DLC. Do not
derive campaign order from alphabetic filenames. Each mission needs separate
gameplay acceptance; a copied `.map` or loadable terrain is insufficient.

The mixed editor retains its existing open gates for broader object families,
undo/clipboard, replacement growth, absent packs, multiplayer and Byzantine
Landscape coexistence. No installation, live game acceptance or independent
review is implied by offline importer/build results.
