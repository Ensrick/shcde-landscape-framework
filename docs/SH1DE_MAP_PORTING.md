# Porting SH1:DE maps and scenarios

The content importer retains original maps as local source files. A playable
conversion needs a Crusader-format file that preserves the map's geometry,
initial state and applicable mission rules.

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
the upstream C decoder. [zlib blast](https://github.com/madler/zlib/tree/v1.3.1/contrib/blast)

## Transfer the verified gold objectives

The source tool transfers an invasion map's January 1066 one-shot win or
loss events when each has one gold condition. Supply a version 202 SH1 map
and a version 236 Crusader invasion template with an empty event table.
The objective dates become January 1181. The output must be a new file.

```text
python tools/sh1de_gold_objectives.py --source source.map --template crusader-template.map --output objectives.map
```

The tool rewrites sections 1062 and 1063. It converts each 188-byte source event
to a 228-byte target event and preserves event order. The template supplies
terrain, placements, and all other scenario state. An unsupported event or
nonempty template event table stops the transfer before publication.

The native editors authored a 123-gold victory and a 456-gold defeat fixture
for comparison. Crusader's native editor loaded the converted file, saved it,
and reopened the save in a fresh process with both objectives intact. The
local checks use the measured return buffer for each engine. Gameplay firing,
one-shot state during play, and full scenario conversion remain unverified.

## Verify each conversion layer

1. Use two authored editor maps to establish source and target coordinates, map
   size, height, terrain IDs, resources, and placements. Map decoded sections
   to that verified representation, then write a separate Crusader map. Open it
   in Crusader's editor, save it and reopen it. Compare values at the same
   coordinates before and after.
2. Extend the authored gold fixture to starting goods and availability,
   ownership, invasions, and timed events. Test both victory and defeat. Save
   and reopen on either side of a one-shot action to prove event state
   persists. Report unsupported records with their native IDs.
3. Verify two converted missions with explicit campaign order and progression.
   Check launch, failure, retry, completion, unlock and resume. Crusader's
   native Trail Maker covers skirmish trails. Scripted campaign progression
   needs a verified runtime path. [Firefly's Trail Maker](https://fireflyworlds.com/2026/02/03/create-your-own-lord-the-winter-update-now-live/)

Distribute code, format mappings and original test fixtures. Build converted
copies locally from the player's source maps. Keep the original map and emit
separate checked outputs and reports.
