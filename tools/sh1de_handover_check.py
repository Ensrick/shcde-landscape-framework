"""Controlled mission52 handover test for the isolated Crusader play checker.

Only the preflighted opening is driven. The starting army gets a single
ground order. Continuing a save must not need another selection or move.
"""
from ctypes import c_int32, POINTER, string_at
import struct

import sh1de_checkpoint as checkpoint
import sh1de_scenario_transport as scenario
import shcde_map_rewrite as rewrite
from shcde_native_replay import need


MARKER = (391, 410, 168691)
KEEP = (394, 387)
UNIT_STRIDE, BUILDING_STRIDE = 1168, 812
LIMIT = checkpoint.LIMIT


def check_events(count, events):
    """The marker must resume an explicitly stopped clock, as well as cede the castle."""
    need(count == struct.pack("<I", 22) and len(events) == scenario.EVENT_CAPACITY * scenario.TARGET_STRIDE,
         "Expected mission52's 22 events and complete Crusader event table.")
    for slot, action, expected in ((0, 8, {24: 1}), (4, 6, {0: 0}), (5, 7, {24: 1})):
        row = struct.unpack_from("<57I", events, slot * scenario.TARGET_STRIDE)
        active = {index: value & 0xFFFFFF for index, value in enumerate(row[7:]) if value >> 24}
        need(row[:7] == (0, 1146, scenario.EVENT, 0, 0, action, 1) and active == expected,
             "Expected mission52's castle, calendar stop and marker restart rules.")


def army_for_handover(path):
    """Admit only the converted marker, cession, time-on trigger and formation."""
    def section(tag):
        return rewrite.read_section(path, tag, max_section_bytes=LIMIT)

    markers = section(scenario.MAP_MARKERS)
    need(scenario.MARKER_ROW.unpack_from(markers) == (*MARKER, 3),
         "Expected mission52's disappearing first marker. Reconvert from the original.")
    check_events(section(scenario.EVENT_COUNT), section(scenario.EVENT_RECORDS))
    units, ids = section(3015), []
    need(len(units) == 10_000 * UNIT_STRIDE, "Unexpected Crusader unit table.")
    for start in range(UNIT_STRIDE, len(units), UNIT_STRIDE):
        owner = units[start + scenario.TARGET_UNIT_PLAYER]
        kind, = struct.unpack_from("<H", units, start + 142)
        if owner == 1 and 22 <= kind <= 28:
            x, y = struct.unpack_from("<2H", units, start + 196)
            need(371 <= x <= 405 and 500 <= y <= 513, "Unexpected starting formation.")
            ids.append(start // UNIT_STRIDE)
    need(len(ids) == 22, "Expected 22 starting combatants.")
    return ids


def march(game, army):
    """Replay the stock box-select and ground-order input sequence, one tick per input."""
    i, p = c_int32, POINTER(c_int32)
    select = game.editor.bind("DLL_TroopSelection", i, i, i, i, i, p, i, i, i, p, i, i, i, i, p)
    ids, empty = (i * len(army))(*army), (i * 1)(0)

    def order(mouse, focus, *, down=0, up=0, box=0, dragging=0):
        px, py = (460, 360) if box else (20, 30)
        select(mouse, down, up, len(army) if box else 0, ids if box else empty,
               box, dragging, 0, empty, px, py, 1, len(army) if mouse == 1 else 0, ids)
        need(not game.step(focus=focus)["outcomes"], "Scenario ended while issuing the move.")

    order(1, (371, 500))
    for _ in range(2):
        order(2, (405, 513), box=1, dragging=1)
    order(3, (405, 513), box=1)
    destination = 391, 412
    order(0, destination)
    game.editor.start_action(0)
    order(0, destination, down=1)
    order(0, destination)
    order(0, destination, up=1)
    for _ in range(6):
        order(0, destination)
    count, = struct.unpack_from("<i", string_at(game.ticks.buffers["retData"].pointer, 104), 100)
    need(count == len(army), "Selection did not reach the engine.")


def read_handover(path):
    """Inspect the worker's castle, marker and granary without modifying its save."""
    sections = checkpoint.read_save(path, scenario.MAP_MARKERS, 4013)
    marker = scenario.MARKER_ROW.unpack_from(sections[scenario.MAP_MARKERS])
    need(marker[:3] == MARKER, "The marker moved or disappeared from the save.")
    buildings = sections[4013]
    owners, granary = [], False
    for start in range(0, len(buildings) - BUILDING_STRIDE + 1, BUILDING_STRIDE):
        alive, kind, owner = struct.unpack_from("<2H2xH", buildings, start + 0xD0)
        if alive != 2:
            continue
        xy = struct.unpack_from("<2H", buildings, start + 0xEE)
        if kind == 41 and xy == KEEP:
            owners.append(owner)
        if kind == 19 and owner == 1 and xy == (384, 393):
            granary = True
    need(len(owners) == 1, "Expected the authored castle at its original site.")
    return {"keep_owner": owners[0], "marker_state": marker[3], "granary": granary}


def finish(game, state, ticks, resumed):
    """The direct control leaves the wood untouched. On reload also test building access."""
    need(state["date"] == (1146, 0) and state["goods"]["wood"] == 0 and not state["outcomes"],
         "Expected a January checkpoint before cession.")
    elapsed, placed = 0, False
    while elapsed < ticks:
        state = game.step()
        elapsed += 1
        need(not state["outcomes"], "The scenario ended before the handover.")
        if resumed and not placed and state["submode"] == 49:
            need(elapsed + 11 <= ticks, "Insufficient tick budget to place the granary.")
            state = game.build(80, 386, 395, settle=10)
            elapsed += 11
            need(not state["outcomes"] and state["submode"] != 49, "Granary placement failed.")
            placed = True
        if state["date"] != (1146, 0):
            need(state["date"] == (1146, 1) and placed == resumed, "Unexpected clock or placement state.")
            return state, elapsed
    raise ValueError("The marker did not release the calendar.")


def verify(report, work):
    """Require a transferred castle, and verify the granary in the reloaded save."""
    replay = report["resume"]
    need(replay["resumed"] and report["start"] == replay["start"], "Handover checkpoint changed.")
    before = read_handover(work / "saved-game.sav")
    need(before == {"keep_owner": 7, "marker_state": 3, "granary": False}, "Invalid pre-cession save.")
    report["castle_before"] = before
    for run, folder, resumed in ((report, work, False), (replay, work / "resumed", True)):
        after = read_handover(folder / "after.sav")
        need(after == {"keep_owner": 1, "marker_state": 1, "granary": resumed},
             "The keep, marker state or granary did not survive the handover.")
        need(run["end"]["wood"] == (95 if resumed else 100), "Unexpected handover wood inventory.")
        run["castle_after"] = after
