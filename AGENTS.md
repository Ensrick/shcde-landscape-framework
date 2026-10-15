# Agent instructions

Read README.md, CONTRIBUTING.md and docs/ARCHITECTURE.md first. This is a standalone
repository; neighboring projects are references, not implicit sources to import.

- Current scope is repository setup. Runtime implementation waits for the owner's
  next feature requirements. Never report planned behavior as implemented.
- Build the eventual runtime as a BepInEx plugin on SHCDE Script Extender. Use
  Serp's APIShared where applicable, through supported consumer APIs.
- Follow the Expansion-style template dropdown for future painting and placement.
  Preserve existing content and support multiple landscapes on the same map.
- Lord Smokelot's art stays local. Do not commit, upload, embed, generate variants
  of, recolor or otherwise rework it as part of engineering tasks. Do not attach
  it to repository discussions or CI outputs. Preserve all downloaded originals.
- Keep framework code generic and landscape packs separate. Verify the actual
  Expansion integration before implementing; the reference audit is still open.
- Record implemented, built, installed, automatically verified and owner-accepted
  states accurately. Complete the applicable checks from CONTRIBUTING.md.
- No routine game installation, visible game launch or desktop control. Do not
  change shared dependencies as a side effect of code or repository checks.
- Finished releases go to Steam Workshop and Nexus Mods under Lord Smokelot's
  accounts. No credentials, listing IDs or publishing authorization are present.
