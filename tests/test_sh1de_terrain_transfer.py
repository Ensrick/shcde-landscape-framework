"""Synthetic fixed-scope terrain transfer checks; no game assets or live proof.

Only native-witnessed raw source words 0, 2, 16 and 64 are admitted. These checks
establish neither general material equivalence nor whole-map conversion.
"""
from hashlib import sha256
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_height_transfer as height
import sh1de_terrain_transfer as terrain
from sh1de_terrain_transfer import (PhysicalTerrainAdmissionError, inspect_physical_terrain,
                                   require_physical_terrain_admission)
import sh1de_map_inventory as inventory
import shcde_map_rewrite as rewrite
from test_sh1de_height_transfer import layout, section, array_word, row_width
from test_sh1de_map_inventory import fixture as source_fixture
from test_sh1de_map_payload import compressed
from sh1de_map_payload import SectionReader
from test_shcde_map_rewrite import fixture as target_fixture, changed
from test_sh1de_river_plan import frame_bytes


SOURCE_CELLS = 80400
TARGET_CELLS = 320800


class TerrainTransferTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.values = bytes((0, 2, 16, 64)) * (SOURCE_CELLS // 4)
        cls.target_values = bytes((i * 13 + 97) & 255 for i in range(TARGET_CELLS))
        cls.source_height = b"\x0a" * SOURCE_CELLS
        cls.source_default = b"\x08" * SOURCE_CELLS
        cls.target_height = b"\x08" * TARGET_CELLS
        cls.target_default = b"\x09" * TARGET_CELLS
        cls.source_others = [compressed(1005, cls.source_height),
                             compressed(1045, cls.source_default),
                             (1003, 0, 8, b"physical"),
                             (1999, 0, 6, b"opaque")]
        cls.source_bytes = cls.source_map(cls.values)
        cls.target_bytes = cls.target_map(cls.target_values)

    @classmethod
    def source_map(cls, values, *, flag=1):
        layer = compressed(1037, values) if flag else (1037, 0, len(values), values)
        return source_fixture(version=202, entries=[
            (1050, 0, 4, struct.pack("<I", 400)), layer, *cls.source_others],
            tail=b"source trailing bytes")[0]

    @classmethod
    def target_map(cls, values, *, flag=1):
        # Unselected rows are opaque preservation sentinels, not schema claims.
        return target_fixture(entries=[
            (1050, 0, struct.pack("<I", 400)), (3037, flag, values),
            (3003, 0, b"physical logic sentinel"),
            (3001, 0, b"graphics sentinel"),
            (3005, 1, cls.target_height), (3045, 1, cls.target_default),
            (3026, 0, b"entity sentinel"), (1126, 0, b"event sentinel"),
            (3999, 1, b"compressed opaque sentinel")],
            sixth=bytes(80) + struct.pack("<I", 400) + b"header extension",
            tail=b"target trailing bytes")[0]

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / "source.map"
        self.template = self.root / "template.map"
        self.output = self.root / "output.map"
        self.source.write_bytes(self.source_bytes)
        self.template.write_bytes(self.target_bytes)

    def unchanged(self, source=None, target=None):
        self.assertEqual(self.source.read_bytes(), self.source_bytes if source is None else source)
        self.assertEqual(self.template.read_bytes(), self.target_bytes if target is None else target)
        self.assertEqual(list(self.root.rglob(".shc-rewrite-*")), [])

    def refuse(self, source=None, target=None, **options):
        source = self.source_bytes if source is None else source
        target = self.target_bytes if target is None else target
        self.source.write_bytes(source)
        self.template.write_bytes(target)
        with self.assertRaises((ValueError, OSError)):
            terrain.transfer_terrain(self.source, self.template, self.output, **options)
        self.assertFalse(self.output.exists())
        self.unchanged(source, target)

    def test_admitted_words_markers_reversible_rows_and_outer_cells(self):
        result = terrain.convert_terrain_layer(self.values, self.target_values)
        self.assertIsInstance(result, bytes)
        self.assertEqual(len(result), TARGET_CELLS)
        source_cursor = target_cursor = outer = 0
        cropped = bytearray()
        for row in range(800):
            width = row_width(800, row)
            old = self.target_values[target_cursor:target_cursor + width]
            new = result[target_cursor:target_cursor + width]
            if 200 <= row < 600:
                count = row_width(400, row - 200)
                self.assertEqual(new[200:-200], self.values[source_cursor:source_cursor + count])
                self.assertEqual(new[:200], old[:200])
                self.assertEqual(new[-200:], old[-200:])
                cropped.extend(new[200:-200])
                source_cursor += count
                outer += 400
            else:
                self.assertEqual(new, old)
                outer += width
            target_cursor += width
        self.assertEqual(bytes(cropped), self.values)
        self.assertEqual((source_cursor, target_cursor, outer), (SOURCE_CELLS, TARGET_CELLS, 240400))
        markers = bytearray(SOURCE_CELLS)
        for ordinal, value in ((32418, 2), (52484, 16), (40402, 0)):
            markers[ordinal] = value
        marked = terrain.convert_terrain_layer(bytes(markers), self.target_values)
        for ordinal, value in ((144418, 2), (186084, 16), (160802, 0)):
            self.assertEqual(marked[ordinal], value)
        self.assertEqual(self.values, bytes((0, 2, 16, 64)) * (SOURCE_CELLS // 4))
        self.assertEqual(self.target_values, bytes((i * 13 + 97) & 255 for i in range(TARGET_CELLS)))

    def test_every_other_source_word_and_invalid_shape_or_type_is_refused(self):
        for value in range(256):
            if value in (0, 2, 16, 64):
                continue
            with self.subTest(unsupported=value), self.assertRaises(ValueError):
                terrain.convert_terrain_layer(bytes((value,)) + self.values[1:], self.target_values)
        for source, target in ((b"", self.target_values),
                               (self.values[:-1], self.target_values),
                               (self.values + b"\0", self.target_values),
                               (self.values, self.target_values[:-1]),
                               (self.values, self.target_values + b"\0"),
                               (bytearray(self.values), self.target_values),
                               (self.values, bytearray(self.target_values))):
            with self.subTest(source_size=len(source), target_size=len(target)), self.assertRaises(ValueError):
                terrain.convert_terrain_layer(source, target)

    def test_prepare_is_pure_and_composes_with_height_replacements(self):
        replacements, metadata = terrain.prepare_terrain(self.source, self.template)
        self.assertEqual(set(replacements), {3037})
        self.assertEqual(replacements[3037], terrain.convert_terrain_layer(self.values, self.target_values))
        self.assertEqual(metadata["source_signature"], inventory.signature(self.source.lstat()))
        self.assertEqual(metadata["target_signature"], inventory.signature(self.template.lstat()))
        height_replacements = {
            3005: height.embed_height_layer(self.source_height, self.target_height),
            3045: height.embed_height_layer(self.source_default, self.target_default)}
        self.assertFalse(set(replacements) & set(height_replacements))
        combined = {**height_replacements, **replacements}
        self.assertEqual(set(combined), {3005, 3045, 3037})
        self.assertEqual(combined[3005], height_replacements[3005])
        self.assertEqual(combined[3045], height_replacements[3045])
        for key in ("physical_logic_transferred", "graphics_ids_transferred", "elevation_transferred", "full_map_converted"):
            self.assertIs(metadata[key], False)
        self.assertEqual(set(self.root.iterdir()), {self.source, self.template})
        self.unchanged()

    def test_transaction_changes_only_3037_and_preserves_unrelated_bytes(self):
        # Qualified coarse-stone witness: source52484 -> target186084. Visual
        # word64 must not import the source's height10 over target height8.
        palette = bytearray(self.values)
        palette[52484] = 64
        palette = bytes(palette)
        source_snapshot = self.source_map(palette)
        self.source.write_bytes(source_snapshot)
        with SectionReader(self.source) as reader:
            self.assertEqual(reader.read(1005).data[52484], 10)
        self.assertEqual(rewrite.read_section(self.template, 3005)[186084], 8)
        prepared, _ = terrain.prepare_terrain(self.source, self.template)
        self.assertEqual(set(prepared), {3037})
        self.assertEqual(prepared[3037][186084], 64)
        self.assertFalse(self.output.exists())
        self.unchanged(source_snapshot)
        metadata = terrain.transfer_terrain(self.source, self.template, self.output)
        result = self.output.read_bytes()
        self.assertEqual(rewrite.read_section(self.output, 3037), terrain.convert_terrain_layer(palette, self.target_values))
        self.assertEqual(rewrite.read_section(self.output, 3037)[186084], 64)
        self.assertEqual(rewrite.read_section(self.output, 3005), self.target_height)
        self.assertEqual(rewrite.read_section(self.output, 3005)[186084], 8)
        before, after = layout(self.target_bytes, True), layout(result, True)
        self.assertEqual(result[:after["directory_offset"]], self.target_bytes[:before["directory_offset"]])
        self.assertEqual(result[-before["opaque_tail_bytes"]:], self.target_bytes[-before["opaque_tail_bytes"]:])
        self.assertEqual([row["id"] for row in before["sections"]], [row["id"] for row in after["sections"]])
        for old, new in zip(before["sections"], after["sections"]):
            self.assertEqual((old["id"], old["compression_flag"], old["uncompressed_bytes"]),
                             (new["id"], new["compression_flag"], new["uncompressed_bytes"]))
            if old["id"] != 3037:
                self.assertEqual(self.target_bytes[old["absolute_offset"]:old["absolute_offset"] + old["stored_bytes"]],
                                 result[new["absolute_offset"]:new["absolute_offset"] + new["stored_bytes"]])
        old_directory = bytearray(self.target_bytes[before["directory_offset"]:before["payload_offset"]])
        new_directory = result[after["directory_offset"]:after["payload_offset"]]
        for offset in [4] + [4 + 4 * (7 + array * 200 + index)
                             for array in (1, 4) for index in range(before["section_count"])]:
            old_directory[offset:offset + 4] = new_directory[offset:offset + 4]
        self.assertEqual(bytes(old_directory), new_directory)
        self.assertEqual(metadata["map"]["replaced_sections"], [3037])
        for key in ("physical_logic_transferred", "graphics_ids_transferred", "elevation_transferred", "full_map_converted"):
            self.assertIs(metadata[key], False)
        self.unchanged(source_snapshot)

    def test_unsupported_source_type_refuses_before_encoding_or_publication(self):
        invalid = self.source_map(bytes((3,)) + self.values[1:])
        with patch.object(terrain, "encode_dcl_runs") as encoder:
            self.refuse(source=invalid)
        encoder.assert_not_called()

    def test_selected_layers_need_crc_exact_width_compression_and_presence(self):
        for target, original, identity in ((False, self.source_bytes, 1037), (True, self.target_bytes, 3037)):
            row = section(original, identity, target)
            offset = row["absolute_offset"] + 8
            crc = struct.unpack_from("<I", original, offset)[0]
            for kind, invalid in (("crc", changed(original, offset, crc ^ 1)),
                                  ("missing", array_word(original, identity, 2, 8888, target))):
                with self.subTest(target=target, kind=kind):
                    self.refuse(target=invalid) if target else self.refuse(source=invalid)
        for kind, invalid in (("short", self.source_map(self.values[:-1])),
                              ("raw", self.source_map(self.values, flag=0))):
            with self.subTest(source_kind=kind):
                self.refuse(source=invalid)
        for kind, invalid in (("short", self.target_map(self.target_values[:-1])),
                              ("raw", self.target_map(self.target_values, flag=0))):
            with self.subTest(target_kind=kind):
                self.refuse(target=invalid)

    def test_exact_envelopes_active_sizes_and_target_header_are_required(self):
        for target, original in ((False, self.source_bytes), (True, self.target_bytes)):
            info = layout(original, target)
            raw = section(original, 1050, target)
            for kind, invalid in (("version", changed(original, info["directory_offset"] + 12, 235 if target else 201)),
                                  ("magic", changed(original, 0, 0xFFFFFFFF if target else 0xFFFFFFFE)),
                                  ("tag", changed(original, info["directory_offset"], 2036 if target else 4036)),
                                  ("size", changed(original, raw["absolute_offset"], 399))):
                with self.subTest(target=target, kind=kind):
                    self.refuse(target=invalid) if target else self.refuse(source=invalid)
        directory = layout(self.target_bytes, True)["directory_offset"]
        for sixth in (b"short", bytes(80), bytes(80) + struct.pack("<I", 399)):
            prefix, prefix_directory = target_fixture(entries=[], sixth=sixth)
            with self.subTest(header_bytes=len(sixth)):
                self.refuse(target=prefix[:prefix_directory] + self.target_bytes[directory:])

    def test_fresh_output_input_alias_and_explicit_protected_root_rules(self):
        self.output.write_bytes(b"existing sentinel")
        with self.assertRaises((ValueError, OSError)):
            terrain.transfer_terrain(self.source, self.template, self.output)
        self.assertEqual(self.output.read_bytes(), b"existing sentinel")
        for output in (self.source, self.template, self.root / "missing" / "new.map", self.root / "new.txt"):
            with self.subTest(output=output.name), self.assertRaises((ValueError, OSError)):
                terrain.transfer_terrain(self.source, self.template, output)
            if output not in (self.source, self.template):
                self.assertFalse(output.exists())
        protected = self.root / "protected"
        protected.mkdir()
        self.output = protected / "new.map"
        self.refuse(protected_roots=(protected,))

    def test_source_mutation_during_encoder_refuses_before_publication(self):
        original_encoder = terrain.encode_dcl_runs
        calls = []

        def mutate(data, **options):
            calls.append(len(data))
            self.source.write_bytes(self.source_bytes + b"concurrent source change")
            return original_encoder(data, **options)

        with patch.object(terrain, "encode_dcl_runs", side_effect=mutate):
            with self.assertRaises((ValueError, OSError)):
                terrain.transfer_terrain(self.source, self.template, self.output)
        self.assertEqual(calls, [TARGET_CELLS])
        self.assertFalse(self.output.exists())
        self.assertEqual(self.source.read_bytes(), self.source_bytes + b"concurrent source change")
        self.assertEqual(self.template.read_bytes(), self.target_bytes)
        self.assertEqual(list(self.root.rglob(".shc-rewrite-*")), [])


class PhysicalTerrainAdmissionTests(unittest.TestCase):
    """Known physical holds are independent of the four admitted visual words.

    These synthetic placement words cover the narrow mask classifier, not live
    keep/border qualification. Unknown raw states do not establish iron support.
    """
    @classmethod
    def setUpClass(cls):
        cls.land = struct.pack("<I", 0x8000) * SOURCE_CELLS
        cls.visual = bytes(SOURCE_CELLS)
        cls.target_bytes = target_fixture(entries=[
            (1050, 0, struct.pack("<I", 400)),
            (3037, 1, b"\x20" * TARGET_CELLS),
            (3003, 0, b"untouched physical sentinel")],
            sixth=bytes(80) + struct.pack("<I", 400))[0]

    @classmethod
    def source_map(cls, physical, *, flag=1, crc=None, size=b"\x90\x01\0\0"):
        layer = compressed(1003, physical, crc=crc) if flag else (1003, 0, len(physical), physical)
        return source_fixture(version=202, entries=[
            (1050, 0, len(size), size), layer, compressed(1037, cls.visual)],
            tail=b"physical inspection source tail")[0]

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / "physical.map"
        self.source_bytes = self.source_map(self.land)
        self.source.write_bytes(self.source_bytes)

    def physical_with(self, values):
        physical = bytearray(self.land)
        for ordinal, word in enumerate(values):
            struct.pack_into("<I", physical, ordinal * 4, word)
        return bytes(physical)

    def assert_pure(self, before):
        self.assertEqual(self.source.read_bytes(), before)
        self.assertEqual(list(self.root.rglob(".shc-rewrite-*")), [])

    def test_sea_and_river_hold_even_when_visual_layer_is_all_zero(self):
        for word, name in ((1, "sea"), (1 << 20, "river")):
            before = self.source_map(self.physical_with([word]))
            self.source.write_bytes(before)
            with self.subTest(name=name):
                report = inspect_physical_terrain(self.source)
                self.assertIs(report["admitted"], False)
                self.assertEqual(report["refusal_names"], [name])
                self.assertEqual(report["unsupported_feature_counts"], {
                    "sea": int(name == "sea"), "river": int(name == "river"), "impassable_bit_0x80": 0})
                with self.assertRaises(PhysicalTerrainAdmissionError) as error:
                    require_physical_terrain_admission(self.source)
                self.assertIsInstance(error.exception, ValueError)
                self.assertEqual(error.exception.report, report)
                with SectionReader(self.source) as reader:
                    self.assertEqual(reader.read(1037).data, self.visual)
                self.assert_pure(before)

    def test_joint_bits_count_overlapping_cells_and_bind_exact_raw_payload(self):
        physical = self.physical_with([1 | (1 << 20) | 0x80, 1 | 0x80, 1 << 20])
        before = self.source_map(physical)
        self.source.write_bytes(before)
        report = inspect_physical_terrain(self.source)
        self.assertIs(report["admitted"], False)
        self.assertCountEqual(report["refusal_names"], ["sea", "river", "impassable_bit_0x80"])
        self.assertEqual(report["unsupported_feature_counts"], {"sea": 2, "river": 2, "impassable_bit_0x80": 2})
        self.assertEqual(len(physical), 321600)
        self.assertEqual(report["source_section"], 1003)
        self.assertEqual(report["source_version"], 202)
        self.assertEqual(report["active_size"], 400)
        self.assertEqual(report["source_signature"], inventory.signature(self.source.lstat()))
        self.assertEqual(report["source_crc32"], zlib.crc32(physical) & 0xFFFFFFFF)
        self.assertEqual(report["source_sha256"], sha256(physical).hexdigest())
        self.assertIs(report["known_feature_coverage_only"], True)
        self.assertIs(report["iron_classification_qualified"], False)
        self.assert_pure(before)

    def test_placement_flags_do_not_become_terrain_refusals(self):
        # Recorded controls show woodcutter0x8400 and stonewall0x100. These
        # classifier inputs also include their ordinary land combinations.
        before = self.source_map(self.physical_with([0x8000, 0x100, 0x8100, 0x8400]))
        self.source.write_bytes(before)
        report = require_physical_terrain_admission(self.source)
        self.assertIs(report["admitted"], True)
        self.assertEqual(report["refusal_names"], [])
        self.assertEqual(report["unsupported_feature_counts"], {"sea": 0, "river": 0, "impassable_bit_0x80": 0})
        self.assert_pure(before)

    def test_iron_candidate_bit_is_not_claimed_as_qualified_source_classification(self):
        before = self.source_map(self.physical_with([0x80000, 0x88000]))
        self.source.write_bytes(before)
        report = inspect_physical_terrain(self.source)
        self.assertIs(report["iron_classification_qualified"], False)
        self.assertIs(report["known_feature_coverage_only"], True)
        self.assertEqual(report["unclassified_bit_0x80000_count"], 2)
        self.assertEqual(report["unsupported_feature_counts"], {"sea": 0, "river": 0, "impassable_bit_0x80": 0})
        # Deliberately make no admitted assertion: a separate unknown-state
        # fence may refuse these words without inventing source iron evidence.
        self.assertNotIn("iron", report["refusal_names"])
        self.assert_pure(before)

    def test_physical_source_requires_exact_envelope_size_compression_and_crc(self):
        crc = (zlib.crc32(self.land) ^ 1) & 0xFFFFFFFF
        directory = layout(self.source_bytes)["directory_offset"]
        invalids = [
            ("version", changed(self.source_bytes, directory + 12, 201)),
            ("magic", changed(self.source_bytes, 0, 0xFFFFFFFE)),
            ("active-size", self.source_map(self.land, size=struct.pack("<I", 399))),
            ("short-size-section", self.source_map(self.land, size=b"abc")),
            ("short-logic", self.source_map(self.land[:-1])),
            ("long-logic", self.source_map(self.land + b"\0\0\0\0")),
            ("raw-logic", self.source_map(self.land, flag=0)),
            ("crc", self.source_map(self.land, crc=crc)),
            ("missing", array_word(self.source_bytes, 1003, 2, 8888)),
        ]
        for name, before in invalids:
            self.source.write_bytes(before)
            with self.subTest(name=name):
                for operation in (inspect_physical_terrain, require_physical_terrain_admission):
                    with self.assertRaises(ValueError):
                        operation(self.source)
                self.assert_pure(before)
        self.assertEqual(set(self.root.iterdir()), {self.source})

    def test_physical_hold_does_not_silently_change_visual_prepare(self):
        before = self.source_map(self.physical_with([1]))
        self.source.write_bytes(before)
        template = self.root / "template.map"
        template.write_bytes(self.target_bytes)
        with self.assertRaises(PhysicalTerrainAdmissionError):
            require_physical_terrain_admission(self.source)
        replacements, metadata = terrain.prepare_terrain(self.source, template)
        self.assertEqual(set(replacements), {3037})
        self.assertEqual(replacements[3037], terrain.convert_terrain_layer(self.visual, b"\x20" * TARGET_CELLS))
        self.assertIs(metadata["physical_logic_transferred"], False)
        self.assertIs(metadata["full_map_converted"], False)
        self.assertEqual(template.read_bytes(), self.target_bytes)
        self.assertEqual(set(self.root.iterdir()), {self.source, template})
        self.assert_pure(before)


class Terrain300Tests(unittest.TestCase):
    """Explicit300 clipping keeps fixed storage and the default400 contract."""
    @classmethod
    def setUpClass(cls):
        visual = bytearray(SOURCE_CELLS)
        for ordinal in (0, 32418, 52484, SOURCE_CELLS - 1):
            visual[ordinal] = 2
        cls.visual = bytes(visual)
        cls.physical = struct.pack("<I", 32768) * SOURCE_CELLS
        cls.target_visual = b"\x07" * TARGET_CELLS
        cls.source_bytes = cls.source_map()
        cls.template_bytes = cls.target_map()

    @classmethod
    def source_map(cls, *, visual=None, physical=None, active=300):
        return frame_bytes({1003: cls.physical if physical is None else physical,
                            1037: cls.visual if visual is None else visual}, active=active)

    @classmethod
    def target_map(cls, *, visual=None, active=300, header_active=300):
        return frame_bytes({1003: struct.pack("<I", 32768) * TARGET_CELLS,
                            1037: cls.target_visual if visual is None else visual},
                           target=True, active=active, header_active=header_active)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source, self.template, self.output = (self.root / name for name in ("source.map", "template.map", "output.map"))
        self.source.write_bytes(self.source_bytes)
        self.template.write_bytes(self.template_bytes)

    def test_centered300_copies45300_cells_and_preserves275500_outer_cells(self):
        source = bytes((0, 2)) * (SOURCE_CELLS // 2)
        target = bytes((i * 13 + 7) & 255 for i in range(TARGET_CELLS))
        result = terrain.convert_terrain_layer(source, target, active_size=300)
        source_starts, start = [], 0
        for row in range(400):
            source_starts.append(start)
            start += row_width(400, row)
        target_start = transferred = preserved = 0
        for row in range(800):
            width = row_width(800, row)
            before, after = target[target_start:target_start + width], result[target_start:target_start + width]
            if 250 <= row < 550:
                active_width = row_width(300, row - 250)
                source_y = row - 200
                source_start = source_starts[source_y] + (row_width(400, source_y) - active_width) // 2
                pad = (width - active_width) // 2
                self.assertEqual(after[pad:pad + active_width], source[source_start:source_start + active_width])
                self.assertEqual(after[:pad], before[:pad])
                self.assertEqual(after[pad + active_width:], before[pad + active_width:])
                transferred += active_width
                preserved += width - active_width
            else:
                self.assertEqual(after, before)
                preserved += width
            target_start += width
        self.assertEqual((len(result), transferred, preserved), (TARGET_CELLS, 45300, 275500))
        self.assertEqual(source, bytes((0, 2)) * (SOURCE_CELLS // 2))
        self.assertEqual(terrain.convert_terrain_layer(source, target),
                         terrain.convert_terrain_layer(source, target, active_size=400))

    def test_size_is_explicit_strict_and300_visual_domain_applies_to_all_storage(self):
        for unsupported in (1, 16, 64, 255):
            values = bytes((unsupported,)) + bytes(SOURCE_CELLS - 1)
            with self.subTest(outside_active_word=unsupported), self.assertRaises(ValueError):
                terrain.convert_terrain_layer(values, self.target_visual, active_size=300)
        for active in (160, 200, 301, True, False, 300.0, "300", None):
            with self.subTest(active=active), self.assertRaises(ValueError):
                terrain.convert_terrain_layer(self.visual, self.target_visual, active_size=active)
        for active in (True, 160, 200):
            for operation in (terrain.prepare_terrain, inspect_physical_terrain, require_physical_terrain_admission, terrain.transfer_terrain):
                with self.subTest(active=active, operation=operation.__name__), self.assertRaises(ValueError):
                    if operation is terrain.prepare_terrain:
                        operation(self.source, self.template, active_size=active)
                    elif operation is terrain.transfer_terrain:
                        operation(self.source, self.template, self.output, active_size=active)
                    else:
                        operation(self.source, active_size=active)
                self.assertFalse(self.output.exists())
        with self.assertRaises(ValueError):
            terrain.prepare_terrain(self.source, self.template)
        self.assertEqual(self.source.read_bytes(), self.source_bytes)
        self.assertEqual(self.template.read_bytes(), self.template_bytes)

    def test_prepare_and_transaction_bind300_and_preserve_other_stored_sections(self):
        prepared, metadata = terrain.prepare_terrain(self.source, self.template, active_size=300)
        self.assertEqual(set(prepared), {3037})
        self.assertEqual((metadata["active_size"], metadata["transferred_cells"], metadata["outer_target_cells_preserved"]),
                         (300, 45300, 275500))
        self.assertEqual(metadata["source_signature"], inventory.signature(self.source.lstat()))
        self.assertEqual(metadata["target_signature"], inventory.signature(self.template.lstat()))
        self.assertFalse(self.output.exists())
        result = terrain.transfer_terrain(self.source, self.template, self.output, active_size=300)
        self.assertEqual(result["map"]["replaced_sections"], [3037])
        self.assertEqual(rewrite.read_section(self.output, 3037), prepared[3037])
        before, after = section(self.template_bytes, 3003, True), section(self.output.read_bytes(), 3003, True)
        self.assertEqual(self.template_bytes[before["absolute_offset"]:before["absolute_offset"] + before["stored_bytes"]],
                         self.output.read_bytes()[after["absolute_offset"]:after["absolute_offset"] + after["stored_bytes"]])
        self.assertEqual(self.source.read_bytes(), self.source_bytes)
        self.assertEqual(self.template.read_bytes(), self.template_bytes)
        self.assertEqual(list(self.root.rglob(".shc-rewrite-*")), [])

    def test_physical_exclusions_still_scan80400_even_outside_active300(self):
        for word, name in ((1, "sea"), (1 << 20, "river"), (128, "impassable_bit_0x80")):
            physical = bytearray(self.physical)
            struct.pack_into("<I", physical, 0, word)
            before = self.source_map(physical=bytes(physical))
            self.source.write_bytes(before)
            with self.subTest(name=name):
                report = inspect_physical_terrain(self.source, active_size=300)
                self.assertEqual((report["active_size"], report["examined_cells"]), (300, SOURCE_CELLS))
                self.assertEqual(report["refusal_names"], [name])
                self.assertEqual(report["unsupported_feature_counts"][name], 1)
                with self.assertRaises(PhysicalTerrainAdmissionError):
                    require_physical_terrain_admission(self.source, active_size=300)
                self.assertEqual(self.source.read_bytes(), before)
        self.assertFalse(self.output.exists())

    def test_300_keeps_full_crc_extents_and_matching_raw_header_dimensions(self):
        for identity, operation in ((1037, terrain.prepare_terrain), (1003, inspect_physical_terrain)):
            info = section(self.source_bytes, identity)
            at = info["absolute_offset"] + 8
            invalid = changed(self.source_bytes, at, struct.unpack_from("<I", self.source_bytes, at)[0] ^ 1)
            self.source.write_bytes(invalid)
            with self.subTest(crc_section=identity), self.assertRaises(ValueError):
                operation(self.source, self.template, active_size=300) if identity == 1037 else operation(self.source, active_size=300)
        for before, operation in ((self.source_map(visual=bytes(45300)), terrain.prepare_terrain),
                                  (self.source_map(physical=struct.pack("<I", 32768) * 45300), inspect_physical_terrain)):
            self.source.write_bytes(before)
            with self.subTest(operation=operation.__name__), self.assertRaises(ValueError):
                operation(self.source, self.template, active_size=300) if operation is terrain.prepare_terrain else operation(self.source, active_size=300)
        self.source.write_bytes(self.source_bytes)
        for target in (self.target_map(active=400), self.target_map(header_active=400), self.target_map(visual=bytes(45300))):
            self.template.write_bytes(target)
            with self.assertRaises(ValueError):
                terrain.prepare_terrain(self.source, self.template, active_size=300)
            self.assertEqual(self.template.read_bytes(), target)
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.rglob(".shc-rewrite-*")), [])
if __name__ == "__main__":
    unittest.main()
