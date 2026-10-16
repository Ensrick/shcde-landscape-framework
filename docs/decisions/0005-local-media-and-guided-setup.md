# 0005 — Local media library and guided setup

## Context

The owner expanded the target from landscapes/graphics to eventual SH1 gameplay
inside Crusader, with campaign conversion, audio choices and independent European
Lord, Swordsman and Knight appearances. The original GUI required a player to
build a revision, locate it manually and install separately, while only the first
missing dependency was reported. This obscured both the workflow and what the
imported content could actually do.

## Decision

Keep the generic framework and its existing stable graphics IDs. Add an optional
hash-pinned `sh1de:sources-v1` pack beside the graphics pack, with stable IDs for
loose source files and embedded AudioClip/TextAsset objects. Preserve maps and
compressed audio as source data with an explicit conversion-required property.
Expose category enumeration and verified lookup through the same Steam-gated
loading-thread API. No file copying is represented as a gameplay port, and no
global Crusader asset replacement is performed.

Use a GUI-independent setup controller for detection/preflight and the combined
convert/install workflow. The native Tk GUI shows all dependency checks, import
choices, progress, diagnostics and the editor activation choice. It defaults to
all supported graphics plus source media. Shared dependency installation remains
separate with official project links; existing shared files are not replaced.

Own-code updates require an unchanged receipt and no unexpected files. Prepare
the new directory first, move the old directory to a unique backup outside
BepInEx, then commit the new directory. Restore the old directory if this commit
fails. Editor settings are a separate explicit choice, backed up before atomic
replacement; keeping current settings writes nothing. Removal preserves content,
settings, backups and other mods.

Do not add functioning-looking appearance/audio controls until their adapters
exist. Record their intended independent choices and acceptance criteria in
SH1_COMPATIBILITY.md. Use SE/APIShared's public services as applicable.

## Verification and limits

Synthetic tests cover component failures before conversion, loader configuration,
editor settings, safe update/removal, failed-update rollback, source integrity,
original-byte preservation and the conversion boundary. Pure C# tests cover
source pack lookup/enumeration, entitlement revocation, tampering and atomic
registry publication. A hidden-window construction check verifies GUI startup;
it does not substitute for visible GUI review. Native Steam/gameplay and owner
review remain open; no game is installed or launched for repository validation.

The first complete graphics attempt found a trimmed 28x28 UI mask with a 32x32
logical rectangle. Restoring its transparent margins from the source offset
preserves pixel values and pivot without scaling. A regression test and local
pixel comparison cover that case; failed import evidence is retained locally.
The library exporter revision changes to avoid reusing older conversion results.

The first local source-media validation found 2,997 entries: 173 maps, 41 music
files, 765 audio payloads, 372 videos and 1,646 data files. A subsequent complete
graphics attempt exposed a zero-sized runtime-generated Font Texture with no
source pixels. Such textures remain catalog-only with an explicit reason;
the separately embedded 81,192-byte font is imported as a font source instead.
All 765 audio payloads require
decoding, and all original maps require gameplay conversion. The importer does
not download or bundle FMOD. These are local source results, not a claim of
playable missions or a finished audio selector. Independent review and full
in-game acceptance remain required before a public release.
