# Agent instructions

Read README.md, CONTRIBUTING.md and docs/ARCHITECTURE.md first. This is a standalone
repository; neighboring projects are references, not implicit sources to import.

- Scope confirmed 2026-10-15: a general landscape framework, with an SH1:DE local
  graphics importer as the reference pack. Lord Smokelot's work is a separate
  consumer plugin/pack. This is the owner's framework, not Smokelot's project.
  Never report planned behavior as implemented.
- Scope expanded by the owner: eventual playable SH1:DE content inside SHC:DE,
  including map/invasion/campaign conversion, separate music/audio choices and
  independent European/Crusader Lord, Swordsman and Knight appearances. The
  installer imports local source content; source maps/audio are not evidence of
  playable missions or working appearance/audio selectors. See
  docs/SH1_COMPATIBILITY.md. Use SE/APIShared insofar as their public APIs apply.
- Build the eventual runtime as a BepInEx plugin on SHCDE Script Extender. Use
  Serp's APIShared where applicable, through supported consumer APIs.
- Follow the Expansion-style template dropdown for future painting and placement.
  Preserve existing content and support multiple landscapes on the same map.
- Lord Smokelot's art stays local. Do not commit, upload, embed, generate variants
  of, recolor or otherwise rework it as part of engineering tasks. Do not attach
  it to repository discussions or CI outputs. Preserve all downloaded originals.
- Keep framework code generic and landscape packs separate. The owner identified
  Byzantine Landscape as the Expansion reference; its source audit is recorded
  in docs/MIXED_EDITOR.md. Live coexistence and owner acceptance remain open.
- Record implemented, built, installed, automatically verified and owner-accepted
  states accurately. Complete the applicable checks from CONTRIBUTING.md.
- No routine game installation, visible game launch or desktop control. Do not
  change shared dependencies as a side effect of code or repository checks.
- Never use the Computer Use skill, CUA or desktop/UI automation unless the
  owner explicitly requests it. Use scripts, CLIs, APIs and file verification.
  The owner requested unattended installation/testing on 2026-10-15 and will
  review the GUI themselves; this authorizes the planned installation, with
  receipts and backups, but does not authorize desktop automation.
- Framework releases belong to this project; each pack has its own author and
  distribution. No framework publishing accounts or listing IDs are configured.
- Import SH1:DE graphics from the player's own installed copy. Keep catalogs,
  generated packs, game graphics and game binaries in ignored local storage.
  The code license does not license game or third-party artwork.
