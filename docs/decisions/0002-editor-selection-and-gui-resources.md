# 0002: Editor palette presentation and local GUI resources

Date: 2026-10-15. Status: implemented prototype; live acceptance pending.

## Context and decision

The owner specifies an editor dropdown that changes subsequent object types and
their GUI/preview while leaving existing landscape untouched. Import needed GUI
resources from SH1:DE as well as world graphics.

Keep GUI selection in `EditorPaletteSession`, with no map or renderer reference.
Capture immutable placement intents; successful native placement must later stamp
its identity using its own accepted-cell/object adapter. Add a Noesis anchor through
the SE public text/binding pipeline, and use APIShared mission lifecycle to gate
editor visibility. Do not install another private UI poller or compete with owned
native hooks. The core targets Standard 2.0 to support the game's Framework 4.8.1.

Read audited Noesis MonoBehaviour strings with exact lengths, UTF-8 and namespace
validation. Import source atlas dictionaries/textures locally. Whole SH1 screens
are binding-audit inputs, not runtime replacements. Runtime constructs private
atlas crops from validated dictionary data. Native editor icons/text are scoped
overrides that restore bindings and values when leaving a palette.

## Alternatives and consequences

Global atlas overrides would alter unrelated GUI and risk confusing already
placed content. Executing an entire imported SH1 screen would couple Crusader to
different game classes and commands. Both were rejected in favor of data-only GUI
resources and explicitly audited native slots.

Brush-level events alone cannot establish every accepted cell, especially same-
type repaint. No semantic-diff approximation was added. The initial European GUI
is preview-only and placement is disabled until those native adapters exist.
Consequently the build is a reviewable prototype, not a completed playable mod.

## Evidence

See [editor prototype](../EDITOR_PROTOTYPE.md), its contract tests and the local
committed-source build receipt. Exact intended Expansion integration, in-game
Noesis rendering and independent review remain open. No source artwork, game
assemblies or generated GUI resources are committed or redistributed here.
