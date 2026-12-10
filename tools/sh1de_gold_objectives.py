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


def encode_objectives(objectives, count_payload, records, *, target_year=TARGET_EVENT_YEAR):
    """Materialize the fixed-date records in the audited v236 format."""
    objectives = tuple(objectives)
    if not 0 < len(objectives) <= EVENT_CAPACITY or not all(isinstance(item, GoldObjective) for item in objectives):
        raise ValueError("Select one or more supported objectives within the event capacity.")
    if _count(count_payload) != 0 or len(records) != EVENT_CAPACITY * TARGET_STRIDE or any(records):
        raise ValueError("Select a Crusader template with an empty original event table.")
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


def prepare_objectives(source, template, *, include_starting_gold=False, preserve_start_date=False):
    """Read the verified fields and prepare replacements for one atomic map write."""
    import shcde_map_rewrite as crusader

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
        objectives = decode_objectives(original.read(EVENT_COUNT_SECTION).data, original.read(EVENT_RECORDS_SECTION).data)
        starting_goods = original.read(STARTING_GOODS_SECTION) if include_starting_gold else None
    for section_id, value in ((START_YEAR_SECTION, TARGET_EVENT_YEAR), (START_MONTH_SECTION, 0)):
        field, info = crusader.read_section(template, section_id, max_section_bytes=4, with_info=True)
        if not info["raw_size_validated"] or field != struct.pack("<i", value):
            raise ValueError("Select a Crusader invasion template starting in January 1181.")
    before_count = crusader.read_section(template, EVENT_COUNT_SECTION)
    before_records = crusader.read_section(template, EVENT_RECORDS_SECTION)
    target_year = SOURCE_EVENT_YEAR if preserve_start_date else TARGET_EVENT_YEAR
    replacements = encode_objectives(objectives, before_count, before_records, target_year=target_year)
    if preserve_start_date:
        replacements[START_YEAR_SECTION] = struct.pack("<i", target_year)
    details = {"objectives": [{"threshold": item.threshold, "outcome": item.outcome} for item in objectives],
               "source_version": 202, "target_version": 236, "target_event_year": target_year}
    if starting_goods is not None:
        target_goods, target_info = crusader.read_section(
            template, STARTING_GOODS_SECTION, max_section_bytes=STARTING_GOODS_BYTES, with_info=True)
        if not starting_goods.raw_size_validated or not target_info["raw_size_validated"]:
            raise ValueError("Expected the verified raw starting goods layout in both maps.")
        replacement, amount = transfer_starting_gold(starting_goods.data, target_goods)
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
