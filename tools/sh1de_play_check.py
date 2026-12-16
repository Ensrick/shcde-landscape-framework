"""Play a converted map in Crusader's own engine without a window, save it, and play on from the save.

    py -3 tools/sh1de_play_check.py --game-root CRUSADER --map converted.map --work-dir NEW-DIR [--ticks 8000]

Run it after sh1de_convert_map.py. It reports whether the map starts, how far the calendar
gets, selected drawing notifications and the outcome, and whether a saved game continues in a fresh
process. By default only the opening keep and granary are placed. Use --verify-mission1
on the first converted military mission to produce its goods and require victory both
before and after a fresh reload. Use --verify-mission52 for a marker-triggered castle
handover or --verify-mission53 to test the assault, transfer and arrival
of the counterattack. Use --compare-reload N to compare uninterrupted and reloaded play
for N additional steps after the initial --ticks budget. Both paths stop at
the first terminal outcome. The game installation and the map are only read.
"""
import argparse
from ctypes import c_int32, c_uint8, c_void_p, string_at
import json
import os
from pathlib import Path
import struct
import subprocess
import sys

import sh1de_handover_check as handover
import sh1de_replay_compare as replay
import sh1de_scenario_transport as scenario
import shcde_map_rewrite as rewrite
import shcde_native_replay as native
from sh1de_output_paths import checked_output

OUTCOME_RECORD, RECORD_WORDS, PLACE_KEEP_FIRST, PLACE_GRANARY_FIRST = 12, 21, 13, 49
KEEP_TOOL, GRANARY_TOOL = 61, 80
KEEPS, BUILDINGS, TARGET_STRIDE = range(40, 45), 4013, 812
REPORTED_EVERY_TICK = (8, 15)  # standing conditions the engine repeats, not events
WARM_UP_TICKS = 30
WORKER_SECONDS = 120
HUNTER, WOODCUTTER = 78, 51
MISSION1_BUILDINGS = ((KEEP_TOOL, 400, 400), (GRANARY_TOOL, 392, 392), (HUNTER, 382, 387), (HUNTER, 386, 391),
                      (WOODCUTTER, 389, 398), (WOODCUTTER, 390, 409), (WOODCUTTER, 393, 402))


def check_mission1(path):
    """Check the goal and starting goods before using the fixed construction sites."""
    def section(tag):
        return rewrite.read_section(path, tag, max_section_bytes=64 * 1024)

    events = section(scenario.EVENT_RECORDS)
    native.need(section(scenario.EVENT_COUNT) == struct.pack("<i", 3)
                and len(events) == scenario.TARGET_STRIDE * scenario.EVENT_CAPACITY,
                "Expected the first converted military mission's three events.")
    row = struct.unpack_from("<57I", events)
    # Packed condition = enabled byte, goods slot, 16-bit count (most significant first).
    conditions = [0] * 50
    conditions[5], conditions[7] = (1 << 24) | (12 << 16) | 20, (1 << 24) | (2 << 16) | 40
    native.need(row[:7] == (2, 1066, scenario.EVENT, 0, 0, 0, 1) and row[7:] == tuple(conditions),
                "Expected the mission1 victory conditions of 40 wood and 20 meat.")
    goods = struct.unpack("<25i", section(1058))
    native.need((goods[2], goods[12]) == (35, 18), "Unexpected mission1 starting supplies.")


def outcomes_and_events(words, count):
    """Filtered drawing notifications. Some saved events produce no notification."""
    outcomes, events = [], []
    for start in range(0, count * RECORD_WORDS, RECORD_WORDS):
        if words[start] == OUTCOME_RECORD:
            number = words[start + 5]
            # Match CampaignRuntime.ConsumeResult. Only positive states
            # retire a mission. A nonterminal record must not stop the loop.
            if number == -1 and words[start + 8] > 0:
                outcomes.append("victory" if words[start + 8] == 1 else "defeat")
            elif number >= 0 and number not in REPORTED_EVERY_TICK:
                events.append(number)
    return outcomes, events


def keep_of_player_one(table):
    for start in range(0, len(table) - TARGET_STRIDE + 1, TARGET_STRIDE):
        alive, kind = struct.unpack_from("<2H", table, start + 0xD0)
        if alive == 2 and kind in KEEPS and struct.unpack_from("<H", table, start + 0xD6)[0] == 1:
            return struct.unpack_from("<2H", table, start + 0xEE)
    return None


def rings(middle, reaches, step):
    """Cells ``step`` apart on squares around ``middle``, nearest square first."""
    for reach in reaches:
        side = range(-reach, reach + 1, step)
        for x, y in dict.fromkeys([(a, b) for a in side for b in (-reach, reach)] + [(b, a) for a in side for b in (-reach, reach)]):
            yield middle[0] + x, middle[1] + y


class Game:
    def __init__(self, game_root, work_dir):
        self.editor = native.NativeEditor(game_root, work_dir)
        self.events = {}
        self.ticks = native._Ticks(self.editor)
        self.ticks.time_limit = WORKER_SECONDS - 5
        self.command = self.editor.bind("DLL_GameAction", c_int32, *(c_int32,) * 4)

    def _started(self, status, reply):
        reply.check()
        ready, size = struct.unpack("<2i", string_at(reply.pointer, 8))
        native.need(status > 0 and ready == 1 and size > 0, "Crusader did not start the map.")

    def start(self, path):
        begin = self.editor.bind("DLL_PreInitMap_Invasion", None, c_int32, c_int32, c_void_p)
        load = self.editor.bind("DLL_LoadMapToPlay", c_int32, c_int32, c_void_p, c_int32, c_void_p, c_int32,
                                c_void_p, c_int32, *(c_int32,) * 4)
        name = path.name.encode("utf8")
        restart = struct.pack("<BiBBBi", 5, 1, 0, 0, 0, len(name)) + name
        begin(1, len(restart), restart)
        full, short = str(path).encode("utf-16-le"), path.name.encode("utf-16-le")
        reply = native._GuardedBuffer(c_uint8, 512)
        self._started(load(-1, full, len(full), reply.pointer, 0, short, len(short), 0, -1, 0, 0), reply)
        self.command(1045, 1, 1, 0)

    def resume(self, path):
        full, reply = str(path).encode("utf-16-le"), native._GuardedBuffer(c_uint8, 512)
        self._started(self.editor.load_map(full, len(full), reply.pointer, 0), reply)

    def step(self, *, focus=None):
        self.ticks.log.clear()
        count = self.ticks.run("play", focus=focus)
        drawings = self.ticks.buffers["data"]
        native.need(0 <= count <= drawings.count // RECORD_WORDS, "Drawing records exceed the play buffer.")
        outcomes, events = outcomes_and_events(drawings.pointer, count)
        state = string_at(self.ticks.buffers["retData"].pointer, 1440)
        submode, = struct.unpack_from("<i", state, 932)
        month, year = struct.unpack_from("<2h", state, 1430)
        for number in events:
            self.events[year, month, number] = None
        wood, meat = struct.unpack_from("<i36xi", state, 8)
        return {"date": (year, month), "submode": submode, "outcomes": outcomes, "events": events,
                "goods": {"wood": wood, "meat": meat}}

    def advance(self, count):
        """Stop on the first terminal record, even during an opening wait."""
        for _ in range(count):
            state = self.step()
            if state["outcomes"]:
                break
        return state

    def inventory(self):
        """Capture the 24 player goods from the same PlayState as the current tick."""
        return list(struct.unpack("<25i", string_at(self.ticks.buffers["retData"].pointer, 100))[1:])

    def build(self, tool, x, y, *, settle):
        """Use the in-game preview and press, paying the ordinary cost."""
        self.editor.set_player(1)
        native.need(self.editor.start_action(tool) == tool, f"Could not start construction tool {tool}.")
        native.need(not self.step()["outcomes"], "The scenario ended before construction.")
        self.editor.action(tool, x, y, 0, 1, 1, 1, 0)
        self.editor.action(tool, x, y, 0, 1, 1, 0, 1)
        return self.advance(settle)

    def start_production(self, state):
        """Give normal construction orders, with no editor placement or inventory edits."""
        for tool, x, y in MISSION1_BUILDINGS:
            expected = {KEEP_TOOL: PLACE_KEEP_FIRST, GRANARY_TOOL: PLACE_GRANARY_FIRST}.get(tool, 10)
            native.need(not state["outcomes"] and state["submode"] == expected,
                        f"Unexpected construction state before tool {tool} at {x},{y}.")
            # The starting stock arrives over several ticks. Ordering earlier
            # can leave the last woodcutter unbuilt despite a valid site.
            state = self.build(tool, x, y, settle=220 if tool == GRANARY_TOOL else 45)
        native.need(not state["outcomes"], "The scenario ended during construction.")
        return self.advance(60)

    def place(self, waiting_for, tool, cells, state):
        """Click ``tool`` on ``cells`` until the map stops waiting for that building; return (cell, state)."""
        for x, y in cells:
            self.editor.set_player(1)
            self.editor.start_action(tool)
            state = self.step()
            if state["outcomes"]:
                return None, state
            for mouse in (1, 2, 2, 3):
                self.editor.action(tool, x, y, 1, 1, 0, 0, mouse)
                state = self.step()
                if state["outcomes"]:
                    return None, state
            if state["submode"] != waiting_for:
                return (x, y), state
        return None, state

    def place_first_buildings(self, keep, state):
        """Place the keep and the granary that the player must place first. The calendar stands still until then."""
        placed = []
        if state["submode"] == PLACE_KEEP_FIRST:
            middle = 400, 400
            keep, state = self.place(PLACE_KEEP_FIRST, KEEP_TOOL, rings(middle, range(0, 190, 10), 10), state)
            placed += ["keep"] if keep else []
            if not state["outcomes"]:
                state = self.advance(WARM_UP_TICKS)
        if keep and not state["outcomes"] and state["submode"] == PLACE_GRANARY_FIRST:
            cell, state = self.place(PLACE_GRANARY_FIRST, GRANARY_TOOL, rings(keep, range(8, 60, 4), 4), state)
            placed += ["granary"] if cell else []
        return placed, state

    def save(self, path):
        full = str(path).encode("utf-16-le")
        native.need(self.editor.save_map(full, len(full), 200, 200, -1, -1, 0, 0, 0) > 0 and path.is_file(),
                    "Crusader could not save the game.")


def checkpoint(state):
    return {"date": list(state["date"]), **state["goods"]}


def play(game_root, path, work_dir, ticks, resumed, exercise=None, compare_ticks=None):
    if exercise == "mission1" and not resumed:
        check_mission1(path)
    if exercise == "mission52" and not resumed:
        army = handover.army_for_handover(path)
    if exercise == "mission53" and not resumed:
        army = handover.CastleRelief.admit(path)
    game = Game(game_root, work_dir)
    (game.resume if resumed else game.start)(path)
    if resumed and compare_ticks is not None:
        # No warm-up. Both workers must observe the exact first post-save step.
        return {"resumed": True, "observations": replay.observe(game, work_dir, compare_ticks)}
    # Observe the first returned game state on load. Additional warm-up ticks
    # could change the inventory or date before the checkpoint comparison.
    state = game.advance(1 if resumed else WARM_UP_TICKS)
    report = {"resumed": resumed}
    if exercise == "mission52" and not resumed:
        native.need(not state["outcomes"] and state["date"] == (1146, 0), "Unexpected mission52 start.")
        handover.march(game, army)
        state = game.advance(1250)
        native.need(not state["outcomes"], "Mission ended before the checkpoint.")
        game.save(work_dir / "saved-game.sav")
        report.update(saved=True, troops_selected=len(army))
    elif exercise == "mission53" and not resumed:
        native.need(not state["outcomes"] and state["date"] == (1156, 1), "Unexpected mission53 start.")
        state, counts = handover.CastleRelief.approach(game, work_dir, army)
        report.update(saved=True, troops_selected=counts)
    elif exercise == "mission1" and not resumed:
        state = game.start_production(state)
        native.need(not state["outcomes"] and 0 < state["goods"]["wood"] < 40 and 0 < state["goods"]["meat"] < 20,
                    "Expected a running settlement below both thresholds at the save.")
        game.save(work_dir / "saved-game.sav")
        report.update(saved=True, orders=MISSION1_BUILDINGS)
    elif not resumed and not state["outcomes"] and state["submode"] in (PLACE_KEEP_FIRST, PLACE_GRANARY_FIRST):
        keep = keep_of_player_one(rewrite.read_section(path, BUILDINGS, max_section_bytes=64 * 1024 * 1024))
        report["placed_first"], state = game.place_first_buildings(keep, state)
    report["start"] = checkpoint(state)
    first, dates = state["date"], {state["date"]}
    done = 0
    if exercise == "mission52":
        state, done = handover.finish(game, state, ticks, resumed)
        game.save(work_dir / "after.sav")
        dates.add(state["date"])
    elif exercise == "mission53":
        state, done, dates = handover.CastleRelief.finish(game, state, ticks, work_dir)
        game.save(work_dir / "after.sav")
    else:
        while done < ticks and not state["outcomes"]:
            state = game.step()
            done += 1
            dates.add(state["date"])
    report.update(ticks=done, first_date=first, last_date=state["date"], months=len(dates),
                  events=[list(entry) for entry in game.events],
                  outcome=state["outcomes"][0] if state["outcomes"] else None)
    report["end"] = checkpoint(state)
    if not exercise and not resumed and not state["outcomes"]:
        # A handover can enter or leave placement mode during the initial run.
        report["still_waiting"] = state["submode"] in (PLACE_KEEP_FIRST, PLACE_GRANARY_FIRST)
        if compare_ticks is not None and report["still_waiting"]:
            return report
        game.save(work_dir / "saved-game.sav")
        report["saved"] = True
        if compare_ticks is not None:
            report["observations"] = replay.observe(game, work_dir, compare_ticks)
    return report


def verify_production(report):
    replay = report["resume"]
    native.need(replay["resumed"] and report["start"] == replay["start"],
                "Calendar or inventory differs on reload.")
    for run in (report, replay):
        end = run["end"]
        native.need(run["outcome"] == "victory" and end["wood"] >= 40 and end["meat"] >= 20
                    and end["date"] > run["start"]["date"] and run["ticks"] > 0,
                    "Mission1 needs native victory with both goods targets in each run.")


def run_worker(root, path, work, ticks, resumed, exercise, compare_ticks=None):
    # One engine per process. Release the first engine before starting the next.
    command = [sys.executable, "-B", str(Path(__file__).resolve()), "--game-root", str(root),
               "--map", str(path), "--work-dir", str(work), "--ticks", str(ticks),
               "--worker", "reload" if resumed else "start"]
    if exercise:
        command.append("--verify-" + exercise)
    if compare_ticks is not None:
        command.extend(("--compare-reload", str(compare_ticks)))
    # These workers step the simulation directly, without Unity or its audio
    # mixer. A GUI caller should not acquire a console or compete for input.
    flags = 0
    if os.name == "nt":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                creationflags=flags, timeout=WORKER_SECONDS)
    except subprocess.TimeoutExpired as error:
        raise ValueError(f"Play worker timed out after {WORKER_SECONDS} seconds.") from error
    native.need(result.returncode == 0, f"Play worker exited {result.returncode}: {result.stderr.strip()[-500:]}")
    report = json.loads((work / ("play.json" if resumed else "session.json")).read_text(encoding="utf-8"))
    native.need(report.get("resumed") is resumed, "Missing or incorrect play result.")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--game-root", required=True, type=Path, help="installed Crusader folder, only read")
    parser.add_argument("--map", required=True, type=Path, help="converted map, only read")
    parser.add_argument("--work-dir", required=True, type=Path, help="new folder for the saved game and play.json")
    parser.add_argument("--ticks", type=int, default=8000, help="game ticks to play; a month is 800")
    checks = parser.add_mutually_exclusive_group()
    checks.add_argument("--verify-mission1", dest="exercise", action="store_const", const="mission1",
                        help="produce wood and meat and require both victories")
    checks.add_argument("--verify-mission52", dest="exercise", action="store_const", const="mission52",
                        help="verify the opening castle handover before and after reloading")
    checks.add_argument("--verify-mission53", dest="exercise", action="store_const", const="mission53",
                        help="use the ram and verify castle transfer, construction and invasion after reload")
    checks.add_argument("--compare-reload", type=int, metavar="N",
                        help="compare 1 to 1600 more ticks on both paths, failing if their observations differ")
    parser.add_argument("--worker", choices=("start", "reload"), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.compare_reload is not None and not 1 <= args.compare_reload <= 1600:
        parser.error("--compare-reload requires between 1 and 1600 ticks.")
    work_dir = checked_output(args.work_dir, (args.game_root, args.map))
    native.need(not work_dir.exists() and work_dir.parent.is_dir(), "Use a new work folder under an existing folder.")
    native.need(args.ticks > 0, "Play at least one tick.")
    path = args.map.resolve(strict=True)
    root = args.game_root.resolve(strict=True)
    if args.worker:
        work_dir.mkdir()
        try:
            with native._isolated_working_directory(work_dir):
                result = play(root, path, work_dir, args.ticks, args.worker == "reload", args.exercise,
                              args.compare_reload)
            # Only the parent publishes play.json at the root, after any required replay.
            output = work_dir / ("play.json" if args.worker == "reload" else "session.json")
            output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        except (OSError, ValueError, struct.error) as error:
            print(f"Play check stopped: {error}", file=sys.stderr, flush=True)
            os._exit(2)  # A failed native call may leave threads that block a normal exit.
        return 0
    try:
        report = run_worker(root, path, work_dir, args.ticks, False, args.exercise, args.compare_reload)
        if args.compare_reload is not None:
            native.need(report.get("saved") and report.get("still_waiting") is False and not report.get("outcome"),
                        "Need a running settlement at the checkpoint. Adjust --ticks or the opening.")
        if report.get("saved"):
            budget = args.ticks if args.exercise else min(args.ticks, 1600)
            report["resume"] = run_worker(root, work_dir / "saved-game.sav", work_dir / "resumed",
                                          budget, True, args.exercise, args.compare_reload)
        if args.compare_reload is not None:
            result = replay.compare(work_dir, report.get("observations"), report["resume"].get("observations"),
                                    args.compare_reload)
            (work_dir / "reload-comparison.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
            native.need(result["observations_match"], "Different observations. See reload-comparison.json.")
            report["reload_observations_match"] = True
        if args.exercise == "mission1":
            verify_production(report)
            report["mission1_verified"] = True
        elif args.exercise == "mission52":
            handover.verify(report, work_dir)
            report["mission52_handover_verified"] = True
        elif args.exercise == "mission53":
            handover.CastleRelief.verify(report, work_dir)
            report["mission53_handover_verified"] = True
    except (OSError, ValueError, struct.error) as error:
        print(f"Play check stopped: {error}", file=sys.stderr, flush=True)
        return 2
    (work_dir / "play.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
