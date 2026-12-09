"""Prepare a Windows consumer pointer to native Linux content without running Wine.

Only an existing Proton prefix whose recorded dosdevices/z: link is exactly '/'
is supported. This checks native file names and metadata, not the runtime's mount
namespace, sandbox permissions, loader, asset decoder, rendering or gameplay.
No prefix, game, store, environment or pointer file is modified.
"""
import os
from pathlib import Path, PurePosixPath
import stat
import sys

import sh1de_inventory as inventory

bridge = inventory.bridge
MAX_DIRECTORY_ENTRIES = 16_384
_RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    prefix + suffix for prefix in ("COM", "LPT") for suffix in ("1", "2", "3", "4", "5", "6", "7", "8", "9", "¹", "²", "³")}


def _components(parts):
    for part in parts:
        bridge.require(part and part not in (".", "..") and not part.endswith((".", " "))
                       and not any(ord(c) < 32 or c in '<>:"/\\|?*' for c in part)
                       and part.split(".", 1)[0].upper() not in _RESERVED,
                       "Path contains a component that cannot be mapped safely to Windows")
    return tuple(parts)


def _native_parts(value):
    value = os.fspath(value)
    bridge.require(isinstance(value, str) and value.startswith("/") and not value.startswith("//"),
                   "Use an absolute native Linux path")
    return _components(value[1:].split("/")) if value != "/" else ()


def _windows_parts(value):
    bridge.require(isinstance(value, str) and value.startswith("Z:\\") and "/" not in value,
                   "Only canonical Z:\\ paths from the verified Proton root mapping are supported")
    return _components(value[3:].split("\\")) if value != "Z:\\" else ()


def _checked_native(value):
    parts = _native_parts(value)
    path = inventory.content.plain(Path("/", *parts))
    # Wine's Windows lookup can alias case-distinct native names. Check the exact
    # selected spelling, rejecting collisions without traversing directory trees.
    parent = Path("/")
    for part in parts:
        if not parent.exists():
            break
        matches = []
        with os.scandir(parent) as entries:
            for count, entry in enumerate(entries, 1):
                bridge.require(count <= MAX_DIRECTORY_ENTRIES, "Directory too large for bounded Proton path validation")
                if entry.name.casefold() == part.casefold():
                    matches.append(entry.name)
        bridge.require(not matches or matches == [part], "Native path has a Windows case alias or ambiguous spelling")
        parent = parent / part
    return path


def _prefix_mapping(prefix):
    bridge.require(sys.platform == "linux", "Proton pointer preparation requires native Linux")
    prefix = _checked_native(prefix)
    directory = inventory.content.plain(prefix / "dosdevices")
    bridge.require(prefix.is_dir() and directory.is_dir(), "Select an existing Proton pfx directory")
    link = directory / "z:"
    before = link.lstat()
    bridge.require(stat.S_ISLNK(before.st_mode) and os.readlink(link) == "/",
                   "The selected prefix must already record dosdevices/z: as a symlink to /")
    after = link.lstat()
    signature = lambda item: (item.st_dev, item.st_ino, item.st_size, item.st_mtime_ns)
    bridge.require(signature(before) == signature(after), "Proton device mapping changed while reading")
    return str(prefix), signature(after)


def windows_location(native_path, prefix):
    """Map one native location using the existing prefix's exact Z: root link.

    Case and Unicode spelling are retained; unsupported Win32 names, links and
    case aliases refuse. Missing native suffixes may be returned for protection
    checks, but this does not establish their existence or Wine accessibility.
    """
    # Reject lexical traversal before any filesystem or prefix read.
    parts = _native_parts(native_path)
    mapping = _prefix_mapping(prefix)
    _checked_native(native_path)
    bridge.require(_prefix_mapping(prefix) == mapping, "Proton device mapping changed while resolving a path")
    return "Z:\\" + "\\".join(parts)


def native_location(windows_path, prefix):
    """Inverse of windows_location for canonical Z: pointers; no Wine invocation.

    Missing suffixes remain mappable so callers can still protect a disconnected
    store. Existing ancestors must retain exact spelling and contain no links.
    """
    parts = _windows_parts(windows_path)
    mapping = _prefix_mapping(prefix)
    result = _checked_native(str(PurePosixPath("/", *parts)))
    bridge.require(_prefix_mapping(prefix) == mapping, "Proton device mapping changed while resolving a path")
    return result


def prepare_pointer(*, store, prefix):
    """Return existing ContentLibrary schema-1 pointer data, never install it.

    The store's selected library and graphics/source manifests are verified with
    the existing inventory readers. Asset payloads and actual game consumption
    remain unchecked. The store pointer follows later current.json selections,
    just as the existing Windows installer does.
    """
    windows_store = windows_location(store, prefix)
    mapping = _prefix_mapping(prefix)
    selected = inventory.select_library(store=store)
    inventory._pack(selected.root, selected.metadata, "pack", "pack_manifest_sha256",
                    inventory.installer.PROVIDER, "Local pack manifest changed")
    if "source_pack" in selected.metadata:
        selected.source_pack()
    windows_library = windows_location(selected.root, prefix)
    current = inventory.select_library(store=store)
    bridge.require(current.root == selected.root and current.digest == selected.digest,
                   "Selected library changed during pointer preparation")
    bridge.require(_prefix_mapping(prefix) == mapping, "Proton device mapping changed during pointer preparation")
    return {"ready": True, "pointer": {"schema": 1, "library_store": windows_store, "selection": "current.json"},
            "store": str(selected.store), "library": str(selected.root), "windows_library": windows_library,
            "library_manifest_sha256": selected.digest, "library_manifest_pinned": selected.pinned,
            "prefix": mapping[0], "device_link": "dosdevices/z:", "device_target": "/",
            "prefix_drive_mapping_verified": True, "metadata_integrity_verified": True,
            "asset_payloads_verified": False, "runtime_readiness_checked": False,
            "game_compatibility_verified": False, "pointer_installed": False,
            "framework_installed": False, "game_launched": False}
