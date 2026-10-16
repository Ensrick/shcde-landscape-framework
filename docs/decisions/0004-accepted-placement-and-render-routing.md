# 0004: Accepted placement identity and local rendering

Status: implemented candidate; independent review and live acceptance pending.

The owner confirmed Byzantine Landscape as the expansion reference. Its frozen
R5 audit documents why brush-parameter estimates and one-based vegetation access
cannot establish accepted placements. It also confirms the selection/placed-data
separation. No private hook implementation or artwork is copied into this repo.

Use guarded context observation at two distinct, unowned accepted-write sites;
do not detour the native brush functions or the reference's refresh helper.
Wrap the public managed placement entry in a finally-protected captured context.
R3 notifications supply validated native object creation/deletion. Frame capture
and tile output route by saved coordinates. World sprite bindings apply only
explicitly recorded styles; cursor calls use selection. Native arrays, unrelated
renderers and gameplay data are retained.

Store identities in a separate LFSP v1 payload through ModSaveDataAPI for maps and
saves. Unknown IDs survive, failed loads publish no partial state, and invalid
bytes are retained rather than overwritten. Selection is never serialized.

Require full named frame coverage and warm Unity resources before enabling a
tool. The first adapter supports three ground tools and three tree families.
Birch's 73/148 mismatch requires semantic pose mapping, not numeric interpolation.
Other pack consumers still have the generic core and asset lookup API; this is
the first reference runtime adapter rather than a promise for arbitrary objects.

The native helper/brush-math approximation alternatives would misidentify
same-type writes or rejected cells. A global sprite swap would restyle existing
content. Private SE hooks would compete with existing consumers. These are
excluded. Version/site guards and bounded diagnostics make unsupported cases
unavailable without erasing recorded identities.

Verification and practical limits are in [MIXED_EDITOR.md](../MIXED_EDITOR.md).
Actual hook relocation, camera callback timing, renderer coexistence, native
saves and performance still require live review. Undo/clipboard, replacement
growth, further object families and multiplayer remain separate work.
