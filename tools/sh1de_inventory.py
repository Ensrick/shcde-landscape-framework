"""Inspect a local SH1:DE revision without opening any imported asset or game data."""
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import sys

import local_installer as installer
import sh1de_content as content


bridge = installer.bridge
MAX_METADATA_BYTES = 256 * 1024 * 1024  # Same upper bound as the runtime library reader.
CONTENT_POINTER = "BepInEx/plugins/LandscapeFramework/content-library.json"


def _metadata(path, expected_hash=None, mismatch="Metadata changed"):
    with path.open("rb") as stream:
        length = os.fstat(stream.fileno()).st_size
        bridge.require(0 < length <= MAX_METADATA_BYTES, f"Invalid library metadata size: {path}")
        payload = stream.read(length + 1)
    bridge.require(len(payload) == length, f"Library metadata changed while reading: {path}")
    digest = hashlib.sha256(payload).hexdigest()
    if expected_hash is not None:
        bridge.require(digest == expected_hash, mismatch)
    result = json.loads(payload)
    bridge.require(isinstance(result, dict) and type(result.get("schema")) is int and result["schema"] == 1,
                   f"Unsupported library metadata: {path}")
    return result, digest


def _absolute_location(value, *, shc_root=None):
    bridge.require(isinstance(value, str) and bool(value), "Installed library location must be absolute")
    location = Path(value)
    if location.is_absolute():
        return content.plain(location)
    # A Linux importer's connected store is read by the Windows game under
    # Proton. Translate only through the verified mapping of this Steam app.
    if sys.platform == "linux" and shc_root is not None and value.startswith("Z:\\"):
        from sh1de_proton_pointer import native_location
        common = shc_root.parent
        steamapps = common.parent
        bridge.require(common.name == "common" and steamapps.name == "steamapps",
                       "Expected a standard Steam Crusader installation for its Proton content pointer")
        appid = installer.APPS["shcde"][0]
        return native_location(value, steamapps / "compatdata" / str(appid) / "pfx")
    raise ValueError("Installed library location must be absolute")


def _required_hash(data, key):
    digest = data.get(key)
    bridge.require(isinstance(digest, str) and len(digest) == 64 and all(c in "0123456789abcdef" for c in digest),
                   f"Invalid metadata hash: {key}")
    return digest


class NoLibrary(ValueError):
    def __init__(self, origin, reason):
        super().__init__(reason)
        self.origin = origin


@dataclass(frozen=True)
class SelectedLibrary:
    root: Path
    origin: str
    store: Path | None
    crusader_root: Path | None
    metadata: dict
    digest: str
    pinned: bool

    def source_pack(self):
        return _pack(self.root, self.metadata, "source_pack", "source_pack_manifest_sha256",
                     "sh1de:sources-v1", "Source media manifest changed")


def _selected_revision(store):
    selected = installer.plain_child(store, "current.json")
    if not selected.is_file():
        return None, None
    selection, _ = _metadata(selected)
    return installer.plain_child(store, selection.get("library")), _required_hash(selection, "manifest_sha256")


def _pack(root, metadata, pack_field, hash_field, pack_id, mismatch):
    pack = installer.plain_child(root, metadata.get(pack_field))
    path = installer.plain_child(pack, "pack.json")
    manifest, _ = _metadata(path, _required_hash(metadata, hash_field), mismatch)
    bridge.require(manifest.get("pack_id") == pack_id and manifest.get("source_game") == "sh1de"
                   and manifest.get("source_fingerprint") == metadata.get("source_fingerprint"),
                   f"Local library source mismatch: {pack_id}")
    rows = manifest.get("assets")
    bridge.require(isinstance(rows, list) and rows, f"Missing asset metadata: {pack_id}")
    return pack, rows


class _Counts:
    def __init__(self):
        self.ids = set()
        self.categories = Counter()
        self.formats = Counter()
        self.conversions = Counter()

    def add(self, rows, *, sources=False):
        for row in rows:
            bridge.require(isinstance(row, dict), "Invalid asset metadata")
            identity = bridge.checked_id(row.get("id"))
            bridge.require(identity not in self.ids, f"Duplicate library asset: {identity}")
            self.ids.add(identity)
            category = content.discoverable_category(row) if sources else "graphics"
            filename = bridge.relative_path(row.get("path"))
            encoding = row.get("format", filename.suffix[1:].lower())
            conversion = row.get("requires_conversion", False)
            for label in (category, encoding):
                bridge.require(isinstance(label, str) and bool(label), f"Missing category or format: {identity}")
            bridge.require(type(conversion) is bool, f"Invalid conversion status: {identity}")
            self.categories[category] += 1
            self.formats[encoding] += 1
            if conversion:
                self.conversions[category] += 1

    def report(self):
        return {"total": len(self.ids), "by_category": dict(sorted(self.categories.items())),
                "by_format": dict(sorted(self.formats.items())), "requires_conversion": sum(self.conversions.values()),
                "conversion_by_category": dict(sorted(self.conversions.items()))}


def _excluded(summary):
    files = summary.get("excluded_files")
    if files is None:
        return {"recorded": False, "count": None, "by_extension": {}}
    bridge.require(isinstance(files, list), "Invalid excluded source list")
    extensions = Counter(bridge.relative_path(name).suffix.lower() or "(none)" for name in files)
    return {"recorded": True, "count": len(files), "by_extension": dict(sorted(extensions.items()))}


def _unavailable(root, metadata):
    # Older revisions have a source catalog but never pin its whole-file hash.
    # Its file table can establish source identity. Object annotations remain advisory.
    result = {"recorded": False, "count": None, "by_reason": {}, "catalog_manifest_pinned": False}
    path = installer.plain_child(root, "catalog.json")
    if not path.is_file():
        return result
    try:
        bridge.require(path.stat().st_size <= MAX_METADATA_BYTES, "Source catalog is too large")
        catalog = bridge.catalog_at(path)
        bridge.require(catalog["game"] == "sh1de" and catalog["source_fingerprint"] == metadata["source_fingerprint"],
                       "Source catalog differs from the selected library")
        reasons = Counter(row["export_unavailable"] for row in catalog["objects"]
                          if isinstance(row.get("export_unavailable"), str) and row["export_unavailable"])
        return dict(result, recorded=True, count=sum(reasons.values()), by_reason=dict(sorted(reasons.items())))
    except (OSError, ValueError, TypeError, KeyError) as error:
        return dict(result, reason=str(error))


def select_library(*, shc_root=None, store=None, library=None):
    """Read one immutable revision selected explicitly, by store or by installed pointer."""
    bridge.require(store is None or library is None, "Choose a store or a library revision")
    pinned_hash = None
    target = None
    if library is not None:
        origin = "revision"
        root = content.plain(Path(library).absolute())
        if not installer.plain_child(root, "library.json").is_file():
            raise NoLibrary(origin, f"No library.json in {root}. Select a converted library revision.")
    else:
        origin = "installed" if store is None else "store"
        if store is None:
            if shc_root is None:
                detected = installer.discover_installs()["shcde"]
                if len(detected) != 1:
                    raise NoLibrary(origin, "No single Crusader installation selected. Supply --shc-root, --store or --library.")
                shc_root = detected[0]
            target = content.plain(Path(shc_root).absolute())
            pointer_path = installer.plain_child(target, CONTENT_POINTER)
            if not pointer_path.is_file():
                raise NoLibrary(origin, f"No installed content pointer under {target}. Convert a library or select an existing store.")
            pointer, _ = _metadata(pointer_path)
            if "library_store" in pointer:
                bridge.require(pointer.get("selection") == "current.json", "Unknown installed library selection")
                store = _absolute_location(pointer["library_store"], shc_root=target)
            else:
                root = _absolute_location(pointer.get("library_root"), shc_root=target)
                pinned_hash = _required_hash(pointer, "library_manifest_sha256")
        if store is not None:
            store = content.plain(Path(store).absolute())
            root, pinned_hash = _selected_revision(store)
            if root is None:
                raise NoLibrary(origin, f"No selected library in {store}. Convert content or select an existing revision.")

    metadata, digest = _metadata(installer.plain_child(root, "library.json"), pinned_hash, "Selected library manifest changed")
    bridge.require(metadata.get("provider") == installer.PROVIDER and metadata.get("source_game") == "sh1de",
                   "Unsupported local library")
    bridge.require(isinstance(metadata.get("source_fingerprint"), str) and metadata["source_fingerprint"],
                   "Local library source fingerprint is missing")
    return SelectedLibrary(root, origin, store, target, metadata, digest, pinned_hash is not None)


def inventory(*, shc_root=None, store=None, library=None):
    """Return recorded provenance and counts without reading any asset payloads.

    With no explicit store or revision, read only the installed content pointer.
    Counts do not certify payloads, game compatibility, account ownership or adapters.
    """
    try:
        selection = select_library(shc_root=shc_root, store=store, library=library)
    except NoLibrary as error:
        return {"ready": False, "status": "no_library", "reason": str(error), "selection_origin": error.origin,
                "metadata_integrity_verified": False, "asset_payloads_verified": False}
    root, metadata = selection.root, selection.metadata
    installations = metadata.get("installations", {})
    summary = metadata.get("source_summary", {})
    bridge.require(isinstance(installations, dict) and isinstance(summary, dict), "Invalid local library provenance")

    counts = _Counts()
    _, rows = _pack(root, metadata, "pack", "pack_manifest_sha256", installer.PROVIDER, "Local pack manifest changed")
    counts.add(rows)
    has_sources = "source_pack" in metadata
    if has_sources:
        _, rows = selection.source_pack()
        counts.add(rows, sources=True)
    availability = {"source_pack_recorded": has_sources, "excluded": _excluded(summary),
                    "unavailable": _unavailable(root, metadata)}
    return {"ready": True, "status": "available", "library": str(root), "profile": metadata.get("profile"),
            "selection_origin": selection.origin, "installations": installations, "source_fingerprint": metadata["source_fingerprint"],
            "library_manifest_sha256": selection.digest, "library_manifest_pinned": selection.pinned,
            "counts": counts.report(), "availability": availability,
            "metadata_integrity_verified": True, "asset_payloads_verified": False, "runtime_readiness_checked": False}
