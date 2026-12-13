"""Original synthetic native-layout fixtures; no game maps or semantics committed."""
import binascii
import io
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import shcde_map_rewrite as rewrite
from test_sh1de_map_payload import literals


def fixture(entries=None, tail=b"opaque unparsed tail", sixth=b"preamble6"):
    entries = entries if entries is not None else [(1062, 0, b"old!"), (1063, 1, b"abcdefgh" * 5), (9999, 1, b"retained"), (1126, 0, b"keep")]
    prefix = struct.pack("<I", rewrite.MAGIC)
    for block in (b"radar", b"description", b"third", b"fourth", b"fifth", sixth):
        prefix += struct.pack("<I", len(block)) + block
    if sixth:
        prefix += b"\0" * 4
    arrays = [[0xAA000000 + a * 256 + i for i in range(200)] for a in range(5)]
    payload = bytearray()
    for i, (identity, flag, data) in enumerate(entries):
        encoded = literals(data) if flag else data
        stored = struct.pack("<III", len(data), len(encoded), binascii.crc32(data) & 0xFFFFFFFF) + encoded if flag else data
        for a, value in enumerate((len(data), len(stored), identity, flag, len(payload))):
            arrays[a][i] = value
        payload.extend(stored)
    words = [len(payload), len(entries), 236, 17, 29, 41, 53] + [v for a in arrays for v in a] + [0x12345678]
    return prefix + struct.pack("<1009I", 4036, *words) + payload + tail, len(prefix)


def changed(data, position, value):
    return data[:position] + struct.pack("<I", value) + data[position + 4:]


class RewriteTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / "original.map"
        self.output = self.root / "fresh.map"
        self.original, self.directory = fixture()
        self.source.write_bytes(self.original)

    def layout(self, data):
        return rewrite.inspect_stream(io.BytesIO(data), len(data))

    def stored(self, data, row):
        return data[row["absolute_offset"]:row["absolute_offset"] + row["stored_bytes"]]

    def clean_refusal(self, replacements, **options):
        with self.assertRaises((ValueError, OSError)):
            rewrite.rewrite_map(self.source, self.output, replacements, **options)
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.glob(".shc-rewrite-*")), [])

    def test_strict_layout_and_metadata_boundaries(self):
        result = self.layout(self.original)
        self.assertEqual((result["directory_tag"], result["directory_version"], result["directory_capacity"]), (4036, 236, 200))
        self.assertFalse(result["all_contents_verified"])
        first = self.directory + 4 + 7 * 4
        invalid = [(0, 0xFFFFFFFF), (self.directory, 2036), (self.directory + 12, 235),
                   (self.directory + 8, 201), (first + 2 * 200 * 4 + 4, 1062),
                   (first + 3 * 200 * 4, 2), (first + 4 * 200 * 4, 1),
                   (first + 200 * 4, 9999999), (self.directory + 4, result["payload_bytes"] + 1)]
        for position, value in invalid:
            with self.subTest(position=position, value=value), self.assertRaises(ValueError):
                self.layout(changed(self.original, position, value))
        for truncated in (self.original[:3], self.original[:self.directory + 200], self.original[:-len(b"opaque unparsed tail") - 1]):
            with self.assertRaises(ValueError):
                self.layout(truncated)
        with self.assertRaisesRegex(ValueError, "file limit"):
            rewrite.inspect_stream(io.BytesIO(b""), rewrite.MAX_FILE_BYTES + 1)

    def test_selected_payload_crc_and_raw_size_evidence(self):
        data, info = rewrite.read_section(self.source, 1063, with_info=True)
        self.assertEqual(data, b"abcdefgh" * 5)
        self.assertTrue(info["crc_verified"])
        self.assertEqual(info["actual_crc32"], info["declared_crc32"])
        raw, raw_info = rewrite.read_section(self.source, 1062, with_info=True)
        self.assertEqual(raw, b"old!")
        self.assertTrue(raw_info["raw_size_validated"])
        self.assertFalse(raw_info["crc_verified"])
        self.source.write_bytes(changed(self.original, info["absolute_offset"] + 8, info["declared_crc32"] ^ 1))
        with self.assertRaisesRegex(ValueError, "CRC-32 mismatch"):
            rewrite.read_section(self.source, 1063)
        self.clean_refusal({1063: b"ABCDEFGH" * 5})

    def test_rewrite_updates_only_allowed_directory_words_and_selected_payloads(self):
        before = self.layout(self.original)
        receipt = rewrite.rewrite_map(self.source, self.output, {1062: b"new!", 1063: b"87654321" * 5})
        result = self.output.read_bytes()
        after = self.layout(result)
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertEqual(result[:self.directory], self.original[:self.directory])
        self.assertEqual(result[-before["opaque_tail_bytes"]:], self.original[-before["opaque_tail_bytes"]:])
        self.assertEqual(rewrite.read_section(self.output, 1063), b"87654321" * 5)
        self.assertEqual(rewrite.read_section(self.output, 1062), b"new!")
        for old, new in zip(before["sections"], after["sections"]):
            self.assertEqual((old["id"], old["compression_flag"], old["uncompressed_bytes"]),
                             (new["id"], new["compression_flag"], new["uncompressed_bytes"]))
            if old["id"] not in (1062, 1063):
                self.assertEqual(self.stored(self.original, old), self.stored(result, new))
        old_directory = bytearray(self.original[self.directory:self.directory + 4036])
        new_directory = result[self.directory:self.directory + 4036]
        allowed = [4] + [4 + 4 * (7 + a * 200 + i) for a in (1, 4) for i in range(before["section_count"])]
        for position in allowed:
            old_directory[position:position + 4] = new_directory[position:position + 4]
        self.assertEqual(bytes(old_directory), new_directory)
        self.assertEqual(receipt["replaced_sections"], [1062, 1063])
        self.assertFalse(receipt["runtime_readiness_checked"])
        self.assertTrue(receipt["selected_source_checks"][1]["crc_verified"])

    def test_noop_preserves_original_representation_and_placeholder(self):
        data, _ = fixture([(1062, 0, b""), (1063, 1, b""), (9999, 1, b"zeros" * 20)], sixth=b"")
        self.source.write_bytes(data)
        rewrite.rewrite_map(self.source, self.output, {1063: b""}, compressor=lambda data: self.fail("Noop must not recompress"))
        self.assertEqual(self.output.read_bytes(), data)
        self.assertEqual(rewrite.read_section(self.output, 1063), b"")

    def test_bad_replacements_and_compressors_never_publish(self):
        for replacements, options in (({1062: b"short"}, {}), ({5555: b"old!"}, {}), ({True: b"old!"}, {}),
                                      ({1062: bytearray(b"new!")}, {}), ({1063: b"X" * 40}, {"max_section_bytes": 39}),
                                      ({1063: b"X" * 40}, {"compressor": lambda data: b"invalid"}),
                                      ({1063: b"X" * 40}, {"compressor": lambda data: literals(b"Y" * 40)})):
            with self.subTest(replacements=replacements, options=options):
                self.clean_refusal(replacements, **options)
        self.assertEqual(self.source.read_bytes(), self.original)

    def test_explicit_compressor_is_roundtrip_checked(self):
        with patch.object(rewrite, "encode_dcl_literals", side_effect=AssertionError("Use injected compressor")):
            rewrite.rewrite_map(self.source, self.output, {1063: b"X" * 40}, compressor=literals)
        self.assertEqual(rewrite.read_section(self.output, 1063), b"X" * 40)

    def test_stale_source_signature_refuses_before_temporary_output(self):
        signature = rewrite.maps.signature(self.source.lstat())
        self.source.write_bytes(self.original + b"other tail")
        with patch.object(rewrite.tempfile, "NamedTemporaryFile") as temporary:
            self.clean_refusal({1062: b"new!"}, expected_signature=signature)
            temporary.assert_not_called()

    def test_source_change_during_compression_never_publishes(self):
        def change(data):
            self.source.write_bytes(self.original + b"concurrent write")
            return literals(data)
        self.clean_refusal({1063: b"X" * 40}, compressor=change)

    def test_no_overwrite_concurrent_winner_and_partial_write_cleanup(self):
        link = os.link
        def win(source, destination):
            Path(destination).write_bytes(b"concurrent winner")
            link(source, destination)
        with patch.object(rewrite.os, "link", side_effect=win):
            with self.assertRaises(FileExistsError):
                rewrite.rewrite_map(self.source, self.output, {1062: b"new!"})
        self.assertEqual(self.output.read_bytes(), b"concurrent winner")
        self.assertEqual(list(self.root.glob(".shc-rewrite-*")), [])
        self.output.unlink()
        with patch.object(rewrite, "_copy", side_effect=OSError("synthetic disk failure")):
            self.clean_refusal({1062: b"new!"})

    def test_source_existing_output_and_protected_roots_refuse(self):
        with self.assertRaises(ValueError):
            rewrite.rewrite_map(self.source, self.source, {1062: b"new!"})
        self.output.write_bytes(b"existing user file")
        with self.assertRaises(ValueError):
            rewrite.rewrite_map(self.source, self.output, {1062: b"new!"})
        self.assertEqual(self.output.read_bytes(), b"existing user file")
        self.output.unlink()
        self.clean_refusal({1062: b"new!"}, protected_roots=(self.root,))

    def test_symlink_source_or_output_parent_refuses(self):
        alias = self.root / "alias.map"
        try:
            alias.symlink_to(self.source)
        except OSError as error:
            self.skipTest(str(error))
        with self.assertRaises(ValueError):
            rewrite.read_section(alias, 1062)
        directory = self.root / "alias"
        directory.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            rewrite.rewrite_map(self.source, directory / "fresh.map", {1062: b"new!"})


    def test_source_change_after_publication_does_not_report_false_failure(self):
        link = os.link
        def after_commit(source, destination):
            link(source, destination)
            self.source.write_bytes(self.original + b"later independent source edit")
        with patch.object(rewrite.os, "link", side_effect=after_commit):
            receipt = rewrite.rewrite_map(self.source, self.output, {1062: b"new!"})
        self.assertEqual(rewrite.read_section(self.output, 1062), b"new!")
        self.assertEqual(receipt["replaced_sections"], [1062])
        self.assertEqual(list(self.root.glob(".shc-rewrite-*")), [])
