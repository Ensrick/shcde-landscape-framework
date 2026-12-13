"""Read-only plans for narrowly verified native SEA4 replay.

The original singleton APIs retain their exact seven-layer profile contract.
The additive observed dispatcher admits only the measured horizontal straight3
and L5 orientation. It neither copies water payloads nor executes native calls;
other water and mixed terrain remain unsupported.
"""
from dataclasses import dataclass
import hashlib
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


def _connected_shape(points):
    """Only the measured orientation, translated freely; no rotation inference."""
    points = tuple(sorted(points, key=lambda p: (p[1], p[0])))
    if len(set(points)) != len(points) or len(points) not in (3, 5):
        raise ValueError('Connected sea requires one measured straight3 or L5 component.')
    left, top = (min((x for x, y in points)), min((y for x, y in points)))
    offsets = tuple(((x - left, y - top) for x, y in points))
    if offsets == ((0, 0), (1, 0), (2, 0)):
        return 'straight3'
    if offsets == ((0, 0), (1, 0), (2, 0), (2, 1), (2, 2)):
        return 'L5'
    raise ValueError('Connected sea shape/orientation is not the measured straight3 or L5.')

def _comparison_cells(points):
    """Union the old 5x5 scopes, including all measured connected effects."""
    cells = {
        (x + dx, y + dy)
        for x, y in points
        for dx in range(-2, 3)
        for dy in range(-2, 3)
    }
    return tuple(sorted(cells, key=lambda point: (point[1], point[0])))

def _observation_effects(cells, observations):
    baselines = {identity: baseline for identity, width, baseline, profile in _LAYERS}
    return tuple(
        (identity, tuple(xy for xy, value in zip(cells, values) if value != baselines[identity]))
        for identity, width, values in observations
    )

def _check_plan_signatures(signatures, *, label):
    for signature in signatures:
        if (type(signature) is not tuple or len(signature) != 4
                or any(type(value) is not int or value < 0 for value in signature)):
            raise ValueError(label + ' signatures must be immutable identity tuples.')


def _check_observation_rows(cells, observations, *, label):
    """Share exact field/type/extent validation; family semantics remain separate."""
    if type(observations) is not tuple or len(observations) != len(_LAYERS):
        raise ValueError(label + ' needs all seven immutable source observations.')
    for observation, (identity, width, baseline, profile) in zip(observations, _LAYERS):
        if type(observation) is not tuple or len(observation) != 3:
            raise ValueError(label + ' observation must be immutable.')
        observed_id, observed_width, values = observation
        field_matches = (type(observed_id) is int and type(observed_width) is int
                         and (observed_id, observed_width) == (identity, width))
        values_match = (
            type(values) is tuple and len(values) == len(cells)
            and all(type(value) is int and 0 <= value < (1 << (8 * width)) for value in values)
        )
        if not field_matches or not values_match:
            raise ValueError(label + ' observation field/extent differs.')


def _observation_hashes(observations):
    return {
        str(identity): hashlib.sha256(
            b''.join(value.to_bytes(width, 'little') for value in values)
        ).hexdigest()
        for identity, width, values in observations
    }


@dataclass(frozen=True)
class ConnectedSeaPlan:
    """Measured straight3/L5 replay with immutable actual source observations.

    The seven source fields are read at their full extent with CRC, then captured
    over the union of the cells' existing 5x5 comparison domains. The exact
    nonbaseline effect coordinates are retained too. No shape-specific target
    postprofile, display-bit normalization or alternate replay order is used.
    Signatures remain caller bookends and are omitted from the semantic receipt.
    """
    source_signature: tuple
    target_signature: tuple
    shape: str
    source_cells: tuple
    target_cells: tuple
    comparison_cells: tuple
    observations: tuple
    effect_cells: tuple

    def __post_init__(self):
        _check_plan_signatures((self.source_signature, self.target_signature), label="Connected sea")
        if type(self.source_cells) is not tuple or type(self.target_cells) is not tuple:
            raise ValueError('Connected sea cells must be immutable tuples.')
        for cell in (*self.source_cells, *self.target_cells):
            if type(cell) is not tuple or len(cell) != 3 or any((type(v) is not int for v in cell)):
                raise ValueError('Connected sea cells require exact integer geometry.')
        points = tuple(((x, y) for x, y, ordinal in self.source_cells))
        if points != tuple(sorted(points, key=lambda p: (p[1], p[0]))) or self.shape != _connected_shape(points):
            raise ValueError('Connected sea cells are not in the measured deterministic order.')
        expected_source = tuple(((x, y, _ordinal(x, y, 400)) for x, y in points))
        expected_target = tuple(
            (x + 200, y + 200, geometry.crusader_cell_ordinal(x + 200, y + 200))
            for x, y in points
        )
        if self.source_cells != expected_source or self.target_cells != expected_target:
            raise ValueError('Connected sea source/target geometry is inconsistent.')
        for x, y in points:
            for dx in (-8, 8):
                for dy in (-8, 8):
                    _ordinal(x + dx, y + dy, 400)
        if type(self.comparison_cells) is not tuple or self.comparison_cells != _comparison_cells(points):
            raise ValueError('Connected sea comparison domain is incomplete.')
        _check_observation_rows(self.comparison_cells, self.observations, label="Connected sea")
        if (type(self.effect_cells) is not tuple
                or self.effect_cells != _observation_effects(self.comparison_cells, self.observations)):
            raise ValueError('Connected sea exact effect union differs from observations.')

    def as_dict(self):
        """Stable semantic witness; values are bound by exact little-endian hashes."""
        fields = _observation_hashes(self.observations)
        return {
            'kind': 'connected_sea4', 'shape': self.shape, 'mapper': 4,
            'source': [{'x': x, 'y': y, 'ordinal': ordinal} for x, y, ordinal in self.source_cells],
            'target': [{'x': x, 'y': y, 'ordinal': ordinal} for x, y, ordinal in self.target_cells],
            'comparison': {
                'source_coordinates': [{'x': x, 'y': y} for x, y in self.comparison_cells],
                'source_fields_sha256': fields,
                'source_effect_coordinates': {
                    str(identity): [{'x': x, 'y': y} for x, y in cells]
                    for identity, cells in self.effect_cells
                },
            },
        }

def _check_connected_occupancy(layers, points, size, *, label="Connected sea"):
    for x, y in points:
        for dy in range(-8, 9):
            for dx in range(-8, 9):
                ordinal = _ordinal(x + dx, y + dy, size)
                if any((_word(layers[identity], ordinal, 2) for identity in _OCCUPANCY)):
                    raise ValueError(label + ' safety neighborhood is occupied.')

def prepare_sea_replay(source, template):
    """Add observed straight3/L5 plans; retain the original singleton callable.

    Only freely translated measured orientations are admitted, with one exact
    sea component, flat nonsea height/default8 and visual0 around it, and empty
    occupancy neighborhoods. Unsupported shapes, square9, mixed words, rivers
    and shared0x80 refuse. The target must have the exact dry replay precondition.
    This neither writes data nor executes native code.
    """
    source = maps.plain(Path(source))
    template = maps.plain(Path(template))
    if source.suffix.casefold() != '.map' or template.suffix.casefold() != '.map':
        raise ValueError('SEA4 planning requires source and template .map files.')
    physical = terrain.inspect_physical_terrain(source)
    counts = physical['unsupported_feature_counts']
    if counts['sea'] in (0, 1):
        return prepare_sea(source, template)
    if counts['river'] or counts['impassable_bit_0x80'] or counts['sea'] not in (3, 5):
        raise ValueError('Only isolated sea, measured straight3 or L5 are supported; other water refuses.')
    source_signature = tuple(physical['source_signature'])
    target_signature = maps.signature(template.lstat())
    source_layers = _read_source(source, source_signature)
    ordinals = []
    for ordinal, (word,) in enumerate(struct.iter_unpack('<I', source_layers[1003])):
        if word & 1:
            if word != 1:
                raise ValueError('Connected sea centers require the exact uncombined word1.')
            ordinals.append(ordinal)
    points = tuple(sorted((_coordinates(o) for o in ordinals), key=lambda p: (p[1], p[0])))
    if len(points) != counts['sea']:
        raise ValueError('Source changed during connected sea enumeration.')
    shape = _connected_shape(points)
    cells = _comparison_cells(points)
    _check_connected_occupancy(source_layers, points, 400)
    centers = set(points)
    for x, y in cells:
        ordinal = _ordinal(x, y, 400)
        expected_height = 0 if (x, y) in centers else 8
        surface = tuple(_word(source_layers[identity], ordinal, 1) for identity in (1005, 1045, 1037))
        if surface != (expected_height, expected_height, 0):
            raise ValueError('Connected sea requires the measured flat source height/default/visual domain.')
        if _word(source_layers[1003], ordinal, 4) not in ((1,) if (x, y) in centers else (0, 32768)):
            raise ValueError('Connected sea comparison domain has an unmeasured physical word.')
    observations = tuple(
        (identity, width, tuple(_word(source_layers[identity], _ordinal(x, y, 400), width) for x, y in cells))
        for identity, width, baseline, profile in _LAYERS
    )
    target_layers = _read_target(template, target_signature)
    _check_connected_occupancy(target_layers, tuple(((x + 200, y + 200) for x, y in points)), 800)
    for x, y in cells:
        ordinal = geometry.crusader_cell_ordinal(x + 200, y + 200)
        if any(_word(target_layers[identity], ordinal, width) != baseline
               for identity, width, baseline, profile in _LAYERS):
            raise ValueError('Connected sea target differs from the exact dry staged reset.')
    _same(source, source_signature)
    _same(template, target_signature)
    return ConnectedSeaPlan(
        source_signature, tuple(target_signature), shape,
        tuple((x, y, _ordinal(x, y, 400)) for x, y in points),
        tuple((x + 200, y + 200, geometry.crusader_cell_ordinal(x + 200, y + 200)) for x, y in points),
        cells, observations, _observation_effects(cells, observations),
    )

def check_sea_replay(path, plan):
    """Compare observed connected fields exactly; never mask display differences."""
    if isinstance(plan, SeaPlan):
        return check_sea_profile(path, plan)
    if not isinstance(plan, ConnectedSeaPlan):
        raise ValueError('An immutable admitted sea plan is required.')
    path = maps.plain(Path(path))
    signature = maps.signature(path.lstat())
    layers = _read_target(path, signature)
    _check_connected_occupancy(layers, tuple(((x, y) for x, y, ordinal in plan.target_cells)), 800)
    for identity, width, values in plan.observations:
        for (x, y), expected in zip(plan.comparison_cells, values):
            actual = _word(layers[identity], geometry.crusader_cell_ordinal(x + 200, y + 200), width)
            if actual != expected:
                raise ValueError(
                    f'Connected sea source/target field mismatch in section {identity + 2000} '
                    f'at ({x + 200},{y + 200}).'
                )
    _same(path, signature)
