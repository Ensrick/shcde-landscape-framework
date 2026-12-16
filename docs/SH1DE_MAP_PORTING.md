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
checks did not isolate the cause.

An unconverted Crusader control, `crusaders_mission1a.map`, showed the
same three delays. June 1094 lasted 800 ticks without a reload. Saving
500, 600 or 740 ticks into the month and continuing in separate processes
put the next month at 900, 800 or 940 ticks respectively. The dates,
event tables, building sites, wood and meat matched at each run's own
rollover and 240 ticks later. A delayed rollover alone cannot establish
that conversion changed the calendar.

### Compare uninterrupted and reloaded play

Use a new work directory for each run. The following example starts with
a fresh conversion of mission6 and crosses the September 1106 event.

```text
python tools/sh1de_play_check.py --game-root "C:/path/to/Crusader" --map mission6/converted.map --work-dir mission6/check --ticks 19330 --compare-reload 930
```

The checker places the opening keep and granary if required. It needs a
nonterminal checkpoint outside mandatory building placement. Each path
then runs for the same additional 1 to 1,600 ticks or until the first
outcome. The second process loads the original checkpoint without a
warm-up tick. The report compares each calendar transition and samples
the first and last steps for placement mode, all 24 goods, terminal
records, live actors' identities, positions and health, building sites,
marker data, the persisted event table and the condition results in
section 1064. With one step, both endpoints use the same save. These
samples do not cover every intermediate action.

`checkpoint_condition_results` and each endpoint's `condition_results`
list nonzero values as `[event slot, condition index, raw value]`. Both
indices start at zero. Only slots within the saved event count participate.
The checker compares these results independently of the scheduled event
rows. A result can be a counter. Use the event's flags and the game's
terminal command to establish a win or loss.

`reload-comparison.json` lists differences and the schedule changes since
the checkpoint. The comparison identifies events by their remaining
payload after excluding timing, flags and repeat count. Ambiguous pairs
remain unassigned. Drawing notifications alone cannot establish that an
event fired. A mismatch returns exit code 2 and withholds the top-level
`play.json`. Worker files alone do not certify success.

At 19,330 ticks both paths crossed into September at additional tick
600. Both moved the event from slot 3 to 6, rescheduled it to July 1108
and reduced the repeat count to one. Both endpoint samples matched.
At a different checkpoint after 1,200 ticks, the first samples matched
but October 1104 began at additional tick 330 without a reload and 400
after reload. Actor identities, health and positions differed by tick
930. The checker rejected that pair.

### Native simulation of mission6

Two routes on the same frozen campaign conversion led to opposite
outcomes. Each wave arrived in January. The first observed groups
matched the four authored troop counts in both runs.

| Year | Archers | Spearmen | Laddermen | Engineers | Scheduled catapults | Seen on loss / win |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1108 | 7 | 10 | 5 | 3 | 1 | 1 / 0 |
| 1109 | 15 | 15 | 10 | 6 | 2 | 2 / 2 |
| 1110 | 20 | 20 | 20 | 6 | 2 | 1 / 2 |
| 1111 | 25 | 35 | 30 | 6 | 3 | 2 / 2 |

Catapults are counted by distinct identities in sampled frames. An engine
could appear and disappear between samples. On the losing route the
20 archers were gone by the end of the third wave. Crusader reported
defeat in April 1111 at step 65,201 with the lord at zero health and
90 enemies remaining.

On the winning route the settlement expanded food production and added
three fletchers. The player hired 29 more archers in addition to the
starting five paid recruits. The keep had 21, 28, 34 and 34 defenders
before the four attacks. The June 1111 victory at step 66,722 left 23
archers, the original lord at 150,000 health and no enemies. Both routes
were checked against 26 physical saves each, including the arrival of
each wave and the terminal state. Neither simulation awarded campaign
credit. The campaign profile is checked separately.

The newer editor conversion moved two obstructed herd sites by one and
two cells. The frozen campaign map had 19 and zero grazing animals in
the two areas where the original had 25 and 11. The fresh conversion
had 28 and 11. Both groups, their identities, all 25 checked map layers,
132 matching plant sites out of 148, and all three signposts survived an
editor reload. This still leaves three extra grazers and 16 plant sites
without an exact match. The frozen campaign file was left intact.

### Mission7 opening and the two missing wooden gates

In the frozen campaign map, the owner and site matched for 40 of 42
buildings. Both missing buildings were wooden gates. All 16 scenario
sections matched the transported data. The editor save contained all
139 military actors and lords by controller and kind, at full health.
The lord was four tiles east and 13 south of the original placement.
By the 270th gameplay tick he had returned to the keep.

The missing gates affect routes used in play. Without new orders, 76
distinct attackers were sampled inside the western gate footprint and
then east of it, having started to its west. A checkpoint at tick 1,600
restored the calendar, goods, building sites, event table, military
identities and health in a fresh process. The original lord died at
tick 3,500 in June 1115. An independent uninterrupted run reached the
same defeat on the same tick, with matching terminal troop positions,
health, inventory and event data. The save files differed in bytes.

A single order to the 27 reinforcements brought all 27 to the keep.
Samples caught 22 of them inside the other missing gate footprint
between the starting side and the keep. The reloaded defense lost at
tick 3,750. The crossing counts are lower bounds. These observations
do not isolate the effect of either gate on the outcome.

#### Why a mixed movement order stalled

Three western archers could reach the keep in the original saved path
graph. Each occupied a five-cell island in the frozen conversion. A
Crusader wooden tower occupies nine cells where SH1 used four. The
enlarged footprint covered the stairs. In the native simulation all
30 soldiers were selected, yet none reached the keep by tick 1,600
when ordered together. This happened in either selection order. Each
western archer also failed alone. The other 27 arrived when sent alone.

In a fresh conversion with [wooden tower access](#wooden-tower-access)
restored, the three shortest paths to the keep measured 52, 47 and 60
steps from north to south. SH1 had 52, 44 and 56. In the native simulation
all 30 reached within four tiles of (457,351) by tick 1,600 in either
selection order. Separate orders also brought each archer and all 27
reinforcements there. The comparison used slot and global identity
within each run. These stair trials still lacked both wooden gates and
both assigned engineers. They used separate files and gave no campaign credit.

After saving at tick 30 and resuming in a fresh process, nine terrain,
occupancy and path layers were identical. In both that run and an
uninterrupted control, a group order on tick 31 moved all 30 to the
keep by tick 1,600. The event table, military identities and health
matched at that point. The calendar read February 1115 after reload
and March 1115 without it. Movement survived the save. The calendar
discrepancy is still open.

#### Defending through the first scheduled invasion

Three fresh simulations used [two adjacent stone gates](#adjacent-gatehouses)
and the repaired stairs. The nine archers received one order toward
(436,354) and the 21 spearmen another toward (457,351). A wall at
(408,362) was intact at tick 3,000 and breached by tick 4,000. All
three gates were still present. The defenders survived the opening
attack in each run.

Each checkpoint at tick 18,000 reloaded in a new process. The calendar,
stores, actor identities and health, sites, event table, gate states
and sampled terrain matched at tick 18,001. The selection mode reset.
In the run with [original stone gate health](#gate-health), the existing
stone gate had 1,239 HP left. All nine archers, 19 spearmen and the
lord remained. The original enemy catapult still lacked its two assigned
engineers. The two earlier runs used the editor's default 1,000 HP.

In the corrected run, a physical save at tick 25,600 in October 1117
contained 35 new archers, 50 spearmen, 15 laddermen and six engineers.
Three more catapults were present by tick 29,400. The lord died and
the game reported defeat at tick 30,050 in March 1118. The two earlier
runs also ended in defeat. These private simulations verify the first
dated invasion after a reload. They give no campaign credit and did
not reach the subsequent 1119 invasion.

### Mission7 with its original supplies

The historical trial below restored the physical stock and the stored
balance. It predates the [opening gold check](#opening-gold). The current
conversion starts with 400 gold, which changes the recruitment budget.

Restoring the building inventories alone left the player unable to pay
for a barracks. With [stored goods and player balances](#stored-goods-and-player-balances)
restored together, the player started with 66 wood, 24 stone, 43 bread,
11 flour and six bows. Another 48 stone remained at the quarry.
The barracks cost 15 stone. Selling five stone and ten bread raised
75 gold. The player hired three archers before saving and three more
after loading in a new process. Each order used one bow and 12 gold.
Three gold and no bows remained.

A separate defence used the same opening supplies, a 14-tile wall
and eight paid archers. It reloaded at ticks 18,000 and 36,000. The
lord still had full health at the second save. The October 1117 attack
had the same initial troop counts as above. In December 1119, the first
sample of the next invasion at tick 46,900 added 50 archers, 70 spearmen,
40 laddermen and six engineers. The save at tick 47,500 confirmed the
same new units. Two additional catapults were seen together in each
later battle. The original catapult still lacked its assigned engineers.
At tick 54,000 the lord had 74,620 HP and 73 opponents remained.
The first tick after loading moved two soldiers and reduced four
actors' health, including the lord's to 74,560. Repeating the same
orders from tick 36,000 without this last reload produced the same
roster, positions and health at both ticks 54,000 and 54,001. Stores,
balances, sites, events, gates and the sampled wall also matched.
In the resumed run the lord died and Crusader reported defeat at tick
55,300. Withdrawing 12 archers earlier in a separate trial led to
defeat at tick 53,300. Neither run awarded campaign progress.

An independent audit checked 39 physical saves and five fresh-process
resumes for the supply and battle trials. A fresh end-to-end conversion
also retained the seven stocked sites after editor reload. Two extra
bakeries and different sales let the player field 22 archers at the
first invasion and 31 at the second. This run still ended in defeat
at tick 51,050. These are observations of particular orders, not a
balance comparison or a completed campaign mission.

### Native victory in mission7

The revised mission starts with [400 gold](#opening-gold) and a
[50,000 HP lord](#lord-health). A fresh conversion matched 293 wall
owners and 40 of 42 structures by type. Two wooden gates still use
adjacent stone substitutes. The map used for this victory lacked the
two engineers assigned to the original catapult.

The player hired 17 archers before the first save and eight more after
reloading. At step 44,800 the player recalled 19 spearmen and 18 archers
to defend the keep. At 54,000 the lord had 42,487 HP. A fresh process
reloaded that save. Its next step matched uninterrupted play for the
roster, sites, inventories, event table, progress flags, gates and
sampled southern wall. A further reload at step 72,000 preserved the
25 remaining archers. Moving them west ended the last invasion.
Crusader reported victory at step 80,400 in June 1123, with those 25
archers, four spearmen and the lord still alive. The native simulator
has no campaign profile. This run earned no full-game credit.

An audit of 30 saves covered four reloads on that route and a separate
control in a sixth process. It matched the event table, store contents,
balances, troops and structures to the observations. The last reload
began with the victory flag and condition 8 clear. Both were set at
victory. Each of the 25 hires cost 12 gold. The bow balance did not
fall across one 12-tick interval during production, so the records
cannot establish the individual bow debit for every hire.

#### Lord movement and the last invasion

Four branches began from the same save at step 36,000. All matched
on the army, supplies, buildings, terrain, gates, events and flags at
46,200. The player ordered the lord toward (457, 350) at 46,200,
49,000, both steps or neither. Omitting an order still advanced the
same 14 ticks. The table gives the first observed outcomes.

| Orders for the lord | Result in the native simulation |
| --- | --- |
| Neither | Defeat at 51,200 |
| Only 49,000 | Defeat at 51,900 |
| Only 46,200 | Victory at 80,300 with 47,487 lord HP |
| Both | Victory at 80,400 with 42,487 lord HP |

The earlier order alone left the lord on (459, 352) at 49,000.
After fresh loads at 54,000 and 72,000 the archers advanced west.
The final save held 27 archers and six spearmen, no enemies and a
completed invasion objective. An audit of the three additional branches
checked 21 saves and 1,664 playback samples across five processes.
No process opened an audio session.

The full game used a separate two-map manifest with the corrected
mission7 and prepared mission8. The driver left the lord under native
control. It observed both invasions and 25 paid hires. Eight late
movement attempts did not bring the archers out of the keep area.
At the last sample (87,964), 13 archers, 13 spearmen and the lord
with 48,980 HP faced 59 enemies. The game remained undecided at the
88,000 limit. The profile retained its resume binding without a win,
so the driver did not start mission8. All 16,666 playback samples
measured zero peak. No window appeared on the interactive desktop.
The full game had different troop positions before the first lord
order. The branch comparison does not explain that difference.

#### Earlier 150,000 HP controls

The following results used a different map hash and opening balance.

On a separate branch from the second bakery checkpoint, orders sent
15 spearmen to the keep entrance and 18 archers back to the keep
before the last invasion. The lord survived with 61,578 HP. At tick
72,000 the defenders were gone and 49 enemies remained. After a fresh
load the player sold goods, bought bows and paid for ten archers. The
last five enemies visible in the tick 79,671 save were four engineers
and a catapult. At tick 81,050 in July 1123, no enemies remained and
the victory flag and game outcome both changed. All ten new archers
and the lord survived.

An audit of 30 saves checked the original materials and events, both
dated arrivals, four fresh-process reloads on the winning route and
an extra load for an uninterrupted comparison across tick 54,001.
The run used Crusader's native simulation and the editor-reloaded
conversion. A second run on the converter's direct output reached the
same victory at the same tick. All 88 observations across the two sets
of paired runs and controls matched on recorded gameplay fields. The
save bytes differed. Both sets of 30 saves passed checks against their
own receipts. Across 12 processes, 4,725 playback samples found no
game audio session. These runs used the map before the
[assigned engineer correction](#assigned-engineers).
The [full-game win](#full-game-victory-in-mission7) used a separate
campaign. The six-win campaign
retains the earlier mission7 hash and cannot accept the revised map
without a new manifest and profile.

A separate two-map manifest selects the direct mission7 output followed
by mission8. Both map hashes and the order passed offline verification.
In the first full-game trial, the settlement placed the barracks, paid
for a wall and hired 16 archers. Both dated invasions appeared. The test
driver timed out confirming a movement order for the lord. The last
sample at tick 46,921 placed him on the requested tile and showed an
undecided game. This run earned no credit. The private desktop checks
reported no windows on the interactive desktop. All 9,445 process
audio samples measured zero peak, including 9,397 with an active session.

On a second launch the driver observed the lord in the keep without
ordering him to his current tile. Both dated invasions arrived. All
16 paid recruits appeared as new archers. The player lost at tick
54,601 and the campaign awarded no progress. No window appeared on
the interactive desktop. The listener and all 10,938 process audio
samples read zero, including 10,889 with an active session. The test
installation passed its post-run file checks.

A later full-game attempt on that same earlier map confirmed the
lord's identity and his move to (457, 350) by tick 46,901. The driver
recorded 25 hires and 20 moves. The final sample at 87,964 showed
seven archers, 14 spearmen and the lord alive against 57 enemies.
The game was undecided at the 88,000 tick limit. There was no campaign
credit or transition to mission8. All 16,697 playback samples measured
zero peak and no test window appeared on the interactive desktop.

Two native controls started at the same 72,000 tick save. One routed
the archers via the keep and one waited the same duration. All 27
were within six tiles of the gate, (423, 349) and (405, 351) at each
respective observation in both controls. The extra waypoint alone did
not reproduce the stalled movement in the full game.

### Native production and reload in mission8

The source has four empty stockpile quarters. The scenario grants 150
wood, 80 bread and 550 gold separately. After placing the granary the
player had 145 wood, 80 bread and 550 gold at tick 731. The player built
two hovels, three hops farms and four breweries. Ten archers reached the
keep. The first wave brought ten archers and ten spearmen. The player
produced the first ale at tick 13,898.

After loading the tick 14,000 save in a new process, one branch bought
bread at a new market. On this branch 15 ale was reached at tick 30,912.
The saved events changed order and the repeating invasion moved to
1181. In a separate branch without those purchases, the same invasion
brought 15 archers and 15 spearmen in November 1133. The provisioned
branch reached 20 ale at tick 56,898 and 25 at tick 76,265. There were
no opposing troops in the last sample, yet no victory was reported.
The separate 20-ale event fired. The win that also requires condition
8 remained pending in its new slot 16. The invasion dated 1500 remained
in the schedule. An audit checked 33 saves and eight fresh-process
resumes across the two branches. Neither trial was a campaign launch.

In isolated diagnostic maps with just the enemy check, condition 8
gave victory at saved tick 801 with no scheduled invasion. With the
year-1500 invasion still scheduled there was no victory through saved
tick 2,201. Under the same schedule, condition 15 gave victory at
saved tick 801. No opponents were present in these samples. In the
original Stronghold engine, equivalent isolated invasion maps produced
the same three results through 2,200 steps or the first victory. The
two conditions differ in both engines. The same isolated tests in
Stronghold's campaign mode confirmed these results.

### Mission8 delivery and final invasion

The original Stronghold campaign and a standalone invasion started
from identical copies of the original map. Their raw event tables
matched at ticks 30, 730 and 2,200. After placing the granary, both
retained 150 wood, five more than in Crusader.

In the original campaign, two runs continued from the same tick 15,900
save. Both used real production and market purchases. After 15 ale,
the third invasion moved to 1066 and its repeat interval cleared.
One branch stalled at 19 ale. The four late events remained dated
1500 through tick 63,600.

The other branch sold 40 wood, bought more food and produced 20 ale
at tick 45,929. At tick 47,401 the objective reported zero ale. The
next save confirmed the delivery and showed that all four events
had moved to 1135. These included the 143-unit invasion scheduled for
October. A new process restored the save. The invasion fired, and
Stronghold reported defeat at tick 59,551 with 88 opposing troops
still present. The comparison covered 26 physical saves and six cold
loads across the two branches.

A separate playthrough of the converted invasion used a single hovel,
three hops farms and four breweries. Crusader reached 20 ale at tick
46,312 in October 1134, the same month as the original campaign.
After December the save showed action 23 had fired, but the player
still had 21 ale and all four late events remained dated 1500. A
fresh process loaded the save and reached July 1136 with 28 ale,
no opposing troops and no victory. This rules out late production in
this run. In another standalone run, Stronghold itself reached 20 ale
in March 1135, marked action 23 done and kept all four dates at 1500.
The player still had 23 ale at tick 63,600.

To isolate loading mode, a diagnostic copy moved the first action 23
to February 1130 and substituted 20 wood for the ale requirement. The
campaign and invasion loaders used identical bytes, granary orders and
starting balances. Both marked the action done. Only campaign mode
rescheduled the four events, by 5, 5, 10 and 11 months from February.
Keeping the unmet ale condition or replacing the action with a message
left all four dates at 1500 in campaign mode too. This isolates a mode
dependency in scheduling. The wood control does not test payment.

On the original campaign save the second action 23 brought 20 allied
archers and 20 spearmen at tick 51,501. Ale remained at one. The new
troops marched to the keep. At tick 55,501 the first enemy arrivals
were 50 archers, 70 spearmen and 16 engineers. The invasion record's
total of 143 includes additional slots. It is not a count of those
136 soldiers.

In a private Crusader trial, changing the four dates alone left them
behind a spent invasion dated 1181. The attack failed to occur during
continuous play. Reloading sorted the records and the attack occurred.
Reading the scenario overview did not sort them. Reapplying the unchanged
second action through the game's event API restored chronological order
and the same enemy counts appeared without a reload. In this earlier
conversion the attack entered from a different edge. Stronghold's troops arrived along
`x - y = 98`. Adding 200 to each coordinate preserves this diagonal.
Both Crusader runs placed the enemy along `x + y = 897` instead.
Complete row comparisons verified the four date changes and the
permutation.

#### Checking signpost routes

For maps with signposts outside assault mode, `arrival_routes` reports
each post's landing sites in Stronghold coordinates. In 130 saved
Crusader maps with signposts, the count in section 1023 at byte 9808
matched the **last** active block. Each post has its own block of
50 records starting at byte 10844. The observed layout ends after
eight blocks. For example, mission34 has 50, 50, 50 and eight entries.
Mission74 has 50, 50 and zero. Reading the last count from the first
block misses working routes in both maps.

The converter checks every listed slot against the saved buildings
and validates anchors, coordinates, cell indices and padding. An
unverified layout has a `reason` and cannot trigger a terrain edit.
A site counts as `usable` when reciprocal walking links connect it to
the anchor through passable tiles in the same nonzero region. The
total counts post and site pairs. Posts can share a landing site.
Only a gameplay test can show which post a wave actually uses.

#### Repairing a siege entrance

The earlier converter rebuilt the whole map around a lowered strip.
In paired Dunnottar saves that opened four positions but removed 72
previously walkable cells and changed plant and unit records. The new
trial uses a paused copy of the completed map. It runs only when the
editor found no connected position and the source has a supported
approach. A continuing route at Loarre's second signpost makes any
lowering unnecessary, even though its first post has no usable sites.

The tested layout requires a size-400 single-player siege defence,
one player-one post, 50 distinct source positions on the negative
`x - y` edge and at most one overlapping formation at the first
marker. The ramp caps height at 24 along those landing sites, then
rises at most 16 per tile until it joins the source terrain. Units,
structures, unsupported terrain and source heights above 130 on the
proposed grade prevent the change. The comparison still measures
height differences against the unmodified Stronghold layers.

Crusader must regenerate the same landing sites, keep all old walking
links and connect every new site to the signpost. The engine chooses
the order at the post. A separate marker must keep the full original
order. The ten authored marker slots, placements, orders, inventory
and scenario must survive the comparison with a paused control and
a second save. A refusal leaves the original conversion intact and
records the reason in `arrival_ramp.held`. Inspect
`arrival_ramp.trial.source_order` before relying on spawn order.

| Map | Lowered cells | Connected post positions before and after | First observed attacking troops | Source sites used |
|---|---:|---:|---:|---:|
| Dunnottar | 1,135 | 0 to 50 | 183 | 29 |
| Heuneburg | 389 | 0 to 50 | 740 | 50 |
| Castillo de Loarre | 0 | 50 to 50 | Untested | Untested |

The paired editor saves kept 51 buildings and 110 actors at
Dunnottar, and 149 buildings and 234 actors at Heuneburg. Both saved
the complete original set of signpost positions. Heuneburg retained
the original post order. Dunnottar reordered its post positions and
preserved all 50 marker positions in order. Loarre still has one
post without a usable landing.

Four independent native Crusader simulations ran the conversion and
a paused editor re-save of each repaired defence. At step 50 the
attackers arrived exclusively on original signpost sites. Each pair
matched by type, coordinates, health, event flags and condition results
at nine saved observations through step 4,100. The granary prompt
stayed open. Siege equipment appeared later. These checks establish
the opening and movement. They do not establish the siege result.

The original conversion put the fourth equipment field in the
wrong invasion slot. At step 4,100 Heuneburg showed five type 58
actors instead of the five type 59 actors in the source roster.
After the [slot correction](#formats-that-differ), the two Heuneburg
runs each showed five type 59 actors. In each Dunnottar run, the
saved wave scheduled five type 39, three type 59 and four type 60.
The last observation found five, two and three respectively. Only
the two equipment counts exchanged places in the converted event
table. The diagnostic counts active player-two actors with positive
HP. It cannot distinguish later production from intervening losses.

#### Reloading a siege in progress

These checks use the native simulation with the granary prompt still
open. A separate process loaded a game save at tick 2,101. A fresh
uninterrupted control started from the same conversion and saved at
the same tick. Each process then saved at ticks 2,102, 4,101, 4,701,
5,301, 6,201 and 7,301. Comparing the same clock matters because
moving units can change position on the first tick after loading.

For both maps the three event rows, condition results, authored
markers, lord record, date and observed wood and meat counts matched
at all six observations. Living player-owned units matched by owner,
type, tile and positive health at every observation on Dunnottar. Its active
equipment counts stayed at five, two and three from tick 4,101
through tick 7,301.

Heuneburg's player-owned units matched at the first five observations.
At tick 7,301 the loaded game had 578 living attackers and the
uninterrupted game had 576. A second independent pair reproduced the
difference. Type 23 had one fewer survivor after loading and type 24
had three more. Neither map reached a win or loss in this interval.

Three more pairs narrowed the comparisons to consecutive ticks around
the observed changes. Neutral actor positions matched at 4,311 and
differed at 4,312. Player-owned units matched at 6,214 and differed at
6,215. There was no recorded health difference at that boundary.
The two runs had 213 and 217 living player-one actors respectively
at tick 7,301. The calendar stayed in January 1066. These are sampled
differences. They cannot rule out earlier, temporary changes.

For a comparison without the importer, two pairs ran the shipped
Crusader invasion `crusaders_mission3c.map` with no orders. Both pairs
saved at tick 2,101. Uninterrupted play reached defeat at 15,501.
Reloaded play reached defeat at 18,501. In the pair that recorded
each calendar transition, the next month began at 2,401 during
continuous play and at 2,501 after loading. The 100-tick difference
continued through the invasion month.

A third stock pair saved at tick 2,201. The first date and all 20
subsequent calendar transitions agreed, yet defeat came at 17,901
in continuous play and 18,201 after loading. These observations show
that a reload can change the timing of a stock result even when both
calendars agree. They do not isolate the cause in Heuneburg.

#### Restoring an elevated invasion entrance

Crusader marked the intended entrance as rock and found 32 usable
positions elsewhere. An empty-list check missed this case. Changing
the stored positions did not survive a reload. Clearing rock alone
temporarily produced positions on ground the soldiers could not use.

For a single-player invasion with one confirmed signpost, no explicit
markers and a contiguous blocked approach along the positive `x - y`
edge, the converter now tries a short slope. It reads the active
signpost table in Stronghold. The legacy copy can point elsewhere.
The trial budgets one position per eight members of each type in the
largest wave, rounded up per type, including equipment. That is a
planning limit. The native editor determines the final positions.
Other orientations, multiple posts, occupied slopes, heights above
80 and ambiguous records are outside this trial.

The converter changes only the local terrain input. It compares a
paused no-edit save with the trial and reopens the trial before
accepting it. The editor must generate the ordered approach, join it
to the post's region, retain all existing walking links and add only
reciprocal links present in the original. Every recovered tile must
have a walking route to the signpost. Building and unit records,
player balances, orders, scenario data and unrelated terrain must agree. A rejected
trial leaves the conversion in place and records the reason under
`invasion_approach.held`. Coordinates in this report are relative to
the original map. `restored` counts lowered cells, not arrival positions.

In mission8 the converter lowered 120 cells. The first 20 of 50
positions matched the ordered Stronghold approach. The first point
moved from (264,233) to (254,156), or (454,356) in Crusader.
Both the converted map and a separate editor reload spawned exactly
the same ten archers and ten spearmen on the same four translated
tiles as the original campaign at step 4,801. A fresh Crusader process
loaded the attack at tick 5,902 and continued through 7,102.

An isolated test moved the final invasion forward. All 136 initial
soldiers now used the correct edge. Compared with the later Stronghold
campaign save, 128 matched by type and tile. Eight engineers appeared
at (451,353) instead of (469,371). The source order itself changed
between saves. This test does not establish identical final placement
in a full playthrough.

Separate diagnostic maps tested Crusader's reinforcement action 32.
Presets 2 and 10 produced the correct 40 allies. Before the slope,
the path byte at the translated arrival tile (454,356) was zero. All 40 disappeared
by saved tick 2,403 even with a movement order. One tile inward at
(453,356) the path byte was 248. All 40 survived. Without orders they
stayed nearby. With an order they reached (350–356,424–430) by saved
tick 3,701. With the corrected slope all 40 survived at the original
translated entrance. An explicit move again brought all 40 to the
keep by tick 3,701. These trials used a test marker and do not establish an
automatic march, payment, campaign credit or a victory.

#### Combined scheduling control

A private test copy kept all 23 original timeline records. It added
two dormant reinforcement records and a marker on (454,356). After
normal farming and brewing, the player reached 20 ale in October 1134.
In December, the first action 23 changed from pending to spent.
The player still held 21 ale. At this transition the test rescheduled
only the four late records and the two reinforcements, then reapplied
the unchanged second action to sort the timeline. The saved rows agreed
byte for byte with the expected date changes and permutation.

One run continued directly. Another saved immediately and resumed in a
new process. Both received the 40 allies in May 1135 and the 136 initial
attackers in October. All matched the original campaign by type and
translated tile, including the eight engineers that differed in the
accelerated trial. In each run an explicit order moved the 40 allies
near the keep. These results cover timing and placement in a diagnostic
copy. The default conversion does not add these records or issue orders.

#### Preparing the original eighth mission

The private `--prepare-ale-delivery` option accepts only the measured
original military mission8. Use a new working directory. The converter
checks the source hash, original events, empty condition results and
the 20 usable entrance positions before inserting two dormant events
after the second action 23. It keeps the 23 authored rows in order.
The editor expands marker one into 40 landing positions. All must be
distinct and walkable in the entrance region, within 13 tiles of the
anchor. A second editor load must preserve the expansion and timeline.
The report records the marker, presets and runtime requirement under
`ale_delivery`. The switch alone cannot deliver goods or unlock a mission.

The converter preserves the authored dates and conditions. It lists
each active action 23 in `scenario.unhandled_campaign_actions` with
zero-based slot and month before native sorting. The effects depend on
campaign code. Replacing condition 8 with 15 would let a player bypass
a pending attack.

#### Delivery and inventory checks

The original campaign charged 20 of 24 ale in a cold-resumed surplus
test. The goods yards and balance both showed four left. Gold stayed
unchanged. The first action 23 had run, delivery credit remained and
the invasion condition was still pending.

A new conversion using the option reached 20 ale with one hovel, three
hops farms, four breweries and market orders. Two branches loaded the
same save and sold the 20 ale after the trigger fired. Both received
200 gold, so these sales test loss of inventory only. At 125 ticks the
unadapted branch had lost its inventory condition. In the other branch
the test rescheduled six dates, cleared just the inventory requirement
from the final win event and submitted that event once to sort the rows.
The entire resulting table matched the expected order and contents.
A fresh process restored zero ale with the invasion still pending. All
40 reinforcements and 136 attacking soldiers matched by type and tile.
The test issued a separate movement order.

Four fresh processes loaded the same post-arrival checkpoint at saved
tick 56,312. Three lost, including the control without further orders.
In the fourth, a single order moved the archers onto the keep. One
enemy remained at tick 61,912. At tick 62,112 none remained, condition
8 turned true and Crusader reported victory. Physical storage and the
ledger agreed on nine ale, below the original delivery threshold. All
four branches kept the 200 gold from the diagnostic sale. These results
verify the final objective in the native simulation. They do not verify
the withdrawal or advance any campaign profile.

The native save at tick 47,375 captured the fired trigger with all 20
ale still in storage. A cold reload and 64 more ticks left it in that
state. The private trial now identifies this window with a save receipt.
Archive replays with simulated callbacks recovered an exact outstanding
payment and rejected a different tick, campaign, inventory or event table.

#### Reinforcement movement and reload

After a cold load, 40 troops appeared at (454, 356) at saved tick
51,512 without player orders. All remained idle through the sample
32 ticks later. At 64 ticks all 40 had local movement orders. Only
31 remained on the entry tile. Separate controls used
ordinary native orders, first for two groups of 20, then for a single
group of 40. Both saved en route at tick 52,012 and reloaded in fresh
processes. By tick 54,512 all 40 original identities were within five
tiles of (353, 427) on both axes, with no new orders on reload.

Another reload at tick 55,312 moved the October rollover 200 ticks
later than the uninterrupted reference. Both formations retained all
40 identities and met the same 136 attackers by type and tile. Without
further orders, the two-group branch lost at tick 60,812. Retrying from
the same tick 56,512 checkpoint with the archers ordered onto the keep
won at tick 62,512. The combined formation won at 62,312 with the same
defensive order. Saved condition 8 stayed false on defeat and became
true in both victories. Both winning saves held nine ale and still
included the 200 gold from the earlier sale.

The [private runtime trial](decisions/0007-mission8-delivery.md) uses
the storage API. A replay with simulated game services verified the
20-to-zero and 24-to-four debits and all 1,425 event words against saved
data. The unattended movement adapter also passed simulated order,
selection and identity checks.

In a private batch of the full game the first delivery reduced the
inventory from 21 ale to one at the tick 47,233 observation. Gold stayed
at zero. The log recorded one delivery. At tick 51,224 all 40 new
soldiers were at the entrance. The observer stopped before issuing an
order and the movement check failed at 52,325. The original error
combined several timing and state checks. The trial now samples more
often near arrival and distinguishes these failures. The original
run showed no interactive windows. The process playback meter recorded
zero peak over 10,305 samples across four endpoints. The rig and user
settings passed restoration checks.

The revised batch repeated the payment at the tick 47,217 observation.
It saw the previous month at tick 51,200 and confirmed both idle groups
at 51,201. At 51,203 a soldier failed the entrance or order check.
The observer stopped without issuing any order. All 40 still stood
at (454, 356) at 51,207. At 52,308 their maximum distance from the
destination was 105 tiles. The recorded position alone cannot explain
which order field changed. New failure diagnostics identify the first
conflicting soldier, tile, targets, path and command. The second run
had zero visible windows and a peak of zero over 11,419 playback
samples. Both tests ended with no campaign credit. A later test
[recovered a pending payment](#a-pending-mission8-payment-after-reload).
The [later victory](#full-game-victory-in-mission8) used player orders.
Automatic travel remains open. Keep this option out of public
conversion profiles.

Two uninterrupted simulations matched the full game's arrival tick
of 51,201. Neither issued reinforcement orders. On the earlier map a
single archer planned a one-tile path south at 51,202 while all 40
still occupied the entrance. His command field remained zero. On the
new map with [corrected lord health](#lord-health), all 40 stayed idle
through the sample at 51,233. By 51,265 both simulations showed local
movement commands for every soldier. These controls used a market sale
for the inventory test. They show that an order check can fail without
player input. The earlier full-game log cannot identify the exact field.

#### A pending mission8 payment after reload

The private test delayed one delivery callback to reproduce a save
between the native trigger and the withdrawal. At tick 47,201 in
December 1134, Crusader had consumed the trigger. Its own save command
completed once while paused. No payment or victory had occurred.

An independent reader checked the archive checksum and the version 2
record. It reconstructed the pending receipt from the campaign binding,
native tick, observed date, stock and all 25 event rows. Four physical
stores held 4, 0, 0 and 16 barrels, matching the balance of 20. All six
late events still had their dormant dates in 1500.

A fresh game process loaded the exact save under a new attempt ID.
The first observed state at tick 47,207 still held 20 barrels. At
47,219 stock fell to zero, with gold unchanged at zero. All six dates
matched the new schedule both then and at 47,519. By that point the
settlement held one barrel. The game logged one delivery, no outcome
and no campaign credit. The file hash and campaign binding were
unchanged. This covers one interrupted payment with an intact receipt.
Recovery from missing or edited records uses separate offline tests.

The capture and reload measured zero peak in 10,021 and 2,299 game
process samples respectively. Neither showed an interactive window.

#### Reinforcement travel after reload

On the corrected map the simulation issued one movement order for
each of the two groups. At saved tick 52,001 the farthest soldier
was 79 tiles from the destination. A fresh process continued without
reissuing the orders. The maximum distance for the same 40 soldiers
fell to 65 at 52,302 and five at 54,202 and 54,702. All 136 initial
attackers at 55,401 matched the earlier control by type and tile.

Two fresh processes then loaded the same save at 56,201. Ordering
30 archers to (353, 422) led to victory in May 1136 at 61,401.
The lord had 46,920 HP, 29 archers and ten spearmen survived, and
condition 8 was set. With no further orders the lord died in March
1136 at 60,101 with 63 enemies left. The loss condition was set
and condition 8 stayed clear. Both saves retained seven ale and
the 200 gold from the diagnostic sale.

In a separate full-game trial the private adapter deducted 20 ale
at the turn of the year without changing the gold balance. All six
dates matched the new schedule. The two groups arrived at tick
52,001 in June 1135. The adapter issued its orders and the observer
found all 40 at 52,070. The observer then required zero enemies,
although the sample at 51,988 already showed one near the keep.
The run stopped before the second distance check. No interactive
window appeared and all 10,161 playback samples measured zero peak.
The next trial tracked surviving enemies by slot, global identity and
type. It found the same enemy archer first seen at 24,045 in all eight
retained observations from 48,262 through 53,115. No new attackers
appeared during the movement test. Both movement requests succeeded
at 52,005. At 52,014 the 40 reinforcements were still on (454, 356).
At 53,115 those same 40 occupied tiles from x 450 to 457 and y 357
to 363. The maximum distance to the keep rose from 101 to 104 tiles.
The test failed its 85-tile limit. All 10,397 process playback samples
measured zero peak. The isolated test installation passed restoration.

The archer occupied the requested destination (353, 427) at 51,922,
52,013 and 52,014. There was no sample of that tile at the exact
order tick. The earlier explicit orders used a reload with no enemy
there.

A separate full-game control disabled automatic movement. It continued
without reloading and sent one ordinary player order to the exact
40 arrivals. The surviving enemy archer occupied (353, 427) at both
press and release. The maximum distance fell from 101 at 52,004 to
69 at 53,105 and three at 55,005 and 55,505. The same 40 identities
appeared in the arrival, selection and all four position records.
An occupied destination did not prevent this player order from working.

The test still failed its final assertion. The original driver expected
one movement for the opening defenders. This control also moved the
reinforcements. A separate audit checked both receipts against the
original failed report and log. All 10,828 playback samples measured
zero peak. The corrected two-order assertion has been built. This
control changes the test player's selection. It cannot demonstrate
automatic movement that preserves a user's selection or campaign credit.

A new mission8 to mission9 campaign trial recorded delivery at 48,161
and 40 reinforcements by 52,014. After 640 seconds the private runner
stopped at its 4 GiB desktop memory floor. This was an interrupted test.
It produced no outcome or campaign transition. All 10,580 playback
samples measured zero peak. Both temporary files were rolled back and
the 82 installation file hashes matched the preflight receipt.

The next run used a fresh profile and started the process audio monitor
before letting Crusader execute. The player delivered 20 of 21 barrels
at tick 47,249. Gold stayed at zero. At tick 51,209 all 20 archers and
20 spearmen were at (454,356). A combined selection check failed before
the player could order them to move. It did not identify which selection
field failed. No victory was credited. The runner found no windows on
the interactive desktop and measured zero peak in 10,081 samples.

The next player-order test identified its ten opening archers, cleared
that selection and verified two consecutive empty observations. At
arrival, three more observations agreed on zero selected troops. The
test kept the reported building ID separate from the open building
panel because the last ID can persist after the panel closes.

The payment at 47,217 reduced stock from 20 to zero without changing
gold. All six event dates matched. The same 40 soldiers were present
in each of the following observations after a single player order.

| Simulation tick | Greatest distance from (353,427) in tiles |
|---:|---:|
| 51,206, before the order | 101 |
| 52,307 | 69 |
| 54,207 | 4 |
| 54,707 | 7 |

The last invasion opened with 136 attackers. The player sent all
30 archers to (353,422). The lord had 4,514 HP in the last roster
sample at 59,528. The game reported defeat at 59,601 and the profile
remained uncredited. This failed the victory test and prevented the
mission9 continuation. All 11,377 process playback samples measured
zero peak. The runner recorded no interactive windows and verified
restoration. This result covers player orders only.

#### Playing through the final invasion from the pending save

A fresh game process loaded the [uncredited save](#a-pending-mission8-payment-after-reload)
at tick 47,201. The first inventory sample at 47,207 showed 20 barrels.
By 47,329 the delivery had taken exactly 20 with gold unchanged. The
player sent both groups together to (353,427) and later sent the 30
archers to (353,422). Crusader again reported defeat at 59,601.
The last roster at 59,532 showed 3,082 lord HP. The profile retained
only the original save binding. The failed victory test recorded no
interactive windows and zero peak in 3,136 process playback samples.

The earlier simulation that won at 61,401 used a sale and separate
orders for the two arriving groups. The soldiers occupied different
tiles when the final invasion began. The two runs cannot establish
which difference affected the outcome.

#### Saving during the final mission8 invasion

Crusader reloaded the uncharged stock save and withdrew 20 barrels at
47,217. The player moved the 40 new soldiers together. At native tick
56,217, with 136 attackers and 30 defending archers present, the test
paused and saved through the game. The lord had 50,000 HP. The save
contained the original campaign binding, no pending charge, all 25
observed event rows and an unresolved objective. The delivery condition
was satisfied. The invasion condition remained open. The physical stores
and the player ledger agreed on seven barrels, with zero gold.

The same session resumed. An order sent all 30 archers to (352,422).
The game reported defeat at 59,851 and left the profile uncredited.
The runner recorded no interactive windows, zero peak over 3,309 game
process playback samples and a clean restoration.

### Both invasions in mission9

The revised opening retained all 25 building sites, owners and facings,
191 wall owners, 20 military placements and 20 orders. The seven physical
stores include 20 stone at a quarry outside the player balance. The
stored ledger held 112 wood, 24 stone, 92 bread, 99 meat, 500 gold
and six spears. The editor reloaded all 13 event rows unchanged.
The [lord](#lord-health) started at a different location.

The following no-order comparison used the 500-gold conversion before
the [opening gold correction](#opening-gold). The SH1 campaign started
with 650 gold. Neither side spent any of it. Save before the first invasion in February
1141. Resume without orders, then save and reload in 1142 and again
before the second invasion. Compare each arrival with the original
military campaign by owner, kind, translated tile and current HP, retaining
duplicates. Check the event status as well as the roster.

| Arrival | Original saved tick | Crusader saved tick | Matching troops |
|---|---:|---:|---:|
| March 1141, player 4, event 6 | 7,201 | 7,201 | 135 of 135 |
| April 1144, player 2, event 10 | 36,801 | 37,101 | 192 of 192 |

Three siege units arrived later in each wave. Two month boundaries
across reloads took 950 steps instead of 800. Both games still showed
a pending victory when the second invasion was active in June 1144.
Both recorded the death of the lord and defeat in July. Moving the
ten original archers to the keep from the same February save led to
defeat in November 1141. These native results do not establish identical
combat or campaign credit.

### Native victory in mission9

On the corrected 650-gold opening, the player built a market and
recruited 34 archers through ordinary purchases and sales. After the
first invasion and two more saves, a new process resumed the February
1144 checkpoint with 42 archers, one spearman and a lord at 45,060 HP.
Selling 15 spears earned 150 gold. Ten stone cost 140 gold. Three
low-wall placements on the south and east approaches consumed ten
stone. The player ordered all 42 archers to the keep.

The second invasion matched the 192 original arrivals. The June
victory condition stayed false with the army present. At step 42,550
in October 1144, the native simulation reported victory. The save
at tick 42,551 recorded condition 8 of event 12 as true, the event
as spent, no living attackers, 37 archers and a lord with 2,447 HP.
Repeating the defence in another process reproduced the clock, event
table, condition matrix, unit table and player records byte for byte.
Another wall layout lost from the same checkpoint. These simulations
tested the map independently of the campaign profile.

### Full-game defeat in mission9

A separate process reopened a copy of the [earned mission8
profile](#full-game-victory-in-mission8). The opening census confirmed
the keep and barracks, 650 gold, ten archers, ten spearmen and the
lord at 50,000 HP. The game accepted the market and 34 paid recruits.
The first invasion appeared at tick 7,212. The first clear reading
was at 14,903. Three wall placements consumed ten stone and matched
the reference tiles. Of the 42 archers selected, 40 moved from
outside the target area into it.

The second invasion appeared at 36,861. At 38,402 the June objective
was still pending with 192 attackers present. The last roster at
40,751 showed no defending archers or spearmen and 1,728 lord HP.
Crusader reported defeat at 40,801. This failed the victory test.
The test exited before its post-victory profile check. An independent
read of the files confirmed the binding and mission8 credit still
matched the starting profile byte for byte. The runner verified
restoration, no interactive windows and zero peak over 8,231 game
process playback samples.

This attempt ran continuously from the briefing. The winning
simulation had resumed from several saves. The difference in outcome
does not establish a cause.

The batch self-test now reads progress before asserting the expected
outcome. Its `profile_readback_session_id` identifies the last session
whose profile was read. A null value means the diagnostic did not
reach that read. After a retry, compare the ID with the active session
before interpreting `completed_after` or `profile_after_present`.

A second full-game attempt saved during the February 1144 warning
at native tick 35,605. The saved garrison contained 42 archers, two
spearmen and the lord at 45,520 HP. The 13 event rows, inventory
and campaign binding agreed with the live capture. The game resumed,
reported defeat at 40,651 and retained only the earned mission8
credit. The runner recorded zero peak across 8,237 game process
samples and no desktop windows. The original settings, map and save
listings and isolated test installation passed the restoration check.

Two logic-only processes reloaded that same save and placed the
same three walls. Both moved 40 of 42 archers into the target area
and received the April invasion of 192 troops at tick 36,805.
The first lost at 40,205. An extra movement order for the lord in
June delayed defeat to 40,355. Six further deployment trials also lost.

Finally a separate **full-game process** loaded that same February
save and admitted a fresh attempt with only mission8 completed. At
native tick 35,617 it matched all 13 saved event records, the seven
tracked balances, the lord's position and HP and both unit counts.
The 42 archer identities matched the saved attempt. There was no new
market, recruitment, mission8 delivery or first invasion. The three
walls consumed ten stone. The first observed full second force was
at 36,885. All 192 troops were still present at the June check.
At 40,839 the roster showed no living lord. Defeat at 40,855 left
the prior credit and binding byte-identical. This failed the victory
assertion and passed the independent load and loss checks. The test
recorded zero peak across 4,559 process samples and no desktop windows.
Mission9 credit remains unverified.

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

### Check the siege and handover in mission53

Use a conversion with both the marker and the assigned ram crew. Give
each run a new work directory.

```text
python tools/sh1de_play_check.py --game-root "C:/path/to/Crusader" --map relief/converted.map --work-dir relief/verify --verify-mission53
```

The check issues five orders with the starting army. It checks the
surviving units between orders, verifies the gate at (409,389) is gone
and saves before the castle changes hands. The default 8,000 ticks
apply separately to each path after that checkpoint.

Both the uninterrupted run and a fresh process loading `saved-game.sav`
must receive the keep at (383,357) and the full 100 wood. Each clears
any remaining selection and places the required granary. The check
reads the granary, marker, objective counters, keep owner and remaining
95 wood from the saves. It then requires the October 1156 invasion
and checks the living attackers by type against the expected 145.
`mission53_handover_verified` in `play.json` covers play through their
arrival. The [full defenses](#assigned-engineers) were separate runs.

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
| Fully destroyed player-one towers on land | [Neutral castle ruins](#destroyed-towers) where the saved appearance and blocked cells agree |
| Map edge too high for an army | A ramp along the original walking route. Crusader turns a steep edge into rock and the army would never arrive |
| Units on a cliff edge | The nearest clear cell on the same level, for the same reason |
| Blocked tower corners and wall tops | Prefer a free cell on that tower. A full tower may use an adjacent friendly wall. Wooden walls, crenellations and tower overflow allow up to one step of height difference. Fixed tower equipment keeps its site. See `battlement_moves` for requested changes |

### What is not carried over

- Wooden gates (building 47) have no direct equivalent. Single-player
  invasions can use a [shifted stone substitute](#adjacent-gatehouses).
  Where this is unsafe, the gap remains open.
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
- Destroyed towers outside the [verified cases](#destroyed-towers), including
  those with positive maximum health or a different owner.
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
  A [new mission9 comparison](#both-invasions-in-mission9) found different
  starting health and tested both waves. The original batch used different
  maps and checkpoints. No single cause explains all these results.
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

The `order_fidelity` report compares group commands at each SH1 position
for the same troop kind and player. It skips reserved group zero, checks
the leader, group reference, member count and every membership link in
both directions, and compares two order words and stance. `unavailable`
counts military actors without a verified group. `invalid_groups` counts
rejected group records involving military actors. Both counters are
separate from `changed`. Mixed commands at a shared site are ambiguous.
A move can count once as missing and once as extra. The new attacking force
has no SH1 counterpart and is excluded on assault maps. The first 16 site
differences accompany the totals. The original `orders` histogram and
the initial placement votes are unchanged. The optional
[mission7 formation pass](#mission7-formations) runs after placement.

On the earlier frozen mission7 map, 99 paired members had matching commands,
35 differed and one saved actor lacked a verified group. On mission18,
1,224 paired members matched, 13 differed and five saved actors lacked
a verified group. These are stored values. A difference in the first
word alone does not establish a change in behavior.

### Mission7 formations

On the exact original military mission7, the editor merged adjacent
troops with distinct commands. Once both assigned engineers have been
restored, the converter pairs the outdoor roster with the recorded
placements in order, checking kind, owner and actual cell. This also
distinguishes troops sharing a cell. It splits only complete merged
groups. The child containing the original leader keeps the native group.

Temporary placements in a separate editor copy allocate the other groups.
The converter retains the new group records and the advanced identity
counter, then links the real members in order and restores their original
commands. The temporary troops never enter the output. Both paused
reloads must retain the result. `formations.restored` counts added groups,
`separated` lists their SH1 group numbers and `held` explains a rejected
repair. A rejection leaves the previous conversion intact.

One fresh conversion added 20 groups without changing the 141 military
actors, their positions, health, player balances or simulation tick. The
order comparison improved from 101 matching and 35 different to 136
matching and zero different or ambiguous. Four missing and three extra
entries remain. The archer at (220,148) and the troops at (145,171) and
(144,172) each moved one tile along positive Y. The catapult at (150,161)
had no editor group. At the first gameplay sample Crusader gave it
commands (1,1,0) where the source had (0,2,0).

Two paused editor reloads confirmed why the last two troops could not
stay on their original tiles. Crusader restored the rock obstruction
after the flags were cleared. With a northwest height drop of 17 the
tiles stayed impassable. Reducing it to 16 cleared both, but changed
13 path records and opened two diagonals blocked in the source. The
converter preserves the heights and reports the displaced troops.
The archer's original tile is a solid corner of Crusader's larger tower.

The assigned engineers had emerged by tick 402 and retained their
catapult links through tick 4,002. Uninterrupted play and a new process
resuming at tick 402 matched on all sampled gameplay fields at ticks
403, 722 and 1,002. Movement and orders differed at tick 1,402 and the
lord's health differed at tick 4,002. These observations cover 15 saves.
No campaign victory or deterministic replay is established for this map.

### Wooden tower access

On single-player invasions the converter looks for two specific wooden
stair runs below a type 74 tower. It requires the original archer
complement and owner, a connected original exit, an isolated Crusader
deck and clear replacement steps. It keeps the tower anchor, reuses
the source heights and turns the upper step into a wooden landing.
A shared route, a blocked replacement step or an unsupported layout
skips the site.

The larger Crusader tower can cover the next-to-last step of a bent
stair. If exactly two friendly archers shared that step and the original
deck was empty, the converter checks for two free adjacent deck cells
on the same tower. It reserves one for each archer before placing units.
The `tower` field in `battlement_moves` identifies the anchor. Both
archers must appear on their requested cells in the editor save before
the stair repair can proceed. Other occupied stairs stay excluded.

Crusader computes paths and regions in a paused editor save. The converter
checks reciprocal steps from deck to original ground exit, preserved
walkability, unchanged ground regions apart from the joined islands, and
the same actors, buildings and scenario as a paired unedited save. The
new save must survive another reload. `tower_access` lists candidate
anchors in SH1 coordinates, towers restored and total stair cells including
landings. `unverified_decks` lists requested pairs for which the saved
roster or route could not be confirmed. If a comparison fails, `held`
explains why the stair edit was discarded. Units already placed by the
editor can then remain on an isolated deck. A missing report means no
eligible trial ran.

Fresh editor conversions and reloads restored three sites on mission7,
two on mission41 and one each on Mission64 and Mission75. On mission41
both repaired decks reached every surviving original exit in six to
eight steps. No walkable cell disappeared and no connected component
split. A third deck stayed isolated because an archer occupied a stair.
Its surrounding five-by-five area remained unchanged in all ten mapped
layers. Only mission7 has a live movement test for these stairs.

On The Vipers Nest, the enlarged tower at (223,281) covered both archers
at (223,283). The old conversion retained 79 of player three's 80
archers. The new conversion retained all 80, with the pair at (223,282)
and (224,283). The editor's no-edit save cleared bit 16 on 56 tiles
along complete leading edges of other towers, including platforms with
and without the land bit. The stair check accepts that transition from
0x810 to 0x800 only on those complete edges in the no-edit comparison.

Both deck occupants retained their distinct identities, full health,
group membership and original orders in the final map, an editor reload
and 12 gameplay saves. Each had reciprocal paths over the five stair
cells to an original ground exit at (224,284). The gameplay checks ran
through step 1,001, including a separate process resuming at step 30.
The player-three archers remained on duty. Walking the route in this
scenario and completing its objectives remain unverified.

### Adjacent gatehouses

The editor placed small stone gates in both orientations. It placed no
wooden gates. A centered five-by-five gate would erase part of the
fortifications in all 89 wooden gate sites examined across 34 source
maps. The initial clearance check found at least one possible adjacent
site for 34 gates on 19 maps. This count precedes the remaining checks.

For a single-player invasion, the converter tests a shift along the
passage between two surviving same-owner wooden towers. It requires
an unoccupied original gate and exactly one clear side with connected
approaches. A route around the blocked footprint in the surrounding
21-by-21 area rules it out. This local check cannot rule out distant
detours. Occupied gate roofs, ambiguous or overlapping sites and
unrecognized states are skipped.

The native editor activates the new gate and rebuilds paths and regions.
The converter preserves the original units, groups and other building
records. An affected tower access point can move to an adjacent clear
tile connected to the original point. Paired unedited saves and a second
reload check health, ownership, facing, closure, ground entrances, nearby
terrain, region changes and the original scenario. Failed trials leave
the previous map intact.

Read `wooden_gates.placed` and `skipped` in SH1 coordinates. The building
comparison still counts each substitution as a missing 47 and an extra 46.
Mission7 accepted two east-west gates for player one. Mission75 accepted
one north-south gate for player three. The second site on Mission75 had
no eligible approach. The change affects appearance, collision, access
to adjacent roofs and potentially combat. The western gate on mission7
joins two tower roofs. The eastern one leaves them separate.

### Gate health

In the original campaign, all four intact legacy small stone gates
tested on mission9, mission17 and mission19 started at 1,000/1,000
despite storing 2,000/2,000 in the map. Crusader already uses
1,000/1,000 for these gates. The converter leaves the matched native
records alone and lists them under `stone_gates.normalized`. A large
gate on mission20 retained 2,000/2,000. The damaged small gate on
mission7 retained 1,999/2,000.

Only intact wooden substitutes need an extra point on the cap.
The native editor changed a 200/200 substitute to 1,000/1,000.
The western substitute on mission7 starts closed at 30/200.
The eastern one starts open at 200/201.

For an existing stone gate the separate `stone_gates` report lists
the original and placed health. This pass requires a unique match on
site, kind, owner and orientation, matching closure and an undamaged
native gate. The paired save and reload must preserve every other
building and unit byte. It does not correct a different closure state.
The converter keeps the tested input with the HP fields changed so
that unrelated first-load changes stay out of the output. Fresh editor
loads and saves retained 1,999/2,000 on mission7, 1,000/1,000 on
mission9 and both mission19 gates, and 1,986/2,000 on mission21.

### Lord health

The original military missions 7, 9, 14, 16, 17, 19 and 20 all
started with one authored player-one lord at 50,000/50,000.
Crusader generated a 150,000/150,000 lord. On mission9 both the
editor and gameplay reset an equal 50,000/50,000 pair to 150,000.
A cap of 50,001 preserved the 50,000 starting HP through two editor
reloads, game start and battle saves. A separate controlled replay
changed only the two health fields. At step 13,600 the original
conversion had 102,220 HP left and the trial had 2,220.

For single-player invasions the converter checks for one matching
player-one keep, one active lord in each table, valid location and
identity, the exact starting health pairs above and no bound crew.
It compares a paused control save with the edit, then reloads again.
The `lord_health` report gives both locations and the original, native
and placed health. Only the validated actor with that identity,
location and pair is excluded from the injury count. An independent
raw read still counts the one-point gap as damage.

Fresh conversions of missions 7, 9 and 19 passed the editor checks.
The health adjustment leaves the Crusader lord at his native location.
For example, the revised mission9 placed him at (163, 189) in source
coordinates instead of (177, 200). Neither his initial position nor
later movement is guaranteed. Multiple lords, such as those on
mission13, receive no adjustment.

On mission9 and mission19 the original lord was already walking on the
first simulation step. By step 30 he had moved from (177,200) to
(177,201) and from (219,166) to (217,166) respectively in SH1 coordinates.
The converted lords started at (363,389) and (403,362) in Crusader.
Their intended starts at (377,400) and (419,366) were unoccupied,
with matching heights and connected paths of 16 and 22 steps.

In both the editor and play, the native controls reported one selected
unit but the lord did not take the requested destination. On mission9
an archer reached the same tile in both modes. The stationary check
below cannot establish the starting position or route of a moving lord.

#### The starting post in military mission7

On the original mission7 the lord starts at (257,150) in SH1, on the
keep at (457,350) in Crusader. The editor generates him with the keep.
He can wander off while the editor places hundreds of trees and troops.
One previous conversion saved him three tiles south of his post.

The converter keeps building placement live, pauses while planting
and lets the deer spread out before deploying either army. It samples
up to 12 native saves to find the same living lord at rest. The keep,
height, exact position within the tile, destination, occupancy and
movement state must agree. The converter places the army while paused
and runs three activation ticks. The last two let Crusader finish
updating the catapult before the crew check. No lord records are moved.

If the lord misses the window or leaves during deployment, the converter
discards the trial and repeats ordinary placement from the staged map.
Check `lord_deployment.stationed` and any `held` reason. This sequence
applies only to the original mission7. Moving lords on other maps still
need separate controls.

Two fresh conversions and editor reloads retained the post, the starting
50,000 HP, both assigned engineers and the 20 restored formations. Each
had 19 deer on distinct tiles. Relative to the earlier conversion, the
other 140 military placements, terrain heights, paths, building sites,
starting balances and 16 scenario sections matched.

The lord was still at the post with 50,000 HP in all 15 sampled saves
through tick 4,002, including a fresh process loading tick 402. The
sampled army records matched through tick 1,402 and differed by 2,502.
Without orders, uninterrupted play lost at tick 8,601. Loading tick 402
lost at 6,802. Loading tick 4,002 from the direct and resumed paths
lost at 5,452 and 6,052 respectively. All four runs returned defeat
and the same two lord-death counters. A matching starting position
does not guarantee identical combat after loading.

A second test built a market, barracks and wall and paid for 21 recruits
using ordinary player orders. It split at tick 54,001. The next tick in
the running simulation and in a fresh process loading the save matched
on the observed armies, sites, inventory, gate paths, clock and events.
At tick 67,501 one inventory balance differed. Both branches still had
the same armies, active sites and event flags.

After loading each of those two later saves, the first destination
affected the result. A stop on the gate left all 16 archers inside with
both exits closed and six enemies alive at tick 81,014. Sending them
directly west let two through and won at tick 80,601 on both branches.
A stop in the yard first let seven through and won at ticks 77,001
and 77,051. The four wins each had one native victory result, event 1
and condition 8 set, no enemies and the lord alive at 46,300 HP.
These are native simulation results. The [full-game campaign test](#full-game-victory-in-mission7)
uses its own profile and records the actual victory and next mission.

Another test saved while the archers were moving. At simulation step
76,172 the player ordered the group to (347,365) and saved at 76,250.
A fresh process loaded that save without issuing the order again.
The next observation matched uninterrupted play. All seven western
archers finished on the same individual tiles on both paths. The runs
won at steps 77,021 and 77,050. Omitting that last order from the
earlier checkpoint also won at 77,021, but all seven stayed where
they started. The result alone would have missed a lost order.

#### Lord created after settlement

The original mission8 map contains no lord. The original campaign
still had none after 30 steps. At step 730, after settlement, both
the campaign and standalone simulation had a player-one lord at
50,000/50,000. His positions differed. The converter recognizes this
specific map by its full file digest and counts one expected lord.
It records `generated_after_settlement` and a null source position.
The same keep, Crusader actor and health checks apply. Other maps
without an authored lord remain unchanged.

The prepared mission8 retained the adjustment through both editor
loads, settlement, production and the arrival of all 40 reinforcements.
All ten structures and 25 wall owners matched. In Crusader the lord
was already present at step 30. His spawn time still differs.

### Closed stone gates

Before the health pass, `gate_closures` checks explicit closures on
intact 1,000 HP small stone gates in single-player invasions. It requires
a unique match on site, owner and facing, and checks the footprint,
roof, occupants and ground approaches. The paired save must update
both native state fields and close both ends of the passage in both
directions. Roof paths, regions and unrelated records must stay intact.

Three of 121 stone gates on 80 single-player invasion maps had an
explicit closure.
Fresh conversions restored player five's gate at (167,242) on mission21
and the gate at (343,238) on The Gauntlet, including its six rooftop
occupants. Mission67 at (153,156) remains open. A mission marker sits on
that gate. Closing it keeps the marker coordinates intact but clears two
lists of 50 edge locations in section 1096. In two successive cycles
the editor reproduced the same closed data and restored the open data
byte for byte on reopening. A paired gameplay test issued identical
orders with the gate initially open in one run and closed in the other.
Both passages in the closed gate were open at the tick 72 observation. No
player-one soldier came closer than 77 cells to any marker through
tick 13,800, so the effect on arrivals remains unresolved.

### Damaged stone towers

For single-player invasions, `stone_towers` reports damage restored on
player one's types 76 and 77. The source and native towers must be
unique at the same site and agree on owner, shape, footprint, logic
and maximum HP. The footprint must be unoccupied and free of markers.
The native tower must be at full health. The pass changes only current
HP and checks a paired editor reload against a no-edit control. It
leaves different maxima, ruins and occupied towers alone.

On The Gauntlet, five towers previously gained 2,950 HP in total.
The two large towers now keep 430 and 1,290 of 1,600 HP. The other
three keep 830, 1,120 and 180 of 1,200 HP. All 24 stone towers
matched the original sites, owners, types and health after the editor
reload, placement of the granary and a new process loading the February
1066 save. The calendar reached March at saved tick 2,318. This does
not resolve the map's other missing structures and units.

### Destroyed towers

In a single-player invasion, the converter can substitute neutral
castle ruins for player one's destroyed towers of types 87, 88 and 89.
The source must have zero current and maximum health, the original
castle image and a completely blocked square of the expected size.
The editor places these ruins on flat ground before raising the terrain.
Tools 438 to 440 create neutral type 39. The apparent tower tools 116
to 118 created nothing in the flat-ground or intact-tower controls.

On mission17, 35 sites matched by mapped type. Three substitutions
kept the original castle sheet and frames, with sides of four, five
and six tiles. The exact type and owner comparisons still show the
differences. The editor reload matched all 77 blocked tiles and all
72 neighbouring path bytes against the source. The converter also
retained the 561 wall cells, 25 troop orders and 13 stocked sites.
The keep generated the lord at (372,367), four cells south and two
west of his authored position after the map offset. His position
survived the editor reload. Seven gameplay saves, including a fresh
process loading the market save, retained all three ruins and their
blocked footprints. This checks stored image references and collision.
Visual review and the full mission outcome remain open.

### Stored goods and player balances

On single-player invasion maps, `stored_goods` reports accepted players,
individual store sites in SH1 coordinates and reasons for skipped players.
An owner needs empty Crusader stores and an empty ledger. All source
stacks must have a unique matching site, owner, kind and yard quarter.
The converter checks these links again on an unedited save and compares
the entire edited records after two native saves. A failed comparison
keeps the previous conversion.

The sum in the yards, granary and armoury must match the owner's
spendable goods. [Opening gold](#opening-gold) has its own rules. A local quarry
pile counts separately and follows its own quarry's native link. Only
observed pairs of SH1 and Crusader positions relative to the same quarry
are accepted. The converter skips player one's physical stores if
a separate scenario instruction includes any physical goods. A
cash-only opening with no stocked sites is covered below. Missing balances,
unsupported stack sizes, partial matches and occupied destinations
also leave the owner's inventory unchanged.

On mission21, player five retained 18 stocked sites and 1,000 gold.
The quarry's pile moved from (154,227) to (154,225) with 45 local
stone. Only the 240 stone in the yards was in the spendable balance.
The placement report still counts the shifted pile as a missing site
and an extra site.

An armoury can have goods while its total, capacity and local good
are all zero. The converter preserves that triple for up to 50 items
when the individual counts match the owner's ledger. On mission17 the
editor preserved the empty fields, and Crusader populated them at play
start. A comparison with a prefilled summary gave the same result.
That earlier conversion restored 13 stocked sites. Selling five each of
goods 20 and 24 left five of each and raised gold from 400 to 640.
A fresh game process loaded those balances and quantities. The same
sales and reload passed with the [three castle ruins](#destroyed-towers).
Mission20 still has over-capacity
armouries and inconsistent totals. Its inventory remains excluded.
The earlier mission17 test used 400 stored gold. The original game
starts with an override of 1,000.

In an offline comparison against earlier conversions, 47 of 80
single-player invasions had populated stores. Before support for empty
armoury summaries, 23 of 50 owners met the initial checks for 158
sites across 21 maps. Of the others, 25 had separate starting-goods
instructions and two had inconsistent or blank armoury fields.
These counts measure eligibility before editor verification.
On The Gauntlet the native editor retained both
player-five piles. One stayed at (209,372) with 15 local stone and the
other moved from (199,375) to (200,375) with eight.

### Opening gold

The original game can replace the stored gold when starting a mission.
In the 19,752-byte SH1 section 1023, byte offset 3,520 holds a 16-bit
amount followed by a 16-bit switch. On copies of mission9 the original
engine used 736 or zero when the amount alone changed. With the switch
off it used the stored 500, and with the switch on it used 650. Changing
the preceding two words independently did not affect the result.
The campaign and standalone openings agreed. All eight source ledgers
showed the override, including unused slots.

In single-player invasions the converter applies a nonnegative amount
with switch 1 to verified stocked owners. Crusader's section 1023 stays
untouched. The `opening_gold` report lists the amount and matched owners.
The per-owner `gold_override` shows the stored and applied amounts.

Player one can also have a positive override before placing any stores.
For this case the source must have a readable, nonnegative ledger and
an empty or goods-only instruction in section 1058. The target must
have an empty player-one balance, no populated player-one storage and
exactly the same instruction. Only player one's gold word is written.
The native editor must preserve the change, the other balances and
the original instruction through a paused save and another reload.

The `untransferred_goods` field records any other ledger entries with
no matching physical stock. The converter leaves those out. A goods
grant still runs on the native schedule. In mission 11, Stronghold
showed 50 stone at step 31, zero after placing the keep and granary
at the step 401 check, and 20 at step 721 as the grant arrived.
Adding the initial 50 to the grant would give the player too much stone.

The following comparisons used native game logic. Each old conversion
started with zero gold. A private control changed only the gold word,
then a fresh conversion went through the full editor. Each new opening
and its save loaded in a separate process showed the amount in the
original game. The sampled live balance and saved ledger agreed through
step 1,001. At the matched observations after reloading, each pair
also agreed on dates, the 24 player-one balances and the stored
event and condition tables. These checks cover the opening only.

| Map | Stronghold opening gold | Crusader opening gold after conversion | Reload from step |
|---|---:|---:|---:|
| Mission 10 | 700 | 700 | 30 |
| Mission 11 | 700 | 700 | 401 |
| Mission 12 | 1,000 | 1,000 | 30 |
| Mission 21 | 1,000 | 1,000 | 30 |
| The Vipers Nest | 750 | 750 | 30 |
| The Fat Pig (oink, oink) | 500 | 500 | 30 |
| User Created Map - Revenge | 2,000 | 2,000 | 30 |

Mission 11 used normal keep and granary placement before saving. At
step 1,001 both games had 20 stone and 50 meat, with 96 wood in
Stronghold and 91 in Crusader. On mission 21, Stronghold still showed
45 stone for player one. Crusader showed zero. The source has no
matching player-one store. This is separate from the 45 local stone
at player five's quarry. Other missions with stocked stores and mixed
grants still require their own checks.

In mission 21 the 45 stone affects game logic even without a player-one
store. In both original campaign and standalone play, the native wall
tool accepted an eight-tile line at (301,155) through (308,155).
The wall count rose from 566 to 574 and the balance stayed at 45,
including after a fresh process loaded the save. Removing only that
balance on a private source copy prevented tool selection. Crusader
refused it on the unmodified conversion too.

A private Crusader control with only that balance restored kept 45
through step 1,451 without building, including across reload. Tool
selection succeeded. The first placement press cleared the balance
and placed zero tiles, both at step 36 and in a delayed trial at step
407. Player five still had 240 spendable stone. The converter continues
to report player one's 45 as `untransferred_goods`. Preserving the
visible number alone would lose it on use. These are direct game-logic
tests. They do not establish which tools the interactive menu exposes.

An independent comparison of all seven maps against Stronghold's
building records matched all 43 stocked sites on both the final map and
the additional editor save. For piles it compared the link to the
owning quarry. Mission 12 also illustrates a separate placement limit.
Two editor conversions created 126 and 129 of the original 137 deer,
and seven and eight predators from nine original animals. Neither
conversion reproduced the full wildlife population.

The revised mission7 started with 400 gold and mission9 with 650.
Both retained the opening gold through 1,001 native steps. A new
process loaded the mission9 save from step 30 with 650. The economies
are still different. For example, after 30 steps in mission9 the
original had 98 meat left while Crusader had 99.

Mission19 has a different opening. The switch is off, the player has
524 gold and section 1058 grants 1,000 more. With no other starting
goods in that instruction, the converter restores the starting
balance and lets the game pay the grant. It checks the same gold-only
instruction in the converted map and the control save. The amount
must be between 1 and 10,000 with no ledger overflow. It appears as
`scenario_gold_pending`. A gold grant combined with physical goods
or a simultaneous opening override remains unsupported for player one.

All 16 populated stores survived the mission19 conversion. The editor
created the quarry's linked pile at (172, 243) instead of (172, 244).
Both kept its 14 local stone separate from 195 spendable stone. At
step 30 the original held 604 gold and Crusader held 594. At steps
401, 721 and 1,001 both held 1,434, 1,514 and 1,524 respectively.
Reloading the Crusader save from step 30 in a new process also settled
at 1,524 after 1,001 further steps. The intermediate payment schedule
differs. A control conversion without the initial inventory held only
990 gold and zero local stone at step 721.

### Assigned engineers

The converter restores an isolated player-one ram with four linked
engineers when there are exactly four indoor engineers, none outdoors,
and no side reversal. It checks source membership in both directions
and asks Crusader to create the engineers at their original locations.
It uses only the new local and global IDs, confirms a single new group
and checks the saved links, occupancy, orders and original roster.
The `assigned_engineers` report lists the indoor count and the number
restored. When any are missing, `unrestored` gives the difference.

The exact military mission7 original has a different arrangement.
The player-two catapult points to two engineers at (151, 164). They
have no reciprocal reference. Two outdoor engineers already share that
tile. Creating the missing pair next to them merged the groups and
changed their orders in a native control.

For this source hash only, the editor allocates two independent groups
on separate empty tiles. The converter takes just the new actor and
group records, checks both identity references and restores the two
assigned positions using the outdoor pair's matching coordinates. It
retains the editor's new identity counter. Player counters must match a
no-placement activation except for three player-two counts increasing
by two. The original ground index, orders, simulation tick and all
existing building records stay intact. Two paused editor reloads must
retain the records before the map can replace the prior result. Check
`forward_pair.held` for a rejected placement. Older campaign manifests
and profiles remain bound to their original maps.

Before the [formation repair](#mission7-formations), one fresh
conversion accounted for all 141 military actors. The
before-and-after comparison within that conversion found changes only
in the units, groups, group mirror, three player counters and next
identity. Native IDs can vary between independent conversions. The
engine, two assigned engineers and two outdoor engineers retained their
identities and group links in 11 saved snapshots, including a new
process resumed from tick 402. At ticks 403, 722 and 1,002 the sampled
fields matched uninterrupted play. At 1,402 the engine state and outdoor
movement differed. The assigned engineers remained inside. In SH1 they
had emerged by the earlier 721-step observation. This verifies the
initial placement and saved links only. The order comparison still
reported 35 changed, four missing and three extra entries. No full-game
victory has been verified on this new map. The three native processes
had no playback session in 1,105 samples across four output devices.

For single-player sieges and invasions the converter checks two-person
crews on tower engines of kinds 41 and 61. Both engineers must have
unique identities and reciprocal links to the same engine. On a siege
assault, player one's garrison follows the castle to player two. On an
invasion each crew retains its original controller. The engine and both
engineers must share a type 77 or 78 tower belonging to that controller
in SH1. Crusader must place the same tower type with the same owner and
the engine at its centre. A mixed-owner tower or an incomplete crew
is ineligible for this invasion pass.

Occupied seats and seats near an outdoor engineer group of the same
player can use another free cell on that tower. Each `tower_crews` entry
identifies the engine, `source_player`, original seats and accepted
positions in SH1 coordinates. A null `placed` means the pair was skipped.
An unexpected group merge or a new group belonging to another player
rejects the entire tower pass and retains the previous map. Before
replacing it the converter rechecks tower ownership and seat locations,
the actors' group references, the new groups' owners, the scenario
sections and the mission marker table. Check `assigned_engineers` for
unmatched workers outside these eligible pairs.

In the original The Vipers Nest, player three had three fully staffed
towers at (36,219), (86,219) and (86,157) after 1,001 simulation steps.
The previous Crusader conversion had the same three engines with empty
crews. In Mission21 three of player five's tower engines had complete
pairs at that point. The other four recorded two members against five
expected.

Fresh conversions restored all six assigned engineers on The Vipers
Nest and six of 38 on mission21. All three pairs on The Vipers Nest
kept their original cells. On mission21 the pair at (159,266) moved
from (159,264) and (158,264) to (161,264) and (161,265) on the same
tower. The other two pairs kept their cells. For each map an independent
reader checked the original, the editor output, a second editor save,
seven gameplay saves through step 1,001 and five more after reloading
step 30 in a new process. All six pairs kept their controller, tower,
engine and group links. The Vipers Nest also retained both archers
on its wooden tower and a connected path down all five steps.

Of the 32 missing assignments on mission21, eight belong to the four
partial towers and two point at slot 31, a type 28 actor with no
reciprocal crew entries. The other 22 belong to player one's mobile
groups. The two rams each have four linked members, but the map also
contains outdoor engineers and other crews. It does not qualify for
the isolated ram pass.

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

An earlier mission53 conversion reached the castle and saved before
transfer. Both uninterrupted play and a fresh worker loading that
checkpoint transferred the keep at (383,357) from player 3 to player 1,
changed the marker at (386,363) from state 3 to 1 and granted 100 wood.
The clock advanced from February to April 1156. The resumed run also
placed a granary at (377,363) for five wood. Both post-transfer saves
retained the new owner and marker. A further reload advanced through
June with the granary and 95 wood intact. The direct run kept the troop
selection active, so the granary prompt alone cannot establish transfer.

From the June save, 145 living attackers were observed in October at
tick 14,717. A passive defense lost at tick 19,717. Independent processes
loading before the invasion (13,917) and during it (14,717) reached the
same defeat tick, with event 5 fired and the lord dead. Ten paired saves
agreed on the sampled world records, objective counters and inventory.
Some terminal command metadata differed. The native result code was 2
in all three runs.

A separate defense spent 1,100 of the starting 2,000 gold on equipment
and recruiting 20 crossbowmen and 10 archers. All 30 new identities were
within four tiles of the keep at tick 15,917. Play and a cold reload from
that save both lost at tick 20,517. Another defense with 29 new
crossbowmen placed 120 wall cells for 60 stone and lasted to tick 22,217.
The capture counter persisted through the loss. The clearance objective
remained unmet.

The successful defense recruited 29 crossbowmen, sold ten spare suits of
iron armor for 300 gold, bought 20 stone for 280 gold and used 80 stone
for 160 wall cells. Three rows ran from X 370 to 409 at Y 372 through
374. Two shorter rows ran from X 390 to 409 at Y 370 and 371. The saved
terrain confirmed every cell. All coordinates here are Crusader tiles.

Five native simulation runs returned victory at tick 23,667 with 300
lord health remaining and no living invaders. One played from June
without another load, two began at tick 15,917 before trading and the
others loaded at 18,317 and 21,917. Event 3 fired with condition 24
equal to 2 and condition 31 equal to 1. The game returned result code 1.
This verifies a playable route through the converted scenario. It does
not verify campaign progress in the Unity client.

Loading the post-construction save at tick 16,280 instead produced two
defeats at tick 21,930. At 17,117 the paired saves differed in two actor
identities. At 19,217 there were also differences in positions and
health. The event rows, condition results and marker still matched.
The losses retained capture, recorded the lord's death in event 5 and
never recorded clearance.

A further control recorded every calendar transition. The same battle
entered December 1156 at raw tick 16,317. After construction the
uninterrupted control and four new processes issued no more orders.

| Save loaded | January 1157 began | Native outcome | Surviving lord HP |
| --- | ---: | --- | ---: |
| No further reload | 17,117 | Victory at 23,667 | 300 |
| 16,280, after construction | 17,280 | Defeat at 21,930 | 0 |
| 16,316, one tick before December | 17,316 | Defeat at 21,766 | 0 |
| 16,317, first tick of December | 17,117 | Victory at 23,667 | 300 |
| 16,318, second tick of December | 17,118 | Victory at 23,668 | 26,800 |

At the December boundary all seven shared samples matched the control,
including objectives, dates, actor identities, positions and health.
The adjacent saves gave different results. For reproducible comparisons
record the checkpoint tick and the next month transition. The observed
delays resemble the [unconverted Crusader control](#reloading-a-repeating-event-in-mission6).
This experiment cannot establish what caused the later combat differences.

A fresh conversion and the earlier map both passed the
[five-order opening check](#check-the-siege-and-handover-in-mission53).
The generated enemy lord began one tile away in each axis on the new
conversion. The last order selected 36 survivors on the new map and 43
on the earlier one. Both gates were gone at raw tick 4,887 and both
pre-transfer saves were made at 6,001.

Two further runs played the fresh conversion from the start through
the native result without reloading. Both recruited 29 crossbowmen and
built the 160 wall cells described above. Advancing after the breach
won at tick 22,201 with 32 defenders, 99,600 lord health and no surviving
invaders. Waiting for another ram order before advancing lost at 22,151.
The victory and defeat each fired the corresponding objective and
returned the matching result code.

New processes loading the winning defense at 17,001 and 20,601 repeated
the victory at the same tick. The 32 defenders matched by identity,
position and health. Other actors differed, including two additional
unowned actors in each reload. Loading the losing defense at 18,601
repeated the defeat. All three terminal inventories and objective
counters matched their respective uninterrupted runs. These checks
exercise scenario play only. Campaign credit remains a separate test.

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
[mission53 test](#check-the-siege-and-handover-in-mission53) also verified the handover.

Four sieges were won by their own garrison in this no-orders batch. The
separate mission1 test above exercises player production. Visual review in
the running game remains open.


### Formats that differ

The measured rules live next to the code that uses them, in
`sh1de_scenario_transport.py` and `sh1de_convert_map.py`. These cost the most time:

- Target cell = source cell + 200 on both axes, at every map size.
- Crusader expands 17 invasion slots to 33. Both editors put type 59
  in slot 11 and type 58 in slot 12, counting from zero. Stronghold's
  starting roster in section 1067 puts 58 before 59. When generating a
  defence invasion, translate the six fields to slots 9, 10, 12, 11, 13
  and 15. Authored invasion rows and the assault roster keep their order.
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

### One profile across the first two missions

A separate campaign used the same converted mission1 and mission2
files as the 21-map route. The authoring tool put them in that order
in a new manifest. The test started with an empty profile directory
outside the campaign inputs. Each launch used a separate Crusader
process and the same directory. No progress or binding was copied
between attempts.

In mission1, seven construction orders and the native victory left
46 wood and 23 meat. Reopening the profile showed one mission1 credit
and selected the verified mission2 file. The second process started
mission2 from that selection. Nine buildings and twelve trades later,
the native save held 21 wood, 10 stone, 41 meat and 20 gold at tick
24,427 in August 1070. The enclosure was still open. An independent
readback checked the stock, enclosure, nine event records and campaign
binding. Only mission1 had earned credit at the time of the save.

Both processes ran on a private desktop. The monitor found no game
windows on the interactive desktop and measured zero peak across
7,196 game-process audio samples. These results cover the two specific
conversions and do not establish completion of the 21-map route.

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

### Victory after a defeat and a saved retry

A separate run resumed a copy of the tick 420 retry described above.
The first observation was tick 426 with 45 wood and 45 meat. After
construction, trading, hiring five archers and patrolling, the game
reported victory. The campaign retired that attempt and credited
mission3 exactly once. A new process used Continue with the resulting
three-win profile, opened the mission4 briefing and advanced from tick
2 to 302. The outcome was still undecided and the profile stayed
byte-identical. Both processes ran without interactive desktop windows
and recorded zero peak over 3,450 process audio samples. This exercises
launcher Continue and save loading. It does not test in-game Restart.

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
devices measured zero peak.

### Full-game victory in mission6

A fresh private test process started with a copy of the verified
five-win profile. It opened the ordinary briefing and continued on
the same frozen map used for the [native trials](#native-simulation-of-mission6).
The settlement placed 20 buildings and paid for 42 archers over four
recruitment periods. The checks observed each bow debit and the new
soldier's identity. The garrison reached 21, 28, 34 and 34 before
the four attacks. Seven replacements were needed before the final
attack in this run.

All 233 scheduled soldiers appeared. Samples recorded one, two, two
and two distinct catapults respectively. The last observation had no
enemies, 22 archers and the original lord at 150,000 health. Crusader
reported victory at tick 66,403. The attempt retired. Reopening the
profile showed exactly mission1 through mission6 in order and selected
the hash-verified mission7.

The game ran for 790 seconds on a private desktop. The runner detected
no game windows on the interactive desktop. Unity confirmed a muted
listener before scheduling. Across four playback devices the game
process had an active audio session in 12,879 of 12,927 samples.
All samples measured zero peak. The runner verified settings, map and
save listings and the private plugin rollback. This exercise used a
private campaign driver and the shared startup audio check. It does
not verify an interactive launch, editor sound or other applications.
This profile still needs credits for missions 7 through 21.

### Full-game victory in mission7

The two-map test starts with the revised
[mission7 deployment](#the-starting-post-in-military-mission7) and
continues to the prepared mission8. It uses a fresh profile because
the 21-map campaign above names a different mission7 file. Replacing
one map would invalidate that campaign's fingerprint.

The game opened the briefing with the original lord at (457,350)
and 50,000 HP. The player built five structures and a wall, paid for
22 archers and issued 18 movement orders. Both dated invasions arrived.
At tick 67,502 all 15 surviving archers were east of the gate. The
player sent them through the yard at (442,354) toward (423,349).
By 71,036 the same 15 identities had all crossed west of x 434.

At 74,088 the roster showed no enemies, 15 archers, nine spearmen and
the lord at 30,060 HP. At 74,103 Crusader reported victory. The attempt
retired. Reopening the profile showed exactly one credit for mission7
and selected the verified mission8 map. All 219 in-game checks passed.
The process monitor started before the game was allowed to execute.
All 15,200 samples across four devices measured zero peak. The runner
found no windows on the interactive desktop and verified restoration.

A new process then reopened the same profile and entered mission8
through the normal briefing. The game advanced from tick 2 to 302.
All 15 checks passed. No order or outcome occurred. The profile and
save binding remained byte-identical, with only mission7 credited.
The runner verified restoration, no interactive windows and zero
peak in 997 process playback samples.

### Full-game victory in mission8

A separate two-map profile starts at mission8 and ends at mission9.
The original attempt [saved during the invasion](#saving-during-the-final-mission8-invasion)
and then lost. A new Crusader process opened that save with a copy
of the uncredited binding. The runtime admitted a new attempt and
reported `AlreadySpent` exactly once. At native tick 56,226 all 25
event rows matched the save. The ledger held seven barrels and zero
gold. The 136 attackers, 30 archers, 23 spearmen and lord at 50,000 HP
were still present. No delivery or automatic march occurred.

The player selected the same 30 archers and ordered them to (354,422).
The recorded press and release occurred at 56,534 and 56,536. At
62,004 the roster contained 15 archers, six spearmen, a lord with
31,720 HP and no enemies. Inventory had risen to eight barrels. At
62,019 Crusader reported victory and retired the attempt. The profile
reopened with one mission8 credit and selected mission9. All 30
in-game checks passed. The game process measured zero peak in 2,221
samples across four playback devices. The runner detected no windows
on the interactive desktop.

Another process reopened the earned profile, entered mission9 through
the normal briefing and ran from tick 2 to 302. All 15 checks passed.
The binding and single mission8 credit stayed byte-identical. There
were no orders, no terminal outcome and no credit for starting
mission9. All 956 game process samples measured zero peak and no
windows appeared on the interactive desktop.

Both processes passed the settings and file restoration checks.
The [separate mission9 attempt](#full-game-defeat-in-mission9)
confirmed that a defeat preserved the earned credit.

The separate profiles prove individual campaign transitions. A single
playthrough of the complete 21-map route remains unverified.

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
