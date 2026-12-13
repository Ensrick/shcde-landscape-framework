"""Reading one tick's records. Playing needs the game."""

from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_play_check as check


def record(kind, number, state=0):
    row = [0] * check.RECORD_WORDS
    row[0], row[5], row[8] = kind, number, state
    return row


class PlayCheckTests(unittest.TestCase):
    def test_outcomes_and_events_are_told_apart(self):
        rows = [record(3, -1, 1), record(12, 8), record(12, 400), record(12, -1, 1), record(12, -1, 2)]
        words = [word for row in rows for word in row]
        self.assertEqual(check.outcomes_and_events(words, len(rows)), (["victory", "defeat"], [400]))
        self.assertEqual(check.outcomes_and_events(words, 2), ([], []))

    def test_finds_the_standing_keep_of_player_one(self):
        table = bytearray(check.TARGET_STRIDE * 4)
        for index, alive, kind, owner, x in ((0, 2, 41, 2, 300), (1, 1, 41, 1, 310), (2, 2, 41, 1, 320)):
            start = index * check.TARGET_STRIDE
            struct.pack_into("<2H", table, start + 0xD0, alive, kind)
            struct.pack_into("<H", table, start + 0xD6, owner)
            struct.pack_into("<2H", table, start + 0xEE, x, 400)
        self.assertEqual(check.keep_of_player_one(bytes(table)), (320, 400))
        self.assertIsNone(check.keep_of_player_one(bytes(check.TARGET_STRIDE)))

    def test_tries_the_nearest_places_first(self):
        cells = list(check.rings((400, 400), range(0, 30, 10), 10))
        self.assertEqual(cells[0], (400, 400))
        self.assertEqual(len(cells), len(set(cells)), 25)
        reach = [max(abs(x - 400), abs(y - 400)) for x, y in cells]
        self.assertEqual(reach, sorted(reach))


if __name__ == "__main__":
    unittest.main()
