"""Transfer only verified SH1:DE visual terrain bytes to a separate Crusader map.

The initial domain is raw native base (0), dirt-tool (2), grass-tool (16) and
coarse-stone-tool (64), verified by matched native editor strokes. Other bytes
refuse. Physical flags,
heights, graphics IDs, resources, objects and events remain the template's state;
this component does not establish coherent gameplay or complete map conversion.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import sh1de_height_transfer as geometry
import sh1de_map_inventory as maps
from sh1de_map_payload import SectionReader, encode_dcl_runs
import shcde_map_rewrite as crusader

SUPPORTED_TYPES = frozenset({0, 2, 16, 64})
SOURCE_SECTION = 1037
TARGET_SECTION = 3037


def convert_terrain_layer(source, target):
    """Embed known one-byte visual types unchanged; retain outer target cells.

    The qualified ordinal geometry is shared with the height component. These
    bytes are NOT a substitute for Logic1003/3003 physical properties, nor for
    either engine's atlas-dependent graphics IDs or derived rendering caches.
    Visual byte zero does not establish passable land or absence of water.
    """
    if not isinstance(source, bytes) or len(source) != geometry.SOURCE_CELLS:
        raise ValueError("Source terrain layer must contain exactly 80400 immutable bytes.")
    unknown = sorted(set(source) - SUPPORTED_TYPES)
    if unknown:
        raise ValueError("Unsupported source terrain types: " + ", ".join(f"0x{value:02x}" for value in unknown))
    return geometry.embed_height_layer(source, target)


def _same(path, signature):
    if maps.signature(maps.plain(path).lstat()) != signature:
        raise ValueError("Map changed during terrain preparation or encoding.")


def prepare_terrain(source, template):
    """Return (immutable-byte replacements, metadata), without publishing a file.

    This supports one atomic composition with other verified components: merge
    the returned {3037: bytes} with nonconflicting replacement IDs, recheck both
    metadata signatures, and call the existing transactional writer once with
    expected_signature=metadata['target_signature']. Signatures are in-memory
    identity/size/mtime tuples; they are not cryptographic or hostile-write locks.
    Do not silently let one component replace another component's section.
    """
    source = maps.plain(Path(source))
    template = maps.plain(Path(template))
    if source.suffix.casefold() != ".map" or template.suffix.casefold() != ".map":
        raise ValueError("Select a Stronghold source and Crusader template .map.")
    source_signature = maps.signature(source.lstat())
    target_signature = maps.signature(template.lstat())
    with SectionReader(source, max_output_bytes=geometry.SOURCE_CELLS) as reader:
        if reader.directory_version != 202:
            raise ValueError("Terrain preparation requires audited Stronghold version 202.")
        size = reader.read(1050)
        if not size.raw_size_validated or size.data != struct.pack("<I", 400):
            raise ValueError("Stronghold raw section 1050 must declare active size 400.")
        source_size_offset = next(row.absolute_offset for row in reader.sections if row.section_id == 1050)
        del size
        value = reader.read(SOURCE_SECTION)
        if not value.crc_verified or len(value.data) != geometry.SOURCE_CELLS:
            raise ValueError("Expected a CRC-verified 80400-byte Stronghold terrain layer.")
        data = value.data
        source_crc = value.actual_crc32
        header_hash = reader.header_sha256
        del value
    _same(source, source_signature)
    # Reuse the exact common active-size/header guard; no change to the height
    # component or the generic map reader/writer is needed for this operation.
    header_offset, target_size_offset = geometry._target_size(template, target_signature)
    original, info = crusader.read_section(template, TARGET_SECTION,
                                           max_section_bytes=geometry.TARGET_CELLS, with_info=True)
    if not info["crc_verified"] or len(original) != geometry.TARGET_CELLS:
        raise ValueError("Expected a CRC-verified 320800-byte Crusader terrain layer.")
    converted = convert_terrain_layer(data, original)
    _same(source, source_signature)
    _same(template, target_signature)
    metadata = {"source": str(source), "template": str(template), "source_version": 202, "target_version": 236,
                "active_size": 400, "source_signature": source_signature, "target_signature": target_signature,
                "source_header_sha256": header_hash, "source_raw_size_offset": source_size_offset,
                "target_raw_size_offset": target_size_offset, "target_header_world_size_offset": header_offset,
                "source_section": SOURCE_SECTION, "target_section": TARGET_SECTION,
                "source_crc32": source_crc, "source_sha256": hashlib.sha256(data).hexdigest(),
                "source_type_counts": dict(sorted(Counter(data).items())),
                "transferred_cells": geometry.SOURCE_CELLS, "outer_target_cells_preserved": 240400,
                "physical_logic_transferred": False, "graphics_ids_transferred": False,
                "elevation_transferred": False, "derived_rendering_verified": False,
                "full_map_converted": False, "gameplay_verified": False}
    return {TARGET_SECTION: converted}, metadata


def transfer_terrain(source, template, output, *, protected_roots=()):
    """Publish a new visual-terrain-only map through the existing verified writer.

    Inputs stay intact. Output must be a fresh independent .map; callers supply
    protected game/content roots, discovered automatically by the source CLI.
    All other target sections stay byte-exact, including environment-sensitive
    physical/height/graphics state. Qualify their coherence separately before use.
    """
    if Path(output).suffix.casefold() != ".map":
        raise ValueError("Choose a separate output .map file.")
    replacements, metadata = prepare_terrain(source, template)
    source = Path(metadata["source"])

    def compress(data):
        _same(source, metadata["source_signature"])
        packed = encode_dcl_runs(data, max_input_bytes=geometry.TARGET_CELLS,
                                 max_output_bytes=geometry.TARGET_CELLS * 9 // 8 + 16)
        _same(source, metadata["source_signature"])
        return packed

    _same(source, metadata["source_signature"])
    metadata["map"] = crusader.rewrite_map(template, output, replacements, compressor=compress,
                                           protected_roots=(*protected_roots, source),
                                           max_section_bytes=geometry.TARGET_CELLS,
                                           expected_signature=metadata["target_signature"])
    return metadata


def main(argv=None):
    from local_installer import discover_installs
    from sh1de_output_paths import protected_roots

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--template", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        games = discover_installs()
        roots = [Path(path) for path in games.get("sh1de", ())]
        for path in games.get("shcde", ()):
            roots.extend(protected_roots(shc_root=Path(path)))
        receipt = transfer_terrain(args.source, args.template, args.output, protected_roots=roots)
    except (ValueError, OSError) as error:
        print(json.dumps({"error": str(error), "full_map_converted": False}))
        return 1
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
