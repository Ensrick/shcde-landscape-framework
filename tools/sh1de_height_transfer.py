"""Transfer verified SH1:DE height layers into a separate Crusader map.

Accepts v202 SH1 and v236/tag4036 Crusader maps with matching active size
160, 200, 300 or 400. An explicit original-v201 height profile admits only the
measured 300/400 role combinations, without native normalization. Both height
layers follow native-authored coordinate witnesses.
Terrain types, logic, objects, events and other template sections are
unchanged. A successful height transfer does not establish playability.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import sh1de_map_inventory as maps
from sh1de_map_payload import SectionReader, encode_dcl_runs
import shcde_map_rewrite as crusader

SOURCE_CELLS = 80400
TARGET_CELLS = 320800
ACTIVE_SIZE = 400
SUPPORTED_ACTIVE_SIZES = (160, 200, 300, ACTIVE_SIZE)
HEIGHT_SECTIONS = ((1005, 3005), (1045, 3045))
DEFAULT_SOURCE_PROFILE = "sh1de-202"
LEGACY_HEIGHT_PROFILE = "sh1de-201-height"
SOURCE_PROFILES = (DEFAULT_SOURCE_PROFILE, LEGACY_HEIGHT_PROFILE)
# These combinations have genuine original201/native202 height comparisons.
# They admit numeric geometry only, not an invasion role or other source fields.
_LEGACY_HEIGHT_ROLE_SIZES = frozenset({(400, (0, 3)), (400, (3, 1)), (300, (3, 1))})


def crusader_cell_ordinal(x, y):
    """Locate an absolute tile coordinate in Crusader's 800-row diamond."""
    if not 0 <= y < 800:
        raise ValueError("Tile is outside the Crusader storage diamond.")
    width = 2 * min(y + 1, 800 - y)
    first_x = (800 - width) // 2
    if not first_x <= x < first_x + width:
        raise ValueError("Tile is outside the Crusader storage diamond.")
    row = y * (y + 1) if y < 400 else TARGET_CELLS - (800 - y) * (801 - y)
    return row + x - first_x


def _validate_active_size(active_size):
    if type(active_size) is not int or active_size not in SUPPORTED_ACTIVE_SIZES:
        raise ValueError("Height transfer requires active size 160, 200, 300 or 400.")


def _source_cell_ordinal(x, y):
    row = y * (y + 1) if y < 200 else SOURCE_CELLS - (400 - y) * (401 - y)
    first_x = 199 - y if y < 200 else y - 200
    return row + x - first_x


def embed_height_layer(source, target, *, active_size=ACTIVE_SIZE):
    """Copy only the centered active diamond into an immutable target layer.

    Stronghold and Crusader store their full 400- and 800-row diamonds at all
    qualified sizes. Native asymmetric markers used the same (+200,+200)
    offset. Inactive Crusader cells retain the template bytes.
    """
    _validate_active_size(active_size)
    if not isinstance(source, bytes) or len(source) != SOURCE_CELLS:
        raise ValueError("Source height layer must contain exactly 80400 immutable bytes.")
    if not isinstance(target, bytes) or len(target) != TARGET_CELLS:
        raise ValueError("Target height layer must contain exactly 320800 immutable bytes.")
    result = bytearray(target)
    margin = (400 - active_size) // 2
    for local_y in range(active_size):
        width = 2 * min(local_y + 1, active_size - local_y)
        first_x = (400 - width) // 2
        y = local_y + margin
        source_offset = _source_cell_ordinal(first_x, y)
        destination = crusader_cell_ordinal(first_x + 200, y + 200)
        result[destination:destination + width] = source[source_offset:source_offset + width]
    return bytes(result)


def _same(path, signature):
    if maps.signature(maps.plain(path).lstat()) != signature:
        raise ValueError("Map changed during height extraction or encoding.")


def _read_height_planes(reader, active_size):
    layers, checks = {}, []
    size = reader.read(1050)
    if not size.raw_size_validated or size.data != struct.pack("<I", active_size):
        raise ValueError(f"Stronghold raw section 1050 must declare active size {active_size}.")
    size_offset = next(item.absolute_offset for item in reader.sections if item.section_id == 1050)
    header_hash = reader.header_sha256
    for source_id, _ in HEIGHT_SECTIONS:
        value = reader.read(source_id)
        if not value.crc_verified or len(value.data) != SOURCE_CELLS:
            raise ValueError("Expected a CRC-verified 80400-byte Stronghold height layer.")
        layers[source_id] = value.data
        checks.append({"section": source_id, "bytes": len(value.data), "crc32": value.actual_crc32,
                       "sha256": hashlib.sha256(value.data).hexdigest(), "crc_verified": True})
    return layers, checks, header_hash, size_offset


def _source_heights(path, active_size=ACTIVE_SIZE):
    with SectionReader(path, max_output_bytes=SOURCE_CELLS) as reader:
        if reader.directory_version != 202:
            raise ValueError("Height transfer requires the audited Stronghold map version 202.")
        return _read_height_planes(reader, active_size)


def _legacy_height_role(path, signature, active_size):
    with path.open("rb") as stream:
        if maps.signature(os.fstat(stream.fileno())) != signature:
            raise ValueError("Stronghold map changed before its legacy role read.")
        header = maps.HeaderReader(stream, signature[2])
        position = 4
        for _ in range(4):
            position += 4 + header.word(position)
        if header.word(position) < 8:
            raise ValueError("Original v201 height source lacks its measured role pair.")
        role = (header.word(position + 4), header.word(position + 8))
        if (active_size, role) not in _LEGACY_HEIGHT_ROLE_SIZES:
            raise ValueError("Original v201 height role and size are outside the measured profile.")
        if maps.signature(os.fstat(stream.fileno())) != signature:
            raise ValueError("Stronghold map changed during its legacy role read.")
    return role


def _legacy_source_heights(path, active_size, signature):
    with SectionReader(path, max_output_bytes=SOURCE_CELLS) as reader:
        if reader.directory_version != 201:
            raise ValueError("The explicit original v201 height profile requires actual map version 201.")
        role = _legacy_height_role(path, signature, active_size)
        return (*_read_height_planes(reader, active_size), role)


def _validate_source_profile(source_profile, active_size):
    if type(source_profile) is not str or source_profile not in SOURCE_PROFILES:
        raise ValueError("Select a supported explicit height source profile.")
    if source_profile == LEGACY_HEIGHT_PROFILE and active_size not in (300, 400):
        raise ValueError("The original v201 height profile supports only active sizes 300 and 400.")

def _target_size(path, signature, active_size=ACTIVE_SIZE):
    layout = crusader.inspect_file(path)
    blocks = layout["preamble_block_bytes"]
    if blocks[5] < 84:
        raise ValueError("Crusader sixth preamble block lacks the audited world-size field.")
    world_offset = 4 + sum(4 + size for size in blocks[:5]) + 4 + 80
    with path.open("rb") as stream:
        if maps.signature(os.fstat(stream.fileno())) != signature:
            raise ValueError("Crusader map changed before its header size read.")
        header = maps.HeaderReader(stream, signature[2])
        if header.word(world_offset) != active_size:
            raise ValueError(f"Crusader header world size must agree with raw section 1050 at {active_size}.")
        if maps.signature(os.fstat(stream.fileno())) != signature:
            raise ValueError("Crusader map changed during its header size read.")
    size, info = crusader.read_section(path, 1050, max_section_bytes=4, with_info=True)
    if not info["raw_size_validated"] or size != struct.pack("<I", active_size):
        raise ValueError(f"Crusader raw section 1050 must declare active size {active_size}.")
    _same(path, signature)
    return world_offset, info["absolute_offset"]


def prepare_heights(source, template, *, active_size=ACTIVE_SIZE, source_profile=DEFAULT_SOURCE_PROFILE):
    """Read two height planes for one rewrite, preserving the actual source version.

    Default v202 behavior is unchanged. The opt-in sh1de-201-height profile
    recognizes only measured original201 role/size pairs and two CRC-verified
    planes. It neither normalizes a source map nor admits scenario, physical
    terrain, placement, rendering or native-loading compatibility.
    """
    _validate_active_size(active_size)
    _validate_source_profile(source_profile, active_size)
    source = maps.plain(Path(source))
    template = maps.plain(Path(template))
    if any(path.suffix.casefold() != ".map" for path in (source, template)):
        raise ValueError("Select Stronghold and Crusader template .map files.")
    source_signature = maps.signature(source.lstat())
    target_signature = maps.signature(template.lstat())
    legacy = source_profile == LEGACY_HEIGHT_PROFILE
    if legacy:
        layers, checks, source_header, source_size_offset, source_role = _legacy_source_heights(
            source, active_size, source_signature)
    else:
        layers, checks, source_header, source_size_offset = _source_heights(source, active_size)
    _same(source, source_signature)
    target_header_offset, target_size_offset = _target_size(template, target_signature, active_size)
    replacements = {}
    for source_id, target_id in HEIGHT_SECTIONS:
        existing, info = crusader.read_section(template, target_id, max_section_bytes=TARGET_CELLS, with_info=True)
        if not info["crc_verified"] or len(existing) != TARGET_CELLS:
            raise ValueError("Expected a CRC-verified 320800-byte Crusader height layer.")
        replacements[target_id] = embed_height_layer(layers[source_id], existing, active_size=active_size)
    _same(source, source_signature)
    _same(template, target_signature)
    active_cells = active_size * (active_size + 2) // 2
    details = {"source_version": 201 if legacy else 202, "target_version": 236, "active_size": active_size,
               "source": str(source), "source_header_sha256": source_header, "source_layers": checks,
               "source_raw_size_offset": source_size_offset, "target_raw_size_offset": target_size_offset,
               "target_header_world_size_offset": target_header_offset,
               "layer_mapping": [{"source": a, "target": b} for a, b in HEIGHT_SECTIONS],
               "transferred_cells_per_layer": active_cells,
               "outer_target_cells_preserved_per_layer": TARGET_CELLS - active_cells}
    if legacy:
        details.update(source_profile=source_profile, source_role=list(source_role), native_normalization_used=False)
    return replacements, details, source_signature, target_signature


def transfer_heights(source, template, output, *, protected_roots=(), active_size=ACTIVE_SIZE,
                     source_profile=DEFAULT_SOURCE_PROFILE):
    """Write a new height-only map, preserving inputs and opaque template state.

    Source layers are immutable verified snapshots. File identity/size/mtime
    bookends cover extraction and encoding. The existing writer verifies target
    CRCs, encoded round trips and target identity before atomic no-overwrite
    publication. Callers must supply protected roots.
    """
    if Path(output).suffix.casefold() != ".map":
        raise ValueError("Select an output .map file.")
    source = maps.plain(Path(source))
    template = maps.plain(Path(template))
    profile_options = {"source_profile": source_profile} if source_profile != DEFAULT_SOURCE_PROFILE else {}
    replacements, details, source_signature, target_signature = prepare_heights(
        source, template, active_size=active_size, **profile_options)

    def compress(data):
        _same(source, source_signature)
        packed = encode_dcl_runs(data, max_input_bytes=TARGET_CELLS,
                                 max_output_bytes=TARGET_CELLS * 9 // 8 + 16)
        _same(source, source_signature)
        return packed

    receipt = crusader.rewrite_map(template, output, replacements, compressor=compress,
                                  protected_roots=(*protected_roots, source), max_section_bytes=TARGET_CELLS,
                                  expected_signature=target_signature)
    return {**details, "map": receipt, "full_map_converted": False, "native_loading_verified": False,
            "gameplay_verified": False}


def main(argv=None):
    from local_installer import discover_installs
    from sh1de_output_paths import protected_roots

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--template", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--active-size", type=int, choices=SUPPORTED_ACTIVE_SIZES, default=ACTIVE_SIZE)
    parser.add_argument("--source-profile", choices=SOURCE_PROFILES, default=DEFAULT_SOURCE_PROFILE,
                        help="Explicit height-only source contract; original v201 is never selected automatically.")
    args = parser.parse_args(argv)
    try:
        games = discover_installs()
        roots = [Path(path) for path in games.get("sh1de", ())]
        for path in games.get("shcde", ()):
            roots.extend(protected_roots(shc_root=Path(path)))
        receipt = transfer_heights(args.source, args.template, args.output, protected_roots=roots,
                                   active_size=args.active_size, source_profile=args.source_profile)
    except (ValueError, OSError) as error:
        print(json.dumps({"error": str(error), "full_map_converted": False}))
        return 1
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
