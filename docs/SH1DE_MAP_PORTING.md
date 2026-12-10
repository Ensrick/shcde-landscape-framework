# Porting SH1:DE maps and scenarios

The content importer retains original maps as local source files. A playable
conversion needs a Crusader-format file that preserves the map's geometry,
initial state and applicable mission rules.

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
202 Stronghold map into a version 236 Crusader template. Both maps must have
an active size of 400. Choose a fresh output file.

```text
python tools/sh1de_height_transfer.py --source source.map --template crusader-template.map --output heights.map
```

The tool verifies the four input layer CRCs. The two 80,400-cell source layers
map into the center of Crusader's 320,800-cell storage. All 240,400 outer cells
and the template's other sections are preserved in the generated file.

Three asymmetric native brush markers verified the coordinate mapping and the
height values. Crusader loaded and reopened all three converted maps. Its
native save restored 1,596 zero perimeter heights to the corresponding
defaults in each control. All other height bytes and the complete default
layer survived that save and reopen.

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
invasion from the audited version 202 source and an empty native 400-tile
Crusader invasion. It stages both height layers, the supported visual terrain
types, ordinary starting gold, the source date and the verified objectives in
one atomic file write. Its receipt includes the keep placement plan for native
editor replay.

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
Combined staging refuses the witnessed sea, river and impassable flag in the
source physical terrain layer. These known features need native reconstruction.
The visual-only operation remains available independently.

A matched sea-cell control shows why this gate matters. After the height-only
transfer and native reopen, the sea logic, display and path fields still
differed from the native editor's sea stroke. An explicit sea stroke matched
the source and target controls across the seven checked layers. The result
covers one isolated sea cell, which remains outside the combined converter.

One installed active-400 version 201 map was saved and reopened in the
Stronghold editor as version 202. Current height, default height, visual
terrain and physical logic matched the source. The native save rebuilt
13,257 cliff, 18,272 display and 408 path cells. All seven selected
layers were stable through the second save. This establishes a same-edition
normalization control. Its map role, terrain values, and river coverage
still require separate Crusader conversion work.

## Convert and verify a native invasion

Run the source converter with Windows x64 Python using a clean, active
400-tile Crusader invasion saved by its editor. Select an existing scratch
folder and a fresh output path outside the installations and source library.

```text
python tools/sh1de_convert_invasion.py --source source.map --template empty-invasion.map --output converted.map --game-root "C:/path/to/Crusader" --scratch-dir scratch
```

The replay runs in a child process against the qualified local Crusader DLL.
The converter publishes a separate map after the native editor reconstructs
the placements, saves, reopens and verifies the result. The JSON receipt
binds the source, template, DLL and output. Run conversions inside a bounded
job that includes the child process. The worker times out after 60 seconds.

The Windows acceptance run converted four authored SH1:DE maps, including
painted height and terrain, a woodcutter, an isolated stonewall and a defeat
control. The Crusader simulation reached the expected outcome for every
map. A separate process resumed the save from tick 21 at tick 22 with the
keep intact and reached victory. The full ten-step check took 22.7 seconds
and peaked at 228 MiB of job commit with two CPU cores.

The native converter requires the supported Windows DLL cohort. The
portable inventory and staging commands also run on Linux. Physical water,
resource placement, additional scenario actions and older source formats
need individual mappings and runtime controls.

## Campaign progression controls

A local script used an explicit two-mission manifest with the SHA-256 of
each converted invasion. Victory unlocked the second mission. A fresh
process restored the progress file, launched the second mission through the
native invasion loader and recorded campaign completion after victory.
A separate native defeat control retried the same original mission twice
and left the second mission locked. Stale and duplicate results did not
advance progress.

These controls cover ordered progression, persisted unlocks and native
outcomes. A February objective remained pending even after an authored clock
start event survived conversion and a fresh editor reopen. That control's
simulation advanced 2,560 ticks while its calendar stayed in January.

## Author and launch a campaign

Put converted invasions below the campaign manifest's directory. List each
mission in play order. Mission paths are relative to the manifest.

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
Stock restart and mid-mission save adoption still need separate bindings.

## Full-game campaign acceptance

A bounded, windowless Crusader run opened the first converted invasion at
the stock briefing and persisted its victory. Another process read that
profile, selected the second converted invasion and recorded campaign
completion. Two launches of a separate losing mission both returned the
native defeat result and left the second mission locked.

A separate run used a manifest created by the author command. The test
passed its manifest and profile options through the production startup
parser and scheduler, observed the exact invasion session, used the
normal briefing Continue action and read back the saved victory. These
checks exercise the Windows runtime and its command path from a ready
front end. Interactive startup and Proton remain separate checks.

## Verify each conversion layer

1. Extend terrain support to more map sizes, physical terrain properties,
   resources and placements. Compare authored source and target controls at
   the same coordinates before and after a Crusader editor save and reopen.
2. Extend scenario support to other starting goods, availability, ownership,
   invasions and timed events. Check event state on both sides of a one-shot
   action. Report unsupported records with their native IDs.
3. Verify two converted missions with explicit campaign order and progression.
   Check launch, failure, retry, completion, unlock and resume. Crusader's
   native Trail Maker covers skirmish trails. Scripted campaign progression
   needs a verified runtime path. [Firefly's Trail Maker](https://fireflyworlds.com/2026/02/03/create-your-own-lord-the-winter-update-now-live/)

Distribute code, format mappings and original test fixtures. Build converted
copies locally from the player's source maps. Keep the original map and emit
separate checked outputs and reports.
