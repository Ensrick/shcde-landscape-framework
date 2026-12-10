"""Explicit partial legacy201/active300 Ford transport after verified River.

Ordinary primary-marker contexts and exact elevated source tuples are eligible.
Ordinary derived tails are retained, not interpreted or copied; completion
requires actual complete-field native equality for the selected input. Low marker
transport and the distinct 9/9 geometry-preserving transport remain separate
ordered phases. Each phase requires separately owned first/fresh closes;
the 9/9 close retains the witnessed noop-before-preserve initialization.
No stock reshaping, path copying, actors, crossing, rendering or complete-map
conversion is claimed. Existing v202 entrypoints are not changed.
"""
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import stat
import struct
import sys
import uuid

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import sh1de_height_transfer as height
import sh1de_legacy_numeric as numeric
import sh1de_legacy_river as river
import sh1de_map_inventory as maps
from sh1de_map_payload import SectionReader, encode_dcl_runs
from sh1de_output_paths import checked_output
import sh1de_sea_plan as common
import shcde_map_rewrite as rewrite

PROFILE = "sh1de-201-ford300"
PHASES = ("ordinary", "low", "preserve")
CAPS = (500, 2, 1)  # Tested work ceilings, not required source counts.
MAX_SOURCE_CENTERS = 520  # Bounded source census, not a required mask size.
FORD, RIVER = river.FORD, river.RIVER
#1026 is an additional fail-closed effect/reference check; it is not a mapped
# source feature. The measured520 Ford centers are all zero in this plane.
OCCUPANCY = (1004, 1010, 1012, 1026)
INITIAL_FOCI = ((373, 433), (402, 400), (418, 379), (435, 418))
LOW = ((0, 1, 9, FORD, 1, 16, 255), (0, 2, 10, FORD, 2, 2, 255))
PRESERVE = (0, 9, 9, FORD, 0, 0, 255)
_require = river._require


def _sample(fields, at):
    return tuple(struct.unpack_from("<I" if width == 4 else "<H", raw, at * width)[0]
                 if width != 1 else raw[at] for raw, (_, width) in zip(fields, numeric.FIELDS, strict=True))


def _occ(planes, at):
    return tuple(struct.unpack_from("<H", raw, at * 2)[0] for raw in planes)


def _read_source(path):
    result = []
    with SectionReader(path) as reader:
        _require(reader.directory_version == 201, "Ford requires explicit original201 source.")
        for section, width in numeric.FIELDS:
            value = reader.read(section - 2000)
            _require(value.crc_verified and len(value.data) == height.SOURCE_CELLS * width, "Unverified Ford source plane.")
            result.append(value.data)
        occupied = []
        for section in OCCUPANCY:
            value = reader.read(section)
            _require(value.crc_verified and len(value.data) == height.SOURCE_CELLS * 2, "Unverified Ford source occupancy.")
            occupied.append(value.data)
    return tuple(result), tuple(occupied)


def _target_occupancy(path):
    result = []
    for section in OCCUPANCY:
        raw, info = rewrite.read_section(path, section + 2000, max_section_bytes=height.TARGET_CELLS * 2, with_info=True)
        _require(info["crc_verified"] and len(raw) == height.TARGET_CELLS * 2, "Unverified Ford target occupancy.")
        result.append(raw)
    return tuple(result)


def _classify(source, target, source_occ, target_occ):
    """Return complete immutable source-derived rows; never infer a path rule.

    Row is (source ordinal, target ordinal, source seven-tuple, target tuple,
    class, reason). Center occupancy suffices only for the ordinary class;
    elevated profiles require the witnessed clear radius-one context.
    """
    pairs = dict(numeric._pairs()); active = set(pairs)
    rows = []
    all_fords = sum(bool(word & FORD) for (word,) in struct.iter_unpack("<I", source[3]))
    for before, after in pairs.items():
        if not river._word(source[3], before) & FORD:
            continue
        a, b = _sample(source, before), _sample(target, after)
        _require(a[3] == FORD and b[3] == 0 and a[:3] == b[:3] and a[0] == 0,
                 "Ford requires exact source word and matching prepared primary context.")
        _require(not any(_occ(target_occ, after)), "Ford target center is occupied.")
        x, y = common._coordinates(before)
        local = tuple(common._ordinal(x + dx, y + dy, 400) for dx in (-1, 0, 1) for dy in (-1, 0, 1))
        clear = all(at in active and not any(_occ(source_occ, at)) and not any(_occ(target_occ, pairs[at]))
                    and source[0][at] != 32 for at in local)
        if any(_occ(source_occ, before)):
            category, reason = "held", "source-center-occupied"
        elif a[:3] == (0, 0, 8):
            category, reason = "ordinary", "measured-primary-marker-transport"
        elif a in LOW and b == (*a[:3], 0, *a[4:]) and clear:
            category, reason = "low", "exact-stock-matched-low-tuple"
        elif a == PRESERVE and b == (*a[:3], 0, *a[4:]) and clear:
            category, reason = "preserve", "geometry-preservation-not-stock-reshaping"
        else:
            category, reason = "held", "unmeasured-height-derived-or-neighborhood-context"
        rows.append((before, after, a, b, category, reason))
    _require(all_fords == len(rows) and 0 < len(rows) <= MAX_SOURCE_CENTERS,
             "Ford source mask is empty, outside active300 or above the520-center work ceiling.")
    for phase, cap in zip(PHASES, CAPS, strict=True):
        _require(sum(row[4] == phase for row in rows) <= cap, "Ford class exceeds its measured work ceiling.")
    _require(all(sum(row[4] == "low" and row[2] == profile for row in rows) <= 1 for profile in LOW),
             "Repeated elevated Ford profile is outside the measured scope.")
    _require(any(row[4] != "held" for row in rows), "No measured Ford tuple is eligible.")
    return tuple(rows)


def _leaf_foci(rows, source, target, source_occ, target_occ):
    """Reuse the original deterministic two-context focus selection.

    These are initialization observations, not a radius-based mutation rule.
    Their complete predicates and tie breaks are part of this narrow profile.
    """
    pairs = dict(numeric._pairs()); active = set(pairs)
    rivers = {at for at in active if river._word(source[3], at) == RIVER}
    zero, neighbor = [], []
    for before, after, a, b, category, _ in rows:
        if category != "ordinary":
            continue
        x, y = common._coordinates(before)
        local = {common._ordinal(x + dx, y + dy, 400) for dx in (-1, 0, 1) for dy in (-1, 0, 1)} - {before}
        if not local.issubset(active) or any(any(_occ(source_occ, at)) or any(_occ(target_occ, pairs[at]))
                                            or source[0][at] == 32 for at in local):
            continue
        near = len(local & rivers)
        if a == (0, 0, 8, FORD, 0, 0, 255) and b == (0, 0, 8, 0, 0, 0, 255) and near == 0 \
                and all(river._word(target[3], pairs[at]) == 0 for at in local):
            distance = min((max(abs(dx), abs(dy)) for dx in range(-8, 9) for dy in range(-8, 9)
                            if common._ordinal(x + dx, y + dy, 400) in rivers), default=9)
            zero.append((-distance, before, (x + 200, y + 200)))
        if near == 1 and a[-1] == b[-1] != 255:
            neighbor.append((b[5] != 0, a[5] != 0, before, (x + 200, y + 200)))
    _require(zero and neighbor, "The measured clear zero/one-River focus contexts are absent.")
    return (min(zero)[-1], min(neighbor)[-1])


@dataclass(frozen=True)
class _Binding:
    path: Path
    bytes: int
    sha256: str
    signature: tuple

    @classmethod
    def read(cls, path, expected=None):
        pin = river._pin(path, expected)
        return cls(Path(pin["path"]), pin["bytes"], pin["sha256"], tuple(pin["signature"]))

    def public(self):
        return {"path": str(self.path), "bytes": self.bytes, "sha256": self.sha256}

    def check(self):
        river._same_pin(self.path, {**self.public(), "signature": self.signature})


@dataclass(frozen=True)
class LegacyFordPlan:
    """One source/verified-River binding; a plan is not launch authority."""
    inputs: Path
    bindings: tuple
    rows: tuple
    base: Path
    fields: tuple
    protected: tuple
    foci: tuple

    def __post_init__(self):
        _require(type(self.bindings) is tuple and len(self.bindings) == 9
                 and all(isinstance(pin, _Binding) and pin.path.is_absolute() for pin in self.bindings)
                 and self.inputs == self.bindings[0].path and self.base == self.bindings[-2].path,
                 "Ford requires immutable complete input/River bindings.")
        _require(type(self.fields) is tuple and len(self.fields) == 7
                 and all(type(raw) is bytes and len(raw) == height.TARGET_CELLS * width
                         for raw, (_, width) in zip(self.fields, numeric.FIELDS, strict=True)), "Ford fields must be complete immutable bytes.")
        _require(type(self.rows) is tuple and 0 < len(self.rows) <= MAX_SOURCE_CENTERS
                 and all(type(row) is tuple and len(row) == 6 and type(row[2]) is tuple and type(row[3]) is tuple
                         and row[4] in (*PHASES, "held") for row in self.rows)
                 and [row[0] for row in self.rows] == sorted({row[0] for row in self.rows}), "Invalid immutable Ford partition.")
        pairs = dict(numeric._pairs())
        _require(all(pairs.get(row[0]) == row[1] and len(row[2]) == len(row[3]) == 7 for row in self.rows), "Ford ordinal join differs.")
        _require(all(sum(row[4] == phase for row in self.rows) <= cap for phase, cap in zip(PHASES, CAPS, strict=True))
                 and all(sum(row[4] == "low" and row[2] == profile for row in self.rows) <= 1 for profile in LOW),
                 "Ford immutable class exceeds the measured operation bounds.")
        _require(type(self.foci) is tuple and len(self.foci) == 2
                 and all(type(xy) is tuple and len(xy) == 2 and all(type(n) is int for n in xy) for xy in self.foci)
                 and type(self.protected) is tuple and all(type(row) is tuple for row in self.protected), "Ford schedule/protection must be immutable.")

    @property
    def phases(self):
        return tuple(phase for phase in PHASES if any(row[4] == phase for row in self.rows))

    @property
    def source(self):
        return self.bindings[1].path

    def require_unchanged(self):
        for binding in self.bindings:
            binding.check()

    def as_dict(self):
        return {"source_profile": PROFILE, "inputs": self.bindings[0].public(),
                "river_base": self.bindings[-2].public(),
                "phase_counts": {phase: sum(row[4] == phase for row in self.rows) for phase in PHASES},
                "held": [{"source_ordinal": a, "target_ordinal": b, "reason": reason} for a, b, _, _, group, reason in self.rows if group == "held"],
                "center_identity_sha256": hashlib.sha256(repr(self.rows).encode("ascii")).hexdigest(),
                "full_conversion_verified": False, "gameplay_verified": False, "rendering_verified": False,
                "stock_reshaping_equivalence_claimed": False}

    def expected(self, phase, *, before=False):
        _require(phase in self.phases, "Absent or unsupported Ford phase.")
        last = PHASES.index(phase) - int(before)
        logic = bytearray(self.fields[3])
        for _, at, _, _, group, _ in self.rows:
            if group in PHASES and PHASES.index(group) <= last:
                struct.pack_into("<I", logic, at * 4, FORD)
        return (*self.fields[:3], bytes(logic), *self.fields[4:])

    def focus(self, phase):
        _require(phase in self.phases, "Absent Ford phase.")
        if phase == "preserve":
            row = next(row for row in self.rows if row[4] == phase)
            x, y = common._coordinates(row[0])
            return ((x + 200, y + 200),) * 6
        extra = tuple(tuple(value + 200 for value in common._coordinates(row[0]))
                      for profile in LOW for row in self.rows if row[4] == "low" and row[2] == profile)
        return (*INITIAL_FOCI, *self.foci, *(extra if phase == "low" else ()))


def prepare_legacy_ford(inputs):
    """Authenticate all three River workers and re-read actual complete maps.

    Input JSON is only a convenient set of exact pins, not a capability. The
    caller must join worker identities to the existing owner closure evidence.
    No map ID, private reference body or expected bank count is used here.
    """
    value, manifest = river._read_receipt(inputs)
    _require(value.get("schema") == "legacy-ford-inputs/1", "Select explicit Ford input schema.")
    source, base = value.get("source"), value.get("numeric_base")
    for pin in (source, base):
        river._public_pin(pin)
    receipts = value.get("river_receipts")
    _require(type(receipts) is dict and set(receipts) == {"stock", "fresh", "reference"}, "All three River receipts are required.")
    bindings = [_Binding.read(inputs, manifest["sha256"])]
    for pin in (source, base, *receipts.values()):
        river._public_pin(pin)
        current = river._pin(pin["path"], pin["sha256"])
        _require(river._public_pin(current) == pin, "Ford input pin differs.")
        bindings.append(_Binding.read(current["path"], current["sha256"]))
    plan = river.prepare_legacy_river(source["path"], base["path"], source_profile=river.PROFILE,
        expected_source_sha256=source["sha256"], expected_base_sha256=base["sha256"])
    river.check_legacy_river_pair(plan, *(receipts[key]["path"] for key in ("stock", "fresh", "reference")))
    for key in ("stock", "fresh", "reference"):
        record, _ = river._read_receipt(receipts[key]["path"])
        pin = record["converted"]
        bindings.append(_Binding.read(pin["path"], pin["sha256"]))
    fresh = bindings[-2].path
    fields = numeric._read_fields(fresh)
    numeric._require_clean_template(fresh, maps.signature(fresh.lstat()))
    source_fields, source_occ = _read_source(Path(source["path"]))
    target_occ = _target_occupancy(fresh)
    rows = _classify(source_fields, fields, source_occ, target_occ)
    foci = _leaf_foci(rows, source_fields, fields, source_occ, target_occ)
    result = LegacyFordPlan(Path(manifest["path"]), tuple(bindings), rows, fresh, fields, numeric._protected(fresh), foci)
    _require(all(len(result.focus(phase)) * (2 if phase == "preserve" else 1) <= 13 for phase in result.phases),
             "Ford operation bound exceeds unchanged native tick guard.")
    result.require_unchanged()
    return result


def _check_output(plan, path, phase, *, before=False):
    pin = river._pin(path)
    _require(numeric._read_fields(path) == plan.expected(phase, before=before), "Ford complete seven fields differ.")
    _require(numeric._protected(path) == plan.protected, "Ford changed protected13 state.")
    river._same_pin(path, pin)
    return river._public_pin(pin)


def _completed(plan, completed, phase):
    previous = plan.phases[:plan.phases.index(phase)]
    _require(len(completed) == len(previous), "Ford requires exactly the preceding completed phases.")
    base, links = plan.base, []
    producers = set()
    for group, paths in zip(previous, completed, strict=True):
        checked = check_legacy_ford_pair(plan, group, *paths, completed=completed[:len(links)])
        base = Path(checked["fresh_output"]["path"])
        _require(not producers.intersection(map(tuple, checked["producers"])), "Ford phases reused a native process lifetime.")
        producers.update(map(tuple, checked["producers"]))
        links.append(tuple(river._read_receipt(path)[1] for path in paths))
    return base, links


def _hold_completed(completed):
    """Retain earlier file/receipt identities across the current operation."""
    bindings, producers = [], set()
    for paths in completed:
        _require(len(paths) == 3, "Completed Ford group needs three receipt paths.")
        for number, path in enumerate(paths):
            value, pin = river._read_receipt(path)
            bindings.append(_Binding.read(path, pin["sha256"]))
            if number:
                producers.add(river._producer(value.get("producer")))
                for key in ("converted", "warm_converted"):
                    if value.get(key) is not None:
                        declared = river._public_pin(value[key])
                        bindings.append(_Binding.read(declared["path"], declared["sha256"]))
            else:
                declared = river._public_pin(value.get("staged"))
                bindings.append(_Binding.read(declared["path"], declared["sha256"]))
    return tuple(bindings), producers


def stage_legacy_ford(plan, phase, output, *, completed=(), protected_roots=()):
    """One transactional3003-only write; all semantic checks precede publish."""
    _require(isinstance(plan, LegacyFordPlan), "Typed Ford plan required.")
    plan.require_unchanged()
    held, _ = _hold_completed(completed)
    base, previous = _completed(plan, completed, phase)
    signature = maps.signature(base.lstat())
    expected = plan.expected(phase)
    _require(numeric._read_fields(base) == plan.expected(phase, before=True), "Ford previous phase differs.")
    roots = (*protected_roots, *(pin.path for pin in plan.bindings), *(pin.path for pin in held), base)
    output = checked_output(output, roots)
    _require(output.suffix.casefold() == ".map" and output.parent.is_dir() and not output.exists(), "Choose a fresh Ford .map.")
    parent = output.parent.stat(); draft = output.parent / (".legacy-ford-" + uuid.uuid4().hex + ".map")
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
        return encode_dcl_runs(raw, max_input_bytes=height.TARGET_CELLS * 4,
                              max_output_bytes=height.TARGET_CELLS * 9 // 2 + 16)
    try:
        rewrite.rewrite_map(base, draft, {3003: expected[3]}, compressor=compress, expected_signature=signature,
            protected_roots=roots, max_section_bytes=height.TARGET_CELLS * 4)
        created = maps.plain(draft).lstat()
        _require(stat.S_ISREG(created.st_mode), "Ford draft is not a regular created file.")
        created_identity = (created.st_dev, created.st_ino)
        draft_signature = maps.signature(created)
        verified = _check_output(plan, draft, phase)
        plan.require_unchanged(); numeric._same(base, signature); numeric._same(draft, draft_signature)
        for binding in held:
            binding.check()
        checked_output(output, roots)
        current = maps.plain(output.parent).stat()
        _require((current.st_dev, current.st_ino) == (parent.st_dev, parent.st_ino), "Ford output directory changed.")
        result = {**plan.as_dict(), "schema": "legacy-ford-stage/1", "phase": phase,
                  "previous": previous, "input": river._public_pin(river._pin(base)),
                  "staged": {**verified, "path": str(output)}}
        os.link(draft, output)
    except BaseException:
        discard(); raise
    if not discard():
        result["unremoved_draft_path"] = str(draft)
    return result


def _stage(plan, phase, path, completed):
    base, previous = _completed(plan, completed, phase)
    value, pin = river._read_receipt(path)
    _require(value.get("schema") == "legacy-ford-stage/1" and value.get("phase") == phase
             and all(value.get(key) == item for key, item in plan.as_dict().items())
             and value.get("previous") == json.loads(json.dumps(previous))
             and value.get("input") == river._public_pin(river._pin(base)), "Ford stage lineage differs.")
    staged = value.get("staged"); river._public_pin(staged)
    _require(_check_output(plan, staged["path"], phase) == staged, "Ford stage bytes differ.")
    return value, pin


def _worker(plan, phase, stage, stage_pin, value, *, fresh=False, first=None, first_pin=None):
    import shcde_native_replay as native
    expected_input = river._public_pin(first["converted"]) if fresh else stage["staged"]
    expected_warm = (first["warm_converted"] if fresh else stage["input"]) if phase == "preserve" else None
    _require(value.get("schema") == "legacy-ford-worker/1" and value.get("phase") == phase
             and value.get("close") == ("fresh" if fresh else "first")
             and all(value.get(key) == item for key, item in plan.as_dict().items())
             and value.get("stage_receipt") == stage_pin and value.get("input") == expected_input
             and value.get("parent_first_receipt") == first_pin and value.get("warm_input") == expected_warm
             and value.get("native_sha256") == native.NATIVE_SHA256, "Ford worker lineage differs.")
    expected_foci = list(map(list, plan.focus(phase))) * (2 if phase == "preserve" else 1)
    _require(value.get("focus") == expected_foci and type(value.get("tick_count")) is int
             and value["tick_count"] == len(expected_foci) and value.get("brush_calls") == 0
             and value.get("canaries_all_true") is True and value.get("inputs_unchanged") is True
             and value.get("requires_process_retirement") is True, "Ford worker operation/guard scope differs.")
    river._producer(value.get("producer"))
    river._public_pin(value.get("converted"))
    if phase == "preserve":
        river._public_pin(value.get("warm_converted"))
    else:
        _require(value.get("warm_converted") is None, "Unexpected Ford warm arm.")


def check_legacy_ford_pair(plan, phase, stage_receipt, first_receipt, fresh_receipt, *, completed=()):
    """Verify complete stable fields and retained process/file/receipt lineage.

    The external owner must independently join actual OS process identities,
    cap resources and retire both workers. JSON itself does not grant authority.
    """
    plan.require_unchanged()
    held, previous_producers = _hold_completed(completed)
    stage, stage_pin = _stage(plan, phase, stage_receipt, completed)
    first, first_pin = river._read_receipt(first_receipt)
    fresh, fresh_pin = river._read_receipt(fresh_receipt)
    bindings = [(Path(path), river._pin(path, pin["sha256"])) for path, pin in
                ((stage_receipt, stage_pin), (first_receipt, first_pin), (fresh_receipt, fresh_pin))]
    staged_binding = river._pin(stage["staged"]["path"], stage["staged"]["sha256"])
    bindings.append((Path(staged_binding["path"]), staged_binding))
    _worker(plan, phase, stage, stage_pin, first)
    _worker(plan, phase, stage, stage_pin, fresh, fresh=True, first=first, first_pin=first_pin)
    producers = (river._producer(first["producer"]), river._producer(fresh["producer"]))
    _require(len(set(producers)) == 2 and not previous_producers.intersection(producers),
             "Ford pair needs native process lifetimes distinct from each other and earlier phases.")
    identities = {staged_binding["signature"][:2], *(binding.signature[:2] for binding in held)}
    for value in (first, fresh):
        for key, before in (("converted", False), *(((("warm_converted", True),)) if phase == "preserve" else ())):
            declared = value[key]
            pin = river._pin(declared["path"], declared["sha256"])
            _require(_check_output(plan, declared["path"], phase, before=before) == declared, "Ford output differs from receipt.")
            _require(pin["signature"][:2] not in identities, "Ford close reused a file identity.")
            identities.add(pin["signature"][:2]); bindings.append((Path(pin["path"]), pin))
    for path, pin in bindings:
        river._same_pin(path, pin)
    for binding in held:
        binding.check()
    plan.require_unchanged()
    return {**plan.as_dict(), "legacy_ford_pair_verified": True, "phase": phase,
            "receipts": [stage_pin, first_pin, fresh_pin], "producers": producers,
            "fresh_output": fresh["converted"], "first_output": first["converted"],
            "field_sha256": {str(section): hashlib.sha256(raw).hexdigest() for (section, _), raw in zip(numeric.FIELDS, plan.expected(phase), strict=True)}}


def close_legacy_ford(plan, phase, stage_receipt, working_dir, game_root, *, completed=(), first_receipt=None):
    """Explicit bounded native worker, never called by import or pure preflight."""
    import shcde_native_replay as native
    native._require_windows_x64()
    held, prior_producers = _hold_completed(completed)
    stage, stage_pin = _stage(plan, phase, stage_receipt, completed)
    held = (*held, _Binding.read(stage_receipt, stage_pin["sha256"]),
            _Binding.read(stage["staged"]["path"], stage["staged"]["sha256"]))
    first = first_pin = None
    if first_receipt is not None:
        first, first_pin = river._read_receipt(first_receipt)
        held = (*held, _Binding.read(first_receipt, first_pin["sha256"]))
        _worker(plan, phase, stage, stage_pin, first)
        _require(river._producer(first["producer"]) != river._producer(native._current_worker_identity()), "Fresh needs a new native process.")
        _require(_check_output(plan, first["converted"]["path"], phase) == first["converted"], "First Ford output pin differs.")
        if phase == "preserve":
            _require(_check_output(plan, first["warm_converted"]["path"], phase, before=True) == first["warm_converted"],
                     "First Ford warm output pin differs.")
    selected = first["converted"] if first else stage["staged"]
    warm = (first["warm_converted"] if first else stage["input"]) if phase == "preserve" else None
    pins = [river._pin(pin["path"], pin["sha256"]) for pin in (selected, *((warm,) if warm else ()))]
    native_pin = native._native_pin(maps.plain(Path(game_root)))
    _require(river._producer(native._current_worker_identity()) not in prior_producers, "Ford worker reused an earlier phase process.")
    out = checked_output(working_dir, (game_root, *(pin.path for pin in plan.bindings), *(pin.path for pin in held), *(Path(pin["path"]) for pin in pins)))
    _require(not out.exists() and out.parent.is_dir(), "Use a fresh owned Ford worker directory.")
    plan.require_unchanged(); out.mkdir()
    with native._isolated_working_directory(out):
        editor = native.NativeEditor(Path(game_root), out, active_size=300)
        ticks = native._Ticks(editor, active_size=300); native._native_lifetime.append(ticks)
        warm_output = None
        if warm:
            editor.load(Path(warm["path"])); editor.set_mode(14, 10)
            for number, focus in enumerate(plan.focus(phase)):
                ticks.run("ford-warm-" + str(number), focus=focus)
            warm_output = editor.save("reopened.map")
            _check_output(plan, Path(warm_output["path"]), phase, before=True)
        editor.load(Path(selected["path"])); editor.set_mode(14, 10)
        for number, focus in enumerate(plan.focus(phase)):
            ticks.run("ford-close-" + str(number), focus=focus)
        converted = editor.save("converted.map")
        _check_output(plan, Path(converted["path"]), phase)
        for pin in (*pins, native_pin):
            native._unchanged(pin)
        for binding in held:
            binding.check()
        plan.require_unchanged()
    result = {**plan.as_dict(), "schema": "legacy-ford-worker/1", "phase": phase,
              "close": "fresh" if first else "first", "stage_receipt": stage_pin,
              "input": river._public_pin(selected), "parent_first_receipt": first_pin,
              "warm_input": river._public_pin(warm) if warm else None,
              "warm_converted": river._public_pin(warm_output) if warm_output else None,
              "converted": river._public_pin(converted), "producer": native._current_worker_identity(),
              "native_sha256": native.NATIVE_SHA256, "brush_calls": 0,
              "focus": [row["focus"] for row in ticks.log], "tick_count": len(ticks.log),
              "canaries_all_true": all(row["canaries"] for row in ticks.log),
              "inputs_unchanged": True, "requires_process_retirement": True}
    _worker(plan, phase, stage, stage_pin, result, fresh=first is not None, first=first, first_pin=first_pin)
    encoded = (json.dumps(result, indent=2) + "\n").encode("utf8")
    _require(len(encoded) <= river.MAX_RECEIPT_BYTES, "Ford worker receipt exceeds64KiB.")
    with (out / "ford-result.json").open("xb") as stream:
        stream.write(encoded); stream.flush(); os.fsync(stream.fileno())
    return result


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("preflight", "stage", "close", "verify"))
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--phase", choices=PHASES)
    parser.add_argument("--completed", type=Path, nargs=3, action="append", default=[])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--stage-receipt", type=Path)
    parser.add_argument("--first-receipt", type=Path)
    parser.add_argument("--fresh-receipt", type=Path)
    parser.add_argument("--game-root", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.mode == "preflight":
            _require(not args.completed and all(value is None for value in (args.phase, args.output, args.stage_receipt,
                     args.first_receipt, args.fresh_receipt, args.game_root)), "Preflight rejects unused phase arguments.")
        elif args.mode == "stage":
            _require(all(value is None for value in (args.stage_receipt, args.first_receipt, args.fresh_receipt, args.game_root)),
                     "Stage rejects unused worker arguments.")
        elif args.mode == "close":
            _require(args.fresh_receipt is None, "Close rejects a verifier-only fresh receipt.")
        else:
            _require(args.output is None and args.game_root is None, "Verify is read-only and rejects output/native arguments.")
        plan = prepare_legacy_ford(args.inputs)
        if args.mode == "preflight":
            result = {**plan.as_dict(), "phases": plan.phases, "focus": {phase: plan.focus(phase) for phase in plan.phases}}
        else:
            _require(args.phase is not None, "Select an explicit Ford phase.")
            if args.mode == "stage":
                _require(args.output is not None, "Choose a fresh stage output.")
                result = stage_legacy_ford(plan, args.phase, args.output, completed=args.completed)
            elif args.mode == "close":
                _require(all(value is not None for value in (args.output, args.stage_receipt, args.game_root)), "Close requires output, stage receipt and game root.")
                result = close_legacy_ford(plan, args.phase, args.stage_receipt, args.output, args.game_root,
                    completed=args.completed, first_receipt=args.first_receipt)
            else:
                _require(all(value is not None for value in (args.stage_receipt, args.first_receipt, args.fresh_receipt)), "Verify requires stage/first/fresh receipts.")
                result = check_legacy_ford_pair(plan, args.phase, args.stage_receipt, args.first_receipt, args.fresh_receipt, completed=args.completed)
    except (ValueError, OSError) as error:
        print(json.dumps({"error": str(error), "full_conversion_verified": False})); return 1
    print(json.dumps(result, indent=2)); return 0


if __name__ == "__main__":
    raise SystemExit(main())
