"""Explicit native-owned River14 phase after legacy201/active300 numeric preparation.

This module only reads and verifies maps/receipts. It never writes a terrain
plane, predicts a bank mask, loads a native library or launches a worker.
The caller first verifies the numeric phase, then owns separate bounded stock,
fresh and independent stock-reference processes. Completion requires all seven
fields to agree, not merely a RIVER bit census. Ford, effects, actors, scenarios,
rendered art and complete legacy conversion remain independent held work.
Existing v202/active400 RiverPlan contracts and entrypoints remain unchanged.
"""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import struct
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import sh1de_height_transfer as geometry
import sh1de_legacy_numeric as numeric
import sh1de_map_inventory as maps
from sh1de_map_payload import SectionReader
import sh1de_sea_plan as common

PROFILE = "sh1de-201-river300"
MAX_CENTERS = 5612  # Tested work ceiling, not a map identity or required count.
RIVER = 0x100000
FORD = 0x200000
LAND = 0x8000
MAX_RECEIPT_BYTES = 64 * 1024


def _require(value, message):
    if not value:
        raise ValueError(message)


def _digest(value):
    _require(type(value) is str and len(value) == 64 and all(c in "0123456789abcdef" for c in value),
             "An explicit lowercase SHA-256 pin is required.")


def _public_pin(value):
    _require(type(value) is dict and type(value.get("path")) is str and Path(value["path"]).is_absolute()
             and type(value.get("bytes")) is int and value["bytes"] > 0, "Malformed River artifact pin.")
    _digest(value.get("sha256"))
    return {key: value[key] for key in ("path", "bytes", "sha256")}


def _pin(path, expected=None):
    import shcde_native_replay as native
    if expected is not None:
        _digest(expected)
    return native._pin(Path(path), expected)


def _same_pin(path, expected):
    current = _pin(path, expected["sha256"])
    _require(_public_pin(current) == _public_pin(expected)
             and ("signature" not in expected or current["signature"] == expected["signature"]), "River artifact identity or pin changed.")


def _point_digest(cells):
    return hashlib.sha256(b"".join(struct.pack("<HHI", x, y, at) for x, y, at in cells)).hexdigest()


def _word(data, at):
    return struct.unpack_from("<I", data, at * 4)[0]


def _derive_centers(logic, visual, current, defaults, base_fields):
    """Derive the complete active mask; no private receipt or map ID is used."""
    _require(all(isinstance(value, bytes) for value in (logic, visual, current, defaults)), "Source planes must be immutable bytes.")
    _require(len(logic) == geometry.SOURCE_CELLS * 4 and len(visual) == len(current) == len(defaults) == geometry.SOURCE_CELLS,
             "Unexpected source River layer extent.")
    source, target, ford, held = [], [], [], []
    all_river = sum(bool(word & RIVER) for (word,) in struct.iter_unpack("<I", logic))
    for before, after in numeric._pairs():
        value = _word(logic, before)
        if value & RIVER:
            _require(value == RIVER and visual[before] in (0, 32)
                     and (current[before], defaults[before]) == (0, 8), "Unmeasured source River center tuple.")
            _require((base_fields[0][after], base_fields[1][after], base_fields[2][after], _word(base_fields[3], after)) == (0, 0, 8, 0),
                     "River requires the exact prepared numeric center tuple.")
            x, y = common._coordinates(before)
            source.append((x, y, before)); target.append((x + 200, y + 200, after))
            if visual[before] == 32:
                held.append(after)
        if value & FORD:
            _require(value == FORD, "Unmeasured held Ford source word.")
            ford.append(after)
    _require(all_river == len(target), "Source has River bits outside the active300 domain.")
    _require(0 < len(target) <= MAX_CENTERS, "River work exceeds the explicit one-to-5612-center bound.")
    return tuple(source), tuple(target), tuple(ford), tuple(held)


@dataclass(frozen=True)
class LegacyRiverPlan:
    """Immutable source/base binding for one native-stock-authoritative stage.

    Counts and coordinates are read from the selected source. SHA pins bind
    actual input bytes; signatures detect ordinary identity/metadata drift.
    The caller authenticates numeric-phase provenance and owns native Job,
    CPU/RAM/time/storage limits and process retirement. A plan is not authority.
    """
    source: Path
    base: Path
    source_signature: tuple
    base_signature: tuple
    source_sha256: str
    base_sha256: str
    source_cells: tuple
    target_cells: tuple
    ford_ordinals: tuple
    held_effect_ordinals: tuple
    base_fields: tuple
    protected_base: tuple

    def __post_init__(self):
        _digest(self.source_sha256); _digest(self.base_sha256)
        common._check_plan_signatures((self.source_signature, self.base_signature), label="Legacy River")
        _require(isinstance(self.source, Path) and isinstance(self.base, Path) and self.source.is_absolute() and self.base.is_absolute(),
                 "River input paths must be canonical absolute paths.")
        _require(type(self.source_cells) is tuple and type(self.target_cells) is tuple
                 and 0 < len(self.target_cells) <= MAX_CENTERS and len(self.source_cells) == len(self.target_cells), "Invalid immutable River set.")
        _require(self.target_cells == tuple(sorted(set(self.target_cells), key=lambda row: (row[1], row[0]))), "River centers must be unique y/x ordered triples.")
        pairs = dict(numeric._pairs()); active = set(pairs.values())
        import shcde_native_replay as native
        for src, dst in zip(self.source_cells, self.target_cells, strict=True):
            _require(type(src) is tuple and type(dst) is tuple and len(src) == len(dst) == 3
                     and all(type(value) is int for value in (*src, *dst)), "River cells require immutable integer triples.")
            x, y, at = src; tx, ty, target_at = dst
            _require(common._ordinal(x, y, 400) == at and pairs.get(at) == target_at
                     and (tx, ty) == (x + 200, y + 200), "River translation is not the maintained active300 ordinal join.")
            native._focus300((tx, ty))  # Pure actual worker camera validation.
        _require(self.footprint.issubset(active), "River radius-one union crosses the active300 boundary.")
        _require(type(self.ford_ordinals) is tuple and type(self.held_effect_ordinals) is tuple
                 and all(type(at) is int and at in active for at in (*self.ford_ordinals, *self.held_effect_ordinals))
                 and self.ford_ordinals == tuple(sorted(set(self.ford_ordinals)))
                 and self.held_effect_ordinals == tuple(sorted(set(self.held_effect_ordinals)))
                 and set(self.held_effect_ordinals).issubset({at for _, _, at in self.target_cells})
                 and not set(self.ford_ordinals).intersection(at for _, _, at in self.target_cells), "River/Ford/effect sets disagree.")
        _require(type(self.base_fields) is tuple and len(self.base_fields) == 7
                 and all(isinstance(raw, bytes) and len(raw) == geometry.TARGET_CELLS * width
                         for raw, (_, width) in zip(self.base_fields, numeric.FIELDS, strict=True)), "River base needs seven immutable complete fields.")
        _require(not any(word & (RIVER | FORD) for (word,) in struct.iter_unpack("<I", self.base_fields[3])),
                 "Numeric base already contains River or Ford bits.")
        _require(all((self.base_fields[0][at], self.base_fields[1][at], self.base_fields[2][at], _word(self.base_fields[3], at)) == (0, 0, 8, 0)
                     for _, _, at in self.target_cells), "Invalid numeric center precondition.")
        _require(type(self.protected_base) is tuple and all(type(row) is tuple and all(type(value) in (int, str) for value in row)
                     for row in self.protected_base), "Protected state must be immutable.")

    @property
    def footprint(self):
        return frozenset(common._ordinal(x + dx, y + dy, 800) for x, y, _ in self.target_cells
                         for dx in (-1, 0, 1) for dy in (-1, 0, 1))

    @property
    def tick_limit(self):
        return 4 * len(self.target_cells) + 2

    @property
    def point_sha256(self):
        return _point_digest(self.target_cells)

    def require_unchanged(self):
        for path, digest, signature in ((self.source, self.source_sha256, self.source_signature), (self.base, self.base_sha256, self.base_signature)):
            row = _pin(path, digest)
            _require(row["signature"] == signature, "River input identity or metadata changed.")

    def source_pin(self):
        return {"path": str(self.source), "bytes": self.source_signature[2], "sha256": self.source_sha256}

    def base_pin(self):
        return {"path": str(self.base), "bytes": self.base_signature[2], "sha256": self.base_sha256}

    def as_dict(self):
        return {"source_profile": PROFILE, "active_size": 300, "source": self.source_pin(), "numeric_base": self.base_pin(),
                "center_count": len(self.target_cells), "center_identity_sha256": self.point_sha256, "footprint_count": len(self.footprint),
                "held_ford_count": len(self.ford_ordinals), "held_effect_count": len(self.held_effect_ordinals),
                "full_conversion_verified": False, "gameplay_verified": False, "rendering_verified": False}


def prepare_legacy_river(source, base, *, source_profile, expected_source_sha256, expected_base_sha256):
    """Read-only preflight after the caller's authenticated numeric completion.

    Explicit201/300/role3,1 only. All source RIVER bits are examined; mixed or
    out-of-domain bits refuse. Target entity/reference/event state must remain
    empty before River/Ford/keep composition. No source path data is imported.
    """
    _require(type(source_profile) is str and source_profile == PROFILE, "Select the explicit legacy River profile.")
    _digest(expected_source_sha256); _digest(expected_base_sha256)
    source_pin, base_pin = _pin(source, expected_source_sha256), _pin(base, expected_base_sha256)
    source, base = Path(source_pin["path"]), Path(base_pin["path"])
    _require(source.suffix.casefold() == base.suffix.casefold() == ".map", "River inputs must be .map files.")
    layers, _, _, _, role = geometry._legacy_source_heights(source, 300, source_pin["signature"])
    _require(role == (3, 1), "Legacy River requires the measured original201 invasion role.")
    numeric._require_clean_template(base, base_pin["signature"])
    fields = numeric._read_fields(base)
    with SectionReader(source, max_output_bytes=geometry.SOURCE_CELLS * 4) as reader:
        logic, visual = reader.read(1003), reader.read(1037)
        _require(reader.directory_version == 201 and logic.crc_verified and visual.crc_verified, "Unverified legacy River source.")
    cells = _derive_centers(logic.data, visual.data, layers[1005], layers[1045], fields)
    plan = LegacyRiverPlan(source, base, source_pin["signature"], base_pin["signature"], source_pin["sha256"], base_pin["sha256"],
                           *cells, fields, numeric._protected(base))
    plan.require_unchanged()
    return plan


def _check_fields(plan, fields, protected):
    """Native-owned derived fields are checked, not replaced or masked out."""
    _require(isinstance(plan, LegacyRiverPlan), "A typed LegacyRiverPlan is required.")
    _require(type(fields) is tuple and len(fields) == 7 and all(len(raw) == geometry.TARGET_CELLS * width
             for raw, (_, width) in zip(fields, numeric.FIELDS, strict=True)), "Unexpected complete River output fields.")
    _require(all(fields[k] == plan.base_fields[k] for k in (0, 1, 2, 4, 5)), "Native River changed a held primary/cliff/display plane.")
    _require(protected == plan.protected_base, "Native River changed protected entity/reference/event/scalar state.")
    centers = {at for _, _, at in plan.target_cells}; footprint = plan.footprint
    actual, bank = set(), 0
    for at, ((before,), (after,)) in enumerate(zip(struct.iter_unpack("<I", plan.base_fields[3]), struct.iter_unpack("<I", fields[3]), strict=True)):
        if after & RIVER: actual.add(at)
        _require(not after & FORD, "River phase introduced a held Ford bit.")
        if at in centers:
            _require(before == 0 and after == RIVER, "Native River center word differs.")
        elif before != after:
            _require(at in footprint and before == 0 and after == LAND, "Unmeasured native nonriver logic transition.")
            bank += 1  # Diagnostic result, never an expected mask/count.
    _require(actual == centers, "Native River mask differs from the complete source set.")
    path_changes = [at for at, (before, after) in enumerate(zip(plan.base_fields[6], fields[6], strict=True)) if before != after]
    _require(all(at in footprint for at in path_changes), "Native River changed a field outside its exact radius-one union.")
    _require(all(_word(fields[3], at) == _word(plan.base_fields[3], at) for at in plan.ford_ordinals), "River phase changed a held Ford logical word.")
    return {"native_bank_changes": bank, "native_path_changes": len(path_changes)}


def check_legacy_river_output(plan, path):
    """Verify one native artifact, without claiming a stable/independent result."""
    plan.require_unchanged()
    row = _pin(path); path = Path(row["path"])
    import sh1de_gold_objectives as objectives
    objectives._require_invasion(path, row["signature"])
    fields = numeric._read_fields(path)
    diagnostic = _check_fields(plan, fields, numeric._protected(path))
    _same_pin(path, row); plan.require_unchanged()
    return fields, diagnostic, _public_pin(row)


def _read_receipt(path):
    path = maps.plain(Path(path)); status = path.lstat()
    _require(path.is_file() and 0 < status.st_size <= MAX_RECEIPT_BYTES, "Missing or oversized River receipt.")
    signature = maps.signature(status)
    with path.open("rb") as stream:
        _require(maps.signature(os.fstat(stream.fileno())) == signature, "River receipt changed before reading.")
        raw = stream.read(status.st_size + 1)
        _require(len(raw) == status.st_size and maps.signature(os.fstat(stream.fileno())) == signature, "River receipt changed while reading.")
    _require(maps.signature(path.lstat()) == signature, "River receipt path changed.")
    value = json.loads(raw)
    _require(type(value) is dict, "River receipt must be an object.")
    return value, {"path": str(path), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def _producer(value):
    _require(type(value) is dict and set(value) == {"pid", "creationFileTime"}
             and all(type(value[key]) is int and value[key] > 0 for key in value), "Missing native process identity.")
    return value["pid"], value["creationFileTime"]


def validate_legacy_receipt(plan, receipt, *, phase):
    """Validate source/base/operation claims; actual maps are separately re-read."""
    import shcde_native_replay as native
    _require(type(receipt) is dict and phase in ("stock", "fresh"), "Unknown River receipt phase.")
    _require(receipt.get("schema") == "legacy-river-worker/1" and receipt.get("phase") == phase
             and receipt.get("source_profile") == PROFILE and type(receipt.get("active_size")) is int and receipt["active_size"] == 300,
             "Wrong River worker role/profile/size.")
    _require(receipt.get("source") == plan.source_pin() and receipt.get("numeric_base") == plan.base_pin()
             and receipt.get("native_sha256") == native.NATIVE_SHA256, "River receipt source/base/native cohort differs.")
    count = len(plan.target_cells)
    expected = {"center_count": count, "tick_count": plan.tick_limit if phase == "stock" else 4,
                "action_count": 4 * count if phase == "stock" else 0, "select_count": count if phase == "stock" else 0,
                "path_or_refresh_calls": 0}
    _require(all(type(receipt.get(key)) is int and receipt[key] == value for key, value in expected.items())
             and receipt.get("center_identity_sha256") == plan.point_sha256, "River operation count/order identity differs.")
    _require(receipt.get("canaries_all_true") is True and receipt.get("inputs_unchanged") is True
             and receipt.get("river_output_verified") is True and receipt.get("requires_process_retirement") is True
             and all(receipt.get(key) is False for key in ("full_conversion_verified", "gameplay_verified", "rendering_verified")),
             "River worker scope/guard result differs.")
    _producer(receipt.get("producer"))
    _public_pin(receipt.get("converted"))
    if phase == "stock":
        _require(receipt.get("input") == plan.base_pin() and receipt.get("parent_stock_receipt") is None, "Stock did not independently start from its numeric base.")


def check_legacy_river_pair(plan, stock_receipt, fresh_receipt, reference_receipt):
    """Require first/fresh and an independent base-started native reference.

    Receipts must be genuine outputs from separately bounded workers, joined
    to their external owner's process/Job closure evidence. This pure checker
    verifies identities/lineage/content; it cannot attest who authored JSON or
    whether an external process has retired. No self-described passed flag is
    a substitute for actual map reads or the caller's owner evidence.
    """
    plan.require_unchanged()
    values, pins = {}, {}
    receipt_bindings = {}
    for name, path in (("stock", stock_receipt), ("fresh", fresh_receipt), ("reference", reference_receipt)):
        values[name], pins[name] = _read_receipt(path)
        receipt_bindings[name] = _pin(path, pins[name]["sha256"])
        validate_legacy_receipt(plan, values[name], phase="fresh" if name == "fresh" else "stock")
    _require(len({_producer(row["producer"]) for row in values.values()}) == 3, "River verification needs three distinct native process lifetimes.")
    first, fresh = values["stock"], values["fresh"]
    _require(fresh.get("input") == _public_pin(first["converted"])
             and fresh.get("parent_stock_receipt") == pins["stock"], "Fresh River input/receipt is not the authored first result.")
    fields, identities, diagnostics, output_bindings = {}, [], {}, {}
    for name, row in values.items():
        converted = row.get("converted")
        _require(type(converted) is dict and type(converted.get("path")) is str, "Missing River output pin.")
        _digest(converted.get("sha256")); _require(type(converted.get("bytes")) is int and converted["bytes"] > 0, "Invalid River output length.")
        path = maps.plain(Path(converted["path"])); binding = _pin(path, converted["sha256"])
        fields[name], diagnostics[name], actual = check_legacy_river_output(plan, path)
        _same_pin(path, binding)
        output_bindings[name] = (path, binding)
        identities.append(binding["signature"][:2])
        _require(actual == _public_pin(converted), "River output file differs from its receipt.")
    _require(len(set(identities)) == 3, "River verification cannot reuse a file identity.")
    _require(fields["stock"] == fields["fresh"] == fields["reference"], "River first/fresh/independent-reference fields differ.")
    for name, path in (("stock", stock_receipt), ("fresh", fresh_receipt), ("reference", reference_receipt)):
        _require(_read_receipt(path)[1] == pins[name], "River receipt changed during verification.")
        _same_pin(path, receipt_bindings[name])
        _same_pin(*output_bindings[name])
    plan.require_unchanged()
    return {**plan.as_dict(), "legacy_river_pair_verified": True, "independent_reference_verified": True,
            "diagnostics": diagnostics, "receipts": pins,
            "field_sha256": {str(section): hashlib.sha256(raw).hexdigest() for (section, _), raw in zip(numeric.FIELDS, fields["stock"], strict=True)}}


def main(argv=None):
    """Read-only normal checker; no map output, native load or subprocess."""
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("source", "base", "stock-receipt", "fresh-receipt", "reference-receipt"):
        parser.add_argument("--" + flag, type=Path, required=True)
    parser.add_argument("--source-profile", choices=(PROFILE,), required=True)
    parser.add_argument("--source-sha256", required=True); parser.add_argument("--base-sha256", required=True)
    args = parser.parse_args(argv)
    try:
        plan = prepare_legacy_river(args.source, args.base, source_profile=args.source_profile,
            expected_source_sha256=args.source_sha256, expected_base_sha256=args.base_sha256)
        result = check_legacy_river_pair(plan, args.stock_receipt, args.fresh_receipt, args.reference_receipt)
    except (ValueError, OSError) as error:
        print(json.dumps({"error": str(error), "full_conversion_verified": False})); return 1
    print(json.dumps(result, indent=2)); return 0


if __name__ == "__main__":
    raise SystemExit(main())
