"""Synthetic height-only transfer regressions; no game assets or live proof.

Reuse the original inventory/payload/rewrite fixture builders. These checks bind
only the qualified centered storage embedding and transactional writer;
they do not establish native loading, terrain semantics or scenario conversion.
"""
import io
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_height_transfer as height
import sh1de_map_inventory as inventory
import sh1de_stage_invasion as invasion
import shcde_map_rewrite as rewrite
from test_sh1de_map_inventory import fixture as source_fixture
from test_sh1de_map_payload import compressed
from test_shcde_map_rewrite import fixture as target_fixture, changed


SOURCE_CELLS = 80400
TARGET_CELLS = 320800


def row_width(size, row):
    """Independent row framing oracle, including both repeated middle widths."""
    return 2 * min(row + 1, size - row)


def layout(data, target=False):
    reader = rewrite if target else inventory
    return reader.inspect_stream(io.BytesIO(data), len(data))


def section(data, identity, target=False):
    info = layout(data, target)
    row = next(item for item in info["sections"] if item["id"] == identity)
    if not target:
        row = dict(row, absolute_offset=info["payload_offset"] + row["relative_offset"])
    return row


def array_word(data, identity, array, value, target=False):
    info = layout(data, target)
    index = next(i for i, item in enumerate(info["sections"]) if item["id"] == identity)
    offset = info["directory_offset"] + 4 + 4 * (7 + array * info["directory_capacity"] + index)
    return changed(data, offset, value)


class HeightTransferTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source_height = bytes((ordinal * 37 + 11) & 255 for ordinal in range(SOURCE_CELLS))
        cls.source_default = b"\x2a" * SOURCE_CELLS
        cls.target_height = b"\x07" * TARGET_CELLS
        cls.target_default = b"\x09" * TARGET_CELLS
        cls.source_bytes, _ = source_fixture(version=202, entries=[
            (1050, 0, 4, struct.pack("<I", 400)),
            compressed(1005, cls.source_height),
            compressed(1045, cls.source_default),
            (1999, 0, 13, b"source opaque"),
        ], tail=b"source trailing bytes")
        cls.target_bytes, _ = target_fixture(entries=[
            (1050, 0, struct.pack("<I", 400)),
            (3005, 1, cls.target_height),
            (3045, 1, cls.target_default),
            (3998, 0, b"raw opaque target"),
            (3999, 1, b"compressed opaque target"),
        ], sixth=bytes(80) + struct.pack("<I", 400) + b"header extension",
            tail=b"target trailing bytes")

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / "source.map"
        self.template = self.root / "template.map"
        self.output = self.root / "output.map"
        self.source.write_bytes(self.source_bytes)
        self.template.write_bytes(self.target_bytes)

    def refuse(self, source=None, target=None, **options):
        source = self.source_bytes if source is None else source
        target = self.target_bytes if target is None else target
        self.source.write_bytes(source)
        self.template.write_bytes(target)
        with self.assertRaises((ValueError, OSError)):
            height.transfer_heights(self.source, self.template, self.output, **options)
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.rglob(".shc-rewrite-*")), [])
        self.assertEqual(self.source.read_bytes(), source)
        self.assertEqual(self.template.read_bytes(), target)

    def test_asymmetric_native_marker_ordinals(self):
        source = bytearray(SOURCE_CELLS)
        for value, ordinal in enumerate((32418, 52484, 40402), 1):
            source[ordinal] = value
        result = height.embed_height_layer(bytes(source), bytes(TARGET_CELLS))
        for value, ordinal in enumerate((144418, 186084, 160802), 1):
            self.assertEqual(result[ordinal], value)
        self.assertEqual(sum(result), 6)
        self.assertEqual(sum(value != 0 for value in result), 3)

    def test_stonewall_preparation_resets_only_the_native_wall_cell(self):
        index = height.crusader_cell_ordinal(402, 406)
        self.assertEqual(index, 165566)
        native_height = bytearray(b"\x08" * TARGET_CELLS)
        native_height[index] = 98
        layers = {3005: bytes(native_height), 3045: b"\x08" * TARGET_CELLS}
        plan = {"recognized_stonewalls": [{"x": 202, "y": 206}]}
        clean = {3003: struct.pack("<I", 0x8000) * TARGET_CELLS, 3006: bytes(TARGET_CELLS),
                 3012: bytes(TARGET_CELLS * 2), 3043: bytes(TARGET_CELLS)}

        def read_section(path, identity, **options):
            return clean[identity], {"crc_verified": True}

        with patch.object(invasion.crusader, "read_section", side_effect=read_section):
            resets = invasion._stage_stonewall_surface(self.template, layers, bytes(TARGET_CELLS), plan)
            self.assertEqual(layers[3005], layers[3045])
            self.assertEqual(resets, [{"x": 402, "y": 406, "prepared_height": 8, "expected_wall_height": 98}])
            layers[3005] = bytes(native_height)
            visual = bytearray(TARGET_CELLS)
            visual[height.crusader_cell_ordinal(403, 406)] = 16
            with self.assertRaisesRegex(ValueError, "neighboring tiles"):
                invasion._stage_stonewall_surface(self.template, layers, visual, plan)
            self.assertEqual(layers[3005], bytes(native_height))

    def test_every_source_value_is_reversible_and_every_outer_cell_is_preserved(self):
        source = self.source_height
        target = bytes((ordinal * 19 + 5) & 255 for ordinal in range(TARGET_CELLS))
        before = (source, target)
        result = height.embed_height_layer(source, target)
        self.assertIsInstance(result, bytes)
        self.assertEqual(len(result), TARGET_CELLS)
        source_cursor = target_cursor = transferred = outer = 0
        cropped = bytearray()
        for row in range(800):
            width = row_width(800, row)
            after_row = result[target_cursor:target_cursor + width]
            before_row = target[target_cursor:target_cursor + width]
            if 200 <= row < 600:
                count = row_width(400, row - 200)
                self.assertEqual(len(after_row[200:-200]), count)
                self.assertEqual(after_row[200:-200], source[source_cursor:source_cursor + count])
                self.assertEqual(after_row[:200], before_row[:200])
                self.assertEqual(after_row[-200:], before_row[-200:])
                cropped.extend(after_row[200:-200])
                source_cursor += count
                transferred += count
                outer += 400
            else:
                self.assertEqual(after_row, before_row)
                outer += width
            target_cursor += width
        self.assertEqual(bytes(cropped), source)
        self.assertEqual((source_cursor, target_cursor, transferred, outer),
                         (SOURCE_CELLS, TARGET_CELLS, SOURCE_CELLS, 240400))
        self.assertEqual((source, target), before)

    def test_embed_refuses_wrong_lengths_and_mutable_inputs(self):
        for source, target in ((b"", self.target_height),
                               (self.source_height[:-1], self.target_height),
                               (self.source_height, self.target_height[:-1]),
                               (self.source_height + b"x", self.target_height),
                               (self.source_height, self.target_height + b"x"),
                               (bytearray(self.source_height), self.target_height),
                               (self.source_height, bytearray(self.target_height))):
            with self.subTest(source_type=type(source).__name__, source_size=len(source), target_size=len(target)):
                with self.assertRaises(ValueError):
                    height.embed_height_layer(source, target)

    def test_active_300_requires_matching_headers_and_preserves_inactive_cells(self):
        source = changed(self.source_bytes, section(self.source_bytes, 1050)["absolute_offset"], 300)
        raw_offset = section(self.target_bytes, 1050, True)["absolute_offset"]
        header = layout(self.target_bytes, True)["preamble_block_bytes"]
        world_offset = 4 + sum(4 + size for size in header[:5]) + 4 + 80
        target = changed(changed(self.target_bytes, raw_offset, 300), world_offset, 300)
        self.refuse(source=source, target=self.target_bytes, active_size=300)
        self.refuse(source=self.source_bytes, target=target, active_size=300)
        self.refuse(source=source, target=changed(target, world_offset, 400), active_size=300)
        self.source.write_bytes(source)
        self.template.write_bytes(target)
        receipt = height.transfer_heights(self.source, self.template, self.output, active_size=300)
        self.assertEqual((receipt["active_size"], receipt["transferred_cells_per_layer"],
                          receipt["outer_target_cells_preserved_per_layer"]), (300, 45300, 275500))
        self.assertEqual(self.source.read_bytes(), source)
        self.assertEqual(self.template.read_bytes(), target)

        for identity, src, original in ((3005, self.source_height, self.target_height),
                                       (3045, self.source_default, self.target_default)):
            result = rewrite.read_section(self.output, identity)
            self.assertEqual(len(result), TARGET_CELLS)
            source_cursor = sum(row_width(400, y) for y in range(50))
            target_cursor = 0
            for y in range(800):
                target_width = row_width(800, y)
                expected = original[target_cursor:target_cursor + target_width]
                if 250 <= y < 550:
                    active_width = row_width(300, y - 250)
                    center = (target_width - active_width) // 2
                    source_width = row_width(400, y - 200)
                    source_middle = source_cursor + (source_width - active_width) // 2
                    expected = (expected[:center] + src[source_middle:source_middle + active_width]
                                + expected[center + active_width:])
                    source_cursor += source_width
                self.assertEqual(result[target_cursor:target_cursor + target_width], expected)
                target_cursor += target_width

    def test_transfer_writes_both_layers_preserves_opaque_bytes_and_limits_receipt(self):
        receipt = height.transfer_heights(self.source, self.template, self.output)
        result = self.output.read_bytes()
        self.assertEqual(self.source.read_bytes(), self.source_bytes)
        self.assertEqual(self.template.read_bytes(), self.target_bytes)
        self.assertEqual(rewrite.read_section(self.output, 3005),
                         height.embed_height_layer(self.source_height, self.target_height))
        self.assertEqual(rewrite.read_section(self.output, 3045),
                         height.embed_height_layer(self.source_default, self.target_default))
        before, after = layout(self.target_bytes, True), layout(result, True)
        self.assertEqual(result[:after["directory_offset"]], self.target_bytes[:before["directory_offset"]])
        self.assertEqual(result[-before["opaque_tail_bytes"]:], self.target_bytes[-before["opaque_tail_bytes"]:])
        for old, new in zip(before["sections"], after["sections"]):
            self.assertEqual((old["id"], old["compression_flag"], old["uncompressed_bytes"]),
                             (new["id"], new["compression_flag"], new["uncompressed_bytes"]))
            if old["id"] not in (3005, 3045):
                self.assertEqual(self.target_bytes[old["absolute_offset"]:old["absolute_offset"] + old["stored_bytes"]],
                                 result[new["absolute_offset"]:new["absolute_offset"] + new["stored_bytes"]])
        old_directory = bytearray(self.target_bytes[before["directory_offset"]:before["payload_offset"]])
        new_directory = result[after["directory_offset"]:after["payload_offset"]]
        allowed = [4] + [4 + 4 * (7 + array * 200 + index)
                         for array in (1, 4) for index in range(before["section_count"])]
        for offset in allowed:
            old_directory[offset:offset + 4] = new_directory[offset:offset + 4]
        self.assertEqual(bytes(old_directory), new_directory)
        self.assertEqual((receipt["source_version"], receipt["target_version"], receipt["active_size"]), (202, 236, 400))
        self.assertEqual(receipt["layer_mapping"], [{"source": 1005, "target": 3005}, {"source": 1045, "target": 3045}])
        self.assertEqual(receipt["transferred_cells_per_layer"], SOURCE_CELLS)
        self.assertEqual(receipt["outer_target_cells_preserved_per_layer"], 240400)
        self.assertEqual(receipt["map"]["replaced_sections"], [3005, 3045])
        for key in ("full_map_converted", "native_loading_verified", "gameplay_verified"):
            self.assertIs(receipt[key], False)
        self.assertEqual(receipt["source_raw_size_offset"], section(self.source_bytes, 1050)["absolute_offset"])
        self.assertEqual(receipt["target_raw_size_offset"], section(self.target_bytes, 1050, True)["absolute_offset"])
        self.assertEqual(struct.unpack_from("<I", self.target_bytes, receipt["target_header_world_size_offset"])[0], 400)

    def test_source_and_target_version_magic_and_directory_tag_are_exact(self):
        source_directory = layout(self.source_bytes)["directory_offset"]
        target_directory = layout(self.target_bytes, True)["directory_offset"]
        for data, offset, value, target in ((self.source_bytes, 0, 0xFFFFFFFE, False),
                                            (self.source_bytes, source_directory, 4036, False),
                                            (self.source_bytes, source_directory + 12, 201, False),
                                            (self.target_bytes, 0, 0xFFFFFFFF, True),
                                            (self.target_bytes, target_directory, 2036, True),
                                            (self.target_bytes, target_directory + 12, 235, True)):
            with self.subTest(target=target, offset=offset, value=value):
                invalid = changed(data, offset, value)
                self.refuse(target=invalid) if target else self.refuse(source=invalid)

    def test_both_raw_size_values_must_be_exactly_400(self):
        for target, original in ((False, self.source_bytes), (True, self.target_bytes)):
            row = section(original, 1050, target)
            with self.subTest(target=target):
                invalid = changed(original, row["absolute_offset"], 399)
                self.refuse(target=invalid) if target else self.refuse(source=invalid)

    def test_raw_size_section_cannot_be_compressed_or_wrong_length(self):
        source_rows = layout(self.source_bytes)["sections"]
        source_payload = layout(self.source_bytes)["payload_offset"]
        other_source = [(row["id"], row["compression_flag"], row["uncompressed_bytes"],
                         self.source_bytes[source_payload + row["relative_offset"]:
                                           source_payload + row["relative_offset"] + row["stored_bytes"]])
                        for row in source_rows[1:]]
        # All height sections remain valid, so another refusal cannot mask an
        # erroneously accepted compressed or non-four-byte size section.
        for flag, value in ((1, struct.pack("<I", 400)), (0, b"abc"), (0, b"abcde")):
            size_entry = compressed(1050, value) if flag else (1050, 0, len(value), value)
            invalid, _ = source_fixture(version=202, entries=[size_entry] + other_source)
            with self.subTest(source_flag=flag, size=len(value)):
                self.refuse(source=invalid)
            invalid, _ = target_fixture(entries=[
                (1050, flag, value), (3005, 1, self.target_height),
                (3045, 1, self.target_default), (3998, 0, b"unrelated")],
                sixth=bytes(80) + struct.pack("<I", 400))
            with self.subTest(target_flag=flag, size=len(value)):
                self.refuse(target=invalid)

    def test_target_header_world_size_must_exist_and_agree(self):
        directory = layout(self.target_bytes, True)["directory_offset"]
        for sixth in (b"short", bytes(80), bytes(80) + struct.pack("<I", 399)):
            prefix, prefix_directory = target_fixture(entries=[], sixth=sixth)
            invalid = prefix[:prefix_directory] + self.target_bytes[directory:]
            with self.subTest(sixth_bytes=len(sixth)):
                self.refuse(target=invalid)

    def test_each_selected_section_is_required(self):
        for target, original, ids in ((False, self.source_bytes, (1050, 1005, 1045)),
                                      (True, self.target_bytes, (1050, 3005, 3045))):
            for identity in ids:
                with self.subTest(target=target, identity=identity):
                    invalid = array_word(original, identity, 2, 8888, target)
                    self.refuse(target=invalid) if target else self.refuse(source=invalid)

    def test_all_height_layers_require_exact_decoded_shape(self):
        # Each short layer has a valid DCL stream, matching CRC and internally
        # consistent sizes: decoder framing alone must not satisfy the shape.
        for identity in (1005, 1045):
            values = {1005: self.source_height, 1045: self.source_default}
            values[identity] = values[identity][:-1]
            invalid, _ = source_fixture(version=202, entries=[
                (1050, 0, 4, struct.pack("<I", 400)),
                compressed(1005, values[1005]), compressed(1045, values[1045])])
            with self.subTest(source_section=identity):
                self.refuse(source=invalid)
        for identity in (3005, 3045):
            values = {3005: self.target_height, 3045: self.target_default}
            values[identity] = values[identity][:-1]
            invalid, _ = target_fixture(entries=[
                (1050, 0, struct.pack("<I", 400)),
                (3005, 1, values[3005]), (3045, 1, values[3045])],
                sixth=bytes(80) + struct.pack("<I", 400))
            with self.subTest(target_section=identity):
                self.refuse(target=invalid)

    def test_crc_failure_in_any_selected_height_refuses_publication(self):
        for target, original, ids in ((False, self.source_bytes, (1005, 1045)),
                                      (True, self.target_bytes, (3005, 3045))):
            for identity in ids:
                row = section(original, identity, target)
                offset = row["absolute_offset"] + 8
                old = struct.unpack_from("<I", original, offset)[0]
                with self.subTest(target=target, identity=identity):
                    invalid = changed(original, offset, old ^ 1)
                    self.refuse(target=invalid) if target else self.refuse(source=invalid)

    def test_existing_output_and_input_aliases_are_never_overwritten(self):
        sentinel = b"independent existing output"
        self.output.write_bytes(sentinel)
        with self.assertRaises((ValueError, OSError)):
            height.transfer_heights(self.source, self.template, self.output)
        self.assertEqual(self.output.read_bytes(), sentinel)
        for output in (self.source, self.template):
            with self.subTest(output=output.name), self.assertRaises((ValueError, OSError)):
                height.transfer_heights(self.source, self.template, output)
        self.assertEqual(self.source.read_bytes(), self.source_bytes)
        self.assertEqual(self.template.read_bytes(), self.target_bytes)
        self.assertEqual(list(self.root.rglob(".shc-rewrite-*")), [])

    def test_output_under_explicit_protected_root_refuses_publication(self):
        protected = self.root / "protected"
        protected.mkdir()
        self.output = protected / "new.map"
        self.refuse(protected_roots=(protected,))

    def test_missing_output_parent_and_wrong_extension_refuse_publication(self):
        for output in (self.root / "missing" / "new.map", self.root / "new.txt"):
            self.output = output
            with self.subTest(output=output), self.assertRaises((ValueError, OSError)):
                height.transfer_heights(self.source, self.template, output)
            self.assertFalse(output.exists())
        self.assertEqual(self.source.read_bytes(), self.source_bytes)
        self.assertEqual(self.template.read_bytes(), self.target_bytes)
        self.assertEqual(list(self.root.rglob(".shc-rewrite-*")), [])

    def test_source_mutation_during_encoder_refuses_before_publication(self):
        original_encoder = height.encode_dcl_runs
        calls = []

        def mutate(data, **options):
            calls.append(len(data))
            self.source.write_bytes(self.source_bytes + b"concurrent source change")
            return original_encoder(data, **options)

        with patch.object(height, "encode_dcl_runs", side_effect=mutate):
            with self.assertRaises((ValueError, OSError)):
                height.transfer_heights(self.source, self.template, self.output)
        self.assertEqual(calls, [TARGET_CELLS])
        self.assertFalse(self.output.exists())
        self.assertEqual(self.template.read_bytes(), self.target_bytes)
        self.assertEqual(self.source.read_bytes(), self.source_bytes + b"concurrent source change")
        self.assertEqual(list(self.root.rglob(".shc-rewrite-*")), [])


    def source_for_profile(self, *, version=201, active_size=400, role=(3, 1), height_entries=None):
        # Existing synthetic source framing has a deliberately opaque fifth
        # block. Replace that block with the observed two-Int32 role shape;
        # changing the directory version alone is not a legacy-role fixture.
        if height_entries is None:
            height_entries = [compressed(1005, self.source_height), compressed(1045, self.source_default)]
        data, _ = source_fixture(version=version, entries=[
            (1050, 0, 4, struct.pack("<I", active_size)), *height_entries,
            (1999, 0, 13, b"source opaque")], tail=b"source trailing bytes")
        position = 4
        for _ in range(4):
            position += 4 + struct.unpack_from("<I", data, position)[0]
        previous = struct.unpack_from("<I", data, position)[0]
        block = role if isinstance(role, bytes) else struct.pack("<ii", *role)
        return data[:position] + struct.pack("<I", len(block)) + block + data[position + 4 + previous:]

    def template_for_size(self, active_size):
        data = self.target_bytes
        size_offset = section(data, 1050, True)["absolute_offset"]
        blocks = layout(data, True)["preamble_block_bytes"]
        header_offset = 4 + sum(4 + count for count in blocks[:5]) + 4 + 80
        return changed(changed(data, size_offset, active_size), header_offset, active_size)

    def test_legacy_height_profile_is_explicit_and_retains_actual_version_role(self):
        for active_size, role in ((400, (0, 3)), (400, (3, 1)), (300, (3, 1))):
            with self.subTest(active_size=active_size, role=role):
                original = self.source_for_profile(active_size=active_size, role=role)
                template = self.template_for_size(active_size)
                self.source.write_bytes(original)
                self.template.write_bytes(template)
                prepared = height.prepare_heights(self.source, self.template, active_size=active_size,
                                                  source_profile="sh1de-201-height")
                self.assertEqual(len(prepared), 4)
                replacements, details, source_signature, target_signature = prepared
                self.assertEqual(source_signature, inventory.signature(self.source.lstat()))
                self.assertEqual(target_signature, inventory.signature(self.template.lstat()))
                self.assertEqual((details["source_version"], details["source_profile"], details["source_role"]),
                                 (201, "sh1de-201-height", list(role)))
                for identity, values, target in ((3005, self.source_height, self.target_height),
                                                 (3045, self.source_default, self.target_default)):
                    self.assertEqual(replacements[identity], height.embed_height_layer(values, target, active_size=active_size))
                self.assertEqual(details["transferred_cells_per_layer"], active_size * (active_size + 2) // 2)
                self.assertEqual(details["outer_target_cells_preserved_per_layer"],
                                 TARGET_CELLS - active_size * (active_size + 2) // 2)
                self.assertEqual((self.source.read_bytes(), self.template.read_bytes()), (original, template))
        # Default modern behavior still accepts its existing opaque role block.
        self.source.write_bytes(self.source_bytes)
        self.template.write_bytes(self.target_bytes)
        default = height.prepare_heights(self.source, self.template)
        explicit = height.prepare_heights(self.source, self.template, source_profile="sh1de-202")
        self.assertEqual(default, explicit)
        self.assertEqual(default[1]["source_version"], 202)
        self.assertNotIn("source_profile", default[1])
        self.assertNotIn("source_role", default[1])

    def test_legacy_profile_refuses_other_actual_versions_dimensions_roles_and_profiles(self):
        legacy = self.source_for_profile()
        self.refuse(source=legacy)  # No automatic legacy detection.
        self.refuse(source=legacy, source_profile="sh1de-202")
        for actual in (154, 202):
            with self.subTest(actual_version=actual):
                self.refuse(source=self.source_for_profile(version=actual), source_profile="sh1de-201-height")
        for profile in (None, True, "legacy", "sh1de-201", "unknown"):
            with self.subTest(profile=profile):
                self.refuse(source=legacy, source_profile=profile)
        for active_size in (160, 200):
            with self.subTest(active_size=active_size):
                self.refuse(source=self.source_for_profile(active_size=active_size),
                            target=self.template_for_size(active_size), active_size=active_size,
                            source_profile="sh1de-201-height")
        for active_size, role in ((400, (0, 0)), (400, (3, 0)), (300, (0, 3)), (300, (2, 1)),
                                  (400, b"short")):
            with self.subTest(active_size=active_size, role=role):
                self.refuse(source=self.source_for_profile(active_size=active_size, role=role),
                            target=self.template_for_size(active_size), active_size=active_size,
                            source_profile="sh1de-201-height")
        directory = layout(legacy)["directory_offset"]
        self.refuse(source=changed(legacy, directory, 4036), source_profile="sh1de-201-height")
        # A selected profile must not mask a mismatched source raw size or the
        # independent target header/raw size pair.
        self.refuse(source=self.source_for_profile(active_size=300), source_profile="sh1de-201-height")
        self.refuse(source=legacy, target=self.template_for_size(300), source_profile="sh1de-201-height")

    def test_legacy_height_profile_keeps_each_full_plane_crc_and_extent_contract(self):
        original = self.source_for_profile()
        options = {"source_profile": "sh1de-201-height"}
        for target, data, identities in ((False, original, (1005, 1045)),
                                          (True, self.target_bytes, (3005, 3045))):
            for identity in identities:
                row = section(data, identity, target)
                old_crc = struct.unpack_from("<I", data, row["absolute_offset"] + 8)[0]
                invalid = changed(data, row["absolute_offset"] + 8, old_crc ^ 1)
                with self.subTest(target=target, section=identity, failure="crc"):
                    self.refuse(source=original, target=invalid, **options) if target else self.refuse(source=invalid, **options)
        for identity in (1005, 1045):
            values = {1005: self.source_height, 1045: self.source_default}
            for raw in (False, True):
                entries = [compressed(section_id, (value[:-1] if section_id == identity else value))
                           for section_id, value in values.items()]
                if raw:
                    entries = [(section_id, 0, len(values[section_id]), values[section_id]) if section_id == identity else entry
                               for section_id, entry in zip(values, entries)]
                invalid = self.source_for_profile(height_entries=entries)
                with self.subTest(section=identity, failure="raw" if raw else "short"):
                    self.refuse(source=invalid, **options)
        for identity in (3005, 3045):
            values = {3005: self.target_height, 3045: self.target_default}
            values[identity] = values[identity][:-1]
            invalid, _ = target_fixture(entries=[(1050, 0, struct.pack("<I", 400)),
                (3005, 1, values[3005]), (3045, 1, values[3045])], sixth=bytes(80) + struct.pack("<I", 400))
            with self.subTest(section=identity, failure="target-short"):
                self.refuse(source=original, target=invalid, **options)

    def test_legacy_transfer_changes_only_two_height_sections_and_keeps_false_scope_flags(self):
        original = self.source_for_profile(active_size=300)
        template = self.template_for_size(300)
        self.source.write_bytes(original)
        self.template.write_bytes(template)
        receipt = height.transfer_heights(self.source, self.template, self.output, active_size=300,
                                          source_profile="sh1de-201-height")
        result = self.output.read_bytes()
        self.assertEqual((receipt["source_version"], receipt["source_profile"], receipt["source_role"]),
                         (201, "sh1de-201-height", [3, 1]))
        self.assertEqual(receipt["map"]["replaced_sections"], [3005, 3045])
        before, after = layout(template, True), layout(result, True)
        self.assertEqual(result[:after["directory_offset"]], template[:before["directory_offset"]])
        self.assertEqual(result[-before["opaque_tail_bytes"]:], template[-before["opaque_tail_bytes"]:])
        for old, new in zip(before["sections"], after["sections"]):
            if old["id"] not in (3005, 3045):
                self.assertEqual(template[old["absolute_offset"]:old["absolute_offset"] + old["stored_bytes"]],
                                 result[new["absolute_offset"]:new["absolute_offset"] + new["stored_bytes"]])
        for identity, values, target in ((3005, self.source_height, self.target_height),
                                         (3045, self.source_default, self.target_default)):
            self.assertEqual(rewrite.read_section(self.output, identity),
                             height.embed_height_layer(values, target, active_size=300))
        for key in ("full_map_converted", "native_loading_verified", "gameplay_verified"):
            self.assertIs(receipt[key], False)
        self.assertEqual((self.source.read_bytes(), self.template.read_bytes()), (original, template))

    def test_legacy_profile_preserves_no_overwrite_alias_and_protected_output_rules(self):
        original = self.source_for_profile()
        self.source.write_bytes(original)
        sentinel = b"existing independent map"
        self.output.write_bytes(sentinel)
        options = {"source_profile": "sh1de-201-height"}
        for output in (self.output, self.source, self.template):
            with self.subTest(output=output.name), self.assertRaises((ValueError, OSError)):
                height.transfer_heights(self.source, self.template, output, **options)
        self.assertEqual(self.output.read_bytes(), sentinel)
        self.assertEqual((self.source.read_bytes(), self.template.read_bytes()), (original, self.target_bytes))
        self.output.unlink()
        protected = self.root / "protected"
        protected.mkdir()
        self.output = protected / "new.map"
        self.refuse(source=original, protected_roots=(protected,), **options)

    def test_legacy_profile_refuses_input_mutation_during_encoding_without_restoring_foreign_changes(self):
        original = self.source_for_profile()
        encode = height.encode_dcl_runs
        for changing_source in (True, False):
            self.source.write_bytes(original)
            self.template.write_bytes(self.target_bytes)
            altered = self.source if changing_source else self.template
            before = altered.read_bytes()
            def mutate(data, **options):
                altered.write_bytes(before + b"concurrent change")
                return encode(data, **options)
            with self.subTest(source=changing_source), patch.object(height, "encode_dcl_runs", side_effect=mutate):
                with self.assertRaises((ValueError, OSError)):
                    height.transfer_heights(self.source, self.template, self.output, source_profile="sh1de-201-height")
            self.assertFalse(self.output.exists())
            self.assertEqual(altered.read_bytes(), before + b"concurrent change")
            stable = self.template if changing_source else self.source
            self.assertEqual(stable.read_bytes(), self.target_bytes if changing_source else original)
            self.assertEqual(list(self.root.rglob(".shc-rewrite-*")), [])


if __name__ == "__main__":
    unittest.main()
