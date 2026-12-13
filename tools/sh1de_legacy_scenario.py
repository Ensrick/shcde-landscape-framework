"""Explicit partial v201/300 scenario-byte transport after world workers.

This module does not extend the v202 gold/full-invasion admission contracts.
It stages source date, the exact25-word authored economy and only declared
active188-byte records into a new v236 map. It preserves every active byte,
adds the measured40 zero bytes per target row and holds action semantics.
Nonzero inactive source rows are refused unless the caller explicitly selects
the active-only/source-tail-held policy. Neither policy claims a full port.
"""
import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import stat
import struct
import uuid

import sh1de_gold_objectives as objectives
import sh1de_height_transfer as height
import sh1de_map_inventory as maps
from sh1de_map_payload import SectionReader, encode_dcl_runs
from sh1de_output_paths import checked_output
import shcde_map_rewrite as rewrite

PROFILE = "sh1de-201-active-scenario300"
REFUSE_INACTIVE = "refuse"
HOLD_INACTIVE = "active-only-source-tail-held"
INACTIVE_POLICIES = (REFUSE_INACTIVE, HOLD_INACTIVE)
SECTIONS = (1056, 1057, 1058, 1062, 1063)
EXTENTS = (4, 4, 100, 4, 45600)


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _same(path, signature):
    _require(maps.signature(maps.plain(path).lstat()) == signature, "Scenario input changed.")


def _sha(path, signature):
    _same(path, signature)
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        _require(maps.signature(os.fstat(stream.fileno())) == signature, "Scenario input replaced.")
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
        _require(maps.signature(os.fstat(stream.fileno())) == signature, "Scenario input changed while hashing.")
    _same(path, signature)
    return digest.hexdigest()


def transport_active_events(source_count, source_records, target_count, target_records, *, inactive_policy=REFUSE_INACTIVE):
    """Pure framing codec, not action admission or native compatibility.

    Inputs must be immutable. Count0..200 and every active188-byte prefix are
    retained. The target must have an entirely empty200x228 table. Inactive
    source bytes never disappear without explicit caller acknowledgement and
    a returned digest/slot disclosure; they remain in the unchanged source.
    """
    _require(type(inactive_policy) is str and inactive_policy in INACTIVE_POLICIES, "Select an explicit inactive-source policy.")
    _require(all(isinstance(value, bytes) for value in (source_count, source_records, target_count, target_records)),
             "Scenario codec inputs must be immutable bytes.")
    count = objectives._count(source_count)
    _require(len(source_records) == objectives.EVENT_CAPACITY * objectives.SOURCE_STRIDE, "Unexpected original188-byte event table extent.")
    objectives._require_empty_target_events(target_count, target_records)
    start = count * objectives.SOURCE_STRIDE
    tail = source_records[start:]
    slots = tuple(index for index in range(count, objectives.EVENT_CAPACITY)
                  if any(source_records[index * 188:(index + 1) * 188]))
    _require(not slots or inactive_policy == HOLD_INACTIVE,
             "Nonzero inactive source rows require explicit active-only/source-tail-held policy.")
    rows = tuple(source_records[index * 188:(index + 1) * 188] for index in range(count))
    # The existing codec is called only after exact row/count validation.
    replacements = objectives._transport_dated_rows(rows, target_count, target_records)
    return replacements, (count, slots, hashlib.sha256(tail).hexdigest(), len(tail),
                          tuple(hashlib.sha256(row).hexdigest() for row in rows))


def _target_sections(base):
    result = []
    for sid, extent in zip(SECTIONS, EXTENTS):
        data, info = rewrite.read_section(base, sid, max_section_bytes=extent, with_info=True)
        _require(len(data) == extent and (info["crc_verified"] if sid == 1063 else info["raw_size_validated"]),
                 "Unverified target scenario section " + str(sid) + ".")
        result.append((sid, data))
    return tuple(result)


@dataclass(frozen=True)
class LegacyScenarioPlan:
    """Owned immutable prepared bytes tied to this exact final world-worker base.

    No native lifetime is retained. Prepare after numeric/water/entity workers
    close; staging refuses changed source/base/preimages. Only five sections
    are replaced, in a new independent file. All actions remain unadmitted.
    """
    source: Path
    base: Path
    source_signature: tuple
    base_signature: tuple
    source_sha256: str
    base_sha256: str
    expected_sections: tuple
    replacement_sections: tuple
    inactive_policy: str
    event_details: tuple

    def require_unchanged(self):
        _same(self.source, self.source_signature)
        _same(self.base, self.base_signature)

    def as_dict(self):
        count, slots, tail_sha, tail_bytes, prefixes = self.event_details
        raw = dict(self.replacement_sections)
        return {"source_profile": PROFILE, "source": str(self.source), "base": str(self.base),
                "source_sha256": self.source_sha256, "base_sha256": self.base_sha256,
                "source_version": 201, "target_version": 236, "active_size": 300, "source_role": [3, 1],
                "only_replaced_sections": list(SECTIONS),
                "authored_start_year": struct.unpack("<i", raw[1056])[0], "authored_start_month0": struct.unpack("<i", raw[1057])[0],
                "authored_starting_goods": list(struct.unpack("<25i", raw[1058])),
                "active_event_count": count, "ordered_active188_sha256": list(prefixes), "target_extension_bytes_per_row": 40,
                "target_extensions_and_inactive_rows_zero": True,
                "inactive_source": {"policy": self.inactive_policy, "nonzero_slots": list(slots), "bytes": tail_bytes,
                                    "sha256": tail_sha, "retained_in_unchanged_source_only": True, "copied_to_target": False},
                "partial_scenario_byte_transport": True, "complete_source_event_table_copied": not slots,
                "action_admission_qualified": False, "live_stock_delivery_qualified": False,
                "native_loading_verified": False, "full_invasion_converted": False, "gameplay_verified": False}


def prepare_legacy_scenario(source, base, *, source_profile, inactive_policy=REFUSE_INACTIVE):
    """Prepare an explicit partial v201/300 stage; never select it implicitly.

    Date words are copied literally, without changing years or reconstructing
    row headers/conditions/repeat state. Existing gold+nine qualified stock
    helpers enforce their current bounds. Every other stock word must already
    match the base; the resulting entire25-word vector must equal the source.
    No broad action/condition recognizer is introduced by this framing role.
    """
    _require(type(source_profile) is str and source_profile == PROFILE, "Select the explicit original201 scenario transport profile.")
    source, base = maps.plain(Path(source)), maps.plain(Path(base))
    _require(source.suffix.casefold() == base.suffix.casefold() == ".map", "Select source and final world-base .map files.")
    source_sig, base_sig = maps.signature(source.lstat()), maps.signature(base.lstat())
    _require(height._legacy_height_role(source, source_sig, 300) == (3, 1), "Original scenario transport requires invasion role3/1.")
    with SectionReader(source, max_output_bytes=37600) as reader:
        _require(reader.directory_version == 201, "Explicit scenario transport requires actual original map version201.")
        size = reader.read(1050)
        _require(size.raw_size_validated and size.data == struct.pack("<I", 300), "Original scenario source must have raw active size300.")
        source_sections = {}
        for sid, extent in zip(SECTIONS, (4, 4, 100, 4, 37600)):
            field = reader.read(sid)
            _require(len(field.data) == extent and (field.crc_verified if sid == 1063 else field.raw_size_validated),
                     "Unverified original scenario section " + str(sid) + ".")
            source_sections[sid] = bytes(field.data)
    objectives._require_invasion(base, base_sig)
    height._target_size(base, base_sig, 300)  # Also requires v236/tag4036.
    expected = _target_sections(base)
    target = dict(expected)
    events, details = transport_active_events(source_sections[1062], source_sections[1063], target[1062], target[1063],
                                               inactive_policy=inactive_policy)
    goods, _ = objectives.transfer_starting_gold(source_sections[1058], target[1058])
    goods = objectives._transfer_qualified_starting_goods(source_sections[1058], target[1058], goods)
    _require(goods == source_sections[1058], "Unqualified starting-goods slots differ from the final world base.")
    replacements = {1056: source_sections[1056], 1057: source_sections[1057], 1058: goods, **events}
    return LegacyScenarioPlan(source, base, source_sig, base_sig, _sha(source, source_sig), _sha(base, base_sig),
                              expected, tuple((sid, replacements[sid]) for sid in SECTIONS), inactive_policy, details)


def stage_legacy_scenario(plan, output, *, protected_roots=()):
    """Publish one complete partial stage; no native load or action activation API.

    Reprepare against the same inputs before writing, then validate the complete
    selected draft bytes and input bookends before exclusive final publication.
    Unknown/unselected base sections and opaque bytes use the existing writer.
    A failure removes only a positively identified draft created by this call.
    """
    _require(isinstance(plan, LegacyScenarioPlan), "A typed immutable legacy scenario plan is required.")
    plan.require_unchanged()
    fresh = prepare_legacy_scenario(plan.source, plan.base, source_profile=PROFILE, inactive_policy=plan.inactive_policy)
    _require(fresh == plan and _target_sections(plan.base) == plan.expected_sections, "Prepared scenario bytes/preimages changed.")
    roots = (*protected_roots, plan.source, plan.base)
    output = checked_output(output, roots)
    _require(output.suffix.casefold() == ".map" and output.parent.is_dir() and not output.exists(), "Choose a fresh independent scenario .map.")
    parent = output.parent.stat()
    draft = output.parent / (".legacy-scenario-" + uuid.uuid4().hex + ".map")
    created = None
    def compress(raw):
        plan.require_unchanged()
        packed = encode_dcl_runs(raw, max_input_bytes=45600, max_output_bytes=45600)
        plan.require_unchanged()
        return packed
    def discard():
        if created is None:
            return False
        try:
            current = draft.lstat()
            if stat.S_ISREG(current.st_mode) and (current.st_dev, current.st_ino) == created:
                draft.unlink()
                return True
            return False
        except FileNotFoundError:
            return True
        except OSError:
            return False
    try:
        receipt = rewrite.rewrite_map(plan.base, draft, dict(plan.replacement_sections), compressor=compress,
                                      expected_signature=plan.base_signature, protected_roots=roots, max_section_bytes=45600)
        status = maps.plain(draft).lstat()
        _require(stat.S_ISREG(status.st_mode), "Scenario draft is not a regular created file.")
        created = status.st_dev, status.st_ino
        draft_sig = maps.signature(status)
        _require(_target_sections(draft) == plan.replacement_sections, "Scenario draft selected bytes differ.")
        plan.require_unchanged(); _same(draft, draft_sig)
        _require(_target_sections(plan.base) == plan.expected_sections, "Final worker scenario preimages changed.")
        _require(_sha(plan.source, plan.source_signature) == plan.source_sha256
                 and _sha(plan.base, plan.base_signature) == plan.base_sha256,
                 "Scenario input content changed before publication.")
        checked_output(output, roots)
        current_parent = maps.plain(output.parent).stat()
        _require((current_parent.st_dev, current_parent.st_ino) == (parent.st_dev, parent.st_ino), "Scenario output directory changed.")
        result = {**plan.as_dict(), "map": {**receipt, "output": str(output)}}
        os.link(draft, output)
    except BaseException:
        discard()
        raise
    if not discard():
        result["unremoved_draft_path"] = str(draft)
    return result


def main(argv=None):
    from local_installer import discover_installs
    from sh1de_output_paths import protected_roots
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("source", "base", "output"):
        parser.add_argument("--" + flag, type=Path, required=True)
    parser.add_argument("--source-profile", choices=(PROFILE,), required=True)
    parser.add_argument("--inactive-source-policy", choices=INACTIVE_POLICIES, default=REFUSE_INACTIVE)
    args = parser.parse_args(argv)
    try:
        games = discover_installs()
        roots = [Path(path) for path in games.get("sh1de", ())]
        for path in games.get("shcde", ()):
            roots.extend(protected_roots(shc_root=Path(path)))
        plan = prepare_legacy_scenario(args.source, args.base, source_profile=args.source_profile,
                                       inactive_policy=args.inactive_source_policy)
        result = stage_legacy_scenario(plan, args.output, protected_roots=roots)
    except (ValueError, OSError) as error:
        print(json.dumps({"error": str(error), "full_invasion_converted": False, "output_written": False}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
