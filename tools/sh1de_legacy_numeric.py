"""Explicit legacy201/active300 numeric preparation, not invasion conversion.

Only source-derived current/default height and measured visual tuples are
prepared. Native-derived fields remain the selected clean template's fields.
The caller must perform three isolated native closes, verify the last pair,
then apply the later max visual stamp and verify two further isolated closes.
Native DLL lifetime/resource ownership belongs to the existing worker/owner.
Source physical features, effects, entities and scenario state are NOT ported.
No existing v202 converter or terrain-transfer default is changed by this API.
"""
from collections import Counter
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import struct
import stat
import sys
import uuid

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import sh1de_height_transfer as height
import sh1de_map_inventory as maps
from sh1de_map_payload import SectionReader, encode_dcl_runs
from sh1de_output_paths import checked_output
import shcde_map_rewrite as rewrite

PROFILE = "sh1de-201-numeric300"
FIELDS = ((3037, 1), (3005, 1), (3045, 1), (3003, 4), (3006, 1), (3007, 2), (3030, 1))
_STORED_PROTECTED = (3004, 3010, 3012, 4013, 3015, 3026, 1038, 1062, 1063)
_SCALAR_PROTECTED = (1050, 1056, 1057, 1058)
# These numeric tuples occur in the qualified whole legacy201 input. The
# source logic is guarded, reported and never transplanted as target logic.
_COARSE_STONE_CONTEXTS = frozenset({
    (8, 8, 0), (8, 8, 0x2000), (8, 8, 0x3000), (8, 8, 0x8000), (8, 8, 0xB000),
    (9, 9, 0), (10, 10, 0), (10, 10, 0x2000), (10, 10, 0x3000),
    (11, 11, 0), (12, 12, 0), (13, 13, 0), (14, 14, 0), (15, 15, 0),
    (16, 16, 0), (19, 19, 0), (20, 20, 0), (21, 21, 0), (22, 22, 0),
    (26, 26, 0), (30, 30, 0), (32, 32, 0)})


def _require(value, message):
    if not value:
        raise ValueError(message)


def _same(path, signature):
    _require(maps.signature(maps.plain(path).lstat()) == signature, "Numeric input identity or metadata changed.")


def _pairs():
    # Reuse the maintained height component's ordinal arithmetic and domain.
    for y in range(50, 350):
        width = 2 * min(y - 49, 350 - y)
        x = (400 - width) // 2
        source = height._source_cell_ordinal(x, y)
        target = height.crusader_cell_ordinal(x + 200, y + 200)
        for delta in range(width):
            yield source + delta, target + delta


def _read_fields(path):
    path = maps.plain(Path(path)); signature = maps.signature(path.lstat())
    _require(path.is_file() and 0 < signature[2] <= 8 * 1024 * 1024, "Expected a bounded numeric .map.")
    height._target_size(path, signature, active_size=300)
    result = []
    for section, width in FIELDS:
        raw, info = rewrite.read_section(path, section, max_section_bytes=height.TARGET_CELLS * width, with_info=True)
        _require(info["crc_verified"] and len(raw) == height.TARGET_CELLS * width, "Unverified numeric layer extent or CRC.")
        result.append(raw)
    _same(path, signature)
    return tuple(result)


def _protected(path):
    """Exact existing stored containers plus verified decoded scalar state."""
    path = maps.plain(Path(path)); signature = maps.signature(path.lstat())
    layout = rewrite.inspect_file(path)
    rows = {row["id"]: row for row in layout["sections"]}
    result = []
    with path.open("rb") as stream:
        _require(maps.signature(os.fstat(stream.fileno())) == signature, "Container input changed.")
        for section in (*_STORED_PROTECTED, *_SCALAR_PROTECTED):
            if section in _STORED_PROTECTED:
                # Opaque native records are retained by exact stored framing
                # and bytes, not decoded or assigned a new semantic/CRC claim.
                # In particular3015 legitimately expands beyond11MiB.
                row = rows[section]
                _require(row["stored_bytes"] <= 8 * 1024 * 1024, "Protected container exceeds map bound.")
                stream.seek(row["absolute_offset"])
                remaining = row["stored_bytes"]; digest = hashlib.sha256()
                while remaining:
                    block = stream.read(min(1024 * 1024, remaining))
                    _require(bool(block), "Truncated protected container.")
                    remaining -= len(block); digest.update(block)
                result.append((section, row["compression_flag"], row["uncompressed_bytes"], row["stored_bytes"], digest.hexdigest()))
            else:
                raw, info = rewrite.read_section(path, section, max_section_bytes=4096, with_info=True)
                _require(info["crc_verified"] or info["raw_size_validated"], "Unverified protected scalar.")
                result.append((section, len(raw), hashlib.sha256(raw).hexdigest()))
        _require(maps.signature(os.fstat(stream.fileno())) == signature, "Container input changed.")
    _same(path, signature)
    return tuple(result)


def _visual_planes(visual, logic, heights, defaults, blank):
    """Pure tuple transform; source logic is a guard/hold report, never output."""
    _require(all(isinstance(value, bytes) for value in (visual, logic, heights, defaults, blank)), "Numeric planes must be immutable bytes.")
    _require(len(visual) == len(heights) == len(defaults) == height.SOURCE_CELLS
             and len(logic) == height.SOURCE_CELLS * 4 and len(blank) == height.TARGET_CELLS, "Wrong numeric plane extent.")
    _require(set(visual) <= {0, 2, 4, 8, 10, 32, 64}, "Unmeasured legacy visual value.")
    initial = bytearray(blank); final = bytearray(blank); maxima = []; held = []; physical = Counter()
    for source, target in _pairs():
        code, current, default = visual[source], heights[source], defaults[source]
        word = struct.unpack_from("<I", logic, source * 4)[0]
        for name, bit in (("sea", 1), ("river", 0x100000), ("Ford", 0x200000), ("impassable_0x80", 0x80), ("iron_unqualified", 0x80000)):
            physical[name] += bool(word & bit)
        if code == 32:
            _require((current, default, word) == (0, 8, 0x100000), "Unmeasured held effect tuple.")
            held.append(target)  # Explicitly retain the selected blank, not a mapping.
        elif code == 10:
            _require((current, default) == (156, 156), "Unmeasured maximum-height tuple.")
            maxima.append(target); final[target] = 8
        else:
            if code in (4, 8):
                expected = 80 if code == 4 else 130
                _require(current == default == expected, "Unmeasured plateau tuple.")
            if code == 64:
                _require((current, default, word) in _COARSE_STONE_CONTEXTS, "Unmeasured coarse-stone tuple.")
            initial[target] = final[target] = code
    return bytes(initial), bytes(final), tuple(maxima), tuple(held), tuple(sorted(physical.items()))


@dataclass(frozen=True)
class LegacyNumericPlan:
    """Immutable, signature-bound partial numeric plan; never full-map admission.

    Callers retain the source/template unchanged through every native process
    and writer. Signatures detect ordinary identity/size/mtime drift, not hostile
    metadata-preserving writes; the existing worker also requires SHA-256 pins.
    Maximum/effect counts come from the selected input, never a shipped map ID.
    """
    source: Path
    template: Path
    source_signature: tuple
    target_signature: tuple
    initial_fields: tuple
    final_visual: bytes
    maximum_ordinals: tuple
    held_effect_ordinals: tuple
    physical_features_not_transferred: tuple
    protected_template: tuple

    def require_unchanged(self):
        _same(self.source, self.source_signature); _same(self.template, self.target_signature)

    def initial_replacements(self):
        return dict(zip((3037, 3005, 3045), self.initial_fields[:3], strict=True))

    def as_dict(self):
        return {"source_profile": PROFILE, "source": str(self.source), "template": str(self.template),
                "source_signature": self.source_signature, "target_signature": self.target_signature,
                "active_size": 300, "maximum_cells": len(self.maximum_ordinals), "held_effect_cells": len(self.held_effect_ordinals),
                "physical_features_not_transferred": dict(self.physical_features_not_transferred),
                "source_logic_transferred": False, "full_map_converted": False, "gameplay_verified": False}


def prepare_legacy_numeric(source, template, *, source_profile):
    """Prepare only numeric replacements for explicit original201/active300.

    The template must be an actual clean native flat active300 invasion, with
    its native derived planes retained. All physical/effect holds remain for
    the eventual combined planner; this partial API cannot publish a full port.
    """
    _require(source_profile == PROFILE and type(source_profile) is str, "Select the explicit legacy numeric profile.")
    source, template = maps.plain(Path(source)), maps.plain(Path(template))
    heights, details, source_sig, target_sig = height.prepare_heights(source, template, active_size=300,
        source_profile=height.LEGACY_HEIGHT_PROFILE)
    _require(details["source_role"] == [3, 1], "Legacy numeric preparation requires the measured invasion role.")
    _require_clean_template(template, target_sig)
    target = _read_fields(template)
    active = tuple(ordinal for _, ordinal in _pairs())
    _require(all((target[0][i], target[1][i], target[2][i], target[4][i]) == (0, 8, 8, 0) for i in active),
             "Use a clean native blank numeric template.")
    _require(all(struct.unpack_from("<I", target[3], i * 4)[0] in (0x10, 0x20, 0x30, 0x8000) for i in active),
             "Blank template has unqualified physical context.")
    with SectionReader(source, max_output_bytes=height.SOURCE_CELLS * 4) as reader:
        values = [reader.read(section) for section in (1037, 1003, 1005, 1045)]
        _require(reader.directory_version == 201 and all(value.crc_verified for value in values), "Unverified legacy numeric source.")
    first, final, maxima, held, physical = _visual_planes(*(value.data for value in values), target[0])
    initial = (first, heights[3005], heights[3045], *target[3:])
    _same(source, source_sig); _same(template, target_sig)
    return LegacyNumericPlan(source, template, source_sig, target_sig, initial, final, maxima, held, physical, _protected(template))


def _require_clean_template(template, signature):
    # Reuse the actual maintained role/unit/building/event parsers. Checking
    # flat heights alone is not evidence of an empty native editor template.
    import sh1de_gold_objectives as objectives
    import sh1de_archer_plan as archers
    import shcde_native_replay as native
    objectives._require_invasion(template, signature)
    archers.require_empty_target_units(template)
    records, info = rewrite.read_section(template, 4013, max_section_bytes=4000 * 812, with_info=True)
    _require(info["crc_verified"] and not native.active_buildings(records), "Template contains active buildings.")
    for section, extent in ((3012, 641600), (3026, 641600), (1038, 128000)):
        raw, info = rewrite.read_section(template, section, max_section_bytes=extent, with_info=True)
        _require(info["crc_verified"] and len(raw) == extent and not any(raw), "Template has nonempty reference/effect state.")
    count, ci = rewrite.read_section(template, 1062, max_section_bytes=4, with_info=True)
    events, ei = rewrite.read_section(template, 1063,
        max_section_bytes=objectives.EVENT_CAPACITY * objectives.TARGET_STRIDE, with_info=True)
    _require(ci["raw_size_validated"] and ei["crc_verified"], "Unverified empty template event table.")
    objectives._require_empty_target_events(count, events)
    _same(template, signature)


def _write(plan, base, output, replacements, expected_fields, *, protected_roots=()):
    _require(isinstance(plan, LegacyNumericPlan), "A typed legacy numeric plan is required.")
    plan.require_unchanged(); base = maps.plain(Path(base)); signature = maps.signature(base.lstat())
    roots = (*protected_roots, plan.source, plan.template, base)
    output = checked_output(output, roots)
    _require(output.suffix.casefold() == ".map" and output.parent.is_dir() and not output.exists(), "Choose a fresh independent numeric .map.")
    parent = output.parent.stat()
    draft = output.parent / (".legacy-numeric-" + uuid.uuid4().hex + ".map")
    def compress(raw):
        plan.require_unchanged(); _same(base, signature)
        return encode_dcl_runs(raw, max_input_bytes=height.TARGET_CELLS,
                              max_output_bytes=height.TARGET_CELLS * 9 // 8 + 16)
    created_identity = None
    def discard_created_draft():
        if created_identity is None:
            return False  # rewrite_map never positively returned this output.
        try:
            current = draft.lstat()
            if not stat.S_ISREG(current.st_mode) or (current.st_dev, current.st_ino) != created_identity:
                return False  # A replacement belongs to someone else.
            draft.unlink()
            return True
        except FileNotFoundError:
            return True
        except OSError:
            return False
    try:
        receipt = rewrite.rewrite_map(base, draft, replacements, compressor=compress,
            expected_signature=signature, protected_roots=roots, max_section_bytes=height.TARGET_CELLS)
        created = maps.plain(draft).lstat()
        _require(stat.S_ISREG(created.st_mode), "Numeric draft is not a regular created file.")
        created_identity = (created.st_dev, created.st_ino)
        draft_signature = maps.signature(created)
        _require(_read_fields(draft) == expected_fields, "Numeric writer changed an unselected field.")
        _require(_protected(draft) == plan.protected_template, "Numeric writer changed protected containers.")
        plan.require_unchanged(); _same(base, signature); _same(draft, draft_signature)
        checked_output(output, roots)
        current = maps.plain(output.parent).stat()
        _require((current.st_dev, current.st_ino) == (parent.st_dev, parent.st_ino), "Numeric output directory changed.")
        result = {**plan.as_dict(), "map": {**receipt, "output": str(output)}, "only_replaced_sections": sorted(replacements)}
        os.link(draft, output)  # All semantic/source checks precede final publication.
    except BaseException:
        discard_created_draft()
        raise
    if not discard_created_draft():
        result["unremoved_draft_path"] = str(draft)
    return result


def stage_legacy_numeric(plan, output, *, protected_roots=()):
    """Transactional initial three-plane write; no native load or child launch."""
    return _write(plan, plan.template, output, plan.initial_replacements(), plan.initial_fields, protected_roots=protected_roots)


def check_numeric_pair(plan, initial_stage, first, fresh, *, maximum=False):
    """Require a complete stable native pair, exact primaries and containers.

    The caller must bind these to genuine isolated worker receipts and SHA pins.
    Distinct file identities are required; this check alone cannot prove separate
    native process lifetimes, even for two different files with equal bytes.
    Native-derived fields are verified stable, never synthesized in Python.
    """
    _require(isinstance(plan, LegacyNumericPlan) and type(maximum) is bool, "Expected a typed numeric stage.")
    plan.require_unchanged()
    first_identity = maps.plain(Path(first)).stat()
    fresh_identity = maps.plain(Path(fresh)).stat()
    _require((first_identity.st_dev, first_identity.st_ino) != (fresh_identity.st_dev, fresh_identity.st_ino),
             "Numeric verification requires distinct first/fresh file identities and genuine separate-lifetime receipts.")
    _require(_read_fields(initial_stage) == plan.initial_fields, "Initial input differs from its numeric plan.")
    before, after = _read_fields(first), _read_fields(fresh)
    _require(before == after, "Native numeric pair is not stable across all seven complete fields.")
    expected_visual = plan.final_visual if maximum else plan.initial_fields[0]
    _require(before[0] == expected_visual and before[2] == plan.initial_fields[2], "Native changed prepared visual/default bytes.")
    # Reuse the maintained active300 perimeter normalization; no new flag mask.
    import shcde_native_replay as native
    native.check_saved_ground(initial_stage, first, fresh, active_size=300)
    _require(all(_protected(path) == plan.protected_template for path in (initial_stage, first, fresh)),
             "Native numeric phase changed protected containers.")
    plan.require_unchanged()
    return before


def stage_legacy_maximum(plan, initial_stage, before, fresh, output, *, protected_roots=()):
    """After initial settlement, stamp only source max visuals, retaining native fields.

    No count such as 224 is an admission constant. A later max pair must still
    be independently verified by check_numeric_pair(maximum=True).
    """
    fields = check_numeric_pair(plan, initial_stage, before, fresh)
    _require(bool(plan.maximum_ordinals), "This source has no later maximum stamp.")
    changes = {i for i, (a, b) in enumerate(zip(fields[0], plan.final_visual, strict=True)) if a != b}
    _require(changes == set(plan.maximum_ordinals), "Later max stamp changes another visual cell.")
    return _write(plan, fresh, output, {3037: plan.final_visual}, (plan.final_visual, *fields[1:]), protected_roots=protected_roots)


def main(argv=None):
    """Numeric-only prepare/verify entry; never launches a native process."""
    import argparse
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("initial", "maximum", "verify-initial", "verify-maximum"))
    for flag in ("source", "template"):
        parser.add_argument("--" + flag, type=Path, required=True)
    parser.add_argument("--source-profile", choices=(PROFILE,), required=True)
    for flag in ("output", "initial-stage", "before", "fresh"):
        parser.add_argument("--" + flag, type=Path)
    args = parser.parse_args(argv)
    try:
        pair = (args.initial_stage, args.before, args.fresh)
        if args.phase == "initial":
            _require(args.output is not None and not any(value is not None for value in pair), "Initial requires only a fresh output, not pair inputs.")
        else:
            _require(all(value is not None for value in pair), "This phase requires initial-stage, before and fresh inputs.")
            _require((args.output is not None) == (args.phase == "maximum"), "Only maximum writes an output; verify phases are read-only.")
        plan = prepare_legacy_numeric(args.source, args.template, source_profile=args.source_profile)
        if args.phase.startswith("verify-"):
            check_numeric_pair(plan, *pair, maximum=args.phase == "verify-maximum")
            result = {**plan.as_dict(), "numeric_pair_verified": True, "maximum_pair": args.phase == "verify-maximum"}
        else:
            from local_installer import discover_installs
            from sh1de_output_paths import protected_roots
            games = discover_installs(); roots = [Path(path) for path in games.get("sh1de", ())]
            for path in games.get("shcde", ()):
                roots.extend(protected_roots(shc_root=Path(path)))
            result = (stage_legacy_numeric(plan, args.output, protected_roots=roots) if args.phase == "initial" else
                      stage_legacy_maximum(plan, *pair, args.output, protected_roots=roots))
    except (ValueError, OSError) as error:
        print(json.dumps({"error": str(error), "full_map_converted": False}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
