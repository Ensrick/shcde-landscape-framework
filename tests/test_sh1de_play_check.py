"""Reading one tick's records. Playing needs the game."""

from contextlib import redirect_stderr
from io import StringIO
import json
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


class CastleReliefTests(unittest.TestCase):
    exercise = check.handover.CastleRelief

    def test_staged_delivery_and_selection_must_resolve_before_building(self):
        def sample(wood, mode, month=1):
            return {"date": (1156, month), "goods": {"wood": wood}, "submode": mode, "outcomes": []}

        game = Mock()
        game.step.side_effect = ([sample(20, 61), sample(100, 61)] + [sample(100, 61)] * 2
                                 + [sample(100, 49)] * 160 + [sample(95, 10, 9)])
        game.place.return_value = (379, 365), sample(95, 10)
        with patch.object(check.handover, "selected_count", return_value=8), \
                patch.object(check.handover, "select_and_order") as order:
            state, elapsed, _ = self.exercise.finish(game, sample(0, 61), 176, Path("proof"))
        self.assertEqual((elapsed, state["date"]), (176, (1156, 9)))
        self.assertEqual(order.call_args.args[1], [])
        self.assertIsNone(order.call_args.args[-1])
        game.place.assert_called_once()

        # A stale troop selection prevents access to the mandatory granary.
        game.reset_mock()
        game.step.side_effect = None
        game.step.return_value = sample(100, 61)
        with patch.object(check.handover, "selected_count", return_value=0), self.assertRaises(ValueError):
            self.exercise.finish(game, sample(0, 61), 8000, Path("proof"))
        game.place.assert_not_called()

    def test_wave_must_have_the_authored_force_and_only_one_invasion(self):
        events = bytearray(228 * 200)
        wave = 11 * 228
        struct.pack_into("<17I", events, wave, 9, 1156, 1, 0, 150, 15, 10, 20, 10, 20, 40, 5, 10, 10, 4, 0, 1)
        struct.pack_into("<I", events, wave + 80, 5)
        struct.pack_into("<I", events, wave + 164, 1)
        self.exercise.check_wave(events)
        for offset in (wave + 40, wave + 12, 8):
            events[offset] ^= 1
            with self.assertRaises(ValueError):
                self.exercise.check_wave(events)
            events[offset] ^= 1

    def test_capture_without_living_lord_or_with_a_pending_loss_is_not_success(self):
        storage = check.handover.storage
        marker = struct.pack("<4I144x", 386, 363, 132482, 1)
        sites = bytearray(812 * 2)
        for start, kind, x, y in [(0, 41, 383, 357), (812, 19, 377, 363)]:
            struct.pack_into("<2H2xH", sites, start + 0xd0, 2, kind, 1)
            struct.pack_into("<2H", sites, start + 0xee, x, y)
        players = bytearray(storage.PLAYER * 2)
        struct.pack_into("<I", players, storage.PLAYER + storage.BALANCE + 4, 95)
        actors = bytearray(1168 * 10000)
        struct.pack_into("<2H6xBxI", actors, 1168 + 140, 2, 55, 1, 7)
        struct.pack_into("<i", actors, 1168 + 968, 150000)
        events, results = bytearray(228 * 200), bytearray(160 * 200)
        for slot in (0, 6, 7):
            struct.pack_into("<I", events, slot * 228 + 12, 1)
        for slot in (3, 6, 7):
            struct.pack_into("<I", results, slot * 160 + 24 * 4, 2)
        sections = {1062: struct.pack("<I", 12), 1063: events, 1064: results, 1096: marker,
                    3015: actors, 4013: sites, storage.PLAYERS: players}

        def verify():
            return self.exercise.evidence(Path("granary.sav"), transferred=True, invaded=False)

        with patch.object(check.handover.checkpoint, "read_save", return_value=sections), \
                patch.object(self.exercise, "check_wave"):
            self.assertEqual(verify()["wood"], 95)
            for slot, index in ((3, 31), (4, 12), (5, 2)):
                offset = slot * 160 + index * 4
                results[offset] = 1
                with self.assertRaises(ValueError):
                    verify()
                results[offset] = 0
            struct.pack_into("<i", actors, 1168 + 968, 0)
            with self.assertRaises(ValueError):
                verify()


class PairedReloadTests(unittest.TestCase):
    @staticmethod
    def state(month=0, mode=10, outcomes=()):
        return {"submode": mode, "date": (1106, month), "outcomes": list(outcomes),
                "goods": {"wood": 10, "meat": 0}}

    def observe(self, *states, budget=None):
        game = Mock()
        game.step.side_effect = states
        game.inventory.return_value = [0] * 24
        path = Path("proof")
        with patch.object(check, "Game", return_value=game):
            result = check.play(None, path / "saved-game.sav", path, 123, True,
                                compare_ticks=budget or len(states))["observations"]
        game.advance.assert_not_called()
        self.assertEqual(game.step.call_count, len(states))
        names = ["first.sav"] if len(states) == 1 else ["first.sav", "last.sav"]
        self.assertEqual([call.args[0].name for call in game.save.call_args_list], names)
        return result

    def compare(self, left, right, budget):
        empty = {1062: bytes(4), 1063: bytes(228 * 200), 1064: bytes(160 * 200)}
        with patch.object(check.replay.saved, "read_save", return_value=empty), \
                patch.object(check.replay, "describe", return_value={"timeline": check.replay.saved.timeline(
                    empty[1062], empty[1063])}):
            return check.replay.compare(Path("proof"), left, right, budget)

    def test_first_step_or_early_terminal_is_never_skipped(self):
        win = self.state(outcomes=["victory"])
        first = self.observe(win, budget=10)
        self.assertTrue(self.compare(first, first, 10)["observations_match"])
        later = self.observe(self.state(), win, budget=10)
        diff = self.compare(first, later, 10)
        self.assertFalse(diff["observations_match"])
        self.assertEqual(diff["first"]["differences"], ["outcomes"])
        self.assertEqual(diff["last"]["differences"], ["tick"])
        single = self.observe(self.state())
        self.assertTrue(self.compare(single, single, 1)["observations_match"])
        blocked = self.observe(self.state(mode=49))
        self.assertEqual(self.compare(single, blocked, 1)["first"]["differences"], ["submode"])

    def test_calendar_change_inside_equal_endpoints_fails(self):
        early = self.observe(self.state(), self.state(1), self.state(1))
        late = self.observe(self.state(), self.state(), self.state(1))
        result = self.compare(early, late, 3)
        self.assertEqual(result["first"]["differences"] + result["last"]["differences"], [])
        self.assertFalse(result["observations_match"])

    def test_equally_incomplete_paths_cannot_match(self):
        sample = self.observe(self.state(), self.state())
        for broken in (None, {**sample, "calendar": []}, {**sample, "calendar": [[1, 1106, 0], [1, 1106, 1]]},
                       {**sample, "last": {**sample["last"], "goods": [0] * 23}},
                       {**sample, "last": {**sample["last"], "outcomes": ["victory", "defeat"]}},
                       {**sample, "first": {**sample["first"], "outcomes": ["defeat"]}},
                       {**sample, "last": {**sample["last"], "tick": 1, "outcomes": ["defeat"]}}):
            with self.assertRaises(ValueError):
                self.compare(broken, broken, 2)

    def test_checkpoint_uses_placement_mode_at_save_time(self):
        for before, after in ((10, 49), (49, 10)):
            game = Mock(events={})
            game.advance.return_value = self.state(mode=before)
            game.place_first_buildings.return_value = ([], self.state(mode=before))
            game.step.side_effect = [self.state(mode=after), self.state()]
            game.inventory.return_value = [0] * 24
            with patch.object(check, "Game", return_value=game), \
                    patch.object(check.rewrite, "read_section", return_value=bytes(812)):
                result = check.play(None, None, Path("proof"), 1, False, compare_ticks=1)
            self.assertEqual(result["still_waiting"], after == 49)
            self.assertEqual(game.save.called, after == 10)
            self.assertEqual("observations" in result, after == 10)

    def test_mismatch_writes_evidence_but_no_success_file(self):
        with TemporaryDirectory() as directory:
            base = Path(directory)
            game, source, out = base / "game", base / "test.map", base / "check"
            game.mkdir()
            source.touch()
            def worker(*args):
                args[2].mkdir()
                return {"saved": True, "still_waiting": False, "observations": {}}
            with patch.object(check, "run_worker", side_effect=worker), redirect_stderr(StringIO()), \
                    patch.object(check.replay, "compare", return_value={"observations_match": False}):
                self.assertEqual(check.main(["--game-root", str(game), "--map", str(source), "--work-dir",
                                             str(out), "--compare-reload", "1"]), 2)
            self.assertFalse(json.loads((out / "reload-comparison.json").read_text())["observations_match"])
            self.assertFalse((out / "play.json").exists())

    def test_physical_evidence_distinguishes_replacement_movement_damage_and_ownership(self):
        units = bytearray(10000 * 1168)
        buildings = bytearray(4000 * 812)
        struct.pack_into("<2H2xH", buildings, 0xd0, 2, 41, 1)
        struct.pack_into("<2H", buildings, 0xee, 390, 410)
        struct.pack_into("<2H6xBxI40x2H", units, 1168 + 140, 2, 22, 1, 54, 400, 401)
        struct.pack_into("<i", units, 1168 + 968, 5000)
        sections = {4013: buildings, 3015: units, 1096: bytes(160), 1062: bytes(4),
                    1063: bytes(228 * 200), 1064: bytes(160 * 200)}
        baseline = check.replay.describe(sections)
        self.assertEqual(baseline["actor_identities"]["by_kind"], {22: 1})
        for data, offset, key in ((buildings, 0xd6, "building_sites"), (units, 1168 + 152, "actor_identities"),
                                  (units, 1168 + 196, "actor_positions"), (units, 1168 + 968, "actor_health")):
            data[offset] ^= 1
            now = check.replay.describe(sections)
            self.assertEqual([k for k in now if now[k] != baseline[k]], [key])
            data[offset] ^= 1

    def test_same_event_rows_cannot_hide_a_lost_objective_after_reload(self):
        # Castle ownership and clearance are independent condition results.
        # The event flags and all other sampled fields still match.
        row = bytearray(160 * 200)
        struct.pack_into("<I", row, 3 * 160 + 24 * 4, 2)
        struct.pack_into("<I", row, 4 * 160, 9)  # Outside the active event range.
        before = {1062: struct.pack("<I", 4), 1063: bytes(228 * 200), 1064: bytes(row),
                  1096: bytes(160), 3015: bytes(10000 * 1168), 4013: bytes(4000 * 812)}
        struct.pack_into("<I", row, 3 * 160 + 31 * 4, 1)
        after = {**before, 1064: bytes(row)}
        run = self.observe(self.state())
        with patch.object(check.replay.saved, "read_save", side_effect=[before, after, before]):
            result = check.replay.compare(Path("proof"), run, run, 1)
        self.assertFalse(result["observations_match"])
        self.assertEqual(result["checkpoint_condition_results"], [[3, 24, 2]])
        self.assertEqual(result["first"]["differences"], ["condition_results"])
        self.assertEqual(result["first"]["uninterrupted"]["condition_results"], [[3, 24, 2], [3, 31, 1]])
        with self.assertRaises(ValueError):
            check.replay.describe({**before, 1064: row[:-1]})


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
        rows = [record(3, -1, 1), record(12, 8), record(12, 400), record(12, -1, 0),
                record(12, -1, -1), record(12, -1, 1), record(12, -1, 2)]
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
