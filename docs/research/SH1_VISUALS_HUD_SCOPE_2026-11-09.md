> Research record, 2026-11-09 (Claude). Offline analysis of local catalogs and decompiled game code; nothing here is in-game verified. Scratch evidence (`work/`) stayed local and is not committed.

# SH1:DE visuals + HUD into SHCDE: scoping (2026-11-09)

Read-only research. No repo, game or library file was changed; no game was launched.
Sources: SH1 catalog `local/sh1de/catalog-with-gui.json`, Crusader catalog
`local/placement-audit/crusader-catalog.json`, the installed full SH1 library
`<library store>\revisions\90f106f3…\pack` (83,202 sprite PNGs, 111 textures,
81 XAML), and targeted UnityPy reads of the installed Crusader data (catalog file sizes
re-checked; game build 24816905). SE source citations are `git show v2.14.3:` from the local
SE fork (the installed SE is 2.14.3). Evidence files: `work/` beside this file.

**Family key.** Family = sprite name minus trailing `[-_ ]digits[x]`. This gives 182 SH1 and
223 Crusader families. The pre-made `..\families.json` does not strip `-123x`, so it splits
`body_*` into ~15k pseudo-families; its "14,496" figure is not a family count.

Overall: 160 families have equal frame counts (68,483 SH1 frames), 19 differ (12,742 SH1 /
17,801 SHC frames), 3 are SH1-only (1,977 frames), 44 are Crusader-only (49,071 frames).
80,522 of 83,202 SH1 sprite names also exist in Crusader. **A shared name does not mean
shared pixels** (section 2).

## 1. Category breakdown

Sample verdicts come from section 2 (n = sampled sprites). "Same art" = mean abs. error
under 6/255 (re-encoding noise; checked by eye on 10 pairs).

| Category | SH1 fam / frames | SHC fam / frames | Name/count status | Sample (n) | Assessment |
|---|---|---|---|---|---|
| Terrain (land_macros, land8, land3, land_and_stones, farmland, cliffs, chevrons, flatties) | 8 / 3,552 | 8 / 3,552 | all same count | 3 same, 5 different (8) | **Mixed**: some frames identical (farmland, some macros), many re-skinned (grass vs sand, grey vs ochre cliffs) |
| Water (sea8, sea_new_01, sea_shore, whitecaps, whitecaps_wave) | 5 / 3,156 | 5 / 3,156 | all same count | 4 same, 1 different (5) | **Likely mostly identical** |
| Rocks (tile_rocks8) | 1 / 544 | 1 / 740 | count differs | 2 different (2) | **Differs** (dark grey vs brown) |
| Trees/plants | 7 / 668 | 8 / 760 | birch 73/148; cactii SHC-only | apple, shrub1 same; oak, pine, chestnut, birch x2 different (7) | **Differs**: Crusader's `Tree_Oak`/`tree_pine`/`tree_birch` slots hold **palms** in sampled frames; apple/shrubs identical |
| Animals | 11 / 9,775 | 16 / 14,583 | bear SH1-only; camel, condor, crocodile, goat, hyena, lion SHC-only | cow, wolf, dog, rabbit same; deer different (5) | **Mostly identical**; Crusader `body_deer` is a gazelle |
| Buildings (tile_buildings1/2, workshops, churches, goods, ruins, 37 anim_* work animations) | 42 / 7,161 | 42 / 9,427 | buildings1 434/1546, buildings2 1052/1229, churches 286/741, ruins 100/638, inn 87/71 | 8 different, 2 retinted (10) | **Differs** (stone/timber vs sandstone; workshops/quarry retinted) |
| Castle/walls/defences (tile_castle, tile_walls, anim_castle/drawbridge/flags, tunnels, oil, pits, gate) | 13 / 2,263 | 15 / 2,006 | castle 1467/1234, walls 80/35, anim_castle 122/106, drawbridge 128/130, flags 128/131; crusader/arab flags SHC-only | 7 different, 1 same (8) | **Differs** (grey vs sandstone); SH1 has extra castle/wall frames |
| Units: military + siege | 24 / 20,583 | 52 / 64,204 | swordsman 1216/1184, knight 1344/2080, lord 1216/1936; `body_knight_top` SH1-only; 29 Arab/Bedouin/lord variants SHC-only | archer, maceman same; lord x2, knight x2, swordsman different (7) | **Generic troops likely identical; Lord/Knight/Swordsman differ** (= LF-018). SH1 knight is two layers (`body_knight` + `body_knight_top`, like Crusader's horse archer); Crusader knight is one 2,080-frame family |
| Units: civilians/workers | 30 / 33,019 | 30 / 34,295 | hunter 2240/2496, peasant 1868/2888 | farmer, peasant frames differ (2) | **Unclear**: art style looks shared, but same-name frames differ (frame indices shifted) |
| Effects/floats/overlays | 17 / 2,212 | 17 / 2,323 | floats 171/281, floats_new 186/187 | 4 same (4) | **Likely identical** (Crusader adds floats) |
| Editor/UI sprites, debug, mask sheets | 24 / 269 | 29 / 309 | `body_info`, 5 mask sheets SHC-only | logo same, app icon different (2) | Mostly identical; irrelevant to the port |
| HUD/GUI (Noesis XAML + atlases) | 81 XAML; 3 atlases, 1,391 crops | 105 XAML; 4 atlases, 3,890 crops | 1,262 shared crop keys | see section 3 | **Art-only reskin for most shared keys**; Crusader-only screens have no SH1 art |
| Menus/loading/briefing textures | 24 (StoryNarrative x11, CampaignDLC x5, SiegeTrailMap x2, victory x2, MapEditor, logo, partner logos, faded briefing BG) | 168 (HistoricalCampaign x107, Skirmish* maps/backgrounds, tslice x32, MenusBackground, loading background…) | 4 names shared | MapEditor, victory_military_small differ; Partner_Logos, logo1 identical | **SH1-only content**, tied to campaigns (LF-017) |
| Cursors (texture) | 10 | 20 | Crusader adds 32px + scimitar sets | hand/sword/jester: SH1 32x32 vs SHC 64x64 | Differs in resolution |
| Engine textures (LDR_LLL1_* noise, SMAA, falloff, Large/Medium/Thin) | 48 | 49 | same names | LDR_LLL1_0, Large01 pixel-identical | Identical; not art |
| Source media (library `sources`) | 372 webm videos, 138 help PNGs, 135 help HTML | n/a | | not compared | Visual, but belongs to campaign/briefing work |

SH1-only gameplay-visible content (needs new objects, not just art): `body_bear`, castle
keeps 4/5 and wooden gatehouses (HUD commands `STRUCT_KEEP_FOUR/FIVE`,
`STRUCT_GATE_WOOD1A-D`), editor tools `MAPPER_WOLF`, `MAPPER_FOAM`, `MAPPER_PEBBLES`,
`MAPPER_STONES`, `MAPPER_SHRUB1B-E`, `MAPPER_MAX` (from HUD_Main command diff).

## 2. Pixel identity sample (60 sprites)

Method: 60 SH1 sprites chosen at random (fixed seed) among names that exist once in both
games, across 10 categories. SH1 side = library PNG; Crusader side = the same sprite decoded
in memory with the importer's canvas rule (`tools/sh1de_bridge.py:328-345`). Same-size pairs:
alpha-masked RGB mean abs. error. Different-size pairs: trimmed to alpha bounds and
best-offset aligned (≤12 px slack). For non-matching samples, the Crusader family was also
searched for an equal-size frame (metadata filter, ≤40 decodes per sample).

| Result | Count | Examples |
|---|---|---|
| Pixel-identical | 1 | `logo1` |
| Same art, re-encoded (MAE < 6) | 12 | body_cow, body_maceman, tree_apple, tree_shrub1, tile_farmland, tile_land_macros 098, tile_land_and_stones, tile_sea8 794, tile_sea_new_01, tile_sea_shore, floats, cursors |
| Same art, different canvas/trim | 8 | body_archer, body_wolf, body_dog, body_rabbit, blast3, floats_new, anim_drawbridge, anim_whitecaps_wave |
| Same art, retinted (MAE 6-20) | 2 | tile_workshops 1253, anim_quarry |
| Different image | 37 | trees x5 (palms), knight x2, lord x2, swordsman, deer, castle x3, walls x2, cliffs, rocks x2, buildings1/2 x4, churches x2, goods, inn, terrain x4, sea8 1003, flags, anim_castle, peasant, farmer, app icon |

Findings:
- For 25 of the 37, the SH1 image is absent from the Crusader family, not merely
  renumbered. In 16 cases no Crusader frame has the same canvas size. In 9 more, every
  same-size frame was decoded and none matched. The other 12 were only partly searched
  (40 of hundreds of candidates). Caveat: art re-canvased to another size would escape
  this search (`work/search_results.json`).
- 35 of 60 same-name pairs differ in size and/or pivot. Frame N in one game is not frame N
  in the other, even in equal-count families. This backs `docs/SH1_COMPATIBILITY.md:22`.
- Same-name terrain frames differ in size (tile_land8 2/2, tile_land_macros 2/3). The
  installed European adapter maps terrain/trees by native name and number
  (`EuropeanWorldArt.cs:26`, `tools/verify_world_bindings.py:26-27`). That gives the right
  slot only if each tile number has the same role in both games. This is [unverified]; it is
  already part of the open visual-acceptance gate.
- A per-frame "SH1-only art" manifest needs a hash of all 80,522 shared names plus a content
  search. That is a heavy offline scan, which needs the owner's OK. With 60 samples, a
  family's verdict is indicative only.

Extra texture check (12 small textures): LDR_LLL1_0, Large01, pointer, Partner_Logos,
logo1 x2 identical; MapEditor and victory_military_small different; hand, sword,
jester_page and icon differ in size.

## 3. HUD

### 3.1 Inventory

| | SH1 | Crusader |
|---|---|---|
| Noesis XAML | 81 (`x:Class="Stronghold1DE.*"`) | 105 (`CrusaderDE.*`) |
| Identical text | BackgroundScreens, NoesisTheme.Colors.Dark/Fonts, SVG_Images, Theme.DarkRed | same |
| SH1-only screens | STORY_* x6, StoryScreens, FRONT_EcoCampaign, FRONT_ExtraEcoCampaign, UI-CandleAtlas, UI-ROL | |
| Crusader-only screens | | HUD_AlliesPanel, HUD_CoatOfArms, HUD_ExtremePowers, HUD_Leaderboard, HUD_MeritPanel, HUD_MPResync, HUD_EditorWarning, HUD_CustomTrailsSelect, FRONT_SandsTrail1-8, FRONT_CoopTrail1-4, FRONT_Trail3, FRONT_Extra5-7Campaign, FRONT_Multiplayer_Setup/AISettings, FRONT_ManageTrail, FRONT_SkirmishMasters, FRONT_Story, CheckBox_Template, WGT_Heading2, WGT_SkirmishMastersRow, 3 atlases |
| Atlases | UI-MasterAtlas 8192x4096 (1,323 crops), UI-CandleAtlas 2048x4096 (13), UI-ROL 4096x4096 (55) | UI-MasterAtlas 8192x8192 (2,222), UI-Colour1/2Atlas 4096² (729 each), UI-TrailAtlas 8192² (210) |

The atlas dictionaries are merged once at application level
(`ApplicationResources.xaml`: MasterAtlas, TrailAtlas, Colour1, Colour2). HUD_Main uses only
`StaticResource` (1,043 references, no `DynamicResource`). The installed SE 2.14.3 ships its
own override copies of the four atlas dictionaries and almost all GUI XAML (125 files under
`000shcdese/Override`).

### 3.2 Atlas crop keys (the art layer)

| Bucket | Keys | Meaning |
|---|---|---|
| Shared key, same size: identical or re-encoded (MAE < 6) | 554 | Already the same art: nothing to port |
| Shared key, same size: retinted (6-20) | 151 | e.g. all 88 scribe portraits (grey vs beige hood), marriage partners |
| Shared key, same size: different (≥ 20) | 156 | **Real reskin**: HUD frame strips `UI-HUD 000/001/003/007` (carved wood + Celtic knot vs carved stone with arched windows), keep icons A001-A020, unit portraits Z001-008 (blue vs red), resource/objective tabs |
| Shared key, size differs | 401 | 71 are exactly 2x in Crusader (panel borders/corners, buttons, sliders, cursors); 88 within ±4 px; 242 redrawn icons (e.g. `UI-Buildings B001`: SH1 thatched hovel, Crusader adobe house) |
| SH1-only keys | 129 | 13 candles, 7 ROL, ~100 `*_sketch` help sketches, wooden_panel_*, some building icons |
| Crusader-only keys | 2,628 | 980 MasterAtlas (by prefix: skirmish 171, seals 75, ranks 22, new building/button icon ranges), 1,458 player-colour variants (Colour1/2, e.g. `UI-Buttons O034 Green`), 190 trail |

### 3.3 HUD_Main structure

- Named elements: 252 SH1 / 318 SHC, 240 shared. Of the shared ones, 20 have identical
  layout and art keys, 132 have the same layout but a different sprite key, and 88 differ
  in layout (Width/Height/Margin, e.g. `ButtonBuildStables`, `RadioButtonMERuins`).
- Commands: 65 Crusader-only (Arab/Bedouin troops, outposts, dock, mosques, ruins 14-34,
  ruin page toggles, waterpot, desert ponds, `MAPPER_DUNES/SCRUB/LION/HYENA/CROCODILE/GOAT/CONDOR`,
  allies and merit buttons), 16 SH1-only (listed in section 1).
- 110 Crusader HUD_Main art keys have no SH1 crop (e.g. `UI-Buildings N027-N076`,
  `UI-Buttons A049-A066`, `G151-159`, `F019x2/x4`). These are probably the icons of the
  Crusader-only buttons above [inferred from key ranges, not checked one by one]. They
  would have to keep Crusader art.
- The HUD_Main bindings are nearly identical: SH1 uses 9 distinct, Crusader 15 (adds
  allies, merit, skirmish visibility). So a reskin is **art + some layout, not new logic**.

Other screens (shared named elements / Crusader-only elements / Crusader keys absent from SH1):
HUD_Buildings 267/51/2; HUD_Troops 57/17/0; HUD_Options 56/46/17; HUD_Briefing 53/19/17;
HUD_MissionOver 4/27/58 (completely reworked); FrontendMenus 50/118/38 (reworked);
HUD_ControlGroups 152/0/0; HUD_Goods 1/0/0 (40 of 42 keys differ in size).
Crusader-only screens HUD_CoatOfArms, ExtremePowers, Leaderboard and MeritPanel use only
keys with no SH1 crop (79/25/6/11).

### 3.4 Current mechanism and how far it generalizes

What it does now:
- **Anchor.** One owned anchor grid is injected into HUD_Main's LayoutRoot through SE's
  text hook (`FrameworkPlugin.cs:87,107-124`, `EditorXaml.cs:15-30`).
- **Crops.** Crops come from the imported SH1 dictionaries, read as data. Only
  BitmapImage + CroppedBitmap entries are accepted, and textures are keyed by
  `source_name + ".png"` (`PackReader.cs:99-103,117-151`).
- **Slot binding.** Exactly 7 editor slots are bound offline, by `CommandParameter`
  (`tools/prepare_sh1de_editor.py:19-22,25-53`).
- **Runtime swap.** The SH1 atlas PNG is loaded into a Texture2D and registered with
  Noesis under a unique key. One CroppedBitmap is built per key
  (`EditorUi.cs:212-236`). It is applied per control as `PropEx.Sprite1-4` with
  `SetCurrentValue`, and every original value or binding is recorded for restore
  (`EditorUi.cs:180-195,249-265`). Controls are found via `FindGlobalElement` (`EditorUi.cs:182`).

Parts that generalize:
- The crop reader, texture registration and SH1 hash/Steam gating can be reused as they are.
- The offline "audit native binding, emit a mapping file" pattern also generalizes. It
  scales to an element-name or key mapping for the 240 shared HUD_Main elements.

Parts that do not scale:
- Per-control `SetCurrentValue` only reaches elements that have a known name and
  `PropEx.Sprite*`. Much of the HUD art comes through styles/templates and unnamed
  `Image`/`ImageBrush` elements via `StaticResource` (1,043 in HUD_Main). Patching those
  one by one, with restore, is not practical.
- `EditorXaml.Inject` only adds an anchor. It never rewrites art.

A plausible whole-HUD route, all [unverified in game]:
- **Dictionary patch at load time.** Add a second `OnTextFileAssetProcess` handler on
  `Assets/GUI/Sprites/UI-MasterAtlas.xaml`, plus TrailAtlas for the 20 shared ROL keys.
- **What it rewrites.** For each mapped shared key, point the CroppedBitmap at a
  framework-registered SH1 atlas and SH1 SourceRect. Crusader-only keys stay native.
- **Restart to switch.** The dictionaries merge once into application resources, so the
  skin would be chosen at startup. Live switching would need screens reloaded, or
  `StaticResource` rewritten to `DynamicResource` [unverified Noesis behaviour for
  `PropEx` attached properties].
- **Element remaps.** Elements where SH1 uses a different key (132) or a different layout
  (88) need a second, element-level XAML patch generated offline. This reuses the
  prepare-tool approach; SH1 screens are never executed.

Facts from SE that constrain this (v2.14.3 source):
- **Text hook only fires for overridden files.** `OnTextFileAssetProcess` fires only for
  XAML present in SE's override file index (`GameAssetManagerAPI.cs:1039-1048`, called
  from `NoesisXamlProvider_Hooks.cs:16-31`). Today it fires for the atlas dictionaries and
  HUD_Main only because SE ships override copies of them. If a future SE drops a copy,
  the patch silently stops working. Write the dictionary patch to fail closed.
- **Last-write-wins.** File overrides use last-write-wins (`GameAssetManagerAPI.cs:349-352`).
  A dictionary patch is applied in memory on top of whichever copy wins, so it is not
  overwritten by other mods' files. Other mods' `Patches/` still compose before and after it.
- **Texture registration.** The SE Noesis texture hook loads mod textures by URI once per
  URI (`NoesisTextureProvider_Hooks.cs:49-73`). The framework's own `Register` of unique
  keys avoids clashing with that. Whether a relative URI written into the patched
  dictionary resolves to the framework's registered key is [unverified].
- **Memory.** One 8192x4096 RGBA SH1 atlas is about 128 MiB in memory, alongside
  Crusader's 8192² atlases. Memory and load time need measuring.

This route conflicts with a documented decision: "SH1:DE GUI assets are imported locally
where needed, rather than replacing Crusader's global GUI atlas" (`docs/ARCHITECTURE.md:37-38`).
A whole-HUD skin needs that line revised by the owner.

World-side counterpart, for completeness:
- **Global overrides exist.** SE 2.14.3 has global sprite overrides
  (`Override/Sprites/<name>.png`) and whole GM-group atlas overrides
  (`Override/Atlas/<gm>/atlas.*`) (`GameAssetManagerAPI.cs:355-364`). They are applied once
  after sprites load, and the atlas override must be registered before that
  (`GameAtlasManagerAPI.cs:33-48`, `GameSpriteManagerAPI.cs:102-127`).
- **Rejected for landscapes.** ADR 0001 rejects global overrides for landscape identity
  (`docs/decisions/0001-landscape-packs-and-local-import.md:19-20`).
- **Possible fit for appearances.** They could suit startup-time cosmetic choices
  (LF-018 appearances), if the owner accepts restart-to-apply. Even then, the frame mapping
  must not be name-based (section 2).

## 4. Implementation plan (ordered) and open questions

1. **Identity manifest (evidence).** Owner-approved full scan: hash every shared-name frame
   and content-match SH1-only images. Output per family: identical / re-encoded / retinted /
   different / SH1-only. Families that are already identical (water, effects, generic
   troops, most animals) then need no runtime work.
2. **HUD skin adapter, art-only first.** Use a load-time `UI-MasterAtlas.xaml` patch for the
   705 same-size shared keys (identical and retinted included), plus the 156 that
   differ. Keep Crusader-only keys native. Fail closed if SE stops serving the dictionary
   override. Restart to apply. Prove URI resolution and memory in a headless/windowless
   probe before any owner test.
3. **HUD size/layout pass.** Decide how to show the 401 size-different keys (2x chrome,
   redrawn icons). Then emit an offline element-level patch for HUD_Main / HUD_Buildings /
   HUD_Troops / HUD_Options (132 key-different, 88 layout-different elements in HUD_Main).
4. **Editor palette completion** on the existing per-placement routing: birch (73 vs 148
   frames), shrubs/apple (likely identical: confirm in step 1), rocks (differs), water
   (likely identical).
5. **Buildings and castle per placement:** tile_buildings1/2, churches, workshops, goods,
   castle, walls and their anim_* families. This needs object lifecycle and frame mapping
   (MIXED_EDITOR open gate "further object families").
6. **LF-018 appearances** (Lord 1216 vs 1936, Knight 2-layer 1344+1344 vs 2080, Swordsman
   1216 vs 1184). After that, only the unit families that step 1 shows actually differ.
7. **Wildlife per landscape:** deer (Crusader gazelle) and bear (SH1-only).
8. **Front-end, menus and briefing** visuals, with LF-017 campaigns. LF-020 options for
   everything that has a switch.

Open design questions (not answered in the docs):
1. Should the whole HUD skin supersede `docs/ARCHITECTURE.md:37-38` (global atlas
   replacement)? Is it one global option, or tied to the editor landscape dropdown or
   per map?
2. Is restart-to-apply acceptable for the HUD skin (and SE-atlas-based appearances), or is
   a live toggle required?
3. Crusader-only HUD elements (Arab/Bedouin troops, mosques, outposts, ruins, allies, merit,
   coat of arms, extreme powers, trails): keep Crusader art (mixed look), hide them in SH1
   skin, or derive SH1-styled versions? Derived art raises the unverified Firefly-permission
   issue.
4. Resolution policy: upscale SH1's 1x chrome into Crusader's 2x slots, or keep Crusader
   chrome where SH1 is lower resolution?
5. Player-colour HUD icons: Crusader has 1,458 colour variants and SH1 has none (its unit
   portraits are blue). Which colour should the SH1 skin show for the local player?
6. Outside the editor (skirmish/campaign construction), how is SH1 building/castle art
   chosen: per map metadata, per player, or global? The docs define identity only for
   editor placements.
7. SH1-only content (keeps 4/5, wooden gatehouses, bear, wolf/foam/pebbles/stones tools):
   in scope as new objects, or excluded from "all visuals"?
8. Does "all SH1 visuals" include front-end/menus/loading and the 372 SH1 videos now, or
   only with LF-017 campaigns?
9. Is the HUD skin local-only in multiplayer (cosmetic), and how should it coexist with
   other GUI-patching plugins? There is no ordering contract beyond SE load order.

## Evidence files (scratch)

`work/xamlcmp.json` (XAML text diff), `work/atlas_stats.json` + `work/atlascmp.json`
(per-key crop results), `work/hud_report.json`, `work/categories.json`,
`work/sample_results.json`, `work/align_results.json`, `work/search_results.json`,
`work/sample_final.json`, `work/texcmp.json`, contact sheets `work/sheet1-5.png`, decoded
Crusader XAML in `work/shc_gui/`, SE 2.14.3 source excerpts in `work/se/`. Scripts are
alongside (`sample.py`, `atlas2.py`, `hud.py`, …). The four decoded Crusader atlas PNGs
(143 MB) were deleted after use; `shcgui.py` regenerates them if `atlas2.py` or `sheet.py`
needs to be re-run.
