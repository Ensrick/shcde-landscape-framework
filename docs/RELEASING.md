# Release process

There is no installable release yet. Do not create a version tag or publish an
empty package for the repository foundation.

## Source and review

GitHub is the primary review location. GitLab mirrors the same accepted commits
and release tags. Enable the local pre-push hook after cloning. Before either
push, stage/review intended content and run the repository checks, including full
reachable history. The guard does not replace a human review for secrets or
artwork encoded into source.

```powershell
git diff --check
py -3 -m unittest discover -s tests -v
py -3 tools/check_repository.py --history
git push origin main
git push gitlab main
git ls-remote origin refs/heads/main
git ls-remote gitlab refs/heads/main
```

Both remote object IDs must equal the accepted local commit. Report a failed
mirror push explicitly and retry the missing push; never imply an atomic push
across providers. Configure branch protection and required checks where the
account plan supports them. Templates and CI alone do not enforce review policy.

## Build and package

For a release candidate, build from a clean reviewed commit with pinned tools and
the tested dependency matrix. Record version, source commit, commands, dependency
hashes, output SHA-256 values, file manifests and known limitations. Validate the
package allowlist and unpack it into a clean staging directory. Never package the
whole checkout or a live game installation.

Source repositories and their CI artifacts must remain code-only. Code-only
binary release assets may be added later through a reviewed packaging workflow;
they must exclude Lord Smokelot's textures, source art and derived visual assets,
as well as the game's and external dependencies' binaries. The repository guard
checks Git objects, not future external release uploads: packaging requires its
own file-manifest gate before such uploads are enabled.

Assemble any complete mod containing his artwork in an ignored local staging
directory. Preserve the original artwork and include MIT notices for the code,
separate artwork credits and applicable dependency notices. Texture packaging
and artistic approval belong to Lord Smokelot; do not attach an art-bearing
archive to GitHub/GitLab releases, issues, merge requests or CI jobs.

## Acceptance and publication

1. Pass core regressions, the committed-source runtime build and package checks.
2. Complete the editor/painting, mixed-template, object, persistence and
   compatibility acceptance matrix in CONTRIBUTING.md. Record exact tested versions.
3. Obtain the owner's in-game verdict and Lord Smokelot's final content/credit
   approval. Keep failed and unverified scenarios visible.
4. Tag the accepted source consistently on GitHub and GitLab and verify tag IDs.
5. Publish the finished mod on **Steam Workshop and Nexus Mods under Lord
   Smokelot's accounts**, using the validated candidate contents. Record any
   platform container differences and hashes. No listing IDs or account access
   have been supplied; publishing integration is pending that information.
6. Record release URLs, IDs, source commit, manifests and test results in the
   release record. Check downloads and give installation/rollback instructions.

Keep credentials and personal account details out of source and logs. Future
publishing automation must be deliberately configured for his accounts; setup
does not imply permission to publish a release before it is accepted.
