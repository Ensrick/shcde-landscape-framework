# 0006 — SH1 GUI is editor-only; a gameplay HUD swap is a separate mod

## Context

The owner's 2026-11-09 priorities were the editor landscape toggle first, then an
installer migrating all SH1:DE visuals, including the HUD. The scoping research
([SH1 visuals and HUD scope](../research/SH1_VISUALS_HUD_SCOPE_2026-11-09.md))
found 1,262 HUD image names shared by both games. Of those, 554 are the same art,
151 are recoloured and 156 differ. Crusader adds 78 HUD_Main elements that have
no SH1 art. A whole-HUD reskin would need a load-time atlas override and a
restart. The research asked whether the HUD skin was one global option and
whether restart-to-apply was acceptable.

## Decision (owner, 2026-11-09)

- SH1:DE GUI art applies **only in the map editor**. The editor GUI takes the
  SH1:DE style so the icons for placing terrain and animals match what they place.
  If SH1 art cannot cover a tool, we draw our own icons for it.
- Maps always **play with the Crusader HUD**. The framework does not reskin the
  gameplay HUD.
- A gameplay HUD swap, if built, is a **separate mod** with its own release. It is
  not part of this framework.
- Restart-to-apply is acceptable where a swap needs it.
- Crusader-only elements without SH1 art keep their Crusader art, giving a mixed look.

`docs/ARCHITECTURE.md` stays as written: the framework does not replace Crusader's
global GUI atlas, and editor icons are applied locally to editor controls.

## Consequences

- Editor GUI work extends the existing per-control icon path (`EditorUi.cs`) to
  every landscape, terrain and animal tool. Tools with no matching SH1 command
  (scrub, thick scrub, driven sand, Crusader-only animals) need either a verified
  SH1 icon choice or original icons.
- The research plan's HUD steps 2 and 3 move to the separate HUD mod's backlog.
- Still open: whether to upscale SH1's 1x chrome into Crusader's 2x slots (this
  matters only for the HUD mod), and the owner's OK for the full per-frame
  identity scan.
