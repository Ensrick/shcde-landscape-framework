"""Pure boundaries around actual river stage orchestration; no native calls.

Marker files provide real identity signatures. Component readers/planners and
transactional publication are declared doubles here: real CRC/extent/profile
behavior is exercised by test_sh1de_river_plan and the existing writer suite.
The writer stand-in publishes only an owned marker, never a playable map.
"""
from contextlib import contextmanager, ExitStack
from dataclasses import replace
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_stage_invasion as stage
from test_sh1de_map_inventory import fixture as source_fixture
from test_sh1de_river_plan import river_test_plan
from test_sh1de_sea_plan import wrapped


class RiverStageTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / "source.map"
        self.template = self.root / "template.map"
        self.output = self.root / "staged.map"
        self.foreign = self.root / "foreign"
        self.foreign.mkdir()
        self.foreign_file = self.foreign / "preserved.bin"
        self.source.write_bytes(b"declared source marker")
        self.template.write_bytes(b"declared template marker")
        self.foreign_file.write_bytes(b"foreign sentinel")

    def assert_preserved(self):
        self.assertEqual(self.source.read_bytes(), b"declared source marker")
        self.assertEqual(self.template.read_bytes(), b"declared template marker")
        self.assertEqual(self.foreign_file.read_bytes(), b"foreign sentinel")
        self.assertEqual(set(self.foreign.iterdir()), {self.foreign_file})

    @contextmanager
    def components(self, shape="single", *, bad=None, mixed=False, placement=None, stale=False,
                   check_units=False):
        source_signature = stage.maps.signature(self.source.lstat())
        target_signature = stage.maps.signature(self.template.lstat())
        plan = river_test_plan(shape, source_signature=source_signature, target_signature=target_signature)
        if stale:
            old = source_signature[:-1] + (source_signature[-1] + 1,)
            plan = replace(plan, source_signature=old)
        count = stage.height.TARGET_CELLS
        current = bytearray(b"\x08" * count)
        default = bytearray(b"\x08" * count)
        visual = bytearray(count)
        for _, _, ordinal in plan.target_cells:
            current[ordinal] = 0
        original_current, original_default = bytes(current), bytes(default)
        if bad is not None:
            field, value = bad
            ordinal = plan.target_cells[-1][2]
            {3005: current, 3045: default, 3037: visual}[field][ordinal] = value
        heights = {3005: bytes(current), 3045: bytes(default)}
        land = {3037: bytes(visual)}
        physical = {
            "admitted": False,
            "refusal_names": ["sea", "river"] if mixed else ["river"],
            "unsupported_feature_counts": {"sea": int(mixed), "river": len(plan.source_cells), "impassable_bit_0x80": 0},
            "source_signature": source_signature,
        }
        entities = {"plan_available": True, "source_signature": source_signature,
                    "recognized_woodcutters": [{"controlled": "wood"}] if placement == "wood" else [],
                    "recognized_stonewalls": [{"controlled": "wall"}] if placement == "wall" else []}
        land_info = {"source_signature": source_signature, "target_signature": target_signature,
                     "declared_test_boundary": True}
        events = {1062: b"declared objective replacement"}

        def publish(template, output, replacements, **options):
            self.assertEqual((template, output), (self.template, self.output))
            self.assertFalse(output.exists())
            output.write_bytes(b"declared writer marker")
            return {"output": str(output), "declared_test_writer": True}

        with ExitStack() as stack:
            physical_reader = stack.enter_context(patch.object(stage.terrain, "inspect_physical_terrain", return_value=physical))
            sea_factory = stack.enter_context(patch.object(stage, "prepare_sea_replay", side_effect=AssertionError("Unexpected sea selection")))
            river_factory = stack.enter_context(patch.object(stage, "prepare_river", return_value=plan))
            placements = stack.enter_context(patch.object(stage, "plan_placements", return_value=entities))
            if not check_units:
                stack.enter_context(patch.object(stage, "_require_empty_source_unit_tables"))
            height_reader = stack.enter_context(patch.object(stage.height, "prepare_heights", return_value=(heights, {}, source_signature, target_signature)))
            visual_reader = stack.enter_context(patch.object(stage.terrain, "prepare_terrain", return_value=(land, land_info)))
            event_reader = stack.enter_context(patch.object(stage.objectives, "prepare_objectives", return_value=(events, {}, source_signature, target_signature)))
            map_reader = stack.enter_context(patch.object(stage.crusader, "read_section", side_effect=AssertionError("Unexpected wall/map reader")))
            writer = stack.enter_context(patch.object(stage.crusader, "rewrite_map", side_effect=publish))
            yield SimpleNamespace(plan=plan, physical_reader=physical_reader, sea_factory=sea_factory,
                                  river_factory=river_factory, placements=placements, height_reader=height_reader,
                                  visual_reader=visual_reader, event_reader=event_reader, map_reader=map_reader,
                                  writer=writer, original_current=original_current, original_default=original_default,
                                  source_signature=source_signature, target_signature=target_signature)

    def test_actual_stage_selects_river_and_restores_only_current_centers(self):
        for shape in ("single", "straight3"):
            with self.subTest(shape=shape), self.components(shape) as boundary:
                result = stage.stage_invasion(self.source, self.template, self.output, protected_roots=(self.foreign,))
                boundary.river_factory.assert_called_once_with(self.source, self.template)
                boundary.sea_factory.assert_not_called()
                boundary.writer.assert_called_once()
                boundary.event_reader.assert_called_once_with(
                    self.source, self.template, include_starting_gold=True, preserve_start_date=True,
                    require_matching_starting_goods=True)
                replacements = boundary.writer.call_args.args[2]
                self.assertEqual(set(replacements), {3005, 3045, 3037, 1062})
                for x, y, ordinal in boundary.plan.target_cells:
                    self.assertEqual(boundary.original_current[ordinal], 0)
                    self.assertEqual(replacements[3005][ordinal], 8)
                    self.assertEqual(replacements[3045][ordinal], 8)
                    self.assertEqual(replacements[3037][ordinal], 0)
                self.assertEqual(replacements[3005], b"\x08" * stage.height.TARGET_CELLS)
                self.assertEqual(replacements[3045], boundary.original_default)
                source_fields = {identity: values for identity, _, values in boundary.plan.observations}
                for x, y, _ in boundary.plan.source_cells:
                    index = boundary.plan.comparison_cells.index((x, y))
                    self.assertEqual(tuple(source_fields[identity][index] for identity in (1005, 1045, 1037)), (0, 8, 0))
                self.assertEqual(result["river_replay"], boundary.plan.as_dict())
                self.assertNotIn("sea_replay", result)
                self.assertIs(result["native_replay_required"], True)
                self.assertIs(result["gameplay_verified"], False)
                options = boundary.writer.call_args.kwargs
                self.assertEqual(options["expected_signature"], boundary.target_signature)
                self.assertEqual(options["protected_roots"], (self.foreign, self.source))
                boundary.map_reader.assert_not_called()
                self.assertEqual(self.output.read_bytes(), b"declared writer marker")
                self.assert_preserved()
            self.output.unlink()

    def test_stage_checks_real_unit_payloads_before_publication(self):
        extents = {1010: 160_800, 1015: 1_566_000, 2015: 3_132_000}
        cases = (
            ("empty", None), ("indexed", 1010), ("legacy", 1015), ("extended", 2015),
            ("missing", 2015), ("short", 1010), ("bad-crc", 1010),
        )
        for case, affected in cases:
            with self.subTest(case=case):
                entries = []
                for section_id, extent in extents.items():
                    if case == "missing" and section_id == affected:
                        continue
                    length = extent - int(case == "short" and section_id == affected)
                    decoded = bytearray(length)
                    if section_id == affected and case in ("indexed", "legacy", "extended"):
                        decoded[-1] = 1  # The extended case lies outside the legacy view.
                    stored = bytearray(wrapped(bytes(decoded)))
                    if case == "bad-crc" and section_id == affected:
                        stored[8] ^= 1
                    entries.append((section_id, 1, length, bytes(stored)))
                original, _ = source_fixture(version=202, entries=entries)
                self.source.write_bytes(original)
                with self.components(check_units=True) as boundary:
                    if case == "empty":
                        stage.stage_invasion(self.source, self.template, self.output)
                        boundary.writer.assert_called_once()
                        self.output.unlink()
                    else:
                        pattern = "CRC" if case == "bad-crc" else f"unit.*section {affected}"
                        with self.assertRaisesRegex(ValueError, pattern):
                            stage.stage_invasion(self.source, self.template, self.output)
                        boundary.writer.assert_not_called()
                        self.assertFalse(self.output.exists())
                self.assertEqual(self.source.read_bytes(), original)

    def test_stage_does_not_publish_after_a_starting_goods_refusal(self):
        with self.components() as boundary:
            boundary.event_reader.side_effect = ValueError("Non-gold starting goods differ at slot 1.")
            with self.assertRaisesRegex(ValueError, "Non-gold starting goods"):
                stage.stage_invasion(self.source, self.template, self.output)
            boundary.writer.assert_not_called()
            self.assertFalse(self.output.exists())
            self.assert_preserved()

    def test_wrong_transferred_center_default_or_visual_tuple_refuses_before_writer(self):
        for shape in ("single", "straight3"):
            for bad in ((3005, 1), (3045, 0), (3037, 2)):
                with self.subTest(shape=shape, field=bad[0]), self.components(shape, bad=bad) as boundary:
                    with self.assertRaises(ValueError):
                        stage.stage_invasion(self.source, self.template, self.output, protected_roots=(self.foreign,))
                    boundary.river_factory.assert_called_once()
                    boundary.sea_factory.assert_not_called()
                    boundary.writer.assert_not_called()
                    self.assertFalse(self.output.exists())
                    self.assert_preserved()

    def test_mixed_sea_river_census_refuses_before_any_component_factory(self):
        with self.components(mixed=True) as boundary:
            with self.assertRaises(stage.terrain.PhysicalTerrainAdmissionError):
                stage.stage_invasion(self.source, self.template, self.output, protected_roots=(self.foreign,))
            boundary.physical_reader.assert_called_once_with(self.source)
            for factory in (boundary.sea_factory, boundary.river_factory, boundary.placements,
                            boundary.height_reader, boundary.visual_reader, boundary.event_reader, boundary.writer):
                factory.assert_not_called()
            self.assertFalse(self.output.exists())
            self.assert_preserved()

    def test_dated_timeline_refuses_water_small_maps_and_extra_buildings_before_publication(self):
        for kind in ("jan_win_time_on_feb_lose", "feb_to_aug_hazards_auto_lose"):
            for size, dry, mapper_ids in ((400, False, (60,)), (300, True, (60,)), (400, True, (60, 51))):
                with self.subTest(kind=kind, size=size, dry=dry, mappers=mapper_ids), self.components() as boundary:
                    boundary.physical_reader.return_value["admitted"] = dry
                    boundary.placements.return_value["native_operations"] = [{"mapper": mapper} for mapper in mapper_ids]
                    boundary.event_reader.return_value[1]["dated_timeline"] = {"kind": kind}
                    with self.assertRaisesRegex(ValueError, "dated timeline requires a dry 400-tile map"):
                        stage.stage_invasion(self.source, self.template, self.output, active_size=size)
                    boundary.writer.assert_not_called()
                    self.assertFalse(self.output.exists())
                    self.assert_preserved()

    def test_river_with_wood_wall_or_stale_source_binding_refuses_before_write(self):
        for placement in ("wood", "wall", None):
            with self.subTest(placement=placement), self.components(placement=placement, stale=placement is None) as boundary:
                with self.assertRaises(ValueError):
                    stage.stage_invasion(self.source, self.template, self.output, protected_roots=(self.foreign,))
                boundary.river_factory.assert_called_once()
                boundary.sea_factory.assert_not_called()
                boundary.writer.assert_not_called()
                boundary.map_reader.assert_not_called()
                self.assertFalse(self.output.exists())
                self.assert_preserved()


if __name__ == "__main__":
    unittest.main()
