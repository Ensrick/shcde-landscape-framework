"""Read-only explicit legacy201/active300 pre-keep Marsh planning.

The source-bound mask is partial, never a whole-terrain algorithm. It requires
the existing completed Ford and no-Marsh keep proofs, but selects the original
verified Ford artifact as its writable preimage. Native-kept maps only establish
exclusion support. No private fixture hash, opaque record or derived field is
copied, and this module supplies neither a writer nor native launch authority.
"""
from collections import Counter
from dataclasses import dataclass
import hashlib
from pathlib import Path
import struct

import sh1de_legacy_keep as keep

ford, numeric, river, height = keep.ford, keep.numeric, keep.river, keep.height
_require = river._require
PROFILE = "sh1de-201-prekeep-marsh300"
MARSH_BIT = 0x20000000
DRY = (0, 8, 8, 0x8000, 0, 16, 255, 0, 0, 0, 0)
MARSH = (0, 8, 8, 0x20008000, 0, 16, 255, 0, 0, 0, 0)
MAX_CELLS = 9654  # Tested native work ceiling, not a required source count.


def _protected(path):
    """Marsh owns no building records/references; retain their stored bytes too."""
    path = keep.maps.plain(Path(path))
    return (*keep._protected(path),
            *(row for row in numeric._protected(path) if row[0] in (3012, 4013)))


def _mask_sha256(values):
    digest = hashlib.sha256()
    for value in sorted(values):
        digest.update(struct.pack("<I", value))
    return digest.hexdigest()


def _sample(fields, occupancy, at):
    return ford._sample(fields[:7], at) + ford._occ(occupancy, at)


def _validate_planes(fields, occupancy, cells, *, target=False):
    spec = keep.FIELDS if target else numeric.FIELDS
    _require(type(fields) is tuple and len(fields) == len(spec)
             and all(type(raw) is bytes and len(raw) == cells * width
                     for raw, (_, width) in zip(fields, spec, strict=True)),
             "Marsh requires complete immutable CRC-verified field extents.")
    _require(type(occupancy) is tuple and len(occupancy) == 4
             and all(type(raw) is bytes and len(raw) == cells * 2 for raw in occupancy),
             "Marsh requires four complete immutable occupancy planes.")


def _derive_cells(source, source_occ, base, base_occ, kept, kept_occ,
                  geometry_support, marker_support):
    """Classify every source Marsh word; unsupported contexts remain held.

    All neighborhoods use the complete 11-value tuple. No global target palette
    whitelist is imposed: only selected radius-one contexts must be exact DRY.
    The 3934 byte offsets are deliberately not treated as map-cell ordinals.
    """
    _validate_planes(source, source_occ, height.SOURCE_CELLS)
    _validate_planes(base, base_occ, height.TARGET_CELLS, target=True)
    _validate_planes(kept, kept_occ, height.TARGET_CELLS, target=True)
    pairs = dict(numeric._pairs())
    selected, held = [], []
    prekeep = postkeep = geometry_holds = marker_holds = 0
    cache = ({}, {}, {})

    def sample(which, at):
        if at not in cache[which]:
            fields, occupancy = ((source, source_occ), (base, base_occ), (kept, kept_occ))[which]
            cache[which][at] = _sample(fields, occupancy, at)
        return cache[which][at]

    for before, (word,) in enumerate(struct.iter_unpack("<I", source[3])):
        if not word & MARSH_BIT:
            continue
        after = pairs.get(before)
        reason = None
        observed = sample(0, before)
        if after is None:
            reason = "outside-active300"
        elif any(observed[7:]):
            reason = "source-center-occupied"
        elif observed != MARSH:
            reason = "unmeasured-source-marsh-tuple"
        elif sample(1, after) != DRY:
            reason = "prekeep-center-not-dry"
        else:
            x, y = keep.keep._coordinates(before)
            positions = tuple((x + dx, y + dy) for dy in (-1, 0, 1) for dx in (-1, 0, 1))
            if not all(keep.keep._inside_active(xx, yy, 300) for xx, yy in positions):
                reason = "radius-one-exits-active300"
            else:
                local = tuple(keep.keep._ordinal(xx, yy) for xx, yy in positions)
                if not all(sample(0, at) in (DRY, MARSH) for at in local):
                    reason = "unmeasured-source-radius-one"
                elif not all(sample(1, pairs[at]) == DRY for at in local):
                    reason = "prekeep-radius-one-not-dry"
                else:
                    prekeep += 1
                    if not all(sample(2, pairs[at]) == DRY for at in local):
                        reason = "native-kept-radius-one-not-dry"
                    else:
                        postkeep += 1
                        geometry = after in geometry_support
                        marker = after in marker_support
                        geometry_holds += int(geometry)
                        marker_holds += int(marker)
                        if geometry or marker:
                            reason = ("keep-geometry-and-3036-support" if geometry and marker else
                                      "keep-geometry-support" if geometry else "keep-3036-support")
        if reason is None:
            selected.append((before, after, observed))
        else:
            held.append((before, after, reason))
    _require(0 < len(selected) <= MAX_CELLS, "Marsh has no eligible cells or exceeds the tested native work ceiling.")
    selected.sort(key=lambda row: row[1])
    counts = (("source_marsh_centers", len(selected) + len(held)),
              ("prekeep_candidates", prekeep), ("postkeep_candidates", postkeep),
              ("geometry_holds", geometry_holds), ("marker_holds", marker_holds))
    return tuple(selected), tuple(held), counts


def _support(keep_plan, observed_aux):
    """Derive D4 and both auxiliary write unions from current completed keep."""
    reverse = {target: source for source, target in numeric._pairs()}
    positions = []
    for at in keep_plan.stencil:
        _require(at in reverse, "Keep dirt support exits active300.")
        positions.append(keep.keep._coordinates(reverse[at]))
    geometry = set()
    for x, y in positions:
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                _require(keep.keep._inside_active(x + dx, y + dy, 300),
                         "Keep radius-four support exits active300.")
                geometry.add(height.crusader_cell_ordinal(x + dx + 200, y + dy + 200))
    supports = (set(), set())
    for observed in observed_aux:
        _require(type(observed) is tuple and len(observed) == 2, "Keep auxiliary pair is missing.")
        for number, (left, right, (section, width, extent)) in enumerate(
                zip(keep_plan.auxiliary, observed, keep.AUX, strict=True)):
            _require(type(left) is bytes and type(right) is bytes and len(left) == len(right) == extent,
                     "Keep auxiliary support extent differs.")
            fmt = "<H" if width == 2 else "<B"
            supports[number].update(at for at, ((a,), (b,)) in enumerate(
                zip(struct.iter_unpack(fmt, left), struct.iter_unpack(fmt, right), strict=True)) if a != b)
    return frozenset(geometry), tuple(frozenset(row) for row in supports)


@dataclass(frozen=True)
class LegacyMarshPlan:
    bindings: tuple
    base: Path
    source: Path
    kept_fresh: Path
    base_fields: tuple
    base_aux: tuple
    protected: tuple
    role: bytes
    cells: tuple
    held: tuple
    geometry_support: frozenset
    keep_aux_support: tuple
    inherited_producers: tuple
    census: tuple

    def __post_init__(self):
        _require(type(self.bindings) is tuple and self.bindings
                 and all(isinstance(row, ford._Binding) for row in self.bindings)
                 and all(isinstance(path, Path) and path.is_absolute()
                         for path in (self.base, self.source, self.kept_fresh)), "Marsh requires immutable complete input bindings.")
        bound = {row.path for row in self.bindings}
        _require({self.base, self.source, self.kept_fresh}.issubset(bound), "Marsh map binding is missing.")
        _require(type(self.base_fields) is tuple and len(self.base_fields) == 9
                 and all(type(raw) is bytes and len(raw) == height.TARGET_CELLS * width
                         for raw, (_, width) in zip(self.base_fields, keep.FIELDS, strict=True)), "Marsh base fields differ.")
        _require(type(self.base_aux) is tuple and len(self.base_aux) == 2
                 and all(type(raw) is bytes and len(raw) == extent
                         for raw, (_, _, extent) in zip(self.base_aux, keep.AUX, strict=True))
                 and type(self.protected) is tuple and len(self.protected) == 26
                 and all(type(row) is tuple for row in self.protected)
                 and {row[0] for row in self.protected} == set(keep.PROTECTED) | {3012, 4013}
                 and type(self.role) is bytes and self.role == b"\x03\x00\x00\x00\x01" + bytes(21),
                 "Marsh base auxiliary/protected/role state differs.")
        _require(type(self.geometry_support) is frozenset
                 and all(type(at) is int and 0 <= at < height.TARGET_CELLS for at in self.geometry_support)
                 and type(self.keep_aux_support) is tuple and len(self.keep_aux_support) == 2
                 and all(type(rows) is frozenset and all(type(at) is int and 0 <= at < extent // width for at in rows)
                         for rows, (_, width, extent) in zip(self.keep_aux_support, keep.AUX, strict=True)), "Marsh keep support is malformed.")
        _require(type(self.inherited_producers) is tuple and len(self.inherited_producers) == 11
                 and len(set(self.inherited_producers)) == 11
                 and all(type(row) is tuple and len(row) == 2 and all(type(n) is int and n > 0 for n in row)
                         for row in self.inherited_producers), "Marsh requires eleven distinct inherited native lifetimes.")
        pairs = dict(numeric._pairs())
        _require(type(self.cells) is tuple and 0 < len(self.cells) <= MAX_CELLS
                 and all(type(row) is tuple and len(row) == 3 and type(row[0]) is int and type(row[1]) is int
                         and pairs.get(row[0]) == row[1] and type(row[2]) is tuple and row[2] == MARSH
                         and all(type(n) is int for n in row[2]) for row in self.cells)
                 and [row[1] for row in self.cells] == sorted({row[1] for row in self.cells}), "Marsh cells are malformed or exceed the work ceiling.")
        selected = {row[1] for row in self.cells}
        _require(not selected.intersection(self.geometry_support | self.keep_aux_support[0]), "Marsh cells overlap protected keep support.")
        _require(type(self.held) is tuple
                 and all(type(row) is tuple and len(row) == 3 and type(row[0]) is int and 0 <= row[0] < height.SOURCE_CELLS
                         and (row[1] is None or type(row[1]) is int and pairs.get(row[0]) == row[1])
                         and type(row[2]) is str and row[2] for row in self.held)
                 and len({row[0] for row in (*self.cells, *self.held)}) == len(self.cells) + len(self.held), "Marsh held census is malformed.")
        _require(type(self.census) is tuple and all(type(row) is tuple and len(row) == 2
                 and type(row[0]) is str and type(row[1]) is int and row[1] >= 0 for row in self.census)
                 and len(dict(self.census)) == len(self.census)
                 and set(dict(self.census)) == {"source_marsh_centers", "prekeep_candidates", "postkeep_candidates", "geometry_holds", "marker_holds"}
                 and dict(self.census)["source_marsh_centers"] == len(self.cells) + len(self.held)
                 and len(self.cells) <= dict(self.census)["postkeep_candidates"] <= dict(self.census)["prekeep_candidates"] <= len(self.cells) + len(self.held)
                 and max(dict(self.census)["geometry_holds"], dict(self.census)["marker_holds"]) <= dict(self.census)["postkeep_candidates"], "Marsh source census differs.")

    @property
    def tick_limit(self):
        return 2 + 4 * len(self.cells)

    @property
    def mask_sha256(self):
        return _mask_sha256(row[1] for row in self.cells)

    def require_unchanged(self):
        for row in self.bindings:
            row.check()

    def expected_fields(self):
        """Only selected logical words change; all other complete planes persist."""
        logic = bytearray(self.base_fields[3])
        for _, at, _ in self.cells:
            _require(struct.unpack_from("<I", logic, at * 4)[0] == DRY[3], "Marsh logical preimage is not DRY.")
            struct.pack_into("<I", logic, at * 4, MARSH[3])
        return (*self.base_fields[:3], bytes(logic), *self.base_fields[4:])

    def as_dict(self):
        def declared(path):
            return next(row.public() for row in self.bindings if row.path == path)
        return {"source_profile": PROFILE, "inputs": self.bindings[0].public(),
                "source": declared(self.source), "prekeep": declared(self.base),
                "native_kept_fresh": declared(self.kept_fresh), "active_size": 300,
                "selected_cells": len(self.cells), "mask_sha256_le32_sorted_ordinals": self.mask_sha256,
                "tick_limit": self.tick_limit, "source_census": dict(self.census),
                "held_count": len(self.held), "held_reasons": dict(sorted(Counter(row[2] for row in self.held).items())),
                "geometry_support": {"count": len(self.geometry_support), "sha256": _mask_sha256(self.geometry_support)},
                "keep_aux_support": {str(section): {"count": len(rows), "offset_unit": "UInt16 cell" if width == 2 else "byte",
                    "sha256_le32_offsets": _mask_sha256(rows)} for rows, (section, width, _) in zip(self.keep_aux_support, keep.AUX, strict=True)},
                "full_conversion_verified": False, "gameplay_verified": False, "rendering_verified": False,
                "keep_after_marsh_qualified": False, "source_units_replayed": False}


def prepare_legacy_marsh(inputs):
    """Authenticate actual Ford/keep completion, then derive a pre-keep mask.

    The external owner must join and retire the inherited OS lifetimes. Receipt
    JSON and this plan alone are not launch or downstream keep authority.
    """
    value, outer = river._read_receipt(inputs)
    _require(value.get("schema") == "legacy-marsh-inputs/1", "Select the explicit legacy Marsh schema.")
    bindings = [ford._Binding.read(inputs, outer["sha256"])]

    def bind(declared):
        declared = river._public_pin(declared)
        row = ford._Binding.read(declared["path"], declared["sha256"])
        _require(row.public() == declared, "Marsh input pin differs.")
        previous = next((item for item in bindings if item.path == row.path), None)
        _require(previous is None or previous == row, "Conflicting Marsh input binding.")
        if previous is None:
            bindings.append(row)
        return row

    keep_inputs = bind(value.get("keep_inputs"))
    receipts = value.get("keep_receipts")
    _require(type(receipts) is dict and set(receipts) == set(keep.PHASES), "Marsh needs all five completed no-Marsh keep receipts.")
    receipt_bindings = {phase: bind(receipts[phase]) for phase in keep.PHASES}
    keep_plan = keep.prepare_legacy_keep(keep_inputs.path)
    completion = keep.check_legacy_keep_completion(keep_plan, {phase: row.path for phase, row in receipt_bindings.items()})
    _require(completion.get("legacy_keep_verified") is True and completion.get("independent_reference_verified") is True,
             "No-Marsh keep completion is missing.")
    for row in keep_plan.bindings:
        bind(row.public())
    outputs, producer_ids = {}, set(keep_plan.inherited_producers)
    for phase, row in receipt_bindings.items():
        record, _ = river._read_receipt(row.path)
        outputs[phase] = bind(record["converted"])
        producer = river._producer(record["producer"])
        _require(producer not in producer_ids, "Marsh inherited a reused native lifetime.")
        producer_ids.add(producer)
    _require(len(producer_ids) == 11 and outputs["fresh"].public() == completion["fresh_output"], "Marsh inherited completion differs.")
    base = keep_plan.base
    source = keep_plan.source
    base_fields = keep._fields(base)
    _require(base_fields == keep_plan.fields and keep._aux(base) == keep_plan.auxiliary,
             "Marsh selected pre-keep input differs from verified Ford.")
    numeric._require_clean_template(base, keep.maps.signature(base.lstat()))
    _require(not any(word & MARSH_BIT for word, in struct.iter_unpack("<I", base_fields[3])), "Marsh requires a pre-Marsh base.")
    source_fields, source_occ = ford._read_source(source)
    base_occ = ford._target_occupancy(base)
    fresh = outputs["fresh"].path
    fresh_fields = keep._fields(fresh)
    fresh_occ = ford._target_occupancy(fresh)
    observed_aux = tuple(keep._aux(outputs[phase].path) for phase in keep.PHASES)
    geometry, auxiliary_support = _support(keep_plan, observed_aux)
    cells, held, census = _derive_cells(source_fields, source_occ, base_fields, base_occ,
                                       fresh_fields, fresh_occ, geometry, auxiliary_support[0])
    plan = LegacyMarshPlan(tuple(bindings), base, source, fresh, base_fields, keep_plan.auxiliary,
                           _protected(base), keep._role(base), cells, held, geometry,
                           auxiliary_support, tuple(sorted(producer_ids)), census)
    plan.require_unchanged()
    return plan
