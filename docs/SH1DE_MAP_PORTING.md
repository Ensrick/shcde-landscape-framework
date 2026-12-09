# Porting SH1:DE maps and scenarios

The content importer retains original maps as local source files. A playable
conversion needs a Crusader-format file that preserves the map's geometry,
initial state and applicable mission rules.

## Container evidence

The six-block outer framing is shared by the local files inspected. The inner
section families and record layouts differ.

| Local examples | File magic | Directory bytes | Version |
| --- | --- | --- | --- |
| SH1:DE custom and campaign samples | `FFFFFFFF` | 2036 | 152, 154, 155, 158, 201 |
| Crusader:DE standalone examples | `FFFFFFFE` | 3036 or 4036 | 220, 224, 227, 236 |

All 173 inventoried headers pass this directory family; version 201 has distinct later section IDs whose record layouts remain unverified.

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

## Verify each conversion layer

1. Use two authored editor maps to establish source and target coordinates, map
   size, height, terrain IDs, resources, and placements. Map decoded sections
   to that verified representation, then write a separate Crusader map. Open it
   in Crusader's editor, save it and reopen it. Compare values at the same
   coordinates before and after.
2. Add scenario state from a controlled SH1 authoring fixture. Check starting
   goods and availability, ownership, invasion and timed events, and both
   victory and defeat. Save and reopen on either side of a one-shot action to
   prove event state persists. Reject unsupported records with their native IDs.
3. Verify two converted missions with explicit campaign order and progression.
   Check launch, failure, retry, completion, unlock and resume. Crusader's
   native Trail Maker covers skirmish trails. Scripted campaign progression
   needs a verified runtime path. [Firefly's Trail Maker](https://fireflyworlds.com/2026/02/03/create-your-own-lord-the-winter-update-now-live/)

Distribute code, format mappings and original test fixtures. Build converted
copies locally from the player's source maps. Keep the original map and emit
separate checked outputs and reports.
