# Porting SH1:DE maps and scenarios

The content importer retains original maps as local source files. A playable
conversion needs a Crusader-format file that preserves the map's geometry,
initial state and applicable mission rules.

## Convert a whole map

`sh1de_convert_map.py` converts one map of any size and version: invasion,
siege, economic or free build. It needs Windows x64, Python with NumPy and
the installed Crusader folder. Both games and the source map are only read.

```text
python tools/sh1de_convert_map.py --game-root "C:/path/to/Crusader" --source old.map --work-dir new-folder
python tools/sh1de_play_check.py --game-root "C:/path/to/Crusader" --map new-folder/converted.map --work-dir new-folder/check
```

The first command writes `converted.map` and `report.json`. Crusader's own
editor commands place every building, tree, herd and unit, so the engine
builds its own records. The converter then reads the saved map back and
compares it with the source. The report counts what matched, what was
replaced and what was held back.

The second command plays the result without a window. It places the keep and
the granary where the map waits for them, because the calendar stands still
until then, and gives no other orders. It reports the calendar, the events and
the outcome, saves, and plays on from the save in a fresh process. A castle
that needs its player will fall in this check.

### What changes on purpose

| Stronghold 1 | In Crusader |
| --- | --- |
| Keep 5 | Keep 3, the same building |
| Keeps 3 and 4 | Keep 2, with doors and campfire at the same cells. Keep 4 stood on 9 by 9 cells, keep 2 stands on 7 by 7 |
| Wooden barracks | Mercenary post. A map that allows only the wooden barracks gets the stone barracks |
| Siege maps | Invasions in which the player defends the castle. The besieging troops arrive as an army |
| Economic maps | Invasions without an attacker, with the same goals |
| Plain ground, texture 0 | Grass. Crusader would show sand, where its farms cannot stand |
| Ground under farms | Grass on the farm's whole square, as Crusader demands |
| Map edge too high for an army | A ramp along the original walking route. Crusader turns a steep edge into rock and the army would never arrive |
| Units on a cliff edge | The nearest clear cell on the same level, for the same reason |

### What is not carried over

- Wooden gates (building 47) have no Crusader building. The wall stays open there.
- Peasants, workers and townspeople saved with the map, and their cows,
  dogs and chickens. Crusader sends its own people to the buildings.
- Bears. Crusader has none.
- Plants of type 15.
- A small tower or dog cage that touches another one, and a farm that shares a
  cell with another farm. Crusader refuses the second.
- A second, separate group of goods yards or granaries of one owner. Crusader
  only lets them grow from the first.
- An owner without a goods yard still gets the one that Crusader builds with
  every keep. It can take the place of another building.
- Ruined towers drawn by the author (buildings 87 to 89, on five maps).
- Stronghold 1's own messages. Their text and speech are not in Crusader, so
  the message events stay silent. Other events keep working.
- Armies on maps without any signpost. Crusader then has no place for them to
  arrive. This concerns The Gauntlet, Drei Gleichen and Island Warfare.
- Scripted camera moves, story films and the briefing texts of the campaign.

`report.json` lists every one of these cases by type and number.

### Results for the 173 installed maps

Each map was converted, read back, and played for up to 16,000 ticks (20
months) in both games with the same first steps and no further orders.

| Check | Result |
| --- | --- |
| Converted, loaded and started | 173 of 173 |
| Buildings in place | 11,966 of 12,166. 120 maps are complete |
| Height, water, ground and wall cells | 98.4 to 100 percent, by layer |
| Trees and plants | 90 percent. In a sample, five of six missing ones stood on a steep step, which Crusader turns into bare rock |
| Scenario sections after Crusader's own save | Unchanged on all maps |
| Maps on which scripted events fired | 67 |
| Saved and continued in a fresh process | 144 of 144 that were still running |
| Keep or granary placed first where the map waits for it | 102 of 102 |

The 67 sieges cannot be compared, because the player changes sides. Of the
other 106 maps, 99 ended the same way in both games: 94 were still open and 5
were lost, within 1,400 ticks of each other. The seven others:

- mission9, mission16, Mission61, Mission64, Mission71 and Pasture fell only in
  Stronghold 1. On the two that were followed closely (mission9, Mission61) the
  same troops started and the same attackers came in the same months, but
  Crusader's units fight differently.
- Rumania fell only in Crusader. Its seven wooden gates are open there.

On mission10, mission12, mission52, mission53 and Revenge the calendar stands
still in both games. Four are assaults in which the player has no keep. On
mission10 it stops in April 1150.

No map was played to a victory that needs a player. Four sieges were won by
their own garrison. Nobody has judged the maps by eye in the running game.


### Formats that differ

The measured rules live next to the code that uses them, in
`sh1de_scenario_transport.py` and `sh1de_convert_map.py`. These cost the most time:

- Target cell = source cell + 200 on both axes, at every map size.
- Invasion records have 33 troop slots in place of 17. Siege engines are
  ordered catapult, trebuchet, siege tower, battering ram, shield, tunneler.
- The two oldest maps (mission0 and mission1) keep the on/off numbers of their
  event conditions in front of the limits. Left alone, the event fires on the
  first day. The conversion equals Stronghold 1's own upgrade byte for byte.
- A gate's direction is the building field at 0x102. Layer 1021 is only a
  connectivity number that both engines compute again.
- Moat and wall ownership are separate layers. The moat tool always digs 3 by 3.
- Mines, pitch rigs and quarries need their ore flags under them, and farms
  need grass on their whole square, before the editor accepts them.
- A goods yard must share a side with an earlier yard of its owner, so yards
  are placed in growing order.
- Stronghold 1 levels the ground under a building. Crusader refuses the same
  building on the slope, so everything is placed on flat ground and raised
  afterwards, with the height written into its record.

- Soldiers belong to groups, and a group holds their orders: section 1016 in
  Stronghold 1 (520 bytes, orders at 458 and 460, stance at 496), section 2016
  in Crusader (1672 bytes, 1510, 1512 and 1548). Crusader's editor orders every
  new enemy soldier to march on the player's keep. Without the original orders
  a standing garrison leaves its castle and the mission is lost.
- Compare a map with the original only after the same first steps in both
  games. Each of them freezes the map until the keep and granary stand.

The sections below record the earlier controls, one layer at a time. The
narrower `sh1de_convert_invasion.py` still exists for its verified profiles.

## Earlier work

Existing map tools provide independent references for the terrain layers.
The SHC DE Map Editor recommends a native save after castle or height
edits and documents gaps in derived terrain artwork. MapToPlay exports
terrain and resources from authored terrain data and leaves mission setup
to the in-game editor. Sourcehold documents earlier map layout families.
[SHC DE Map Editor](https://github.com/rustamNSU/shcde-map-editor#scope-and-project-files) · [MapToPlay export](https://maptoplay.com/docs/stronghold-crusader-de/export-and-map-editor) · [Sourcehold map format](https://github.com/sourcehold/sourcehold-maps#map-file-format)

## Container evidence

The six-block outer framing is shared by the local files inspected. The inner
section families and record layouts differ.

| Local examples | File magic | Directory bytes | Version |
| --- | --- | --- | --- |
| SH1:DE custom, campaign and authored editor samples | `FFFFFFFF` | 2036 | 152, 154, 155, 158, 201, 202 |
| Crusader:DE standalone examples | `FFFFFFFE` | 3036 or 4036 | 220, 224, 227, 236 |

All 173 installed source headers pass this directory family. Locally authored
version 202 maps also pass. The newer versions add section IDs whose record
layouts still need individual verification.

The version column records observed samples. It does not define the set of
formats either game can load. Firefly documents old map imports within each
game's own lineage. [Stronghold map compatibility](https://support.fireflyops.com/hc/articles/12/can-i-play-my-old-stronghold-or-stronghold-hd-maps-in-stronghold-definitive-edition) · [Crusader map compatibility](https://support.fireflyops.com/hc/articles/61/can-i-play-my-old-stronghold-crusader-or-hd-maps-in-stronghold-crusader-definitive-edition)

## Installed map coverage

The local header census recognized 173 installed maps. It found 2 version
152 maps, 45 version 154 maps, 16 version 155 maps, 37 version 158 maps and
73 version 201 maps. The playable conversion controls use version 202 maps
saved by the Stronghold editor.

An independent managed route census matched 81 installed maps to nine stock
campaign and siege sequences. Mission85 is the fifth added-economic mission
and carries an invasion header. The campaign launcher accepts ordered
manifests of converted invasions.

## Check source files

Run the read-only preflight from source against an explicit local maps folder.

```text
python tools/sh1de_map_inventory.py --maps-folder "/path/to/SH1DE/maps"
```

Pass `--map BASENAME` to select a file. The report records directory families
and known or unsupported layouts. Section structure alone cannot identify
scripted mission roles or campaign order.

Pass `--verify-section ID` with an explicit `--map` to verify a selected
payload. Compressed sections must decode to the declared length and match the
stored CRC-32. Raw sections have size and SHA-256 evidence. The command reports
verification results without exporting the bytes. The lossless DCL decoder is
an attributed Python adaptation of Mark Adler's blast and was checked against
the upstream C decoder. One local map per recognized version passed its full
section check, covering 238 compressed and 297 raw sections across six maps.
[zlib blast](https://github.com/madler/zlib/tree/v1.3.1/contrib/blast)

## Transfer height layers

This source tool transfers the height and default-height layers from a version
202 Stronghold map into a version 236 Crusader template. Use matching active
sizes and choose a fresh output file.

```text
python tools/sh1de_height_transfer.py --source source.map --template crusader-template.map --output heights.map
```

The default active size is 400. Pass `--active-size 160`, `200` or `300` for a
matching smaller source and template. The tool verifies both size fields in
the template and all four input layer CRCs. The active area maps at the same
coordinate offset. The remaining cells in Crusader's 320,800-cell storage
and the template's other sections retain their bytes.

Three asymmetric native brush markers verified the coordinate mapping and the
height values. Crusader loaded and reopened all three converted maps. Its
native save restored 1,596 zero perimeter heights to the corresponding
defaults in each control. All other height bytes and the complete default
layer survived that save and reopen.

Native reopen of the 160- and 200-tile outputs retained the transferred
height marker and the full default layer. Crusader set the current height
to 8 in 636 and 796 perimeter cells respectively. At some of those cells,
the preserved default height was 9 or 10.

For a version 201 source, use `--source-profile sh1de-201-height` with
`--active-size 300` or `--active-size 400` and a matching Crusader
template. The tool reads both original height layers directly. The
production tests used mission85 at 300 tiles and 4 Rivers and mission15
at 400 tiles. All three outputs matched the height layers derived from
Stronghold's own version 202 saves. Every other template section was
preserved. The profile stages height only.

### Stage numeric terrain from a version 201 invasion

Use the explicit `sh1de-201-numeric300` profile on a 300-tile Stronghold
invasion and a fresh, empty version 236 Crusader invasion template of
the same size. The profile transfers height, default height and supported
numeric surface values. It checks the source height and surface combinations
and holds river-effect cells at the template values.

1. Run `tools/sh1de_legacy_numeric.py initial` with `--source`, `--template`,
   `--source-profile sh1de-201-numeric300` and a new `--output`.
2. On Windows x64 run `tools/shcde_native_replay.py --legacy-numeric-close
   --active-size 300` three times. Each run uses the same pinned game and
   source, the preceding output as its pinned staged map, and a fresh working
   directory. Let each process exit before the next. Keep the last two
   outputs and their native receipts.
3. Run `tools/sh1de_legacy_numeric.py maximum` with the same source, template
   and profile, the original `--initial-stage`, the two settled outputs as
   `--before` and `--fresh`, and a new `--output`. This stage changes only
   the source-derived maximum-height surface values.
4. Run two more isolated native closes in sequence. Pass their outputs as
   `--before` and `--fresh` to `verify-maximum` with the original initial
   stage, source, template and profile. Keep the native receipts to establish
   separate process lifetimes. The verifier reads the maps without writing.

The normal CLI reproduced all seven terrain grids and protected map
containers from two independently authored Crusader editor references on
mission85. The bounded eight-step run took 15.8 seconds and peaked at
223 MiB of job commit. This profile stages terrain data. Physical features,
placements, missions and rendered appearance require separate conversion
and verification. The playable invasion converter still requires version 202.

### Stage legacy river terrain

Run the opt-in River phase on the verified legacy numeric output before
Ford, keep, troop or scenario composition. Use the original version 201
invasion and the active 300-tile Crusader numeric map. The planner accepts
source River centers with current height 0, default height 8 and visual
value 0 or 32. It leaves Ford and effect visuals for separate work.

1. Invoke `tools/shcde_native_replay.py --legacy-river-stock --active-size
   300` with the source SHA-256 and the verified numeric map and its SHA-256
   as both `--staged` and `--legacy-river-base`. Supply a fresh working
   directory and let the worker exit.
2. Invoke `--legacy-river-fresh` in a separate process with the original
   numeric base and the first worker's `converted.map` as the staged input.
   Pass the first worker's `river-result.json` with
   `--legacy-river-stock-receipt`. Produce an independent reference in one
   more `--legacy-river-stock` process starting from the same numeric base.
3. Run `tools/sh1de_legacy_river.py` in read-only mode with
   `--source-profile sh1de-201-river300`, both input SHA-256 pins and the
   stock, fresh and reference receipts. Keep the runner's process-retirement
   evidence. The checker rereads the actual maps and compares their seven
   complete terrain grids and protected map sections.

The normal production commands reproduced all 5,612 River cells in the
mission85 control, including the banks and path values generated by
Crusader. All three outputs matched a separately qualified editor result
in the checked fields. The five-step verification took 47.6 seconds and
peaked at 236 MiB of job commit. The playable version 202 converter keeps
its existing River profile.

### Stage legacy Ford terrain

Start from the verified legacy River result before adding the keep, other
terrain features or scenario content. Give `tools/sh1de_legacy_ford.py
preflight --inputs ford-inputs.json` a `legacy-ford-inputs/1` JSON object.
Its `source` and `numeric_base` members pin the source and the numeric map.
Its `river_receipts` member pins the `stock`, `fresh` and `reference`
River receipts. Each pin contains an absolute `path`, byte count `bytes`
and `sha256`.

Run the admitted phases in order. For each phase, run `stage` with a fresh
output, then `close` in two separately bounded Windows processes. The first
close takes the stage receipt. The fresh close also takes the first worker
receipt. Use `verify` with all three receipts, and pass each completed set as
`--completed STAGE FIRST FRESH` for the next phase. The verifier compares the
complete fields and map state. Keep the runner's process-retirement evidence.

Mission85 qualified 500 ordinary cells, two lower cells and one cell that
needed both original height values preserved. Native editor readback matched
the complete seven terrain grids and protected state at each phase. The
eight-step check took 89.4 seconds and peaked at 235 MiB of job commit.
The 17 held cells still need separate controls. Unit crossing and the
rendered surface remain to be verified.

### Replay the legacy player-one keep

Use `tools/sh1de_legacy_keep.py preflight --inputs keep-inputs.json` on
the verified legacy Ford base before adding marsh, troops or scenario
settings. The `legacy-keep-inputs/1` object pins the Ford input manifest in
`ford_inputs` and the completed receipts in `ford_groups`. The current
profile covers the measured nine-record player-one keep and its terrain
support area.

Run each `close` in a separate bounded Windows process with a fresh output
and the pinned game root. Use one `control` without placement, independent
`place` and `reference-place` workers, and one fresh reopen for each placed
result. Pass the parent receipt to the fresh process. Run the read-only
`verify` command with the five phase receipts and retain the owner's
process-retirement evidence.

The production command matched the independently authored mission85 keep
on the verified Ford base. The editor preserved nine building records,
117 referenced tiles and 25 platform tiles. Verification compared the full
terrain and marker layers across corresponding native phases. The
seven-step test took 109.5 seconds and peaked at 257 MiB of job commit.
The separate marsh-and-keep evidence below uses its own controlled recipe.

### Replay legacy marsh terrain

Use `tools/sh1de_legacy_marsh.py stage --inputs marsh-inputs.json` on the
verified legacy Ford base, before any keep, troops or scenario settings.
Staging writes only the physical terrain layer. Then run six `close`
workers, each in its own process with a fresh output: the `noop`, `stock`
and `typed` arms in the `first` phase, and the same arms again in the
`fresh` phase from their first result. Finish with `verify`, passing all
six receipts.

The `stock` arm paints each cell with the editor's own marsh control. The
`typed` arm settles the staged cells. On mission85 both arms agreed on all
9,654 marsh cells, and a fresh reopen of the typed map kept its terrain
and auxiliary layers. The eight steps took 409 seconds. `verify` hands off
the first typed map.

Section 1053 is a 4-byte native value that this check treats as a clock
counter. It stayed 0 in every first-phase map and became 158 in every
fresh one, including the arm that changed nothing. What it represents
has not been identified. A fresh map may change it only if all three arms
hold the same value; any other protected change stops the command. The
report records it in `fresh_clock_counter_changed`.

3,147 source cells stay held where terrain or markers conflict. Placing
the keep after this stage, troops, rendering and gameplay are not
verified by this command.

### Stage the legacy starting date, inventory and active events

Use the explicit `sh1de-201-active-scenario300` profile after the terrain and
placement workers have closed. The original must be a version 201, 300-tile
invasion. The finished world base must be a version 236, 300-tile Crusader
invasion with an empty event table. Choose a new map inside your workspace.

```text
python tools/sh1de_legacy_scenario.py --source original.map --base world.map --source-profile sh1de-201-active-scenario300 --output staged.map
```

The start date and all 25 starting goods match the source. Starting-goods
slots outside the verified transfer set must already match in the base.
Active rows keep their original order and all 188 source bytes. Crusader
adds 40 zero bytes per row. If the source contains nonzero inactive rows, the
command stops by default. `--inactive-source-policy active-only-source-tail-held`
produces a partial stage and reports the omitted slots and a source-tail hash.
The original file retains those rows.

The mission85 native replay started with 61 verified troop placements and
all 14 active events. It accepted a granary in October 1352 and reached the
first November 1353 plague after reopening the gameplay save in a fresh
process. The protected keep and terrain readbacks matched, and the victory
objective remained pending. The four-step check took 15.0 seconds and peaked
at 226 MiB of job commit. This evidence covers that opening and checkpoint.
Other event actions and a complete original campaign require separate
qualification.

## Transfer the verified gold objectives

The source tool transfers an invasion map's January 1066 one-shot win or
loss events when each has one gold condition. Supply a version 202 SH1 map
and a version 236 Crusader invasion template with an empty event table.
The source and template must start in January 1066 and January 1181,
respectively. The objective dates become January 1181. The output must be
a new file.

```text
python tools/sh1de_gold_objectives.py --source source.map --template crusader-template.map --output objectives.map
```

The tool rewrites sections 1062 and 1063. It converts each 188-byte source event
to a 228-byte target event and preserves event order. The template supplies
terrain, placements, and all other scenario state. An unsupported event or
nonempty template event table stops the transfer before publication.

Pass `--include-starting-gold` to copy the ordinary starting gold from the
source. The independent editor controls changed only the Int32 quantity at
byte 60 in raw section 1058 when authoring 500 gold. The option preserves the
other 24 starting-goods slots from the template.

## Native scenario checks

The native editors authored separate 123-gold victory and defeat fixtures,
each with 500 starting gold and a player-one keep. Crusader loaded both
outputs from the objective tool using the standalone invasion route. The
simulation emitted victory for the first and defeat for the second.

Crusader can also read these version 202 files and preserve their original
calendar, starting gold and authored objectives. It drops the keep's building
records while retaining parts of its tile footprint. The control that
replayed the keep on a clean Crusader invasion preserved the January 1066
date and produced both expected outcomes. A gameplay save made at tick 21
resumed at tick 22 in a fresh process with the keep intact. The resumed
scenario reached victory.

These scripted checks ran the installed native engine with original controls
and isolated saves. They verified simulation outcomes through its scenario
records. Front-end presentation and packaged campaign startup require their
own checks.

## Stage terrain and placements

`tools/sh1de_stage_invasion.py` prepares one intermediate version 236
invasion from the audited version 202 source and an empty native Crusader
invasion of the same active size. It stages both height layers, supported visual
terrain types, starting inventory, the source date and verified objectives in
one atomic file write. Its receipt includes the keep placement plan for native
editor replay. Staging refuses source units or unverified unit tables.

The full-invasion converter copies gold, wood planks, hops, bread, cheese,
meat, fruit, ale, maces and leather armor within the verified editor bounds.
Every other starting inventory slot must already match the Crusader template.
Two native editors preserved all 25 starting inventory slots on save and
reopen. A full 300-tile conversion preserved the same values through its own
native replay and fresh reopen, and the converted invasion reached victory.
This validates authored starting inventory. Live stock delivery still needs
separate verification.

```text
python tools/sh1de_stage_invasion.py --source source.map --template empty-invasion.map --output prepared.map
```

The visual terrain controls cover the base surface, dirt, grass and coarse
stone decoration. The stone control qualifies the visual type field.
The combined test used an original SH1 invasion with dirt and grass away
from the keep. Crusader's native editor reconstructed all nine records in
the keep's bundle. The terrain layer, default height and scenario fields
survived a fresh editor reopen. The native save normalized 1,596 perimeter
height cells and preserved all other heights. The reopened map then reached
victory at the original 1066 date.

The placement controls cover one woodcutter and one isolated stonewall on
the qualified flat surface. The woodcutter's nine occupied cells and building
record survived reopening. The stonewall's native material, height and flags
survived reopening. Both resulting scenarios reached victory. Terrain logic,
derived graphics, resources and other placements require additional mappings.
A matched sea-cell control showed that a height-only transfer left native sea
logic, display and path fields incomplete. The converter now reconstructs
one isolated sea cell on the audited surface alongside the player-one keep.
The native editor rebuilds the sea fields and verifies seven layers before
and after reopening. The placement check covers a clear 17-by-17 area.
Beaches and known impassable terrain still require their own mappings.

The converter also accepts a horizontal row of three sea cells and the
verified five-cell L orientation with a sole player-one keep. It compares
all seven layers in the affected area with the original Stronghold map after
each Crusader editor save. Both production outputs reopened and won their
authored objectives in native play. A 3-by-3 square differed in four display
words and was refused before native replay or output publication. The two
positive controls and the refusal completed in 18.7 seconds with 233 MiB
peak job commit.

The converter reconstructs one river cell, a horizontal row of three, or
the three-cell bend at `(x,y)`, `(x+1,y)` and `(x+1,y+1)`. The qualified
surface is flat and has a sole player-one keep. The Crusader editor retains
the land flag on eight neighboring cells for the single cell and on twelve
for each three-cell shape. The replay allows exactly those differences
and checks the other six fields against the original. All three converted
maps survived reopening and reached their authored victory objectives in
native play. The bend matched all seven complete terrain arrays in the
independently authored Crusader control after a fresh reopen. Conversion,
play and verification took 12.4 seconds with 229 MiB peak job commit.

The 400-tile profile also reconstructs one isolated flat rocky tile with
a sole player-one keep. Crusader's rocky brush reproduces all seven
terrain fields at the tile and its eight neighbors. The production
control preserved separate coarse-stone decoration, all nine keep records
and the 117 keep tile references through a fresh reopen. The scenario
reached victory in native play. Conversion, play and verification took
8.4 seconds with 261 MiB peak job commit.

The explicit 300-tile invasion profile supports a dry map with base and dirt
surfaces and a sole player-one keep. Height markers mapped at the same +200
coordinate offset. Both editions still store the larger packed extents
of 80,400 and 320,800 cells. The production conversion preserved the full
staged visual layer, all nine keep records, 25 source-observed platform cells
and the original gold objective through a fresh editor reopen. The native
save set exactly 1,196 zero current-height perimeter cells to 8 and
preserved all default heights. The reopened map reached victory. Conversion,
native play and verification took 6.6 seconds with 231 MiB peak job commit.

One installed active-400 version 201 map was saved and reopened in the
Stronghold editor as version 202. Current height, default height, visual
terrain and physical logic matched the source. The native save rebuilt
13,257 cliff, 18,272 display and 408 path cells. All seven selected
layers were stable through the second save. This establishes a same-edition
normalization control. Its map role, terrain values, and river coverage
still require separate Crusader conversion work.

A second same-edition control used an installed version 201 standalone
invasion with five events. Saving and reopening it as version 202 preserved
the selected geometry, starting state and complete ordered event table.
A full decoded audit found changes in two preamble blocks and in other
sections, including bytes in the building tables. Both legacy controls
retained their indexed building types, owners and positions. The production
converter still requires version 202 while those differences and the
Crusader mappings are investigated.

Crusader's native editor raised an error while loading the shipped
version 201 mission85 and produced no map. Stronghold's own editor saved
it as version 202 and a fresh process reopened the result. The checked
terrain layers, keep and tile references, date, starting goods and all
14 events survived. Opaque data changed, including 1,515 bytes in section
1014 between the two native saves. Crusader's separate load of the
normalized copy hit the same native read error before writing a map.
The original map stayed intact.

A separate height-only export of mission85 opened in Crusader and
survived a fresh editor reopen. The first save applied the same 1,196
current-height perimeter changes from 0 to 8 seen on the authored
300-tile control. Every other current-height byte and the complete
default-height layer stayed exact. Both layers stayed stable on reopen.

The private terrain projection preserved or translated numeric visual
values on 45,265 of 45,300 active tiles. A paired brush test established
the Crusader representation for the 224 maximum-height tiles. Crusader
added the land flag at the 132 mapped cells that carried it in Stronghold.
The next fresh editor load preserved all seven complete terrain grids
and the template's placement, event and stock data. The 35 river-effect
visuals retain the template's values in this projection.

On that exact terrain projection, stock Crusader editor painting and the
typed River stage produced the same seven complete terrain grids. Both
recreated the 5,612 original River cells, set the native land flag on 1,176
adjacent cells and rebuilt 7,228 path values. The matched no-op preserved
the starting grids. The full comparison took 64.8 seconds and peaked at
219 MiB of job commit. River and Ford movement still need gameplay controls.

A separate editor comparison reproduced 9,654 marsh cells on the river
and ford base while preserving the keep's support area. It held 194 cells
from the earlier 9,848-cell marsh mask where terrain or native markers
overlap the keep. Ordinary keep placement and a fresh editor reopen
preserved its nine building records, 117 tile references and 25 platform
cells. The thirteen-step run took 243.8 seconds and peaked at 246 MiB of job
commit.

The combined fixture then accepted all 30 qualified troop placements and
the original date, 25 starting-goods settings and 14 events. Crusader took
an ordinary granary placement in October 1352 and resumed the gameplay save
in a fresh process through the November 1353 plague. Both saves retained all
9,654 marsh words, 5,612 River words and 503 verified Ford words. The
original victory objective stayed pending. Later runs expanded the opening
first to 38 verified placements with eight southwestern Archers, then
to 52 with eleven additional Spearmen and three Pikemen. Both runs
accepted the granary, resumed through the first plague, and preserved
the same terrain cells.
The 61-unit opening also passed the ordinary granary placement and fresh
reload through the first plague. A separate 62-unit fixture added one
Archer on his original Ford cell. Its opening save retained all 62
placements, and both gameplay saves preserved all 504 verified Ford
cells. The new cell's display value stayed at the native Crusader value
of 0. Stronghold stores 2 at that cell.

An earlier fixture without marsh combined the River layer, 503 of its
520 Ford cells, the nine-record player-one keep, and eight Spearmen at
their original projected positions. Crusader loaded it at the authored
October 1352 date, accepted the ordinary granary placement, and advanced
to November both before and after a fresh gameplay save reload. The save
preserved all 25 authored starting inventory settings, the keep and
granary, and the eight unit records.

When the fixture included the 14 original events, Crusader completed the
victory objective in December 1352 with eight units placed. The original
mission stayed unresolved through that interval. A rebuild with 30 verified
unit placements also stayed unresolved and reached the authored hazards.
Both games dispatched the November 1353, October 1354 and October 1356
plagues after ordinary save reloads. They saved both Wheat Die events as
complete in December 1355 and April 1356. The original event parameters
and prior completions survived, with victory still pending. Physical
hazard effects, the remaining Ford cells, other placements and a complete
original mission victory remain to be verified.

## Convert and verify a native invasion

Run the source converter with Windows x64 Python using a clean Crusader
invasion saved by its editor. The default profile is 400 tiles. Append
`--active-size 300` to the staging or conversion command when both maps
use the qualified 300-tile profile. Select an existing scratch
folder and a fresh output path outside the installations and source library.

```text
python tools/sh1de_convert_invasion.py --source source.map --template empty-invasion.map --output converted.map --game-root "C:/path/to/Crusader" --scratch-dir scratch
```

The replay runs in a child process against the qualified local Crusader DLL.
The converter publishes a separate map after the native editor reconstructs
the placements, saves, reopens and verifies the result. The JSON receipt
binds the source, template, DLL and output. Run conversions inside a bounded
job that includes the child process. The worker times out after 60 seconds.

The 400-tile converter also reconstructs one initial player-one Archer on
an audited dry January 1066 invasion with a sole player-one keep and an
ordinary gold objective. It verifies the source unit and its clear 17-by-17
site, then uses the stock Crusader editor to place the Archer. A separate
editor process reopens the map and verifies the unit before publication.
Standalone staging still refuses units. Multiple units, other troop types,
and orders outside the verified standing state require further controls.
The resulting scenario retained the Archer after a gameplay save and fresh
reload and reached victory from both sessions. Conversion and verification
took 18.2 seconds with 231 MiB peak job commit.

The Windows acceptance run converted five authored SH1:DE maps covering
painted terrain and height, an isolated sea cell, a woodcutter, an isolated
stonewall and a defeat control. The Crusader simulation reached the expected
outcome for every map. A separate process resumed the save from tick 21 at
tick 22 with the keep intact and reached victory. The full twelve-step
check took 26.2 seconds and peaked at 230 MiB of job commit with two CPU
cores.

The dry 400-tile keep-only profile also accepts the qualified clock timeline.
It starts with 500 gold and zero other starting goods. It preserves the
January 1066 win at 1,000 gold, the automatic January clock-start action,
and the February defeat at 123 gold in their original order. The editor
saves and reopens the complete event table before publication. Production
conversion, native play and fresh save reload took 7.9 seconds with
227 MiB peak job commit.

The same dry keep-only profile accepts the exact six-row hazard control with
all 25 starting inventories zero in both maps. It preserves the January 1066
start, the verified February, March, April, May and July hazard rows, and
the August automatic defeat. It retains each 188-byte source row and uses
the native 40-byte zero extension. The production conversion preserved the
May and July event states after a fresh January gameplay save reload and
reached the August defeat. Conversion and verification took 15.0 seconds
with 230 MiB peak job commit. Physical wheat and cattle effects still need
separate verification.

The native converter requires the supported Windows DLL cohort. The
portable inventory and staging commands also run on Linux. Other water
shapes, resource placement, additional scenario actions and older source
formats need individual mappings and runtime controls.

## Campaign progression controls

A local script used an explicit two-mission manifest with the SHA-256 of
each converted invasion. Victory unlocked the second mission. A fresh
process restored the progress file, launched the second mission through the
native invasion loader and recorded campaign completion after victory.
A separate native defeat control retried the same original mission twice
and left the second mission locked. Stale and duplicate results did not
advance progress.

Crusader held the calendar in January until the player placed a granary.
Native playback of the production conversion then recorded the authored
February 1066 defeat at simulation tick 801. A separate process loaded a
pre-event save at tick 514 and recorded the same defeat at tick 913. The
matched, directly authored Crusader control reached defeat at both of the
same ticks. Its save and the converted control's save contained the keep
and granary.

The windowless full game also played the timed prototype through the
normal briefing and granary placement. It reached the February defeat
at tick 801 in the same session and left campaign progress unchanged.
[Crusader manual](https://steamcdn-a.akamaihd.net/steam/apps/40970/manuals/Stronghold_Crusader_HD_Manual_-_English.pdf#page=11)

## Author and launch a campaign

Put converted invasions below the campaign manifest's directory. List each
mission in play order. Mission paths are relative to the manifest.
The manifest launches standalone invasions with their authored events.
Crusader's built-in Custom Trail Maker creates skirmish missions.
[Crusader: DE manual, section 15](https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/3024040/manuals/660220d63224ed63cb17885b34e9477fd926b6e3/Stronghold_Crusader_Definitive_Edition_Manual_-_English_v1.02.pdf#page=46)

```text
python tools/sh1de_create_campaign.py --output Campaign/campaign.json --campaign-id local-invasions --mission first Maps/first.map --mission second Maps/second.map
```

The command writes a new manifest with exact map SHA-256 values and reports
the SHA-256 of the JSON it wrote. Progress is bound to those manifest bytes
and a profile ID. Keep the manifest byte-for-byte through an active campaign.

Enable `Campaigns.EnableImportedCampaigns` and supply both game launch
options to continue an imported campaign at startup.

```text
--landscape-play-campaign "C:/path/to/Campaign/campaign.json" --landscape-play-profile player-one
```

The request waits for the stock front end and opens the selected invasion
through the normal briefing. It expires after two minutes. Unity consumers
can call `ImportedCampaigns.TryContinue` from the ready front end.
`Campaigns.ProfilesDirectory` selects a locally owned progress directory
outside both the campaign directory and game installation. A victory
unlocks the next mission after its profile update succeeds.

A compatible APIShared mission lifecycle and managed result observer are
required. The private game rig combines Script Extender 2.15.2 with the
APIShared 0.87.0 build of PR 203. The adapter consumes the stock result
setter for the exact admitted gameplay session. Other mods must preserve
that result path. Between-mission continuation uses campaign progress.
Stock Restart from a campaign map uses its verified read lease and a fresh
attempt for the replacement gameplay session.

To resume within a mission, save and load through Crusader's usual save and
load controls. Save resume uses APIShared's managed save events and versioned
save records. Keep the manifest at its original path along with the converted
maps and the campaign profile directory, including its `resume-*.json` files.
The save carries a reference
to the local binding and the campaign progress at the time of the save. A
fresh runtime opens the same verified map and admits the restored mission
only while it is still next in that profile. An older save remains playable
after its mission is completed. Playing it again leaves progress unchanged.
To retry from the beginning, continue the same profile from the campaign
launcher. Crusader's Restart from a loaded save depends on its map catalog.

## Full-game campaign acceptance

### Converted Stronghold 1 maps

The test campaign held four unmodified conversions in this order: the
community siege Forest Hill, the same map again under a second ID, mission0
and mission7. Every step ran in the full game without a window, each in its
own process, on one profile. The outcomes came from the maps' own events, and
nothing was forced.

| Step | Result |
| --- | --- |
| Start the campaign | The first mission opened at its briefing and was won by its own garrison. The profile then held it |
| Continue | The second mission opened next, was won, and was added to the profile |
| Continue | mission0 opened next and was lost. The profile did not change |
| Retry | A new process opened mission0 again and lost again. The profile did not change |
| Save at tick 4000, quit, load in a new process | The first siege went on from the save, was won and credited once |
| Load the same save after that victory | Playable and won again. The profile stayed the same, byte for byte |

mission7 was never reached, because mission0 cannot be won without orders.
All 22 original military missions were accepted as one campaign in their
original order, but a victory in a mission that needs its player, and a whole
campaign from the first mission to the last, have not been played.

The game's own Restart opened a new session of mission0 and the campaign
adopted it. In this test that session ended early: after a defeat Crusader
waits three seconds and then closes whichever mission is running. The test had
restarted within that time. Continue from the campaign launcher after a
defeat.

### Earlier synthetic campaigns

A bounded, windowless Crusader run opened the first converted invasion at
the stock briefing and persisted its victory. Another process read that
profile, selected the second converted invasion and recorded campaign
completion. Two launches of a separate losing mission both returned the
native defeat result and left the second mission locked.

In another full-game run, the stock Restart confirmation opened a second
briefing for the same converted mission. The replacement session linked
to the first and used a different attempt ID. Both sessions returned
native defeat and the campaign profile stayed empty. The game exited
normally and the test rig verified its restored files.

A separate run used a manifest created by the author command. The test
passed its manifest and profile options through the production startup
parser and scheduler, observed the exact invasion session, used the
normal briefing Continue action and read back the saved victory. These
checks exercise the Windows runtime and its command path from a ready
front end. Interactive startup and Proton remain separate checks.

Three fresh windowless Crusader processes verified mid-mission resume. The
first wrote a normal save at a paused January 1066 tick with no victory or
progress file. The second loaded those exact save bytes, started a fresh
campaign attempt, reached the authored February victory and credited the
first mission. The third replayed the same save through another native
victory while the profile stayed byte-for-byte identical. A fourth process
made a normal resave of that older session, verified that the new save dropped
the obsolete progress reference, and reached the same victory with the profile
and original save intact.

## Distribution

Distribute code, format mappings and original test fixtures. Build converted
copies locally from the player's source maps. Keep the original map and emit
separate checked outputs and reports.
