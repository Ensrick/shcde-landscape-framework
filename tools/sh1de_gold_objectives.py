"""Transfer the audited gold objectives and optional starting gold."""
import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import struct
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import sh1de_map_inventory as maps
from sh1de_map_payload import SectionReader, encode_dcl_runs


EVENT_COUNT_SECTION = 1062
EVENT_RECORDS_SECTION = 1063
STARTING_GOODS_SECTION = 1058
START_YEAR_SECTION = 1056
START_MONTH_SECTION = 1057
EVENT_CAPACITY = 200
SOURCE_STRIDE = 188
TARGET_STRIDE = 228
SOURCE_EVENT_YEAR = 1066
TARGET_EVENT_YEAR = 1181
GOLD_CONDITION = 4
CONDITION_TABLE = 28
EVENT_HEADER = struct.Struct("<iiihhiihBB")
CONDITION = struct.Struct("<hBB")
STARTING_GOODS_BYTES = 25 * 4
STARTING_GOLD_OFFSET = 15 * 4
# Matched SH1/SHC GameData.startingGoodsLimits editor bounds. Only these
# non-gold slots have paired native setter/save/fresh-reopen qualification.
# Those native controls exercise sentinels and mission amounts, not every
# integer within these UI bounds or actual gameplay stock delivery.
_QUALIFIED_STARTING_GOODS_LIMITS = ((2, 5000), (3, 200), (10, 1000), (11, 1000),
                                   (12, 1000), (13, 1000), (14, 200), (21, 200), (23, 200))
# (month, action, and/or, active condition, value), in authored native order.
_DATED_CLOCK_PROFILE = ((0, 0, 1, GOLD_CONDITION, 1000),
                        (0, 7, 0, 0, 0), (1, 1, 1, GOLD_CONDITION, 123))
# Exact native-authored generic hazard/AUTO loss rows: month, action, data,
# repeat interval and repeat count. The control establishes stored row state,
# not living wheat/cow behavior or aggregate population equivalence.
_DATED_HAZARD_PROFILE = ((1, 11, 1, 0, 10), (2, 12, 0, 0, 0), (3, 19, 0, 0, 0),
                         (4, 11, 2, 1, 1), (6, 11, 3, 0, 0), (7, 1, 0, 0, 0))
_HAZARD_DISABLED_CONDITIONS = ((5, 0, 10), (6, 0, 10), (7, 0, 10), (17, 0, 10),
                               (22, 5, 0), (23, 5, 0), (24, 1, 0))


@dataclass(frozen=True)
class GoldObjective:
    threshold: int
    outcome: str

    def __post_init__(self):
        if type(self.threshold) is not int or not 1 <= self.threshold <= 25000:
            raise ValueError("Gold objective threshold must be between 1 and 25,000.")
        if self.outcome not in ("win", "lose"):
            raise ValueError("Gold objective outcome must be win or lose.")


def _count(payload):
    if len(payload) != 4:
        raise ValueError("Scenario event count section must contain one UInt32.")
    count, = struct.unpack("<I", payload)
    if count > EVENT_CAPACITY:
        raise ValueError("Scenario event count exceeds the audited capacity.")
    return count


def decode_objectives(count_payload, records):
    """Read the specific v202 source record layout verified by native authoring."""
    count = _count(count_payload)
    if len(records) != EVENT_CAPACITY * SOURCE_STRIDE:
        raise ValueError("Unexpected Stronghold event table size.")
    objectives = []
    for index in range(count):
        offset = index * SOURCE_STRIDE
        month, year, kind, done, pre_done, action_data, action, combine, repeat, repeats = EVENT_HEADER.unpack_from(records, offset)
        required = (0, SOURCE_EVENT_YEAR, 3, 0, 0, 0, 1, 0, 0)
        if (month, year, kind, done, pre_done, action_data, combine, repeat, repeats) != required or action not in (0, 1):
            raise ValueError(f"Unsupported date, action or state in source event {index + 1}.")
        conditions = tuple(CONDITION.unpack_from(records, offset + CONDITION_TABLE + CONDITION.size * slot)
                           for slot in range(40))
        active = [slot for slot, (_, _, enabled) in enumerate(conditions) if enabled]
        threshold, subtype, enabled = conditions[GOLD_CONDITION]
        if active != [GOLD_CONDITION] or (subtype, enabled) != (0, 1):
            raise ValueError(f"Source event {index + 1} must contain one enabled gold condition.")
        objectives.append(GoldObjective(threshold, ("win", "lose")[action]))
    return tuple(objectives)


def _require_empty_target_events(count_payload, records):
    if _count(count_payload) != 0 or len(records) != EVENT_CAPACITY * TARGET_STRIDE or any(records):
        raise ValueError("Select a Crusader template with an empty original event table.")


def _dated_clock_rows(count_payload, records, starting_goods):
    """Recognize only the original one-shot Jan win/TIME_ON/Feb loss profile.

    This is separate from the public fixed-January gold codec. Disabled condition
    parameters are typed source fields, not native defaults: preserve every byte.
    Only the active conditions, pristine headers and source economy below qualify.
    Complete native row/table preservation is still checked by the replay worker.
    """
    count = _count(count_payload)
    if len(records) != EVENT_CAPACITY * SOURCE_STRIDE:
        raise ValueError("Unexpected Stronghold event table size.")
    if not any(EVENT_HEADER.unpack_from(records, index * SOURCE_STRIDE)[6] == 7 for index in range(count)):
        return None
    if count != 3 or starting_goods != struct.pack("<25i", *([0] * 15 + [500] + [0] * 9)):
        raise ValueError("Dated timeline requires its three-row profile and original starting goods.")
    if any(records[count * SOURCE_STRIDE:]):
        raise ValueError("Dated timeline has nonzero unused source records.")
    rows = []
    for index, (month, action, combine, condition, value) in enumerate(_DATED_CLOCK_PROFILE):
        row = bytes(records[index * SOURCE_STRIDE:(index + 1) * SOURCE_STRIDE])
        expected = (month, SOURCE_EVENT_YEAR, 3, 0, 0, 0, action, combine, 0, 0)
        if EVENT_HEADER.unpack_from(row) != expected:
            raise ValueError("Dated timeline header/order differs from the qualified profile.")
        active = [slot for slot in range(40) if CONDITION.unpack_from(row, CONDITION_TABLE + slot * CONDITION.size)[2]]
        if active != [condition] or CONDITION.unpack_from(row, CONDITION_TABLE + condition * CONDITION.size) != (value, 0, 1):
            raise ValueError("Dated timeline condition differs from the qualified profile.")
        rows.append(row)
    return tuple(rows)


def _dated_hazard_rows(count_payload, records, starting_goods):
    """Recognize only the six verified generic dated rows in native order."""
    count = _count(count_payload)
    if len(records) != EVENT_CAPACITY * SOURCE_STRIDE:
        raise ValueError("Unexpected Stronghold event table size.")
    if not any(EVENT_HEADER.unpack_from(records, index * SOURCE_STRIDE)[6] in (11, 12, 19)
               for index in range(count)):
        return None
    if count != len(_DATED_HAZARD_PROFILE) or starting_goods != bytes(STARTING_GOODS_BYTES):
        raise ValueError("Hazard timeline requires its exact six rows and zero source starting goods.")
    if any(records[count * SOURCE_STRIDE:]):
        raise ValueError("Hazard timeline has nonzero unused source records.")
    defaults = {slot: (value, subtype, 0) for slot, value, subtype in _HAZARD_DISABLED_CONDITIONS}
    rows = []
    for index, (month, action, data, interval, repeat_count) in enumerate(_DATED_HAZARD_PROFILE):
        start = index * SOURCE_STRIDE
        row = bytes(records[start:start + SOURCE_STRIDE])
        expected = (month, SOURCE_EVENT_YEAR, 3, 0, 0, data, action, 1, interval, repeat_count)
        if EVENT_HEADER.unpack_from(row) != expected:
            raise ValueError("Hazard timeline header/order differs from the qualified profile.")
        for slot in range(40):
            condition = CONDITION.unpack_from(row, CONDITION_TABLE + slot * CONDITION.size)
            expected_condition = (0, 0, 1) if action == 1 and slot == 0 else defaults.get(slot, (0, 0, 0))
            if condition != expected_condition:
                raise ValueError("Hazard timeline condition differs from the qualified profile.")
        rows.append(row)
    return tuple(rows)


def _transport_dated_rows(rows, count_payload, records):
    _require_empty_target_events(count_payload, records)
    # These widths are the authenticated v202/v236 format contract. The native
    # saved control preserved all188 source bytes and exactly40 extension zeros.
    target = b"".join(row + bytes(TARGET_STRIDE - SOURCE_STRIDE) for row in rows)
    target += bytes((EVENT_CAPACITY - len(rows)) * TARGET_STRIDE)
    return {EVENT_COUNT_SECTION: struct.pack("<I", len(rows)), EVENT_RECORDS_SECTION: target}


def encode_objectives(objectives, count_payload, records, *, target_year=TARGET_EVENT_YEAR):
    """Materialize the fixed-date records in the audited v236 format."""
    objectives = tuple(objectives)
    if not 0 < len(objectives) <= EVENT_CAPACITY or not all(isinstance(item, GoldObjective) for item in objectives):
        raise ValueError("Select one or more supported objectives within the event capacity.")
    _require_empty_target_events(count_payload, records)
    if target_year not in (SOURCE_EVENT_YEAR, TARGET_EVENT_YEAR):
        raise ValueError("Select a starting year verified by the native invasion controls.")
    target = bytearray(records)
    for index, goal in enumerate(objectives):
        offset = index * TARGET_STRIDE
        action = ("win", "lose").index(goal.outcome)
        EVENT_HEADER.pack_into(target, offset, 0, target_year, 3, 0, 0, 0, action, 1, 0, 0)
        CONDITION.pack_into(target, offset + CONDITION_TABLE + GOLD_CONDITION * CONDITION.size, goal.threshold, 0, 1)
    return {EVENT_COUNT_SECTION: struct.pack("<I", len(objectives)), EVENT_RECORDS_SECTION: bytes(target)}


def transfer_starting_gold(source, target):
    """Copy ordinary gold, leaving the template's other 24 starting goods intact."""
    if len(source) != STARTING_GOODS_BYTES or len(target) != STARTING_GOODS_BYTES:
        raise ValueError("Starting goods must contain exactly 25 Int32 quantities.")
    amount, = struct.unpack_from("<i", source, STARTING_GOLD_OFFSET)
    if not 0 <= amount <= 10000:
        raise ValueError("Starting gold must be between 0 and 10,000.")
    result = bytearray(target)
    struct.pack_into("<i", result, STARTING_GOLD_OFFSET, amount)
    return bytes(result), amount


def _transfer_qualified_starting_goods(source, target, gold_replacement):
    """Copy nine proven slots only; the caller still checks complete equality.

    Other slots retain the template value and must already match the source.
    This full-invasion gate never changes standalone gold or dated profiles.
    Inputs are borrowed bytes; validation precedes copying into owned memory.
    """
    source_slots = struct.unpack("<25i", source)
    target_slots = struct.unpack("<25i", target)
    if any(amount < 0 for amount in (*source_slots, *target_slots)):
        raise ValueError("Full invasion starting goods must be nonnegative.")
    if target_slots[15] > 10000:
        raise ValueError("Starting gold must be between 0 and 10,000.")
    for slot, maximum in _QUALIFIED_STARTING_GOODS_LIMITS:
        if source_slots[slot] > maximum or target_slots[slot] > maximum:
            raise ValueError(f"Starting goods slot {slot} exceeds its verified editor limit {maximum}.")
    replacement = bytearray(gold_replacement)
    for slot, _ in _QUALIFIED_STARTING_GOODS_LIMITS:
        struct.pack_into("<i", replacement, slot * 4, source_slots[slot])
    return bytes(replacement)


def _require_invasion(path, signature):
    # The fifth preamble block identifies the scenario and its standalone
    # subtype. Both authored invasions use the exact pair (3, 1).
    with path.open("rb") as stream:
        if maps.signature(os.fstat(stream.fileno())) != signature:
            raise ValueError("Map changed before reading its scenario type.")
        reader = maps.HeaderReader(stream, signature[2])
        position = 4
        for _ in range(4):
            position += reader.word(position) + 4
        if (reader.word(position) < 8 or reader.word(position + 4) != 3
                or reader.word(position + 8) != 1):
            raise ValueError("Gold objective transfer requires invasion maps.")
        if maps.signature(os.fstat(stream.fileno())) != signature:
            raise ValueError("Map changed while reading its scenario type.")


def prepare_objectives(source, template, *, include_starting_gold=False, preserve_start_date=False,
                       require_matching_starting_goods=False):
    """Prepare verified replacements without modifying either map.

    Full-invasion matching copies the nine qualified non-gold slots within
    their matched editor bounds; every other slot must already match. The
    staged inventory must match all 25 source words. Standalone gold defaults
    and the existing exact clock profile retain their previous behavior.
    The separate six-row hazard profile requires full-invasion matching.
    """
    import shcde_map_rewrite as crusader

    if require_matching_starting_goods and not include_starting_gold:
        raise ValueError("Matching starting goods requires starting-gold transfer.")
    source = maps.plain(Path(source))
    template = maps.plain(Path(template))
    source_signature = maps.signature(source.lstat())
    target_signature = maps.signature(template.lstat())
    _require_invasion(source, source_signature)
    _require_invasion(template, target_signature)
    with SectionReader(source) as original:
        if original.directory_version != 202:
            raise ValueError("Gold objective transfer requires the audited Stronghold map version 202.")
        for section_id, value in ((START_YEAR_SECTION, SOURCE_EVENT_YEAR), (START_MONTH_SECTION, 0)):
            field = original.read(section_id)
            if not field.raw_size_validated or field.data != struct.pack("<i", value):
                raise ValueError("Select a Stronghold invasion starting in January 1066.")
        count = original.read(EVENT_COUNT_SECTION)
        records = original.read(EVENT_RECORDS_SECTION)
        starting_goods = original.read(STARTING_GOODS_SECTION) if include_starting_gold else None
        dated_rows = None
        hazard = False
        if include_starting_gold is True and preserve_start_date is True:
            dated_rows = _dated_clock_rows(count.data, records.data, starting_goods.data)
            if dated_rows is None and require_matching_starting_goods is True:
                dated_rows = _dated_hazard_rows(count.data, records.data, starting_goods.data)
                hazard = dated_rows is not None
            if dated_rows is not None and (not count.raw_size_validated or not records.crc_verified):
                raise ValueError("Dated timeline requires a raw count and CRC-verified source records.")
        if hazard:
            objectives = ()
        elif dated_rows is None:
            objectives = decode_objectives(count.data, records.data)
        else:
            objectives = tuple(GoldObjective(value, ("win", "lose")[action])
                               for _, action, _, _, value in _DATED_CLOCK_PROFILE if action in (0, 1))
    for section_id, value in ((START_YEAR_SECTION, TARGET_EVENT_YEAR), (START_MONTH_SECTION, 0)):
        field, info = crusader.read_section(template, section_id, max_section_bytes=4, with_info=True)
        if not info["raw_size_validated"] or field != struct.pack("<i", value):
            raise ValueError("Select a Crusader invasion template starting in January 1181.")
    if hazard:
        before_count, count_info = crusader.read_section(template, EVENT_COUNT_SECTION,
                                                         max_section_bytes=4, with_info=True)
        before_records, records_info = crusader.read_section(template, EVENT_RECORDS_SECTION,
                                                             max_section_bytes=EVENT_CAPACITY * TARGET_STRIDE,
                                                             with_info=True)
        if not count_info["raw_size_validated"] or not records_info["crc_verified"]:
            raise ValueError("Hazard timeline requires a raw target count and a CRC-verified empty event table.")
    else:
        before_count = crusader.read_section(template, EVENT_COUNT_SECTION)
        before_records = crusader.read_section(template, EVENT_RECORDS_SECTION)
    target_year = SOURCE_EVENT_YEAR if preserve_start_date else TARGET_EVENT_YEAR
    replacements = (encode_objectives(objectives, before_count, before_records, target_year=target_year)
                    if dated_rows is None else _transport_dated_rows(dated_rows, before_count, before_records))
    if preserve_start_date:
        replacements[START_YEAR_SECTION] = struct.pack("<i", target_year)
    details = {"objectives": [{"threshold": item.threshold, "outcome": item.outcome} for item in objectives],
               "source_version": 202, "target_version": 236, "target_event_year": target_year}
    if hazard:
        details["dated_timeline"] = {"kind": "feb_to_aug_hazards_auto_lose", "rows": [
            {"month": month, "year": SOURCE_EVENT_YEAR, "action": action, "action_data": data,
             "condition": 0 if action == 1 else None, "value": 0 if action == 1 else None,
             "and_or": 1, "repeat_interval": interval, "repeat_count": repeat_count}
            for month, action, data, interval, repeat_count in _DATED_HAZARD_PROFILE]}
    elif dated_rows is not None:
        details["dated_timeline"] = {"kind": "jan_win_time_on_feb_lose", "rows": [
            {"month": month, "year": SOURCE_EVENT_YEAR, "action": action,
             "condition": condition, "value": value, "and_or": combine}
            for month, action, combine, condition, value in _DATED_CLOCK_PROFILE]}
    if starting_goods is not None:
        target_goods, target_info = crusader.read_section(
            template, STARTING_GOODS_SECTION, max_section_bytes=STARTING_GOODS_BYTES, with_info=True)
        if not starting_goods.raw_size_validated or not target_info["raw_size_validated"]:
            raise ValueError("Expected the verified raw starting goods layout in both maps.")
        if hazard and target_goods != bytes(STARTING_GOODS_BYTES):
            raise ValueError("Hazard timeline requires zero Crusader template starting goods.")
        replacement, amount = transfer_starting_gold(starting_goods.data, target_goods)
        if require_matching_starting_goods and dated_rows is None:
            replacement = _transfer_qualified_starting_goods(starting_goods.data, target_goods, replacement)
        if dated_rows is not None and replacement != starting_goods.data:
            raise ValueError("Dated timeline requires the original complete starting economy.")
        if require_matching_starting_goods and replacement != starting_goods.data:
            source_slots = struct.unpack("<25i", starting_goods.data)
            staged_slots = struct.unpack("<25i", replacement)
            differing = [str(index) for index, (source_amount, staged_amount)
                         in enumerate(zip(source_slots, staged_slots)) if source_amount != staged_amount]
            raise ValueError("Non-gold starting goods differ from the Crusader template at slots "
                             + ", ".join(differing) + ".")
        replacements[STARTING_GOODS_SECTION] = replacement
        details["starting_gold"] = amount
    if maps.signature(source.lstat()) != source_signature or maps.signature(template.lstat()) != target_signature:
        raise ValueError("Map changed during objective extraction.")
    return replacements, details, source_signature, target_signature


def transfer_objectives(source, template, output, *, protected_roots=(), include_starting_gold=False):
    """Stage a separate Crusader map with converted events, leaving both inputs intact.

    The template provides geometry, placements, and scenario fields outside
    the verified events and optional starting gold.
    """
    import shcde_map_rewrite as crusader

    source = maps.plain(Path(source))
    template = maps.plain(Path(template))
    if any(Path(path).suffix.casefold() != ".map" for path in (source, template, output)):
        raise ValueError("Select Stronghold, Crusader template and output .map files.")
    replacements, details, source_signature, target_signature = prepare_objectives(
        source, template, include_starting_gold=include_starting_gold)

    def compress(data):
        if maps.signature(source.lstat()) != source_signature:
            raise ValueError("Source map changed during objective transfer.")
        encoded = encode_dcl_runs(data)
        if maps.signature(source.lstat()) != source_signature:
            raise ValueError("Source map changed during objective transfer.")
        return encoded

    receipt = crusader.rewrite_map(template, output, replacements, compressor=compress,
                                  protected_roots=(*protected_roots, source), expected_signature=target_signature)
    return {**details, "map": receipt, "full_scenario_converted": False, "gameplay_verified": False}


def main(argv=None):
    from local_installer import discover_installs
    from sh1de_output_paths import protected_roots

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--template", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--include-starting-gold", action="store_true",
                        help="Copy the source's ordinary starting gold into the scenario template.")
    args = parser.parse_args(argv)
    try:
        games = discover_installs()
        roots = [Path(path) for path in games.get("sh1de", ())]
        for path in games.get("shcde", ()):
            roots.extend(protected_roots(shc_root=Path(path)))
        receipt = transfer_objectives(args.source, args.template, args.output, protected_roots=roots,
                                      include_starting_gold=args.include_starting_gold)
    except (ValueError, OSError) as error:
        print(json.dumps({"error": str(error), "full_scenario_converted": False}))
        return 1
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
