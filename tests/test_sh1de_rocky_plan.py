"""Scalar Rocky10 regressions; no commercial maps or native code are loaded.

The 3x3 values are the retained dry8 native control, not a guessed rocky rule.
Original generated map envelopes exercise existing CRC/extent readers. They do
not add native composition coverage, especially for the without-stone variant.
"""
from dataclasses import FrozenInstanceError, replace
from hashlib import sha256
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_rocky_plan as rocky
import sh1de_map_inventory as inventory
import test_sh1de_sea_plan as fixture
from test_sh1de_river_plan import frame_bytes
from test_sh1de_height_transfer import section
from test_shcde_map_rewrite import changed

POINT = (173, 233)
PROFILE = {
    1003: (32768, 32768, 32768, 32768, 0x8080, 32768, 32768, 32768, 32768),
    1005: (8,) * 9, 1045: (8,) * 9, 1006: (0,) * 9,
    1007: (16, 16, 16, 16, 0x810, 16, 16, 16, 16),
    1030: (247, 239, 223, 251, 0, 191, 253, 254, 127), 1037: (0,) * 9,
}


def layers(*, target=False, stone=True):
    values = fixture.layers(target=target)
    shift = 200 if target else 0
    for identity, row in PROFILE.items():
        for index, value in enumerate(row):
            xy = (POINT[0] + shift + index % 3 - 1, POINT[1] + shift + index // 3 - 1)
            fixture.put(values, identity, xy, value, target=target)
    if stone:
        # STONES11 is a disjoint visual64, not another physical0x80 or operation.
        fixture.put(values, 1037, (POINT[0] + shift + 10, POINT[1] + shift), 64, target=target)
    return values


def numeric_plan():
    x, y = POINT
    cells = ((x, y, fixture.ordinal(x, y, 400)),)
    target = ((x + 200, y + 200, fixture.ordinal(x + 200, y + 200, 800)),)
    points = tuple((x + dx, y + dy) for dy in range(-1, 2) for dx in range(-1, 2))
    observations = tuple((identity, fixture.WIDTHS[identity], values) for identity, values in PROFILE.items())
    return rocky.RockyPlan((1, 2, 3, 4), (5, 6, 7, 8), cells, target, points, observations)


class RockyPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source_bytes = frame_bytes(layers())
        cls.template_bytes = frame_bytes(fixture.layers(target=True), target=True)
        cls.saved_bytes = frame_bytes(layers(target=True), target=True)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source, self.target = self.root / "source.map", self.root / "target.map"
        self.source.write_bytes(self.source_bytes)
        self.target.write_bytes(self.template_bytes)
        # A pure plan/check must never activate a native loader, even on Windows.
        loader = patch("ctypes.WinDLL", create=True, side_effect=AssertionError("Unexpected native load"))
        loader.start()
        self.addCleanup(loader.stop)

    def test_exact_observations_and_fresh_immutable_semantic_receipt(self):
        plan = numeric_plan()
        self.assertEqual(plan.source_cells, ((173, 233, 52484),))
        self.assertEqual(plan.target_cells, ((373, 433, fixture.ordinal(373, 433, 800)),))
        self.assertEqual(plan.expected_target_observations, plan.observations)
        receipt = plan.as_dict()
        self.assertEqual((receipt["kind"], receipt["mapper"]), ("flat_rocky10", 10))
        self.assertNotIn("source_signature", receipt)
        self.assertNotIn("target_signature", receipt)
        hashes = {str(identity): sha256(b"".join(value.to_bytes(width, "little") for value in values)).hexdigest()
                  for identity, width, values in plan.observations}
        self.assertEqual(receipt["comparison"]["source_fields_sha256"], hashes)
        receipt["source"][0]["x"] = -1
        self.assertEqual(plan.as_dict()["source"][0]["x"], 173)
        with self.assertRaises(FrozenInstanceError):
            plan.observations = ()
        for fields in ({"source_signature": [1, 2, 3, 4]}, {"target_signature": (1, 2, -1, 4)},
                       {"comparison_cells": list(plan.comparison_cells)}, {"observations": plan.observations[:-1]},
                       {"target_cells": ((374, 433, fixture.ordinal(374, 433, 800)),)},
                       {"source_cells": ((199, 4, fixture.ordinal(199, 4, 400)),)}):
            with self.subTest(fields=tuple(fields)), self.assertRaises(ValueError):
                replace(plan, **fields)
        for row_index, (identity, width, values) in enumerate(plan.observations):
            rows = list(plan.observations)
            rows[row_index] = (identity, width, values[:4] + (values[4] ^ 1,) + values[5:])
            with self.subTest(field=identity), self.assertRaises(ValueError):
                replace(plan, observations=tuple(rows))
        rows = list(plan.observations)
        rows[0] = (1003, True, rows[0][2])
        with self.assertRaises(ValueError):
            replace(plan, observations=tuple(rows))

    def test_public_readers_bind_original_headers_and_exact_saved_and_reopened_stencil(self):
        plan = rocky.prepare_rocky(self.source, self.target)
        self.assertEqual(plan.as_dict(), numeric_plan().as_dict())
        self.assertEqual(plan.source_signature, inventory.signature(self.source.lstat()))
        self.assertEqual(plan.target_signature, inventory.signature(self.target.lstat()))
        saved, reopened = self.root / "saved.map", self.root / "reopened.map"
        for path in (saved, reopened):
            path.write_bytes(self.saved_bytes)
            self.assertIsNone(rocky.check_rocky_profile(path, plan))
            self.assertEqual(path.read_bytes(), self.saved_bytes)
        self.assertEqual(self.source.read_bytes(), self.source_bytes)
        self.assertEqual(self.target.read_bytes(), self.template_bytes)
        with self.assertRaises(ValueError):
            rocky.check_rocky_profile(saved, plan.as_dict())
        self.assertEqual(set(self.root.iterdir()), {self.source, self.target, saved, reopened})

    def test_independent_stone_has_no_operation_or_false_physical_classification(self):
        with_stone = rocky.prepare_rocky(self.source, self.target)
        without = frame_bytes(layers(stone=False))
        self.source.write_bytes(without)
        # Feature equivalence only: the closed native keep composition had stone.
        self.assertEqual(rocky.prepare_rocky(self.source, self.target).as_dict(), with_stone.as_dict())
        self.source.write_bytes(frame_bytes(fixture.layers()))
        self.assertIsNone(rocky.prepare_rocky(self.source, self.target))
        stone_only = fixture.layers()
        fixture.put(stone_only, 1037, (183, 233), 64)
        self.source.write_bytes(frame_bytes(stone_only))
        self.assertIsNone(rocky.prepare_rocky(self.source, self.target))

    def test_whole_source_mixed_multiple_and_combined_words_refuse(self):
        for xy, word in ((POINT, 0x80), (POINT, 0x8081), (POINT, 0x108080),
                         ((183, 233), 0x8080), ((50, 200), 1), ((50, 200), 0x100000),
                         ((50, 200), 0x80000)):
            values = layers()
            fixture.put(values, 1003, xy, word)
            before = frame_bytes(values)
            self.source.write_bytes(before)
            with self.subTest(xy=xy, word=word), self.assertRaises(ValueError):
                rocky.prepare_rocky(self.source, self.target)
            self.assertEqual(self.source.read_bytes(), before)

    def test_every_final_field_and_halo_value_matches_without_normalization(self):
        plan = numeric_plan()
        original = {identity: bytes(data) for identity, data in layers(target=True).items()}
        self.assertIsNone(rocky._check_expected(original, plan))
        for identity, width, values in plan.observations:
            for at in (0, 4, 8):
                data = bytearray(original[identity])
                x, y = plan.comparison_cells[at]
                index = fixture.ordinal(x + 200, y + 200, 800)
                struct.pack_into(fixture.FORMATS[width], data, index * width, values[at] ^ 1)
                invalid = dict(original)
                invalid[identity] = bytes(data)
                with self.subTest(field=identity, index=at), self.assertRaises(ValueError):
                    rocky._check_expected(invalid, plan)
        # No claim about unrelated outside-halo scalar changes is hidden here.
        unrelated = dict(original)
        visual = bytearray(unrelated[1037])
        fixture.put({1037: visual}, 1037, (383, 433), 0, target=True)
        unrelated[1037] = bytes(visual)
        self.assertIsNone(rocky._check_expected(unrelated, plan))

    def test_occupancy_and_non_dry_target_refuse(self):
        for target, identity in ((False, 1004), (False, 1012), (True, 1004), (True, 1012)):
            values = fixture.layers(target=True) if target else layers()
            point = (381, 441) if target else (181, 241)  # Far corner of the required17x17.
            fixture.put(values, identity, point, 1, target=target)
            (self.target if target else self.source).write_bytes(frame_bytes(values, target=target))
            with self.subTest(target=target, field=identity), self.assertRaises(ValueError):
                rocky.prepare_rocky(self.source, self.target)
            self.source.write_bytes(self.source_bytes)
            self.target.write_bytes(self.template_bytes)
        values = fixture.layers(target=True)
        fixture.put(values, 1005, (373, 433), 0, target=True)
        self.target.write_bytes(frame_bytes(values, target=True))
        with self.assertRaises(ValueError):
            rocky.prepare_rocky(self.source, self.target)

    def test_crc_extent_cross_size_and_changed_input_refuse(self):
        source_row = section(self.source_bytes, 1003, False)
        crc_at = source_row["absolute_offset"] + 8
        crc_bad = changed(self.source_bytes, crc_at, struct.unpack_from("<I", self.source_bytes, crc_at)[0] ^ 1)
        short = layers()
        short[1006] = short[1006][:-1]
        cases = ((False, crc_bad), (False, frame_bytes(short)),
                 (False, frame_bytes(layers(), active=300)),
                 (True, frame_bytes(fixture.layers(target=True), target=True, header_active=300)),
                 (True, frame_bytes(fixture.layers(target=True), target=True, active=300)))
        for target, data in cases:
            (self.target if target else self.source).write_bytes(data)
            with self.subTest(target=target, bytes=len(data)), self.assertRaises(ValueError):
                rocky.prepare_rocky(self.source, self.target)
            self.source.write_bytes(self.source_bytes)
            self.target.write_bytes(self.template_bytes)
        original = rocky.common.crusader.read_section
        changes = []
        def mutate(path, *args, **options):
            if not changes:
                changes.append(True)
                self.source.write_bytes(self.source_bytes + b"changed input")
            return original(path, *args, **options)
        with patch.object(rocky.common.crusader, "read_section", side_effect=mutate):
            with self.assertRaises(ValueError):
                rocky.prepare_rocky(self.source, self.target)
        self.assertEqual(changes, [True])


if __name__ == "__main__":
    unittest.main()
