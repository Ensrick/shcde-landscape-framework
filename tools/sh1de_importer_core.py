"""Content-only service shared by the GUI and unattended importer.

Game detection reads Steam manifests; it does not authenticate an account. Import
publishes a verified local revision transactionally and never installs a plugin,
changes a game's content pointer/settings, or launches either game. Callers may
run these blocking operations on their own worker and receive progress strings.
"""
from pathlib import Path

import local_installer as installer
import sh1de_inventory as inventory
from sh1de_output_paths import checked_output, protected_roots


def detect_installs():
    """Return validated ``sh1de``/``shcde`` lists of absolute installation paths."""
    return installer.discover_installs()


def default_store() -> Path:
    """Independent content destination; merely asking for it creates nothing."""
    return Path.home() / "Games" / "SH1DEContent"


def _import_roots(sh1_root, shc_root, found):
    result = {}
    for kind, explicit in (("sh1de", sh1_root), ("shcde", shc_root)):
        if explicit is None:
            choices = found.get(kind, [])
            if len(choices) != 1:
                flag = "sh1" if kind == "sh1de" else "shc"
                raise ValueError(f"Expected one {kind} installation, found {len(choices)}; supply --{flag}-root")
            explicit = choices[0]
        path = Path(explicit).resolve(strict=True)
        installer.validate_installation(path, kind)
        result[kind] = path
    return result


def import_content(*, sh1_root=None, shc_root=None, store=None, profile="all",
                   requirements=None, catalog=None, include_sources=True, report=print) -> dict:
    """Import to an independent store, preserving existing immutable revisions.

    ``requirements`` accepts a requirements JSON path or the existing dictionary
    format. A cached catalog is still verified against the complete source by the
    builder. Both games are required for its graphics bindings. An installed
    connection protects its entire store even when its current selection is bad.
    No writable destination is created before these checks succeed.
    """
    if profile not in ("all", "european", "required"):
        raise ValueError("Unknown content profile")
    if not isinstance(include_sources, bool):
        raise ValueError("include_sources must be a boolean")
    if requirements is not None and not isinstance(requirements, dict):
        requirements = installer.bridge.read_json(Path(requirements))
    if profile == "required" and not isinstance(requirements, dict):
        raise ValueError("--profile required needs a requirements JSON file")
    found = detect_installs()
    roots = _import_roots(sh1_root, shc_root, found)
    targets = {roots["shcde"], *(Path(path).resolve() for path in found.get("shcde", []))}
    protected = []
    for target in targets:
        protected.extend(protected_roots(sh1_root=roots["sh1de"], shc_root=target))
    destination = checked_output(store if store is not None else default_store(), protected)
    if destination.is_dir() and installer.plain_child(destination, "current.json").exists():
        # Validate only an existing selection. Never fabricate a selection or
        # create an empty store while deciding whether it is independent.
        selected = inventory.select_library(store=destination)
        installations = selected.metadata.get("installations", {})
        if not isinstance(installations, dict):
            raise ValueError("Invalid local library installation provenance")
        recorded = installations.get("shcde")
        if recorded is not None:
            if (not isinstance(recorded, dict) or not isinstance(recorded.get("root"), str)
                    or not Path(recorded["root"]).is_absolute()):
                raise ValueError("Invalid recorded Crusader installation root")
            protected.extend(protected_roots(sh1_root=roots["sh1de"], shc_root=Path(recorded["root"])))
            destination = checked_output(destination, protected)
    # Do not pass the store's own selection to the checker: only a real game's
    # active pointer makes it connected. Independent stores remain reusable.
    revision = installer.build_library(roots["sh1de"], roots["shcde"], destination,
        profile=profile, requirements=requirements, catalog_path=Path(catalog) if catalog is not None else None,
        report=report, include_sources=include_sources)
    # Another successful import may advance current.json after the builder unlocks.
    # Report this immutable result, not whichever revision happens to be current.
    result = inspect_content(library=revision)
    if not result.get("ready") or Path(result["library"]).resolve() != Path(revision).resolve():
        raise ValueError("Published content selection does not match the verified revision")
    return dict(result, imported=True, store=str(destination), asset_payloads_verified=True,
                game_files_changed=False, framework_installed=False, game_launched=False)


def inspect_content(*, shc_root=None, store=None, library=None) -> dict:
    """Inspect recorded metadata only, without verifying/opening asset payloads.

    Choose a store or an explicit revision. With neither, inspect the connected
    library of the explicit or uniquely detected Crusader installation. Missing
    libraries are reported as ``ready=False``; corrupt metadata raises an error.
    """
    return inventory.inventory(shc_root=shc_root, store=store, library=library)
