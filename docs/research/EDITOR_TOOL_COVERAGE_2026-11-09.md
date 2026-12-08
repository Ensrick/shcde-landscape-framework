> Research record, 2026-11-09 (Claude). Offline analysis of local catalogs and decompiled game code; nothing here is in-game verified. Scratch evidence (`work/`) stayed local and is not committed.

# Landscape Framework: European tool coverage matrix

Read-only research, 2026-11-09. No repo, game or config file was changed and nothing was launched.
Repo HEAD `1372a5a`. Crusader managed assembly SHA-256 `bc8b6a39...fd789` (matches `WorldPlacement.ManagedHash`).

## Evidence key

| Tag | Source |
|---|---|
| [HUD] | Both `HUD_Main` XAMLs decoded read-only with `sh1de_bridge.decode_noesis` (`work/shc_HUD_Main_0.xaml`, `work/sh1_HUD_Main_0.xaml`; slot dump `work/hud_slots.json`) |
| [TXT] | Game text: Crusader `Assets/Text/crusader.txt` section `>>9` (line 116+n = `TEXT_BUBBLE_HELP_TEXT_n`), `>>229` (line 5178+n = `TEXT_NEW_CTEXT_n`); SH1 `stronghold.txt` `>>9` at line 104 (`work/labels.json`) |
| [ENUM] | Decompiled `Enums.eMappers` / `Enums.GM` (ilspycmd; `work/Enums.cs`, `work/sh1_Enums.cs`) |
| [ACS] | Decompiled Crusader `spriteLoader.cs` (`addGMFile` list, lines 264-402) and `SpriteMapping.cs` (`setGenericBuildingTileGraphic`, `getBodyImage`) in `work/` |
| [LT] | Ghidra/pixel research in `shcde-landscape-themes/docs/research/tile_inventory.md` (FUN_1800650c0 / FUN_180065830) and `theme_research_assets.md`. Secondary source; their own [unverified] marks carried over |
| [SE-RE] | `shcde-script-extender/ReverseEngineering/structs/Custom.h:5968-5989` (Crusader `VegType` names) |
| [CAT] | Exact frame-number sets from `local/sh1de/catalog-with-gui.json` vs `local/placement-audit/crusader-catalog.json` (`work/fam_frames.json`). "SAME" = identical name set, not just equal counts |
| [KERN] | `tools/verify_native_placement.py:139-141`: surface kernel `0x70105` exercised with TileType kinds 1, 2, 16, 32, 64, 128 |

## Status legend

- **ENABLED**: in `world.json` commands today.
- **READY**: every native frame name the tool draws exists in SH1 with the identical frame set. Wiring tier:
  - **T1** config only: art already imported, accepted-cell site already fires. Add the command and filter.
  - **T2** art exact, needs identity: a new accepted-write observer (property-flag tools) or a vegetation-kind extension.
  - **T3** art exact, needs renderer/import work: new family import plus frame normalisation, or a new object class (animals).
  - **PASS** identity-neutral (height tools): no art, only needs to stop being blocked in European mode.
- **NEEDS MAPPING**: names or counts differ.
- **NO SH1 SOURCE**: the family does not exist in SH1 (Crusader-only desert content).
- **?**: the native family behind the tool is not verified. The status is conditional.

## Key cross-game facts

- Crusader and SH1 share the `eMappers` numbering. SH1 `MAPPER_WOLF`=221 is Crusader `MAPPER_LION`=221; `MAPPER_BEAR`=223 in both games [ENUM].
- Crusader reuses SH1 family names for desert art: `Tree_Oak` is "Date Palm", `tree_pine` "Coconut Palm", `Tree_Chestnut` "Olive Tree", `tree_birch` "Cherry Palm" [TXT 170-173; LT]. So the enabled oak/pine/chestnut already replace Crusader palms/olive with SH1 trees.
- The same HUD element carries different commands in each game. The binder matches by command, so this is safe (`prepare_sh1de_editor.py:39-53`).
- All nine macro ground types draw from one family, `tile_land_macros` (GM55, 1648 frames, SAME), which the European profile already imports whole. Each type uses its own 152-frame block [LT].

## Matrix (every MEMenuGrid landscape tool in the Crusader HUD)

### Texture panel (`METextureMenu`)

| Command (id) | Crusader element / label [HUD][TXT] | Native family drawn | SH1 HUD command | SH1 vs SHC frames [CAT] | Status |
|---|---|---|---|---|---|
| MAPPER_DIRT (18) | ButtonMETexturePebbles / Earth and Stones | GM55 `tile_land_macros` 153-304, TileType 0x02 [LT][KERN] | MAPPER_DIRT ("Dirt") | 1648 SAME | **ENABLED** |
| MAPPER_LAND (5) | ButtonMETextureMud / Earth | GM55 305-456 (clear site 0x7aff0) [LT] | MAPPER_LAND ("Land") | SAME | **ENABLED** |
| MAPPER_GRASS (19) | ButtonMETextureGrass / Oasis Grass | GM55 457-608, 0x10 [LT][KERN] | MAPPER_GRASS ("Grass") | SAME | **ENABLED** |
| MAPPER_SCRUB (7) | ButtonMETextureLightMud / Scrub | GM55 761-912, 0x01 [LT][KERN] | none in HUD (enum only) | SAME, already imported | **READY T1**. Brush-to-kernel dispatch [unverified]. SH1 art in this block needs a visual check |
| MAPPER_SCRUBGRASS (341) | ButtonMEScrubGrass / Thick Scrub | GM55 1193-1344, 0x80 [LT][KERN] | none (not in SH1 enum) | SAME, imported | **READY T1** (same caveats) |
| MAPPER_DUNES (340) | ButtonMETextureStones / Driven Sand | GM55 609-760, 0x40 [LT][KERN] | none (not in SH1 enum) | SAME, imported | **READY T1** by name/count. It is desert content; what SH1 draws in block 609-760 is [unverified visually] |
| MAPPER_ROCKY (10) | ButtonMETextureRocks / Rocks | GM56 `tile_rocks8`, frame (rand&7)+shade*8, ImpassableEdge [LT code 0x380000] | MAPPER_ROCKY | SH1 544 (1-544) vs SHC 740 (1-740) | **NEEDS MAPPING**: 196 Crusader frames have no SH1 name |
| MAPPER_BOULDERS (12) | ButtonMETextureStoneOre / Boulders | GM12 `tile_land3` (33-96 stone piles; bases 0xc0020-0xc0050, 0xc00ee) [LT; exact state map unverified] | MAPPER_BOULDERS | 195 SAME, imported | **READY T2** (HasStone property write, not observed) |
| MAPPER_IRON (16) | ButtonMETextureIronOre (Terrain menu in SHC) / Iron | GM12 `tile_land3` (239/247 sampled) [LT; exact ids unverified] | MAPPER_IRON | SAME, imported | **READY T2** |

### Terrain/height panel (`METerrainMenu`)

| Command (id) | Label [TXT] | Native family | SH1 | Frames | Status |
|---|---|---|---|---|---|
| MAPPER_RAISE (2), LOWER (3), HILL (37), MOUNTAIN (36), MIN (21), EQUALISE (23), PLAIN1 (47) Mid Plain, PLAIN2 (48) Hi Plain | Raise/Lower Land, Hill, Mountain, Min Height, Equalize, Mid/Hi Plain | GM2 `tile_land8` height bands `(rand&3)+shade*4+((h>>3)*32-32)` [LT], GM3 `tile_chevrons` sides, GM9 `tile_cliffs`, GM55 elevation sub-offset [LT] | all present | 512/512/65 SAME, all imported | **READY PASS**. They carry no identity; the slopes of European cells already route. Today `GateTools` disables them and `Enter()` blocks them in European mode. Note: `tile_cliffs` frame 65 differs in size/anchor between games [LT] |

### Water panel (`MEWaterMenu`)

| Command (id) | Label | Native family | SH1 | Frames | Status |
|---|---|---|---|---|---|
| MAPPER_SEA (4) | Sea | GM166 `tile_sea_new_01` + `tile_sea_shore` (stored at ID offset 2167, spriteLoader.cs:280-281) [ACS]; GM5 `tile_sea8`; GM173 `anim_whitecaps_wave` [LT/ACS] | MAPPER_SEA | 937 / 816 / 1159 / 212 all SAME | **READY T3**: GM166/GM5 raw images are light-encoded, see gate G7 |
| MAPPER_BEACH (8) | Beach | GM55 913-1064, 0x20 [LT][KERN]; beach-to-sea GM2 [LT, from SE notes] | MAPPER_BEACH | SAME, imported | **READY T1** if Beach paints through the 0x7082e kernel (kind 0x20 is accepted there, dispatch [unverified]); otherwise T2 |
| MAPPER_RIVER (14) | River | GM5 `tile_sea8` banks 205-340, flow 1805-1864 [LT] | MAPPER_RIVER | 1159 SAME | **READY T3** |
| MAPPER_FORD (15) | Ford | [unverified], probably GM5 `tile_sea8` | MAPPER_FORD | SAME if GM5 | **READY T3 ?** |
| MAPPER_MARSH (17) | Marsh | GM55 1-152 (IsSwamp) [LT]; possibly GM5 205-332 [LT, unverified] | MAPPER_MARSH | SAME (GM55 imported) | **READY T2** |
| MAPPER_OIL (49) | Oil | GM55 1065-1192, 8 variants x 16 animation frames (IsPitch) [LT code 0x370428] | MAPPER_OIL | SAME, imported | **READY T2** |
| MAPPER_RIPPLE (151) | Ripple Feature | [unverified] water animation (`tile_sea8` / `anim_whitecaps*`) | MAPPER_RIPPLE | candidates SAME | **READY T3 ?** |
| STRUCT_POND_LARGE / STRUCT_POND_SMALL | Large Pond / Small Pond | [unverified]; structure placement | SH1 has them as BuildMenuGrid buttons (ButtonBuildPondLarge/Small) | unknown; `tile_buildings1/2` differ (434 vs 1546, 1052 vs 1229) if used | **NEEDS MAPPING ?** STRUCT path likely bypasses `PlaceMapperItem` scope [unverified] |
| STRUCT_POND5 / STRUCT_POND7 | Very Large Pond / "Holes" [TXT >>229] | [unverified] | none | unknown | **NEEDS MAPPING ?** |

### Vegetation panel (`MEVegetationMenu`)

VegetationType ids come from the SE enum. Crusader names come from [SE-RE].

| Command (id) | Element / Crusader label | VegType | Native family | SH1 | Frames | Status |
|---|---|---|---|---|---|---|
| MAPPER_CHESTNUT (40) | Olive Tree | 1 | GM31 `Tree_Chestnut` | MAPPER_CHESTNUT | 148 SAME | **ENABLED** |
| MAPPER_OAK (41) | Date Palm | 2 | GM70 `Tree_Oak` | MAPPER_OAK | 148 SAME | **ENABLED** |
| MAPPER_PINE (42) | Coconut Palm | 3 | GM30 `tree_pine` | MAPPER_PINE | 148 SAME | **ENABLED** |
| MAPPER_BIRCH (43) | Cherry Palm | 4 | GM29 `tree_birch` | MAPPER_BIRCH | SH1 73 (0-72) vs 148 (0-147) | **NEEDS MAPPING** (deliberately disabled) |
| MAPPER_SHRUB1A (130) | Bush1 / Desert Shrub | 5 (DesertShrub1) | GM71 `tree_shrub1` [unverified attribution] | MAPPER_SHRUB1A | 25 SAME | **READY T2 ?** |
| MAPPER_SHRUB2A (135) | Scrub / Desert Shrub | 10 ("Cactus1" in SE-RE) | GM72 `tree_shrub2` or GM200 `tree_cactii` [unverified] | MAPPER_SHRUB2A ("Shrub") | GM72 25 SAME; GM200 SHC-only | **READY T2 ?** if GM72, else NO SH1 SOURCE |
| MAPPER_SHRUB3A (153) | Bush2 | 0x10 Cactus2 | likely GM200 `tree_cactii` [unverified] | none (SH1 Bush2 = SHRUB1B) | 17 SHC-only | **NO SH1 SOURCE ?** |
| MAPPER_SHRUB3B (154) | Bush3 | 0x11 Cactus3 | likely GM200 [unverified] | none | SHC-only | **NO SH1 SOURCE ?** |
| MAPPER_SHRUB3C (155) | Bush4 | 0x12 DesertShrub2 | [unverified] GM71/72/200 | none | ? | **? (no SH1 command)** |
| MAPPER_SHRUB3D (156) | Bush5 | 0x13 Cactus4 | likely GM200 [unverified] | none | SHC-only | **NO SH1 SOURCE ?** |

### Rocks panel (`MERocksMenu`)

| Command (id) | Label | Native family | SH1 | Frames | Status |
|---|---|---|---|---|---|
| MAPPER_BIGROCK1-5 (205-209) | Big Rock West / South / East / North / Random Facing | GM12 `tile_land3` 1-32 crags [LT pixel finding; native unverified] | same five commands | 195 SAME, imported | **READY T2** |

### Animals panel (`MEAnimalsMenu`)

The family is inferred from the `GM_BODY_*` names [ENUM][ACS addGMFile]. The native spawn-to-file mapping is [unverified]. "x" = alternate frames.

| Command (id) | Element / Crusader label | Family (GM) | SH1 | Frames | Status |
|---|---|---|---|---|---|
| MAPPER_DEER (220) | Deer | `body_deer` (91) | MAPPER_DEER | 2056 + 640x SAME | **READY T3** (needs an animal identity and draw adapter) |
| MAPPER_RABBIT (222) | Rabbit | `body_rabbit` (93) | MAPPER_RABBIT | 768 + 128x SAME | **READY T3** |
| MAPPER_CROW (224) | Crow | `body_crow` (168) | MAPPER_CROW | 208 SAME | **READY T3** |
| MAPPER_SEAGULL (225) | Seagull | `body_seagull` (167) | MAPPER_SEAGULL | 144 SAME | **READY T3** |
| MAPPER_LION (221) | ButtonMEAnimalsWolf / Lion | `body_lion` (92) | SH1 id 221 = MAPPER_WOLF -> `body_wolf` (203) | lion 944+256x SHC-only; wolf 1056+384x in BOTH games | **NEEDS MAPPING** (lion to wolf, different layouts) |
| MAPPER_BEAR (223) | ButtonMEAnimalsBear / **Camel** [TXT 178] | `body_camel` (94) [label-derived] | MAPPER_BEAR -> `body_bear` | camel 816+128x SHC-only; bear 504+128x SH1-only | **NEEDS MAPPING** (bear vs camel) |
| MAPPER_GOAT (226) | Goat | `body_goat` (221) | none | SHC-only | **NO SH1 SOURCE** |
| MAPPER_HYENA (227) | Striped Hyena | `body_hyena` (222) | none | SHC-only | **NO SH1 SOURCE** |
| MAPPER_CONDOR (228) | Condor | `body_condor` (223) | none | SHC-only | **NO SH1 SOURCE** |
| MAPPER_CROCODILE (229) | Crocodile | `body_crocodile` (224) | none | SHC-only | **NO SH1 SOURCE** |

Coexistence: `LandscapeAnimals` 0.2.3 (from shcde-landscape-themes) is installed in the game's plugins. It restyles animal atlases, so a European animal adapter would act on the same sprites.

Also in MEMenuGrid: MAPPER_DELETE_EDITOR (Eraser) and MAPPER_BACK. These are not landscape art, but `GateTools` disables them in European mode and `Enter()` blocks them (gate G3). Treat them as PASS.

## SH1 content with no Crusader counterpart

SH1 `HUD_Main` mapper commands that match no Crusader HUD command [HUD]:

| SH1 command (id) | SH1 element / label | Crusader situation |
|---|---|---|
| MAPPER_MAX (22) | ButtonMETerrainMaxHeight / Max Height | Name exists in the Crusader enum; slot reused for SCRUBGRASS |
| MAPPER_WOLF (221) | ButtonMEAnimalsWolf / Wolf | Same id is Crusader MAPPER_LION; Crusader still ships `body_wolf` (GM203) |
| MAPPER_PEBBLES (13) | ButtonMETexturePebbles / Pebbles | In the Crusader enum; slot reused for MAPPER_DIRT |
| MAPPER_STONES (11) | ButtonMETextureStones / Stones | In the Crusader enum; slot reused for MAPPER_DUNES |
| MAPPER_FOAM (150) | ButtonMEWaterFoam / Foam | In the Crusader enum, not in the HUD |
| MAPPER_SHRUB1B-1E (131-134) | ButtonMEVegetationBush2-5 / Shrub | In the Crusader enum; slots reused for SHRUB3A-D |

The Crusader native's support for these hidden enum entries is [unverified]. Also SH1-only (build menu, not landscape): STRUCT_GATE_WOOD1A-D, STRUCT_KEEP_FOUR/FIVE, STRUCT_SUB_MENU_GATEHOUSES_WOOD.

SH1-only sprite families [CAT]: `body_bear` (504 + 128x) and `body_knight_top` (unit). There are no SH1 birch extras: SH1 has 73 birch frames, and 75 Crusader birch names (73-147) are absent in SH1. `tile_rocks8`: SH1 is a strict subset (1-544 of 1-740). Crusader-only landscape families: `tree_cactii` (17), `body_lion`, `body_camel`, `body_goat`, `body_hyena`, `body_condor`, `body_crocodile`.

## Gates: what must change to enable a READY tool

| # | Gate | Location | Applies to |
|---|---|---|---|
| G1 | Imported family list and native group | `tools/local_installer.py:28-30` (`WORLD_FAMILIES`, `WORLD_GROUPS`); import selection uses it at `:202-203` | Any new family (GM71/72, GM5, GM166, GM173, GM56, animals) |
| G2 | Frame id = int(name suffix), no ID offset | `tools/local_installer.py:303-313` | `tile_sea_shore` needs +2167 (`spriteLoader.cs:281`); dash families are 0-based |
| G3 | Command allowlist | `tools/local_installer.py:317` (`world.json` "commands") -> `WorldArtData.cs:33` -> `EuropeanWorldArt.cs:40-46` -> `WorldPlacement.cs:149` (`Enter`: commands outside the list return **false**, so the native placement is skipped) and `:162` (`Supports`) -> `EditorUi.cs:193,207` (button disable) | Every tool, including PASS ones |
| G4 | **Library revision salt** | `tools/local_installer.py:267` `"world-adapter-3"`. A commands-only change (all T1/PASS tools) leaves the recipe hash unchanged, so `:275-280` reuses the old revision and its old `world.json`. Bump the salt | T1, PASS |
| G5 | Coverage table (group, exact count) | `EuropeanWorldArt.cs:43` | Add e.g. (71,25), (72,25), (5,1159), (166,937+816) |
| G6 | Ground-tagging filter | `WorldPlacement.cs:203` (European surface tags only GRASS/DIRT; cleanup only LAND) | Add SCRUB, SCRUBGRASS, DUNES, BEACH |
| G7 | Tile frame lookup uses the raw native image | `WorldPlacement.cs:223-227` (`RememberFrame` stores raw args, `PlacementIl.cs:24-28`), `:236` lookup, `:243` warn groups. GM5/GM166 raw images encode light: `(image-1)%246+1` and `(image-2168)%816+2168` (`SpriteMapping.setGenericBuildingTileGraphic`, case 5/166). Importing water as-is would pick wrong frames. Option: the sprite-identity fallback `art.For(output.sprite)` already used for z=1 at `:237` | Sea, River, Ford, Ripple |
| G8 | Vegetation tagging/drawing | `WorldPlacement.cs:305` (`IsTreeCommand`), `:90` (create hook), `:252` (DrawObject only files 70/30/31), `:270` (file -> kind guess: `70?2 : 30?3 : 1`). Shrub1A-E may share GM71 [unverified], so read the live VegType instead of guessing from the file | SHRUB1A, SHRUB2A |
| G9 | Accepted-write observers | `AcceptedTerrainHook.cs:23` observes only the TileType surface write (0x7082e) and the earth clear (0x7aff0) | T2 property-flag tools (Marsh, Oil, Boulders, Iron, Big Rocks, Rocks) need new audited sites |
| G10 | GUI icon binding requires the command in **both** HUDs | `prepare_sh1de_editor.py:19-22` (`LABELS`), `:43` raises "Required editor command absent" | SCRUB/SCRUBGRASS/DUNES/SHRUB3*/Crusader-only animals cannot get SH1 icons this way (they keep native icons when enabled). Shared commands can be added to LABELS |
| G11 | Hard-coded status text | `EditorUi.cs:197` | Cosmetic |
| G12 | Verifier asserts | `tools/verify_world_bindings.py:26-38` (frame == suffix; birch special case) | Update with G1/G2 |

Behaviour today [code-derived, not tested in game]: `RouteTile` routes **every** imported group on a European-tagged cell (`WorldPlacement.cs:234-237`). So boulders, iron, big rocks (GM12), marsh and oil (GM55) placed in **Crusader** mode on a European cell probably already draw SH1 art, because they inherit the cell's identity. A T2 tool enabled only through G3 would therefore "inherit cell"; stamping European needs G9.

## Findings to check before extending object routing

1. **Probable off-by-one in European tree frames [code-derived; check in game].** Native vegetation draws `GetGMSprite(file, image - 1)` for files 29/30/31/70/71/72/97/200 (decompiled `SpriteMapping.cs:494-502`; `gmSprites[file][j]` holds name suffix j, `spriteLoader.cs:564`). `RouteObject` (`WorldPlacement.cs:256,294`) and `DrawGhost` (`:277`) instead look up `art.For(file, image)`, with keys equal to the name suffix (`local_installer.py:312`, `EuropeanWorldArt.cs:38`; test `World.Load.Tests/Program.cs:78` checks `For(70, 0)`). The European pose would be one frame ahead, and raw 148 would miss. This affects enabled oak/pine/chestnut and any shrub extension.
2. Duplicate enum values: MAPPER_DOWN = MAPPER_BIGROCKS = 20, and REPORT1-8 = MP_KEEP1-8 = 240-247 [ENUM]. `WorldPlacement.cs:146` uses `ToString()`, so the name for these ids is ambiguous. None of the HUD landscape tools above uses these ids.
3. SH1 TileType semantics for blocks 609-760 (Driven Sand), 761-912 (Scrub) and 1193-1344 (Thick Scrub) are unknown. The names exist; the art needs a quick visual review before calling T1 tools done.

## Work files (all under `coverage/work/`)

`hud_slots.json`, `labels.json`, `fam_frames.json` (exact frame sets per family, both games), decoded HUD XAMLs, decompiled `Enums.cs` / `sh1_Enums.cs` / `spriteLoader.cs` / `SpriteMapping.cs` / `EditorDirector.cs`, SE `VegetationType`/`TileType`, and the helper scripts `dump_huds.py`, `slots.py`, `labels.py`, `fam2.py`.
