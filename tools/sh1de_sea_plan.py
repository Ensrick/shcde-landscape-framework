"""Read-only plan for one exact isolated native SEA4 stroke.

This recognizes the seven-layer singleton witnessed by matched SH1/Crusader
native editor controls and a keep/objective composition. It does not convert
water payloads, execute a stroke, or qualify connected sea, rivers or arbitrary
terrain. The existing visual-only tools are unchanged.
"""
from dataclasses import dataclass
from pathlib import Path
import struct

import sh1de_height_transfer as geometry
import sh1de_map_inventory as maps
from sh1de_map_payload import SectionReader
import sh1de_terrain_transfer as terrain
import shcde_map_rewrite as crusader

# Source IDs normalize only these explicitly verified target tile families.
# Tuple: source ID, element width, dry baseline, SEA4's row-major 5x5 values.
_LAYERS = (
    (1003, 4, 32768, (
        32768, 32768, 32768, 32768, 32768,
        32768, 0, 0, 0, 32768,
        32768, 0, 1, 0, 32768,
        32768, 0, 0, 0, 32768,
        32768, 32768, 32768, 32768, 32768,
    )),
    (1005, 1, 8, (
        8, 8, 8, 8, 8,
        8, 8, 8, 8, 8,
        8, 8, 0, 8, 8,
        8, 8, 8, 8, 8,
        8, 8, 8, 8, 8,
    )),
    (1045, 1, 8, (
        8, 8, 8, 8, 8,
        8, 8, 8, 8, 8,
        8, 8, 0, 8, 8,
        8, 8, 8, 8, 8,
        8, 8, 8, 8, 8,
    )),
    (1006, 1, 0, (
        0, 0, 0, 0, 0,
        0, 8, 8, 0, 0,
        0, 8, 0, 0, 0,
        0, 0, 0, 0, 0,
        0, 0, 0, 0, 0,
    )),
    (1007, 2, 16, (
        16, 16, 16, 16, 16,
        16, 19, 18, 16, 16,
        16, 17, 256, 16, 16,
        16, 16, 16, 16, 16,
        16, 16, 16, 16, 16,
    )),
    (1030, 1, 255, (
        255, 255, 255, 255, 255,
        255, 247, 239, 223, 255,
        255, 251, 0, 191, 255,
        255, 253, 254, 127, 255,
        255, 255, 255, 255, 255,
    )),
    (1037, 1, 0, (
        0, 0, 0, 0, 0,
        0, 0, 0, 0, 0,
        0, 0, 0, 0, 0,
        0, 0, 0, 0, 0,
        0, 0, 0, 0, 0,
    )),
)
_OCCUPANCY = (1004, 1012)


@dataclass(frozen=True)
class SeaPlan:
    """Immutable source/template binding plus the one semantic replay operation.

    Signatures are identity/size/mtime tuples and must be rechecked before each
    publication/use; they are not cryptographic locks against hostile writes.
    as_dict omits signatures/paths so a clean template and its exactly restored
    staged surface have the same semantic receipt. This plan neither admits
    additional placements nor replaces their independent owner/occupancy checks.
    """
    source_signature: tuple
    target_signature: tuple
    source_x: int
    source_y: int
    source_ordinal: int
    target_x: int
    target_y: int
    target_ordinal: int

    def __post_init__(self):
        for signature in (self.source_signature, self.target_signature):
            if type(signature) is not tuple or len(signature) != 4 or any(type(value) is not int or value < 0 for value in signature):
                raise ValueError("SEA4 signatures must be immutable four-integer identity tuples.")
        values = (self.source_x, self.source_y, self.source_ordinal,
                  self.target_x, self.target_y, self.target_ordinal)
        if any(type(value) is not int for value in values):
            raise ValueError("SEA4 geometry requires exact integers.")
        if (self.target_x, self.target_y) != (self.source_x + 200, self.source_y + 200) or \
                self.source_ordinal != _ordinal(self.source_x, self.source_y, 400) or \
                self.target_ordinal != geometry.crusader_cell_ordinal(self.target_x, self.target_y):
            raise ValueError("SEA4 plan geometry is inconsistent.")
        for dx in (-8, 8):
            for dy in (-8, 8):
                _ordinal(self.source_x + dx, self.source_y + dy, 400)

    def as_dict(self):
        """Return a fresh JSON-safe semantic receipt, with only known typed fields."""
        return {"kind": "isolated_sea4", "mapper": 4,
                "source": {"x": self.source_x, "y": self.source_y, "ordinal": self.source_ordinal},
                "target": {"x": self.target_x, "y": self.target_y, "ordinal": self.target_ordinal}}


def _ordinal(x, y, size):
    if not 0 <= y < size:
        raise ValueError("SEA4 neighborhood is outside the storage diamond.")
    width = 2 * min(y + 1, size - y)
    first = (size - width) // 2
    if not first <= x < first + width:
        raise ValueError("SEA4 neighborhood is outside the storage diamond.")
    row = y * (y + 1) if y < size // 2 else size * (size + 2) // 2 - (size - y) * (size - y + 1)
    return row + x - first


def _coordinates(ordinal):
    offset = 0
    for y in range(400):
        width = 2 * min(y + 1, 400 - y)
        if offset <= ordinal < offset + width:
            return (400 - width) // 2 + ordinal - offset, y
        offset += width
    raise ValueError("SEA4 source ordinal is outside the storage diamond.")


def _same(path, signature):
    if maps.signature(maps.plain(path).lstat()) != signature:
        raise ValueError("Map changed during SEA4 planning or verification.")


def _read_source(path, signature):
    data = {}
    with SectionReader(path, max_output_bytes=geometry.SOURCE_CELLS * 4) as reader:
        if reader.directory_version != 202:
            raise ValueError("SEA4 requires audited Stronghold version 202.")
        active = reader.read(1050)
        if not active.raw_size_validated or active.data != struct.pack("<I", 400):
            raise ValueError("SEA4 requires raw source active size 400.")
        for identity, width in [(i, w) for i, w, _, _ in _LAYERS] + [(i, 2) for i in _OCCUPANCY]:
            value = reader.read(identity)
            if not value.crc_verified or len(value.data) != geometry.SOURCE_CELLS * width:
                raise ValueError("SEA4 source layer needs CRC and exact extent: " + str(identity))
            data[identity] = value.data
    _same(path, signature)
    return data


def _read_target(path, signature):
    geometry._target_size(path, signature)
    data = {}
    for identity, width in [(i, w) for i, w, _, _ in _LAYERS] + [(i, 2) for i in _OCCUPANCY]:
        native_id = identity + 2000
        value, info = crusader.read_section(path, native_id,
                                           max_section_bytes=geometry.TARGET_CELLS * width, with_info=True)
        if not info["crc_verified"] or len(value) != geometry.TARGET_CELLS * width:
            raise ValueError("SEA4 target layer needs CRC and exact extent: " + str(native_id))
        data[identity] = value
    _same(path, signature)
    return data


def _word(data, ordinal, width):
    return int.from_bytes(data[ordinal * width:(ordinal + 1) * width], "little")


def _check_surface(layers, x, y, size, *, sea):
    # The native proof guards occupancy across 17x17, and the seven surface
    # families only across the 5x5 effect. Outside geometry may legitimately vary.
    for dy in range(-8, 9):
        for dx in range(-8, 9):
            ordinal = _ordinal(x + dx, y + dy, size)
            for identity in _OCCUPANCY:
                if _word(layers[identity], ordinal, 2) != 0:
                    raise ValueError("SEA4 17x17 neighborhood is occupied: " + str(identity))
            if abs(dx) > 2 or abs(dy) > 2:
                continue
            for identity, width, baseline, expected in _LAYERS:
                value = expected[(dy + 2) * 5 + dx + 2] if sea and abs(dx) <= 2 and abs(dy) <= 2 else baseline
                if _word(layers[identity], ordinal, width) != value:
                    raise ValueError("SEA4 exact surface differs: " + str(identity))


def prepare_sea(source, template):
    """Return one exact SEA4 replay plan, or None if no sea is present.

    Source must be v202/400 with CRC-verified 80400-cell physical words. River
    and shared impassable bit 0x80 exclusions refuse globally. One sea-bit cell must
    be the uncombined word 1, its seven-layer 5x5 profile exact, and the whole
    17x17 neighborhood unoccupied. The v236/400 target requires a dry flat 5x5
    baseline and the same empty neighborhood. This is the genuine pre-stroke
    state: transferred height/default center 0 must first be restored to 8.

    Other physical patterns outside this neighborhood are not interpreted or
    admitted as compatible. No-sea returns None without reading target layers;
    the caller still owns its ordinary terrain/placement admission. No file is
    written. Coordinate (+200,+200) uses the independently qualified geometry.
    """
    source = maps.plain(Path(source))
    template = maps.plain(Path(template))
    if source.suffix.casefold() != ".map" or template.suffix.casefold() != ".map":
        raise ValueError("SEA4 planning requires source and template .map files.")
    physical = terrain.inspect_physical_terrain(source)
    counts = physical["unsupported_feature_counts"]
    if counts["river"] or counts["impassable_bit_0x80"]:
        raise ValueError("SEA4 does not admit river or impassable_bit_0x80 features.")
    if not counts["sea"]:
        return None
    if counts["sea"] != 1:
        raise ValueError("SEA4 requires exactly one isolated sea center.")
    source_signature = tuple(physical["source_signature"])
    target_signature = maps.signature(template.lstat())
    ordinal = physical["sample_ordinals"]["sea"][0]
    x, y = _coordinates(ordinal)
    source_layers = _read_source(source, source_signature)
    if _word(source_layers[1003], ordinal, 4) != 1:
        raise ValueError("SEA4 center must be the exact uncombined sea word 1.")
    _check_surface(source_layers, x, y, 400, sea=True)
    target_layers = _read_target(template, target_signature)
    tx, ty = x + 200, y + 200
    _check_surface(target_layers, tx, ty, 800, sea=False)
    _same(source, source_signature)
    _same(template, target_signature)
    return SeaPlan(source_signature, tuple(target_signature), x, y, ordinal,
                   tx, ty, geometry.crusader_cell_ordinal(tx, ty))


def check_sea_profile(path, plan):
    """Verify the exact saved/reopened Crusader SEA4 fields, without native calls.

    Reopened files have new signatures, so the supplied plan binds coordinates,
    not original file identity. Recheck each actual file's own identity bookends
    here; the caller authenticates its provenance and staged/source bindings.
    The exact seven-family 5x5 profile and clear 17x17 occupancy are checked;
    unrelated geometry outside 5x5 may differ. This is no evidence of arbitrary
    water or rendered pixel identity.
    """
    if not isinstance(plan, SeaPlan):
        raise ValueError("An actual immutable SeaPlan is required.")
    path = maps.plain(Path(path))
    signature = maps.signature(path.lstat())
    if (plan.target_x, plan.target_y) != (plan.source_x + 200, plan.source_y + 200) or \
            plan.source_ordinal != _ordinal(plan.source_x, plan.source_y, 400) or \
            plan.target_ordinal != geometry.crusader_cell_ordinal(plan.target_x, plan.target_y):
        raise ValueError("SEA4 plan geometry is inconsistent.")
    layers = _read_target(path, signature)
    _check_surface(layers, plan.target_x, plan.target_y, 800, sea=True)
    _same(path, signature)
