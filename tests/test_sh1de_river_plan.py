"""Portable synthetic RiverPlan checks; no retained maps, native calls or paths.

The numeric rows reproduce the measured single/straight3/bent3 observations.
Constructor signatures are explicit test metadata, not file authority. Public
reader cases separately bind generated CRC-verified source/template files.
"""
from dataclasses import FrozenInstanceError, replace
from hashlib import sha256
from functools import lru_cache
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_river_plan as river
import sh1de_map_inventory as inventory
import test_sh1de_sea_plan as fixture
from test_sh1de_height_transfer import section, array_word
from test_shcde_map_rewrite import changed
from test_sh1de_map_payload import Writer


FIELDS = ((1003, 4), (1005, 1), (1045, 1), (1006, 1), (1007, 2), (1030, 1), (1037, 1))
PROFILES = {
    "single": {
        1003: (32768,32768,32768,32768,32768,32768,0,0,0,32768,32768,0,1048576,0,32768,
               32768,0,0,0,32768,32768,32768,32768,32768,32768),
        1005: (8,8,8,8,8,8,8,8,8,8,8,8,0,8,8,8,8,8,8,8,8,8,8,8,8),
        1045: (8,) * 25,
        1006: (0,0,0,0,0,0,8,8,0,0,0,8,0,0,0,0,0,0,0,0,0,0,0,0,0),
        1007: (16,16,16,16,16,16,19,18,16,16,16,17,0,16,16,16,16,16,16,16,16,16,16,16,16),
        1030: (255,255,255,255,255,255,247,239,223,255,255,251,0,191,255,
               255,253,254,127,255,255,255,255,255,255),
        1037: (0,) * 25,
    },
    "straight3": {
        1003: (32768,32768,32768,32768,32768,32768,32768,32768,0,0,0,0,0,32768,
               32768,0,1048576,1048576,1048576,0,32768,32768,0,0,0,0,0,32768,
               32768,32768,32768,32768,32768,32768,32768),
        1005: (8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,0,0,0,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8,8),
        1045: (8,) * 35,
        1006: (0,0,0,0,0,0,0,0,8,8,8,8,0,0,0,8,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0),
        1007: (16,16,16,16,16,16,16,16,19,18,18,18,16,16,16,17,0,0,0,16,16,
               16,16,16,16,16,16,16,16,16,16,16,16,16,16),
        1030: (255,255,255,255,255,255,255,255,247,231,199,207,223,255,
               255,251,0,0,0,191,255,255,253,252,124,126,127,255,255,255,255,255,255,255,255),
        1037: (0,) * 35,
    },
    "bent3": {
        1003: (32768, 32768, 32768, 32768, 32768, 32768, 32768, 0, 0, 0, 0, 32768, 32768, 0, 1048576, 1048576, 0, 32768, 32768, 0, 0, 1048576, 0, 32768, 32768, 32768, 0, 0, 0, 32768, 32768, 32768, 32768, 32768, 32768),
        1005: (8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 0, 0, 8, 8, 8, 8, 8, 0, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8),
        1045: (8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8),
        1006: (0, 0, 0, 0, 0, 0, 0, 8, 8, 8, 0, 0, 0, 8, 0, 0, 0, 0, 0, 0, 8, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
        1007: (16, 16, 16, 16, 16, 16, 16, 19, 18, 18, 16, 16, 16, 17, 0, 0, 16, 16, 16, 16, 17, 0, 16, 16, 16, 16, 16, 16, 16, 16, 16, 16, 16, 16, 16),
        1030: (255, 255, 255, 255, 255, 255, 255, 247, 231, 207, 223, 255, 255, 251, 0, 0, 159, 255, 255, 253, 248, 0, 63, 255, 255, 255, 253, 254, 127, 255, 255, 255, 255, 255, 255),
        1037: (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    },
}
NATIVE_LOGIC = {
    "single": (32768,32768,32768,32768,32768,32768,32768,32768,32768,32768,
               32768,32768,1048576,32768,32768,32768,32768,32768,32768,32768,
               32768,32768,32768,32768,32768),
    "straight3": (32768,32768,32768,32768,32768,32768,32768,32768,32768,32768,32768,32768,32768,32768,
                  32768,32768,1048576,1048576,1048576,32768,32768,32768,32768,32768,32768,32768,32768,32768,
                  32768,32768,32768,32768,32768,32768,32768),
    "bent3": (32768, 32768, 32768, 32768, 32768, 32768, 32768, 32768, 32768, 32768, 32768, 32768, 32768, 32768, 1048576, 1048576, 32768, 32768, 32768, 32768, 32768, 1048576, 32768, 32768, 32768, 32768, 32768, 32768, 32768, 32768, 32768, 32768, 32768, 32768, 32768),
}


def plan_for(shape, origin=(173, 233), *, source_signature=(1, 2, 3, 4), target_signature=(5, 6, 7, 8)):
    offsets = {"single": ((0, 0),), "straight3": ((0, 0), (1, 0), (2, 0)),
               "bent3": ((0, 0), (1, 0), (1, 1))}[shape]
    points = tuple((origin[0] + dx, origin[1] + dy) for dx, dy in offsets)
    cells = tuple((x, y, fixture.ordinal(x, y, 400)) for x, y in points)
    targets = tuple((x + 200, y + 200, fixture.ordinal(x + 200, y + 200, 800)) for x, y, _ in cells)
    coordinates = tuple(sorted({(x + dx, y + dy) for x, y in points
                                for dy in range(-2, 3) for dx in range(-2, 3)}, key=lambda p: (p[1], p[0])))
    observations = tuple((identity, width, PROFILES[shape][identity]) for identity, width in FIELDS)
    return river.RiverPlan(source_signature, target_signature, cells, targets, coordinates, observations)


def river_test_plan(shape="single", *, source_signature=(1, 2, 3, 4), target_signature=(5, 6, 7, 8)):
    """Cheap original numeric plan for measured river shapes at the off-keep origin.

    No files or game state are consulted; supplied signatures remain explicit
    fixture metadata rather than production authority or readiness.
    """
    return plan_for(shape, source_signature=source_signature, target_signature=target_signature)


def native_observations(plan):
    return tuple((identity, width, NATIVE_LOGIC[plan.shape] if identity == 1003 else PROFILES[plan.shape][identity])
                 for identity, width in FIELDS)


def frame_layers(plan, *, target=False):
    values = fixture.layers(target=target)
    observations = native_observations(plan) if target else plan.observations
    for identity, _, row in observations:
        for (x, y), value in zip(plan.comparison_cells, row):
            fixture.put(values, identity, (x + 200, y + 200) if target else (x, y), value, target=target)
    return values


def altered(plan, identity, coordinate, value):
    index = plan.comparison_cells.index(coordinate)
    result = []
    for sid, width, values in plan.observations:
        changed_values = list(values)
        if sid == identity:
            changed_values[index] = value
        result.append((sid, width, tuple(changed_values)))
    return tuple(result)


@lru_cache(maxsize=32)
def wrapped_words(data, width):
    """Package original fixture bytes as constant-word runs using the old Writer.

    This fixture encoder is not a tested production codec. A distance of the
    known field width compresses repeating UInt16/UInt32 words as well as bytes;
    every public-reader case still verifies its decoded bytes/CRC independently.
    """
    writer = Writer()
    position = 0
    while position + width <= len(data):
        word = data[position:position + width]
        end = position + width
        while end + width <= len(data) and data[end:end + width] == word:
            end += width
        for value in word:
            writer.literal(value)
        remaining = end - position - width
        while remaining:
            count = min(518, remaining)
            if count == 1:
                writer.literal(data[end - remaining])
            else:
                writer.match(count, distance=width)
            remaining -= count
        position = end
    for value in data[position:]:
        writer.literal(value)
    encoded = writer.finish()
    return struct.pack("<III", len(data), len(encoded), zlib.crc32(data) & 0xFFFFFFFF) + encoded


def frame_bytes(values, *, target=False, version=None, active=400, header_active=400):
    """Reuse the original directory builders with small word-run payloads."""
    encoded = [(identity, bytes(data), wrapped_words(bytes(data), fixture.WIDTHS[identity]))
               for identity, data in values.items()]
    if not target:
        entries = [(1050, 0, 4, struct.pack("<I", active))]
        entries.extend((identity, 1, len(data), stored) for identity, data, stored in encoded)
        return fixture.source_fixture(version=202 if version is None else version,
                                      entries=entries, tail=b"river source tail")[0]
    entries = [(1050, 0, struct.pack("<I", active))]
    entries.extend((identity + 2000, 0, stored) for identity, _, stored in encoded)
    result, directory = fixture.target_fixture(entries=entries,
        sixth=bytes(80) + struct.pack("<I", header_active), tail=b"river target tail")
    result = bytearray(result)
    for index, (_, data, _) in enumerate(encoded, 1):
        struct.pack_into("<I", result, directory + 32 + index * 4, len(data))
        struct.pack_into("<I", result, directory + 32 + (3 * 200 + index) * 4, 1)
    if version is not None:
        struct.pack_into("<I", result, directory + 12, version)
    return bytes(result)

class RiverPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plans = {shape: plan_for(shape) for shape in PROFILES}
        cls.source_bytes = {shape: frame_bytes(frame_layers(plan)) for shape, plan in cls.plans.items()}
        cls.template_bytes = frame_bytes(fixture.layers(target=True), target=True)
        cls.saved_bytes = {shape: frame_bytes(frame_layers(plan, target=True), target=True)
                           for shape, plan in cls.plans.items()}

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source, self.template = self.root / "source.map", self.root / "template.map"
        self.source.write_bytes(self.source_bytes["single"])
        self.template.write_bytes(self.template_bytes)

    def test_both_numeric_shapes_allow_only_the_eight_or_twelve_physical_substitutions(self):
        expected_effects = {
            "single": {1003: 9, 1005: 1, 1045: 0, 1006: 3, 1007: 4, 1030: 9, 1037: 0},
            "straight3": {1003: 15, 1005: 3, 1045: 0, 1006: 5, 1007: 8, 1030: 15, 1037: 0},
            "bent3": {1003: 15, 1005: 3, 1045: 0, 1006: 5, 1007: 8, 1030: 15, 1037: 0}}
        for shape, plan in self.plans.items():
            with self.subTest(shape=shape):
                self.assertEqual(plan.shape, shape)
                self.assertEqual(len(plan.comparison_cells), 25 if shape == "single" else 35)
                self.assertEqual(len(plan.normalization_coordinates), 8 if shape == "single" else 12)
                self.assertEqual(plan.expected_target_observations, native_observations(plan))
                self.assertEqual({identity: len(cells) for identity, cells in plan.effect_cells}, expected_effects[shape])
                for source, target in zip(plan.observations, plan.expected_target_observations):
                    if source[0] != 1003:
                        self.assertEqual(source, target)
                    else:
                        differences = [(xy, a, b) for xy, a, b in zip(plan.comparison_cells, source[2], target[2]) if a != b]
                        self.assertEqual(tuple(xy for xy, _, _ in differences), plan.normalization_coordinates)
                        self.assertTrue(all((a, b) == (0, 32768) for _, a, b in differences))
                immutable = {identity: bytes(data) for identity, data in frame_layers(plan, target=True).items()}
                self.assertIsNone(river._check_expected(immutable, plan))

    def test_frozen_semantic_receipt_hashes_unsigned_fields_without_file_authority(self):
        plan = self.plans["straight3"]
        receipt = plan.as_dict()
        self.assertEqual((receipt["kind"], receipt["mapper"], receipt["shape"]), ("river14", 14, "straight3"))
        self.assertNotIn("source_signature", receipt)
        self.assertNotIn("target_signature", receipt)
        formats = {1: "<B", 2: "<H", 4: "<I"}
        hashes = {str(identity): sha256(b"".join(struct.pack(formats[width], value) for value in values)).hexdigest()
                  for identity, width, values in plan.observations}
        self.assertEqual(receipt["comparison"]["source_fields_sha256"], hashes)
        self.assertEqual(receipt["target_logic"]["rule"], "qualified_nonriver_halo_0_to_land32768")
        self.assertEqual(len(receipt["target_logic"]["source_coordinates"]), 12)
        receipt["source"][0]["x"] = -1
        self.assertNotEqual(plan.as_dict()["source"][0]["x"], -1)
        with self.assertRaises(FrozenInstanceError):
            plan.observations = ()
        for fields in ({"source_signature": list(plan.source_signature)},
                       {"target_signature": (5, 6, -1, 8)},
                       {"comparison_cells": list(plan.comparison_cells)},
                       {"observations": plan.observations[:-1]},
                       {"observations": plan.observations[:1] + ((1005, True, plan.observations[1][2]),) + plan.observations[2:]}):
            with self.subTest(field=tuple(fields)), self.assertRaises(ValueError):
                replace(plan, **fields)

    def test_translation_retains_values_and_uses_the_fixed_plus_two_hundred_geometry(self):
        # Translation is index/contract support, not native proof at every origin.
        for shape in PROFILES:
            plan = plan_for(shape, origin=(218, 179))
            with self.subTest(shape=shape):
                self.assertEqual(plan.source_cells[0], (218, 179, 32418))
                self.assertEqual(plan.target_cells[0], (418, 379, 144418))
                self.assertTrue(all((tx, ty) == (sx + 200, sy + 200)
                                    for (sx, sy, _), (tx, ty, _) in zip(plan.source_cells, plan.target_cells)))
                self.assertEqual(plan.observations, self.plans[shape].observations)
                self.assertEqual(plan.expected_target_observations, native_observations(plan))
                self.assertIsNone(river._check_expected({key: bytes(data) for key, data in frame_layers(plan, target=True).items()}, plan))

    def test_wrong_shapes_and_global_mixed_or_combined_features_refuse(self):
        plan = self.plans["straight3"]
        variants = (((173,233),(174,233)), ((173,233),(173,234),(173,235)),
                    ((173,233),(174,233),(173,234)), ((173,233),(175,233),(177,233)))
        for points in variants:
            cells = tuple((x, y, fixture.ordinal(x, y, 400)) for x, y in points)
            # Check classification itself: stale target geometry must not make
            # an accidentally admitted rotation look like a genuine refusal.
            with self.subTest(classification=points), self.assertRaises(ValueError):
                river._shape(cells)
            with self.subTest(points=points), self.assertRaises(ValueError):
                replace(plan, source_cells=cells)
        with self.assertRaises(ValueError):
            replace(plan, source_cells=tuple(reversed(plan.source_cells)))
        for point, word in (((50,200), 1), ((50,200), 0x8080), ((173,233), 0x108000)):
            values = frame_layers(self.plans["single"])
            fixture.put(values, 1003, point, word)
            before = frame_bytes(values)
            self.source.write_bytes(before)
            with self.subTest(point=point, word=word), self.assertRaises(ValueError):
                river.prepare_river(self.source, self.template)
            self.assertEqual(self.source.read_bytes(), before)
        self.source.write_bytes(frame_bytes(fixture.layers()))
        self.assertIsNone(river.prepare_river(self.source, self.template))

    def test_source_core_domains_and_captured_path_values_are_not_guessed_or_ignored(self):
        plan = self.plans["single"]
        center, halo = plan.source_cells[0][:2], plan.normalization_coordinates[0]
        exterior = plan.comparison_cells[0]
        variants = ((1003, center, 0x108000), (1003, halo, 32768), (1003, exterior, 0),
                    (1005, center, 8), (1045, center, 0), (1037, center, 16),
                    (1006, center, 8), (1007, center, 16), (1030, center, 255),
                    (1006, halo, 9), (1007, halo, 20), (1030, halo, 255))
        for identity, point, value in variants:
            with self.subTest(field=identity, point=point), self.assertRaises(ValueError):
                replace(plan, observations=altered(plan, identity, point, value))
        index = plan.comparison_cells.index(halo)
        old = next(values[index] for identity, _, values in plan.observations if identity == 1030)
        changed_plan = replace(plan, observations=altered(plan, 1030, halo, old ^ 1))
        self.assertNotEqual(changed_plan.as_dict(), plan.as_dict())
        with self.assertRaises(ValueError):
            river._check_expected({key: bytes(data) for key, data in frame_layers(plan, target=True).items()}, changed_plan)

    def test_every_target_family_and_extra_halo_logic_bit_must_match_exactly(self):
        for shape, plan in self.plans.items():
            original = {key: bytes(data) for key, data in frame_layers(plan, target=True).items()}
            x, y = plan.comparison_cells[0]
            at = fixture.ordinal(x + 200, y + 200, 800)
            for identity, width in FIELDS:
                data = bytearray(original[identity])
                old = int.from_bytes(data[at * width:(at + 1) * width], "little")
                data[at * width:(at + 1) * width] = (old ^ 1).to_bytes(width, "little")
                candidate = dict(original)
                candidate[identity] = bytes(data)
                with self.subTest(shape=shape, field=identity), self.assertRaises(ValueError):
                    river._check_expected(candidate, plan)
            hx, hy = plan.normalization_coordinates[0]
            halo = fixture.ordinal(hx + 200, hy + 200, 800)
            for word in (0, 32768 | 1, 32768 | 128, 32768 | 0x80000):
                data = bytearray(original[1003])
                struct.pack_into("<I", data, halo * 4, word)
                candidate = dict(original)
                candidate[1003] = bytes(data)
                with self.subTest(shape=shape, word=word), self.assertRaises(ValueError):
                    river._check_expected(candidate, plan)

    def test_public_prepare_reads_real_frames_and_refuses_height_only_prestate(self):
        staged = self.root / "staged.map"
        staged.write_bytes(self.template_bytes)
        with patch("ctypes.WinDLL", create=True, side_effect=AssertionError("Unexpected native load")):
            for shape, expected in self.plans.items():
                self.source.write_bytes(self.source_bytes[shape])
                plan = river.prepare_river(self.source, self.template)
                reset = river.prepare_river(self.source, staged)
                self.assertEqual(plan.as_dict(), expected.as_dict())
                self.assertEqual(reset.as_dict(), plan.as_dict())
                self.assertEqual(plan.source_signature, inventory.signature(self.source.lstat()))
                self.assertEqual(plan.target_signature, inventory.signature(self.template.lstat()))
                self.assertEqual(reset.source_signature, plan.source_signature)
                self.assertNotEqual(reset.target_signature, plan.target_signature)
                values = fixture.layers(target=True)
                for x, y, _ in plan.target_cells:
                    fixture.put(values, 1005, (x, y), 0, target=True)
                height_only = frame_bytes(values, target=True)
                staged.write_bytes(height_only)
                with self.assertRaises(ValueError):
                    river.prepare_river(self.source, staged)
                self.assertEqual(staged.read_bytes(), height_only)
                staged.write_bytes(self.template_bytes)
                self.assertEqual(self.source.read_bytes(), self.source_bytes[shape])
                self.assertEqual(self.template.read_bytes(), self.template_bytes)
        self.assertEqual(set(self.root.iterdir()), {self.source, self.template, staged})

    def test_saved_and_reopened_checker_accepts_exact_native_normalization_only(self):
        saved, reopened = self.root / "saved.map", self.root / "reopened.map"
        with patch("ctypes.WinDLL", create=True, side_effect=AssertionError("Unexpected native load")):
            for shape in PROFILES:
                self.source.write_bytes(self.source_bytes[shape])
                plan = river.prepare_river(self.source, self.template)
                saved.write_bytes(self.saved_bytes[shape])
                reopened.write_bytes(self.saved_bytes[shape])
                self.assertIsNone(river.check_river_profile(saved, plan))
                self.assertIsNone(river.check_river_profile(reopened, plan))
                self.assertEqual(saved.read_bytes(), self.saved_bytes[shape])
                self.assertEqual(reopened.read_bytes(), self.saved_bytes[shape])
                # Representative public refusal keeps source halo zeros instead
                # of the independently measured target-native land32768 values.
                invalid = frame_layers(plan, target=True)
                hx, hy = plan.normalization_coordinates[0]
                fixture.put(invalid, 1003, (hx + 200, hy + 200), 0, target=True)
                before = frame_bytes(invalid, target=True)
                reopened.write_bytes(before)
                with self.assertRaises(ValueError):
                    river.check_river_profile(reopened, plan)
                self.assertEqual(reopened.read_bytes(), before)
        with self.assertRaises(ValueError):
            river.check_river_profile(saved, self.plans["single"].as_dict())
        self.assertEqual(self.template.read_bytes(), self.template_bytes)

    def test_crc_extent_envelopes_bounds_occupancy_and_source_drift_refuse(self):
        plan = self.plans["single"]
        invalids = []
        for target, original, identity in ((False, self.source_bytes["single"], 1003),
                                            (True, self.template_bytes, 3012)):
            row = section(original, identity, target)
            at = row["absolute_offset"] + 8
            bad = changed(original, at, struct.unpack_from("<I", original, at)[0] ^ 1)
            invalids.append(("crc", target, bad))
        for target, identity in ((False, 1030), (True, 1007)):
            values = fixture.layers(target=True) if target else frame_layers(plan)
            values[identity] = values[identity][:-1]
            invalids.append(("extent", target, frame_bytes(values, target=target)))
        invalids.extend((
            ("source-version", False, frame_bytes(frame_layers(plan), version=201)),
            ("source-size", False, frame_bytes(frame_layers(plan), active=399)),
            ("target-version", True, frame_bytes(fixture.layers(target=True), target=True, version=235)),
            ("target-header", True, frame_bytes(fixture.layers(target=True), target=True, header_active=399)),
            ("source-missing", False, array_word(self.source_bytes["single"], 1012, 2, 8888)),
            ("target-missing", True, array_word(self.template_bytes, 3004, 2, 8888, True))))
        for name, target, data in invalids:
            self.source.write_bytes(self.source_bytes["single"] if target else data)
            self.template.write_bytes(data if target else self.template_bytes)
            with self.subTest(name=name), self.assertRaises(ValueError):
                river.prepare_river(self.source, self.template)
            self.assertEqual(self.source.read_bytes(), self.source_bytes["single"] if target else data)
            self.assertEqual(self.template.read_bytes(), data if target else self.template_bytes)
        for target in (False, True):
            values = fixture.layers(target=True) if target else frame_layers(plan)
            fixture.put(values, 1004, (381, 441) if target else (181, 241), 1, target=target)
            self.source.write_bytes(self.source_bytes["single"] if target else frame_bytes(values))
            self.template.write_bytes(frame_bytes(values, target=True) if target else self.template_bytes)
            with self.subTest(occupancy_target=target), self.assertRaises(ValueError):
                river.prepare_river(self.source, self.template)
        edge = ((199, 4, fixture.ordinal(199, 4, 400)),)
        with self.assertRaises(ValueError):
            replace(plan, source_cells=edge)
        self.source.write_bytes(self.source_bytes["single"])
        self.template.write_bytes(self.template_bytes)
        original = river.common.crusader.read_section
        mutations = []

        def mutate(path, *args, **options):
            if not mutations:
                mutations.append(True)
                self.source.write_bytes(self.source_bytes["single"] + b"concurrent source change")
            return original(path, *args, **options)

        with patch.object(river.common.crusader, "read_section", side_effect=mutate):
            with self.assertRaises(ValueError):
                river.prepare_river(self.source, self.template)
        self.assertEqual(mutations, [True])
        self.assertEqual(self.source.read_bytes(), self.source_bytes["single"] + b"concurrent source change")
        self.assertEqual(self.template.read_bytes(), self.template_bytes)
        self.assertEqual(set(self.root.iterdir()), {self.source, self.template})


if __name__ == "__main__":
    unittest.main()
