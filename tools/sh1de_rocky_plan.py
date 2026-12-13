"""Read-only plan for the measured flat, singleton ROCKY10 stencil.

This owns only nine source/target cells. Other geometry, decorative stone,
placements, native execution and publication remain with their existing owners.
The closed native keep/objective composition included a separate STONES11 cell;
accepting a feature without that decoration is not additional native proof.
"""
from dataclasses import dataclass
from pathlib import Path

import sh1de_sea_plan as common
import sh1de_terrain_transfer as terrain

_FIELDS = tuple((identity, width) for identity, width, _, _ in common._LAYERS)
_PATH = (247, 239, 223, 251, 0, 191, 253, 254, 127)


def _cells(value, size):
    if type(value) is not tuple or len(value) != 1:
        raise ValueError("Rocky replay requires one immutable center.")
    cell = value[0]
    if type(cell) is not tuple or len(cell) != 3 or any(type(v) is not int for v in cell):
        raise ValueError("Rocky center requires integer x/y/ordinal values.")
    x, y, ordinal = cell
    if common._ordinal(x, y, size) != ordinal:
        raise ValueError("Rocky center ordinal differs from its geometry.")
    for dx in (-8, 8):
        for dy in (-8, 8):
            common._ordinal(x + dx, y + dy, size)


def _region(cells):
    x, y, _ = cells[0]
    return tuple((x + dx, y + dy) for dy in range(-1, 2) for dx in range(-1, 2))


@dataclass(frozen=True)
class RockyPlan:
    """Immutable source/template bookends and exact seven-field observations.

    Source 202/400 maps to target 236/400 with the established +200 coordinates.
    All nine cells must finish unchanged in all seven fields; there is no reset,
    masking or normalization. Signatures are metadata bookends, not locks or
    cryptographic provenance. The caller must authenticate/recompute this plan
    and check both native saves before publication. Other source eligibility,
    full visual preservation and resource admission remain independent checks.
    """
    source_signature: tuple
    target_signature: tuple
    source_cells: tuple
    target_cells: tuple
    comparison_cells: tuple
    observations: tuple

    def __post_init__(self):
        common._check_plan_signatures((self.source_signature, self.target_signature), label="Rocky")
        _cells(self.source_cells, 400)
        _cells(self.target_cells, 800)
        x, y, _ = self.source_cells[0]
        expected = ((x + 200, y + 200, common._ordinal(x + 200, y + 200, 800)),)
        if self.target_cells != expected or self.comparison_cells != _region(self.source_cells):
            raise ValueError("Rocky translation/comparison coordinates differ.")
        if type(self.comparison_cells) is not tuple or any(type(p) is not tuple or len(p) != 2
                or any(type(v) is not int for v in p) for p in self.comparison_cells):
            raise ValueError("Rocky comparison coordinates must be immutable integers.")
        common._check_observation_rows(self.comparison_cells, self.observations, label="Rocky")
        expected_fields = {
            1003: (32768,) * 4 + (0x8080,) + (32768,) * 4,
            1005: (8,) * 9, 1045: (8,) * 9, 1006: (0,) * 9,
            1007: (16,) * 4 + (0x810,) + (16,) * 4,
            1030: _PATH, 1037: (0,) * 9,
        }
        if any(values != expected_fields[identity] for identity, _, values in self.observations):
            raise ValueError("Rocky source differs from the exact flat dry8 seven-field stencil.")

    @property
    def expected_target_observations(self):
        return self.observations

    def as_dict(self):
        """Fresh semantic receipt, excluding paths and mutable file bookends."""
        def cells(rows):
            return [{"x": x, "y": y, "ordinal": at} for x, y, at in rows]
        return {"kind": "flat_rocky10", "mapper": 10,
                "source": cells(self.source_cells), "target": cells(self.target_cells),
                "comparison": {"source_coordinates": [{"x": x, "y": y} for x, y in self.comparison_cells],
                               "source_fields_sha256": common._observation_hashes(self.observations)}}


def prepare_rocky(source, target):
    """Return the exact singleton plan, or None when no 0x80 cell exists.

    The whole-source census excludes sea, river, unqualified iron and multiple
    0x80 cells. The sole center must be the complete word0x8080; its 3x3 stencil
    and empty 17x17 occupancy are exact. This does not whitelist other unlisted
    flags elsewhere. The target requires the shared stronger dry5x5/empty17x17
    precondition. A disjoint visual64 stone is neither required nor painted by
    this plan; its preservation belongs to the complete visual transfer check.
    Readers require exact sizes/CRC/version. No files or native state change.
    """
    source, target = common.maps.plain(Path(source)), common.maps.plain(Path(target))
    if source.suffix.casefold() != ".map" or target.suffix.casefold() != ".map":
        raise ValueError("Rocky planning requires source/target .map files.")
    physical = terrain.inspect_physical_terrain(source)
    counts = physical["unsupported_feature_counts"]
    if counts["sea"] or counts["river"] or physical["unclassified_bit_0x80000_count"]:
        raise ValueError("Sea, river and unqualified iron are outside the Rocky contract.")
    count = counts["impassable_bit_0x80"]
    if not count:
        return None
    if count != 1:
        raise ValueError("Rocky replay requires exactly one whole-source 0x80 cell.")
    ss, ts = tuple(physical["source_signature"]), common.maps.signature(target.lstat())
    layers = common._read_source(source, ss)
    at = physical["sample_ordinals"]["impassable_bit_0x80"][0]
    x, y = common._coordinates(at)
    source_cells = ((x, y, at),)
    _cells(source_cells, 400)
    common._check_connected_occupancy(layers, ((x, y),), 400, label="Rocky")
    points = _region(source_cells)
    observations = tuple((identity, width, tuple(common._word(layers[identity], common._ordinal(xx, yy, 400), width)
                         for xx, yy in points)) for identity, width in _FIELDS)
    tx, ty = x + 200, y + 200
    plan = RockyPlan(ss, tuple(ts), source_cells, ((tx, ty, common._ordinal(tx, ty, 800)),), points, observations)
    target_layers = common._read_target(target, ts)
    common._check_surface(target_layers, tx, ty, 800, sea=False)
    common._same(source, ss)
    common._same(target, ts)
    return plan


def check_rocky_profile(path, plan):
    """Check each saved/reopened file against all captured fields, read-only.

    Requires an actual immutable plan. The caller owns source/staged provenance;
    this fresh file has its own identity bookends. Only the nine-cell stencil
    and 17x17 occupancy are checked, not full-map equality, unrelated native
    changes, all placements, pixels or gameplay. No differences are normalized.
    """
    if not isinstance(plan, RockyPlan):
        raise ValueError("An actual immutable RockyPlan is required.")
    path = common.maps.plain(Path(path))
    signature = common.maps.signature(path.lstat())
    layers = common._read_target(path, signature)
    common._check_connected_occupancy(layers, tuple((x, y) for x, y, _ in plan.target_cells), 800, label="Rocky")
    _check_expected(layers, plan)
    common._same(path, signature)


def _check_expected(layers, plan):
    for identity, width, values in plan.expected_target_observations:
        for (x, y), expected in zip(plan.comparison_cells, values):
            actual = common._word(layers[identity], common._ordinal(x + 200, y + 200, 800), width)
            if actual != expected:
                raise ValueError("Target rocky field differs: " + str(identity + 2000) + " at " + str((x + 200, y + 200)))
