"""Known event records built from original numbers, without game data."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_gold_objectives as objectives


def sh1_records():
    records = bytearray(37_600)
    for offset, action, gold in ((0, 0, 123), (188, 1, 456)):
        struct.pack_into("<iiihhiihBB", records, offset, 0, 1066, 3, 0, 0, 0, action, 1, 0, 0)
        struct.pack_into("<hBB", records, offset + 44, gold, 0, 1)
    return records


class GoldObjectiveTests(unittest.TestCase):
    def test_distinct_record_order_thresholds_and_fixed_date_transfer(self):
        source = sh1_records()
        selected = objectives.decode_objectives(b"\x02\x00\x00\x00", source)
        self.assertEqual(selected, (objectives.GoldObjective(123, "win"), objectives.GoldObjective(456, "lose")))
        target = objectives.encode_objectives(selected, bytes(4), bytes(45_600))
        self.assertEqual(target[1062], b"\x02\x00\x00\x00")
        events = target[1063]
        for offset, action, gold in ((0, 0, 123), (228, 1, 456)):
            self.assertEqual(struct.unpack_from("<i", events, offset + 4), (1181,))
            self.assertEqual(struct.unpack_from("<i", events, offset + 20), (action,))
            self.assertEqual(struct.unpack_from("<hBB", events, offset + 44), (gold, 0, 1))
            self.assertEqual(events[offset + 188:offset + 228], bytes(40))
        self.assertEqual(events[456:], bytes(45_600 - 456))
        self.assertEqual(source, sh1_records())

    def test_dated_repeating_or_completed_events_and_additional_conditions_refuse(self):
        for offset, value in ((0, 1), (4, 1), (8, 2), (12, 1), (26, 1), (31, 1), (46, 1), (47, 0)):
            with self.subTest(offset=offset):
                source = sh1_records()
                source[offset] = value
                with self.assertRaisesRegex(ValueError, "source event|Source event"):
                    objectives.decode_objectives(b"\x01\x00\x00\x00", source)

    def test_rejects_out_of_bounds_source_threshold_and_shape(self):
        source = sh1_records()
        struct.pack_into("<h", source, 44, 25001)
        for count, records in ((bytes(3), source), (struct.pack("<I", 201), source),
                               (struct.pack("<I", 1), source[:-1]), (struct.pack("<I", 1), source)):
            with self.subTest(count=count, length=len(records)), self.assertRaises(ValueError):
                objectives.decode_objectives(count, records)

    def test_target_must_be_empty_and_capacity_is_bounded(self):
        goal = objectives.GoldObjective(1, "win")
        for count, records in ((struct.pack("<I", 1), bytes(45_600)),
                               (bytes(4), b"\x01" + bytes(45_599)), (bytes(4), bytes(45_599))):
            with self.subTest(count=count, length=len(records)), self.assertRaisesRegex(ValueError, "empty"):
                objectives.encode_objectives((goal,), count, records)
        with self.assertRaises(ValueError):
            objectives.encode_objectives((goal,) * 201, bytes(4), bytes(45_600))

    def test_ordinary_starting_gold_preserves_every_other_target_good(self):
        source = struct.pack("<25i", *([0] * 15 + [500] + [0] * 9))
        target = struct.pack("<25i", *range(25))
        replacement, amount = objectives.transfer_starting_gold(source, target)
        expected = list(range(25))
        expected[15] = 500
        self.assertEqual(struct.unpack("<25i", replacement), tuple(expected))
        self.assertEqual(amount, 500)

    def test_preserved_source_year_is_written_into_each_native_event(self):
        selected = objectives.decode_objectives(struct.pack("<I", 2), sh1_records())
        result = objectives.encode_objectives(selected, bytes(4), bytes(45_600), target_year=1066)
        self.assertEqual(struct.unpack_from("<i", result[1063], 4), (1066,))
        self.assertEqual(struct.unpack_from("<i", result[1063], 232), (1066,))

    def test_starting_gold_refuses_unverified_size_and_amount(self):
        for source, target in ((bytes(96), bytes(100)), (bytes(100), bytes(96)),
                               (struct.pack("<25i", *([0] * 15 + [-1] + [0] * 9)), bytes(100))):
            with self.subTest(source_size=len(source), target_size=len(target)), self.assertRaises(ValueError):
                objectives.transfer_starting_gold(source, target)
