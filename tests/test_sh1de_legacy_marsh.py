"""Pure Marsh worker/receipt tests; no native engine or owner is attested.

Decoded-map state and OS/editor calls are explicit leaves. File hashes,
identities, receipt checking, writer framing and inherited tick guards remain
real. First-stock transient auxiliary bytes deliberately differ outside the
selected mask; only settled outputs may become a consumer handoff.
"""
from contextlib import contextmanager, nullcontext, redirect_stdout
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_legacy_marsh as subject
import test_sh1de_river_plan as frames


class LegacyMarshWorkerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        for owner, name in ((subject.native.ctypes, "WinDLL"), (subprocess, "Popen")):
            guard = patch.object(owner, name, create=True,
                                 side_effect=AssertionError("No native/child execution in pure Marsh tests"))
            guard.start(); cls.addClassCleanup(guard.stop)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve(); self.fields, self.aux = {}, {}
        self.clock = {}

    def file(self, name, raw=None):
        path = self.root / name; path.write_bytes(raw if raw is not None else name.encode()); return path

    def pin(self, path):
        return {"path": str(path), "bytes": path.stat().st_size, "sha256": sha256(path.read_bytes()).hexdigest()}

    def write(self, path, value): path.write_text(json.dumps(value) + "\n", encoding="utf8")

    @staticmethod
    def role_frame():
        role = struct.pack("<II", 3, 1) + bytes(18)
        return bytes(4) + struct.pack("<I", 0) * 4 + struct.pack("<I", len(role)) + role

    def plan(self):
        inputs = self.file("inputs.json", b"{}"); source = self.file("source.map")
        base = self.file("base.map", self.role_frame()); kept = self.file("kept.map")
        pairs = dict(subject.numeric._pairs())
        cells = tuple((subject.keep.keep._ordinal(x, 200), pairs[subject.keep.keep._ordinal(x, 200)], subject.planning.MARSH)
                      for x in (200, 201, 202))
        fields = [bytes(subject.numeric.height.TARGET_CELLS * width) for _, width in subject.keep.FIELDS]
        logic = bytearray(fields[3])
        for _, at, _ in cells: struct.pack_into("<I", logic, 4 * at, subject.planning.DRY[3])
        fields[3] = bytes(logic)
        plan = subject.planning.LegacyMarshPlan(tuple(subject.ford._Binding.read(p) for p in (inputs, source, base, kept)),
            base, source, kept, tuple(fields), tuple(bytes(n) for _, _, n in subject.keep.AUX),
            tuple((i, "retained") for i in sorted(set(subject.keep.PROTECTED) | {3012, 4013})), struct.pack("<II", 3, 1) + bytes(18), cells, (), frozenset(),
            (frozenset({10}), frozenset({1000000})), tuple((100 + i, 2000 + i) for i in range(11)),
            (("source_marsh_centers", 3), ("prekeep_candidates", 3), ("postkeep_candidates", 3),
             ("geometry_holds", 0), ("marker_holds", 0)))
        self.fields[base], self.aux[base] = plan.base_fields, plan.base_aux
        return plan

    @staticmethod
    def change(raw, at, value, width=1):
        out = bytearray(raw); struct.pack_into({1: "<B", 2: "<H", 4: "<I"}[width], out, at * width, value); return bytes(out)

    def chain(self, plan):
        stage_map = self.file("staged.map"); self.fields[stage_map], self.aux[stage_map] = plan.expected_fields(), plan.base_aux
        stage = {**plan.as_dict(), "schema": "legacy-marsh-stage/1", "input": self.pin(plan.base),
                 "staged": self.pin(stage_map), "only_replaced_section": 3003}
        stage_path = self.root / "stage.json"; self.write(stage_path, stage)
        settled = (self.change(plan.base_aux[0], plan.cells[0][1], 1, 2), self.change(plan.base_aux[1], 900000, 7))
        transient = (self.change(settled[0], 7, 99, 2), self.change(settled[1], 900001, 8))
        paths, values = {}, {}
        for phase in subject.PHASES:
            for arm in subject.ARMS:
                key = phase + "-" + arm; output = self.file(key + ".map")
                self.fields[output] = plan.base_fields if arm == "noop" else plan.expected_fields()
                self.aux[output] = plan.base_aux if arm == "noop" else transient if key == "first-stock" else settled
                parent = "first-" + arm if phase == "fresh" else None; stock = key == "first-stock"
                value = {**plan.as_dict(), "schema": "legacy-marsh-worker/1", "phase": phase, "arm": arm,
                    "stage_receipt": self.pin(stage_path), "input": values[parent]["converted"] if parent else stage["staged"] if arm == "typed" else stage["input"],
                    "parent_receipt": self.pin(paths[parent]) if parent else None,
                    "native_sha256": subject.native.NATIVE_SHA256, "converted": self.pin(output),
                    "producer": {"pid": 500 + len(paths), "creationFileTime": 9000 + len(paths)},
                    "tick_count": plan.tick_limit, "action_count": len(plan.cells) * 4 if stock else 0,
                    "select_count": len(plan.cells) if stock else 0, "inner_seconds_limit": 60,
                    "negative_action_returns": len(plan.cells) * 4 if stock else 0,
                    "action_sha256": sha256(key.encode() if stock else b"").hexdigest(), "tick_sha256": sha256(key.encode()).hexdigest(),
                    "focus_order_sha256": subject._focus_hash(plan), "mask_sha256": subject._mask_hash(plan),
                    "canaries_all_true": True, "inputs_unchanged": True, "clock_or_count_reset": False,
                    "requires_process_retirement": True}
                path = self.root / (key + ".json"); self.write(path, value); values[key], paths[key] = value, path
        return stage_path, stage, paths, values

    def update(self, paths, values, key, **changes):
        values[key].update(changes); self.write(paths[key], values[key])
        child = key.replace("first-", "fresh-") if key.startswith("first-") else None
        if child:
            values[child]["parent_receipt"] = self.pin(paths[key]); self.write(paths[child], values[child])

    @contextmanager
    def decoded(self, plan, *, on_read=None):
        def read(plan, path, arm, *, phase="first"):
            path = Path(path)
            if on_read: on_read(path)
            return self.fields[path], self.aux[path], self.pin(path)
        with patch.object(subject, "check_legacy_marsh_output", side_effect=read), \
                patch.object(subject, "_protected", side_effect=lambda path: self.clock.get(Path(path), plan.protected)): yield

    def test_ticks_validate_typed_scope_before_buffers_and_preserve_default_limits(self):
        with patch.object(subject.native, "_GuardedBuffer") as allocated:
            with self.assertRaises(ValueError): subject._MarshTicks(object(), object())
            allocated.assert_not_called()
        class Editor:
            def bind(self, *args): return lambda *values: 0
        # Constructor-only leaves avoid a second native-sized allocation.
        with patch.object(subject.native, "_GuardedBuffer"):
            ordinary = subject.native._Ticks(Editor(), active_size=300)
            marsh = subject._MarshTicks(Editor(), self.plan())
            self.assertEqual((ordinary.tick_limit, ordinary.time_limit), (13, 25))
            self.assertEqual((marsh.tick_limit, marsh.time_limit), (14, 60))

    def test_actual_inherited_run_enforces_count_time_and_canaries(self):
        plan = self.plan(); called = []
        class Editor:
            def bind(self, *args):
                def call(*values): called.append(True); return 0
                return call
        ticks = subject._MarshTicks(Editor(), plan)
        self.assertIs(subject._MarshTicks.run, subject.native._Ticks.run)
        with patch.object(subject.native.time, "monotonic", return_value=ticks.started + 60.01):
            with self.assertRaises(ValueError): ticks.run("expired", focus=(400, 400))
        self.assertEqual(called, [])
        for point in subject._cadence(plan): ticks.run("bounded", focus=point)
        self.assertEqual(len(called), 14)
        with self.assertRaises(ValueError): ticks.run("overflow", focus=(400, 400))
        self.assertEqual(len(called), 14)
        self.assertTrue(all(row["canaries"] for row in ticks.log))

    def test_string_read_entry_uses_real_clean_invasion_and_all_nine_fields(self):
        import sh1de_archer_plan as archers
        import sh1de_gold_objectives as objectives
        plan = self.plan(); path = self.file("readback.map", self.role_frame()); arm = ["noop"]; observed = []
        def fields(value):
            observed.append(value); return plan.base_fields if arm[0] == "noop" else plan.expected_fields()
        def section(value, identity, **kwargs):
            if identity == 4013: return bytes(4000 * 812), {"crc_verified": True}
            if identity == 1062: return bytes(4), {"raw_size_validated": True}
            if identity == 1063: return bytes(objectives.EVENT_CAPACITY * objectives.TARGET_STRIDE), {"crc_verified": True}
            return bytes({3012: 641600, 3026: 641600, 1038: 128000}[identity]), {"crc_verified": True}
        with patch.object(subject.keep, "_fields", side_effect=fields), patch.object(subject.keep, "_aux", return_value=plan.base_aux), \
                patch.object(subject, "_protected", return_value=plan.protected), \
                patch.object(subject.rewrite, "read_section", side_effect=section), patch.object(archers, "require_empty_target_units"), \
                patch.object(objectives, "_require_invasion", wraps=objectives._require_invasion) as invasion:
            for name in subject.ARMS:
                arm[0] = name; self.assertEqual(subject.check_legacy_marsh_output(plan, str(path), name)[2], self.pin(path))
            self.assertEqual(invasion.call_count, 3)
            self.assertTrue(all(isinstance(call.args[0], Path) for call in invasion.call_args_list))
            for index in range(9):
                bad = list(plan.expected_fields()); bad[index] = b"\x01" + bad[index][1:]
                with self.subTest(field=index), patch.object(subject.keep, "_fields", return_value=tuple(bad)), self.assertRaises(ValueError):
                    subject.check_legacy_marsh_output(plan, str(path), "typed")
        self.assertTrue(all(isinstance(value, Path) for value in observed))

    def test_clock_counter_may_advance_only_in_fresh_and_equally_in_all_arms(self):
        plan = self.plan(); stage, _, paths, values = self.chain(plan)
        moved = tuple((1053, "advanced") if row[0] == 1053 else row for row in plan.protected)
        fresh = [Path(values["fresh-" + arm]["converted"]["path"]) for arm in subject.ARMS]
        self.clock = {path: moved for path in fresh}
        with self.decoded(plan): result = subject.check_legacy_marsh_completion(plan, stage, paths)
        self.assertTrue(result["fresh_clock_counter_changed"])
        self.assertEqual(result["settled_typed"], values["first-typed"]["converted"])
        self.clock = {fresh[0]: moved}
        with self.decoded(plan), self.assertRaisesRegex(ValueError, "clock counter"):
            subject.check_legacy_marsh_completion(plan, stage, paths)
        path = self.file("clock.map", self.role_frame())
        self.fields[path], self.aux[path] = plan.base_fields, plan.base_aux
        other = tuple((1050, "changed") if row[0] == 1050 else row for row in plan.protected)
        for rows, phase, allowed in ((moved, "first", False), (moved, "fresh", True), (other, "fresh", False)):
            with self.subTest(phase=phase, allowed=allowed), patch.object(subject, "_protected", return_value=rows), \
                    patch.object(subject.keep, "_fields", side_effect=self.fields.get), patch.object(subject.keep, "_aux", side_effect=self.aux.get), \
                    patch.object(subject.numeric, "_require_clean_template"):
                if allowed: subject.check_legacy_marsh_output(plan, path, "noop", phase=phase)
                else:
                    with self.assertRaisesRegex(ValueError, "protected"): subject.check_legacy_marsh_output(plan, path, "noop", phase=phase)

    def test_six_arm_completion_allows_honest_first_stock_transient(self):
        plan = self.plan(); stage, _, paths, _ = self.chain(plan)
        with self.decoded(plan): result = subject.check_legacy_marsh_completion(plan, stage, paths)
        self.assertTrue(result["legacy_marsh_verified"]); self.assertTrue(result["settled_stock_typed_verified"])
        self.assertGreater(result["first_stock_transient3036_outside_mask"], 0)
        self.assertGreater(result["first_stock_transient3934_bytes"], 0)
        self.assertEqual((result["settled3036_write_count"], result["settled3934_byte_write_count"]), (1, 1))
        self.assertFalse(result["keep_composition_verified"]); self.assertFalse(result["full_conversion_verified"])

    def test_both_noop_arms_must_equal_absolute_base_auxiliary(self):
        plan = self.plan(); stage, _, paths, values = self.chain(plan)
        for key in ("first-noop", "fresh-noop"):
            path = Path(values[key]["converted"]["path"])
            self.aux[path] = (self.change(plan.base_aux[0], 7, 1, 2), plan.base_aux[1])
        with self.decoded(plan), self.assertRaises(ValueError): subject.check_legacy_marsh_completion(plan, stage, paths)

    def test_settled_stock_typed_and_typed_first_fresh_are_full_array_checks(self):
        plan = self.plan()
        for key, index in (("fresh-stock", 0), ("first-typed", 1)):
            stage, _, paths, values = self.chain(plan); path = Path(values[key]["converted"]["path"])
            aux = list(self.aux[path]); aux[index] = self.change(aux[index], 9, 33); self.aux[path] = tuple(aux)
            with self.subTest(key=key), self.decoded(plan), self.assertRaises(ValueError): subject.check_legacy_marsh_completion(plan, stage, paths)

    def test_settled3036_must_not_change_outside_admitted_cells(self):
        plan = self.plan(); stage, _, paths, values = self.chain(plan)
        for key in ("first-typed", "fresh-typed", "fresh-stock"):
            path = Path(values[key]["converted"]["path"]); old = self.aux[path]
            self.aux[path] = (self.change(old[0], 8, 55, 2), old[1])
        with self.decoded(plan), self.assertRaises(ValueError): subject.check_legacy_marsh_completion(plan, stage, paths)

    def test_3934_keep_support_is_checked_as_raw_byte_offsets(self):
        plan = self.plan(); stage, _, paths, values = self.chain(plan)
        self.assertGreater(1000000, subject.numeric.height.TARGET_CELLS)
        for key in ("first-typed", "fresh-typed", "fresh-stock"):
            path = Path(values[key]["converted"]["path"]); old = self.aux[path]
            self.aux[path] = (old[0], self.change(old[1], 1000000, 9))
        with self.decoded(plan), self.assertRaises(ValueError): subject.check_legacy_marsh_completion(plan, stage, paths)

    def test_wrong_arm_parent_cadence_and_clock_scope_refuse(self):
        plan = self.plan()
        for key, changes in (("fresh-typed", {"parent_receipt": None}), ("first-stock", {"action_count": 0}),
                ("first-typed", {"clock_or_count_reset": True}), ("first-stock", {"focus_order_sha256": "0" * 64}),
                ("fresh-noop", {"inner_seconds_limit": 61})):
            stage, _, paths, values = self.chain(plan); self.update(paths, values, key, **changes)
            with self.subTest(key=key, changes=changes), self.decoded(plan), self.assertRaises(ValueError):
                subject.check_legacy_marsh_completion(plan, stage, paths)

    def test_current_prior_process_and_output_identity_aliases_refuse(self):
        plan = self.plan()
        for producer in ({"pid": plan.inherited_producers[0][0], "creationFileTime": plan.inherited_producers[0][1]}, None):
            stage, _, paths, values = self.chain(plan)
            self.update(paths, values, "fresh-typed", producer=producer or values["first-stock"]["producer"])
            with self.decoded(plan), self.assertRaises(ValueError): subject.check_legacy_marsh_completion(plan, stage, paths)
        stage, _, paths, values = self.chain(plan)
        a, b = (Path(values[key]["converted"]["path"]) for key in ("fresh-stock", "fresh-typed"))
        b.unlink(); os.link(a, b); self.update(paths, values, "fresh-typed", converted=self.pin(b))
        with self.decoded(plan), self.assertRaises(ValueError): subject.check_legacy_marsh_completion(plan, stage, paths)

    def test_late_stage_receipt_map_or_input_drift_refuses(self):
        for which in ("stage", "receipt", "output", "input"):
            plan = self.plan(); stage, row, paths, values = self.chain(plan); touched = []
            target = Path(row["staged"]["path"]) if which == "stage" else paths["first-stock"] if which == "receipt" else Path(values["first-stock"]["converted"]["path"]) if which == "output" else plan.source
            def drift(path):
                if path == Path(values["fresh-typed"]["converted"]["path"]) and not touched:
                    target.write_bytes(target.read_bytes() + b" "); touched.append(True)
            with self.subTest(which=which), self.decoded(plan, on_read=drift), self.assertRaises(ValueError):
                subject.check_legacy_marsh_completion(plan, stage, paths)
            self.assertTrue(touched)

    def test_actual_writer_preserves_opaque_frame_and_full32bit_crc_plane(self):
        plan = self.plan(); raw, directory = frames.fixture.target_fixture(entries=[
            (3003, 0, frames.wrapped_words(plan.base_fields[3], 4)), (3998, 0, b"opaque retained")])
        raw = bytearray(raw); struct.pack_into("<I", raw, directory + 32, len(plan.base_fields[3]))
        struct.pack_into("<I", raw, directory + 32 + 3 * subject.rewrite.CAPACITY * 4, 1); plan.base.write_bytes(raw)
        plan = replace(plan, bindings=tuple(subject.ford._Binding.read(row.path) for row in plan.bindings))
        out = self.root / "written.map"
        def checked(plan, path, arm): return plan.expected_fields(), plan.base_aux, self.pin(Path(path))
        with patch.object(subject, "check_legacy_marsh_output", side_effect=checked): result = subject.stage_legacy_marsh(plan, out)
        self.assertEqual(result["staged"], self.pin(out))
        self.assertEqual(subject.rewrite.read_section(out, 3003, max_section_bytes=len(plan.base_fields[3])), plan.expected_fields()[3])
        self.assertEqual(subject.rewrite.read_section(out, 3998), b"opaque retained")
        self.assertEqual(list(self.root.glob(".legacy-marsh-*.map")), [])

    def test_writer_semantic_refusal_keeps_final_absent_and_preserves_foreign_draft(self):
        plan = self.plan(); output = self.root / "refused.map"
        def writer(base, draft, *a, **k): Path(draft).write_bytes(b"created owned draft")
        with patch.object(subject.rewrite, "rewrite_map", side_effect=writer), \
                patch.object(subject, "check_legacy_marsh_output", side_effect=ValueError("semantic refusal")), self.assertRaises(ValueError):
            subject.stage_legacy_marsh(plan, output)
        self.assertFalse(output.exists()); self.assertEqual(list(self.root.glob(".legacy-marsh-*.map")), [])

    def test_actual_worker_loop_uses_matching_six_arm_cadence_and_compact_receipts(self):
        plan = self.plan(); stage_path, stage, _, _ = self.chain(plan)
        game = self.root / "game"; game.mkdir(); native_file = self.file("native.dll")
        native_pin = subject.native._pin(native_file); calls, results = [], {}; test = self
        class Editor:
            def __init__(self, game_root, out, *, active_size): self.out = out; test.assertEqual(active_size, 300)
            def load(self, path): calls.append(("load", Path(path)))
            def set_mode(self, a, b): test.assertEqual((a, b), (14, 10))
            def set_player(self, value): test.assertEqual(value, 1)
            def start_action(self, mapper): test.assertEqual(mapper, 17); return mapper
            def action(self, *args): calls.append(("action", args)); return -1
            def save(self, name):
                path = self.out / name; path.write_bytes(self.out.name.encode()); return test.pin(path)
        class Ticks:
            def __init__(self, editor, typed_plan): self.log = []; test.assertIs(typed_plan, plan)
            def run(self, label, *, focus):
                self.log.append({"focus": list(focus), "numTiles": 0, "canaries": True, "returnPrefixHex": "00" * 32})
        def output(plan, path, arm, *, phase="first"): return plan.expected_fields() if arm != "noop" else plan.base_fields, plan.base_aux, self.pin(Path(path))
        with patch.object(subject.native, "_require_windows_x64"), patch.object(subject.native, "_native_pin", return_value=native_pin), \
                patch.object(subject.native, "NativeEditor", Editor), patch.object(subject, "_MarshTicks", Ticks), \
                patch.object(subject.native, "_isolated_working_directory", side_effect=lambda p: nullcontext()), \
                patch.object(subject.native, "_native_lifetime", []), patch.object(subject, "check_legacy_marsh_output", side_effect=output):
            for phase in subject.PHASES:
                for arm in subject.ARMS:
                    key = phase + "-" + arm; out = self.root / ("worker-" + key)
                    parent = results["first-" + arm][1] if phase == "fresh" else None
                    with patch.object(subject.native, "_current_worker_identity", return_value={"pid": 700 + len(results), "creationFileTime": 10000 + len(results)}):
                        value = subject.close_legacy_marsh(plan, phase, arm, stage_path, out, game, parent_receipt=parent)
                    self.assertEqual(value["tick_count"], 14)
                    self.assertEqual(value["action_count"], 12 if key == "first-stock" else 0)
                    self.assertEqual(value["negative_action_returns"], value["action_count"])
                    self.assertLess((out / "marsh-result.json").stat().st_size, 64 * 1024)
                    self.assertFalse(list(out.glob("*.jsonl"))); results[key] = value, out / "marsh-result.json"
            actions = [args for kind, args in calls if kind == "action"]
            self.assertEqual([args[-1] for args in actions], [1, 2, 2, 3] * 3)
            self.assertEqual({args[0] for args in actions}, {17})

    def test_readonly_cli_rejects_native_arguments_before_factory(self):
        for args in (["preflight", "--inputs", "i.json", "--output", "out"],
                     ["verify", "--inputs", "i.json", "--game-root", "game"]):
            with patch.object(subject.planning, "prepare_legacy_marsh") as prepare, redirect_stdout(io.StringIO()):
                self.assertEqual(subject.main(args), 1); prepare.assert_not_called()


if __name__ == "__main__": unittest.main()
