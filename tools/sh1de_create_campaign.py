"""Create a Landscape Framework manifest for explicitly ordered Crusader invasions."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import tempfile

import sh1de_campaign as campaign
import sh1de_importer_core as importer
import sh1de_map_inventory as maps
from sh1de_output_paths import bridge, checked_output, protected_roots


# CampaignProfileFiles, CampaignValidation and CampaignInvasionLauncher limits.
MAX_MISSIONS = 512
MAX_MANIFEST_BYTES = 256 * 1024
MAX_ID_LENGTH = 128
MAX_MAP_PATH_LENGTH = 1024
MIN_MAP_BYTES = 35_000
MAX_MAP_BYTES = 9_000_000
_DEVICE_NAMES = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$",
                 *(prefix + number for prefix in ("COM", "LPT") for number in "123456789¹²³")}


def _map_path(value):
    path = bridge.relative_path(value)
    if len(value.encode("utf-16-le")) // 2 > MAX_MAP_PATH_LENGTH or path.suffix.casefold() != ".map":
        raise ValueError("Expected a relative .map path of at most 1024 UTF-16 code units.")
    for part in path.parts:
        if (part.endswith((".", " ")) or any(char in '<>:"\\|?*' or 127 <= ord(char) <= 159 for char in part)
                or part.split(".", 1)[0].upper() in _DEVICE_NAMES):
            raise ValueError(f"Map path contains an ambiguous, reserved or nonportable component: {part!r}")
    return path


def _map_digest(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or not MIN_MAP_BYTES <= info.st_size <= MAX_MAP_BYTES:
        raise ValueError(f"Expected a regular converted .map between {MIN_MAP_BYTES} and {MAX_MAP_BYTES} bytes: {path}")
    signature = maps.signature(info)
    digest = hashlib.sha256()
    with path.open("rb") as source:
        if maps.signature(os.fstat(source.fileno())) != signature:
            raise OSError(f"Map changed before hashing: {path}")
        remaining = info.st_size
        while remaining:
            block = source.read(min(remaining, 64 * 1024))
            if not block:
                raise OSError(f"Map ended during hashing: {path}")
            digest.update(block)
            remaining -= len(block)
        if source.read(1) or maps.signature(os.fstat(source.fileno())) != signature:
            raise OSError(f"Map changed during hashing: {path}")
    if maps.signature(maps.plain(path).lstat()) != signature:
        raise OSError(f"Map changed during hashing: {path}")
    return digest.hexdigest(), signature


def create_campaign(output, campaign_id, missions, *, read_only_roots=()):
    """Write one new UTF-8 manifest from ordered (ID, relative map) pairs.

    The caller selects preconverted local invasions. Hashing identifies their
    bytes. Game format, objectives and playability still need in-game admission.
    """
    read_only_roots = tuple(read_only_roots)
    output = checked_output(output, read_only_roots)
    if str(output).startswith(("\\\\", "//")) or output.suffix.casefold() != ".json":
        raise ValueError("Choose a fresh local .json manifest.")
    parent = maps.plain(output.parent)
    if not parent.is_dir():
        raise ValueError("The campaign folder must already exist.")
    parent_info = parent.stat()
    parent_id = (parent_info.st_dev, parent_info.st_ino)
    if output.exists():
        raise FileExistsError(f"Campaign manifest already exists: {output}")
    if not 1 <= len(missions) <= MAX_MISSIONS:
        raise ValueError(f"Supply 1 to {MAX_MISSIONS} ordered missions.")
    if len(campaign_id) > MAX_ID_LENGTH or any(len(mission_id) > MAX_ID_LENGTH for mission_id, _ in missions):
        raise ValueError(f"Campaign and mission IDs may contain at most {MAX_ID_LENGTH} characters.")

    inputs, rows = {}, []
    for mission_id, relative in missions:
        path = maps.plain(parent.joinpath(*_map_path(relative).parts))
        if path not in inputs:
            inputs[path] = _map_digest(path)
        rows.append({"id": mission_id, "map": relative, "sha256": inputs[path][0]})
    definition = campaign.load_manifest({"schema": 1, "campaign_id": campaign_id,
                                         "mission_type": "invasion", "missions": rows})
    data = (json.dumps(definition.as_dict(), indent=2, ensure_ascii=True) + "\n").encode("utf-8")
    if len(data) > MAX_MANIFEST_BYTES:
        raise ValueError("Campaign manifest exceeds the 256 KiB managed reader limit.")

    draft = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", prefix=".campaign-", suffix=".tmp",
                                         dir=parent, delete=False) as stream:
            draft = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        for path, (_, signature) in inputs.items():
            if maps.signature(maps.plain(path).lstat()) != signature:
                raise OSError(f"Map changed before manifest publication: {path}")
        checked_output(output, read_only_roots)
        current = maps.plain(parent).stat()
        if (current.st_dev, current.st_ino) != parent_id:
            raise OSError("Campaign folder changed before manifest publication.")
        # Publish complete bytes without overwriting a concurrent winner.
        # Windows rename refuses an existing destination. POSIX rename doesn't.
        if os.name == "nt":
            os.rename(draft, output)
            draft = None
        else:
            os.link(draft, output)
    finally:
        if draft is not None:
            draft.unlink(missing_ok=True)
    return {"manifest": str(output), "manifest_sha256": hashlib.sha256(data).hexdigest(),
            "campaign_id": definition.campaign_id, "mission_count": len(rows)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False, epilog=(
        "Supply 1 to 512 missions in play order. IDs use up to 128 ASCII letters, digits or ._-, "
        "beginning with a letter or digit. Use local .map paths relative to the manifest folder "
        "with '/' separators and at most 1024 UTF-16 code units. Maps must be 35,000 to 9,000,000 "
        "bytes. The manifest may be up to 256 KiB. This command hashes already converted maps "
        "without launching them and prints the SHA-256 of the exact written JSON. "
        "Keep the manifest bytes unchanged to retain progress."))
    parser.add_argument("--output", required=True, type=Path, help="Fresh local .json path in an existing author folder.")
    parser.add_argument("--campaign-id", required=True)
    parser.add_argument("--mission", required=True, action="append", nargs=2, metavar=("ID", "MAP"),
                        help="Repeat this pair in play order.")
    parser.add_argument("--protect", action="append", default=[], type=Path, metavar="ROOT",
                        help="Keep additional game or content roots read-only.")
    args = parser.parse_args(argv)
    try:
        installed = importer.detect_installs()
        roots = [*args.protect, importer.default_store(), *installed.get("sh1de", ())]
        for target in installed.get("shcde", ()):
            roots.extend(protected_roots(shc_root=target))
        result = create_campaign(args.output, args.campaign_id, args.mission, read_only_roots=roots)
    except (OSError, ValueError) as error:
        parser.exit(1, f"Campaign manifest refused: {error}\n")
    print(json.dumps(result, indent=2, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
