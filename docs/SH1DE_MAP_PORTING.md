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

The second command steps the native simulation directly, without starting
Unity or its audio mixer. On Windows it runs one worker at a time below
normal priority with no console or interactive input. By default it places
the opening keep and granary where required and gives no other orders. It
reports the calendar, events and outcome. If the scenario is still running,
it saves and plays on in a new process. Each process has a two-minute limit.
Failure to start the second process or read its result fails the check.

### Play the first military mission

Convert the installed `mission1.map` into a new folder named `first`, then run

```text
python tools/sh1de_play_check.py --game-root "C:/path/to/Crusader" --map first/converted.map --work-dir first/verify --verify-mission1 --ticks 16000
```

This check validates the starting goods and victory rule before using fixed
sites for a keep, a granary, two hunters and three woodcutters. It sends
ordinary player construction orders. It saves while both goals are unmet,
continues to the result and repeats from that save in a new process.
`mission1_verified` requires the same inventory of wood and meat and the same
calendar month at the checkpoint, followed by a native victory with at least
40 wood and 20 meat on **both** paths. Final quantities and tick counts can
differ. The JSON uses zero-based months. The default budget is 8,000 ticks
after the checkpoint on each path. The example allows 16,000 because
production timing can vary. With both grazing areas restored to 17 and
8 animals, one conversion had only 38 wood at tick 8,000. With the longer
budget it won at ticks 8,463 and 8,449 respectively, with 48 wood on each
path. Both workers stop at the first terminal event. The check is specific
to this mission.

In a fresh conversion both sessions started at the March 1066 checkpoint
with 11 wood and 18 meat. Both won in September, with 41 wood and 23 meat
uninterrupted and 44 wood and 23 meat after reload. The same map without
production orders remained unfinished at 8,000 ticks. The verifier refused
mission2 before placing buildings.

### Enclose the keep in mission2

The second military mission requires 35 meat and an enclosed keep.
The nine active event records kept their original 188-byte prefixes.
The player starts with 25 meat and no wood or stone. A separate native
playthrough used a woodcutter, six hunting huts and a trading post.
Selling 40 surplus meat raised 160 gold. Buying ten stone cost 140.
The converter did not add stone or change the victory conditions.

Crusader's low wall uses stone. A comparison on disposable maps found
that the same 32-tile drag cost eight stone for a low wall and sixteen
for a high wall. With no stone the low wall tool would not start.

The gameplay checkpoint in March 1071 had 54 meat, ten stone and 129
wall cells. Two shorter low-wall drags on row 407 added 29 cells from
x = 386 through 414. The game awarded victory with 53 meat and three
stone both directly and in a new process loading the checkpoint. A
third process advanced 1,700 ticks without adding any wall. It reached
May with 51 meat and ten stone and no victory. This exercise used the
native simulation directly. It does not establish campaign progression
or that the Unity menus expose every command used in the simulation.

The original wooden gate is still absent. The new wall enclosed the
keep inside the original gate site. The four archers present in the
editor became three on gameplay start. The source had 35 grazing animals
and nine predators. This conversion retained 38 and seven respectively
after editor reload. The player can win despite those differences.

### Predator objective in mission3

The map bound to the two-win campaign test retained 17 of 18 predators
after editor reload. Preserve that map with its manifest and profile.
The population changes during play. In a native gameplay save the market,
armoury, barracks and five recruited archers were present. All survived
loading in a fresh process, with 20 predators at that point. Checking
only whether Crusader accepted a recruitment command missed an absent
barracks in an earlier trial. Check the saved buildings as well as the
troops. Placement and recruitment alone do not prove the objective works.

Two newer conversions retained all five predator packs with 4, 3, 4, 3
and 4 animals. One also matched both grazing areas with 20 and 6 animals.
The other retained 19 and 6. The editor can produce different group sizes
from the same source. Inspect the conversion report for each new file.

On the exact conversion, a paired native editor test kept all predators
in one copy and removed them in another. Both copies had the same 26
grazers, terrain, buildings and scenario records after reload. With
predators present, the game continued for 2,300 ticks after the granary
was placed. Without predators it awarded victory after the keep, before
the granary. Loading each opening save in a new process reproduced both
outcomes. This isolates the objective.

Two fresh native processes then won the unedited campaign conversion
from the same gameplay checkpoint with five recruited archers. The
simulation reported victory in month index 2 of 1073. Both final saves
had zero predators and the same five archer identities at full health.
The earlier test script had targeted a dead predator still present in
the unit table. Checking current health as well as the live record,
identity and coordinates before each order avoided that error. These
wins used ordinary game commands. They did not advance a campaign
profile in Unity.

On the campaign's original conversion, building only a keep and granary
produced a native defeat 42,928 ticks after settlement. An independent
fresh start reproduced the same tick and date. A new process loading the
36,000-tick save restored the roster, supplies and 73,068 lord health.
It reached defeat 6,749 ticks later, one game month earlier than the
uninterrupted run. The lord had zero health in all three terminal saves.
These runs used the native simulation directly. They did not exercise
the campaign profile or the game's Restart command.

A second native checkpoint used the same keep and granary orders,
then advanced 21,080 ticks after settlement. A fresh process loaded it
with the same date, 45 wood, five meat, 31 predators and 149,868 lord
health. The simulation reached defeat 22,149 ticks later. The final save
had zero lord health. The full game's checkpoint at tick 21,500 also had
45 wood and five meat, but its 29 predators and 149,934 lord health
differed. Check the resumed attempt against its own save.

### Scheduled invasions in mission4

Two native simulations used the same converted mission4 file. With only
a keep and granary, the player survived until the third invasion. With a
defended keep, all five invasions arrived on their authored dates. The
simulation recorded 78 distinct live spearmen under player 2's control,
each with full health on arrival. The numbers in the last column follow
the order of the entry points in the converted map.

| Date | Expected and observed | Distribution at arrival |
| --- | ---: | --- |
| March 1081 | 8 | 8 at the first site |
| September 1082 | 10 | 5 each at the first two sites |
| October 1083 | 15 | 7, 7 and 1 |
| November 1084 | 20 | 6, 6, 6 and 2 |
| June 1085 | 25 | 8, 8, 8 and 1 |

In the first simulation the second invasion was still on the map at
the October 1082 save.
Two fresh processes restored all ten attackers with the same identities,
health and controller. Both reached December 1083 with eleven surviving
attackers from the third wave. Both reported defeat, zero lord health and
the first scenario event marked as fired. This verifies the loss path.

In the second simulation, hunters and orchards supplied food for the
market. Selling food paid for stone, bows and recruitment alongside
the starting gold. Ten archers moved from the barracks to the keep.
Three new processes reloaded successive saves with the same defenders,
health, resources and event flags. July 1085 began with 16 attackers
still alive. The final event remained pending until none were left.
Crusader then marked event 11 (action 26) as fired and reported victory
in July. The lord and all ten archers survived. See the separate
[full-game check](#full-game-victory-in-mission4) for campaign credit.

These tests used a fixed campaign manifest to keep save bindings valid.
Its mission4 map has 11 deer where the source has nine. A separate
conversion with the newer herd handling preserved all nine on reload.
It has a different hash and was not substituted into this campaign.

### Native simulation of mission5

The fifth military map already has its keep. Placing the granary
started production. Four archers were present initially, and twenty
more were recruited in two groups. Two other recruitment commands
returned without taking payment or adding anyone. The test counted
only actual debits and checked the living roster after each group
moved to the keep.

| Arrival | Archers | Spearmen | Engineers |
| --- | ---: | ---: | ---: |
| January 1102 | 5 | 5 | 0 |
| January 1104 | 20 | 5 | 0 |
| January 1106 | 35 | 10 | 10 |

The last wave also specifies three catapults. A separate replay from
the October 1104 save checked the live unit table after every simulation
step from 57,417 through victory at 62,774. Only two distinct catapults
appeared, at steps 59,067 and 59,201. Both left the live roster at 61,228.
The earlier monthly samples matched this replay. A third live catapult
remains unexplained. Two enemies remained at the start of July 1106.
After they left the roster the game fired the final victory event in
July. The player retained the lord and 23 archers.

Four fresh processes continued this run from successive checkpoints.
The clock, supplies, building sites, event flags, troop identities and
health matched on each reload. A separate comparison illustrates why
the first simulation tick matters. A save with 64 meat showed 63 after
the first tick in a new process. Playing that same tick without a reload
also left 63. Both paths agreed on the full observed state.

The [full-game check](#full-game-victory-in-mission5) separately
verified campaign credit.

### Reloading a repeating event in mission6

Two native runs placed the keep and granary. One issued no further
orders. The other added a market, armoury, hovel, barracks, three hunting
huts and three woodcutters, and moved five paid archers to the keep.
Both recorded action 25 in September 1104. They saved in August 1105,
again just before September 1106 and again after the September event.
Each save loaded in a new process with matching date, inventory,
building sites, troop identities, health and event table.

Crusader moved the repeating Mad Cows event (action 19) from index 3
to index 6, decremented its repeat count from two to one and changed its
date. All other event records retained their contents and order. The new
date was July 1108 in the first run and August 1108 in the second.
Checking only the original row would have read an unrelated message.
These tests covered scheduling. Neither settlement had cattle.

A separate comparison starting from the same August 1105 save found
a timing difference. August 1106 began at step 19,350. Without a
further reload, September began at step 20,150.

| Step saved in August | First step of September after reload | Delay in steps |
| ---: | ---: | ---: |
| 19,850 | 20,250 | 100 |
| 19,950 | 20,150 | 0 |
| 20,090 | 20,290 | 140 |

The middle case matched the uninterrupted inventory, positions, health,
event table and date at the rollover and 240 steps later. In the last
case even the lord's one-cell move on the first tick matched the
uninterrupted run, but the later rollover and next event date differed.
Do not assume tick-identical replay from a matching initial state. These
checks did not isolate the cause or verify the mission's final outcome.

### Check the opening handover in mission52

Convert `mission52.map` again if the conversion predates marker support.
With the new conversion in `handover`, run

```text
python tools/sh1de_play_check.py --game-root "C:/path/to/Crusader" --map handover/converted.map --work-dir handover/verify --verify-mission52
```

The check selects the 22 starting troops, orders one move toward the
castle and saves partway there. It reads the keep and marker back from
the saves, including the one loaded in a fresh process. The player must
receive the castle from owner 7, the first marker must change from
disappearing to hidden and the calendar must advance from January to
February 1146. The uninterrupted settlement receives 100 wood. On reload
the player places a granary at (386, 395), leaving 95 wood. This verifies
the opening handover only. It does not claim a mission victory.

In a separate negative control, clearing only the marker table left
the calendar in January with zero wood and the keep still owned by
player 7 at tick 6,000. A troop had reached the exact target cell.

### What changes on purpose

| Stronghold 1 | In Crusader |
| --- | --- |
| Keep 5 | Keep 3, the same building |
| Keeps 3 and 4 | Keep 2, with doors and campfire at the same cells. Keep 4 stood on 9 by 9 cells, keep 2 stands on 7 by 7 |
| Wooden barracks | Mercenary post. A map that allows only the wooden barracks gets the stone barracks |
| Siege maps | Invasions. The default player defends against a wave. With `--siege-side attack`, the player starts outside the opposing castle |
| Economic maps | Invasions without an attacker, with the same goals |
| Plain ground, texture 0 | Grass. Crusader would show sand, where its farms cannot stand |
| Ground under farms | Grass on the farm's whole square, as Crusader demands |
| Map edge too high for an army | A ramp along the original walking route. Crusader turns a steep edge into rock and the army would never arrive |
| Units on a cliff edge | The nearest clear cell on the same level, for the same reason |
| Blocked tower corners and wall tops | Prefer a free cell on that tower. A full tower may use an adjacent friendly wall. Wooden walls, crenellations and tower overflow allow up to one step of height difference. Fixed tower equipment keeps its site. See `battlement_moves` for requested changes |

### What is not carried over

- Wooden gates (building 47) have no Crusader building. The wall stays open there.
- Peasants, workers and townspeople saved with the map, and their cows,
  dogs and chickens. Crusader sends its own people to the buildings.
- Bears. Crusader has none.
- Incomplete or conflicting crew assignments and most mobile crews. A
  placed engine may still be immobile. See [Assigned engineers](#assigned-engineers).
- Orchard plants (type 15) have no separate placement tool. Crusader
  generates most of them with the farm. The report counts the missing ones
  after the native save.
- A small tower or dog cage that touches another one, and a farm that shares a
  cell with another farm. Crusader refuses the second.
- A second, separate group of goods yards or granaries of one owner. Crusader
  only lets them grow from the first.
- An owner without a goods yard still gets the one that Crusader builds with
  every keep. It can take the place of another building.
- Ruined towers drawn by the author (buildings 87 to 89, on five maps).
- Stronghold 1's own messages. Their text and speech are not in Crusader, so
  the message events stay silent. Other event actions need individual checks.
- Armies on maps without any signpost. Crusader then has no place for them to
  arrive. This concerns The Gauntlet, Drei Gleichen and Island Warfare.
- Scripted camera moves, story films and the briefing texts of the campaign.

`report.json` records placement differences, substitutions and transported
scenario information. It cannot establish the outcome of a scenario.

### Results for the 173 installed maps

Each map was converted, read back, and played for up to 16,000 ticks (20
months) in both games with the same first steps and no further orders.

| Check | Result |
| --- | --- |
| Converted, loaded and started | 173 of 173 |
| Building type and location | 11,966 of 12,166. All expected sites matched on 120 maps. This count excludes owner, orientation and variant checks |
| Height, water, ground and wall cells | 98.4 to 100 percent, by layer |
| Trees and plants | 105,956 of 117,961 cells match both location and kind. Crusader generated 64 additional orchard plants |
| Scenario sections in the original batch | All sections transferred at the time survived the native save. That batch omitted map markers in section 1096 |
| Maps on which scripted events fired | 67 |
| Saved and continued in a fresh process | 144 of 144 that were still running |
| Keep or granary placed first where the map waits for it | 102 of 102 |

The original batch converted all 67 sieges as defences, so its outcomes
do not establish attack-side behaviour. Of the
other 106 maps, 99 ended the same way in both games: 94 were still open and 5
were lost, within 1,400 ticks of each other. The seven others:

- mission9, mission16, Mission61, Mission64, Mission71 and Pasture fell only in
  Stronghold 1. On the two that were followed closely (mission9, Mission61) the
  same troops started and the same attackers came in the same months.
  The cause of the differing outcomes has not been isolated.
- Rumania fell only in Crusader. Its seven wooden gates are open there.

The `plants` report compares plant kinds by cell, independently of each
file's internal record numbering. Of the 12,005 unmatched source cells,
7,011 had rocky ground, 4,883 lacked a plant marker, 76 held a large rock,
23 had an invalid source record and 12 lacked a placement tool. These are
observations of the saved cells. They do not establish why a click failed.
Of the 460 source orchard plants, 448 matched at the original location.

On maps without actors, orders or mission markers, the converter can
plant isolated trees on flat ground before it raises the terrain.
It skips sieges, active buildings and narrow ledges. A native editor
comparison against the earlier conversions recovered 25 trees in The
Forest (955 of 981), three in Fernhaven (586 of 624) and three in Who's
afraid of the big bad wolf (168 of 180). The gains survived an editor
reload without splitting the walkable area. An earlier Fernhaven trial
recovered two more trees but isolated two walkable cells. The converter
now excludes those sites. The totals above describe the earlier batch.

The editor needs dry ground to place vegetation. Leaving that ground
under a riverside plant can create a walkable crossing. The converter
can restore the blocked river after placement on single-player free
build maps without mission markers, with only neutral animals of types
44 and 46 or no units, and with building types limited to 39, 52 and 62.
It checks the source plant record and coordinates. The destination must
have either a matching type 10 plant or an empty site where the source
had a type 1, 2 or 3 tree. It skips fords, occupied sites and mixed ground.

The `river_under_plants` report counts eligible sites, restored tiles and
formerly walkable tiles closed. A failed comparison leaves the previous
conversion in place and records the reason under `held`. The converter
compares two paused editor saves, then reloads the result. Only routes
to or from restored sites may disappear. No surviving region may split
or merge. The editor may also mark a neighboring bank as land. The
reload check compares placements, scenario data and each animal's
health, leader and group reference against the input to that save.

Fernhaven recovered 40 river tiles (36 walkable), reaching 2,604 of
2,604. Waterfall Valley recovered 154 (137 walkable), reaching 3,590 of
3,590. Neither gained extra river tiles. Both kept their prior plant
matches (586 of 624 and 672 of 765 respectively). The missing trees
remain missing. The editor's removal tool deleted the plant at (232,189)
in Fernhaven without reopening the river. These checks cover saved map
data and movement, leaving the appearance of the riverbank for visual review.

The editor creates entire herds of varying sizes. For an authored herd
centre that became rock, the converter searches up to six cells along
reciprocal source paths for open land with a usable native exit.
`herd_moves` lists changed sites and `blocked_herds` lists rocky sites
without a verified alternative. Coordinates use the source map. In
mission2 a blocked click at (180,168) moved to (178,171).

For single-player maps without an assault force, the converter can
also try one omitted predator pack if at least three animals are
missing and at least two source animals were together outside the
planned packs. It keeps the attempt only if the native save reduces
the absolute population error. The final `units` counts are authoritative.
In an offline review of 1,003 planned clicks across 86 older conversions,
28 were on rock. There were candidate sites for 23 of those. Five lacked
a reciprocal source exit. This was a planning comparison on saved maps.
The full batch has not been reconverted with this change.

For single-player invasions populated only by neutral grazers and
predators, the converter also compares counts by source herd. It skips
this pass for maps with markers, relocated herds or blocked sites.
The group records, leader, membership bits and actor references must
agree, with default group orders. One large grazing herd can require
two native groups at separate sites within its original area.

The converter tries up to four placement orders, recalibrating each at
most once. It can remove surplus animals only by erasing complete,
unshared tiles on bare ground away from leaders. An unedited copy
advances the same tick to check the occupants and detect unrelated
changes. A replacement must improve at least one area without worsening
any area or either population total. It must survive editor reload with
the same groups, tile occupancy, terrain, buildings and scenario.
When every area has enough animals but some are still overpopulated,
one additional 15-tick wait can separate followers on a shared tile.
Only followers may move during that wait. The corrected save must pass
the same checks. If Crusader refuses an optional candidate, the converter
can still use a better verified result from another attempt. If no
candidate passes, the first conversion stays in place. A damaged native
reply or unexpected map size stops conversion.

In the JSON report, `herd_groups.sites` lists source leaders and
coordinates in leader order. Compare `expected`, `before`, `trials` and
`accepted` in that order of sites. `rejected` records failed checks.
`held` gives the reason when the pass cannot interpret the original
groups or the baseline.

For single-player free builds with neutral rabbits and optional grazers,
the converter checks the same limited building and marker layout as the
river repair. It validates the source leader and member positions before
placing each group. Large groups can use additional clear cells that
belonged to that group in Stronghold 1. Repeated clicks on one cell in
Waterfall Valley created new controllers at all three sites. None of the
original groups grew from those clicks. After 15 editor ticks a group
could still occupy one tile. After 45 ticks every tested group had
dispersed without moving its leader.

For these free builds, `herd_groups.native_groups` lists the actual
Crusader controllers by location, kind, opening count and source leader.
More than one controller can refer to the same source leader. Compare
the opening counts by source area and by species. An exact count does
not establish identical behaviour as the groups grow during play.

Fresh native editor tests matched all 14 source areas across these
three maps. A further editor save preserved every animal identity,
group membership, position and occupied tile in each converted file.

| Free build | Grazers before → after | Rabbits before → after | Source areas → native groups |
| --- | ---: | ---: | ---: |
| Waterfall Valley | 53 → 51 | 105 → 78 | 8 → 10 |
| The Island Castle | 21 → 25 | 73 → 42 | 3 → 6 |
| User Created Map - Peninsular Building | 19 → 23 | 35 → 28 | 3 → 5 |

Each “before” count is the actual first placement in that conversion.
A second Waterfall Valley conversion began at 56 grazers and 105
rabbits. It also matched 51 and 78 after reload. Both conversions
retained 3,590 river tiles. These examples do not guarantee exact
population counts on subsequent conversions.

### Troop control

Use the controlling player, including for group orders. Unit colour can
differ from control. In a blank Crusader editor map, all four players'
siege towers saved with colour zero but kept their individual controllers
after reload. The same test covered the other 15 assault troop types.
The controller is one byte at offset 146 within each Stronghold 1 record
after its four-byte table header, or at `1168 * unit_id + 150` in
Crusader section 3015. Both games reserve slot zero.

In 173 installed source maps, 426 of 19,390 outdoor military records
had a different colour and controller (413 knights, eight lords and
five towers). Earlier conversions can assign units to the wrong side.
Reconvert affected maps before creating a new campaign. Keep any active
profile with the original map and manifest bytes.

Across 61 numbered missions, 15 had at least one discrepancy between
colour and control. Seven older conversions assigned knights incorrectly
or lost them (21, 41, 54, 55, 62, 85 and 86). All seven recovered the
expected outdoor rosters on reconversion and editor reload, allowing for
one extra player-four lord generated by the keep on mission62. The other
eight had colour differences on lords or siege towers. Their previous
controllers already matched.

All 15 passed the outdoor roster, health, scenario, marker
and placement regression checks. These checks compare counts against
the source and reject additional placement losses relative to the
previous build. They do not require perfect terrain or indoor crews.

Mission18 has the only mixed controller among 149 centre-mounted
placements examined in the 173 source maps. One player-four type 41
unit occupies a player-one type 77 tower at (218,233). On a blank map
the editor accepted four matching placements and rejected four mixed
ones. For this combination in single-player invasions, the converter
lets the editor allocate the unit on a temporary copy with matching
controllers. It restores the original tower owner before reloading
and checking the platform, units, groups, buildings, terrain, scenario
and markers. The report lists accepted sites in `mixed_towers`.
If these checks fail, the earlier conversion stays in place.

At (418,433), both controllers and the unit's 10,000 health survived
two editor reloads, gameplay and a fresh process loading the save.
Both type 41 units lack their original two-person assignments. None
of the 36 indoor engineers on this map were restored. Roster recovery
does not establish that the units operate as they did in the source.

The `military` report counts the outdoor troops and lords expected and
saved per controller and kind. It includes the new attacking army and
any restored crew.
It lists injured and zero-health actors separately because a record
in the saved table can still represent a casualty. Check these counts
alongside the attempted changes listed in `battlement_moves`.

### Assigned engineers

The converter restores an isolated player-one ram with four linked
engineers when there are exactly four indoor engineers, none outdoors,
and no side reversal. It checks source membership in both directions
and asks Crusader to create the engineers at their original locations.
It uses only the new local and global IDs, confirms a single new group
and checks the saved links, occupancy, orders and original roster.
The `assigned_engineers` report lists the indoor count and the number
restored. A nonzero difference needs a separate review.

For single-player sieges, the converter also restores fully linked
two-person crews on tower engines of kinds 41 and 61. It follows the
castle to player 2 on an assault. Both engineers must belong to the
original controlled engine. Occupied placement cells or cells close to
an outdoor engineer group can use another free seat on the same tower.
The `tower_crews` field gives attempted sites in SH1 coordinates and
the matching sites accepted on reload. An unplaced pair has no accepted
sites. An unexpected merge with an existing group rejects the entire
tower pass and retains the previous map. Before replacing the map,
the converter also rechecks tower ownership and seat locations, each
actor's group references, the scenario sections and the mission marker
table. Always check `assigned_engineers`
for assignments outside the supported cases.

In six trail maps, the production pass restored 30 of 32 indoor
engineers. Fenis and Château de Coucy were rebuilt from their originals.
Warkworth, Château Gaillard, Heidelberg and Monteriggioni used the same
pass on the earlier conversions. All 15 pairs retained their engine
links in the editor and in gameplay, including 1,100 more ticks after
loading a checkpoint in a new process. The remaining Monteriggioni
record has two assigned against three expected. Neither group membership
nor autonomous behaviour for that incomplete record has been verified.

The two full rebuilds generated different lord positions from the
earlier conversions. In Crusader coordinates the Fenis lord moved
from (364,463) to (372,463) between builds and the Coucy lord from
(373,382) to (370,379). Neither matches its translated source position.
The other outdoor military placements matched between builds. The
crew pass checks that existing actors retain their positions within a
build. Preserving the lord's authored starting position remains open.

In mission53, the original conversion left the ram at (352,435)
through three movement orders. The corrected conversion kept all four
links across a native editor reload. A single order moved it through
(355,433) at the save point to (371,433) at the end, both directly
and in a fresh process resuming that save. The native keep added a lord
for player 3. The source had none.

The subsequent mission53 test reached the castle and saved before
transfer. Both uninterrupted play and a fresh worker loading that
checkpoint transferred the keep at (383,357) from player 3 to player 1,
changed the marker at (386,363) from state 3 to 1 and granted 100 wood.
The clock advanced from February to April 1156. The resumed run also
placed a granary at (377,363) for five wood. Both post-transfer saves
retained the new owner and marker. A further reload advanced through
June with the granary and 95 wood intact. The direct run kept the troop
selection active, so the granary prompt alone cannot establish transfer.
Final victory remains unverified.

### Moat brush coverage

The editor digs a three-by-three square. The planner now removes a
redundant stroke only when every cell it affects has at least one
other covering stroke. On the 23 installed maps with moats this reduced
51,090 planned strokes to 10,280 with the same set of 66,444 cells.
On Bodiam, the native test finished in 56 seconds after the previous
attempt timed out at 115 seconds. The saved moat matched the older
conversion at every tile, including 14 extra edge cells beyond the
14,139 in the source. The other 22 comparisons covered the plans only.

### Building comparisons

`building_fidelity` reports each field independently at the same type and
location, so an orientation match alone does not imply an owner match.
Across the same 173 map pairs, all 294 supported gate directions matched.
Of 12,166 owner codes, 11,390 matched, 200 sites were missing and 576
saved as zero (553 ruins and 23 ponds). In an independent native editor
control, player 1 placed all 13 ruin and eight pond variants. All saved
with owner zero and retained that value after reload. The report keeps
those owner differences visible.

Crusader stores a different variant number for each pond. The comparison
recognizes only the eight values verified by the editor control. All 23
ponds matched, bringing the total to 1,035 of 1,037 variants. Both missing
sites are in `The Gauntlet.map` at source coordinates (323, 223) for
type 101 and (237, 314) for type 100. In a flat native control the
editor accepted both in isolation for player 4. With their original
neighbours placed first it rejected both. Changing the two owners to
player 5 in the control allowed placement. The converter leaves the
intended owner unchanged. Ownership in play and visual equivalence
require separate verification.

On mission10, mission12, mission52, mission53 and Revenge the calendar pauses
in both games without orders. Mission10 stops in May 1150. Its restart
condition, like those on mission12 and Revenge, requires eliminating the
enemy. Mission52 and mission53 depend on reaching a marker. Matching a
stationary calendar alone cannot prove those triggers work.

An audit found 80 placed scenario markers on 25 maps, with 60 active
proximity conditions on 13 maps. Earlier conversions lost those markers.
Reconvert affected maps from their originals. The converter now transfers
the ten slots in section 1096, including gaps and visibility, shifts the
coordinates and recomputes the cell index in the target diamond. It preserves
the rest of Crusader's section during the rewrite and verifies the marker
prefix again after native saving. The engine can update the remaining data.
For a controlled comparison, the 25 existing conversions were restaged
with just this marker correction. All 80 placed markers survived Crusader
editor reopen and save. Event counts and tables, starting dates and goods
also matched the staged maps. Mission52 and mission53 were additionally
converted from their source maps. Mission53's disappearing marker at
(386, 363) survived both conversion and gameplay saves. The subsequent
[mission53 test](#assigned-engineers) also verified the handover.

Four sieges were won by their own garrison in this no-orders batch. The
separate mission1 test above exercises player production. Visual review in
the running game remains open.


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

Before publishing a new manifest, the tool reads each distinct map
again and compares its SHA-256 digest and file metadata. This catches
a sync that changes the content while preserving file size and time.
Keep the folder stable during authoring. A later edit can still break
the link between a map and its saved campaign. The launcher checks the
digest again when opening the map.

For a numbered campaign, put the converted maps under their original
basenames in one folder. Pass its path relative to the new manifest.

```text
python tools/sh1de_create_campaign.py --output Campaign/combat.json --campaign-id local-combat --stock-route combat --maps-dir Maps
```

| Route | Mission numbers in play order |
| --- | --- |
| `combat` | 1–21 |
| `economic` | 33–37 |
| `extra-1` | 41–47 |
| `extra-2` | 51–57 |
| `extra-3` | 61–67 |
| `extra-4` | 71–77 |
| `extra-economic` | 81–87 |

These seven sequences match the original campaign selectors. The tool
requires one single-player invasion per slot. It resolves names without
regard to case, preserves the spelling on disk and rejects missing or
ambiguous names. Use either `--stock-route` or repeated `--mission` pairs.
The stock checks verified the names, order, headers and digests of all 61
local conversions. They cannot establish the origin of a renamed file or
reproduce a mission's special opening.

### Convert the two siege trails

Choose the side **during conversion**. The original game chooses it in
the campaign selector. Both conversions use the same Crusader invasion
header. Keep the original filenames in the folder used by the manifest.

| Route | Attack slots | Defend slots |
| --- | --- | --- |
| `historical-trail` | 2 Warkworth, 3 Pembroke, 6 Hastings, 7 Chateau Gaillard, 9 Marksburg | 1 Dunnottar, 4 Warwick, 5 Bodiam, 8 Chateau de Coucy, 10 Heuneburg |
| `noble-trail` | 2 heidelberg_nobletrail, 4 Biskupin, 5 Malbork, 7 Koblenz Stolzanfels, 9 Fenis | 1 Castillo de Coca, 3 Fougeres, 6 monteriggioni_nobletrail, 8 Diósgyőr, 10 Niedzica |

For example, convert Marksburg with the following command.

```text
python tools/sh1de_convert_map.py --game-root "C:/path/to/Crusader" --source "C:/path/to/SH1/Maps/Marksburg.map" --siege-side attack --work-dir marksburg-test
```

Copy the resulting `converted.map` to `Campaign/Maps/Marksburg.map`.
Repeat for the other entries, using `--siege-side defend` on defence
slots. With a complete folder, create the corresponding manifest.

```text
python tools/sh1de_create_campaign.py --output Campaign/historical.json --campaign-id local-historical --stock-route historical-trail --maps-dir Maps
python tools/sh1de_create_campaign.py --output Campaign/noble.json --campaign-id local-noble --stock-route noble-trail --maps-dir Maps
```

The assault conversion requires one castle with its lord, one signpost,
a free second player and a nonempty attacking force. It accepts an empty
timeline or a standard pair of defence objectives. Other scripts require
their own translation. The castle, walls, garrison and orders transfer to
player 2. The signpost stays with player 1. Ownerless military records are
reported separately so they cannot grant extra player troops.

The editor places the requested force on connected, unoccupied cells
around the signpost. Rejected clicks may move to nearby connected cells.
The report lists these moves in source coordinates. The final saved army
must match every planned kind, owner and cell. The attack objectives follow
Crusader's own assault scenarios. Losing everyone ends the assault in
defeat and eliminating the opposing lord wins it.

The trail authoring command checks each map's castle, lord, forces,
rules and event dates before writing a manifest. All waves and objectives
must have clear progress flags on the starting map. This check does not
apply to saves in progress. Both assault rules must start immediately.
Defence begins with the wave and lord-loss
rule, followed by the absence-of-enemies check one month later.
These checks apply only to stock trail slots. They reject pending or dead roster
entries and the ten old defence conversions
in attack slots. A manifest alone cannot establish that the missions
can be completed or that an arbitrary renamed map has the correct origin.

### Native trail checks

The two private manifests matched all 20 original slots, with ten
attacks and ten defences. The editor saves retained all 9,941 expected
outdoor military actors and lords by type and controller, including
4,981 attackers. The checks covered all 67 adjusted defensive positions.
No unit in that count was injured, dead or pending. Earlier builds
allowed the armies to fight during placement. At Malbork, 93 actors
took damage before the game began, including eight at zero health.
Pausing placement and then advancing a single tick activates the whole
batch before the native save.

All 28,321 wall cells matched by owner. Of 1,776 building sites,
1,759 matched. Fourteen wooden gates and three small Biskupin towers
were missing. The game also added 16 goods yards. These gaps can
affect access and the course of a siege.

In a blank Crusader editor, tools 140–143 selected as size three but
placed no wooden gates. The same test placed both orientations of the
two stone gate types and a small tower, which survived editor reload.
In a separate Biskupin layout trial, three displaced towers and five
archers survived reload with the original wall ownership. The towers
were up to three cells from their source sites. The three missing wooden gates
remained absent. The archer on the stairs at (154,202) lost access
to the interior, which was reachable in both the source and the
ordinary conversion. None of 89 nearby arrangements preserved the
tested connections. These trial placements stay out of the converter.

Dunnottar, first on the historical trail, produced a real invasion with
183 enemy military actors visible after 1,030 ticks. The player left
the granary prompt open until tick 25,030, saved, then built a granary.
The native game awarded victory in February 1066 both directly and
after loading that save in a new process. With a granary placed at
the opening, a separate run still had 42 attacking actors at tick
45,542. Its result remained undecided. No campaign credit is inferred
from these direct native tests.

Moving the wave to March in a disposable Dunnottar copy delayed the
arrivals until March. Crusader did not award an early February win in
either event order tested. The earlier authoring tool accepted the
altered schedule. The current stock trail check rejects it.

Each converted assault had one fewer player military actor at the
first gameplay snapshot than in the editor. Stock Crusader mission2c
showed the same one-unit change. The converter does not pad the roster.
For each map the native gameplay test selected 16 troops, sent a
movement order, saved mid-move, then continued for 1,000 ticks. Another
process loaded that save and continued without issuing the order again.
The checks included movement towards the destination, calendar advance,
goods at reload and survival of the opposing keep. At Pembroke the
original group was eliminated before the last observation. A second
route away from the castle passed both checks. These are movement and
save tests. Winning each assault and completing both trails remain open.

### Start or continue the campaign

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

A fresh profile for the rebuilt 21-map military campaign opened
mission1 in the full game. The normal briefing, construction orders
and native victory produced 46 wood and 23 meat. Reopening the saved
profile credited only mission1 and selected mission2.

A second full-game process used an exact copy of that progress and
its save binding. In mission2 it sold meat for early wood, ordered six
hunting huts, bought stone and enclosed the keep with two low-wall
drags. The game recorded victory in August 1070 at tick 24,553.
A separate process read both victories in order and verified the
selected mission3 map against its hash. The test verified the hashes
and order of all 21 entries. These runs completed the first two.

Both runs used a private desktop, batch mode and disabled sound. The
game confirmed a muted listener. The runner found no windows on the
interactive desktop. All 7,236 samples of the two game processes across
four Windows output devices measured zero peak. Sampling does not cover
child processes or exclude sounds between readings.

Two more full-game processes tested mid-mission resume on that same
campaign. The first used a separate copy of the two-win profile and its
binding. It entered mission3, continued past the briefing, placed a keep
and granary, and used Crusader's save command while paused at tick 420.
The second loaded that exact save with the same manifest and profile.
The first published state was tick 426 with the original 45 wood and
45 meat. A new campaign attempt remained active through tick 726.
The save, profile and binding kept their hashes. The next mission was
still mission3. No outcome was credited.

Both processes exited normally with all eight restoration steps verified.
The runner saw no windows on the interactive desktop and measured zero
peak in 2,681 game-process audio samples. This exercise establishes
resume of the unresolved settlement.

### Defeat on a resumed mission and mod compatibility

Another full-game run saved mission3 at tick 21,500 with 45 wood and
five meat. Two fresh processes loaded those exact save bytes. Both
first observed tick 21,506 with the same inventory and a newly admitted
campaign attempt. Only one plugin differed between the two runs.

| Test environment | Observed result |
| --- | --- |
| Lorrdy Subject 1.0.2 enabled | 137 subjugations of the player by neutral player 0. No defeat by the timeout at tick 52,925 |
| Same setup without that plugin DLL | No subjugations. Native defeat at tick 43,400 in September 1076. The resumed attempt retired |

The tested Subject build restores the lord to full health below one
quarter health, even when the damage came from neutral animals. The
other 110 DLLs matched, and the remaining plugins loaded in the same
order. For this campaign, use a test profile without that version of
Subject. The importer does not manage other plugins.

After defeat, the progress file and save binding were byte-identical
to their two-win versions. Reopening the profile still selected
mission3. The original save also kept its hash. The capture and
successful defeat runs recorded no windows on the interactive desktop
and zero peak across 9,819 game-process audio samples.

In another process, Continue on that same profile created a different
attempt and reopened the mission3 briefing. The player placed a keep
at tick 20 and a granary at tick 120. A fresh save at tick 420 had
45 wood and 45 meat. The campaign records inside both saves matched
the same map and two-win binding. The retry awarded no premature
credit. This verifies Continue from the launcher after defeat. The
in-game Restart command has a separate limitation described below.

### Full-game victory in mission3

On a separate copy of the two-win profile, a fresh mission3 attempt
built eight structures, bought stone and bows at the market and
recruited five archers. The test checked the building locations, goods
and hiring fees, then tracked the same five soldiers as they moved.
Checking selection alone was insufficient. An earlier test delivered
two selection inputs per tick and reported all five selected without
moving any of them.

The patrol began with 19 live predators. All five archers survived and
the last count was zero predators. Crusader recorded victory at tick
11,053 in April 1073. The campaign retired the attempt. Reopening the
progress file showed exactly mission1, mission2 and mission3 in order.
The next selection was mission4, and its map passed hash verification.
The run found no desktop windows and recorded zero peak in 2,902
game-process audio samples.

### Full-game victory in mission4

A new process opened the mission4 briefing from a separate copy of
the three-win profile. The test confirmed 12 building locations, the
15-stone cost of the barracks, 17 food sales, five purchases of supplies
and ten paid recruits. The gold balance went from 300 to zero. Individual
wood payments were not recorded. The roster check waited for the new
archer to arrive after the game charged the hiring fee. An earlier check
13 ticks after the first order saw the debit but no archer yet.

All ten recruits moved to the keep. The full game recorded 78 distinct
attackers across the [five scheduled waves](#scheduled-invasions-in-mission4)
and an empty enemy roster after each. The lord and all ten defenders
survived. The full-game observer sampled about every 100 ticks. It matched
the first two arrival distributions exactly. For the last three, some
troops were already away from the entry points at the first observation.
The exact entry counts in the table come from the native simulation.

Crusader recorded victory in July 1085 at tick 63,153 and retired the
attempt. Reopening the profile showed exactly mission1 through mission4
in order. It selected mission5 and verified its map hash. The process
exited normally with no windows detected on the interactive desktop and
zero peak across 12,318 game-process audio samples.

### Full-game victory in mission5

The first test stopped when a barracks order left all 15 stone in the
stockpile and no barracks on the map. The next run started independently
from the same four-win profile. Its first barracks order placed one
building at (420,403) and consumed all 15 stone. No retry was needed.

The game charged for twenty recruits in two groups. The test verified
each debit and new live identity. It recorded 14 archers at the keep
before the first attack, 24 before the second and 23 before the third.
The [three waves](#native-simulation-of-mission5) brought 90 distinct
soldiers. Two catapults appeared later. The last observation at tick
62,788 showed no enemies, 15 archers and the original lord with 130,320
health. The game reported victory in July 1106 at tick 62,803.

The credited attempt retired. Reopening the profile showed exactly
mission1 through mission5 in order and selected the hash-verified
mission6. The runner observed no windows on the interactive desktop.
All 12,479 playback samples for the game process across four output
devices measured zero peak. Full-game play of missions 6 through 21
remains open.

### Custom sequences

In a two-map test, a fresh profile started at the briefing for mission1.
The full game accepted ordinary construction orders for the keep, granary,
two hunters and three woodcutters. It awarded victory at 46 wood and 23
meat. The profile credited mission1 and selected Forest Hill next.
A fresh process opened the Forest Hill briefing on that profile and
recorded a second native victory. The reloaded profile listed both maps
in order with no next mission. The maps had distinct verified hashes.
This exercise covers a custom two-map sequence.

The generic runner marked the second run failed on time. Its 180-second
limit differed from the 340 seconds configured in the private campaign
test before launch. Forest Hill took 210.76 seconds. Rechecking the
original reports with the configured limit passed both missions, including
the map hashes, briefing, outcome and saved order. The original verdict
remains a failure under the generic limit.

An earlier test campaign held four unmodified conversions in this order: the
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

This was a custom regression fixture. Its defeat stopped progression before
mission7. Mission0 has a defeat rule and no normal victory rule. The earlier
22-file manifest included it by mistake. The original military campaign
starts at mission1 and ends at mission21. A complete playthrough of all
21 original missions remains open.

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
