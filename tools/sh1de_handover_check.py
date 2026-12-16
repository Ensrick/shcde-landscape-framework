"""Controlled castle handovers for the isolated Crusader play checker.

Mission52 uses one order. Mission53 also needs a working ram and an
explicit end to troop selection before the player can place a granary.
"""
from collections import Counter
from ctypes import c_int32, POINTER, string_at
import struct

import sh1de_checkpoint as checkpoint
import sh1de_crew_transport as crews
import sh1de_scenario_transport as scenario
import sh1de_storage_transport as storage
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


def selected_count(game):
    return struct.unpack_from("<i", string_at(game.ticks.buffers["retData"].pointer, 104), 100)[0]


def select_and_order(game, army, bounds, destination):
    """Issue a native ground order, or clear selection with an empty box and no order."""
    need(bool(army) == (destination is not None), "An order needs a nonempty selection.")
    i, p = c_int32, POINTER(c_int32)
    select = game.editor.bind("DLL_TroopSelection", i, i, i, i, i, p, i, i, i, p, i, i, i, i, p)
    empty = (i * 1)(0)
    ids = (i * len(army))(*army) if army else empty

    def order(mouse, focus, *, down=0, up=0, box=0, dragging=0):
        px, py = (460, 360) if box else (20, 30)
        if not army:
            px, py = 12, 24
        select(mouse, down, up, len(army) if box else 0, ids if box else empty,
               box, dragging, 0, empty, px, py, 1, len(army) if mouse == 1 else 0, ids)
        need(not game.step(focus=focus)["outcomes"], "Scenario ended while issuing the move.")

    order(1, bounds[0])
    for _ in range(2):
        order(2, bounds[1], box=1, dragging=1)
    order(3, bounds[1], box=1)
    if not army:
        for _ in range(2):
            order(0, bounds[1])
        need(selected_count(game) == 0, "The engine retained the previous troop selection.")
        return
    order(0, destination)
    game.editor.start_action(0)
    order(0, destination, down=1)
    order(0, destination)
    order(0, destination, up=1)
    for _ in range(6):
        order(0, destination)
    need(selected_count(game) == len(army), "Selection did not reach the engine.")


def march(game, army):
    select_and_order(game, army, ((371, 500), (405, 513)), (391, 412))


def read_handover(path):
    """Inspect the worker's castle, marker and granary without modifying its save."""
    sections = checkpoint.read_save(path, scenario.MAP_MARKERS, 4013)
    return castle_state(sections, MARKER, KEEP, (384, 393))


def standing_sites(buildings):
    need(len(buildings) % BUILDING_STRIDE == 0, "Incomplete building table.")
    for start in range(0, len(buildings), BUILDING_STRIDE):
        alive, kind, owner = struct.unpack_from("<2H2xH", buildings, start + 0xD0)
        if alive == 2:
            yield kind, owner, struct.unpack_from("<2H", buildings, start + 0xEE)


def castle_state(sections, marker_site, keep_site, granary_site):
    marker = scenario.MARKER_ROW.unpack_from(sections[scenario.MAP_MARKERS])
    need(marker[:3] == marker_site, "The marker moved or disappeared from the save.")
    owners, granary = [], False
    for kind, owner, xy in standing_sites(sections[4013]):
        if kind == 41 and xy == keep_site:
            owners.append(owner)
        if kind == 19 and owner == 1 and xy == granary_site:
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


class CastleRelief:
    """Mission53's halted calendar, assault, castle transfer and first invasion.

    This is a native play exercise. It reads back casualties between orders,
    never creates an army or supplies, and stops at the attacking wave.
    """
    marker = (386, 363, 132482)
    keep, granary = (383, 357), (377, 363)
    gate = (409, 389)
    formation = {22: 22, 24: 20, 26: 20, 27: 5, crews.RAM: 1}
    # Living player-three units on the first October tick. Engines are built later.
    arrivals = {5: 5, 22: 15, 23: 10, 24: 20, 25: 10, 26: 20, 27: 40, 28: 5, 29: 10, 30: 10}

    @staticmethod
    def check_events(count, events):
        need(count == struct.pack("<I", 12) and len(events) == scenario.EVENT_CAPACITY * scenario.TARGET_STRIDE,
             "Expected mission53's complete event table.")
        for slot, action, conditions in ((0, 6, {}), (3, 26, {24: 0x120001, 31: 0}),
                                         (4, 27, {12: 0}), (5, 27, {2: 0}), (6, 8, {24: 1}), (7, 7, {24: 1})):
            row = struct.unpack_from("<57I", events, slot * scenario.TARGET_STRIDE)
            enabled = {i: word & 0xFFFFFF for i, word in enumerate(row[7:]) if word >> 24}
            need(row[:4] == (1, 1156, scenario.EVENT, 0) and row[5:7] == (action, 1) and enabled == conditions,
                 "Mission53 objective, marker or calendar rule differs.")
        CastleRelief.check_wave(events)

    @staticmethod
    def check_wave(events, *, saved=False):
        # This exercise drives a fixed mission. Pin the authored wave, including
        # the siege equipment and arrival parameters, separately from the
        # first live actors. Only the activation flags can change during play.
        slots = [i for i in range(12) if struct.unpack_from("<I", events, i * scenario.TARGET_STRIDE + 8)[0]
                 == scenario.INVASION]
        row = struct.unpack_from("<57I", events, 11 * scenario.TARGET_STRIDE)
        expected = [9, 1156, scenario.INVASION, 0, 150, 15, 10, 20, 10, 20, 40, 5, 10, 10, 4] + [0] * 42
        expected[16], expected[20], expected[41] = 1, 5, 1
        if saved:
            expected[3] = row[3]
        need(slots == [11] and tuple(expected) == row, "Expected mission53's October invasion.")

    @staticmethod
    def living(table):
        need(len(table) == 10000 * UNIT_STRIDE, "Unexpected mission53 actor table.")
        return {i: actor for i, actor in crews.crusader_actors(table).items()
                if struct.unpack_from("<i", table, i * UNIT_STRIDE + 968)[0] > 0}

    @classmethod
    def admit(cls, path):
        def section(tag):
            return rewrite.read_section(path, tag, max_section_bytes=LIMIT)

        sites = {k: section(k) for k in (scenario.MAP_MARKERS, 4013)}
        castle = castle_state(sites, cls.marker, cls.keep, cls.granary)
        need(castle == {"keep_owner": 3, "marker_state": 3, "granary": False},
             "Expected mission53's initial castle and marker.")
        need((46, 3, cls.gate) in standing_sites(sites[4013]), "Missing mission53 castle gate.")
        cls.check_events(section(scenario.EVENT_COUNT), section(scenario.EVENT_RECORDS))
        units = section(3015)
        actors = cls.living(units)
        army = {i: a for i, a in actors.items() if a[1] == 1 and a[0] in cls.formation}
        need(Counter(a[0] for a in army.values()) == cls.formation
             and all(337 <= a[3][0] <= 378 and 433 <= a[3][1] <= 468 for a in army.values()),
             "Unexpected mission53 opening force.")
        ram = next(i for i, a in army.items() if a[0] == crews.RAM)
        refs = struct.unpack_from("<4H4I", units, ram * UNIT_STRIDE + 788)
        need(army[ram][3] == (352, 435) and len(set(refs[:4])) == 4
             and struct.unpack_from("<2H", units, ram * UNIT_STRIDE + 948) == (4, 4),
             "Expected a fully staffed ram.")
        for slot, identity in zip(refs[:4], refs[4:]):
            need(identity and slot in actors and actors[slot][:3] == (crews.ENGINEER, 1, identity)
                 and units[slot * UNIT_STRIDE + 856] == 1
                 and struct.unpack_from("<2H", units, slot * UNIT_STRIDE + 924) == (3, ram),
                 "Missing or unrelated engineer in the ram. Reconvert mission53.")
        return army

    @classmethod
    def approach(cls, game, work, army):
        """Use one scratch save for the live roster. Keep the pre-transfer checkpoint."""
        # Advance the army once the breach is confirmed. Waiting at the destroyed
        # gate for another ram order exposed the troops to unnecessary casualties.
        route = ((409, 395, 900), (411, 391, 1400), (411, 391, 1100),
                 (411, 393, 1400), (386, 363, 1100))
        scratch = work / "formation.sav"
        counts = []
        for step, (x, y, wait) in enumerate(route):
            group = {i: a for i, a in army.items() if step not in (2, 3) or a[0] == crews.RAM}
            need(group, "The assault lost its required troops before reaching the marker.")
            cells = [a[3] for a in group.values()]
            bounds = [tuple(fn(axis) + pad for axis in zip(*cells)) for fn, pad in ((min, -1), (max, 1))]
            select_and_order(game, list(group), bounds, (x, y))
            counts.append(len(group))
            state = game.advance(wait)
            need(not state["outcomes"] and state["date"] == (1156, 1) and not state["goods"]["wood"],
                 "Unexpected outcome or early transfer during mission53's approach.")
            if step + 1 < len(route):
                game.save(scratch)
                snapshot = checkpoint.read_save(scratch, 3015, 4013)
                live = cls.living(snapshot[3015])
                if step == 3:
                    need(not any(k == 46 and xy == cls.gate for k, _, xy in standing_sites(snapshot[4013])),
                         "The army could not breach the mission53 castle gate.")
                # A reused slot must never select a replacement or a newly hostile unit.
                army = {i: live[i] for i, a in army.items() if i in live and live[i][:3] == a[:3]}
        game.save(work / "saved-game.sav")
        return state, counts

    @staticmethod
    def finish(game, state, ticks, work):
        """Allow ordinary building placement after transfer, then wait for the attack."""
        need(not state["outcomes"] and state["date"] == (1156, 1) and not state["goods"]["wood"],
             "Expected a pre-transfer mission53 save.")
        elapsed, dates = 0, {state["date"]}

        def advance(count):
            nonlocal elapsed, state
            need(elapsed + count <= ticks, "Insufficient ticks for the mission53 invasion.")
            for _ in range(count):
                state = game.step()
                need(not state["outcomes"], "Mission53 ended before the invasion.")
                dates.add(state["date"])
            elapsed += count

        # The native handover supplies arrive in stages.
        while 0 <= state["goods"]["wood"] < 100:
            advance(1)
        need(state["goods"]["wood"] == 100, "Expected 100 wood from the castle.")
        # Cancelling a construction action leaves selected troops active. An
        # empty selection on clear ground restores the placement prompt.
        if selected_count(game):
            game.editor.set_player(1)
            game.editor.start_action(0)
            advance(2)
            need(elapsed + 6 <= ticks, "Insufficient ticks to clear the selection.")
            select_and_order(game, [], ((356, 355), (356, 355)), None)
            elapsed += 6
        advance(160)
        need(state["submode"] == 49 and elapsed + 5 <= ticks, "Expected the mandatory granary prompt.")
        site, state = game.place(49, 80, [(379, 365)], state)
        elapsed += 5
        need(site and not state["outcomes"] and state["goods"]["wood"] == 95,
             "The granary did not consume five wood.")
        game.save(work / "granary.sav")
        while state["date"] < (1156, 9):
            advance(1)
        need(state["date"] == (1156, 9), "Expected the October invasion.")
        return state, elapsed, dates

    @classmethod
    def evidence(cls, path, *, transferred, invaded):
        data = checkpoint.read_save(path, scenario.MAP_MARKERS, 4013, 1062, 1063, 1064, 3015, storage.PLAYERS)
        castle = castle_state(data, cls.marker, cls.keep, cls.granary)
        need(not any(kind == 46 and xy == cls.gate for kind, _, xy in standing_sites(data[4013])),
             "The mission53 castle gate is still standing.")
        expected = {"keep_owner": 1 if transferred else 3, "marker_state": 1 if transferred else 3,
                    "granary": transferred}
        need(castle == expected, "Mission53 ownership, marker or construction changed.")
        timeline = checkpoint.timeline(data[1062], data[1063])
        results = checkpoint.condition_results(data[1064], timeline["count"])
        need(timeline["count"] == 12, "Unexpected mission53 schedule.")
        cls.check_wave(data[1063], saved=True)
        fired = {row["slot"] for row in timeline["rows"] if row["flags"][0] & 1}
        progress = [r for r in results if 3 <= r[0] <= 7]
        expected_progress = [[3, 24, 2], [6, 24, 2], [7, 24, 2]] if transferred else []
        need(not fired.intersection((3, 4, 5)) and 0 in fired and
             fired.intersection((6, 7)) == ({6, 7} if transferred else set())
             and (11 in fired) == invaded and progress == expected_progress, "Inconsistent mission53 objective state.")
        wood = storage.GOODS.unpack_from(data[storage.PLAYERS], storage.PLAYER + storage.BALANCE)[1]
        need(wood == (95 if transferred else 0), "Unexpected wood balance in mission53 save.")
        if transferred:
            live = cls.living(data[3015])
            need(sum(a[:2] == (55, 1) for a in live.values()) == 1, "Expected a living player lord.")
            waves = Counter(a[0] for a in live.values() if a[1] == 3)
            need(waves == (cls.arrivals if invaded else {}), "Unexpected defenders or October invasion.")
            castle["invaders"] = sum(waves.values())
        return {**castle, "wood": wood, "condition_results": results, "fired": sorted(fired)}

    @classmethod
    def verify(cls, report, work):
        replay = report["resume"]
        need(replay["resumed"] and report["start"] == replay["start"], "Mission53 checkpoint changed.")
        report["castle_before"] = cls.evidence(work / "saved-game.sav", transferred=False, invaded=False)
        for run, folder in ((report, work), (replay, work / "resumed")):
            need(not run["outcome"] and run["end"]["date"] == [1156, 9] and run["end"]["wood"] == 95,
                 "Mission53 delivery, calendar or outcome changed.")
            run["castle_transfer"] = cls.evidence(folder / "granary.sav", transferred=True, invaded=False)
            run["castle_after"] = cls.evidence(folder / "after.sav", transferred=True, invaded=True)
