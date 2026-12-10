"""Read-only plans for measured singleton, straight3 and one bent3 river replay.

Source v202 and target v236 active400 use the existing shared CRC/geometry
readers. Native replay must reproduce six fields exactly and the qualified
physical halo land substitution only. This module neither writes maps nor
loads native code; returning a plan is not permission to publish.
"""
from dataclasses import dataclass
from pathlib import Path

import sh1de_sea_plan as common
import sh1de_terrain_transfer as terrain

_FIELDS = tuple((identity, width) for identity, width, _, _ in common._LAYERS)
_RIVER = 0x00100000
_LAND = 0x00008000
_SHAPES = {((0, 0),): "single", ((0, 0), (1, 0), (2, 0)): "straight3",
           ((0, 0), (1, 0), (1, 1)): "bent3"}


def _ordered(values):
    return tuple(sorted(values, key=lambda p: (p[1], p[0])))


def _region(cells, radius):
    if radius == 2:
        return common._comparison_cells(tuple((x, y) for x, y, _ in cells))
    return _ordered({(x + dx, y + dy) for x, y, _ in cells
                     for dy in range(-radius, radius + 1) for dx in range(-radius, radius + 1)})


def _signature(value):
    common._check_plan_signatures((value,), label="River")


def _cells(value, size):
    if type(value) is not tuple or not value or len(value) > 3:
        raise ValueError("Only one river center or a measured three-cell shape is admitted.")
    for item in value:
        if type(item) is not tuple or len(item) != 3 or any(type(v) is not int for v in item):
            raise ValueError("River cells require immutable integer x/y/ordinal triples.")
        x, y, at = item
        if common._ordinal(x, y, size) != at:
            raise ValueError("River cell ordinal differs from its geometry.")
        for dx in (-8, 8):
            for dy in (-8, 8):
                common._ordinal(x + dx, y + dy, size)
    if value != tuple(sorted(set(value), key=lambda p: (p[1], p[0]))):
        raise ValueError("River cells must be unique and in y/x replay order.")


def _shape(cells):
    x0, y0, _ = cells[0]
    normalized = tuple((x - x0, y - y0) for x, y, _ in cells)
    if normalized not in _SHAPES:
        raise ValueError("Only measured single, straight3 or bent3 river shapes are admitted.")
    return _SHAPES[normalized]


def _field_hashes(observations):
    return common._observation_hashes(observations)


@dataclass(frozen=True)
class RiverPlan:
    """Bounded source observations and one exact mapper 14 replay request set.

    Signatures bind source/template bookends; they are omitted from as_dict so
    a correctly center-reset stage can be compared semantically. Observations
    are immutable ordered source-ID/width/value tuples over the five-by-five
    union. Returning a plan is not permission to publish: final native target
    verification must match every field, including all captured derived values.
    """
    source_signature: tuple
    target_signature: tuple
    source_cells: tuple
    target_cells: tuple
    comparison_cells: tuple
    observations: tuple

    def __post_init__(self):
        _signature(self.source_signature)
        _signature(self.target_signature)
        _cells(self.source_cells, 400)
        _cells(self.target_cells, 800)
        _shape(self.source_cells)
        expected_target = tuple((x + 200, y + 200, common.geometry.crusader_cell_ordinal(x + 200, y + 200))
                                for x, y, _ in self.source_cells)
        if self.target_cells != expected_target or self.comparison_cells != _region(self.source_cells, 2):
            raise ValueError("River translation/comparison coordinates differ from the qualified geometry.")
        if type(self.comparison_cells) is not tuple or any(type(p) is not tuple or len(p) != 2 or
                any(type(v) is not int for v in p) for p in self.comparison_cells):
            raise ValueError("River comparison coordinates must be immutable.")
        common._check_observation_rows(self.comparison_cells, self.observations, label="River")
        _validate_source(self)

    @property
    def shape(self):
        return _shape(self.source_cells)

    @property
    def normalization_coordinates(self):
        centers = {(x, y) for x, y, _ in self.source_cells}
        return _ordered(set(_region(self.source_cells, 1)) - centers)

    @property
    def expected_target_observations(self):
        # Exact replacement at the audited halo only. No ignored bits/fields,
        # XOR mask, blanket zero normalization or resource interpretation.
        halo = set(self.normalization_coordinates)
        return tuple((identity, width, tuple(_LAND if identity == 1003 and xy in halo else value
                      for xy, value in zip(self.comparison_cells, values)))
                     for identity, width, values in self.observations)

    @property
    def effect_cells(self):
        return common._observation_effects(self.comparison_cells, self.observations)

    def as_dict(self):
        """Fresh semantic receipt; no input paths or file signatures escape."""
        def cells(rows):
            return [{"x": x, "y": y, "ordinal": at} for x, y, at in rows]
        def coordinates(rows):
            return [{"x": x, "y": y} for x, y in rows]
        return {"kind": "river14", "shape": self.shape, "mapper": 14,
                "source": cells(self.source_cells), "target": cells(self.target_cells),
                "comparison": {"source_coordinates": coordinates(self.comparison_cells),
                               "source_fields_sha256": _field_hashes(self.observations),
                               "source_effect_coordinates": {str(identity): coordinates(rows) for identity, rows in self.effect_cells}},
                "target_logic": {"source_section": 1003, "target_section": 3003,
                                 "rule": "qualified_nonriver_halo_0_to_land32768",
                                 "source_word": 0, "target_word": _LAND,
                                 "source_coordinates": coordinates(self.normalization_coordinates),
                                 "expected_fields_sha256": _field_hashes(self.expected_target_observations)}}


def _validate_source(plan):
    fields = {identity: values for identity, _, values in plan.observations}
    centers = {(x, y) for x, y, _ in plan.source_cells}
    halo = set(plan.normalization_coordinates)
    for i, xy in enumerate(plan.comparison_cells):
        center = xy in centers
        expected = _RIVER if center else 0 if xy in halo else _LAND
        if fields[1003][i] != expected:
            raise ValueError("Source river logic is not the exact center/halo/land tuple.")
        if (fields[1005][i], fields[1045][i], fields[1037][i]) != (0 if center else 8, 8, 0):
            raise ValueError("Source river height/default/visual tuple differs.")
        derived = fields[1006][i], fields[1007][i], fields[1030][i]
        if center and derived != (0, 0, 0):
            raise ValueError("Source river center derived fields differ from the measured tuple.")
        if not center and xy not in halo and derived != (0, 16, 255):
            raise ValueError("Source river effect exterior differs from the dry baseline.")
        if xy in halo and (derived[0] not in (0, 8) or derived[1] not in (16, 17, 18, 19) or not 0 < derived[2] < 255):
            raise ValueError("Source river halo derived fields are outside the measured semantic domain.")
    # Halo cliff/display/path values are still captured, not normalized or
    # guessed. Final target verification must reproduce each actual source value.


def _clear(layers, cells, size):
    common._check_connected_occupancy(layers, tuple((x, y) for x, y, _ in cells), size, label="River")


def _observations(layers, cells, size):
    return tuple((identity, width, tuple(common._word(layers[identity], common._ordinal(x, y, size), width)
                 for x, y in _region(cells, 2))) for identity, width in _FIELDS)


def prepare_river(source, target):
    """Prepare only single, straight3 or measured bent3, or None if no river is present.

    The shared readers require source 202 / target 236, active 400, exact CRC/widths
    for all seven fields and both occupancy layers. Whole-source sea/impassable
    exclusions and mixed/multiple/unmeasured river components refuse. Template
    effects must genuinely be dry; reset only current 3005 centers 0 to 8, retaining
    default 3045=8. No map bytes are written and no native function is called.
    """
    source, target = common.maps.plain(Path(source)), common.maps.plain(Path(target))
    if source.suffix.casefold() != ".map" or target.suffix.casefold() != ".map":
        raise ValueError("River planning requires source/target .map files.")
    physical = terrain.inspect_physical_terrain(source)
    counts = physical["unsupported_feature_counts"]
    if counts["sea"] or counts["impassable_bit_0x80"]:
        raise ValueError("Mixed sea/river or impassable features are outside this river contract.")
    if not counts["river"]:
        return None
    if counts["river"] not in (1, 3):
        raise ValueError("Only one river center or a measured three-cell shape is admitted.")
    ss, ts = tuple(physical["source_signature"]), common.maps.signature(target.lstat())
    layers = common._read_source(source, ss)
    source_cells = tuple((*common._coordinates(at), at) for at in physical["sample_ordinals"]["river"])
    _cells(source_cells, 400)
    _shape(source_cells)
    _clear(layers, source_cells, 400)
    target_cells = tuple((x + 200, y + 200, common.geometry.crusader_cell_ordinal(x + 200, y + 200))
                         for x, y, _ in source_cells)
    plan = RiverPlan(ss, tuple(ts), source_cells, target_cells, _region(source_cells, 2), _observations(layers, source_cells, 400))
    target_layers = common._read_target(target, ts)
    try:
        for x, y, _ in target_cells:
            common._check_surface(target_layers, x, y, 800, sea=False)
    except ValueError as error:
        raise ValueError("River replay requires the exact dry target precondition.") from error
    common._same(source, ss)
    common._same(target, ts)
    return plan


def check_river_profile(path, plan):
    """Require the exact target-native result, permitting only audited halo land.

    A fresh saved/reopened file has its own bookends. The caller authenticates
    provenance and recomputes the plan from the same source/staged bindings.
    This checks the effect union and occupancy, not pixels, all outside geometry,
    other entity classes or a live-game lifetime/authority contract.
    """
    if not isinstance(plan, RiverPlan):
        raise ValueError("An actual immutable RiverPlan is required.")
    path = common.maps.plain(Path(path))
    signature = common.maps.signature(path.lstat())
    layers = common._read_target(path, signature)
    _clear(layers, plan.target_cells, 800)
    _check_expected(layers, plan)
    common._same(path, signature)


def _check_expected(layers, plan):
    """Pure predicate shared by the file checker and focused numeric tests."""
    target_coordinates = tuple((x + 200, y + 200) for x, y in plan.comparison_cells)
    for identity, width, values in plan.expected_target_observations:
        for (x, y), expected in zip(target_coordinates, values):
            actual = common._word(layers[identity], common._ordinal(x, y, 800), width)
            if actual != expected:
                raise ValueError("Target river field differs: " + str(identity + 2000) + " at " + str((x, y)))
