# Local SH1:DE asset migration and mixed landscape rocks

## Rock placement

1. Reproduce the reported sequence on a disposable map. Record the native tool,
   accepted tiles, selected and stored landscape IDs, actual routed sprites,
   and rock family readiness. Test Rocky and Boulders first. The regular game
   log captured both tools while European named rock sprites were still loading.
2. Make a European rock stroke use European art on its first visible redraw.
   Coordinate readiness for the relevant sprite family with the existing loader.
   Refresh only the affected area when a placement's saved identity changes.
3. Handle repainting the same native rock as a style change. Use observed native
   placement or a validated existing rock footprint to authorize the change.
   A palette switch alone never changes the saved landscape of any tile. A
   rejected stroke must leave the map metadata alone. Keep native geometry,
   occupancy, blending rules, and topology under the game's editor.
4. Verify the real mapper path. Place a rock from European on clear ground,
   switch to Crusader with the tool still selected, repaint the same rock
   Crusader, and repeat in reverse. Check two independent rocks, nearby soil,
   native tile state, and the stored and rendered style after a save and reopen.
   Test on the isolated rig before any regular-game update.

## Local asset migration

1. Build on the existing Landscape Framework Installer and shared local
   library. Auto-detect Steam installations, allow explicit paths, and use a
   store outside both games. Verify what the installed library already
   contains before doing another extraction.
2. Give players and mod authors a read-only inventory that distinguishes local
   resources with a usable format, source files that need conversion, and
   missing or excluded families. Report graphics, GUI, audio and voice, music,
   video, map and mission files, fonts, and other supported data. Retain
   namespaced IDs and record the source and target formats for each family.
3. Add missing readers or target adapters one family at a time, guided by that
   inventory. A native mod may reference local sprites, audio, or other
   supported files by stable ID. Compressed banks, maps, and campaigns need
   their own format and in-game acceptance tests before they are advertised as
   playable. In particular, copying a mission file does not carry over its
   objectives, triggers, or progression.
4. Keep conversion incremental and bounded. Reuse the selected library and
   its receipts. Publish a new selection only after validation, and keep
   cancellation and failed batches from replacing the active selection. Test
   with small original fixtures, then check the existing library in place.
5. Verify installer discovery and the user workflow through its packaged
   command-line entry before asking for a GUI review. Ship the tool, resource
   requirements, and mappings. Each player builds their own local library.

Firefly's published asset policy asks for express permission for projects
using its assets. A local library avoids bundling the publisher's assets in
mod downloads. Distribution decisions still need to follow the terms
applicable to the project. [Firefly's asset-use policy](https://firefly-studios.helpshift.com/hc/en/3-firefly-studios/faq/545-can-i-use-firefly-game-assets-to-make-my-own-games/)

See [installer documentation](LOCAL_INSTALLER.md) for the current workflow and
[compatibility scope](SH1_COMPATIBILITY.md) for the runtime adapters.

## Local verification on 2026-12-08

The isolated editor run passed 82 checks. It verified first placement after art
preparation, palette-only switches, and one-cell Rocky and Boulders repainting
in both directions. The palette changed while the live native layers stayed the
same during repaint. After saving and reopening a mixed map, the editor resolved
the saved palettes and displayed the matching sprites. The reload check uses the
native tile properties, height and frame families and records any raw variant
changes. The correction was built against the regular game's dependencies and
tested on the isolated rig.

The existing packaged importer detected both Steam installations. The new
inventory read the live library selection and checked its manifest chain. The
`all` profile contains 86,392 records, including graphics, audio, music, video,
maps and other source data. The inventory is a metadata check.

The WAV exporter decoded all 765 locally imported FSB5 Vorbis banks and verified
each PCM16 output, source ID, sample rate, frame count and file hash. It emitted
76,130,512 bytes of WAV data to a separate directory. The connected library
retained its original selection. The export preserved 78 sounds at 44.1 kHz and
687 at 22.05 kHz. Playback still depends on the consumer's load path. Playable
map and campaign conversion remain outside this verification.
