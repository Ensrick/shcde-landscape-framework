"""Original synthetic keep records/fields; no native or proprietary map fixtures.

The maintained fixture builders provide CRC/framing, not an alternate planner.
All planning and footprint checks call the selected actual candidate functions.
"""
import copy
from pathlib import Path
import struct
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
W = Path("C:/Users/danjo/.codex/worktrees/sh1de-importer-release/shcde-landscape-framework")
sys.path[:0] = [str(ROOT / "tools"), str(W / "tools"), str(W / "tests")]
import sh1de_keep_plan as keep
import test_sh1de_keep_plan as maintained
BUNDLE = maintained.BUNDLE
source_map = maintained.source_map
from sh1de_map_payload import SectionReader


class LegacyKeepPlanTests(unittest.TestCase):
    @staticmethod
    def bundle(x=215, y=176):
        return [(kind, 1, x + dx, y + dy) for kind, dx, dy in BUNDLE]

    @staticmethod
    def role(raw, pair=(3, 1)):
        position = 4
        for _ in range(4):
            position += 4 + struct.unpack_from("<I", raw, position)[0]
        length, = struct.unpack_from("<I", raw, position)
        payload = struct.pack("<II", *pair) + bytes(18)
        return raw[:position] + struct.pack("<I", len(payload)) + payload + raw[position + 4 + length:]

    @classmethod
    def layers(cls, records=None, x=215, y=176):
        rows = cls.bundle(x, y) if records is None else records
        result = maintained.Keep300Tests.source_layers(x, y)
        # Independent synthetic expected shapes: native semantic footprints,
        # with source slots assigned by fixture row order, not building type.
        for slot, (kind, owner, xx, yy) in enumerate(rows, 1):
            extent = 7 if kind in (40, 55) else 2 if kind == 10 else 1
            if kind not in (40, 55, 71, 73, 72, 10):
                continue
            for dy in range(extent):
                for dx in range(extent):
                    maintained.Keep300Tests.set_word(result, 1012, xx + dx, yy + dy, slot)
        return result

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / "source.map"

    def write(self, *, records=None, layers=None, version=201, size=300,
              mismatch=False, extra_state=None, role=(3, 1)):
        records = self.bundle() if records is None else records
        layers = self.layers(records) if layers is None else layers
        raw = self.role(source_map(records, version=version, size=size,
            mismatch=mismatch, extra_state=extra_state, layers=layers), role)
        self.source.write_bytes(raw)
        return raw

    def plan(self, **options):
        raw = self.write(**options)
        result = keep.plan_legacy_keep300(self.source)
        self.assertEqual(self.source.read_bytes(), raw)
        self.assertEqual(list(self.root.iterdir()), [self.source])
        return result

    def test_explicit_source_plan_contains_complete_semantics_and_no_conversion_claim(self):
        plan = self.plan()
        self.assertTrue(plan["plan_available"])
        self.assertEqual((plan["source_version"], plan["active_size"]), (201, 300))
        self.assertEqual((plan["accounted_keep_footprint_cells"], plan["accounted_keep_platform_cells"]), (117, 25))
        self.assertEqual(len(plan["keep_footprint_observations"]), 117)
        self.assertEqual(plan["recognized_woodcutters"], [])
        self.assertEqual(plan["recognized_stonewalls"], [])
        self.assertEqual(plan["source_keep_anchor"], [215, 176])
        self.assertEqual(plan["target_keep_anchor"], [415, 376])
        action, = plan["native_operations"]
        self.assertEqual((action["mapper"], action["player"], action["native_x"], action["native_y"]), (60, 1, 418, 379))
        self.assertEqual(action["mouse_states"], [1, 2, 2, 3])
        self.assertTrue(action["guarded_editor_tick_after_each"])
        for key in ("all_placements_accounted", "full_conversion_verified", "gameplay_verified",
                    "runtime_readiness_checked", "output_written"):
            self.assertFalse(plan[key])
        observed = {(row["source_x"], row["source_y"]): row["reference"] for row in plan["keep_footprint_observations"]}
        self.assertEqual(observed[215, 176], {"type": 40, "owner": 1, "x": 215, "y": 176})
        self.assertEqual(observed[215, 184], {"type": 55, "owner": 1, "x": 215, "y": 184})
        self.assertNotIn((224, 180), observed)  # Platform's zero-reference cross.

    def test_relocated_source_slots_and_asymmetric_anchor_preserve_semantic_identities(self):
        rows = list(reversed(self.bundle()))
        layers = self.layers(rows)
        # Reordering goods records also changes their platform references.
        by_identity = {(k, o, x, y): slot for slot, (k, o, x, y) in enumerate(rows, 1)}
        for observation in maintained.Keep300Tests.PROFILE:
            dx, dy, _, _, _, old_reference, _, _ = observation
            if old_reference:
                maintained.Keep300Tests.set_word(layers, 1012, 215 + dx, 176 + dy,
                                      by_identity[self.bundle()[old_reference - 1]])
        plan = self.plan(records=rows, layers=layers)
        self.assertTrue(plan["plan_available"])
        self.assertEqual(plan["accounted_keep_footprint_cells"], 117)
        rows = self.bundle(170, 230)
        self.assertTrue(self.plan(records=rows, layers=self.layers(rows, 170, 230))["plan_available"])

    def test_legacy_version_size_and_invasion_role_are_explicit(self):
        for options in ({"version": 202}, {"size": 400}, {"role": (3, 0)}, {"role": (1, 1)}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.plan(**options)
        with self.assertRaises(ValueError):
            keep._plan_buildings(self.root / "missing.map", active_size=400, _source_version=201)
        for value in (True, 201.0, 200, 203):
            with self.subTest(version=value), self.assertRaises(ValueError):
                keep._plan_buildings(self.root / "missing.map", active_size=300, _source_version=value)

    def test_old_default_remains_v202_building_only_and_does_not_admit_v201(self):
        self.write(version=202, size=400)
        plan = keep.plan_keep(self.source)
        self.assertTrue(plan["plan_available"])
        self.assertEqual(plan["source_version"], 202)
        self.assertNotIn("active_size", plan)
        self.assertNotIn("keep_footprint_observations", plan)
        self.write()
        with self.assertRaises(ValueError):
            keep.plan_keep(self.source)

    def test_extra_missing_duplicate_wrong_owner_or_lifecycle_buildings_refuse(self):
        cases = (self.bundle()[:-1], self.bundle() + [(3, 1, 191, 211)],
                 self.bundle() + [self.bundle()[1]], [(k, 2, x, y) for k, _, x, y in self.bundle()])
        for rows in cases:
            with self.subTest(rows=rows):
                result = self.plan(records=rows)
                self.assertFalse(result["plan_available"])
                self.assertEqual(result["native_operations"], [])
        result = self.plan(extra_state=1)
        self.assertFalse(result["plan_available"])
        self.assertEqual(result["native_operations"], [])

    def test_building_mirror_and_each_selected_crc_are_not_bypassed(self):
        with self.assertRaises(ValueError):
            self.plan(mismatch=True)
        original = self.write()
        with SectionReader(self.source) as reader:
            offsets = {row.section_id: row.absolute_offset for row in reader.sections}
        for section in (1013, 2013, 1003, 1005, 1006, 1012, 1037, 1043):
            raw = bytearray(original)
            raw[offsets[section] + 8] ^= 1
            self.source.write_bytes(raw)
            with self.subTest(section=section), self.assertRaises(ValueError):
                keep.plan_legacy_keep300(self.source)

    def test_full_reference_shape_rejects_missing_extra_dangling_and_wrong_semantics(self):
        for x, y, value in ((215, 176, 0), (214, 176, 1), (215, 176, 2000), (215, 176, 5), (199, 0, 1)):
            layers = self.layers()
            maintained.Keep300Tests.set_word(layers, 1012, x, y, value)
            with self.subTest(cell=(x, y, value)):
                plan = self.plan(layers=layers)
                self.assertFalse(plan["plan_available"])
                self.assertEqual(plan["native_operations"], [])
        layers = self.layers()
        maintained.Keep300Tests.set_word(layers, 1012, 215, 176, 0)
        maintained.Keep300Tests.set_word(layers, 1012, 214, 176, 1)  # Still117, wrong relative geometry.
        self.assertFalse(self.plan(layers=layers)["plan_available"])

    def test_platform_fields_are_strict_but_channel_is_observed_not_guessed(self):
        for section, value in ((1003, 1283), (1005, 19), (1012, 7), (1037, 0), (1043, 1)):
            layers = self.layers()
            maintained.Keep300Tests.set_word(layers, section, 222, 178, value)
            with self.subTest(section=section):
                self.assertFalse(self.plan(layers=layers)["plan_available"])
        layers = self.layers()
        maintained.Keep300Tests.set_word(layers, 1006, 226, 178, 10)
        plan = self.plan(layers=layers)
        self.assertTrue(plan["plan_available"])
        self.assertEqual(next(row for row in plan["keep_platform_observations"]
                              if (row["source_x"], row["source_y"]) == (226, 178))["channel1006"], 10)

    def test_global_untransported_terrain_and_source_units_remain_partial(self):
        layers = self.layers()
        for x, word in ((195, 0x100000), (196, 0x200000), (197, 0x80), (198, 0x100)):
            maintained.Keep300Tests.set_word(layers, 1003, x, 100, word)
        layers[1010] = bytearray(80400 * 2)
        layers[1026] = bytearray(80400 * 2)
        struct.pack_into("<H", layers[1010], 123 * 2, 12)
        struct.pack_into("<H", layers[1026], 124 * 2, 8)
        plan = self.plan(layers=layers)
        self.assertTrue(plan["plan_available"])
        self.assertFalse(plan["all_placements_accounted"])
        self.assertIn("source troops", plan["unchecked_placement_categories"])

    def target(self, plan):
        values, records = maintained.Keep300Tests.target_fixture(plan)
        values = {key: bytearray(raw) for key, raw in values.items()}
        slots = (105, 11, 90, 32, 77, 54, 14, 88, 6)
        identities = {tuple(row[key] for key in ("type", "owner", "x", "y")): slot
                      for slot, row in zip(slots, plan["expected_target_buildings"], strict=True)}
        for row in plan["keep_footprint_observations"]:
            ref = row["reference"]
            key = (ref["type"], ref["owner"], ref["x"] + 200, ref["y"] + 200)
            maintained.Keep300Tests.set_word(values, 3012, row["source_x"] + 200, row["source_y"] + 200,
                                  identities[key], target=True)
        return {key: bytes(raw) for key, raw in values.items()}, records

    def test_actual_target_reader_resolves_relocated_native_slots_and_full117(self):
        plan = self.plan()
        values, records = self.target(plan)
        self.assertIsNone(keep._check_keep_footprint300_layers(values[3012], records, plan))
        target = self.root / "target.map"
        raw = maintained.Keep300Tests.make_target(values, records)
        target.write_bytes(raw)
        self.assertIsNone(keep.check_keep_footprint300(target, plan))
        self.assertEqual(target.read_bytes(), raw)

    def test_target_complete_references_reject_extra_missing_dangling_and_wrong_building(self):
        plan = self.plan()
        values, records = self.target(plan)
        for x, y, slot in ((415, 376, 0), (414, 376, 105), (415, 376, 3999), (415, 376, 77)):
            changed = {3012: bytearray(values[3012])}
            maintained.Keep300Tests.set_word(changed, 3012, x, y, slot, target=True)
            with self.subTest(cell=(x, y, slot)), self.assertRaises(ValueError):
                keep._check_keep_footprint300_layers(bytes(changed[3012]), records, plan)
        changed = bytearray(records)
        struct.pack_into("<H", changed, 105 * 812 + 0xD6, 2)
        with self.assertRaises(ValueError):
            keep._check_keep_footprint300_layers(values[3012], bytes(changed), plan)

    def test_target_observation_contract_extent_platform_and_crc_fail_closed(self):
        plan = self.plan()
        values, records = self.target(plan)
        for change in ("duplicate", "foreign", "bool", "missing"):
            forged = copy.deepcopy(plan)
            if change == "duplicate": forged["keep_footprint_observations"][1] = forged["keep_footprint_observations"][0]
            if change == "foreign": forged["keep_footprint_observations"][0]["reference"]["owner"] = 2
            if change == "bool": forged["keep_footprint_observations"][0]["source_x"] = True
            if change == "missing": forged["keep_footprint_observations"].pop()
            with self.subTest(change=change), self.assertRaises(ValueError):
                keep._check_keep_footprint300_layers(values[3012], records, forged)
        with self.assertRaises(ValueError):
            keep._check_keep_footprint300_layers(values[3012][:-2], records, plan)
        target = self.root / "target.map"
        changed = dict(values)
        changed[3006] = bytearray(values[3006])
        maintained.Keep300Tests.set_word(changed, 3006, 426, 378, 10, target=True)
        changed[3006] = bytes(changed[3006])
        target.write_bytes(maintained.Keep300Tests.make_target(changed, records))
        with self.assertRaises(ValueError):
            keep.check_keep_footprint300(target, plan)


if __name__ == "__main__":
    unittest.main()
