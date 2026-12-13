"""Keep installer outputs outside installed games and imported source data."""

from pathlib import Path
import os
import stat

import sh1de_inventory as inventory


bridge = inventory.bridge


def _standard_path(value):
    path = Path(value)
    if os.name == "nt":
        lexical = os.fspath(value).replace("/", "\\")
        bridge.require(not lexical.startswith(("\\\\?\\", "\\\\.\\", "\\??\\")),
                       f"Windows device and extended paths are not supported: {path}")
    return path


def _canonical(value):
    return _standard_path(_standard_path(value).resolve())


def _revision_roots(revision):
    revision = _canonical(revision)
    roots = {revision}
    if revision.parent.name.casefold() == "revisions":
        roots.add(_canonical(revision.parent.parent))
    return roots


def _installed_library_roots(shc_root):
    pointer = inventory.installer.plain_child(shc_root, inventory.CONTENT_POINTER)
    if not pointer.is_file():
        return set()
    metadata, _ = inventory._metadata(pointer)
    field = "library_store" if "library_store" in metadata else "library_root"
    value = metadata.get(field)
    if isinstance(value, str):
        _standard_path(value)
    location = inventory._absolute_location(value, shc_root=shc_root)
    return {_canonical(location)} if field == "library_store" else _revision_roots(location)


def protected_roots(*, sh1_root=None, shc_root=None, selection=None):
    """Return canonical protected roots without needing a usable store selection.

    The installed pointer itself identifies which store to protect. A missing,
    damaged or stale current.json must not make that store writable.
    """
    roots = {_canonical(root) for root in (sh1_root, shc_root) if root is not None}
    targets = {_canonical(shc_root)} if shc_root is not None else set()
    if selection is not None:
        roots.update(_revision_roots(selection.root))
        if selection.store is not None:
            roots.add(_canonical(selection.store))
        if selection.crusader_root is not None:
            targets.add(_canonical(selection.crusader_root))
        installations = selection.metadata.get("installations", {})
        bridge.require(isinstance(installations, dict), "Invalid local library installation provenance")
        for kind, installation in installations.items():
            bridge.require(isinstance(installation, dict) and isinstance(installation.get("root"), str)
                           and Path(installation["root"]).is_absolute(), "Invalid local library installation root")
            root = _canonical(installation["root"])
            roots.add(root)
            if kind == "shcde":
                targets.add(root)
    roots.update(targets)
    for target in targets:
        roots.update(_installed_library_roots(target))
    return tuple(sorted(roots))


def checked_output(path, roots):
    """Return an independent output path, refusing links and overlapping roots."""
    output = _standard_path(path).absolute()
    for component in (*reversed(output.parents), output):
        try:
            info = component.lstat()
        except FileNotFoundError:
            continue
        linked = stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        bridge.require(not linked, f"Linked installer output paths are not supported: {component}")
    if output.name:
        bridge.relative_path(output.name)
    output = _canonical(output)
    for value in roots:
        root = _canonical(value)
        bridge.require(not (output.is_relative_to(root) or root.is_relative_to(output)),
                       f"Choose output outside the games and the content library: {output} overlaps {root}")
    return output
