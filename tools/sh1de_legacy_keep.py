"""Explicit partial legacy201/active300 stock keep after verified Ford.

The unchanged v202 replay remains separate. This role admits one source-bound
nine-record Player1 keep, complete semantic footprint and observed platform.
It never copies a building record or derived terrain. Native stock authors own
their fields. A matched noop and two independent author/fresh pairs provide
phase-specific complete-field authority; warm and fresh need not be identical.
Marsh-before-keep, units, gameplay and complete conversion remain separate.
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

import sh1de_keep_plan as keep
import sh1de_height_transfer as height
import sh1de_legacy_ford as ford
import sh1de_legacy_numeric as numeric
import sh1de_legacy_river as river
import sh1de_map_inventory as maps
import shcde_map_rewrite as rewrite
from sh1de_map_payload import SectionReader
from sh1de_output_paths import checked_output

PROFILE = "sh1de-201-keep300"
PHASES = ("control", "place", "fresh", "reference-place", "reference-fresh")
FIELDS = (*numeric.FIELDS, (3012, 2), (3043, 1))
AUX = ((3036, 2, 641600), (3934, 1, 1024000))
PROTECTED = (1050, 1051, 1053, 1054, 1056, 1057, 1058, 1059, 1061, 1062, 1063,
             1064, 1065, 1067, 1068, 1071, 1072, 1073, 1074, 3004, 3010, 3015, 3026, 1038)
_require = river._require


def _stencil(anchor):
    """Measured signed stock dirt stencil; translation only, base visual0/2.

    Native300/400 blank controls agree on426 cells, including the center hole
    and row7 notch. A translated source-derived keep independently agrees.
    This is readback expectation only; this module never paints these bytes.
    """
    rows = []
    for dy in range(-6, 21):
        if dy < 0:
            lo, hi = -dy - 6, dy + 12
        elif dy == 7:
            lo, hi = -5, 11
        elif dy <= 14:
            lo, hi = -6, 12
        else:
            lo, hi = dy - 20, 26 - dy
        rows.extend((anchor[0] + dx, anchor[1] + dy) for dx in range(lo, hi + 1) if (dx, dy) != (0, 0))
    _require(len(rows) == 426 and len(set(rows)) == 426, "Stock dirt stencil changed.")
    return frozenset(height.crusader_cell_ordinal(x, y) for x, y in rows)


def _fields(path):
    result = list(numeric._read_fields(path))
    for section, width in FIELDS[7:]:
        raw, info = rewrite.read_section(path, section, max_section_bytes=height.TARGET_CELLS * width, with_info=True)
        _require(info["crc_verified"] and len(raw) == height.TARGET_CELLS * width, "Unverified keep reference/owner plane.")
        result.append(raw)
    return tuple(result)


def _aux(path):
    result = []
    for section, _, extent in AUX:
        raw, info = rewrite.read_section(path, section, max_section_bytes=extent, with_info=True)
        _require(info["crc_verified"] and len(raw) == extent, "Unverified keep auxiliary plane.")
        result.append(raw)
    return tuple(result)


def _role(path):
    path = maps.plain(Path(path)); signature = maps.signature(path.lstat())
    with path.open("rb") as stream:
        reader = maps.HeaderReader(stream, signature[2]); at = 4
        for _ in range(4):
            at += reader.word(at) + 4
        length = reader.word(at)
        _require(length == 26, "Unsupported keep role block extent.")
        result = reader.read_at(at + 4, length)
        _require(result == b"\x03\x00\x00\x00\x01" + bytes(21), "Keep requires exact standalone invasion role3,1.")
        _require(maps.signature(os.fstat(stream.fileno())) == signature, "Keep role changed while reading.")
    numeric._same(path, signature)
    return result


def _protected(path):
    """Retain selected unowned stored framing/bytes; no opaque decode."""
    path = maps.plain(Path(path)); signature = maps.signature(path.lstat())
    layout = rewrite.inspect_file(path); rows = {row["id"]: row for row in layout["sections"]}
    result = []
    with path.open("rb") as stream:
        _require(maps.signature(os.fstat(stream.fileno())) == signature, "Keep protected input changed.")
        for section in PROTECTED:
            row = rows[section]
            _require(row["stored_bytes"] <= 8 * 1024 * 1024, "Keep protected record exceeds map bound.")
            stream.seek(row["absolute_offset"]); remaining = row["stored_bytes"]; digest = hashlib.sha256()
            while remaining:
                block = stream.read(min(1024 * 1024, remaining))
                _require(bool(block), "Truncated protected keep record.")
                remaining -= len(block); digest.update(block)
            result.append((section, row["compression_flag"], row["uncompressed_bytes"], row["stored_bytes"], digest.hexdigest()))
        _require(maps.signature(os.fstat(stream.fileno())) == signature, "Keep protected input changed.")
    numeric._same(path, signature)
    return tuple(result)


@dataclass(frozen=True)
class LegacyKeepPlan:
    bindings: tuple
    base: Path
    source: Path
    placement_json: str
    fields: tuple
    auxiliary: tuple
    protected: tuple
    role: bytes
    effect: frozenset
    inherited_producers: tuple = ()

    def __post_init__(self):
        _require(type(self.bindings) is tuple and self.bindings and all(isinstance(row, ford._Binding) for row in self.bindings),
                 "Keep requires immutable complete input bindings.")
        _require(type(self.placement_json) is str and self.base.is_absolute() and self.source.is_absolute(), "Malformed keep plan.")
        _require(type(self.fields) is tuple and len(self.fields) == 9
                 and all(type(raw) is bytes and len(raw) == height.TARGET_CELLS * width
                         for raw, (_, width) in zip(self.fields, FIELDS, strict=True)), "Keep requires immutable complete fields.")
        _require(type(self.auxiliary) is tuple and len(self.auxiliary) == 2 and all(type(raw) is bytes for raw in self.auxiliary)
                 and type(self.protected) is tuple and type(self.role) is bytes and type(self.effect) is frozenset,
                 "Keep state must be immutable.")
        _require(type(self.inherited_producers) is tuple
                 and all(type(row) is tuple and len(row) == 2 and all(type(n) is int and n > 0 for n in row)
                         for row in self.inherited_producers)
                 and len(set(self.inherited_producers)) == len(self.inherited_producers), "Keep inherited process identities differ.")
        import shcde_native_replay as native
        native.validate_plan(self.placement, active_size=300)

    @property
    def placement(self):
        return json.loads(self.placement_json)  # Callers cannot mutate the retained plan.

    @property
    def focus(self):
        op = self.placement["native_operations"][0]
        return op["native_x"], op["native_y"]

    @property
    def stencil(self):
        x, y = self.placement["source_keep_anchor"]
        return _stencil((x + 200, y + 200))

    def require_unchanged(self):
        for row in self.bindings:
            row.check()

    def as_dict(self):
        return {"source_profile": PROFILE, "inputs": self.bindings[0].public(),
                "source": next(row.public() for row in self.bindings if row.path == self.source),
                "prekeep": next(row.public() for row in self.bindings if row.path == self.base),
                "keep_plan_sha256": hashlib.sha256(self.placement_json.encode("utf8")).hexdigest(),
                "active_size": 300, "keep_anchor": self.placement["source_keep_anchor"],
                "keep_records": 9, "semantic_reference_cells": 117, "platform_cells": 25,
                "full_conversion_verified": False, "gameplay_verified": False, "rendering_verified": False,
                "source_units_replayed": False, "marsh_composition_verified": False}


def prepare_legacy_keep(inputs):
    """Recompute actual Ford completion; select only its genuine final artifact."""
    value, inputs_pin = river._read_receipt(inputs)
    _require(value.get("schema") == "legacy-keep-inputs/1", "Select the explicit legacy keep input schema.")
    declared = river._public_pin(value.get("ford_inputs"))
    ford_inputs = ford._Binding.read(declared["path"], declared["sha256"])
    _require(ford_inputs.public() == declared, "Ford input manifest pin differs.")
    groups = value.get("ford_groups")
    _require(type(groups) is list and len(groups) == 3, "Keep needs all three completed Ford groups.")
    completed = []
    for group, phase in zip(groups, ford.PHASES, strict=True):
        _require(type(group) is dict and group.get("phase") == phase, "Ford group order differs.")
        pins = [river._public_pin(group.get(key)) for key in ("stage", "first", "fresh")]
        for pin in pins:
            _require(ford._Binding.read(pin["path"], pin["sha256"]).public() == pin, "Ford receipt pin differs.")
        completed.append(tuple(Path(pin["path"]) for pin in pins))
    held, inherited_producers = ford._hold_completed(completed)
    ford_plan = ford.prepare_legacy_ford(ford_inputs.path)
    _require(ford_plan.phases == ford.PHASES, "Keep requires the measured completed three-class Ford scope.")
    result = None
    for number, phase in enumerate(ford.PHASES):
        result = ford.check_legacy_ford_pair(ford_plan, phase, *completed[number], completed=completed[:number])
    base = Path(result["fresh_output"]["path"])
    bindings = (ford._Binding.read(inputs, inputs_pin["sha256"]), ford_inputs, *ford_plan.bindings, *held)
    placement = keep.plan_legacy_keep300(ford_plan.source)
    _require(placement["plan_available"] and placement["source_sha256"] == ford_plan.bindings[1].sha256,
             "Original source keep does not match the authenticated Ford source.")
    fields = _fields(base); auxiliary = _aux(base)
    numeric._require_clean_template(base, maps.signature(base.lstat()))
    _require(not any(word & 0x20000000 for (word,) in struct.iter_unpack("<I", fields[3])),
             "Marsh-before-keep remains a separate unadmitted product phase.")
    anchor = tuple(value + 200 for value in placement["source_keep_anchor"])
    stencil = _stencil(anchor)
    _require(all(fields[0][at] in (0, 2) for at in stencil), "Keep dirt stencil supports only base/dirt visual input.")
    source_cells = {(row["source_x"], row["source_y"]) for row in
                    (*placement["keep_footprint_observations"], *placement["keep_platform_observations"])}
    halo = {(x + dx, y + dy) for x, y in source_cells for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
    _require(all(keep._inside_active(x, y, 300) for x, y in halo), "Keep source support exits active300.")
    with SectionReader(ford_plan.source) as reader:
        values = {section: reader.read(section) for section in (1003, 1005, 1037, 1045)}
        _require(all(row.crc_verified and len(row.data) == height.SOURCE_CELLS * (4 if section == 1003 else 1)
                     for section, row in values.items()), "Unverified keep preimage source fields.")
    for x, y in halo:
        before, after = keep._ordinal(x, y), height.crusader_cell_ordinal(x + 200, y + 200)
        _require(not river._word(values[1003].data, before) & (1 | 0x80 | river.RIVER | river.FORD)
                 and values[1037].data[before] != 32, "Unresolved source terrain intersects keep support.")
        _require((values[1005].data[before], values[1045].data[before], values[1037].data[before])
                 == (fields[1][after], fields[2][after], fields[0][after]), "Prepared keep authored planes differ from source support.")
    # The fixed stock shape is bounded independently of a source map ID. Exact
    # field comparisons and separate native references decide any real output.
    effect = stencil | frozenset(height.crusader_cell_ordinal(anchor[0] + dx, anchor[1] + dy)
                                  for dx, dy in ((0, 0), (12, 7)))
    source_at = {after: before for before, after in numeric._pairs()}
    _require(effect.issubset(source_at), "Keep effect exits active300.")
    for at in effect:
        before = source_at[at]
        _require(not river._word(values[1003].data, before) & (1 | 0x80 | river.RIVER | river.FORD)
                 and values[1037].data[before] != 32, "Native keep effect intersects unresolved source terrain.")
    stencil_xy = [keep._coordinates(source_at[at]) for at in stencil]
    preimage = {(x + dx, y + dy) for x, y in stencil_xy for dx in range(-4, 5) for dy in range(-4, 5)}
    _require(len(preimage) == 861 and all(keep._inside_active(x, y, 300) for x, y in preimage),
             "Keep protected preimage support exits active300.")
    for x, y in preimage:
        before, after = keep._ordinal(x, y), height.crusader_cell_ordinal(x + 200, y + 200)
        _require((values[1005].data[before], values[1045].data[before], values[1037].data[before])
                 == (fields[1][after], fields[2][after], fields[0][after]), "Keep preimage authored planes differ from source.")
    plan = LegacyKeepPlan(bindings, base, ford_plan.source, json.dumps(placement, sort_keys=True, separators=(",", ":")),
                          fields, auxiliary, _protected(base), _role(base), effect, tuple(sorted(inherited_producers)))
    plan.require_unchanged()
    return plan


def check_legacy_keep_output(plan, path, phase):
    """Require semantic stock output and full held fields, never copied state."""
    import shcde_native_replay as native
    _require(isinstance(plan, LegacyKeepPlan) and phase in PHASES, "Typed legacy keep phase required.")
    path = maps.plain(Path(path))
    pin = ford._Binding.read(path); fields, auxiliary = _fields(path), _aux(path)
    _require(_role(path) == plan.role and _protected(path) == plan.protected, "Keep changed owner/date/unit/event/held state.")
    if phase == "control":
        _require(fields == plan.fields and auxiliary == plan.auxiliary, "Keep no-op changed its actual prekeep baseline.")
        numeric._require_clean_template(path, maps.signature(Path(path).lstat()))
    else:
        placement = plan.placement
        keep.check_keep_footprint300(path, placement)
        records, info = rewrite.read_section(path, 4013, max_section_bytes=4000 * 812, with_info=True)
        _require(info["crc_verified"] and native.active_buildings(records) == native.validate_plan(placement, active_size=300),
                 "Native keep building identities differ.")
        _require(all(fields[k] == plan.fields[k] for k in (1, 2, 4, 8)), "Keep changed complete height/default/cliff/owner fields.")
        visual = bytearray(plan.fields[0])
        for at in plan.stencil:
            visual[at] = 2
        _require(fields[0] == bytes(visual), "Keep changed visual outside the exact stock dirt stencil.")
        for k in (3, 5, 6):
            width = FIELDS[k][1]
            _require(all(at in plan.effect for at in range(height.TARGET_CELLS)
                         if fields[k][at * width:(at + 1) * width] != plan.fields[k][at * width:(at + 1) * width]),
                     "Native keep changed a field outside its measured exact effect footprint.")
        _require(all(after == before for (before,), (after,) in zip(struct.iter_unpack("<I", plan.fields[3]),
                     struct.iter_unpack("<I", fields[3]), strict=True) if before & (river.RIVER | river.FORD)),
                 "Keep changed a verified River or Ford word.")
    pin.check(); plan.require_unchanged()
    return fields, auxiliary, pin.public()


def _receipt(plan, value, phase, *, parent=None, parent_pin=None):
    import shcde_native_replay as native
    fresh = phase.endswith("fresh") or phase == "fresh"
    expected_input = parent["converted"] if fresh else plan.as_dict()["prekeep"]
    _require(type(value) is dict and value.get("schema") == "legacy-keep-worker/1" and value.get("phase") == phase
             and all(value.get(key) == row for key, row in plan.as_dict().items())
             and value.get("input") == expected_input and value.get("parent_receipt") == parent_pin
             and value.get("native_sha256") == native.NATIVE_SHA256, "Keep receipt source/base/phase lineage differs.")
    expected_ticks = 1 if fresh else 5
    actions = value.get("actions")
    _require(type(actions) is list and len(actions) == (4 if phase.endswith("place") else 0)
             and all(type(row) is dict and set(row) == {"mapper", "state", "result"}
                     and type(row["mapper"]) is int and row["mapper"] == 60
                     and type(row["state"]) is int and row["state"] == state
                     and type(row["result"]) is int and -(2**31) <= row["result"] < 2**31
                     for row, state in zip(actions, (1, 2, 2, 3), strict=phase.endswith("place"))),
             "Keep mapper/action trace differs; native return is diagnostic, not acceptance.")
    _require(type(value.get("tick_count")) is int and value["tick_count"] == expected_ticks
             and value.get("focus") == [list(plan.focus)] * expected_ticks
             and value.get("action_count") == (4 if phase.endswith("place") else 0)
             and value.get("canaries_all_true") is True and value.get("inputs_unchanged") is True
             and value.get("requires_process_retirement") is True, "Keep operation count/focus/guard scope differs.")
    river._producer(value.get("producer")); river._public_pin(value.get("converted"))


def check_legacy_keep_completion(plan, receipts):
    """Five separately owned native lifetimes, phase-matched complete equality.

    The external owner joins OS identities and retirement. This verifier reads
    every map and retains all file/receipt identities; self-authored JSON alone
    is not authority. Native warm/fresh differences are preserved and reported.
    """
    _require(type(receipts) is dict and set(receipts) == set(PHASES), "All five keep worker receipts are required.")
    plan.require_unchanged(); held, values, fields, auxiliary, pins = [], {}, {}, {}, {}
    for phase in PHASES:
        values[phase], pins[phase] = river._read_receipt(receipts[phase])
        held.append(ford._Binding.read(receipts[phase], pins[phase]["sha256"]))
        parent_phase = "reference-place" if phase == "reference-fresh" else "place" if phase == "fresh" else None
        _receipt(plan, values[phase], phase, parent=values.get(parent_phase), parent_pin=pins.get(parent_phase))
        declared = values[phase]["converted"]
        held.append(ford._Binding.read(declared["path"], declared["sha256"]))
        fields[phase], auxiliary[phase], actual = check_legacy_keep_output(plan, declared["path"], phase)
        _require(actual == declared, "Keep map differs from its worker pin.")
    producers = {river._producer(value["producer"]) for value in values.values()}
    _require(len(producers) == 5 and not producers.intersection(plan.inherited_producers),
             "Keep workers reused another keep or inherited Ford process lifetime.")
    output_ids = [row.signature[:2] for row in held[1::2]]
    _require(len(set(output_ids)) == 5 and not set(output_ids).intersection(row.signature[:2] for row in plan.bindings),
             "Keep output aliases another output or input.")
    for phase, reference in (("place", "reference-place"), ("fresh", "reference-fresh")):
        _require(fields[phase] == fields[reference] and auxiliary[phase] == auxiliary[reference],
                 "Independent native keep phase fields differ.")
    for row in held:
        row.check()
    plan.require_unchanged()
    return {**plan.as_dict(), "legacy_keep_verified": True, "independent_reference_verified": True,
            "receipts": pins, "fresh_output": values["fresh"]["converted"],
            "warm_fresh_fields_equal": fields["place"] == fields["fresh"],
            "warm_fresh_auxiliary_equal": auxiliary["place"] == auxiliary["fresh"],
            "phase_field_sha256": {phase: {str(section): hashlib.sha256(raw).hexdigest()
                for (section, _), raw in zip(FIELDS, value, strict=True)} for phase, value in fields.items()}}


def close_legacy_keep(plan, phase, output, game_root, *, parent_receipt=None):
    """Explicit stock-only worker under the existing caller-owned native Job."""
    import shcde_native_replay as native
    native._require_windows_x64(); _require(phase in PHASES, "Unknown legacy keep worker phase.")
    parent = parent_pin = None; held = []
    fresh = phase in ("fresh", "reference-fresh")
    _require(fresh == (parent_receipt is not None), "Fresh keep phase requires exactly its author receipt.")
    if fresh:
        parent, parent_pin = river._read_receipt(parent_receipt)
        held.append(ford._Binding.read(parent_receipt, parent_pin["sha256"]))
        _receipt(plan, parent, "reference-place" if phase == "reference-fresh" else "place")
        _require(check_legacy_keep_output(plan, parent["converted"]["path"], "place")[2] == parent["converted"], "Author keep output differs.")
    selected = parent["converted"] if fresh else plan.as_dict()["prekeep"]
    held.append(ford._Binding.read(selected["path"], selected["sha256"]))
    own = native._current_worker_identity()
    _require(not parent or river._producer(parent["producer"]) != river._producer(own), "Fresh keep needs another native lifetime.")
    _require(river._producer(own) not in plan.inherited_producers, "Keep worker reused an inherited Ford native lifetime.")
    native_pin = native._native_pin(maps.plain(Path(game_root)))
    out = checked_output(output, (game_root, *(row.path for row in plan.bindings), *(row.path for row in held)))
    _require(not out.exists() and out.parent.is_dir(), "Choose a fresh owned keep working directory.")
    plan.require_unchanged(); out.mkdir()
    with native._isolated_working_directory(out):
        editor = native.NativeEditor(Path(game_root), out, active_size=300)
        editor.load(Path(selected["path"])); editor.set_mode(14, 10)
        ticks = native._Ticks(editor, active_size=300); native._native_lifetime.append(ticks)
        ticks.run("legacy-keep-settle", focus=plan.focus)
        actions = []
        if phase.endswith("place"):
            actions = native._apply_operations(editor, ticks, plan.placement, active_size=300)
        elif phase == "control":
            for number in range(4):
                ticks.run("legacy-keep-noop-" + str(number), focus=plan.focus)
        converted = editor.save("converted.map")
        actual = check_legacy_keep_output(plan, converted["path"], phase)[2]
        _require(actual == river._public_pin(converted), "Native keep saved pin differs.")
        for row in held:
            row.check()
        native._unchanged(native_pin); plan.require_unchanged()
    result = {**plan.as_dict(), "schema": "legacy-keep-worker/1", "phase": phase, "input": selected,
              "parent_receipt": parent_pin, "producer": own, "native_sha256": native.NATIVE_SHA256,
              "converted": actual, "tick_count": len(ticks.log), "focus": [row["focus"] for row in ticks.log],
              "action_count": len(actions), "actions": actions, "canaries_all_true": all(row["canaries"] for row in ticks.log),
              "inputs_unchanged": True, "requires_process_retirement": True}
    _receipt(plan, result, phase, parent=parent, parent_pin=parent_pin)
    raw = (json.dumps(result, indent=2) + "\n").encode("utf8")
    _require(len(raw) <= river.MAX_RECEIPT_BYTES, "Keep worker receipt exceeds64KiB.")
    with (out / "keep-result.json").open("xb") as stream:
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    return result


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("preflight", "close", "verify"))
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--phase", choices=PHASES)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--game-root", type=Path)
    parser.add_argument("--parent-receipt", type=Path)
    parser.add_argument("--receipt", nargs=2, action="append", default=[])
    args = parser.parse_args(argv)
    try:
        if args.mode != "close":
            _require(all(value is None for value in (args.phase, args.output, args.game_root, args.parent_receipt)),
                     "Read-only keep mode rejects native/output arguments.")
        else:
            _require(not args.receipt and all(value is not None for value in (args.phase, args.output, args.game_root)),
                     "Keep close requires an explicit phase/output/game root and rejects verifier arguments.")
        _require(args.mode == "verify" or not args.receipt, "Preflight rejects unused receipts.")
        plan = prepare_legacy_keep(args.inputs)
        if args.mode == "preflight":
            result = plan.as_dict()
        elif args.mode == "close":
            result = close_legacy_keep(plan, args.phase, args.output, args.game_root, parent_receipt=args.parent_receipt)
        else:
            _require(len(args.receipt) == 5 and len(dict(args.receipt)) == 5, "Choose each of five keep receipts once.")
            result = check_legacy_keep_completion(plan, dict(args.receipt))
    except (ValueError, OSError) as error:
        print(json.dumps({"error": str(error), "full_conversion_verified": False})); return 1
    print(json.dumps(result, indent=2)); return 0


if __name__ == "__main__":
    raise SystemExit(main())
