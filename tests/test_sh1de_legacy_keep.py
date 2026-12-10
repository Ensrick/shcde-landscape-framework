"""Pure keep readback/lineage regressions, without a native engine.

Map decoders, the separately tested semantic footprint/platform checks and OS
calls are explicit leaves. Receipts use real temporary files, SHA pins and file
identities. The controlled worker case executes the production close function
and existing _apply_operations; it does not attest native outcomes or ownership.
"""
from contextlib import contextmanager, nullcontext, redirect_stdout
from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_legacy_keep as subject
import shcde_native_replay as native


# Independent compact expansion of the two retained native control stencils.
# The omitted origin and row7 edge notch are necessary to the observed shape.
DIRT_SPANS = (
    (-6, 0, 6), (-5, -1, 7), (-4, -2, 8), (-3, -3, 9),
    (-2, -4, 10), (-1, -5, 11), (0, -6, -1), (0, 1, 12),
    (1, -6, 12), (2, -6, 12), (3, -6, 12), (4, -6, 12),
    (5, -6, 12), (6, -6, 12), (7, -5, 11), (8, -6, 12),
    (9, -6, 12), (10, -6, 12), (11, -6, 12), (12, -6, 12),
    (13, -6, 12), (14, -6, 12), (15, -5, 11), (16, -4, 10),
    (17, -3, 9), (18, -2, 8), (19, -1, 7), (20, 0, 6),
)


class LegacyKeepTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for owner, name in ((native.ctypes, "WinDLL"), (subprocess, "Popen")):
            guard = patch.object(owner, name, create=True,
                                 side_effect=AssertionError("Native/child execution forbidden in pure keep tests"))
            guard.start(); cls.addClassCleanup(guard.stop)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup); self.root = Path(temporary.name).resolve()
        self.mapping, self.auxiliary = {}, {}

    def pin(self, path):
        return {"path": str(path), "bytes": path.stat().st_size,
                "sha256": sha256(path.read_bytes()).hexdigest()}

    def write(self, path, value):
        path.write_text(json.dumps(value) + "\n", encoding="utf8")

    def file(self, name, payload=None):
        path = self.root / name; path.write_bytes(payload if payload is not None else name.encode("ascii"))
        return path

    @staticmethod
    def role_frame(role=None):
        role = struct.pack("<II", 3, 1) + bytes(18) if role is None else role
        return bytes(4) + struct.pack("<I", 0) * 4 + struct.pack("<I", len(role)) + role

    @staticmethod
    def dirt(anchor):
        return frozenset(subject.height.crusader_cell_ordinal(anchor[0] + x, anchor[1] + y)
                         for y, lo, hi in DIRT_SPANS for x in range(lo, hi + 1))

    def plan(self):
        inputs, source, base = self.file("inputs.json", b"{}"), self.file("source.map"), self.file("prekeep.map", self.role_frame())
        placement = {"plan_available": True, "native_replay_required": True, "active_size": 300,
                     "source_keep_anchor": [200, 200], "recognized_woodcutters": [], "recognized_stonewalls": [],
                     "native_operations": [{"mapper": 60, "player": 1, "native_x": 403, "native_y": 403,
                         "brush_size": 1, "in_game_not_editor": False, "constructing_only": False,
                         "mouse_states": [1, 2, 2, 3], "guarded_editor_tick_after_each": True}],
                     "expected_target_buildings": [{"type": kind, "owner": 1, "x": 400 + x, "y": 400 + y}
                         for kind, x, y in subject.keep._BUNDLE], "keep_platform_observations": []}
        fields = tuple(bytes(subject.height.TARGET_CELLS * width) for _, width in subject.FIELDS)
        aux = tuple(bytes(extent) for _, _, extent in subject.AUX)
        effect = self.dirt((400, 400)) | {subject.height.crusader_cell_ordinal(400, 400),
                                         subject.height.crusader_cell_ordinal(412, 407)}
        plan = subject.LegacyKeepPlan(tuple(subject.ford._Binding.read(p) for p in (inputs, source, base)), base, source,
            json.dumps(placement, sort_keys=True, separators=(",", ":")), fields, aux,
            ((1050, "unchanged"), (3015, "unchanged")), struct.pack("<II", 3, 1) + bytes(18), frozenset(effect))
        self.mapping[base], self.auxiliary[base] = fields, aux
        return plan

    def output_fields(self, plan, *, fresh=False):
        fields = list(plan.fields); visual = bytearray(fields[0])
        for at in self.dirt((400, 400)): visual[at] = 2
        fields[0] = bytes(visual)
        logic = bytearray(fields[3]); struct.pack_into("<I", logic, 4 * min(plan.effect), 0x400)
        if fresh: struct.pack_into("<I", logic, 4 * max(plan.effect), 0x8000)
        fields[3] = bytes(logic)
        return tuple(fields)

    @contextmanager
    def readers(self, plan, *, role=None, protected=None):
        with patch.object(subject, "_fields", side_effect=lambda path: self.mapping[Path(path)]), \
                patch.object(subject, "_aux", side_effect=lambda path: self.auxiliary[Path(path)]), \
                patch.object(subject, "_role", return_value=plan.role if role is None else role), \
                patch.object(subject, "_protected", return_value=plan.protected if protected is None else protected), \
                patch.object(subject.numeric, "_require_clean_template"), \
                patch.object(subject.keep, "check_keep_footprint300", create=True) as footprint, \
                patch.object(subject.keep, "check_keep_platform300") as platform, \
                patch.object(subject.rewrite, "read_section", return_value=(b"decoded leaf", {"crc_verified": True})), \
                patch.object(native, "active_buildings", return_value=native.validate_plan(plan.placement, active_size=300)):
            yield footprint, platform

    def chain(self, plan):
        paths, values = {}, {}
        warm, fresh = self.output_fields(plan), self.output_fields(plan, fresh=True)
        changed_aux = list(plan.auxiliary); changed_aux[0] = b"\x01" + changed_aux[0][1:]; warm_aux = tuple(changed_aux)
        changed_aux = list(warm_aux); changed_aux[1] = b"\x02" + changed_aux[1][1:]; fresh_aux = tuple(changed_aux)
        for index, phase in enumerate(subject.PHASES):
            output = self.file(phase + ".map")
            is_fresh = phase.endswith("fresh")
            parent_phase = "reference-place" if phase == "reference-fresh" else "place" if phase == "fresh" else None
            self.mapping[output] = plan.fields if phase == "control" else fresh if is_fresh else warm
            self.auxiliary[output] = plan.auxiliary if phase == "control" else fresh_aux if is_fresh else warm_aux
            actions = [{"mapper": 60, "state": state, "result": -1} for state in (1, 2, 2, 3)] if phase.endswith("place") else []
            ticks = 1 if is_fresh else 5
            value = {**plan.as_dict(), "schema": "legacy-keep-worker/1", "phase": phase,
                     "input": values[parent_phase]["converted"] if parent_phase else self.pin(plan.base),
                     "parent_receipt": self.pin(paths[parent_phase]) if parent_phase else None,
                     "native_sha256": native.NATIVE_SHA256, "converted": self.pin(output),
                     "producer": {"pid": 900 + index, "creationFileTime": 10000 + index},
                     "tick_count": ticks, "focus": [list(plan.focus)] * ticks, "action_count": len(actions), "actions": actions,
                     "canaries_all_true": True, "inputs_unchanged": True, "requires_process_retirement": True}
            path = self.root / (phase + ".json"); self.write(path, value); paths[phase], values[phase] = path, value
        return paths, values

    def update(self, paths, values, phase, **changes):
        values[phase].update(changes); self.write(paths[phase], values[phase])
        child = "fresh" if phase == "place" else "reference-fresh" if phase == "reference-place" else None
        if child:
            values[child]["parent_receipt"] = self.pin(paths[phase]); self.write(paths[child], values[child])

    @contextmanager
    def decoded_completion(self, plan, *, on_read=None):
        def read(plan, path, phase):
            path = Path(path)
            if on_read: on_read(path)
            return self.mapping[path], self.auxiliary[path], self.pin(path)
        with patch.object(subject, "check_legacy_keep_output", side_effect=read): yield

    def test_stencil_matches_independent_signed_spans_and_preserves_holes(self):
        for anchor in ((415, 376), (464, 418)):
            self.assertEqual(subject._stencil(anchor), self.dirt(anchor))
        at = subject.height.crusader_cell_ordinal
        stencil = subject._stencil((400, 400)); self.assertEqual(len(stencil), 426)
        for x, y in ((400, 400), (394, 407), (412, 407)):
            self.assertNotIn(at(x, y), stencil)

    def test_role_reader_accepts_exact26_byte_stock_block_and_refuses_other_roles(self):
        path = self.file("role.map", self.role_frame())
        self.assertEqual(subject._role(path), struct.pack("<II", 3, 1) + bytes(18))
        for role in (bytes(24), struct.pack("<II", 3, 2) + bytes(18), struct.pack("<II", 3, 1) + bytes(17) + b"\x01"):
            path.write_bytes(self.role_frame(role))
            with self.subTest(role=role), self.assertRaises(ValueError): subject._role(path)

    def test_plan_and_placement_are_immutable_and_bind_same_byte_replacement(self):
        plan = self.plan()
        with self.assertRaises(FrozenInstanceError): plan.source = self.root
        placement = plan.placement; placement["native_operations"][0]["mapper"] = 15
        self.assertEqual(plan.placement["native_operations"][0]["mapper"], 60)
        replacement = self.file("replacement.map", plan.source.read_bytes()); replacement.replace(plan.source)
        with self.assertRaises(ValueError): plan.require_unchanged()

    def test_output_observes_whole_stencil_held_planes_and_semantic_checks(self):
        plan = self.plan(); path = self.file("output.map")
        self.mapping[path], self.auxiliary[path] = self.output_fields(plan), plan.auxiliary
        with self.readers(plan) as (footprint, platform):
            self.assertEqual(subject.check_legacy_keep_output(plan, path, "place")[2], self.pin(path))
            footprint.assert_called_once_with(path, plan.placement)
        good = self.mapping[path]
        for index in (0, 1, 2, 4, 8):
            bad = list(good); raw = bytearray(bad[index]); raw[0] ^= 1; bad[index] = bytes(raw); self.mapping[path] = tuple(bad)
            with self.subTest(field=index), self.readers(plan), self.assertRaises(ValueError): subject.check_legacy_keep_output(plan, path, "place")
        self.mapping[path] = good
        for which in ("role", "protected"):
            with self.subTest(which=which), self.readers(plan, **{which: b"wrong" if which == "role" else ((1050, "changed"),)}), self.assertRaises(ValueError):
                subject.check_legacy_keep_output(plan, path, "place")

    def test_derived_changes_outside_exact428_and_verified_water_changes_refuse(self):
        plan = self.plan(); path = self.file("derived.map")
        self.auxiliary[path] = plan.auxiliary; good = self.output_fields(plan)
        self.assertEqual(len(plan.effect), 428)
        for index in (3, 5, 6):
            bad = list(good); raw = bytearray(bad[index]); raw[0] ^= 1; bad[index] = bytes(raw); self.mapping[path] = tuple(bad)
            with self.subTest(field=index), self.readers(plan), self.assertRaises(ValueError): subject.check_legacy_keep_output(plan, path, "place")
        raw = bytearray(plan.fields[3]); struct.pack_into("<I", raw, 4 * min(plan.effect), subject.river.RIVER)
        water_plan = replace(plan, fields=(*plan.fields[:3], bytes(raw), *plan.fields[4:])); self.mapping[path] = good
        with self.readers(water_plan), self.assertRaises(ValueError): subject.check_legacy_keep_output(water_plan, path, "place")

    def test_control_requires_all_nine_planes_and_both_auxiliary_arrays_exact(self):
        plan = self.plan(); path = self.file("control.map")
        self.mapping[path], self.auxiliary[path] = plan.fields, plan.auxiliary
        with self.readers(plan): subject.check_legacy_keep_output(plan, path, "control")
        for index in range(9):
            fields = list(plan.fields); fields[index] = bytes([1]) + fields[index][1:]; self.mapping[path] = tuple(fields)
            with self.subTest(field=index), self.readers(plan), self.assertRaises(ValueError): subject.check_legacy_keep_output(plan, path, "control")
        self.mapping[path] = plan.fields
        for index in range(2):
            auxiliary = list(plan.auxiliary); auxiliary[index] = bytes([1]) + auxiliary[index][1:]; self.auxiliary[path] = tuple(auxiliary)
            with self.subTest(auxiliary=index), self.readers(plan), self.assertRaises(ValueError): subject.check_legacy_keep_output(plan, path, "control")

    def test_five_phase_completion_preserves_legitimate_warm_fresh_differences(self):
        plan = self.plan(); paths, values = self.chain(plan)
        with self.decoded_completion(plan): result = subject.check_legacy_keep_completion(plan, paths)
        self.assertTrue(result["legacy_keep_verified"]); self.assertTrue(result["independent_reference_verified"])
        self.assertFalse(result["warm_fresh_fields_equal"]); self.assertFalse(result["warm_fresh_auxiliary_equal"])
        self.assertFalse(result["source_units_replayed"]); self.assertFalse(result["full_conversion_verified"])
        self.assertEqual(result["fresh_output"], values["fresh"]["converted"])

    def test_each_independent_phase_must_match_full_fields_and_auxiliary_state(self):
        plan = self.plan()
        for phase, kind in (("reference-place", "fields"), ("reference-fresh", "auxiliary")):
            paths, values = self.chain(plan); path = Path(values[phase]["converted"]["path"])
            table = self.mapping if kind == "fields" else self.auxiliary
            old = list(table[path]); old[-1] = b"\x01" + old[-1][1:]; table[path] = tuple(old)
            with self.subTest(phase=phase), self.decoded_completion(plan), self.assertRaises(ValueError): subject.check_legacy_keep_completion(plan, paths)

    def test_receipts_require_exact_parent_phase_focus_counts_and_stroke_states(self):
        plan = self.plan()
        for change in (dict(tick_count=6), dict(focus=[[0, 0]] * 5), dict(canaries_all_true=False),
                       dict(action_count=0), dict(actions=[{"mapper": 15, "state": 3, "result": -1}] * 4)):
            paths, values = self.chain(plan); self.update(paths, values, "place", **change)
            with self.subTest(change=change), self.decoded_completion(plan), self.assertRaises(ValueError): subject.check_legacy_keep_completion(plan, paths)
        paths, values = self.chain(plan); self.update(paths, values, "reference-fresh", parent_receipt=self.pin(paths["place"]), input=values["place"]["converted"])
        with self.decoded_completion(plan), self.assertRaises(ValueError): subject.check_legacy_keep_completion(plan, paths)
        with self.decoded_completion(plan), self.assertRaises(ValueError): subject.check_legacy_keep_completion(plan, {k: v for k, v in paths.items() if k != "control"})

    def test_reused_producer_or_output_identity_refuses(self):
        plan = self.plan(); paths, values = self.chain(plan)
        self.update(paths, values, "reference-place", producer=values["place"]["producer"])
        with self.decoded_completion(plan), self.assertRaises(ValueError): subject.check_legacy_keep_completion(plan, paths)
        paths, values = self.chain(plan)
        inherited = subject.river._producer(values["place"]["producer"])
        prior_plan = replace(plan, inherited_producers=(inherited,))
        with self.decoded_completion(prior_plan), self.assertRaises(ValueError):
            subject.check_legacy_keep_completion(prior_plan, paths)
        with patch.object(native, "_require_windows_x64"), \
                patch.object(native, "_current_worker_identity", return_value=values["place"]["producer"]), \
                patch.object(native, "_native_pin") as native_pin, patch.object(native, "NativeEditor") as editor:
            with self.assertRaises(ValueError):
                subject.close_legacy_keep(prior_plan, "control", self.root / "unused-worker", self.root / "unused-game")
            native_pin.assert_not_called(); editor.assert_not_called()
        self.assertFalse((self.root / "unused-worker").exists())
        paths, values = self.chain(plan)
        a, b = (Path(values[p]["converted"]["path"]) for p in ("place", "reference-place"))
        b.unlink(); os.link(a, b); self.update(paths, values, "reference-place", converted=self.pin(b))
        with self.decoded_completion(plan), self.assertRaises(ValueError): subject.check_legacy_keep_completion(plan, paths)

    def test_late_receipt_or_output_or_input_drift_refuses(self):
        plan = self.plan()
        for which in ("receipt", "output", "input"):
            paths, values = self.chain(plan); touched = []
            target = paths["place"] if which == "receipt" else Path(values["place"]["converted"]["path"]) if which == "output" else plan.source
            def change(path):
                if path == Path(values["reference-fresh"]["converted"]["path"]) and not touched:
                    target.write_bytes(target.read_bytes() + b" "); touched.append(True)
            with self.subTest(which=which), self.decoded_completion(plan, on_read=change), self.assertRaises(ValueError): subject.check_legacy_keep_completion(plan, paths)
            self.assertTrue(touched)
            if which == "input": break

    def test_real_close_and_existing_operation_body_use_five_independent_phase_shapes(self):
        plan = self.plan(); game = self.root / "game"; game.mkdir(); native_file = self.file("native.dll")
        native_pin = native._pin(native_file); calls, result_paths = [], {}
        test = self
        class Editor:
            def __init__(self, game_root, output, *, active_size):
                test.assertEqual(active_size, 300); self.output = output
            def load(self, path): calls.append(("load", Path(path)))
            def set_mode(self, a, b): test.assertEqual((a, b), (14, 10))
            def set_player(self, player): test.assertEqual(player, 1)
            def start_action(self, mapper): test.assertEqual(mapper, 60); return mapper
            def action(self, *args): calls.append(("action", args)); return -1
            def save(self, name):
                path = self.output / name; path.write_bytes(self.output.name.encode()); return test.pin(path)
        class Ticks:
            def __init__(self, editor, *, active_size):
                test.assertEqual(active_size, 300); self.log = []
            def run(self, label, *, focus):
                self.log.append({"focus": list(focus), "canaries": True}); test.assertLessEqual(len(self.log), 13)
        def decoded(plan, path, phase): return plan.fields, plan.auxiliary, self.pin(Path(path))
        with patch.object(native, "_require_windows_x64"), patch.object(native, "_native_pin", return_value=native_pin), \
                patch.object(native, "NativeEditor", Editor), patch.object(native, "_Ticks", Ticks), \
                patch.object(native, "_isolated_working_directory", side_effect=lambda p: nullcontext()), \
                patch.object(native, "_native_lifetime", []), patch.object(subject, "check_legacy_keep_output", side_effect=decoded):
            counts = []
            for index, phase in enumerate(subject.PHASES):
                parent = result_paths.get("reference-place" if phase == "reference-fresh" else "place") if phase.endswith("fresh") else None
                with patch.object(native, "_current_worker_identity", return_value={"pid": 500 + index, "creationFileTime": 9000 + index}):
                    result = subject.close_legacy_keep(plan, phase, self.root / ("worker-" + phase), game, parent_receipt=parent)
                counts.append(result["tick_count"]); result_paths[phase] = self.root / ("worker-" + phase) / "keep-result.json"
                self.assertEqual(result["action_count"], 4 if phase.endswith("place") else 0)
            self.assertEqual(counts, [5, 5, 1, 5, 1]); self.assertEqual(sum(counts), 17)
            self.assertEqual([args[-1] for kind, args in calls if kind == "action"], [1, 2, 2, 3] * 2)
            self.assertEqual([args[0] for kind, args in calls if kind == "action"], [60] * 8)

    def test_readonly_cli_rejects_native_arguments_before_factory(self):
        for args in (["preflight", "--inputs", "i.json", "--output", "out"],
                     ["verify", "--inputs", "i.json", "--game-root", "game"],
                     ["preflight", "--inputs", "i.json", "--receipt", "control", "x.json"]):
            with patch.object(subject, "prepare_legacy_keep") as prepare, redirect_stdout(io.StringIO()):
                self.assertEqual(subject.main(args), 1); prepare.assert_not_called()

    def test_factory_joins_completed_ford_before_source_reads_and_derives_exact_effect(self):
        plan = self.plan(); ford_inputs = self.file("ford-inputs.json", b"{}")
        groups = []
        for phase in subject.ford.PHASES:
            group = {"phase": phase}
            for key in ("stage", "first", "fresh"):
                group[key] = self.pin(self.file("ford-" + phase + "-" + key + ".json", b"{}"))
            groups.append(group)
        inputs = self.root / "keep-inputs.json"
        self.write(inputs, {"schema": "legacy-keep-inputs/1", "ford_inputs": self.pin(ford_inputs), "ford_groups": groups})
        placement = plan.placement; placement["source_sha256"] = self.pin(plan.source)["sha256"]
        footprint = {(x, y) for y in range(7) for x in range(7)} | {(x, y) for y in range(8, 15) for x in range(7)}
        footprint |= {(x, 7) for x in (2, 3, 4)}
        footprint |= {(x + dx, y + dy) for x, y in ((7, 2), (10, 2), (7, 5), (10, 5)) for dx in (0, 1) for dy in (0, 1)}
        placement["keep_footprint_observations"] = [{"source_x": 200 + x, "source_y": 200 + y} for x, y in sorted(footprint)]
        placement["keep_platform_observations"] = [{"source_x": 200 + x, "source_y": 200 + y} for y in range(2, 7) for x in range(7, 12)]
        prior = SimpleNamespace(phases=subject.ford.PHASES, source=plan.source,
                                bindings=(subject.ford._Binding.read(ford_inputs), subject.ford._Binding.read(plan.source)))
        source_fields = {section: bytes(subject.height.SOURCE_CELLS * (4 if section == 1003 else 1)) for section in (1003, 1005, 1037, 1045)}
        reader = SimpleNamespace(read=lambda section: SimpleNamespace(data=source_fields[section], crc_verified=True))
        with patch.object(subject.ford, "_hold_completed", return_value=((subject.ford._Binding.read(plan.base),), set())), \
                patch.object(subject.ford, "prepare_legacy_ford", return_value=prior) as prepare, \
                patch.object(subject.ford, "check_legacy_ford_pair", return_value={"fresh_output": self.pin(plan.base)}) as complete, \
                patch.object(subject.keep, "plan_legacy_keep300", return_value=placement, create=True), \
                patch.object(subject, "_fields", return_value=plan.fields) as fields, \
                patch.object(subject, "_aux", return_value=plan.auxiliary), \
                patch.object(subject, "_protected", return_value=plan.protected), \
                patch.object(subject.numeric, "_require_clean_template"), patch.object(subject, "SectionReader") as section_reader:
            section_reader.return_value.__enter__.return_value = reader
            actual = subject.prepare_legacy_keep(inputs)
            self.assertEqual(actual.base, plan.base); self.assertEqual(actual.effect, plan.effect)
            self.assertEqual(len(actual.effect), 428); self.assertEqual(complete.call_count, 3)
            self.assertEqual([call.args[1] for call in complete.call_args_list], list(subject.ford.PHASES))
            bad = list(plan.fields); logic = bytearray(bad[3]); struct.pack_into("<I", logic, 0, 0x20000000); bad[3] = bytes(logic)
            fields.return_value = tuple(bad)
            with self.assertRaises(ValueError): subject.prepare_legacy_keep(inputs)
            fields.return_value = plan.fields; fields.reset_mock(); prepare.reset_mock()
            value = json.loads(inputs.read_bytes()); value["ford_inputs"]["sha256"] = "0" * 64; self.write(inputs, value)
            with self.assertRaises(ValueError): subject.prepare_legacy_keep(inputs)
            fields.assert_not_called(); prepare.assert_not_called()

    def test_native_save_string_paths_reach_real_clean_and_invasion_readers_as_paths(self):
        """NativeEditor.save returns str; retain the actual Path.open boundary.

        Only unrelated large section payloads and the separately tested semantic
        footprint checks are controlled leaves. The real clean-template function,
        real invasion HeaderReader/open, empty-event check and building parser run.
        """
        import sh1de_archer_plan as archers
        import sh1de_gold_objectives as objectives
        plan = self.plan(); path = self.file("saved-role.map", self.role_frame())
        warm = self.output_fields(plan); current = ["control"]; observed = []
        def fields(value):
            observed.append(value)
            return plan.fields if current[0] == "control" else warm
        def section(value, identity, **kwargs):
            observed.append(value)
            extents = {3012: 641600, 3026: 641600, 1038: 128000}
            if identity == 4013:
                records = bytearray(4000 * 812)
                if current[0] != "control":
                    for index, row in enumerate(plan.placement["expected_target_buildings"], 1):
                        at = index * 812
                        struct.pack_into("<HH", records, at + 0xD0, 2, row["type"])
                        struct.pack_into("<H", records, at + 0xD6, row["owner"])
                        struct.pack_into("<HH", records, at + 0xEE, row["x"], row["y"])
                return bytes(records), {"crc_verified": True}
            if identity == 1062: return struct.pack("<I", 0), {"raw_size_validated": True}
            if identity == 1063:
                return bytes(objectives.EVENT_CAPACITY * objectives.TARGET_STRIDE), {"crc_verified": True}
            return bytes(extents[identity]), {"crc_verified": True}
        with patch.object(subject, "_fields", side_effect=fields), \
                patch.object(subject, "_aux", return_value=plan.auxiliary), \
                patch.object(subject, "_protected", return_value=plan.protected), \
                patch.object(subject.rewrite, "read_section", side_effect=section), \
                patch.object(archers, "require_empty_target_units"), \
                patch.object(subject.keep, "check_keep_footprint300", create=True), \
                patch.object(objectives, "_require_invasion", wraps=objectives._require_invasion) as invasion:
            # Establish the old supported Path route before exercising the
            # native string route that previously failed inside Path.open.
            self.assertEqual(subject.check_legacy_keep_output(plan, path, "control")[2], self.pin(path))
            for phase in subject.PHASES:
                current[0] = phase
                self.assertEqual(subject.check_legacy_keep_output(plan, str(path), phase)[2], self.pin(path))
            self.assertEqual(invasion.call_count, 2)
            self.assertTrue(all(isinstance(call.args[0], Path) for call in invasion.call_args_list))
        self.assertTrue(observed); self.assertTrue(all(isinstance(value, Path) for value in observed))


if __name__ == "__main__": unittest.main()
