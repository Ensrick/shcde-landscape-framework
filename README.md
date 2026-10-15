# Landscape Framework

A reusable landscape painting framework for **Stronghold Crusader: Definitive
Edition**, built as a **BepInEx plugin on the SHCDE Script Extender**.

The intended editor workflow follows the Expansion mod: choose a landscape
template from a dropdown, then paint with that template. The selection applies
to subsequent painting and placement. Existing painted areas and objects retain
their identities, allowing multiple landscapes on one map. This is a core design
requirement; a map-wide terrain reskin does not satisfy it.

**Status:** repository foundation. No runtime plugin, editor integration or
installable release exists yet. Implementation begins with the owner's next
object and painting requirements. Builds and automated checks will be reported
separately from in-game acceptance.

**European Landscape**, with artwork and artistic direction by **Lord Smokelot**,
is the first planned consumer. The framework supplies the necessary code and
object behavior. His downloaded textures remain local and are excluded from both
repositories and their history.

## Repositories and distribution

- [GitHub](https://github.com/Ensrick/shcde-landscape-framework): primary development and review.
- [GitLab](https://gitlab.com/ensrick7/shcde-landscape-framework): matching source mirror and CI.
- Steam Workshop and Nexus Mods: finished mod releases under **Lord Smokelot's
  accounts**. Listing URLs and IDs will be recorded when supplied.

Both repositories start private. Source code and project documentation use the
[MIT license](LICENSE). Artwork retains its creator's separate rights; see
[NOTICE](NOTICE). A repository license grants no rights to downloaded artwork.

## Development

Git and Python 3.11 or newer are sufficient for the foundation checks. On Windows:

```powershell
git clone https://github.com/Ensrick/shcde-landscape-framework.git
cd shcde-landscape-framework
git remote add gitlab https://gitlab.com/ensrick7/shcde-landscape-framework.git
git config core.hooksPath .githooks
py -3 -m unittest discover -s tests -v
py -3 tools/check_repository.py --history
```

On other platforms, use `python3` in place of `py -3`. The repository checker
examines staged Git objects; stage intended changes before running it locally.
The pre-push hook checks tracked source and reachable history before a push.
GitHub and GitLab run the same checks. These checks cover repository hygiene;
they do not test game behavior or substitute for a runtime build.

Runtime development will require a legitimate game installation, BepInEx, the
[Script Extender](https://gitlab.com/rawra-stronghold-crusader/shcde-script-extender),
and applicable services from
[Serp's APIShared](https://github.com/SHCDE-APIShared/APIShared).
Game and dependency assemblies are referenced locally and are never vendored.
The runtime toolchain and tested version matrix will be pinned with the first
implementation. See [dependency policy](docs/DEPENDENCIES.md).

## Start here

- [Contributing](CONTRIBUTING.md): engineering, review, verification and completion standards.
- [Architecture](docs/ARCHITECTURE.md): painting contract and ownership boundaries.
- [Dependencies](docs/DEPENDENCIES.md): Script Extender and APIShared integration.
- [Release process](docs/RELEASING.md): source synchronization, packaging and account ownership.
- [Backlog](docs/BACKLOG.md): planned work and explicit acceptance gates.
