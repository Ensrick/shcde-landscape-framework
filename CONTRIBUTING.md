# Contributing

Landscape Framework is a standalone BepInEx consumer of the SHCDE Script Extender
and applicable APIShared services. Read the [README](README.md),
[architecture](docs/ARCHITECTURE.md) and [dependency policy](docs/DEPENDENCIES.md)
before changing behavior. Contributions to original project code and documentation
are made under [MIT](LICENSE); preserve authorship and external notices.

## Define the work

Use an issue with a concrete user scenario, expected behavior, affected versions,
reproduction steps where applicable, and observable acceptance criteria. Link the
issue from the change. Record unknowns explicitly. Separate confirmed requirements
from proposals. Confirmed scope includes new landscape packs and local access to
SH1:DE graphics for owners. Smokelot's custom-resource plugin is a consumer of
this independent framework; it does not own the framework or its release process.

The template dropdown changes subsequent painting or placement, and multiple
landscapes must coexist on one map. A global replacement of terrain or already
placed objects is a specification failure. Verify the Expansion integration point
before claiming its approach has been reproduced.

Use short-lived branches and pull requests on GitHub. Keep changes focused and
commit only intended paths. GitLab mirrors accepted source; do not develop a
separate implementation there. Preserve others' uncommitted work. Do not rewrite
shared history or force-push as routine maintenance.

## Design and implement

- Keep the reusable registry, validation and painting rules independent of artwork
  and specific landscape packs. Give templates stable namespaced IDs and version
  persisted formats. Display labels and dropdown positions are not identities.
- Isolate Unity, Noesis, Script Extender and APIShared adapters from pure logic.
  Document public contracts: inputs, IDs, ownership, thread, lifetime, ordering,
  error behavior and persistence. Explain non-obvious reasons in code.
- Reuse applicable APIShared services and existing hook owners. Do not copy its
  internals, install competing detours or rely on another plugin's private fields.
  Check binary, source, behavioral and saved-map compatibility before changes.
- Validate external template metadata and relative asset paths. Reject traversal,
  duplicate IDs, unsupported formats and missing required assets with actionable
  diagnostics. Do not silently paint the wrong template or remap stored identities.
- Keep Unity/Noesis operations on their required thread. Avoid per-frame polling,
  allocations, reflection and file I/O where durable events and cached data suffice.
  Measure representative hot paths before claiming performance improvements.
- Handle unsupported game/dependency builds conservatively. Disable the affected
  feature with a useful reason before it can corrupt a map or change unrelated
  content. Keep errors isolated and diagnostics bounded.
- Keep assemblies, downloaded art, archives, secrets and generated outputs out of
  Git. Dependencies use local references with copy-local disabled. Synthetic test
  data must be original text; no real texture fixtures or embedded image data.

Record substantial architecture or compatibility decisions in
`docs/decisions/NNNN-topic.md`, including context, alternatives, decision,
consequences and verification. Do not impose speculative abstractions before a
concrete consumer needs them.

## Verify

Add focused regression tests for changed behavior, including a reproducible failing
case for defects. Test observable contracts rather than duplicating implementation.
Use synthetic template IDs and stub asset providers to test logic without artwork.
Fixtures using the actual game must stay local and must not be presented as CI.

### Quiet game tests

Run unattended tests on a private desktop with low priority, resource
limits and a deadline. The campaign, editor and world diagnostics require
Unity batch mode and the exact `-nosound` switch. Older launchers that
only supplied `-batchmode` must add it. Request one diagnostic per process
and omit campaign play flags. The plugin silences the test process's Unity
listener before reading feature settings and checks it again before
scheduling work. This leaves the dialogue clock running. A disabled
feature, conflicting options, a listener failure or a setup error before
scheduling causes a standalone batch to request exit code 2. A runner-owned
test reports refusal and leaves shutdown to the runner. Interactive launches never change audio
or quit on account of a diagnostic flag.

Start the game suspended on the private desktop. Before resuming it,
require the external monitor to sample that process ID on all active
playback devices. Keep the start receipt and match its process ID to the
final meter report. A monitor attached after launch misses startup audio.
Check the listener acknowledgement, audio measurements and window watch
before accepting the run. Abort on a positive meter reading or lost
monitoring. The meter covers only the sampled process. Disable sound at
the source for any child as well. If isolation is unavailable, use
offline checks. Never change Windows volume, the player's audio
preferences or other apps' sessions.

On Windows, `dotnet run --project tests/World.Load.Tests -c Release` checks
the listener guard with stand-ins. It cannot verify actual sound output.

### Repository checks

Before review, stage intended changes and run:

```powershell
git diff --check
py -3 -m unittest discover -s tests -v
dotnet run --project tests/Core.Tests/Core.Tests.csproj --configuration Release
py -3 tools/check_repository.py --history
```

On Linux/macOS use `python3`. Enable `git config core.hooksPath .githooks` after
cloning. The hook and CI check allowed paths and formats, UTF-8 content, size,
symlinks, submodules, LFS pointers and reachable history. They are safeguards;
reviewers must also look for encoded artwork, secrets and copied third-party code.
CI runs after upload, so the local pre-push check and content review matter.

With runtime code, also build the exact committed source with the recorded
toolchain and dependency hashes. Add automated tests for selection routing,
identity persistence, missing-template handling and compatibility. Document the
exact commands, results, limitations and remaining manual scenarios in the PR.

The acceptance matrix must cover switching templates while painting, previously
painted areas, multiple templates on one map, native/default painting, object
variants, editor re-entry, save/reload, undo/redo where supported, absent packs and
coexistence with the Expansion mod and other shared-hook consumers. Multiplayer
support needs its own deterministic verification before it is advertised.

The owner performs visible in-game review. A successful build, startup log,
headless fixture or screenshot alone is not complete gameplay acceptance. Do not
launch the game, change the shared installation or operate the desktop as part
of routine repository checks. Plan installation separately with a clean source
commit, backups, a file/hash receipt, compatibility checks and a tested rollback.

## Review and completion

Use the PR template. Explain the user-facing result, implementation decisions,
tests, compatibility and remaining risks. Obtain maintainer review; material
runtime, persistence and native-hook changes also need an independent review.
If no independent reviewer is available, record that limitation and leave the
change pending review. Never describe self-review as independent review.

A change is complete when its acceptance criteria are verified, relevant checks
pass, documentation matches behavior, the intended files are committed, and the
maintainer has accepted the change. Record in-game verification separately when
it cannot be performed yet; leave that acceptance gate open. Synchronize accepted
commits and release tags to both remotes and verify their object IDs.

After a failed change, preserve the failing evidence, explain the root cause, add
a regression check and verify the corrected version against the original report.
Do not close the issue on a second build alone. Consult the
[release process](docs/RELEASING.md) before packaging or publishing.
