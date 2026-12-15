"""Reading one tick's records. Playing needs the game."""

from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_play_check as check
from test_shcde_map_rewrite import fixture as map_fixture


def record(kind, number, state=0):
    row = [0] * check.RECORD_WORDS
    row[0], row[5], row[8] = kind, number, state
    return row


def handover_save(owner, visibility, granary):
    """Synthetic single-player restart envelope, two buildings and one marker."""
    buildings = bytearray(2 * 812)
    for start, kind, player, x, y in [(0, 41, owner, 394, 387), (812, 19 if granary else 0, 1, 384, 393)]:
        struct.pack_into("<2H2xH", buildings, start + 0xD0, 2, kind, player)
        struct.pack_into("<2H", buildings, start + 0xEE, x, y)
    marker = struct.pack("<4i144x", 391, 410, 168691, visibility)
    data, directory = map_fixture([(4013, 1, bytes(buildings)), (1096, 0, marker)])
    restart = struct.pack("<BiBBBi", 5, 1, 0, 0, 0, 5) + b"a.map"
    return data[:directory - 4] + struct.pack("<I", len(restart)) + restart + bytes(4) + data[directory:]


class HandoverTests(unittest.TestCase):
    def test_running_clock_cannot_count_as_triggered_restart(self):
        count, rows = struct.pack("<I", 22), bytearray(200 * 228)
        for index, action, condition, amount in ((0, 8, 24, 1), (4, 6, 0, 0), (5, 7, 24, 1)):
            struct.pack_into("<7I", rows, index * 228, 0, 1146, 3, 0, 0, action, 1)
            struct.pack_into("<I", rows, index * 228 + 28 + condition * 4, 0x01000000 | amount)
        check.handover.check_events(count, rows)
        for size, data in ((struct.pack("<I", 201), rows), (count, rows[:-1])):
            with self.assertRaises(ValueError):
                check.handover.check_events(size, data)
        struct.pack_into("<I", rows, 4 * 228 + 28, 0)
        with self.assertRaises(ValueError):
            check.handover.check_events(count, rows)

    def test_both_ceded_saves_and_building_access_required(self):
        with TemporaryDirectory() as directory:
            work = Path(directory)
            (work / "resumed").mkdir()
            (work / "saved-game.sav").write_bytes(handover_save(7, 3, False))
            (work / "after.sav").write_bytes(handover_save(1, 1, False))
            after = work / "resumed" / "after.sav"
            after.write_bytes(handover_save(1, 1, True))
            start = {"wood": 0, "meat": 0, "date": [1146, 0]}
            report = {"start": start, "end": {"wood": 100},
                      "resume": {"resumed": True, "start": start, "end": {"wood": 95}}}
            check.handover.verify(report, work)
            self.assertEqual(report["castle_before"]["keep_owner"], 7)
            self.assertEqual(report["resume"]["castle_after"]["keep_owner"], 1)
            for values in ((7, 1, True), (1, 3, True), (1, 1, False)):
                with self.subTest(values=values):
                    after.write_bytes(handover_save(*values))
                    with self.assertRaises(ValueError):
                        check.handover.verify(report, work)

    def test_missing_marker_refuses_before_starting_the_engine(self):
        with patch.object(check.rewrite, "read_section", return_value=bytes(160)), patch.object(check, "Game") as game:
            with self.assertRaisesRegex(ValueError, "marker"):
                check.play(None, None, None, 8000, False, "mission52")
            game.assert_not_called()

    def test_intermediate_trigger_is_not_a_terminal_victory_or_a_stationary_clock(self):
        start = {"date": (1146, 0), "goods": {"wood": 0}, "submode": 10, "outcomes": []}
        for state in (start, {**start, "outcomes": ["victory"]}):
            game = Mock()
            game.step.return_value = state
            with self.assertRaises(ValueError):
                check.handover.finish(game, start, 2, False)
            game.build.assert_not_called()


class PlayCheckTests(unittest.TestCase):
    def test_rejects_incomplete_drawing_records_before_decoding(self):
        game = object.__new__(check.Game)
        game.ticks = Mock()
        game.ticks.run.return_value = 2
        game.ticks.buffers = {"data": Mock(count=2 * check.RECORD_WORDS - 1)}
        with self.assertRaisesRegex(ValueError, "Drawing records"):
            game.step()

    def test_first_mission_rejects_mismatched_goal_or_supplies_before_play(self):
        rows = bytearray(228 * 200)
        struct.pack_into("<7I", rows, 0, 2, 1066, 3, 0, 0, 0, 1)
        struct.pack_into("<HBB", rows, 28 + 5 * 4, 20, 12, 1)
        struct.pack_into("<HBB", rows, 28 + 7 * 4, 40, 2, 1)
        supplies = bytearray(100)
        struct.pack_into("<i36xi", supplies, 8, 35, 18)
        sections = {1058: supplies, 1062: struct.pack("<i", 3), 1063: rows}
        with patch.object(check.rewrite, "read_section", side_effect=lambda path, tag, **kw: sections[tag]):
            check.check_mission1("converted.map")
            for data, pos in ((rows, 28 + 5 * 4), (rows, 28 + 7 * 4 + 3), (supplies, 8)):
                with self.subTest(position=pos):
                    data[pos] ^= 1
                    with self.assertRaises(ValueError):
                        check.check_mission1("converted.map")
                    data[pos] ^= 1

    def test_production_requires_real_progress_in_both_runs_and_matching_checkpoint(self):
        def run(resumed):
            return {"resumed": resumed, "outcome": "victory", "ticks": 4000,
                    "start": {"date": [1066, 2], "wood": 16, "meat": 18},
                    "end": {"date": [1066, 8], "wood": 40, "meat": 20}}

        check.verify_production({**run(False), "resume": run(True)})
        for resumed in (False, True):
            for part, key, value in (("start", "meat", 19), ("start", "date", [1066, 3]),
                                     ("end", "wood", 39), ("end", "meat", 19), ("end", "date", [1066, 2]),
                                     (None, "ticks", 0), (None, "outcome", None), (None, "outcome", "defeat")):
                with self.subTest(resumed=resumed, part=part, field=key):
                    report = {**run(False), "resume": run(True)}
                    side = report["resume"] if resumed else report
                    (side[part] if part else side)[key] = value
                    with self.assertRaises(ValueError):
                        check.verify_production(report)

    def test_worker_exit_and_timeout_fail_the_parent_even_if_a_report_exists(self):
        with patch.object(check.subprocess, "run") as launch, patch.object(Path, "read_text") as data:
            launch.return_value = Mock(returncode=2, stderr="engine failure")
            with self.assertRaisesRegex(ValueError, "engine failure"):
                check.run_worker(Path("game"), Path("map"), Path("work"), 10, True, False)
            options = launch.call_args.kwargs
            self.assertEqual(options["stdin"], check.subprocess.DEVNULL)
            if sys.platform == "win32":
                self.assertTrue(options["creationflags"] & check.subprocess.CREATE_NO_WINDOW)
                self.assertTrue(options["creationflags"] & check.subprocess.BELOW_NORMAL_PRIORITY_CLASS)
            launch.side_effect = check.subprocess.TimeoutExpired("worker", 1)
            with self.assertRaisesRegex(ValueError, "timed out"):
                check.run_worker(Path("game"), Path("map"), Path("work"), 10, True, False)
            data.assert_not_called()

    def test_terminal_record_during_opening_wait_stops_play_without_saving(self):
        terminal = {"outcomes": ["defeat"], "events": [], "submode": 13, "date": (1066, 2),
                    "goods": {"wood": 0, "meat": 0}}
        game = object.__new__(check.Game)
        game.events = {}
        game.step = Mock(side_effect=[terminal])
        game.start, game.save = Mock(), Mock()
        with patch.object(check, "Game", return_value=game):
            result = check.play(None, None, None, 2, False)
        self.assertEqual((result["outcome"], result["ticks"]), ("defeat", 0))
        game.save.assert_not_called()

    def test_reload_observes_the_first_tick_before_deliveries(self):
        state = {"outcomes": [], "events": [], "submode": 10, "date": (1066, 2),
                 "goods": {"wood": 11, "meat": 18}}
        game = object.__new__(check.Game)
        game.events = {}
        game.resume = Mock()
        game.step = Mock(side_effect=[state, {**state, "goods": {"wood": 15, "meat": 18}}])
        with patch.object(check, "Game", return_value=game):
            report = check.play(None, None, None, 1, True)
        self.assertEqual((report["start"]["wood"], report["end"]["wood"]), (11, 15))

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
