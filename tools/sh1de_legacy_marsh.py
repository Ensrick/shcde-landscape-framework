"""Explicit partial prekeep Marsh17 phase after verified Ford and keep controls.

This is not a keep admission or a general terrain override. A source-derived
typed plan selects only measured flat/clear tuples and excludes the actual
native keep geometry/marker supports. One logic-only stage and matched noop,
stock and typed first/fresh native lifetimes establish settled output. No
source-derived path or auxiliary bytes are copied. Keep composition, units,
gameplay and rendering remain downstream, independently gated work.
"""
import hashlib
import itertools
import json
import os
from pathlib import Path
import stat
import struct
import sys
import uuid

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import sh1de_legacy_marsh_plan as planning
import sh1de_legacy_keep as keep
import sh1de_legacy_ford as ford
import sh1de_legacy_river as river
import sh1de_legacy_numeric as numeric
import sh1de_map_inventory as maps
from sh1de_map_payload import encode_dcl_runs
from sh1de_output_paths import checked_output
import shcde_map_rewrite as rewrite
import shcde_native_replay as native

ARMS = ("noop", "stock", "typed")
PHASES = ("first", "fresh")
MAX_CENTERS = 9654
MAX_TICKS = 2 + 4 * MAX_CENTERS
INNER_SECONDS = 60
# Unidentified native value, treated as a clock counter. It stays at the base
# value through one 38618-tick close and advances in the second one, in the
# no-op control too. A fresh close may change it; the verifier then requires
# the same value in all three arms and hands off the first typed map instead.
CLOCK_SECTION = 1053
_require = river._require


def _points(plan):
    return tuple((*tuple(n + 200 for n in keep.keep._coordinates(before)), after)
                 for before, after, _ in plan.cells)


def _mask_hash(plan):
    return hashlib.sha256(b"".join(struct.pack("<I", row[1]) for row in plan.cells)).hexdigest()


def _cadence(plan):
    points = _points(plan)
    return itertools.chain(itertools.repeat(points[0][:2], 2),
                           (point[:2] for point in points for _ in range(4)))


def _focus_hash(plan):
    return hashlib.sha256(b"".join(struct.pack("<HH", *xy) for xy in _cadence(plan))).hexdigest()


def _protected(path):
    return (*keep._protected(path), *(row for row in numeric._protected(path) if row[0] in (3012, 4013)))


def _bounded(plan):
    _require(isinstance(plan, planning.LegacyMarshPlan) and 0 < len(plan.cells) <= MAX_CENTERS
             and plan.tick_limit == 2 + 4 * len(plan.cells) <= MAX_TICKS,
             "A bounded immutable Marsh plan is required before native allocation.")
    for point in _points(plan):
        native._focus300(point[:2])


def _without_clock(rows):
    return tuple(row for row in rows if row[0] != CLOCK_SECTION)


def check_legacy_marsh_output(plan, path, arm, *, phase="first"):
    """Read every physical field and protected state; first stock aux may differ.

    Settled ancillary equality is decided only by the complete six-worker
    verifier. A first-stock transient is never silently filtered or accepted
    as the consumer handoff. String paths use the same canonical entry as Paths.
    """
    _bounded(plan); _require(arm in ARMS and phase in PHASES, "Unknown Marsh arm.")
    path = maps.plain(Path(path)); binding = ford._Binding.read(path)
    fields, auxiliary = keep._fields(path), keep._aux(path)
    expected = plan.base_fields if arm == "noop" else plan.expected_fields()
    _require(fields == expected, "Marsh changed a complete physical/reference/owner field outside its exact typed stage.")
    actual, protected = _protected(path), plan.protected
    if phase == "fresh":
        actual, protected = _without_clock(actual), _without_clock(protected)
    _require(actual == protected and keep._role(path) == plan.role,
             "Marsh changed protected owner/date/entity/event state or the exact role.")
    numeric._require_clean_template(path, maps.signature(path.lstat()))
    binding.check(); plan.require_unchanged()
    return fields, auxiliary, binding.public()


def stage_legacy_marsh(plan, output, *, protected_roots=()):
    """Transactional3003-only staging, with semantic checks before publication."""
    _bounded(plan); plan.require_unchanged()
    base = maps.plain(plan.base); signature = maps.signature(base.lstat())
    roots = (*protected_roots, *(row.path for row in plan.bindings), base)
    output = checked_output(output, roots)
    _require(output.suffix.casefold() == ".map" and output.parent.is_dir() and not output.exists(), "Choose a fresh owned Marsh stage.")
    parent = output.parent.stat(); draft = output.parent / (".legacy-marsh-" + uuid.uuid4().hex + ".map")
    created_identity = None
    def discard():
        if created_identity is None:
            return False
        try:
            current = draft.lstat()
            if not stat.S_ISREG(current.st_mode) or (current.st_dev, current.st_ino) != created_identity:
                return False
            draft.unlink(); return True
        except FileNotFoundError:
            return True
        except OSError:
            return False
    def compress(raw):
        plan.require_unchanged(); numeric._same(base, signature)
        return encode_dcl_runs(raw, max_input_bytes=numeric.height.TARGET_CELLS * 4,
                              max_output_bytes=numeric.height.TARGET_CELLS * 9 // 2 + 16)
    try:
        rewrite.rewrite_map(base, draft, {3003: plan.expected_fields()[3]}, compressor=compress,
            expected_signature=signature, protected_roots=roots, max_section_bytes=numeric.height.TARGET_CELLS * 4)
        created = maps.plain(draft).lstat()
        _require(stat.S_ISREG(created.st_mode), "Marsh draft is not a regular created file.")
        created_identity = (created.st_dev, created.st_ino); draft_signature = maps.signature(created)
        _, auxiliary, verified = check_legacy_marsh_output(plan, draft, "typed")
        _require(auxiliary == plan.base_aux, "Raw Marsh stage changed an auxiliary byte.")
        plan.require_unchanged(); numeric._same(base, signature); numeric._same(draft, draft_signature)
        checked_output(output, roots); current = maps.plain(output.parent).stat()
        _require((current.st_dev, current.st_ino) == (parent.st_dev, parent.st_ino), "Marsh output directory changed.")
        result = {**plan.as_dict(), "schema": "legacy-marsh-stage/1", "input": next(row.public() for row in plan.bindings if row.path == base),
                  "staged": {**verified, "path": str(output)}, "only_replaced_section": 3003}
        os.link(draft, output)
    except BaseException:
        discard(); raise
    if not discard():
        result["unremoved_draft_path"] = str(draft)
    return result


def _stage(plan, path):
    value, pin = river._read_receipt(path)
    _require(value.get("schema") == "legacy-marsh-stage/1" and value.get("only_replaced_section") == 3003
             and all(value.get(key) == row for key, row in plan.as_dict().items())
             and value.get("input") == next(row.public() for row in plan.bindings if row.path == plan.base),
             "Marsh stage source/base/identity differs.")
    declared = river._public_pin(value.get("staged"))
    _, auxiliary, actual = check_legacy_marsh_output(plan, declared["path"], "typed")
    _require(actual == declared and auxiliary == plan.base_aux, "Marsh raw stage differs from its exact source-derived plan.")
    return value, pin


def _receipt(plan, value, phase, arm, stage_pin, stage, *, parent=None, parent_pin=None):
    _require(type(value) is dict and phase in PHASES and arm in ARMS, "Unknown Marsh worker receipt.")
    selected = parent["converted"] if phase == "fresh" else stage["staged"] if arm == "typed" else stage["input"]
    stock = phase == "first" and arm == "stock"
    _require(value.get("schema") == "legacy-marsh-worker/1" and value.get("phase") == phase and value.get("arm") == arm
             and all(value.get(key) == row for key, row in plan.as_dict().items())
             and value.get("stage_receipt") == stage_pin and value.get("input") == selected
             and value.get("parent_receipt") == parent_pin and value.get("native_sha256") == native.NATIVE_SHA256,
             "Marsh worker source/base/arm/parent lineage differs.")
    expected = {"tick_count": plan.tick_limit, "action_count": 4 * len(plan.cells) if stock else 0,
                "select_count": len(plan.cells) if stock else 0, "inner_seconds_limit": INNER_SECONDS}
    _require(all(type(value.get(key)) is int and value[key] == number for key, number in expected.items())
             and value.get("focus_order_sha256") == _focus_hash(plan)
             and value.get("mask_sha256") == _mask_hash(plan)
             and value.get("canaries_all_true") is True and value.get("inputs_unchanged") is True
             and value.get("clock_or_count_reset") is False and value.get("requires_process_retirement") is True,
             "Marsh tick/action/order/guard scope differs.")
    _require(type(value.get("negative_action_returns")) is int and 0 <= value["negative_action_returns"] <= expected["action_count"],
             "Invalid Marsh native-return diagnostic.")
    river._digest(value.get("action_sha256")); river._digest(value.get("tick_sha256"))
    _require(stock or value["action_sha256"] == hashlib.sha256(b"").hexdigest(), "Non-stock Marsh arm declares an action trace.")
    river._producer(value.get("producer")); river._public_pin(value.get("converted"))


class _MarshTicks(native._Ticks):
    """Only this typed role selects38618/60; default13/18/25 remains unchanged."""
    def __init__(self, editor, plan):
        _bounded(plan)
        super().__init__(editor, active_size=300)
        self.tick_limit = plan.tick_limit
        self.time_limit = INNER_SECONDS


def close_legacy_marsh(plan, phase, arm, stage_receipt, output, game_root, *, parent_receipt=None):
    """One matching native lifetime. Caller owns its OS Job and retirement."""
    _bounded(plan); native._require_windows_x64()
    _require(phase in PHASES and arm in ARMS and (phase == "fresh") == (parent_receipt is not None), "Marsh phase needs exactly its own first receipt.")
    stage, stage_pin = _stage(plan, stage_receipt)
    held = [ford._Binding.read(stage_receipt, stage_pin["sha256"]), ford._Binding.read(stage["staged"]["path"], stage["staged"]["sha256"])]
    parent = parent_pin = None
    if parent_receipt is not None:
        parent, parent_pin = river._read_receipt(parent_receipt)
        held.append(ford._Binding.read(parent_receipt, parent_pin["sha256"]))
        _receipt(plan, parent, "first", arm, stage_pin, stage)
        _require(check_legacy_marsh_output(plan, parent["converted"]["path"], arm)[2] == parent["converted"], "Marsh first map differs from its receipt.")
    selected = parent["converted"] if parent else stage["staged"] if arm == "typed" else stage["input"]
    held.append(ford._Binding.read(selected["path"], selected["sha256"]))
    own = native._current_worker_identity()
    _require(river._producer(own) not in plan.inherited_producers
             and (not parent or river._producer(own) != river._producer(parent["producer"])), "Marsh native lifetime was reused.")
    native_pin = native._native_pin(maps.plain(Path(game_root)))
    out = checked_output(output, (game_root, *(row.path for row in plan.bindings), *(row.path for row in held)))
    _require(not out.exists() and out.parent.is_dir(), "Choose a fresh owned Marsh worker directory.")
    plan.require_unchanged(); out.mkdir()
    stock = phase == "first" and arm == "stock"
    negative, select_count = 0, 0; action_digest = hashlib.sha256()
    with native._isolated_working_directory(out):
        editor = native.NativeEditor(Path(game_root), out, active_size=300)
        editor.load(Path(selected["path"])); editor.set_mode(14, 10)
        ticks = _MarshTicks(editor, plan); native._native_lifetime.append(ticks)
        points = _points(plan)
        for number in range(2):
            ticks.run("legacy-marsh-settle-" + str(number), focus=points[0][:2])
        for x, y, _ in points:
            if stock:
                editor.set_player(1)
                _require(int(editor.start_action(17)) == 17, "Native Marsh17 did not select.")
                select_count += 1
            for state in (1, 2, 2, 3):
                if stock:
                    result = int(editor.action(17, x, y, 1, 1, 0, 0, state))
                    action_digest.update(struct.pack("<HHii", x, y, state, result)); negative += result < 0
                ticks.run("legacy-marsh-cadence", focus=(x, y))
        _require(len(ticks.log) == plan.tick_limit and all(tuple(row["focus"]) == xy and row["canaries"]
                 for row, xy in zip(ticks.log, _cadence(plan), strict=True)), "Marsh focus/cadence/canaries differ.")
        converted = editor.save("converted.map")
        actual = check_legacy_marsh_output(plan, converted["path"], arm, phase=phase)[2]
        _require(actual == river._public_pin(converted), "Marsh saved map pin differs.")
        for row in held:
            row.check()
        native._unchanged(native_pin); plan.require_unchanged()
    tick_digest = hashlib.sha256()
    for row in ticks.log:
        tick_digest.update(struct.pack("<HHi", *row["focus"], row["numTiles"]))
        tick_digest.update(bytes.fromhex(row["returnPrefixHex"]))
    result = {**plan.as_dict(), "schema": "legacy-marsh-worker/1", "phase": phase, "arm": arm,
              "stage_receipt": stage_pin, "input": selected, "parent_receipt": parent_pin,
              "producer": own, "native_sha256": native.NATIVE_SHA256, "converted": actual,
              "tick_count": len(ticks.log), "inner_seconds_limit": INNER_SECONDS,
              "action_count": 4 * len(plan.cells) if stock else 0, "select_count": select_count,
              "negative_action_returns": negative, "action_sha256": action_digest.hexdigest(),
              "tick_sha256": tick_digest.hexdigest(), "focus_order_sha256": _focus_hash(plan),
              "mask_sha256": _mask_hash(plan), "canaries_all_true": True, "inputs_unchanged": True,
              "clock_or_count_reset": False, "requires_process_retirement": True}
    _receipt(plan, result, phase, arm, stage_pin, stage, parent=parent, parent_pin=parent_pin)
    raw = (json.dumps(result, indent=2) + "\n").encode("utf8")
    _require(len(raw) <= river.MAX_RECEIPT_BYTES, "Marsh worker receipt exceeds64KiB.")
    with (out / "marsh-result.json").open("xb") as stream:
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    return result


def _support(before, after, width):
    _require(len(before) == len(after) and len(before) % width == 0, "Marsh auxiliary extent differs.")
    return frozenset(at for at in range(len(before) // width)
                     if before[at * width:(at + 1) * width] != after[at * width:(at + 1) * width])


def check_legacy_marsh_completion(plan, stage_receipt, receipts):
    """Require matched absolute noop and settled native stock/typed authority.

    The first stock auxiliary transient is reported, not filtered. The only
    handoff is the first typed map, whose fields and auxiliaries equal its fresh
    reopen, after all six lifetimes complete. The
    caller independently joins actual OS identities and owner retirement.
    """
    _bounded(plan); _require(type(receipts) is dict and set(receipts) == {phase + "-" + arm for phase in PHASES for arm in ARMS},
                            "All six Marsh worker receipts are required.")
    plan.require_unchanged(); stage, stage_pin = _stage(plan, stage_receipt)
    held = [ford._Binding.read(stage_receipt, stage_pin["sha256"]), ford._Binding.read(stage["staged"]["path"], stage["staged"]["sha256"])]
    values, pins, auxiliary = {}, {}, {}
    for phase in PHASES:
        for arm in ARMS:
            key = phase + "-" + arm; values[key], pins[key] = river._read_receipt(receipts[key])
            held.append(ford._Binding.read(receipts[key], pins[key]["sha256"]))
            parent = "first-" + arm if phase == "fresh" else None
            _receipt(plan, values[key], phase, arm, stage_pin, stage, parent=values.get(parent), parent_pin=pins.get(parent))
            declared = values[key]["converted"]; held.append(ford._Binding.read(declared["path"], declared["sha256"]))
            _, auxiliary[key], actual = check_legacy_marsh_output(plan, declared["path"], arm, phase=phase)
            _require(actual == declared, "Marsh output differs from its worker pin.")
    producers = {river._producer(row["producer"]) for row in values.values()}
    _require(len(producers) == 6 and not producers.intersection(plan.inherited_producers), "Marsh reused a current or inherited native lifetime.")
    output_ids = [ford._Binding.read(row["converted"]["path"], row["converted"]["sha256"]).signature[:2] for row in values.values()]
    _require(len(set(output_ids)) == 6 and not set(output_ids).intersection(row.signature[:2] for row in (*plan.bindings, *held[:2])),
             "Marsh output aliases another output, stage or inherited input.")
    _require(auxiliary["first-noop"] == auxiliary["fresh-noop"] == plan.base_aux, "Matched Marsh no-op auxiliary changed absolutely.")
    _require(auxiliary["fresh-stock"] == auxiliary["fresh-typed"] and auxiliary["first-typed"] == auxiliary["fresh-typed"],
             "Settled native stock/typed or typed first/fresh complete auxiliaries differ.")
    clocks = {tuple(row for row in _protected(maps.plain(Path(values["fresh-" + arm]["converted"]["path"]))) if row[0] == CLOCK_SECTION)
              for arm in ARMS}
    _require(len(clocks) == 1, "Fresh Marsh arms differ in the native clock counter.")
    clock_changed = clocks != {tuple(row for row in plan.protected if row[0] == CLOCK_SECTION)}
    selected = {row[1] for row in plan.cells}
    settled = [_support(a, b, width) for a, b, (_, width, _) in zip(plan.base_aux, auxiliary["fresh-typed"], keep.AUX, strict=True)]
    _require(settled[0].issubset(selected), "Settled Marsh3036 changed outside admitted centers.")
    _require(all(not changed.intersection(support) for changed, support in zip(settled, plan.keep_aux_support, strict=True)),
             "Settled Marsh displaced an authenticated keep auxiliary preimage.")
    transient = [_support(a, b, width) for a, b, (_, width, _) in zip(auxiliary["first-stock"], auxiliary["first-typed"], keep.AUX, strict=True)]
    for row in held:
        row.check()
    plan.require_unchanged()
    return {**plan.as_dict(), "legacy_marsh_verified": True, "settled_stock_typed_verified": True,
            "receipts": pins, "stage_receipt": stage_pin, "settled_typed": values["first-typed"]["converted"],
            "fresh_clock_counter_changed": clock_changed,
            "first_stock_transient3036": len(transient[0]), "first_stock_transient3036_outside_mask": len(transient[0] - selected),
            "first_stock_transient3934_bytes": len(transient[1]),
            "settled3036_write_count": len(settled[0]), "settled3934_byte_write_count": len(settled[1]),
            "keep_aux_displaced_support_overlap": [0, 0], "keep_composition_verified": False}


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("preflight", "stage", "close", "verify"))
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--phase", choices=PHASES); parser.add_argument("--arm", choices=ARMS)
    parser.add_argument("--output", type=Path); parser.add_argument("--game-root", type=Path)
    parser.add_argument("--stage-receipt", type=Path); parser.add_argument("--parent-receipt", type=Path)
    parser.add_argument("--receipt", nargs=2, action="append", default=[])
    args = parser.parse_args(argv)
    try:
        if args.mode == "preflight":
            _require(not args.receipt and all(value is None for value in (args.phase, args.arm, args.output, args.game_root, args.stage_receipt, args.parent_receipt)), "Preflight rejects worker/output arguments.")
        elif args.mode == "stage":
            _require(args.output is not None and not args.receipt and all(value is None for value in (args.phase, args.arm, args.game_root, args.stage_receipt, args.parent_receipt)), "Stage rejects unused worker arguments.")
        elif args.mode == "close":
            _require(not args.receipt and all(value is not None for value in (args.phase, args.arm, args.output, args.game_root, args.stage_receipt)), "Close needs explicit role/output/game/stage.")
        else:
            _require(args.stage_receipt is not None and all(value is None for value in (args.phase, args.arm, args.output, args.game_root, args.parent_receipt))
                     and len(args.receipt) == 6 and len(dict(args.receipt)) == 6, "Verify is read-only and needs six distinct roles.")
        plan = planning.prepare_legacy_marsh(args.inputs)
        if args.mode == "preflight": result = plan.as_dict()
        elif args.mode == "stage": result = stage_legacy_marsh(plan, args.output)
        elif args.mode == "close": result = close_legacy_marsh(plan, args.phase, args.arm, args.stage_receipt, args.output, args.game_root, parent_receipt=args.parent_receipt)
        else: result = check_legacy_marsh_completion(plan, args.stage_receipt, dict(args.receipt))
    except (ValueError, OSError) as error:
        print(json.dumps({"error": str(error), "full_conversion_verified": False})); return 1
    print(json.dumps(result, indent=2)); return 0


if __name__ == "__main__":
    raise SystemExit(main())
