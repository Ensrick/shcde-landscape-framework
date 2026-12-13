"""Read-only mod requirements checks against one selected local content revision.

Schema 1 retains the existing provider/assets string-ID shape. Verification joins
both imported graphics and preserved source media; it does not alter scoped import
selection, convert an asset, or certify that a game can consume its recorded format.
"""
import hashlib
import os
from pathlib import Path
import stat

import sh1de_inventory as inventory

bridge = inventory.bridge


def _requirements(path):
    path = inventory.content.plain(Path(path).absolute())
    definition, digest = inventory._metadata(path)
    bridge.require(definition.get("provider") in (inventory.installer.PROVIDER, "sh1de:sources-v1"),
                   "Unsupported mod resource requirements provider")
    assets = definition.get("assets")
    bridge.require(isinstance(assets, list) and assets, "Empty required resource IDs")
    identities = [bridge.checked_id(identity) for identity in assets]
    bridge.require(len(identities) == len(set(identities)), "Duplicate required resource IDs")
    return path, digest, identities


def _asset_rows(selection):
    packs = [("graphics", *inventory._pack(selection.root, selection.metadata, "pack",
              "pack_manifest_sha256", inventory.installer.PROVIDER, "Local pack manifest changed"))]
    if "source_pack" in selection.metadata:
        packs.append(("sources", *selection.source_pack()))
    result = {}
    for family, root, rows in packs:
        for row in rows:
            bridge.require(isinstance(row, dict), "Invalid asset metadata")
            identity = bridge.checked_id(row.get("id"))
            bridge.require(identity not in result, f"Duplicate library asset: {identity}")
            filename = bridge.relative_path(row.get("path"))
            inventory._required_hash(row, "sha256")
            encoding = row.get("format", filename.suffix[1:].lower())
            category = inventory.content.discoverable_category(row) if family == "sources" else "graphics"
            conversion = row.get("requires_conversion", False if family == "graphics" else None)
            bridge.require(isinstance(encoding, str) and bool(encoding)
                           and isinstance(category, str) and bool(category)
                           and (conversion is None or type(conversion) is bool), f"Invalid asset format metadata: {identity}")
            result[identity] = (root, row, family, category, encoding, conversion)
    return result


def _payload_hash(path):
    # Stream one regular file at a time. No decoder, loader or whole-file allocation.
    bridge.require(stat.S_ISREG(path.stat().st_mode), "Expected a regular asset file")
    with path.open("rb") as stream:
        before = os.fstat(stream.fileno())
        bridge.require(stat.S_ISREG(before.st_mode), "Expected a regular asset file")
        digest = hashlib.sha256()
        length = 0
        while block := stream.read(1024 * 1024):
            length += len(block)
            bridge.require(length <= before.st_size, "Asset grew while reading")
            digest.update(block)
        after = os.fstat(stream.fileno())
    signature = lambda value: (value.st_dev, value.st_ino, value.st_size, value.st_mtime_ns)
    bridge.require(length == before.st_size and signature(before) == signature(after),
                   "Asset changed while reading")
    return digest.hexdigest(), length


def verify_requirements(*, requirements, shc_root=None, store=None, library=None):
    """Verify each requested stable ID and payload SHA against pinned manifests.

    A successful result means the requested imported bytes are present and match
    their selected manifests. Source maps/banks can still require conversion;
    neither a recorded format nor a matching hash proves runtime compatibility.
    Selection and assets remain read-only. An installed/store pointer pins the
    selected library.json; an explicit revision reports that its root is unpinned.
    Pack hashes are always required. A concurrent current-pointer change does not
    change the immutable revision being checked. Metadata drift within it refuses.
    """
    bridge.require(sum(value is not None for value in (shc_root, store, library)) <= 1,
                   "Choose only one of --shc-root, --store or --library")
    path, digest, identities = _requirements(requirements)
    result = {"ready": False, "status": "no_library", "requirements_satisfied": False,
              "requirements_file": str(path), "requirements_sha256": digest,
              "requested_assets": len(identities), "runtime_readiness_checked": False,
              "game_compatibility_verified": False, "asset_payloads_verified": False,
              "metadata_integrity_verified": False}
    try:
        selection = inventory.select_library(shc_root=shc_root, store=store, library=library)
    except inventory.NoLibrary as error:
        return dict(result, reason=str(error), selection_origin=error.origin)
    rows = _asset_rows(selection)
    checks = []
    for identity in identities:
        if identity not in rows:
            checks.append({"id": identity, "status": "missing"})
            continue
        root, row, family, category, encoding, conversion = rows[identity]
        check = {"id": identity, "family": family, "category": category, "format": encoding,
                 "requires_conversion": conversion, "expected_sha256": row["sha256"]}
        try:
            asset = inventory.installer.plain_child(root, row["path"])
            actual, length = _payload_hash(asset)
            check.update(sha256=actual, bytes=length,
                         status="verified" if actual == row["sha256"] else "changed")
        except (OSError, ValueError) as error:
            check.update(status="unreadable", reason=str(error))
        checks.append(check)
    # Keep each pack bound to the same library and the requirements bound to the
    # same bytes throughout the check, without following a newer store selection.
    inventory._metadata(inventory.installer.plain_child(selection.root, "library.json"),
                        selection.digest, "Selected library manifest changed during verification")
    _asset_rows(selection)
    inventory._metadata(path, digest, "Requirements changed during verification")
    satisfied = all(check["status"] == "verified" for check in checks)
    return dict(result, ready=satisfied, status="verified" if satisfied else "unsatisfied",
                requirements_satisfied=satisfied, library=str(selection.root),
                selection_origin=selection.origin, library_manifest_sha256=selection.digest,
                pack_manifest_sha256=selection.metadata["pack_manifest_sha256"],
                source_pack_manifest_sha256=(selection.metadata["source_pack_manifest_sha256"]
                                             if "source_pack" in selection.metadata else None),
                library_manifest_pinned=selection.pinned, metadata_integrity_verified=True,
                asset_payloads_verified=satisfied, verified_assets=sum(c["status"] == "verified" for c in checks),
                requires_conversion=sum(c.get("requires_conversion") is True for c in checks),
                conversion_status_unknown=sum("family" in c and c["requires_conversion"] is None for c in checks),
                assets=checks)
