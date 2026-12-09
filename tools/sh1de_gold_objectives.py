"""Transfer the audited, start-scheduled gold objectives between scenario templates."""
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
EVENT_CAPACITY = 200
SOURCE_STRIDE = 188
TARGET_STRIDE = 228
SOURCE_START_YEAR = 1066
TARGET_START_YEAR = 1181
GOLD_CONDITION = 4
CONDITION_TABLE = 28
EVENT_HEADER = struct.Struct("<iiihhiihBB")
CONDITION = struct.Struct("<hBB")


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
        required = (0, SOURCE_START_YEAR, 3, 0, 0, 0, 1, 0, 0)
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


def encode_objectives(objectives, count_payload, records):
    """Materialize equivalent start-scheduled records in the audited v236 format."""
    objectives = tuple(objectives)
    if not 0 < len(objectives) <= EVENT_CAPACITY or not all(isinstance(item, GoldObjective) for item in objectives):
        raise ValueError("Select one or more supported objectives within the event capacity.")
    if _count(count_payload) != 0 or len(records) != EVENT_CAPACITY * TARGET_STRIDE or any(records):
        raise ValueError("Select a Crusader template with an empty original event table.")
    target = bytearray(records)
    for index, goal in enumerate(objectives):
        offset = index * TARGET_STRIDE
        action = ("win", "lose").index(goal.outcome)
        EVENT_HEADER.pack_into(target, offset, 0, TARGET_START_YEAR, 3, 0, 0, 0, action, 1, 0, 0)
        CONDITION.pack_into(target, offset + CONDITION_TABLE + GOLD_CONDITION * CONDITION.size, goal.threshold, 0, 1)
    return {EVENT_COUNT_SECTION: struct.pack("<I", len(objectives)), EVENT_RECORDS_SECTION: bytes(target)}


def _require_invasion(path, signature):
    # The fifth preamble block starts with the native scenario type in both
    # authored formats. Build maps have type 0 and the invasion controls 3.
    with path.open("rb") as stream:
        if maps.signature(os.fstat(stream.fileno())) != signature:
            raise ValueError("Map changed before reading its scenario type.")
        reader = maps.HeaderReader(stream, signature[2])
        position = 4
        for _ in range(4):
            position += reader.word(position) + 4
        if reader.word(position) < 4 or reader.word(position + 4) != 3:
            raise ValueError("Gold objective transfer requires invasion maps.")
        if maps.signature(os.fstat(stream.fileno())) != signature:
            raise ValueError("Map changed while reading its scenario type.")


def transfer_objectives(source, template, output, *, protected_roots=()):
    """Stage a separate Crusader map with equivalent events, leaving both inputs intact.

    This handles the event table only. Map features, other scenario elements and
    campaign progression retain the caller's template state. Runtime outcome
    semantics have to be qualified separately from editor save/reload.
    """
    import shcde_map_rewrite as crusader

    source = maps.plain(Path(source))
    template = maps.plain(Path(template))
    if any(Path(path).suffix.casefold() != ".map" for path in (source, template, output)):
        raise ValueError("Select Stronghold, Crusader template and output .map files.")
    source_signature = maps.signature(source.lstat())
    target_signature = maps.signature(template.lstat())
    _require_invasion(source, source_signature)
    _require_invasion(template, target_signature)
    with SectionReader(source) as original:
        if original.directory_version != 202:
            raise ValueError("Gold objective transfer requires the audited Stronghold map version 202.")
        objectives = decode_objectives(original.read(EVENT_COUNT_SECTION).data, original.read(EVENT_RECORDS_SECTION).data)
    if maps.signature(source.lstat()) != source_signature:
        raise ValueError("Source map changed during objective extraction.")
    before_count = crusader.read_section(template, EVENT_COUNT_SECTION)
    before_records = crusader.read_section(template, EVENT_RECORDS_SECTION)
    replacements = encode_objectives(objectives, before_count, before_records)
    receipt = crusader.rewrite_map(template, output, replacements, compressor=encode_dcl_runs,
                                  protected_roots=(*protected_roots, source), expected_signature=target_signature)
    return {"objectives": [{"threshold": item.threshold, "outcome": item.outcome} for item in objectives],
            "source_version": 202, "target_version": 236, "target_start_year": TARGET_START_YEAR,
            "map": receipt, "full_scenario_converted": False, "gameplay_verified": False}


def main(argv=None):
    from local_installer import discover_installs
    from sh1de_output_paths import protected_roots

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--template", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        games = discover_installs()
        roots = [Path(path) for path in games.get("sh1de", ())]
        for path in games.get("shcde", ()):
            roots.extend(protected_roots(shc_root=Path(path)))
        receipt = transfer_objectives(args.source, args.template, args.output, protected_roots=roots)
    except (ValueError, OSError) as error:
        print(json.dumps({"error": str(error), "full_scenario_converted": False}))
        return 1
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
