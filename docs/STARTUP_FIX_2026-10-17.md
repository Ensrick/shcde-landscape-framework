# Editor startup failure, 2026-10-17

The 0.3.0 plugin was installed and BepInEx loaded it. The actual game log then
reported `System.ArgumentException: Path is empty` in `PackReader.Hash`, called
from `WorldPlacement.Register`. Installation and asset receipts did not establish
successful editor initialization. No prior gameplay success is claimed.

All five affected hash calls assumed `Assembly.Location` was populated. A
preloader can load assembly bytes into memory, leaving that property empty.
The 0.3.1 correction resolves `Assembly-CSharp.dll` in BepInEx's public managed
directory. It compares assembly identity and module MVID with the loaded module,
then applies the existing disk hash checks. Mismatched modules remain rejected;
the supported-build hash and native-hook guards are unchanged. This uses no
private loader fields or additional hooks.

The optional net481 adapter harness now creates an original synthetic assembly,
loads its bytes to reproduce an empty `Location`, and verifies path resolution.
Missing managed roots, wrong loaded/installed assemblies and different MVIDs are
rejected. Results: **27 adapter assertions**, including the actual installed
game metadata audit; **74 C# core assertions**; **57 Python tests**. Game metadata
was parsed/transformed in memory, never loaded or executed by the audit.

The unattended `update` action replaces only the receipt-verified code payload,
preserving the exact library pointer and editor settings. Existing code is backed
up outside BepInEx and restored if publication fails. Art is neither converted
nor rescanned; full asset verification remains a separate action. This avoids
creating another copy of the owner's 86,392-resource library for a code fix.

The clean build from `afd757ed31803bf2750653f97b229d5f153ea1ef` was applied
with the packaged PowerShell launcher's `-Action update`. It exited successfully
and the installed plugin now reports **0.3.1**. All three code/package files match
the build. The library pointer, current selection, library manifest and editor
configuration retain their exact hashes, as do all 21 dependencies (25 protected
files total). Both editor prototype settings remain enabled. This update did
not repeat the earlier full asset scan or establish playable campaign conversion.

The permanent installer at
`C:\Users\danjo\Games\LandscapeFramework\Setup\LandscapeFrameworkInstaller\LandscapeFrameworkInstaller.exe`
was replaced with the same build. All 1,235 receipt-listed files verified at the
permanent location, and its unattended `check` passed without loading GUI
modules. The previous small installer/code payload was retained for rollback;
no content library copy was created.

Local build/install evidence is kept under
`local/startup-fix-20261017/`. No Computer Use, GUI automation or game launch is
part of this repair. Independent review and actual in-game restart/acceptance
remain pending; a passing synthetic regression does not prove the entire editor.
