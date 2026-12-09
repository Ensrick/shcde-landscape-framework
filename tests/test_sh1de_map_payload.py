"""Original synthetic sections plus blast's public eight-byte example; no game data."""
from dataclasses import FrozenInstanceError
import io
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_map_payload as payload
from test_sh1de_map_inventory import fixture

# Generated independently from upstream blast's fixed canonical tables, then
# checked against its compiled C decoder. This encodes bytes(range(256)), not art.
CODED_VECTOR = bytes.fromhex(
    "01062009fc811ff0053ec01b78014fe0019718b8033722e00a5c803370028ec001d8033b600b6c8035b002248125b000e6c00c987a50c20126a000c620874d48000b6c7c291e4c5c090e3616260c0c74e8d0801148a08105e2c0508c2a12ba2850a108400c4c3e328f8b04a21c360b110cc8a083062290401854600011e83b4c06dda6512916082198644327814c531519023c787020054110007a4017e800128038200688022280302004080202003fc007f0023c0037c00570021c003bc006b0022c0033c00430020c003d4007d00234003540055002140039400690022400314004100204003e8007e002380036800560026da00534810650076a4015a80065a0041481029007724016c80069200524810410076240148800612004048100e0077c8017f0006ec00538010760076c8015b00066c004180103a007748016d00018801a4007d000544005a000c80012a004100104001e800314002c0003400372400648012800128000c001300014000180012000100008f807")
PUBLIC_VECTOR = bytes.fromhex("00048224258f807f")
LENGTHS = (2, 3, 3, 3, 4, 4, 4, 5, 5, 5, 5, 6, 6, 6, 7, 7)
DISTANCES = (2,) + (4,) * 2 + (5,) * 4 + (6,) * 15 + (7,) * 26 + (8,) * 16
BASE = (3, 2, 4, 5, 6, 7, 8, 9, 10, 12, 16, 24, 40, 72, 136, 264)
EXTRA = (0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 3, 4, 5, 6, 7, 8)


class Writer:
    """Tiny fixture encoder, independent canonical-code generation (not a decoder)."""
    def __init__(self, dictionary=6):
        self.bits = []
        self.dictionary = dictionary
        self.put(0, 8)
        self.put(dictionary, 8)

    def put(self, value, width):
        self.bits.extend((value >> bit) & 1 for bit in range(width))

    def symbol(self, lengths, symbol):
        code = 0
        for width in range(1, 14):
            for current, length in enumerate(lengths):
                if length != width:
                    continue
                if current == symbol:
                    self.bits.extend(((code >> bit) & 1) ^ 1 for bit in range(width - 1, -1, -1))
                    return
                code += 1
            code <<= 1
        raise AssertionError("No fixture code")

    def literal(self, value):
        self.put(0, 1)
        self.put(value, 8)

    def match(self, length, distance=1):
        self.put(1, 1)
        symbol = next(i for i, (base, extra) in enumerate(zip(BASE, EXTRA)) if base <= length < base + (1 << extra))
        self.symbol(LENGTHS, symbol)
        self.put(length - BASE[symbol], EXTRA[symbol])
        if length != 519:
            extra = 2 if length == 2 else self.dictionary
            self.symbol(DISTANCES, (distance - 1) >> extra)
            self.put((distance - 1) & ((1 << extra) - 1), extra)

    def finish(self):
        self.match(519)
        return bytes(sum(bit << shift for shift, bit in enumerate(self.bits[i:i + 8])) for i in range(0, len(self.bits), 8))


def literals(data, dictionary=6):
    writer = Writer(dictionary)
    for value in data:
        writer.literal(value)
    return writer.finish()


def compressed(section_id, data, encoded=None, crc=None):
    encoded = literals(data) if encoded is None else encoded
    checksum = zlib.crc32(data) & 0xFFFFFFFF if crc is None else crc
    return section_id, 1, len(data), struct.pack("<III", len(data), len(encoded), checksum) + encoded


def map_bytes(entries):
    return fixture(entries=entries)[0]


class PayloadTests(unittest.TestCase):
    def test_public_blast_example_and_all_coded_literal_values(self):
        self.assertEqual(payload.decode_dcl(PUBLIC_VECTOR, 13), b"AIAIAIAIAIAIA")
        self.assertEqual(payload.decode_dcl(CODED_VECTOR, 256), bytes(range(256)))
        # The end marker leaves one unspecified padding bit, not a whole byte.
        self.assertEqual(payload.decode_dcl(PUBLIC_VECTOR[:-1] + b"\xff", 13), b"AIAIAIAIAIAIA")

    def test_literal_modes_dictionary_headers_and_empty_stream(self):
        for dictionary in (4, 5, 6):
            for data in (b"", bytes(range(256))):
                with self.subTest(dictionary=dictionary, length=len(data)):
                    self.assertEqual(payload.decode_dcl(literals(data, dictionary), len(data)), data)

    def test_overlapping_maximum_match_and_two_byte_distance_rule(self):
        for dictionary in (4, 5, 6):
            writer = Writer(dictionary)
            writer.literal(65)
            writer.match(518, 1)
            writer.match(2, 1)
            self.assertEqual(payload.decode_dcl(writer.finish(), 521), b"A" * 521)

    def test_full_dictionary_lookback(self):
        writer = Writer(6)
        source = bytes(range(256)) * 16
        for value in source:
            writer.literal(value)
        writer.match(10, 4096)
        self.assertEqual(payload.decode_dcl(writer.finish(), 4106), source + source[:10])

    def test_literal_encoder_is_deterministic_and_inverse_for_every_dictionary(self):
        for dictionary in (4, 5, 6):
            for data in (b"", b"\x00", bytes(range(256)), b"repeat\xff" * 585):
                with self.subTest(dictionary=dictionary, length=len(data)):
                    encoded = payload.encode_dcl_literals(data, dictionary=dictionary)
                    self.assertEqual(encoded, literals(data, dictionary))
                    self.assertEqual(encoded, payload.encode_dcl_literals(data, dictionary=dictionary))
                    self.assertEqual(payload.decode_dcl(encoded, len(data)), data)
                    self.assertEqual(len(encoded), 2 + (len(data) * 9 + 23) // 8)
        self.assertEqual(payload.encode_dcl_literals(b""), b"\x00\x06\x01\xff")

    def test_literal_encoder_handles_selected_section_size_without_optimization(self):
        data = bytes(range(256)) * 1536  # 384 KiB synthetic bytes, below 400 KiB.
        encoded = payload.encode_dcl_literals(data)
        self.assertEqual(encoded[:2], b"\x00\x06")
        self.assertEqual(payload.decode_dcl(encoded, len(data)), data)

    def test_literal_encoder_refuses_limits_before_allocation_and_mutable_inputs(self):
        data = b"synthetic section"
        size = 2 + (len(data) * 9 + 23) // 8
        with patch.object(payload, "bytearray", side_effect=AssertionError("allocated"), create=True) as allocate:
            for options in ({"max_input_bytes": len(data) - 1}, {"max_output_bytes": size - 1},
                            {"max_input_bytes": 0}, {"dictionary": True}, {"dictionary": 3}, {"dictionary": 7}):
                with self.subTest(options=options), self.assertRaises(payload.PayloadError):
                    payload.encode_dcl_literals(data, **options)
            allocate.assert_not_called()
        for mutable in (bytearray(data), memoryview(bytearray(data)).toreadonly()):
            with self.assertRaisesRegex(payload.PayloadError, "immutable"):
                payload.encode_dcl_literals(mutable)
        self.assertEqual(payload.encode_dcl_literals(memoryview(data)), payload.encode_dcl_literals(data))

    def test_run_encoder_uses_longest_matches_and_literal_short_tails(self):
        # Explicit expected partitions pin this encoder's documented greedy
        # 3..518 rule, without reading its private tokenizer or code tables.
        partitions = {0: (), 1: (1,), 2: (1, 1), 3: (1, 1, 1), 4: (1, 3),
                      518: (1, 517), 519: (1, 518), 520: (1, 518, 1),
                      521: (1, 518, 1, 1), 522: (1, 518, 3), 1037: (1, 518, 518)}
        for dictionary in (4, 5, 6):
            for size, parts in partitions.items():
                with self.subTest(dictionary=dictionary, size=size):
                    writer = Writer(dictionary)
                    for part in parts:
                        writer.literal(65) if part == 1 else writer.match(part, 1)
                    encoded = payload.encode_dcl_runs(b"A" * size, dictionary=dictionary)
                    self.assertEqual(encoded, writer.finish())
                    self.assertEqual(payload.decode_dcl(encoded, size), b"A" * size)

    def test_run_encoder_keeps_other_patterns_literal_and_deterministic(self):
        data = bytes(range(256)) + b"aaabbbccc" + bytes(range(255, -1, -1))
        for dictionary in (4, 5, 6):
            encoded = payload.encode_dcl_runs(data, dictionary=dictionary)
            self.assertEqual(encoded, payload.encode_dcl_literals(data, dictionary=dictionary))
            self.assertEqual(payload.encode_dcl_runs(data, dictionary=dictionary), encoded)
            self.assertEqual(payload.decode_dcl(encoded, len(data)), data)

    def test_run_encoder_compacts_synthetic_event_sized_and_large_equal_buffers(self):
        for size in (45600, 393216):
            data = b"\x00" * size
            encoded = payload.encode_dcl_runs(data, max_output_bytes=size)
            self.assertLess(len(encoded), size // 10)
            self.assertEqual(payload.decode_dcl(encoded, size), data)

    def test_run_encoder_enforces_output_policy_before_allocation(self):
        data = bytes(range(256))
        with patch.object(payload, "bytearray", side_effect=AssertionError("allocated"), create=True) as allocate:
            for options in ({"max_input_bytes": len(data) - 1}, {"max_output_bytes": len(data)},
                            {"max_output_bytes": 0}, {"dictionary": True}, {"dictionary": 7}):
                with self.subTest(options=options), self.assertRaises(payload.PayloadError):
                    payload.encode_dcl_runs(data, **options)
            allocate.assert_not_called()
        with self.assertRaisesRegex(payload.PayloadError, "immutable"):
            payload.encode_dcl_runs(memoryview(bytearray(data)).toreadonly())
        self.assertEqual(payload.encode_dcl_runs(memoryview(data)), payload.encode_dcl_runs(data))

    def test_bad_headers_truncation_distance_length_and_trailer_refuse(self):
        for encoded in (b"\x02\x04", b"\x00\x03", b"\x00\x07", PUBLIC_VECTOR + b"\x00"):
            with self.subTest(encoded=encoded):
                with self.assertRaises(payload.PayloadError):
                    payload.decode_dcl(encoded, 13)
        for size in range(len(PUBLIC_VECTOR)):
            with self.subTest(prefix=size), self.assertRaises(payload.PayloadError):
                payload.decode_dcl(PUBLIC_VECTOR[:size], 13)
        for expected in (12, 14):
            with self.subTest(expected=expected), self.assertRaises(payload.PayloadError):
                payload.decode_dcl(PUBLIC_VECTOR, expected)
        writer = Writer()
        writer.match(3, 1)
        with self.assertRaisesRegex(payload.PayloadError, "distance"):
            payload.decode_dcl(writer.finish(), 3)

    def test_limits_and_immutable_input_are_checked(self):
        for value in (0, -1, True, payload.MAX_SECTION_BYTES + 1):
            with self.subTest(limit=value), self.assertRaises(payload.PayloadError):
                payload.decode_dcl(PUBLIC_VECTOR, 13, max_output_bytes=value)
        for data in (bytearray(PUBLIC_VECTOR), memoryview(bytearray(PUBLIC_VECTOR)).toreadonly()):
            with self.assertRaisesRegex(payload.PayloadError, "immutable"):
                payload.decode_dcl(data, 13)
        with self.assertRaisesRegex(payload.PayloadError, "input"):
            payload.decode_dcl(PUBLIC_VECTOR, 13, max_input_bytes=7)
        with self.assertRaisesRegex(payload.PayloadError, "output"):
            payload.decode_dcl(PUBLIC_VECTOR, 13, max_output_bytes=12)

    def test_compressed_crc_and_raw_size_have_distinct_claims(self):
        data = map_bytes([(1, 0, 3, b"raw"), compressed(2, b"AIAIAIAIAIAIA", PUBLIC_VECTOR)])
        raw = payload.read_section_stream(io.BytesIO(data), len(data), 1)
        self.assertEqual(raw.data, b"raw")
        self.assertTrue(raw.raw_size_validated)
        self.assertFalse(raw.crc_verified)
        self.assertIsNone(raw.declared_crc32)
        self.assertIsNone(raw.actual_crc32)
        verified = payload.read_section_stream(io.BytesIO(data), len(data), 2)
        self.assertTrue(verified.crc_verified)
        self.assertFalse(verified.raw_size_validated)
        self.assertEqual(verified.declared_crc32, zlib.crc32(verified.data))
        self.assertEqual(verified.semantic_mapping, "unknown")
        corrupt = map_bytes([compressed(2, b"AIAIAIAIAIAIA", PUBLIC_VECTOR, crc=0)])
        with self.assertRaisesRegex(payload.PayloadError, "CRC-32") as failure:
            payload.read_section_stream(io.BytesIO(corrupt), len(corrupt), 2)
        self.assertEqual(failure.exception.kind, "crc_mismatch")

    def test_section_limit_refuses_before_bulk_payload_read(self):
        data = map_bytes([(1, 0, 4096, b"x" * 4096)])
        structure = payload.maps.inspect_stream(io.BytesIO(data), len(data))
        class ObservedStream(io.BytesIO):
            def __init__(self, data):
                super().__init__(data)
                self.reads = []
            def read(self, count=-1):
                self.reads.append((self.tell(), count))
                return super().read(count)
        stream = ObservedStream(data)
        with self.assertRaisesRegex(payload.PayloadError, "limit"):
            payload.read_section_stream(stream, len(data), 1, max_output_bytes=1024)
        self.assertFalse(any(offset >= structure["payload_offset"] for offset, count in stream.reads))

    def test_owned_reader_parses_once_and_returns_immutable_records(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).resolve() / "synthetic.map"
            path.write_bytes(map_bytes([(1, 0, 3, b"raw"), compressed(2, b"test")]))
            with patch.object(payload.maps, "inspect_stream", wraps=payload.maps.inspect_stream) as parse:
                with payload.SectionReader(path) as reader:
                    first = reader.read(1)
                    self.assertEqual(reader.read(2).data, b"test")
                    self.assertIsInstance(reader.sections, tuple)
                    self.assertEqual(reader.directory_version, 154)
                    with self.assertRaises(FrozenInstanceError):
                        first.data = b"changed"
                    with self.assertRaises(FrozenInstanceError):
                        reader.sections[0].absolute_offset = 0
                self.assertEqual(parse.call_count, 1)
            with self.assertRaisesRegex(payload.PayloadError, "closed"):
                reader.read(1)

    def test_mutation_between_and_during_reads_refuses_without_partial_return(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).resolve() / "synthetic.map"
            original = map_bytes([(1, 0, 3, b"raw")])
            path.write_bytes(original)
            with self.assertRaisesRegex(payload.PayloadError, "changed"):
                with payload.SectionReader(path) as reader:
                    before = path.stat()
                    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 1000000))
                    reader.read(1)
            path.write_bytes(original)
            with self.assertRaisesRegex(payload.PayloadError, "changed"):
                with payload.SectionReader(path) as reader:
                    actual_read = payload._read
                    def mutate(*args):
                        result = actual_read(*args)
                        before = path.stat()
                        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 1000000))
                        return result
                    # Controlled mutation after payload read, before its identity
                    # bookend; no timing/thread assumption or product hook added.
                    with patch.object(payload, "_read", side_effect=mutate):
                        reader.read(1)

    def test_missing_id_invalid_file_and_limit_leave_no_open_reader(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).resolve() / "synthetic.map"
            path.write_bytes(map_bytes([(1, 0, 1, b"x")]))
            with payload.SectionReader(path) as reader:
                for section_id in (2, True, "1"):
                    with self.assertRaises(payload.PayloadError):
                        reader.read(section_id)
            with self.assertRaisesRegex(payload.PayloadError, "limit"):
                payload.read_section_file(path, 1, max_input_bytes=0)
            path.write_bytes(b"invalid")
            with self.assertRaises(payload.maps.PreflightError):
                payload.SectionReader(path)
            # Windows rejects deletion of a leaked ordinary Python file handle.
            path.unlink()


if __name__ == "__main__":
    unittest.main()
