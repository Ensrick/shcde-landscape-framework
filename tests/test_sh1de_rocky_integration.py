"""Pure Rocky stage/worker/publication controls; native leaves are explicit doubles.

Real CRC/stencil readers have separate RockyPlan cases. These controls execute
production orchestration and its source-bound footprint checker without a DLL.
"""
from contextlib import ExitStack, nullcontext
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_convert_invasion as parent
import sh1de_stage_invasion as stage
import shcde_native_replay as replay
from test_sh1de_rocky_plan import numeric_plan, layers
from test_sh1de_river_plan import frame_bytes
import test_sh1de_river_stage as stage_fixture
from test_shcde_native_replay import plan as keep_plan
from test_sh1de_convert_invasion import native_map
import test_sh1de_sea_plan as fixture


def receipt(rocky):
    focus = list(rocky.target_cells[0][:2])
    actions = [dict(mapper=mapper, state=state, result=-1, native_x=focus[0], native_y=focus[1])
               for mapper in (10, 60) for state in (1, 2, 2, 3)]
    labels = ["settle-staged-invasion"] + ["rocky10-" + str(i) for i in range(4)] + ["place-60-" + str(i) for i in range(4)] + ["reopen-rocky10"]
    ticks = [dict(label=label, canaries=True) for label in labels]
    for i in (1, 2, 3, 4, 9):
        ticks[i]["focus"] = focus[:]
    return dict(rocky_replay=rocky.as_dict(), recognized_rocky_cells=1, verified_rocky_neighborhoods=1, actions=actions, ticks=ticks)


class RockyIntegrationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve(strict=True)
        self.source, self.staged = self.root / "source.map", self.root / "staged.map"
        (self.root / "game").mkdir()
        self.source.write_bytes(b"declared source")
        self.staged.write_bytes(b"declared stage")
        native = patch("ctypes.WinDLL", create=True, side_effect=AssertionError("Unexpected native load"))
        native.start()
        self.addCleanup(native.stop)

    def test_real_stage_selects_rocky_without_height_reset_or_decorative_operation(self):
        # Reuse the existing stage's explicit component/writer stand-ins.
        boundary = stage_fixture.RiverStageTests()
        boundary.setUp()
        self.addCleanup(boundary.doCleanups)
        with boundary.components() as pieces:
            physical = pieces.physical_reader.return_value
            physical.update(refusal_names=["impassable_bit_0x80"], unsupported_feature_counts={"sea": 0, "river": 0, "impassable_bit_0x80": 1})
            candidate = pieces.placements.return_value
            candidate["native_operations"] = keep_plan()["native_operations"]
            rock = replace(numeric_plan(), source_signature=pieces.source_signature, target_signature=pieces.target_signature)
            original = pieces.height_reader.return_value
            heights = {3005: bytes([8]) * 320800, 3045: bytes([8]) * 320800}
            pieces.height_reader.return_value = (heights, original[1], original[2], original[3])
            with patch.object(stage, "prepare_rocky", return_value=rock) as prepare:
                result = stage.stage_invasion(boundary.source, boundary.template, boundary.output)
                prepare.assert_called_once_with(boundary.source, boundary.template)
                self.assertEqual(result["rocky_replay"], rock.as_dict())
                self.assertEqual(pieces.writer.call_args.args[2][3005], heights[3005])
                self.assertEqual(pieces.writer.call_args.args[2][3045], heights[3045])
                self.assertEqual(candidate["native_operations"], keep_plan()["native_operations"])
                pieces.sea_factory.assert_not_called()
                pieces.river_factory.assert_not_called()
            boundary.assert_preserved()

    def test_stage_stale_plan_extra_placement_dated_and_active300_refuse_before_write(self):
        for case in ("stale", "wood", "dated", "active300"):
            boundary = stage_fixture.RiverStageTests()
            boundary.setUp()
            try:
                with boundary.components() as pieces:
                    pieces.physical_reader.return_value.update(refusal_names=["impassable_bit_0x80"], unsupported_feature_counts={"sea": 0, "river": 0, "impassable_bit_0x80": 1})
                    candidate = pieces.placements.return_value
                    candidate["native_operations"] = keep_plan()["native_operations"]
                    if case == "wood":
                        candidate["native_operations"].append({"mapper": 51})
                    if case == "dated":
                        pieces.event_reader.return_value = ({}, {"dated_timeline": {}}, pieces.source_signature, pieces.target_signature)
                    rock = replace(numeric_plan(), source_signature=pieces.source_signature, target_signature=pieces.target_signature)
                    if case == "stale":
                        rock = numeric_plan()
                    with self.subTest(case=case), patch.object(stage, "prepare_rocky", return_value=rock), self.assertRaises(ValueError):
                        stage.stage_invasion(boundary.source, boundary.template, boundary.output, active_size=300 if case == "active300" else 400)
                    pieces.writer.assert_not_called()
                    boundary.assert_preserved()
            finally:
                boundary.doCleanups()

    def test_worker_admission_is_typed_keep_only_and_bound_before_native_entry(self):
        ss, ts = replay.maps.signature(self.source.lstat()), replay.maps.signature(self.staged.lstat())
        for case in ("valid", "untyped", "stale", "wood"):
            candidate = keep_plan()
            candidate["source_sha256"] = "a" * 64
            if case == "wood":
                candidate["native_operations"].append({**candidate["native_operations"][0], "mapper": 51})
                candidate["recognized_woodcutters"] = [{}]
                candidate["expected_target_buildings"].append(dict(type=3, owner=1, x=418, y=379))
            rock = replace(numeric_plan(), source_signature=ss, target_signature=ts)
            if case == "untyped": rock = rock.as_dict()
            if case == "stale": rock = numeric_plan()
            def pin(path, expected=None):
                return dict(path=str(path), bytes=1, sha256=expected, signature=ss if path == self.source else ts)
            with ExitStack() as stack:
                for owner, name, value in ((replay, "_native_pin", {}), (replay, "plan_placements", candidate),
                        (replay.maps, "inspect_stream", {"directory_version": 202}),
                        (replay.archers, "source_has_units", False),
                        (replay.terrain, "inspect_physical_terrain", {"unsupported_feature_counts": {"river": 0, "impassable_bit_0x80": 1}}),
                        (replay, "prepare_rocky", rock), (replay.crusader, "read_section", bytes(4000 * 812))):
                    stack.enter_context(patch.object(owner, name, return_value=value))
                stack.enter_context(patch.object(replay, "_pin", side_effect=pin))
                for owner, name in ((replay.objectives, "_require_invasion"), (replay.geometry, "_target_size"), (replay, "_unchanged")):
                    stack.enter_context(patch.object(owner, name))
                sea = stack.enter_context(patch.object(replay, "prepare_sea"))
                native = stack.enter_context(patch.object(replay, "NativeEditor"))
                args = dict(game_root=self.root / "game", source=self.source, staged=self.staged, expected_source_sha256="a" * 64,
                            expected_staged_sha256="b" * 64, working_dir=self.root / "out")
                with self.subTest(case=case):
                    if case == "valid": self.assertIs(replay.prepare_replay(**args)["rocky"], rock)
                    else:
                        with self.assertRaises(ValueError): replay.prepare_replay(**args)
                sea.assert_not_called()
                native.assert_not_called()
            self.assertFalse((self.root / "out").exists())

    def test_actual_worker_orders_one_focused_stroke_then_keep_and_verifies_both_outputs(self):
        rock = numeric_plan()
        candidate = keep_plan()
        out = self.root / "worker"
        expected = replay.validate_plan(candidate)
        admitted = dict(working_dir=out, native={}, source={}, staged={"path": str(self.staged)}, plan=candidate, expected=expected, sea=None, rocky=rock)
        editor, ticks = Mock(), Mock()
        editor.start_action.side_effect = lambda mapper: mapper
        editor.action.return_value = -1
        def save(name):
            path = out / name
            path.write_bytes(b"explicit native file stand-in")
            return dict(path=str(path), bytes=path.stat().st_size, sha256="c" * 64)
        editor.save.side_effect = save
        ticks.log = []
        ticks.run.side_effect = lambda label, **options: ticks.log.append(dict(label=label, canaries=True, **({"focus": list(options["focus"])} if "focus" in options else {})))
        with ExitStack() as stack:
            for owner, name, value in ((replay, "prepare_replay", admitted), (replay, "NativeEditor", editor),
                    (replay, "_Ticks", ticks), (replay.crusader, "read_section", b"opaque"),
                    (replay, "active_buildings", expected), (replay, "check_saved_ground", 0)):
                stack.enter_context(patch.object(owner, name, return_value=value))
            for name in ("_require_windows_x64", "check_placement_layers", "_unchanged"):
                stack.enter_context(patch.object(replay, name))
            stack.enter_context(patch.object(replay, "_isolated_working_directory", side_effect=lambda path: nullcontext()))
            profile = stack.enter_context(patch.object(replay, "check_rocky_profile"))
            footprint = stack.enter_context(patch.object(replay, "check_rocky_placement"))
            result = replay.replay_staged_invasion(game_root=self.root, source=self.source, staged=self.staged,
                expected_source_sha256="a" * 64, expected_staged_sha256="b" * 64, working_dir=out)
        self.assertEqual([call.args for call in editor.action.call_args_list[:4]], [(10, 373, 433, 1, 1, 0, 0, state) for state in (1, 2, 2, 3)])
        self.assertEqual([row["mapper"] for row in result["actions"]], [10] * 4 + [60] * 4)
        self.assertEqual([call.args[0] for call in profile.call_args_list], [out / "converted.map", out / "reopened.map"])
        self.assertEqual([call.args[2] for call in footprint.call_args_list], [out / "converted.map", out / "reopened.map"])
        parent._verify_rocky_receipt(result, rock.as_dict(), candidate)
        self.assertEqual(replay._river_tick_limit(), 13)
        self.assertEqual(len(result["ticks"]), 10)
        with self.assertRaises(ValueError): replay._apply_rocky(Mock(), Mock(), rock.as_dict())
        editor.start_action.return_value = 0
        editor.start_action.side_effect = None
        with self.assertRaises(ValueError): replay._apply_rocky(editor, Mock(), rock)

    def test_untrusted_receipt_counts_order_hashes_focus_and_cadence_refuse(self):
        rock, candidate = numeric_plan(), keep_plan()
        good = receipt(rock)
        parent._verify_rocky_receipt(good, rock.as_dict(), candidate)
        for case in ("count", "hash", "order", "coordinate", "focus", "cadence", "label"):
            bad = deepcopy(good)
            if case == "count": bad["recognized_rocky_cells"] = True
            if case == "hash": bad["rocky_replay"]["comparison"]["source_fields_sha256"]["1003"] = "0" * 64
            if case == "order": bad["actions"].reverse()
            if case == "coordinate": bad["actions"][0]["native_x"] += 1
            if case == "focus": bad["ticks"][1]["focus"][0] += 1
            if case == "cadence": bad["ticks"].pop()
            if case == "label": bad["ticks"][5]["label"] = "rocky10-0"
            with self.subTest(case=case), self.assertRaises(ValueError): parent._verify_rocky_receipt(bad, rock.as_dict(), candidate)
        with self.assertRaises(ValueError): parent._verify_rocky_receipt(good, None, candidate)

    def test_parent_reconstructs_actual_plan_and_checks_both_files_before_return(self):
        candidate = keep_plan()
        self.staged.write_bytes(native_map([]))
        working = self.root / "parent"
        working.mkdir()
        outputs = [working / "converted.map", working / "reopened.map"]
        for path in outputs: path.write_bytes(native_map(candidate["expected_target_buildings"]))
        source, staged = parent._MapPin.read(self.source), parent._MapPin.read(self.staged)
        rock = replace(numeric_plan(), source_signature=source.signature, target_signature=staged.signature)
        observed = receipt(rock)
        observed.update(native_replay_verified=True, inputs_unchanged=True, requires_process_retirement=True,
            source_sha256=source.sha256, staged_sha256=staged.sha256, native_sha256=replay.NATIVE_SHA256,
            verified_buildings=9, gameplay_verified=False, rendering_verified=False, full_conversion_verified=False)
        for field, path in zip(("converted", "reopened"), outputs):
            observed[field] = dict(path=str(path), bytes=path.stat().st_size, sha256=sha256(path.read_bytes()).hexdigest())
        (working / "replay-result.json").write_text(json.dumps(observed))
        for case in ("valid", "stale", "profile", "footprint"):
            returned = numeric_plan() if case == "stale" else rock
            with patch.object(replay, "prepare_rocky", return_value=returned) as prepare, \
                 patch.object(replay, "check_rocky_profile", side_effect=ValueError("profile") if case == "profile" else None) as profile, \
                 patch.object(replay, "check_rocky_placement", side_effect=ValueError("footprint") if case == "footprint" else None) as footprint, \
                 patch.object(replay, "check_saved_ground", return_value=1596):
                with self.subTest(case=case):
                    if case == "valid":
                        result, _ = parent._verify_replay(working, source, staged, candidate, rocky_replay=rock.as_dict())
                        self.assertEqual(result.path, outputs[1])
                        self.assertEqual([call.args[0] for call in profile.call_args_list], outputs)
                        self.assertEqual([call.args[2] for call in footprint.call_args_list], outputs)
                    else:
                        with self.assertRaises(ValueError): parent._verify_replay(working, source, staged, candidate, rocky_replay=rock.as_dict())
                prepare.assert_called_once_with(source.path, staged.path)
        for options in ({"active_size": 300}, {"sea_replay": {}}, {"river_replay": {}}):
            with self.assertRaises(ValueError): parent._verify_replay(working, source, staged, candidate, rocky_replay=rock.as_dict(), **options)

    def test_source_bound_footprint_is_slot_independent_and_preserves_other_layers(self):
        candidate = keep_plan()
        candidate["active_buildings"] = [dict(row, record_index=i + 1, x=row["x"] - 200, y=row["y"] - 200)
                                         for i, row in enumerate(candidate["expected_target_buildings"])]
        values = layers()
        fixture.put(values, 1012, (215, 176), 1)
        self.source.write_bytes(frame_bytes(values))
        candidate["source_signature"] = replay.maps.signature(self.source.lstat())
        records = bytearray(4000 * 812)
        for i, row in enumerate(candidate["expected_target_buildings"], 5):
            at = i * 812
            struct.pack_into("<HH", records, at + 0xD0, 2, row["type"])
            struct.pack_into("<H", records, at + 0xD6, row["owner"])
            struct.pack_into("<HH", records, at + 0xEE, row["x"], row["y"])
        references = bytearray(320800 * 2)
        struct.pack_into("<H", references, replay.geometry.crusader_cell_ordinal(415, 376) * 2, 5)
        for case in ("valid", "missing", "orphan", "visual", "default", "organism", "object"):
            changed = bytearray(references)
            if case in ("missing", "orphan"):
                struct.pack_into("<H", changed, replay.geometry.crusader_cell_ordinal(415, 376) * 2, 0 if case == "missing" else 99)
            def read(path, identity, **options):
                if identity == 4013: return bytes(records)
                if identity == 3012: return bytes(changed), {"crc_verified": True}
                selected = {"visual": 3037, "default": 3045, "organism": 3004, "object": 3015}.get(case)
                return b"changed" if identity == selected and path == "saved" else b"same"
            with self.subTest(case=case), patch.object(replay.crusader, "read_section", side_effect=read):
                if case == "valid": self.assertEqual(replay.check_rocky_placement(self.source, "staged", "saved", candidate), 1)
                else:
                    with self.assertRaises(ValueError): replay.check_rocky_placement(self.source, "staged", "saved", candidate)


if __name__ == "__main__":
    unittest.main()
