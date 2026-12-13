# Registered terrain packs

Landscape Framework registers editor palettes before HUD creation. A palette
can opt into world painting with its own exact ground-frame mappings. The
European reference pack continues to use the player's local SH1:DE library.

## Try Moorland

Generate the original reference pack into a new directory. Keep the generated
files local.

```powershell
python tools/make_reference_grass_pack.py --out local/Moorland
```

Put the generated folder under the Landscape Framework plugin's `Packs`
directory, or call `LandscapeFrameworkApi.TryRegisterEditorPack` on the Unity
startup thread after Landscape Framework initializes and before HUD creation.
Enable editor presentation and mixed placement. The dropdown will offer
Moorland when the pack registers successfully.

Moorland replaces the flat grass frames of the grass brush. Paint flat areas
with European and Moorland using the same grass tool. Switching the palette
keeps the active terrain brush selected and affects the next stroke. Each
accepted cell draws from its recorded landscape,
with the native sprite used for frames the pack leaves unmapped.

## Format

An existing schema 1 `landscape.json` can add `world_definition_sha256`, the
lowercase SHA-256 of `world.json` in the same directory. The editor definition
still declares the palette ID, game assembly hash, imported pack folder, and
native slot, command, label and four icon states for each editor entry.

The schema 1 world definition uses the same `landscape` ID and
`native_assembly_sha256`. Its `commands` list selects ground brushes already
declared in the editor palette, such as `MAPPER_GRASS`. Each `resources` row
binds a native terrain group, frame and sprite name to a Sprite asset ID in the
pack's own `pack.json`. The audited ground groups are 2, 3, 9, 12, 55 and 60.
Use the installed game's exact binding names and frame indices. A single local
Sprite asset can supply several native frames. The asset records give its PNG
path, hash, dimensions and normalized pivot.

The loader checks each frame index against the named native sprite and checks
PNG dimensions before decode. Textures are decoded once per asset. Registered
terrain can use up to 128 MiB of decoded RGBA textures per pack and 256 MiB per
process. These budgets apply to the registered ground assets.

Prepare the declared world art before using its ground brushes. Other tools
continue to use their native behavior. Registered packs in this format provide
ground art. European's separate vegetation, structure and feature rules still
apply to European.

## Save and reload

The existing LFSP record stores stable landscape IDs at accepted cells.
Loading a map prepares the registered packs it uses. If a pack or frame is
unavailable, the cell draws its native sprite and retains its saved identity.
Reinstalling the matching pack can restore its appearance without repainting.

The offline world-load test accepts `--registered-pack <directory>` and checks
the generated frame bindings, one decode for the shared texture, and the two
landscape IDs across an LFSP round trip. The L1 editor scenario exercises the
native round trip when the Moorland fixture is installed on the test rig.
It paints two grass samples, saves a disposable map, changes a sample, and
checks both saved IDs and their resolved sprites after reopening the map.

## Editor verification

The December 8, 2026 private-desktop run `run-20261208-171427` passed all 63
Landscape Framework checks. The stock editor saved and reopened a 160-size
map. At `(399, 437)`, the European grass returned after the test repainted it
as Crusader grass. At `(411, 437)`, Moorland grass kept its identity. Both
cells used the same grass soil type, and each cell resolved the same sprite
resource before saving and after reopening.

This run covered a new editor simulation within one game process, with both
packs installed. It verified the native map round trip and sprite routing.
Independently reading the Script Extender archive embedded in the map and
decoding its LFSP payload with the production reader recovered those same
two IDs from disk. An in-memory load, save and reload with neither pack
registered reproduced the full 7,218-byte payload exactly, including both
landscape IDs and every placement record.

The isolated L1 runner also supports a fresh-process check. Its child-only
`LF_VERIFY_COLD_OPEN_SPEC` points to a schema 1 JSON file in the runner's
evidence directory. The file names the previous disposable run
(`previous_run`) and pins `previous_result_sha256`, `map_sha256` and
`moorland_present`. The test opens the pinned map through the stock editor
header and load sequence. When Moorland is absent, it checks the actual native
sprite and saves a new copy to that run's output. A later run can use that copy
with Moorland restored to test recovery.

The focused L1 brush-switch test selects grass once and paints the same cell
European, Crusader, then European. It checks the native action and subaction at
each switch and every queued stroke. Run `run-20261208-175634` passed all 18
checks, including the three accepted terrain identities.
