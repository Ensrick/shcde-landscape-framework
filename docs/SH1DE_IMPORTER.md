# SH1:DE Content Importer

The Windows importer prepares a local content library from your Steam copy of Stronghold: Definitive Edition. It reads your Stronghold Crusader: Definitive Edition installation to record which game build the library targets and to prepare the reference editor resources. Mod authors can use the library's stable asset IDs to share resource requirements with players.

## Open and import

1. Extract the entire release ZIP into a folder you can write to. Keep the executable next to its bundled runtime folder.
2. Open **SH1DEContentImporter.exe**. The app finds both Steam installations. Choose the game folders if detection finds none or more than one.
3. Choose an output store outside both games. If Landscape Framework already uses a store, choose a different one for this import.
4. Choose a graphics profile and start the import. Include source media to retain the supported audio, music, video, map, font and text files.
5. Inspect the library after the import finishes. The counts show available formats and which source files need further conversion.

The importer runs without Python, BepInEx, Script Extender or APIShared installed separately. It writes to a local store and leaves game files, mods and the connected library selection in place. An independent Landscape Framework installation is needed for mods that use its runtime APIs.

On Windows the window follows the system app color preference and honors
contrast themes. It refreshes when you return focus to it after a settings
change. Windows 11 also uses the documented dark title bar. Windows 10 keeps
its standard system frame.

## Linux and Steam Deck

Both games are listed as Playable on Steam Deck. Their Steam installations
contain the Windows game files used by Proton. The native Linux x64 importer
uses those same local files and searches standard Steam, Flatpak, and secondary
library locations. In Desktop Mode, extract the Linux archive and open
`SH1DEContentImporter` from the extracted folder. Choose the two Steam game
directories explicitly if detection is ambiguous.
[Stronghold on Steam](https://store.steampowered.com/app/2140020?curator_clanid=31463022&l=english) ·
[Crusader on Steam](https://store.steampowered.com/app/3024040/Stronghold_Crusader_Definitive_Edition/?curator_clanid=29832657)

The native x64 archive uses glibc 2.35 and requires the host's `libxcb.so.1`.
The importer verifies Linux file access and generated asset integrity.
Game-side asset loading on Steam Deck still needs a test with a Crusader mod.

### Prepare the Proton content pointer

If Landscape Framework is already installed in Crusader, the game under Proton
needs a Windows path to your native Linux store. Use the existing Crusader
Proton prefix from that Steam library when you run the command below.

```sh
./SH1DEContentImporter --headless prepare-proton-pointer \
  --store "/home/deck/Games/SH1DEContent" \
  --proton-prefix "/path/to/Steam/steamapps/compatdata/3024040/pfx" \
  --result-file proton-pointer.json
```

The command checks the prefix's existing `dosdevices/z:` link to `/` and
verifies the selected library manifests. The JSON receipt's `result.pointer`
object has the fields Landscape Framework reads from
`BepInEx/plugins/LandscapeFramework/content-library.json`. Back up any
existing connection before replacing that file with the pointer object. The
command itself leaves the games, the prefix and the selected library alone.
For layouts outside Steam's standard Crusader prefix, use `--store` to select
the library explicitly for offline checks.

## Choose content

| Profile | Output |
| --- | --- |
| All graphics | Supported sprites, textures with stored pixels and Noesis GUI resources |
| European editor | The reference European terrain and GUI resources |
| Mod requirements | Graphics named by a resource list plus the reference GUI inputs. Enable source media when the list includes non-graphics assets. |

A store contains a set of verified revisions and a `current.json` selection. Repeating an import can reuse a verified revision. The tool retains earlier requested resources in that store. The **All graphics** profile can take time and use substantial disk space. Use a separate store for a smaller trial if you already have an all-content library.

Imported original maps and campaigns are source data. Imported visual and audio files need a compatible mod or adapter to change what a player sees or hears in Crusader.

## Unattended commands

Pass `--headless` first. Use an explicit `--result-file` to capture JSON and wait for the Windows executable to finish before reading it. Its application log is separate. Select log and result paths outside the games, libraries and audio output directories. The examples assume the executable is on the current directory path.

```text
.\SH1DEContentImporter.exe --headless detect --result-file install-paths.json
.\SH1DEContentImporter.exe --headless import --store "C:/ModContent/SH1DE" --profile european --result-file import.json
.\SH1DEContentImporter.exe --headless inventory --store "C:/ModContent/SH1DE" --result-file inventory.json
```

Import accepts `--sh1-root` and `--shc-root` for explicit Steam game folders, `--profile all|european|required`, `--requirements FILE` for the required profile, `--catalog FILE` for a previously generated catalog, and `--graphics-only` to omit new source media. A cached catalog is checked against the source installation. Inventory can read a store, a specific `--library` revision or the library connected to `--shc-root`.

### Check what a mod needs

A mod's requirements file has schema `1`, provider `sh1de:graphics-v1`, and an
`assets` array of stable IDs from the imported revision's `pack/pack.json` and
`sources/pack.json`. Import with the required profile to select the listed
graphics. Source media is imported as a group when enabled.

```text
.\SH1DEContentImporter.exe --headless verify-requirements --requirements mod-assets.json --store "C:/ModContent/SH1DE" --result-file mod-check.json
```

The verifier checks the selected library, both manifests when present, and the
bytes of each requested file. It reports missing or changed files, the recorded
format and whether the source needs conversion. A successful check means the
declared files are present and intact. Playback and game compatibility depend
on the mod's adapters.

## Export embedded audio

Supply the official `vgmstream-win64.zip` for Windows x64 or
`vgmstream-linux.zip` for Linux x64 from release `r2168` to convert a supported
FSB5 Vorbis bank to PCM16 WAV. The importer checks the archive hash and the
selected source bank before launching the decoder. [Official vgmstream archive](https://github.com/vgmstream/vgmstream/releases/expanded_assets/r2168)

```text
.\SH1DEContentImporter.exe --headless export-audio --store "C:/ModContent/SH1DE" --all-banks --vgmstream-archive "C:/Tools/vgmstream-win64.zip" --out-dir "C:/ModContent/SH1Wav" --result-file export.json
```

Choose an existing, separate output directory. Batch export checks and publishes one bank at a time. Each asset ID has a directory with `audio.wav` and a provenance receipt. Repeat the command to check and reuse finished entries. To export one bank, substitute `--asset-id ID --out FILE.wav` for `--all-banks --out-dir DIRECTORY`.

WAVs retain the source sample rate and channel count. A receipt indicates whether its format matches the 44.1 kHz PCM16 reader in Script Extender. A mod still needs a playback adapter. Source formats without a supported converter remain in the local library.

## Share a mod

Share your own mod code, original art, and resource IDs. The importer ZIP contains the app and its redistributable runtime dependencies. Each player builds the content library from their own game installation. Publisher licensing terms apply to further use of the imported content. [Firefly asset-use policy](https://firefly-studios.helpshift.com/hc/en/3-firefly-studios/faq/545-can-i-use-firefly-game-assets-to-make-my-own-games/)
