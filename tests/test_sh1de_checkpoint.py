"""Offline checkpoint and event evidence using synthetic invasion saves."""
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_checkpoint as checkpoint
from test_shcde_map_rewrite import fixture


def event(action, month=8, year=1106, *, flags=(0, 0), interval=0, repeats=0):
    return struct.pack("<3i2H2iH2B200x", month, year, 3, *flags, 0, action, 1, interval, repeats)


def table(*rows):
    return checkpoint.timeline(struct.pack("<I", len(rows)), b"".join(rows).ljust(200 * 228, b"\0"))


class CheckpointTests(unittest.TestCase):
    def test_restart_envelope_and_compressed_crc(self):
        count = struct.pack("<I", 1)
        records = event(25).ljust(200 * 228, b"\0")
        data, directory = fixture([(1063, 1, records), (1062, 0, count)])
        restart = struct.pack("<BiBBBi", 5, 1, 0, 0, 0, 5) + b"a.map"
        offset = directory - 4
        save = data[:offset] + struct.pack("<I", len(restart)) + restart + data[offset:]
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "save.sav"
            path.write_bytes(save)
            self.assertEqual(checkpoint.read_save(path, 1062, 1063), {1062: count, 1063: records})
            self.assertEqual(path.read_bytes(), save)
            with self.assertRaises(ValueError):
                checkpoint.read_save(path, 9999)
            for bad in (data, save[:5], save[:13], save[:offset + 8]):
                with self.assertRaises(ValueError):
                    path.write_bytes(bad)
                    checkpoint.read_save(path, 1063)
            crc = directory + 4 + len(restart) + 4036 + 8
            for position in (offset + 4, offset + 12, offset + 4 + len(restart), crc):
                bad = bytearray(save)
                bad[position] ^= 1
                path.write_bytes(bad)
                with self.subTest(position=position), self.assertRaises(ValueError):
                    checkpoint.read_save(path, 1063)

    def test_moving_repeat_can_leave_completion_flags_unchanged(self):
        # A repeat can leave a different event at its old index. The next
        # native due date is observed, never computed by adding the interval.
        cows = event(19, flags=(0, 1), interval=20, repeats=2)
        later = event(19, 7, 1108, flags=(0, 1), interval=20, repeats=1)
        earlier = event(25, 8, 1104, flags=(1, 0))
        shifted = [event(i, 0, 1107) for i in (2, 24, 7)]
        before = table(earlier, cows, *shifted)
        after = table(earlier, *shifted, later)
        result = checkpoint.compare_timeline(json.loads(json.dumps(before)), after)
        self.assertFalse(result["identical"])
        self.assertTrue(result["tail_unchanged"])
        self.assertEqual(result["unchanged"], 1)
        self.assertEqual(result["moved"], [[1, 4], [2, 1], [3, 2], [4, 3]])
        self.assertEqual(result["flag_changes"], [])
        self.assertEqual(result["rescheduled"], [
            {"before": 1, "after": 4, "from_date": [1106, 8], "to_date": [1108, 7],
             "from_repeat": 2, "to_repeat": 1}])

    def test_both_flag_words_and_kind_specific_payloads(self):
        wave = struct.pack("<7i200x", 0, 1106, 1, 0, 5, 4, 1)
        message = struct.pack("<5i208x", 0, 1106, 2, 0, 27)
        original = table(event(25), wave, message)
        row = original["rows"][1]
        self.assertEqual(row["troop_count"], 5)
        self.assertNotIn("repeat_count", row)
        self.assertEqual(original["rows"][2]["message_id"], 27)
        for kind in (wave, message):
            changed = bytearray(kind)
            changed[27] ^= 1
            result = checkpoint.compare_timeline(table(kind), table(changed))
            self.assertEqual(result["unmatched"], {"before": [0], "after": [0]})
            self.assertFalse(result["rescheduled"])
        later = table(event(25, flags=(1, 1)), wave, message)
        self.assertEqual(checkpoint.compare_timeline(original, later)["flag_changes"],
                         [{"before": 0, "after": 0, "from_flags": [0, 0], "to_flags": [1, 1]}])

    def test_ambiguous_repeats_and_unknown_changes_are_not_paired(self):
        earlier = table(event(19), event(19, month=9), event(24))
        later = table(event(19, month=10), event(24, interval=1))
        result = checkpoint.compare_timeline(earlier, later)
        self.assertEqual(result["ambiguous"], [{"before": [0, 1], "after": [0]}])
        self.assertEqual(result["unmatched"], {"before": [2], "after": [1]})
        self.assertFalse(result["rescheduled"])
        self.assertTrue(checkpoint.compare_timeline(earlier, earlier)["identical"])

    def test_tail_changes_and_table_bounds(self):
        before = table()
        after = checkpoint.timeline(bytes(4), bytes(200 * 228 - 1) + b"Z")
        result = checkpoint.compare_timeline(before, after)
        self.assertFalse(result["identical"])
        self.assertFalse(result["tail_unchanged"])
        self.assertEqual(result["rescheduled"], [])
        for count, length in ((bytes(3), 45600), (struct.pack("<I", 201), 45600), (bytes(4), 45599)):
            with self.assertRaises(ValueError):
                checkpoint.timeline(count, bytes(length))
