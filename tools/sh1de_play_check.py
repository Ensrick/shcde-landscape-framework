"""Play a converted map in Crusader's own engine without a window, save it, and play on from the save.

    py -3 tools/sh1de_play_check.py --game-root CRUSADER --map converted.map --work-dir NEW-DIR [--ticks 8000]

Run it after sh1de_convert_map.py. It reports whether the map starts, how far the calendar
gets, the events that fire and the outcome, and whether a saved game continues in a fresh
process. Nobody gives orders, so a castle that needs its player will fall. The game
installation and the map are only read.
"""
import argparse
from ctypes import c_int32, c_uint8, c_void_p, string_at
import json
import os
from pathlib import Path
import struct
import subprocess
import sys

import shcde_map_rewrite as rewrite
import shcde_native_replay as native
from sh1de_output_paths import checked_output

OUTCOME_RECORD, RECORD_WORDS, PLACE_KEEP_FIRST, PLACE_GRANARY_FIRST = 12, 21, 13, 49
KEEP_TOOL, GRANARY_TOOL = 61, 80
KEEPS, BUILDINGS, TARGET_STRIDE = range(40, 45), 4013, 812
REPORTED_EVERY_TICK = (8, 15)  # standing conditions the engine repeats, not events
WARM_UP_TICKS = 30


def outcomes_and_events(words, count):
    """The outcome and event records among one tick's drawing records."""
    outcomes, events = [], []
    for start in range(0, count * RECORD_WORDS, RECORD_WORDS):
        if words[start] == OUTCOME_RECORD:
            number = words[start + 5]
            if number == -1:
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
        self.ticks = native._Ticks(self.editor)
        self.ticks.tick_limit = self.ticks.time_limit = 10 ** 9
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

    def step(self):
        self.ticks.log.clear()
        count = self.ticks.run("play")
        outcomes, events = outcomes_and_events(self.ticks.buffers["data"].pointer, count)
        state = string_at(self.ticks.buffers["retData"].pointer, 1440)
        submode, = struct.unpack_from("<i", state, 932)
        month, year = struct.unpack_from("<2h", state, 1430)
        return {"date": (year, month), "submode": submode, "outcomes": outcomes, "events": events}

    def place(self, waiting_for, tool, cells, state):
        """Click ``tool`` on ``cells`` until the map stops waiting for that building; return (cell, state)."""
        for x, y in cells:
            self.editor.set_player(1)
            self.editor.start_action(tool)
            self.step()
            for mouse in (1, 2, 2, 3):
                self.editor.action(tool, x, y, 1, 1, 0, 0, mouse)
                state = self.step()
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
            for _ in range(WARM_UP_TICKS):
                state = self.step()
        if keep and state["submode"] == PLACE_GRANARY_FIRST:
            cell, state = self.place(PLACE_GRANARY_FIRST, GRANARY_TOOL, rings(keep, range(8, 60, 4), 4), state)
            placed += ["granary"] if cell else []
        return placed, state

    def save(self, path):
        full = str(path).encode("utf-16-le")
        native.need(self.editor.save_map(full, len(full), 200, 200, -1, -1, 0, 0, 0) > 0 and path.is_file(),
                    "Crusader could not save the game.")


def play(game_root, path, work_dir, ticks, resumed):
    game = Game(game_root, work_dir)
    (game.resume if resumed else game.start)(path)
    for _ in range(WARM_UP_TICKS):
        state = game.step()
    report = {"resumed": resumed}
    if state["submode"] in (PLACE_KEEP_FIRST, PLACE_GRANARY_FIRST) and not resumed:
        keep = keep_of_player_one(rewrite.read_section(path, BUILDINGS, max_section_bytes=64 * 1024 * 1024))
        report["placed_first"], state = game.place_first_buildings(keep, state)
        report["still_waiting"] = state["submode"] in (PLACE_KEEP_FIRST, PLACE_GRANARY_FIRST)
    first, dates, events = state["date"], {state["date"]}, []
    done = 0
    while done < ticks and not state["outcomes"]:
        state = game.step()
        done += 1
        dates.add(state["date"])
        events += [[*state["date"], number] for number in state["events"] if [*state["date"], number] not in events]
    report.update(ticks=done, first_date=first, last_date=state["date"], months=len(dates), events=events,
                  outcome=state["outcomes"][0] if state["outcomes"] else None)
    if not resumed and not state["outcomes"]:
        game.save(work_dir / "saved-game.sav")
        report["saved"] = True
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--game-root", required=True, type=Path, help="installed Crusader folder, only read")
    parser.add_argument("--map", required=True, type=Path, help="converted map, only read")
    parser.add_argument("--work-dir", required=True, type=Path, help="new folder for the saved game and play.json")
    parser.add_argument("--ticks", type=int, default=8000, help="game ticks to play; a month is 800")
    parser.add_argument("--resumed", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    work_dir = checked_output(args.work_dir, (args.game_root, args.map))
    native.need(not work_dir.exists() and work_dir.parent.is_dir(), "Use a new work folder under an existing folder.")
    native.need(args.ticks > 0, "Play at least one tick.")
    path = args.map.resolve(strict=True)
    work_dir.mkdir()
    try:
        with native._isolated_working_directory(work_dir):
            report = play(args.game_root, path, work_dir, args.ticks, args.resumed)
    except (OSError, ValueError) as error:
        print(f"Play check stopped: {error}", file=sys.stderr, flush=True)
        os._exit(2)  # A failed native call may leave threads that block a normal exit.
    if report.get("saved"):
        # A fresh process, because one process may load the engine only once.
        again = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--game-root", str(args.game_root), "--resumed",
                                "--map", str(work_dir / "saved-game.sav"), "--work-dir", str(work_dir / "resumed"),
                                "--ticks", str(min(args.ticks, 1600))], capture_output=True, text=True)
        saved = work_dir / "resumed" / "play.json"
        report["resume"] = json.loads(saved.read_text(encoding="utf-8")) if saved.is_file() else {"error": again.stderr.strip()[-300:]}
    (work_dir / "play.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if not args.resumed:
        print(json.dumps(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
