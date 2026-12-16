"""Convert one Stronghold 1 map of any size, version and mission kind for Crusader.

The installed Crusader engine does the placing. The converter makes a blank
native map of the same size and kind, places buildings on flat ground, writes
the source terrain and scenario around them, and then places the remaining
buildings, trees and units through the engine's own editor commands. It reads
the saved map back and reports every source object that has no match.

Run one map per process: the native engine keeps its state for the life of the
process. No source map or game file is changed.

    python tools/sh1de_convert_map.py --game-root CRUSADER --source OLD.map --work-dir NEW-EMPTY-DIR
"""
import argparse
from collections import Counter, defaultdict
from ctypes import c_int32
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import sys
import tempfile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np

import shcde_map_rewrite as rewrite
import shcde_native_replay as native
import sh1de_arrival_transport as arrivals
import sh1de_crew_transport as crews
import sh1de_formation_transport as formations
import sh1de_gate_transport as gates
import sh1de_herd_transport as wildlife
import sh1de_storage_transport as storage
import sh1de_tower_access as access
import sh1de_order_fidelity as order_fidelity
import sh1de_scenario_transport as scenario
from sh1de_map_payload import SectionReader, encode_dcl_runs
from sh1de_output_paths import checked_output

READ_LIMIT = 1 << 26
SOURCE_SIZE, TARGET_SIZE, OFFSET = 400, 800, 200
MAP_SIZES = (160, 200, 300, 400)
# Source cell layers. Each Crusader layer has the same number plus 2000.
LOGIC, VISUAL, HEIGHT, GROUND_HEIGHT, CLIFF = 1003, 1037, 1005, 1045, 1006
MARKER, BUILDING_AT, UNIT_AT, OWNER, PATH = 1004, 1012, 1010, 1043, 1030  # owner: of walls, counted from 0
LAYERS = {LOGIC: "<u4", VISUAL: "u1", HEIGHT: "u1", GROUND_HEIGHT: "u1", CLIFF: "u1", MARKER: "<u2",
          BUILDING_AT: "<u2", UNIT_AT: "<u2", OWNER: "u1", PATH: "u1"}
BUILDINGS, TREES, UNITS, ROCKS, SIZE = 1013, 1014, 1015, 1038, 1050
TARGET_BUILDINGS, BUILDING_STRIDE = 4013, 812

SEA, PITCH_DITCH, BORDER, ROCKY, WALL, TREE, LAND, WOOD = 1, 8, 0x30, 0x80, 0x100, 0x3000, 0x8000, 0x10000
BOULDERS, PEBBLES, IRON, RIVER, FORD, MARSH, MOAT = 0x20000, 0x40000, 0x80000, 0x100000, 0x200000, 0x20000000, 0x40000000
OIL = 0x80000000
COPIED_LOGIC = OIL | SEA | ROCKY | LAND | BOULDERS | PEBBLES | IRON | RIVER | FORD | MARSH
TERRAIN = {"sea": SEA, "river": RIVER, "ford": FORD, "rocky": ROCKY, "boulders": BOULDERS, "pebbles": PEBBLES,
           "iron": IRON, "marsh": MARSH, "moat": MOAT, "wall": WALL, "land": LAND}

# Structure type -> Crusader editor tool. Structure numbers are the same in both games.
BUILDING_TOOLS = {
    1: 54, 3: 51, 4: 55, 5: 90, 6: 91, 7: 78, 8: 86, 9: 87, 10: 52, 11: 81, 12: 50, 13: 83, 14: 82, 15: 84, 16: 85,
    17: 75, 18: 76, 19: 80, 20: 56, 22: 92, 23: 93, 24: 88, 25: 89, 26: 77, 27: 330, 28: 180, 30: 70, 31: 71, 32: 72,
    33: 73, 34: 74, 35: 65, 36: 95, 37: 96, 38: 97, 40: 60, 41: 61, 42: 61, 43: 61, 44: 62, 45: 146, 46: 144, 49: 105,
    52: 59, 62: 176, 63: 177, 65: 175, 67: 98, 74: 110, 75: 111, 76: 112, 77: 113, 78: 114,
    92: 305, 93: 306, 94: 307, 95: 308, 96: 309, 97: 310, 98: 311, 99: 312, 103: 324,
    **{170 + marker: 380 + marker for marker in range(10)}}
# Types with several looks: the look number stored in the building record -> tool.
VARIANT_FIELD = 0x29C
VARIANT_TOOLS = {
    39: dict(zip((24, 25, 26, 27, 28, 32, 36, 40, 44, 48, 52, 68, 84), range(410, 423))),
    66: dict(zip((0, 4, 8, 12, 16, 20, 24, 33, 42, 51, 67, 83), range(160, 172))),
    91: dict(zip((0, 25, 50, 75), range(301, 305))),
    100: dict(zip((0, 4, 8, 12, 16), range(313, 318))),
    101: dict(zip((0, 4, 33, 37, 77), range(318, 323))),
    104: dict(zip((0, 25, 50, 86, 122, 186, 250, 331), (325, 326, 327, 328, 265, 266, 267, 268)))}
# Pond tools save a different look number in Crusader. These are the eight
# saved-to-source pairs verified after reloading the native editor's map.
POND_LOOKS = {321: 0, 346: 25, 371: 50, 407: 86, 443: 122, 507: 186, 571: 250, 652: 331}
TURN_FIELD, TURN_TOOLS = 0x102, {45: {81: 146, 80: 147}, 46: {81: 144, 80: 145}}  # gates store the way they face
# Crusader has three keeps: its first two are Stronghold 1's, its third is Stronghold 1's fifth.
# The stone keep (7x7) and the fortress (9x9) become keep 2 (7x7), whose courtyard then fits.
# The shift keeps the doors and the campfire in place; a courtyard that then differs is moved.
SUBSTITUTED = {42: "keep 3 as keep 2", 43: "keep 4 as keep 2"}
# Every new keep brings a goods yard at this offset. The editor's delete tool removes a whole yard.
KEEP_YARD, DELETE_TOOL = {60: (7, 2), 61: (7, 2), 62: (11, 6)}, 39
SAME_KEEP, SHIFTED = {44: 42, 42: 41, 43: 41}, {43: (1, 2)}
PARENT_MAKES = {21, 51, 53, 55, 56, 57, 58, 59, 71, 72, 73}  # doors, campfires, farm fields and similar parts
KEEPS, TOWERS, GATES, GOODS_YARD = {40, 41, 42, 43, 44}, set(range(74, 79)), {45, 46}, 10
ORE_BUILDINGS = {5, 6, 20}  # iron mine, pitch rig, quarry
ON_OWN_GROUND = ORE_BUILDINGS | {30, 31, 32, 33}  # and the farms, which stand on grass
TREE_TOOLS = {1: 40, 2: 41, 3: 42, 4: 43, **{5 + kind: 130 + kind for kind in range(10)}, 16: 153, 17: 154, 18: 155, 19: 156}
UNIT_TOOLS = {5: 286, 22: 270, 23: 274, 24: 271, 25: 272, 26: 273, 27: 275, 28: 276, 29: 277, 30: 278, 37: 280,
              39: 281, 40: 282, 41: 210, 58: 284, 59: 283, 60: 285, 61: 211}
LORD = 55
# Crusader's animal tools place a whole herd per click: type -> (tool, usual herd). Crusader has lions
# where Stronghold 1 had wolves, under the same type number, and no bears.
HERD_TOOLS = {44: (220, 10), 45: (221, 4), 46: (222, 12)}
BEAR, HERD_REACH = 47, 6
MOAT_TOOL, DITCH_TOOL = 45, 99
TREE_STRIDE, TREE_KIND, ROCK_STRIDE, ROCK_CELL, ROCK_XY = 156, 70, 32, 4, 18
UNIT_STRIDE, UNIT_INSIDE, UNIT_PLAYER = 1044, 852, 146
BUILDING_HEIGHT = 0xEC
# Crusader's signpost section: the map-edge points its armies arrive at, as (x, y, cell, 0).
SIGNPOST, SIGNPOSTS = arrivals.SIGNPOST, arrivals.SIGNPOSTS
ARRIVAL_COUNT, ARRIVALS, ARRIVAL_SLOTS = arrivals.COUNT, arrivals.POINTS, arrivals.CAPACITY
SIDES = access.SIDES  # bit order of the path layer
UNIT_REACH, STEEPEST = 6, 16  # people still walk up 16 in one cell
# Both games store the ground texture with the same numbers, but the untouched ground (0) is grass in
# Stronghold 1 and sand in Crusader. Crusader's grass is also the only ground its farms accept;
# Stronghold 1 farms refuse only the two plains.
UNTOUCHED, GRASS = 0, 16
FARM_SIDES = {30: 9, 31: 9, 32: 10, 33: 10}  # a farm marks only part of its field as its own
RETRIES = 2
FARMLAND = 0x4  # set on a farm's whole square when it is placed
TARGET_UNITS, TARGET_UNIT_STRIDE, TARGET_UNIT_KIND = 3015, 1168, 142
# People fight in groups, and the group holds their orders: two words that send them out or keep them at
# their post, and the stance (0 stands its ground, 1 defends, 2 attacks). Both games use the same values.
GROUPS, GROUP_STRIDE, GROUP_ORDERS, GROUP_MEMBER_BYTES = 1016, 520, (458, 460, 496), 188
TARGET_GROUPS, TARGET_GROUP_STRIDE, TARGET_GROUP_ORDERS, TARGET_GROUP_MEMBER_BYTES = 2016, 1672, (1510, 1512, 1548), 1250
ORDERS_REACH = 8  # cells a unit may stand from its place in the source
FIRST_ROCK = {1: 2000, 3: 4000}  # marker numbers above this name a rock record, the ones below a tree

need = native.need


def diamond(size):
    """x,y of every stored cell of a size*size diamond, in file order."""
    half = size // 2
    rows = np.arange(size)
    start = np.where(rows < half, half - 1 - rows, rows - half)
    width = 2 * np.minimum(rows + 1, size - rows)
    return np.column_stack([np.concatenate([np.arange(s, s + w) for s, w in zip(start, width)]), np.repeat(rows, width)])


class Grid:
    """Source cells and where each one lives in Crusader's larger diamond."""

    def __init__(self, size):
        need(size in MAP_SIZES, f"Unsupported map size {size}.")
        self.xy = diamond(SOURCE_SIZE)
        self.index = np.full((SOURCE_SIZE, SOURCE_SIZE), -1)
        self.index[self.xy[:, 0], self.xy[:, 1]] = np.arange(len(self.xy))
        target, lookup = diamond(TARGET_SIZE), np.full((TARGET_SIZE, TARGET_SIZE), -1)
        lookup[target[:, 0], target[:, 1]] = np.arange(len(target))
        self.target = lookup[self.xy[:, 0] + OFFSET, self.xy[:, 1] + OFFSET]
        half, margin = size // 2, (SOURCE_SIZE - size) // 2
        x, y = self.xy[:, 0] - margin, self.xy[:, 1] - margin
        start = np.where(y < half, half - 1 - y, y - half)
        self.active = (y >= 0) & (y < size) & (x >= start) & (x < start + 2 * np.minimum(y + 1, size - y))

    def cell(self, x, y):
        return int(self.index[x, y]) if 0 <= x < SOURCE_SIZE and 0 <= y < SOURCE_SIZE else -1


MISSION7_SOURCE = "5f35595d820a249c83e759c18481e2a1b991813cb66c187cb6787aecce198f5d"
MISSION8_SOURCE = "7f9fe5eb6ef501450c90bd42e4076f9faba13632540fc048cb040f464a6c52d9"


def original_content(path, size, digest):
    """Bound the read and reject edited maps even under the original name."""
    path = Path(path)
    if path.stat().st_size != size:
        return False
    with path.open("rb") as stream:
        content = stream.read(size + 1)
    return len(content) == size and hashlib.sha256(content).hexdigest() == digest


def original_mission8(path):
    """Only this exact original has paired native controls for the delayed lord and delivery."""
    return original_content(path, 453729, MISSION8_SOURCE)


class Source:
    """Everything the converter uses from one Stronghold 1 map."""

    def __init__(self, path, *, siege_side=None):
        self.path = Path(path)
        self.header = scenario.read_header(self.path)
        siege = self.header["kind"] == "siege" and not self.header["multiplayer"]
        need(siege_side is None or (siege and siege_side in ("attack", "defend")),
             "Choose a siege side only for a single-player siege.")
        with SectionReader(self.path, max_output_bytes=1 << 24) as reader:
            present = {entry.section_id for entry in reader.sections}

            def read(identity):
                return bytes(reader.read(identity).data)
            self.size, = struct.unpack("<I", read(SIZE))
            self.grid = Grid(self.size)
            self.layers = {identity: np.frombuffer(read(identity), kind) for identity, kind in LAYERS.items()}
            self.trees, self.rocks = read(TREES), read(ROCKS)
            self.scenario, self.scenario_report = scenario.transport(
                {identity: read(identity) for identity in scenario.SOURCE_SECTIONS if identity in present},
                siege=siege, attack=siege_side == "attack")
            self.markers, placed = b"", 0
            marker_table = b""
            if scenario.MAP_MARKERS in present:
                marker_table = read(scenario.MAP_MARKERS)
                self.markers, placed = scenario.transport_markers(marker_table, self.grid, OFFSET)
            self.scenario_report["map_markers"] = placed
            building_table, unit_table, group_table = read(BUILDINGS), read(UNITS), read(GROUPS)
            self.buildings = list(building_rows(building_table, 712, looks=True))
            self.tower_ruins = {}
            self.damaged_towers = ()
            self.accounts = ()
            self.opening_gold = None
            self.lord = None
            self.invasion_front = None
            self.siege_front = None
            if siege and siege_side != "attack" and SIGNPOSTS in present:
                self.siege_front = arrivals.siege_front(self.grid, self.size, self.buildings,
                                                       read(SIGNPOSTS), marker_table)
            if self.header["kind"] == "invasion" and not self.header["multiplayer"]:
                self.lord = LordRecord.read(unit_table, self.grid, source=True)
                state = read(SIGNPOSTS) if SIGNPOSTS in present else b""
                self.opening_gold = storage.opening_gold(state)
                if not placed and state and (width := arrivals.wave_width(self.scenario)):
                    self.invasion_front = arrivals.source_front(self.grid, self.size, self.buildings,
                                                                state, width)
                self.tower_ruins = TowerRuin.candidates(self, building_table)
                self.damaged_towers = tuple(gates.damaged_towers(building_table, self.buildings))

                def read_players():
                    return read(storage.SOURCE_PLAYERS) if storage.SOURCE_PLAYERS in present else b""
                self.accounts = tuple(storage.read_accounts(self.buildings, building_table, read_players,
                                                            self.scenario.get(1058, b""), state=state))
        gate_rows = tuple(gates.read_gates(building_table, self.buildings))
        self.wooden_gates = tuple(g for g in gate_rows if g.kind == gates.WOOD)
        self.stone_gates = tuple(g for g in gate_rows if g.kind in gates.STONE_MAX)
        self.units = list(unit_rows(unit_table))
        # SH1 creates this actor only after settlement. A missing record
        # alone says nothing about whether another map should have a lord.
        self.generated_lord = (self.lord is None and self.header["kind"] == "invasion"
                               and not self.header["multiplayer"]
                               and not any(kind == LORD for kind, *_ in self.units)
                               and original_mission8(self.path))
        # unit_rows skips indoor workers and crews. They also disqualify early planting.
        self.has_actors = bool(self.units) or has_actor_records(unit_table, UNIT_STRIDE, 138, header=4)
        self.orders = source_orders(group_table, unit_table)
        self.assault = SiegeAssault(self) if siege_side == "attack" else None
        self.order_evidence = checked_orders(group_table, unit_table, source=True, assault=bool(self.assault))
        self.indoor_engineers = sum(1 for at in range(4 + UNIT_STRIDE, len(unit_table) - UNIT_STRIDE + 1, UNIT_STRIDE)
                                    if struct.unpack_from("<H", unit_table, at + 138)[0] == 30
                                    and struct.unpack_from("<H", unit_table, at + UNIT_INSIDE)[0])
        self.crews = ()
        self.crew_receipt = None
        self.formations = ()
        self.deployment = []
        if (self.indoor_engineers == 2 and self.order_evidence[1:] == (0, 0)
                and original_content(self.path, 627818, MISSION7_SOURCE)):
            self.formations = formations.assignments(unit_table, group_table, UNIT_TOOLS)
        self.tower_candidates = ()
        if self.indoor_engineers:
            if siege:
                self.tower_candidates = crews.source_crews(unit_table, towers=True)
            elif self.header["kind"] == "invasion" and not self.header["multiplayer"]:
                self.tower_candidates = crews.invasion_crews(unit_table, self.buildings, self.grid,
                                                              self.layers[BUILDING_AT])
        if (self.indoor_engineers == 4 and not self.assault
                and not any(kind == 30 for kind, *_ in self.units)):
            eligible = crews.source_crews(unit_table)
            if len(eligible) == 1:
                self.crews = eligible


def building_rows(table, stride, looks=False):
    """(index, type, owner, x, y, look) of every standing building. A gate's look is the way it faces."""
    for start in range(stride, len(table) - stride + 1, stride):
        alive, kind = struct.unpack_from("<2H", table, start + 0xD0)
        if alive == 2:
            owner, = struct.unpack_from("<H", table, start + 0xD6)
            field = TURN_FIELD if kind in TURN_TOOLS else VARIANT_FIELD
            look = struct.unpack_from("<H", table, start + field)[0] if looks else 0
            yield (start // stride, kind, owner, *struct.unpack_from("<2H", table, start + 0xEE), look)


def has_actor_records(table, stride, field, header=0):
    return any(struct.unpack_from("<H", table, start + field)[0]
               for start in range(header + stride, len(table) - stride + 1, stride))


def unit_rows(table):
    """(type, owner, x, y) of every unit out in the open, including several on one tile.

    Workers inside a building are left to its native simulation.
    Assigned engineers need a separate pass to restore their parent links.
    """
    for start in range(4 + UNIT_STRIDE, len(table) - UNIT_STRIDE + 1, UNIT_STRIDE):
        kind, = struct.unpack_from("<H", table, start + 138)
        if kind and not struct.unpack_from("<H", table, start + UNIT_INSIDE)[0]:
            yield (kind, table[start + UNIT_PLAYER], *struct.unpack_from("<2H", table, start + 192))


def group_rows(table, stride, member_bytes):
    """(start of the record, unit numbers) of every living group."""
    for start in range(0, len(table) - stride + 1, stride):
        if struct.unpack_from("<H", table, start + 24)[0] == 2:
            members = int.from_bytes(table[start + 56:start + 56 + member_bytes], "little")
            yield start, [number for number in range(members.bit_length()) if members >> number & 1]


def orders_at(table, start, words):
    return tuple(struct.unpack_from("<H", table, start + word)[0] for word in words)


def source_orders(groups, units):
    """(type, owner, x, y, orders) of every Stronghold 1 unit in a group."""
    rows = []
    for start, members in group_rows(groups, GROUP_STRIDE, GROUP_MEMBER_BYTES):
        orders = orders_at(groups, start, GROUP_ORDERS)
        for number in members:
            at = 4 + number * UNIT_STRIDE
            if at + UNIT_STRIDE <= len(units):
                kind, = struct.unpack_from("<H", units, at + 138)
                rows.append((kind, units[at + UNIT_PLAYER], *struct.unpack_from("<2H", units, at + 192), orders))
    return rows


def assault_orders(rows):
    """Player one becomes the defender. Neutral actors are omitted on assault maps."""
    return [(k, 2 if o == 1 else o, x, y, order) for k, o, x, y, order in rows if o]


def checked_orders(groups, units, *, source, assault=False):
    """Collect military commands separately from the editor's placement votes.

    Group zero can contain stale bits. For all other active groups, compare the
    entire mask with live unit backlinks before attributing a command. Offsets
    include SH1's four-byte prefix, so both games share these unit fields.
    """
    if source:
        stride, row, mask, words, shift = UNIT_STRIDE, GROUP_STRIDE, GROUP_MEMBER_BYTES, GROUP_ORDERS, 0
    else:
        stride, row, mask = TARGET_UNIT_STRIDE, TARGET_GROUP_STRIDE, TARGET_GROUP_MEMBER_BYTES
        words, shift = TARGET_GROUP_ORDERS, OFFSET
    claims, military = defaultdict(list), {}
    for slot in range(1, len(units) // stride):
        at = slot * stride
        status, kind = struct.unpack_from("<HH", units, at + 140)
        if status == 2 and kind:
            leader, group, ref = wildlife.group_link(units, at)
            if group:
                claims[group].append((slot, leader, ref))
        if kind in UNIT_TOOLS:
            x, y = struct.unpack_from("<HH", units, at + 196)
            military[slot] = (kind, units[at + scenario.TARGET_UNIT_PLAYER], x - shift, y - shift)

    rows, assigned, invalid = [], set(), 0
    for start, members in group_rows(groups, row, mask):
        if not start:
            continue
        links = claims[start // row]
        if not any(n in military for n in members) and not any(n in military for n, _, _ in links):
            continue
        ref, leader, count = struct.unpack_from("<I34xHH", groups, start + 12)
        if (not ref or leader not in members or len(members) != count
                or links != [(n, leader, ref) for n in members]):
            invalid += 1
            continue
        orders = orders_at(groups, start, words)
        for n in members:
            if n in military:
                rows.append((*military[n], orders))
                assigned.add(n)
    # Not every military actor belongs to a group, e.g. some siege engines.
    # Neither the omitted neutrals nor the new assault army have a counterpart.
    unavailable = sum(not assault or military[n][1] != (0 if source else 1) for n in military.keys() - assigned)
    if source and assault:
        rows = assault_orders(rows)
    return rows, unavailable, invalid


def compare_orders(source, groups, units):
    """Only audited source records can supply a positional comparison."""
    if not hasattr(source, "order_evidence"):
        return {"available": False}
    original, missing_source, invalid_source = source.order_evidence
    assault = bool(source.assault)
    saved, missing_saved, invalid_saved = checked_orders(groups, units, source=False, assault=assault)
    return {**order_fidelity.compare(original, saved, UNIT_TOOLS, assault=assault),
            "available": True,
            "unavailable": {"source": missing_source, "converted": missing_saved},
            "invalid_groups": {"source": invalid_source, "converted": invalid_saved}}


def ordered_groups(known_orders, groups, units):
    """Crusader's group table in which each group has the orders most of its units had in the source.

    The editor forms its own groups and orders enemy soldiers to march on the player's keep.
    """
    table, known = bytearray(groups), defaultdict(list)
    for kind, owner, x, y, orders in known_orders:
        known[kind, max(owner, 1)].append((x, y, orders))
    for start, members in group_rows(groups, TARGET_GROUP_STRIDE, TARGET_GROUP_MEMBER_BYTES):
        votes = Counter()
        for number in members:
            at = number * TARGET_UNIT_STRIDE
            kind, = struct.unpack_from("<H", units, at + TARGET_UNIT_KIND)
            owner = units[at + scenario.TARGET_UNIT_PLAYER]
            x, y = (value - OFFSET for value in struct.unpack_from("<2H", units, at + 196))
            near = min(((max(abs(x - a), abs(y - b)), orders) for a, b, orders in known[kind, owner]), default=None)
            if near and near[0] <= ORDERS_REACH:
                votes[near[1]] += 1
        if votes:
            for word, value in zip(TARGET_GROUP_ORDERS, votes.most_common(1)[0][0]):
                struct.pack_into("<H", table, start + word, value)
    return bytes(table)


def raised_buildings(source, flat):
    """Crusader's building table with every standing building on its source ground height.

    A record keeps the height it was placed at. Left at the flat map's 8, the engine finds no
    doorway on a hill: no workers come out and no invaders arrive at a signpost.
    """
    grid, table = source.grid, bytearray(flat[TARGET_BUILDINGS])
    for index, kind, _, x, y, _ in building_rows(b"\0" * 812 + table, 812):
        cell = grid.cell(x - OFFSET, y - OFFSET)
        if cell >= 0:
            at = (index - 1) * 812 + BUILDING_HEIGHT
            height, = struct.unpack_from("<H", table, at)
            ground = source.layers[HEIGHT if kind in ON_OWN_GROUND else GROUND_HEIGHT]
            struct.pack_into("<H", table, at, max(0, height - 8 + int(ground[cell])))
    return bytes(table)


def compare_buildings(buildings, table):
    """Return the legacy site counts and independent comparisons of the saved field codes.

    A site is a mapped type and origin. Duplicate rows compete for the same saved records
    within each comparison. Read owner codes literally, even when the editor changed them
    to zero. Only gate and variant codes with known tools can count as matches. A different
    code alone does not prove a visual difference.
    """
    expected, actual = defaultdict(list), defaultdict(list)
    for _, kind, owner, x, y, look in buildings:
        dx, dy = SHIFTED.get(kind, (0, 0))
        expected[SAME_KEEP.get(kind, kind), x + dx, y + dy].append((owner, look))
    for _, kind, owner, x, y, look in building_rows(b"\0" * 812 + table, 812, looks=True):
        if kind == 104:
            look = POND_LOOKS.get(look)
        actual[kind, x - OFFSET, y - OFFSET].append((owner, look))

    wanted = Counter({site: len(rows) for site, rows in expected.items()})
    found = Counter({site: len(rows) for site, rows in actual.items()})
    sites = {"source": wanted.total(), "matched": (wanted & found).total(),
             "missing_types": dict(Counter(kind for kind, _, _ in (wanted - found).elements())),
             "extra_types": dict(Counter(kind for kind, _, _ in (found - wanted).elements()))}

    def known(records, codes):
        if codes is None:
            return Counter(owner for owner, _ in records)
        return Counter(look for _, look in records if look in codes)

    def field(tools=None):
        source = matched = missing = 0
        different, unknown_source, unknown_saved = Counter(), Counter(), Counter()
        for site, rows in expected.items():
            kind = site[0]
            if tools is not None and kind not in tools:
                continue

            saved = actual.get(site, ())
            codes = tools[kind] if tools is not None else None
            before, after = known(rows, codes), known(saved, codes)
            # Exclude unknown source codes first. Prefer exact matches, then
            # comparable saved codes, before classifying a code as unrecognized.
            count = before.total()
            present = min(count, len(saved))
            comparable = min(count, after.total())
            same = (before & after).total()
            source += len(rows)
            matched += same
            missing += count - present
            different[kind] += comparable - same
            unknown_source[kind] += len(rows) - count
            unknown_saved[kind] += present - comparable
        return {"source": source, "matched": matched, "missing_site": missing,
                "different_by_type": dict(+different), "unknown_source_by_type": dict(+unknown_source),
                "unknown_saved_by_type": dict(+unknown_saved)}

    return sites, {"owner": field(), "gate_facing": field(TURN_TOOLS), "variant": field(VARIANT_TOOLS)}


def record_kind(trees, index):
    start = index * TREE_STRIDE
    return struct.unpack_from("<H", trees, start + TREE_KIND)[0] if start + TREE_STRIDE <= len(trees) else 0


def plant_cells(active, markers, trees, rock_limit):
    """Map active plant cells to the kind in section 1014. Record IDs are local to each map."""
    cells = np.flatnonzero(active & (markers > 0) & (markers <= rock_limit))
    return {cell: record_kind(trees, int(markers[cell])) for cell in cells}


def cliff_trees(source):
    """Trees on isolated slopes in actor-free maps. Editor clicks advance the simulation."""
    grid, layers = source.grid, source.layers
    # Only ruins, signposts and gallows were present in the actor-free controls.
    if (source.has_actors or source.orders or source.header["kind"] == "siege" or any(source.markers)
            or layers[UNIT_AT].any() or any(kind not in (39, SIGNPOST, 62) for _, kind, *_ in source.buildings)):
        return {}
    blocked = BORDER | WALL | MOAT | SEA | RIVER | PITCH_DITCH | FORD | FARMLAND
    slopes, markers = layers[CLIFF], layers[MARKER]
    selected = {}
    for cell, kind in plant_cells(grid.active, markers, source.trees, FIRST_ROCK[1]).items():
        if kind not in (1, 2, 3, 4) or layers[PATH][cell] or not slopes[cell]:
            continue
        x, y = grid.xy[cell]
        neighbors = [grid.cell(x + dx, y + dy) for dx, dy in SIDES]
        if any(i < 0 or not grid.active[i] or layers[LOGIC][i] & blocked or layers[BUILDING_AT][i]
               or (i != cell and markers[i]) for i in (cell, *neighbors)):
            continue
        # A tree between two steep banks can cut the only route along a narrow ledge.
        if slopes[cell] <= STEEPEST and any(min(slopes[neighbors[i]], slopes[neighbors[i + 4]]) > STEEPEST
                                            for i in (0, 2)):
            continue
        selected[cell] = kind
    return selected


def compare_plants(source, saved, trees):
    """Compare types at the same cells, including plants the editor created with a building.

    Missing categories describe the saved cell or the lack of a placement tool.
    A rocky cell alone cannot prove why a particular editor click failed.
    """
    active, markers = source.grid.active, saved[MARKER + 2000]
    before = plant_cells(active, source.layers[MARKER], source.trees, FIRST_ROCK[1])
    after = plant_cells(active, markers, trees, FIRST_ROCK[3])
    wanted, found = Counter(before.values()), Counter(after.values())
    matched, missing = Counter(), defaultdict(Counter)
    for cell, kind in before.items():
        if not kind:
            reason = "invalid source record"
        elif after.get(cell) == kind:
            matched[kind] += 1
            continue
        elif cell in after:
            reason = "different plant type" if after[cell] else "invalid target record"
        elif markers[cell] > FIRST_ROCK[3]:
            reason = "large rock marker"
        elif kind not in TREE_TOOLS:
            reason = "no editor tool"
        elif saved[LOGIC + 2000][cell] & ROCKY:
            reason = "rocky cell"
        else:
            reason = "no plant marker"
        missing[kind][reason] += 1
    return {kind: {"source": wanted[kind], "matched": matched[kind], "extra": found[kind] - matched[kind],
                   "missing": dict(missing[kind])} for kind in sorted(wanted | found)}


def plan_herds(units):
    """Return [(type, x, y)] herd clicks whose usual sizes add up to about the source animals."""
    clicks = []
    for kind, (_, usual) in HERD_TOOLS.items():
        left = sorted((x, y) for found, _, x, y in units if found == kind)
        total, groups = len(left), []
        while left:
            x, y = left[0]
            near = sorted((cell for cell in left if max(abs(cell[0] - x), abs(cell[1] - y)) <= HERD_REACH),
                          key=lambda cell: (cell[0] - x) ** 2 + (cell[1] - y) ** 2)[:usual]
            left = [cell for cell in left if cell not in set(near)]
            groups.append(near)
        groups.sort(key=len, reverse=True)
        for group in groups[:max(1, round(total / usual)) if total else 0]:
            middle = [sum(values) / len(group) for values in zip(*group)]
            clicks.append((kind, *min(group, key=lambda cell: (cell[0] - middle[0]) ** 2 + (cell[1] - middle[1]) ** 2)))
    return clicks


def omitted_pack(units, clicks):
    """Find one unrepresented predator pack, ignoring isolated stragglers.

    The normal click budget rounds to whole packs. Only consider an
    additional click where at least two authored animals were together
    and no planned pack already covers either of them.
    """
    def near(a, b):
        return max(abs(a[0] - b[0]), abs(a[1] - b[1])) <= HERD_REACH

    planned = [(x, y) for k, x, y in clicks if k == 45]
    missing = sorted((x, y) for k, _, x, y in units
                     if k == 45 and not any(near((x, y), p) for p in planned))
    if len(missing) >= 2:
        site = max(missing, key=lambda xy: sum(near(xy, p) for p in missing))
        if sum(near(site, p) for p in missing) >= 2:
            return site
    return None


def try_extra_pack(source, editor, edge, site, progress):
    """Use the native result to decide whether one extra pack improves fidelity."""
    index = source.grid.cell(*site)
    if index < 0 or not source.grid.active[index]:
        return edge
    cell = source.grid.target[index]
    # Check the saved ground *after* the first herds have populated it.
    tags = LOGIC, BUILDING_AT, UNIT_AT, MARKER, PATH
    saved = read_target(edge, TARGET_UNITS, *(tag + 2000 for tag in tags))
    logic, building, actor, marker, path = (
        np.frombuffer(saved[tag + 2000], LAYERS[tag])[cell] for tag in tags)
    if logic not in (0, LAND) or building or actor or marker or not path:
        return edge

    def population(table):
        return sum(struct.unpack_from("<2H", table, at + TARGET_UNIT_KIND - 2) == (2, 45)
                   for at in range(TARGET_UNIT_STRIDE, len(table), TARGET_UNIT_STRIDE))

    expected = sum(k == 45 for k, *_ in source.units)
    deficit = expected - population(saved[TARGET_UNITS])
    # A native click usually gives three or four. Do not disturb a map
    # where an extra four could only tie the existing population error.
    if deficit < 3:
        return edge
    tool = HERD_TOOLS[45][0]
    editor.select(tool, 1)
    editor.click(tool, 1, *site, (1, 2, 3))
    trial = editor.save(edge.with_name(edge.stem + "-pack.map"))
    actual = population(read_target(trial, TARGET_UNITS)[TARGET_UNITS])
    if abs(expected - actual) < deficit:
        progress(f"additional predator pack at {site}, {actual} of {expected} animals")
        return trial
    editor.load(edge)
    return edge


def adjust_herds(source, ground, clicks):
    """Move rocky centres only to vacant, reachable land near the original height.

    Reachability starts in the authored path graph, as a native rock has no
    outgoing edges. Require at least one reciprocal native path from each new
    centre. Leave unresolved clicks unchanged and identify them for reporting.
    """
    grid, old = source.grid, source.layers

    def layer(tag):
        return np.frombuffer(ground[tag + 2000], LAYERS[tag])[grid.target]

    logic, height, path, building, occupied, marker, cliff = map(
        layer, (LOGIC, HEIGHT, PATH, BUILDING_AT, UNIT_AT, MARKER, CLIFF))

    def native_exit(x, y, cell):
        for side, (dx, dy) in enumerate(SIDES):
            other = grid.cell(x + dx, y + dy)
            if (other >= 0 and grid.active[other] and logic[other] in (0, LAND)
                    and path[cell] & (1 << side) and path[other] & (1 << ((side + 4) % 8))
                    and not building[other] and not marker[other]):
                return True
        return False

    reserved = {(x, y) for _, _, x, y in source.units} | {(x, y) for _, x, y in clicks}
    # Transported scenario markers carry the translated map coordinates.
    for a, b, ref, _ in scenario.MARKER_ROW.iter_unpack(source.markers):
        if ref:
            reserved.add((a - OFFSET, b - OFFSET))
    fixed, moves, blocked = [], [], []
    for kind, x, y in clicks:
        cell = grid.cell(x, y)
        if cell < 0 or not grid.active[cell] or not logic[cell] & ROCKY:
            fixed.append((kind, x, y))
            continue
        level = int(old[HEIGHT][cell])
        choices, seen, queue = [], {cell}, [(x, y, cell, 0)]
        for a, b, i, steps in queue:
            if steps == HERD_REACH:
                continue
            for side, (dx, dy) in enumerate(SIDES):
                u, v = a + dx, b + dy
                j = grid.cell(u, v)
                distance = (u - x)**2 + (v - y)**2
                if (j < 0 or not grid.active[j] or j in seen or distance > HERD_REACH**2
                        or not old[PATH][i] & (1 << side) or not old[PATH][j] & (1 << ((side + 4) % 8))
                        or old[LOGIC][j] not in (0, LAND) or old[BUILDING_AT][j] or old[MARKER][j]
                        or building[j] or marker[j] or logic[j] not in (0, LAND, ROCKY, ROCKY | LAND)):
                    continue
                seen.add(j)
                if abs(int(old[HEIGHT][j]) - level) > STEEPEST:
                    continue
                # Cross the original accessible strip converted to rock, never
                # a new wall, building, tree, watercourse or obstacle.
                queue.append((u, v, j, steps + 1))
                diff = abs(int(height[j]) - level)
                if (logic[j] & ROCKY or not path[j] or occupied[j] or old[UNIT_AT][j]
                        or diff > STEEPEST or (u, v) in reserved or not native_exit(u, v, j)):
                    continue
                choices.append((distance, diff, steps + 1, int(cliff[j]), -int(path[j]).bit_count(),
                                -int(old[PATH][j]).bit_count(), u, v))
        if not choices:
            fixed.append((kind, x, y))
            blocked.append((kind, x, y))
            continue
        u, v = min(choices)[-2:]
        reserved.add((u, v))
        fixed.append((kind, u, v))
        moves.append({"kind": kind, "from": (x, y), "to": (u, v)})
    return fixed, moves, blocked


def yards_in_growing_order(placements):
    """Goods yards so that each one shares a side with an earlier one of its owner, as Crusader demands.

    ``placements`` holds (type, tool, owner, x, y) rows, one per quarter of a yard.
    """
    left, ordered = list(placements), []
    while left:
        reached = {row[2:] for row in ordered}
        row = next((row for row in left if any((row[2], row[3] + dx * step, row[4] + dy * step) in reached
                                               for step in (2, 3) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))), left[0])
        left.remove(row)
        ordered.append(row)
    return ordered


@dataclass(frozen=True)
class TowerRuin:
    """A destroyed tower that has a native, impassable castle ruin counterpart.

    The editor accepts tools 115–119 but reports width -1 and creates nothing.
    Tools 438–440 create neutral type 39. Its look alone is ambiguous because
    the ordinary non-castle ruins reuse some of the same variant numbers.
    """
    tool: int
    frame: int
    cells: tuple

    @classmethod
    def candidates(cls, source, table):
        # Only the fully destroyed P1 forms tested on land. In particular, a
        # partly damaged tower must not become a permanent neutral obstacle.
        forms = {87: (438, 4, 29), 88: (439, 5, 86), 89: (440, 6, 172)}
        grid, layers = source.grid, source.layers
        found = {}
        for slot, kind, owner, x, y, look in source.buildings:
            if kind not in forms or owner != 1 or look:
                continue
            tool, side, frame = forms[kind]
            at = slot * 712
            if (struct.unpack_from("<2I", table, at) != (frame, 52)
                    or struct.unpack_from("<I", table, at + 248)[0] != side
                    or struct.unpack_from("<hH", table, at + 268) != (0, 0)):
                continue
            cells = [grid.cell(x + dx, y + dy) for dy in range(side) for dx in range(side)]
            if (-1 in cells or not grid.active[cells].all() or layers[PATH][cells].any()
                    or not (layers[LOGIC][cells] == 0x8400).all()
                    or not (layers[BUILDING_AT][cells] == slot).all()
                    or np.count_nonzero(layers[BUILDING_AT] == slot) != side * side):
                continue
            found[slot] = cls(tool, frame, tuple(cells))
        return found

    def matches(self, slot, table, saved):
        """Check the saved Crusader slot and source-aligned layer views."""
        at = slot * BUILDING_STRIDE
        cells = list(self.cells)
        return (slot > 0 and struct.unpack_from("<2I", table, at) == (self.frame, 52)
                and struct.unpack_from("<I", table, at + 248)[0] ** 2 == len(cells)
                and struct.unpack_from("<hH", table, at + 268) == (0, 0)
                and struct.unpack_from("<H", table, at + VARIANT_FIELD)[0] == self.frame - 1
                and (saved[BUILDING_AT + 2000][cells] == slot).all()
                and np.count_nonzero(saved[BUILDING_AT + 2000] == slot) == len(cells)
                and (saved[LOGIC + 2000][cells] == 0x8400).all() and not saved[PATH + 2000][cells].any())


def plan_buildings(source):
    """Return (placements in build order, Counter of held types, Counter of substitutes)."""
    held, substituted, placements = Counter(), Counter(), []
    def rank(row):
        kind = row[1]
        return (0 if kind in KEEPS else 1 if kind == GOODS_YARD else 2 if kind in TOWERS else 3 if kind in GATES else 4, row[0])
    for index, kind, owner, x, y, look in sorted(source.buildings, key=rank):
        if kind in PARENT_MAKES:
            continue
        ruin = getattr(source, "tower_ruins", {}).get(index)
        if ruin:
            placements.append((39, ruin.tool, owner, x, y))
            continue
        tool = VARIANT_TOOLS[kind].get(look) if kind in VARIANT_TOOLS else BUILDING_TOOLS.get(kind)
        if kind in TURN_TOOLS:
            tool = TURN_TOOLS[kind].get(look, tool)
        if tool is None:
            held[f"building type {kind}" + (f" look {look}" if kind in VARIANT_TOOLS else "")] += 1
            continue
        if kind in SUBSTITUTED:
            substituted[SUBSTITUTED[kind]] += 1
        dx, dy = SHIFTED.get(kind, (0, 0))
        placements.append((kind, tool, max(owner, 1), x + dx, y + dy))
    yards = [row for row in placements if row[0] == GOODS_YARD]
    first = next((index for index, row in enumerate(placements) if row[0] == GOODS_YARD), 0)
    placements[first:first + len(yards)] = yards_in_growing_order(yards)
    return placements, held, substituted


def not_standing(placements, table):
    """The placements, keeps aside, that Crusader's building table does not hold."""
    standing = {(kind, x - OFFSET, y - OFFSET) for _, kind, _, x, y, _ in building_rows(b"\0" * 812 + table, 812)}
    return [row for row in placements if row[0] not in KEEPS and (row[0], row[3], row[4]) not in standing]


def plan_moat(cells):
    """Plan three-by-three digs while retaining the original edge coverage and click order."""
    def square(x, y):
        return [(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]

    wanted, covered, full = set(cells), Counter(), []
    for cell in cells:
        area = square(*cell)
        if wanted.issuperset(area):
            full.append(cell)
            covered.update(area)

    # Only drop a click if every tile still has another dig. Work backwards
    # to prefer earlier clicks, then replay survivors in their original order.
    centres = []
    for centre in reversed(full):
        area = square(*centre)
        if all(covered[tile] > 1 for tile in area):
            covered.subtract(area)
        else:
            centres.append(centre)
    centres.reverse()

    def score(centre):
        # Nine tiles per dig: maximize overlap first, then newly covered tiles.
        inside = wanted.intersection(square(*centre))
        return len(inside), sum(tile not in covered for tile in inside)

    for cell in cells:
        if cell not in covered:
            best = max(square(*cell), key=score)
            centres.append(best)
            covered.update(square(*best))
    return centres


def standing_place(grid, rock, height, x, y):
    """The unit's own cell, or the nearest one Crusader has not turned into rock, on about the same level."""
    own = grid.cell(x, y)
    if own < 0 or not rock[own]:
        return x, y
    near = [(dx * dx + dy * dy, abs(int(height[cell]) - int(height[own])), x + dx, y + dy)
            for dx in range(-UNIT_REACH, UNIT_REACH + 1) for dy in range(-UNIT_REACH, UNIT_REACH + 1)
            if (cell := grid.cell(x + dx, y + dy)) >= 0 and not rock[cell]]
    near = [row for row in near if row[1] <= STEEPEST] or near
    return min(near)[2:] if near else (x, y)


class Battlements:
    """Prefer the same tower or wall walk. Allow one vertical step on adjoining parapets."""

    PLATFORM = 0x10000000
    FIXED = (41, 61)

    def __init__(self, source, ground, stair_plans=()):
        def layer(tag):
            return np.frombuffer(ground[tag + 2000], LAYERS[tag])[source.grid.target]

        self.grid, self.source = source.grid, source.layers
        self.logic, self.path, self.height = map(layer, (LOGIC, PATH, HEIGHT))
        self.building, self.owner, self.occupied = map(layer, (BUILDING_AT, OWNER, UNIT_AT))
        self.reserved = {(x, y) for k, _, x, y in source.units if k in UNIT_TOOLS or k == LORD}
        self.fixed = {(x, y) for k, _, x, y in source.units if k in self.FIXED}
        self.moves = []
        self.displaced = defaultdict(list)
        for plan in stair_plans:
            for start, end in plan.placements:
                seat = tuple(map(int, self.grid.xy[end]))
                self.reserved.add(seat)
                self.displaced[access.ARCHER, plan.owner, start].append((plan.anchor, seat))

    def position(self, kind, player, x, y):
        """Small tower corners and some wall tops become solid in Crusader."""
        cell = self.grid.cell(x, y)
        if cell < 0 or kind in self.FIXED:
            return x, y
        if seats := self.displaced.get((kind, player, cell)):
            anchor, point = seats.pop(0)
            self.moves.append({"kind": kind, "player": player, "tower": anchor, "from": (x, y), "to": point})
            return point
        original, native = self.source[LOGIC][cell], self.logic[cell]
        tower = bool(original & self.PLATFORM and self.building[cell])
        if tower:
            # Tower equipment needs the centre tile even if an archer shared it in SH1.
            if self.path[cell] and (x, y) not in self.fixed:
                return x, y
        elif not (original & WALL and (not self.path[cell] or native & ROCKY)):
            return x, y

        level = int(self.source[HEIGHT][cell])
        # Raised crenellations and wooden walls can stand one step above the adjoining walk.
        tolerance = STEEPEST if tower or original & (0x400000 | WOOD) else 0
        choices = []
        for dx in range(-2, 3):
            for dy in range(-2, 3):
                a, b = x + dx, y + dy
                i = self.grid.cell(a, b)
                if (i < 0 or not self.grid.active[i] or not self.path[i] or self.occupied[i]
                        or (a, b) in self.reserved):
                    continue
                diff = abs(int(self.height[i]) - level)
                same_platform = tower and self.building[i] == self.building[cell] and self.logic[i] & self.PLATFORM
                if not same_platform and (
                        not self.logic[i] & WALL or self.logic[i] & ROCKY or diff > tolerance
                        or self.owner[i] != (player - 1 if tower else self.source[OWNER][cell])
                        or (tower and max(abs(dx), abs(dy)) > 1)):
                    continue
                choices.append((not same_platform, dx * dx + dy * dy, diff, a, b))
        if not choices:
            return x, y
        _, _, _, a, b = min(choices)
        self.reserved.add((a, b))
        self.moves.append({"kind": kind, "player": player, "from": (x, y), "to": (a, b)})
        return a, b


def signposts(source):
    return [(x, y) for _, kind, _, x, y, _ in source.buildings if kind == SIGNPOST]


def moved_courtyards(source, placements):
    """(owner, x, y) of automatic goods yards to delete, because the source has that owner's yard elsewhere."""
    yards = {(owner, x, y) for _, kind, owner, x, y, _ in source.buildings if kind == GOODS_YARD}
    owners = {owner for owner, _, _ in yards}
    cells = []
    for kind, tool, owner, x, y in placements:
        if kind in KEEPS and owner in owners:
            dx, dy = KEEP_YARD[tool]
            if (owner, x + dx, y + dy) not in yards:
                cells.append((owner, x + dx + 1, y + dy + 1))
    return cells


class SiegeAssault:
    """Convert a single defended castle into an opposing stronghold, with a real player army."""

    def __init__(self, source):
        self.roster = source.scenario_report["attack_roster"]
        self.deployed = []
        self.relocated = []
        posts = signposts(source)
        keeps = [(owner, x, y) for _, kind, owner, x, y, _ in source.buildings if kind in KEEPS]
        need(len(posts) == 1 and len(keeps) == 1 and keeps[0][0] == 1,
             "Assault conversion needs exactly one signpost and a single player-one castle.")
        need([o for k, o, _, _ in source.units if k == LORD] == [1], "Expected a single defending lord.")
        need(not any(o == 2 for _, _, o, *_ in source.buildings)
             and not any(o == 2 and k in UNIT_TOOLS for k, o, *_ in source.units),
             "Cannot assign this castle to an already occupied second player.")
        self.origin = posts[0][0], posts[0][1] + 2
        source.buildings = [(i, k, 2 if o == 1 and k != SIGNPOST else o, x, y, look)
                            for i, k, o, x, y, look in source.buildings]
        # Wall cells store zero-based owner IDs. Leave other ground, including neutral cells, alone.
        wall = (source.layers[LOGIC] & WALL) != 0
        owners = source.layers[OWNER].copy()
        need(not np.any(wall & (owners == 1)), "Player two already owns walls.")
        owners[wall & (owners == 0)] = 1
        source.layers[OWNER] = owners
        # The normal editor fallback for owner zero would turn these into extra player troops.
        self.neutral = Counter(k for k, o, *_ in source.units if not o and k in UNIT_TOOLS)
        source.units = [(k, 2 if o == 1 else o, x, y) for k, o, x, y in source.units if o or k not in UNIT_TOOLS]
        source.orders = assault_orders(source.orders)

    def plan(self, grid, saved):
        """Grow one compact formation on open, mutually reachable cells in the actual native save."""
        def layer(tag):
            return np.frombuffer(saved[tag + 2000], LAYERS[tag])[grid.target]

        path = layer(PATH)
        clear = grid.active & np.isin(layer(LOGIC), (0, LAND)) & (path != 0)
        for tag in (BUILDING_AT, UNIT_AT, MARKER):
            clear &= layer(tag) == 0
        start = grid.cell(*self.origin)
        need(start >= 0 and clear[start], "The siege deployment tile below the signpost is blocked.")
        count = sum(self.roster.values())
        # The editor can reject individual clicks on otherwise connected slopes.
        # Reserve the next ring of valid cells for observed omissions only.
        limit = count + max(8, count // 10)
        cells, seen = [self.origin], {self.origin}
        for x, y in cells:
            if len(cells) == limit:
                break
            bits = int(path[grid.cell(x, y)])
            for side, (dx, dy) in enumerate(SIDES):
                point = x + dx, y + dy
                if point in seen or not bits & (1 << side):
                    continue
                i = grid.cell(*point)
                if i >= 0 and clear[i] and int(path[i]) & (1 << ((side + 4) % 8)):
                    seen.add(point)
                    cells.append(point)
                    if len(cells) == limit:
                        break
        need(len(cells) >= count, f"Only {len(cells)} of {count} attackers fit near the signpost.")
        # Group like units together. Preserve the authored slot order within the formation.
        kinds = (k for k, n in self.roster.items() for _ in range(n))
        self.deployed = [(k, x, y) for k, (x, y) in zip(kinds, sorted(cells[:count]))]
        self.spare = cells[count:]

    @staticmethod
    def read_army(troops):
        lords, player = [], Counter()
        for start in range(TARGET_UNIT_STRIDE, len(troops), TARGET_UNIT_STRIDE):
            k, = struct.unpack_from("<H", troops, start + TARGET_UNIT_KIND)
            owner = troops[start + scenario.TARGET_UNIT_PLAYER]
            if k == LORD:
                lords.append(owner)
            if owner == 1 and k in UNIT_TOOLS:
                need(struct.unpack_from("<H", troops, start + 140)[0] == 2,
                     "Pending or inactive unit in the player's deployment.")
                x, y = struct.unpack_from("<2H", troops, start + 196)
                player[k, x - OFFSET, y - OFFSET] += 1
        return lords, player

    def omissions(self, troops):
        """Choose the closest available spare for each refusal. Never add to an unexpected army."""
        _, player = self.read_army(troops)
        need(not (player - Counter(self.deployed)), "Unexpected or moved unit in the player's deployment.")
        replacements = []
        for i, (kind, x, y) in enumerate(self.deployed):
            if player[kind, x, y]:
                continue
            need(self.spare, "No reachable deployment cells remain for rejected units.")
            point = min(self.spare, key=lambda p: (p[0] - x) ** 2 + (p[1] - y) ** 2)
            self.spare.remove(point)
            self.relocated.append({"kind": kind, "from": (x, y), "to": point})
            self.deployed[i] = (kind, *point)
            replacements.append(self.deployed[i])
        return replacements

    def verify(self, saved):
        """Never return a successful conversion for a partial deployment or a friendly castle."""
        keeps = [o for _, k, o, *_ in building_rows(bytes(BUILDING_STRIDE) + saved[TARGET_BUILDINGS], BUILDING_STRIDE)
                 if k in KEEPS]
        lords, player = self.read_army(saved[TARGET_UNITS])
        need(keeps == [2] and lords == [2], "The defending castle or lord did not survive conversion.")
        expected = Counter(self.deployed)
        need(player == expected, f"Saved assault differs by {sum((expected - player).values())} missing and "
             f"{sum((player - expected).values())} extra or moved units.")
        return {"origin": self.origin, "troops_verified": sum(player.values()), "defender": 2, "moves": self.relocated,
                "unplaced_neutral_units": dict(self.neutral)}


def crusader_ground(source):
    """The source's ground textures as Crusader draws and farms them."""
    ground = source.layers[VISUAL]
    ground = np.where(ground == UNTOUCHED, GRASS, ground)
    for _, kind, _, x, y, _ in source.buildings:
        side = FARM_SIDES.get(kind)
        if side:
            # The square can cross the diamond edge, where the index contains -1.
            cells = source.grid.index[x:x + side, y:y + side]
            ground[cells[cells >= 0]] = GRASS
    return ground


def covered_by(source, kinds):
    """Which cells lie under a building of these types."""
    return np.isin(source.layers[BUILDING_AT], [row[0] for row in source.buildings if row[1] in kinds])


def ore_under_buildings(source):
    """The ore flags under mines, pitch rigs and quarries. Crusader refuses to place them elsewhere."""
    return np.where(covered_by(source, ORE_BUILDINGS), source.layers[LOGIC] & (BOULDERS | PEBBLES | IRON | MARSH | OIL), 0)


def painted_ground(source, blank):
    """The blank map's layers with the ore and the grass that mines and farms are placed on."""
    to, ore = source.grid.target, ore_under_buildings(source)
    logic = np.frombuffer(bytearray(blank[LOGIC + 2000]), "<u4")
    logic[to[ore > 0]] = LAND | ore[ore > 0]
    visual = np.frombuffer(bytearray(blank[VISUAL + 2000]), "u1")
    farms = crusader_ground(source) == GRASS
    visual[to[farms]] = GRASS
    return {LOGIC + 2000: logic.tobytes(), VISUAL + 2000: visual.tobytes()}


def land_layers(source, flat, held, early=None):
    """Crusader's cell layers: source terrain around the structures already standing on the flat map."""
    grid, layers = source.grid, source.layers
    logic, target = layers[LOGIC], {identity: np.frombuffer(bytearray(flat[identity]), LAYERS[identity - 2000]) for identity in
                                    (LOGIC + 2000, VISUAL + 2000, HEIGHT + 2000, GROUND_HEIGHT + 2000, CLIFF + 2000,
                                     MARKER + 2000, OWNER + 2000)}
    to = grid.target
    farmland = (np.frombuffer(flat[LOGIC + 2000], "<u4")[to] & FARMLAND) > 0
    occupied = (np.frombuffer(flat[BUILDING_AT + 2000], "<u2")[to] > 0) | farmland
    flat_height = np.frombuffer(flat[HEIGHT + 2000], "u1")[to].astype(int)
    building = layers[BUILDING_AT] > 0
    inner = grid.active & ((logic & BORDER) == 0)
    wall = ((logic & WALL) != 0) & ~building & ~occupied & inner
    ground = logic & COPIED_LOGIC
    ground = np.where((ground & (SEA | ROCKY | RIVER | FORD)) == 0, ground | LAND, ground)
    ground = np.where(building | ((logic & TREE) != 0), LAND | ore_under_buildings(source), ground)

    def put(identity, cells, values):
        target[identity + 2000][to[cells]] = values[cells]
    put(VISUAL, inner, crusader_ground(source))
    put(GROUND_HEIGHT, inner, layers[GROUND_HEIGHT])
    open_ground = inner & ~occupied & ~wall
    put(LOGIC, open_ground, ground)
    put(HEIGHT, open_ground, np.where(building, layers[GROUND_HEIGHT], layers[HEIGHT]))
    put(CLIFF, open_ground, np.where(building, 0, layers[CLIFF]))
    put(LOGIC, wall, logic)
    put(HEIGHT, wall, layers[HEIGHT])
    put(CLIFF, wall, layers[CLIFF])
    put(OWNER, inner & ~occupied, layers[OWNER])
    # A blank map's ground is 8 high; a structure keeps its own height above the source ground.
    standing = occupied & inner
    put(HEIGHT, standing, np.clip(flat_height - 8 + layers[GROUND_HEIGHT].astype(int), 0, 255))
    # Stronghold 1 levelled the ground when it placed these.
    put(HEIGHT, standing & (farmland | covered_by(source, ON_OWN_GROUND)), layers[HEIGHT])

    rocks = bytearray(flat[ROCKS])
    for cell in np.flatnonzero(grid.active & (layers[MARKER] > FIRST_ROCK[1]) & ~occupied):
        number = int(layers[MARKER][cell]) - FIRST_ROCK[1]
        start = number * ROCK_STRIDE
        record = bytearray(source.rocks[start:start + ROCK_STRIDE])
        if len(record) < ROCK_STRIDE or not any(record):
            held["rock without a record"] += 1
            continue
        x, y = struct.unpack_from("<2H", record, ROCK_XY)
        origin = grid.cell(x, y)
        if origin < 0 or np.abs(grid.xy[cell] - (x, y)).max() > 5:
            held["rock with a stray record"] += 1
            continue
        struct.pack_into("<2H", record, ROCK_XY, x + OFFSET, y + OFFSET)
        struct.pack_into("<I", record, ROCK_CELL, int(to[origin]))
        rocks[start:start + ROCK_STRIDE] = record
        target[MARKER + 2000][to[cell]] = FIRST_ROCK[3] + number
    if early:
        # The raised native save owns section 1014. Its tree IDs and footprint
        # flags must travel together when the original terrain is restored.
        ids = np.frombuffer(early[MARKER + 2000], "<u2")[to]
        add = (ids > 0) & (ids <= FIRST_ROCK[3])
        need(not target[MARKER + 2000][to[add]].any(), "Early tree would replace an existing marker.")
        put(MARKER, add, ids)
        target[LOGIC + 2000][to] |= np.frombuffer(early[LOGIC + 2000], "<u4")[to] & TREE
    return {**{identity: values.tobytes() for identity, values in target.items()}, ROCKS: bytes(rocks)}


class Editor(native.NativeEditor):
    """The shared pinned editor without the single-profile size and kind limits."""

    def __init__(self, game_root, working_dir, size):
        super().__init__(game_root, working_dir)
        self.active_size = size
        self.mapper_size = self.bind("DLL_GetMapperSize", c_int32, c_int32)
        self.ticks = Ticks(self, size)

    def create(self, kind, multiplayer):
        reply = native._GuardedBuffer(c_int32, 128)
        # Crusader's menus offer only invasions and free building. Economic missions keep their own
        # events as invasions, and sieges become the defence of their castle.
        mode = 0 if kind == "free build" else 3
        self.pre_init(self.active_size, mode, 0, int(multiplayer), reply.pointer)
        reply.check()
        self.ready()

    def ready(self):
        self.set_mode(11, 0)
        self.set_player(1)
        self.set_mode(14, 10)
        self.ticks.settle()

    def load(self, path, *, refused=ValueError):
        """Only an explicit native refusal may discard an optional trial.

        Buffer damage, a wrong map size and initialization errors remain fatal.
        """
        reply, name = native._GuardedBuffer(c_int32, 128), str(path).encode("utf-16-le")
        self.pre_init(160, 0, 0, 0, reply.pointer)
        status = int(self.load_map(name, len(name), reply.pointer, 1))
        reply.check()
        if status <= 0:
            raise refused("Crusader refused the staged map.")
        need(reply.pointer[1] == self.active_size, "Crusader loaded an unexpected map size.")
        self.ready()

    def save(self, path):
        need(not path.exists(), "Native output already exists.")
        name, half = str(path).encode("utf-16-le"), self.active_size // 2
        status = int(self.save_map(name, len(name), half, half, -1, -1, 0, 0, 1))
        need(status > 0 and path.is_file(), "Crusader could not save the map.")
        return path

    def finish_deployment(self):
        """Activate every pending unit together without a battle during editor placement."""
        self.ticks.camera["paused"] = 0
        try:
            self.ticks.settle()
        finally:
            self.ticks.camera["paused"] = 1

    def select(self, tool, player):
        self.set_player(player)
        self.start_action(tool)
        self.ticks.settle()

    def click(self, tool, player, x, y, states, brush=1):
        for state in states:
            self.action(tool, x + OFFSET, y + OFFSET, brush, player, 0, 0, state)
            self.ticks.settle()

    def build(self, tool, player, x, y):
        self.select(tool, player)
        middle = max(1, int(self.mapper_size(tool))) // 2  # only answers for the selected tool
        self.click(tool, player, x + middle, y + middle, (1, 2, 2, 3))


class Ticks(native._Ticks):
    """Editor ticks with the camera at the centre of any map size."""

    def __init__(self, editor, size):
        super().__init__(editor)
        half = size // 2
        self.camera = dict(
            mouseOverX=400, mouseOverY=400, screenCentreTileX=400, screenCentreTileY=400,
            screenCentrePosX=2 * (half // 2), screenCentrePosY=half - 1, paused=0, screenTilesWide=10, screenTilesHigh=30,
            radarMapWidth=124, radarMapHeight=124, radarZoom=1, screenZoom=1, buildingOverDepth=-49, troopOverdepth=0,
            scrBoundsLeft=max(1, half // 2 - 6), scrBoundsRight=min(half, half // 2 + 6),
            scrBoundsTop=max(1, half - 16), scrBoundsBottom=min(size, half + 71))

    def settle(self):
        values = {name: 0 for name in self.spec["order"]}
        values.update({name: buffer.pointer for name, buffer in self.buffers.items()})
        values.update(self.camera)
        count = int(self.call(*(values[name] for name in self.spec["order"])))
        for buffer in self.buffers.values():
            buffer.check()
        need(0 <= count <= self.spec["memory"], "Native tile count outside its buffer.")


def read_target(path, *identities):
    return {identity: rewrite.read_section(path, identity, max_section_bytes=READ_LIMIT) for identity in identities}


def neutral_free_build(source):
    """Only the free build layout covered by the river and animal controls."""
    return (source.header["kind"] == "free build" and not source.header["multiplayer"]
            and not any(source.markers)
            and all(kind in (39, SIGNPOST, 62) for _, kind, *_ in source.buildings)
            and all(kind in (44, 46) and owner == 0 for kind, owner, *_ in source.units))


class PausedPass:
    """Test a terrain change against a no-edit save before replacing the map."""

    Mismatch = access.Mismatch
    require = staticmethod(access.require)
    extra_checks = ()

    def __init__(self, source):
        self.source = source
        self.grid = source.grid
        self.layers = tuple(k + 2000 for k in LAYERS)

    def verify_round_trip(self, original, loaded):
        """Reject losses common to both trials, including displaced actors.

        A paused editor save can change non-placement fields in four
        tables. Compare their placements and the other sections verbatim.
        """
        stable = set(original) - {TARGET_BUILDINGS, TARGET_UNITS, TREES, SIGNPOSTS}
        self.require(all(original[k] == loaded[k] for k in stable), "Editor reload changed a fixed section.")

        def placements(data):
            buildings = bytes(BUILDING_STRIDE) + data[TARGET_BUILDINGS]
            posts = data[SIGNPOSTS]
            count, = struct.unpack_from("<i", posts, ARRIVAL_COUNT)
            self.require(0 <= count <= ARRIVAL_SLOTS, "Invalid signpost arrival count.")
            units = data[TARGET_UNITS]
            actors = crews.crusader_actors(units)
            # Both saves can lose the same link to an unchanged controller.
            # Compare the unit side with the original before accepting either.
            state = {slot: (wildlife.group_link(units, slot * TARGET_UNIT_STRIDE),
                            wildlife.target_health(units, slot * TARGET_UNIT_STRIDE))
                     for slot in actors}
            # The count describes only the last block. An earlier post can
            # still move or lose its entire formation when that count is zero.
            return (list(building_rows(buildings, BUILDING_STRIDE, looks=True)), actors, state,
                    count, posts[arrivals.SLOTS:arrivals.BLOCK_END])

        self.require(placements(original) == placements(loaded), "Editor reload changed a placement or arrival.")
        receipt = getattr(self.source, "crew_receipt", None)
        if receipt is not None:
            try:
                crews.verify(receipt, loaded)
            except crews.CrewMismatch as error:
                raise self.Mismatch(str(error)) from error
        a, b = (np.frombuffer(data[TREES], "u1").reshape(-1, TREE_STRIDE) for data in (original, loaded))
        self.require(np.array_equal(a[:, :20], b[:, :20]) and np.array_equal(a[:, 24:], b[:, 24:]),
                     "Editor reload changed a plant.")

    def verify_control(self, original, baseline):
        self.verify_round_trip(original, baseline)

    def verify_reopened(self, trial, reopened):
        self.verify_round_trip(trial, reopened)

    def apply(self, editor, converted, cells, sections, report, metric, *, keep_staged=False, retain_original=None):
        tags = (*self.layers, 3021, 3007, TARGET_BUILDINGS, TARGET_UNITS, TARGET_GROUPS, TREES, ROCKS,
                SIGNPOSTS, *self.source.scenario, scenario.MAP_MARKERS, *self.extra_checks)
        tags += tuple(k for k in sections if k not in tags)
        # Compare against the same paused editor round trip without edits.
        # All actor and order records must survive the comparison verbatim.
        paused = editor.ticks.camera["paused"]
        try:
            with tempfile.TemporaryDirectory(dir=converted.parent) as folder:
                folder = Path(folder)
                staged = folder / "staged.map"
                rewrite.rewrite_map(converted, staged, sections, compressor=encode_dcl_runs)
                editor.ticks.camera["paused"] = 1
                editor.load(converted)
                control = editor.save(folder / "control.map")
                editor.load(staged, refused=self.Mismatch)
                trial = editor.save(folder / "trial.map")
                baseline = read_target(control, *tags)
                self.verify_control(read_target(converted, *tags), baseline)
                candidate = read_target(trial, *tags)
                verified = self.verify(cells, baseline, candidate)
                del baseline
                editor.load(trial, refused=self.Mismatch)
                reopened = editor.save(folder / "reopened.map")
                self.verify_reopened(candidate, read_target(reopened, *tags))
                # Terrain edits need the editor's new paths. Isolated record
                # changes need no new geometry. Keep the verified input in
                # that case to avoid unrelated first-load normalization.
                if retain_original is not None:
                    # A failed replacement must still leave converted.map readable.
                    with converted.open("rb") as old, retain_original.open("xb") as backup:
                        shutil.copyfileobj(old, backup)
                (staged if keep_staged else trial).replace(converted)
                report.update(restored=len(cells))
                report[metric] = verified
        except self.Mismatch as error:
            report["held"] = str(error)
        finally:
            editor.ticks.camera["paused"] = paused
        return report


class RiverPass(PausedPass):
    """Restore blocked river ground after the editor has created vegetation.

    Placing a plant needs dry ground. Keeping its dry footprint over a river
    can leave a walkable bridge, even with the river bit set. The native
    marker and plant record stay linked when the ground is restored.
    """

    def source_cells(self):
        src = self.source.layers
        # In both controls a 0x1000 footprint was a waterside plant and
        # 0x3000 was a tree. Exclude mixed terrain, fords and crossings.
        return np.flatnonzero(self.grid.active & np.isin(src[LOGIC], (RIVER | 0x1000, RIVER | TREE))
                              & (src[PATH] == 0) & (src[BUILDING_AT] == 0) & (src[UNIT_AT] == 0)
                              & (src[MARKER] > 0) & (src[MARKER] <= FIRST_ROCK[1]))

    @staticmethod
    def linked(trees, plant, xy, cell):
        # Same record layout in both games. Validate both the coordinates
        # and the diamond index before trusting a marker as a plant.
        if not record_kind(trees, plant):
            return False
        return struct.unpack_from("<2H2xI", trees, plant * TREE_STRIDE + 98) == (*xy, cell)

    def sites(self, cells, saved):
        src = self.source.layers
        layers = {k: np.frombuffer(saved[k + 2000], LAYERS[k]) for k in (LOGIC, BUILDING_AT, UNIT_AT, MARKER)}
        result = []
        for cell in cells:
            i = self.grid.target[cell]
            if layers[UNIT_AT][i] or layers[BUILDING_AT][i]:
                continue
            plant = int(layers[MARKER][i])
            terrain = int(layers[LOGIC][i])
            marker = int(src[MARKER][cell])
            if not self.linked(self.source.trees, marker, self.grid.xy[cell], cell):
                continue
            kind = record_kind(self.source.trees, marker)
            if not plant:
                if kind not in (1, 2, 3) or src[LOGIC][cell] != RIVER | TREE or terrain not in (0, LAND):
                    continue
            else:
                if (kind != 10 or src[LOGIC][cell] != RIVER | 0x1000 or plant > FIRST_ROCK[3]
                        or terrain not in (TREE, TREE | LAND) or record_kind(saved[TREES], plant) != kind):
                    continue
                if not self.linked(saved[TREES], plant, self.grid.xy[cell] + OFFSET, i):
                    continue
            result.append(cell)
        return np.asarray(result, dtype=np.intp)

    def bank_edges(self, cells):
        """Yield a neighboring tile and the bit that leads back into the river."""
        for x, y in self.grid.xy[cells]:
            for side, (dx, dy) in enumerate(SIDES):
                i = self.grid.cell(x + dx, y + dy)
                if i >= 0 and self.grid.active[i]:
                    yield self.grid.target[i], 1 << ((side + 4) % 8)

    def verify_paths(self, cells, before, after):
        old, new = (np.frombuffer(data[PATH + 2000], "u1") for data in (before, after))
        sites = self.grid.target[cells]
        # Only movement into or out of a restored cell can disappear. A
        # neighbor must retain an exit and every source route it still had.
        expected = old.copy()
        expected[sites] = 0
        for neighbor, inbound in self.bank_edges(cells):
            expected[neighbor] &= 255 ^ inbound
        active = self.grid.target[self.grid.active]
        self.require(np.array_equal(new, expected)
                     and not ((old[active] ^ new[active]) & self.source.layers[PATH][self.grid.active]).any(),
                     "Movement directions do not match the restored river.")
        closed = np.flatnonzero((old != 0) & (new == 0))
        self.require(np.isin(closed, sites).all(), "Another tile lost its last route.")

        # Section 3021 assigns native connected regions. IDs can be
        # renumbered. Surviving regions must still correspond one to one.
        a, b = (np.frombuffer(data[3021], "<u2") for data in (before, after))
        self.require(not b[sites].any(), "River still belongs to a walkable region.")
        self.require(np.isin(np.flatnonzero((a == 0) != (b == 0)), sites).all(), "Unrelated region changed.")
        shared = (a != 0) & (b != 0)
        pairs = np.unique((a[shared].astype(np.uint32) << 16) | b[shared])
        self.require(len(pairs) == len(np.unique(pairs >> 16)) == len(np.unique(pairs & 65535)),
                     "A surviving region split or merged.")
        return len(closed)

    def verify(self, cells, before, after):
        same = set(before) - {LOGIC + 2000, PATH + 2000, TREES, 3021, 3007}
        self.require(all(before[k] == after[k] for k in same), "Placement, geometry or scenario changed.")
        # Paired saves differed at bytes 20 and 21 of plant records.
        # Require all other bytes, including kind and location, to match.
        def plants(data):
            rows = np.frombuffer(data[TREES], "u1").reshape(-1, TREE_STRIDE)
            return np.delete(rows, (20, 21), axis=1)
        self.require(np.array_equal(plants(before), plants(after)), "Plant identity or location changed.")
        old, new = (np.frombuffer(data[LOGIC + 2000], "<u4") for data in (before, after))
        expected = old.copy()
        sites = self.grid.target[cells]
        expected[sites] = RIVER | (old[sites] & LAND)
        # Crusader marks adjacent shoreline as land, including marsh and
        # vegetation. Accept only this one bit and only on an immediate bank.
        bank = np.zeros(len(old), dtype=bool)
        for neighbor, _ in self.bank_edges(cells):
            bank[neighbor] = True
        allowed = bank & np.isin(expected, (0, 0x2000, TREE, MARSH)) & (new == (expected | LAND))
        expected[allowed] |= LAND
        self.require(np.array_equal(new, expected), "Unexpected terrain change outside restored river or bank.")
        # Only one secondary flag changed in the two editor controls.
        a, b = (np.frombuffer(data[3007], "<u2") for data in (before, after))
        changed = np.flatnonzero(a != b)
        self.require(np.isin(changed, sites).all() and not a[changed].any() and (b[changed] == 16).all(),
                     "Unexpected secondary terrain flags.")
        return self.verify_paths(cells, before, after)

    def run(self, editor, converted, progress):
        cells = self.source_cells()
        if not len(cells):
            return None
        initial = read_target(converted, LOGIC + 2000, MARKER + 2000, BUILDING_AT + 2000, UNIT_AT + 2000, TREES)
        cells = self.sites(cells, initial)
        if not len(cells):
            return None
        progress("checking river cells under vegetation")
        report = {"candidates": len(cells), "restored": 0}
        logic = np.frombuffer(initial[LOGIC + 2000], "<u4").copy()
        logic[self.grid.target[cells]] = RIVER
        return self.apply(editor, converted, cells, {LOGIC + 2000: logic.tobytes()}, report, "closed")


class FortificationPass(PausedPass):
    """Shared editor controls for changed wall and building access."""

    @staticmethod
    def tower_edge_flags(logic, flags):
        return (logic == 0x10008000) & (flags == 0x810)

    def verify_control(self, original, baseline):
        # In the unedited mission41 and mission75 round trips, the first
        # paused save cleared bit 16 on the two leading edges of towers.
        # Require that exact geometry. The trial must match the control
        # there, and a second reload permits no further flag changes.
        if original[3007] != baseline[3007]:
            a, b = (np.frombuffer(d[3007], "<u2") for d in (original, baseline))
            cells = np.flatnonzero(a != b)
            at = np.frombuffer(original[3012], "<u2")[cells]
            logic = np.frombuffer(original[3003], "<u4")[cells]
            self.require(self.tower_edge_flags(logic, a[cells]).all() and (b[cells] == a[cells] - 16).all(),
                         "Unexpected secondary flag on reload.")
            records = bytes(BUILDING_STRIDE) + original[TARGET_BUILDINGS]
            lengths = {75: 2, 76: 3, 77: 4, 78: 4}
            towers = {n - 1: (x, y, lengths[k]) for n, k, _, x, y, _ in building_rows(records, BUILDING_STRIDE)
                      if k in lengths}
            xy = diamond(TARGET_SIZE)[cells]
            for tower in np.unique(at):
                self.require(tower in towers, "Unrelated tower flag changed.")
                x, y, length = towers[tower]
                edges = {(i, 0) for i in range(1, length + 1)} | {(0, i) for i in range(1, length + 1)}
                self.require(set(map(tuple, xy[at == tower] - (x, y))) == edges,
                             "Unexpected secondary flag outside large tower edges.")
            original = {**original, 3007: baseline[3007]}
        self.verify_round_trip(original, baseline)

    def board(self, data=None):
        if data is None:
            actors, layers = self.source.units, self.source.layers
        else:
            actors = [(k, o, x - OFFSET, y - OFFSET) for k, o, _, (x, y), _
                      in crews.crusader_actors(data[TARGET_UNITS]).values()]
            layers = {k: np.frombuffer(data[k + 2000], t)[self.grid.target] for k, t in LAYERS.items()}
        return access.Board(self.grid, actors, logic=layers[LOGIC], height=layers[HEIGHT],
                            ground=layers[GROUND_HEIGHT], marker=layers[MARKER], owner=layers[OWNER],
                            building=layers[BUILDING_AT], unit=layers[UNIT_AT], path=layers[PATH])


class TowerPass(FortificationPass):
    """Restore stair access without editing any of the placed actor records."""

    @staticmethod
    def tower_edge_flags(logic, flags):
        # The Vipers Nest has both platform variants on the same leading
        # edges. The paired no-edit save clears exactly bit 16 on both.
        return ((logic == 0x10008000) | (logic == 0x10000000)) & (flags == 0x810)

    def before_units(self, path):
        """Read the full board only for a pair on a potentially covered stair."""
        units = Counter(self.source.units)
        towers = [t for t in self.source.buildings if t[1] == access.WOODEN_TOWER
                  and units[access.ARCHER, t[2], t[3], t[4] + 2] == 2]
        if not towers:
            return []
        data = read_target(path, *self.layers, TARGET_BUILDINGS, TARGET_UNITS)
        return self.plans(data, towers, placing=True)

    def plans(self, saved, towers, *, placing=False):
        original, placed = self.board(), self.board(saved)
        records = bytes(BUILDING_STRIDE) + saved[TARGET_BUILDINGS]
        # 3012 indexes the table without the synthetic leading row.
        ids = {(o, x - OFFSET, y - OFFSET): n - 1 for n, k, o, x, y, _ in building_rows(records, BUILDING_STRIDE)
               if k == access.WOODEN_TOWER}
        return access.disjoint([p for t in towers
                                if (p := access.plan(original, placed, t, ids.get(t[2:5]), placing=placing))])

    def changes(self, plans, data):
        layers = {k: np.frombuffer(data[k + 2000], LAYERS[k]).copy() for k in (LOGIC, HEIGHT, CLIFF, OWNER)}
        ground = np.frombuffer(data[GROUND_HEIGHT + 2000], "u1")
        for p in plans:
            for step, (cell, height) in enumerate(zip(p.steps, p.heights)):
                i = self.grid.target[cell]
                layers[LOGIC][i] = access.STAIR if step else access.LANDING
                layers[HEIGHT][i] = height
                layers[CLIFF][i] = height - int(ground[i])
                layers[OWNER][i] = p.owner - 1
        return layers

    def verify(self, plans, before, after):
        same = set(before) - {3003, 3005, 3006, 3007, 3021, 3030, 3043, TARGET_BUILDINGS, TREES}
        self.require(all(before[k] == after[k] for k in same), "Unit, group, scenario or fixed geometry changed.")
        self.verify_round_trip({k: before[k] for k in (TARGET_BUILDINGS, TARGET_UNITS, TREES, SIGNPOSTS)}, after)
        # The editor updates one tower byte when rebuilding adjacent steps.
        a, b = (np.frombuffer(d[TARGET_BUILDINGS], "u1") for d in (before, after))
        allowed = [p.building * BUILDING_STRIDE + 0xFE for p in plans]
        self.require(np.isin(np.flatnonzero(a != b), allowed).all(), "Unrelated building record changed.")

        final = self.board(after)
        steps = {i for p in plans for i in p.steps}
        sites = self.grid.target[list(steps)]
        ring = self.grid.target[list({j for i in steps for _, j in final.neighbors(i)} - steps)]
        expected = self.changes(plans, before)
        for k in (HEIGHT, OWNER):
            self.require(after[k + 2000] == expected[k].tobytes(), "Step height or ownership changed.")
        # The editor recomputes cliff heights and may clear LAND on a
        # neighboring tile. Check the secondary layer separately.
        a, b = (np.frombuffer(d[3006], "u1") for d in (before, after))
        self.require(np.isin(np.flatnonzero(a != b), sites).all(), "Unrelated cliff changed.")
        a, b = expected[LOGIC], np.frombuffer(after[3003], "<u4")
        changed = np.flatnonzero(a != b)
        self.require(np.isin(changed, ring).all() and ((a[changed] ^ b[changed]) == LAND).all()
                     and not (b[changed] & LAND).any(), "Unexpected terrain outside stair run.")
        self.verify_flags(plans, before, after, final)
        a, b = (np.frombuffer(d[3030], "u1") for d in (before, after))
        self.require(np.array_equal(a == 0, b == 0)
                     and np.isin(np.flatnonzero(a != b), np.union1d(sites, ring)).all(),
                     "Unrelated path or walkable cell changed.")
        prior = self.board(before)
        for i in np.flatnonzero(prior.path != final.path):
            if i not in steps:
                changed = int(prior.path[i]) ^ int(final.path[i])
                allowed = sum(1 << side for side, j in final.neighbors(i) if j in steps)
                self.require(not changed & ~allowed, "Unrelated ground link changed.")
        access.verify_routes(self.grid, plans, final, np.frombuffer(before[3021], "<u2"),
                             np.frombuffer(after[3021], "<u2"))
        return len(steps)

    def verify_flags(self, plans, before, after, final):
        """Bound the native secondary flags to the patterns in the paired saves."""
        a, b = (np.frombuffer(d[3007], "<u2") for d in (before, after))
        allowed = {}
        for p in plans:
            for i in p.steps:
                allowed[self.grid.target[i]] = {0x800, 0x801, 0x810}
            # The bent run clears 16 west of the first new stair and
            # up to two more cells diagonally back from that point.
            x, y = self.grid.xy[p.steps[len(p.retained)]]
            for n in range(3):
                i = self.grid.cell(x - 1 - n, y - n)
                if i >= 0 and self.grid.active[i] and final.plain(i):
                    allowed[self.grid.target[i]] = {0}
            for i in p.exits & final.links(p.steps[-1]):
                if final.plain(i):
                    allowed[self.grid.target[i]] = {0, 1}
        for i in np.flatnonzero(a != b):
            self.require(b[i] in allowed.get(i, ()) and (b[i] >= 0x800 or a[i] == 16),
                         "Unexpected secondary flags near stairs.")

    def run(self, editor, converted, progress, moves=()):
        towers = [b for b in self.source.buildings if b[1] == access.WOODEN_TOWER]
        if not towers or not any(k == access.ARCHER for k, *_ in self.source.units):
            return None
        initial = read_target(converted, *self.layers, TARGET_BUILDINGS, TARGET_UNITS)
        plans = self.plans(initial, towers)
        expected = {m["tower"] for m in moves if "tower" in m}
        missing = sorted(expected - {p.anchor for p in plans if p.placements})
        if not plans:
            if missing:
                return dict(candidates=0, restored=0, anchors=[], unverified_decks=missing,
                            held="Could not confirm both displaced archers and the stair route.")
            return None
        progress("checking wooden tower stairs")
        sections = {k + 2000: data.tobytes() for k, data in self.changes(plans, initial).items()}
        report = {"candidates": len(plans), "restored": 0, "anchors": [p.anchor for p in plans]}
        if missing:
            report["unverified_decks"] = missing
        del initial
        return self.apply(editor, converted, plans, sections, report, "steps")


class BuildingPass(FortificationPass):
    """Keep building slots, health and coordinates consistent across native saves."""

    def verify_control(self, original, baseline):
        super().verify_control(original, baseline)
        gates.verify_state(self.buildings(original), original[TARGET_BUILDINGS], baseline[TARGET_BUILDINGS])

    @staticmethod
    def buildings(data):
        table = bytes(BUILDING_STRIDE) + data[TARGET_BUILDINGS]
        return {n - 1: (k, o, x - OFFSET, y - OFFSET, look)
                for n, k, o, x, y, look in building_rows(table, BUILDING_STRIDE, looks=True)}


class RecordPass(BuildingPass):
    """Compare complete unit and building records after initial editor normalization."""

    # Mission21 also clears the same edge flag on towers without the
    # land bit. Only the no-edit comparison permits this normalization.
    @staticmethod
    def tower_edge_flags(logic, flags):
        return (FortificationPass.tower_edge_flags(logic, flags)
                | ((logic == 0x10000000) & (flags >= 0x810) & (flags <= 0x813)))

    def verify_reopened(self, original, loaded):
        super().verify_round_trip(original, loaded)
        self.require(all(original[k] == loaded[k] for k in (TARGET_BUILDINGS, TARGET_UNITS)),
                     "Building or unit record changed on reload.")


@dataclass(frozen=True)
class LordRecord:
    slot: int
    identity: int
    site: tuple
    health: tuple

    @classmethod
    def read(cls, table, grid, *, source):
        # Both tables include the four-byte prefix in these offsets. A
        # keep can generate an additional lord, so never match by slot alone.
        stride = UNIT_STRIDE if source else TARGET_UNIT_STRIDE
        if len(table) % stride:
            return None
        slots = [i for i in range(1, len(table) // stride)
                 if struct.unpack_from("<H", table, i * stride + 142)[0] == LORD]
        if len(slots) != 1:
            return None
        at = slots[0] * stride
        live, player, identity, x, y = struct.unpack_from("<H8xBxI40x2H", table, at + 140)
        if (live != 2 or player != 1 or not identity or struct.unpack_from("<H", table, at + 856)[0]):
            return None
        offset = 0 if source else OFFSET
        cell = grid.cell(x - offset, y - offset)
        if cell < 0 or not grid.active[cell]:
            return None
        expected = cell if source else grid.target[cell]
        if struct.unpack_from("<I", table, at + 212)[0] != expected:
            return None
        return cls(slots[0], identity, (x - offset, y - offset), struct.unpack_from("<ii", table, at + 968))


class LordHealthPass(RecordPass):
    """Match the original lord's durability without moving or recreating him."""

    extra_checks = (storage.PLAYERS, 1064)
    original = (50000, 50000)
    native = (150000, 150000)
    # On load Crusader replaces an equal current/max pair with 150000.
    # Changing the cap by one preserves the original starting hit points.
    placed = (50000, 50001)

    @classmethod
    def matches_source(cls, source):
        if source.lord is not None:
            return source.lord.health == cls.original
        return source.generated_lord and not any(kind == LORD for kind, *_ in source.units)

    def replacement(self, lord, data):
        table = data[TARGET_UNITS]
        self.require(LordRecord.read(table, self.grid, source=False) == lord and lord.health == self.native,
                     "Expected the original, undamaged Crusader lord.")
        updated = bytearray(table)
        struct.pack_into("<ii", updated, lord.slot * TARGET_UNIT_STRIDE + 968, *self.placed)
        return {TARGET_UNITS: bytes(updated)}

    def verify(self, changes, baseline, candidate):
        lord, = changes
        self.verify_reopened({**baseline, **self.replacement(lord, baseline)}, candidate)
        site = self.source.lord.site if self.source.lord is not None else None
        return [dict(slot=lord.slot, identity=lord.identity, source=site, actual=lord.site,
                     original_health=self.original, native_health=self.native, placed_health=self.placed)]

    def run(self, editor, converted, progress):
        report = dict(candidates=1, restored=0, players=[])
        data = read_target(converted, TARGET_UNITS, TARGET_BUILDINGS)
        lord = LordRecord.read(data[TARGET_UNITS], self.grid, source=False)
        forts = [(k, o, x, y) for _, k, o, x, y, _ in self.source.buildings if k in KEEPS]
        saved = [row[:4] for row in self.buildings(data).values() if row[0] in KEEPS]
        if self.source.crew_receipt is not None or len(forts) != 1 or forts[0][1] != 1:
            report["held"] = "Lord health requires a single player-one keep and no bound crew."
            return report
        kind, owner, x, y = forts[0]
        dx, dy = SHIFTED.get(kind, (0, 0))
        if (saved != [(SAME_KEEP.get(kind, kind), owner, x + dx, y + dy)] or lord is None
                or lord.health != self.native or not self.matches_source(self.source)):
            report["held"] = "Unmatched keep, lord or starting health."
            return report
        progress("checking the player-one lord's starting health")
        return self.apply(editor, converted, [lord], self.replacement(lord, data),
                          report, "players", keep_staged=True)


class KeepDeployment:
    """Let the keep's own lord reach his authored post before deploying the army.

    Only the original mission7 has the stationary keep, herd and formation
    controls for this sequence. Never move an actor record or its path by hand.
    """

    def __init__(self, source):
        self.grid = source.grid
        self.site = source.lord.site
        index = self.grid.cell(*self.site)
        self.cell = int(self.grid.target[index])
        self.height = int(source.layers[HEIGHT][index])
        self.report = dict(source=self.site, stationed=False)

    def stationed(self, data, expected):
        units = data[TARGET_UNITS]
        lord = LordRecord.read(units, self.grid, source=False)
        if (not lord or lord.health[0] <= 0
                or (lord.slot, lord.identity, lord.site) != (expected.slot, expected.identity, self.site)):
            return False
        # A moving lord can already occupy the right tile while still facing
        # a different destination. Check the centre, elevation and idle state.
        at = lord.slot * TARGET_UNIT_STRIDE
        x, y = (v + OFFSET for v in self.site)
        cells = np.frombuffer(data[3010], "<u2")
        keep, = struct.unpack_from("<H", data[3012], 2 * self.cell)
        return (keep != 0 and cells[self.cell] == lord.slot and np.count_nonzero(cells == lord.slot) == 1
                and not any(a[4] == self.cell and i != lord.slot for i, a in crews.crusader_actors(units).items())
                and data[3005][self.cell] == self.height
                and BuildingPass.buildings(data).get(keep, ())[:4] == (41, 1, self.site[0] - 3, self.site[1] - 2)
                and struct.unpack_from("<3H", units, at + 182) == (8 * x + 4, 8 * y + 4, self.height)
                and struct.unpack_from("<2H", units, at + 200) == (x, y)
                and struct.unpack_from("<I", units, at + 216)[0] == self.cell
                and struct.unpack_from("<2HI4x2H", units, at + 224) == (x, y, self.cell, x, y)
                and struct.unpack_from("<3H", units, at + 704) == (8, 7, 8))

    def wait(self, editor, ground):
        original = read_target(ground, TARGET_UNITS)[TARGET_UNITS]
        self.lord = LordRecord.read(original, self.grid, source=False)
        # Do not run even a single extra tick with an army on the field.
        if not self.lord or any(a[:2] not in ((LORD, 1), (44, 0))
                                for a in crews.crusader_actors(original).values()):
            self.report["held"] = "Expected only the native lord and deer before deployment."
            return None
        # Give both herds time to disperse. The lord moved about one tile
        # per 24 ticks in the native controls. Sample sooner near the keep
        # and spare the disk repeated saves when he is on a long patrol.
        positions = diamond(TARGET_SIZE)
        elapsed, delay = 0, 80
        for attempt in range(12):
            for _ in range(delay):
                editor.ticks.settle()
            elapsed += delay
            sample = editor.save(ground.with_name(f"patrol-{attempt}.map"))
            cells = np.frombuffer(read_target(sample, 3010)[3010], "<u2")
            occupied = np.flatnonzero(cells == self.lord.slot)
            if len(occupied) != 1:
                self.report["held"] = "Lord occupancy is not unique during the patrol."
                return None
            if occupied[0] == self.cell:
                if self.verify(sample):
                    self.report.update(wait_ticks=elapsed, slot=self.lord.slot, identity=self.lord.identity)
                    editor.ticks.camera["paused"] = 1
                    return sample
                delay = 16
            else:
                xy = positions[occupied[0]]
                distance = max(abs(int(p) - OFFSET - q) for p, q in zip(xy, self.site))
                delay = min(480, 20 * distance)
            sample.unlink()
        self.report.update(wait_ticks=elapsed, held="No stationary lord verified within the editor patrol budget.")
        return None

    def verify(self, path):
        data = read_target(path, TARGET_UNITS, TARGET_BUILDINGS, 3010, 3012, 3005)
        return self.stationed(data, self.lord)


class ForwardPairPass(RecordPass):
    """Restore mission7's two assigned engineers without advancing the settlement.

    An unedited activation tick is the control for the player counters.
    Separate paused reloads verify the proposed records against the original
    map, including the existing gates, opening balances and corrected lord.
    """
    extra_checks = (storage.PLAYERS, crews.GROUP_MIRROR, crews.NEXT_ID, 1046)

    @classmethod
    def player_counts(cls, original, control, placed):
        # Only the two player-two totals and the engineer count change.
        # Do not carry over other players' accounting from the activation tick.
        cls.require(len(original) == len(control) == len(placed) == 9 * storage.PLAYER,
                    "Unexpected player table size.")
        expected, updated = bytearray(control), bytearray(original)
        for offset, old in ((132, 108), (1340, 108), (11096, 2)):
            at = 2 * storage.PLAYER + offset
            for table in (expected, updated):
                cls.require(struct.unpack_from("<I", table, at)[0] == old, "Unexpected player-two roster.")
                struct.pack_into("<I", table, at, old + 2)
        cls.require(expected == placed, "Placement changed another player counter or balance.")
        return bytes(updated)

    def allocate(self, editor, converted, folder):
        tags = (*crews.SECTIONS, *self.extra_checks)
        original = read_target(converted, *tags)
        editor.ticks.camera["paused"] = 1
        editor.load(converted)
        editor.finish_deployment()
        control = read_target(editor.save(folder / "control.map"), storage.PLAYERS, 1046)
        editor.ticks.camera["paused"] = 1
        editor.load(converted)
        for x, y in crews.STAGING:
            place_unit(editor, crews.ENGINEER, crews.FORWARD_PAIR.player, x, y)
        editor.finish_deployment()
        active = editor.save(folder / "active.map")
        placed = read_target(active, *tags)
        self.require(placed[1046] == control[1046] and
                     struct.unpack("<I", control[1046])[0] == struct.unpack("<I", original[1046])[0] + 1,
                     "Engineer allocation needs one matched activation tick.")
        # Reload to let the editor settle the new group records. The outdoor
        # actors themselves would gain a ground link on reload. Use their
        # pre-reload records since these two start inside the engine.
        editor.ticks.camera["paused"] = 1
        editor.load(active, refused=self.Mismatch)
        placed.update(read_target(editor.save(folder / "groups.map"), TARGET_GROUPS, crews.GROUP_MIRROR))
        patch = crews.attach_forward_pair(original, placed, self.grid)
        patch[storage.PLAYERS] = self.player_counts(original[storage.PLAYERS], control[storage.PLAYERS],
                                                   placed[storage.PLAYERS])
        return patch

    def verify(self, origins, baseline, candidate):
        self.verify_reopened({**baseline, **self.patch}, candidate)
        return list(origins)

    def run(self, editor, converted, progress):
        progress("checking the shared engineer placement")
        report = dict(restored=0, origins=[])
        paused = editor.ticks.camera["paused"]
        try:
            with tempfile.TemporaryDirectory(dir=converted.parent) as folder:
                self.patch = self.allocate(editor, converted, Path(folder))
            self.apply(editor, converted, crews.FORWARD_PAIR.origins, self.patch, report, "origins",
                       keep_staged=True)
        except (self.Mismatch, crews.CrewMismatch) as error:
            report["held"] = str(error)
        finally:
            editor.ticks.camera["paused"] = paused
        if report["restored"]:
            self.source.crews = (crews.FORWARD_PAIR,)
        return report


class FormationPass(RecordPass):
    """Separate merged groups only after the original crew and economy are verified."""
    extra_checks = ForwardPairPass.extra_checks

    def allocate(self, editor, converted, folder):
        tags = (*crews.SECTIONS, crews.GROUP_MIRROR, crews.NEXT_ID)
        before = read_target(converted, *tags, 3003, 3012, 3030)
        plans = formations.partition(before, UNIT_TOOLS, self.source.formations, self.source.deployment)
        self.require(plans, "No merged groups found.")
        sites = formations.placement_sites(plans, before, self.grid)
        editor.ticks.camera["paused"] = 1
        editor.load(converted)
        for plan, cells in sites:
            for x, y in cells:
                place_unit(editor, plan.kind, plan.player, x, y)
        editor.finish_deployment()
        active = editor.save(folder / "active.map")
        editor.load(active, refused=self.Mismatch)
        staged = read_target(editor.save(folder / "settled.map"), *tags)
        return sites, formations.replacements(plans, before, staged, sites)

    def verify(self, sites, baseline, candidate):
        self.verify_reopened({**baseline, **self.patch}, candidate)
        old, new = [compare_orders(self.source, d[TARGET_GROUPS], d[TARGET_UNITS])
                    for d in (baseline, candidate)]
        self.require(not new["changed"] and not new["ambiguous"] and not new["invalid_groups"]["converted"]
                     and new["matched"] == old["matched"] + old["changed"]
                     and all(old[k] == new[k] for k in ("missing", "extra", "unavailable", "converted")),
                     "Formation repair lost a membership or failed to restore the original commands.")
        return [plan.original for plan, _ in sites]

    def run(self, editor, converted, progress):
        progress("checking original troop formations")
        report = dict(restored=0, separated=[])
        paused = editor.ticks.camera["paused"]
        try:
            with tempfile.TemporaryDirectory(dir=converted.parent) as folder:
                sites, self.patch = self.allocate(editor, converted, Path(folder))
            self.apply(editor, converted, sites, self.patch, report, "separated", keep_staged=True)
        except (self.Mismatch, crews.CrewMismatch) as error:
            report["held"] = str(error)
        finally:
            editor.ticks.camera["paused"] = paused
        return report


class ArrivalRampPass(RecordPass):
    """Repair a verified siege approach using a paused copy of the completed map."""

    extra_checks = (storage.PLAYERS, 1064)  # Player state and live condition results.

    def routes(self, path):
        data = read_target(path, SIGNPOSTS, TARGET_BUILDINGS, 3003, 3021, 3030)
        buildings = self.buildings(data)
        expected = sorted((owner, x, y) for _, kind, owner, x, y, _ in self.source.buildings if kind == SIGNPOST)
        actual = sorted((owner, x, y) for kind, owner, x, y, _ in buildings.values() if kind == SIGNPOST)
        if expected != actual:
            return dict(usable=0, posts=[], reason="Signpost placement differs from the source.")
        return arrivals.inspect_routes(data, self.grid, buildings)

    def verify(self, changes, baseline, candidate):
        front = self.source.siege_front
        points = arrivals.target_points(front, self.grid, candidate[SIGNPOSTS], self.buildings(candidate), OFFSET)
        routes = arrivals.inspect_routes(candidate, self.grid, self.buildings(candidate))
        self.require(routes["usable"] == len(front.arrivals), routes["reason"] or "Disconnected approach.")
        # The order can change, but only the landing list and its count may change.
        arrivals.verify_table(front, baseline[SIGNPOSTS], candidate[SIGNPOSTS], points, ordered=False)
        marker = scenario.MAP_MARKERS
        arrivals.verify_siege_marker(front, baseline[marker], candidate[marker], self.grid, OFFSET)
        arrivals.verify_siege_grade(front, changes, self.board(baseline), self.board(candidate), baseline, candidate)
        changed = (3003, 3005, 3045, 3006, 3007, 3021, 3030, SIGNPOSTS, marker)
        self.verify_reopened({**baseline, **{k: candidate[k] for k in changed}}, candidate)
        return {**routes, "source_order": points == front.arrivals, "marker_sites": len(front.marker)}

    def verify_reopened(self, original, loaded):
        super().verify_reopened(original, loaded)
        self.require(original[SIGNPOSTS] == loaded[SIGNPOSTS], "Signpost table changed on reload.")

    def run(self, editor, converted, progress):
        before = self.routes(converted)
        if before["usable"]:
            return None
        report = dict(before=before, restored=0)
        front = self.source.siege_front
        if before["reason"] or not front:
            return {**report, "held": before["reason"] or "No verified siege entrance for this layout."}
        progress("checking a lower approach to the signpost")
        data = read_target(converted, *self.layers, TARGET_UNITS, TARGET_BUILDINGS, SIGNPOSTS)
        try:
            changes = arrivals.siege_grade(front, self.board(), self.board(data))
        except self.Mismatch as error:
            return {**report, "held": str(error)}
        report["proposed"] = len(changes)
        staged = arrivals.stage(front, self.grid, changes, data)
        return self.apply(editor, converted, changes, staged, report, "trial",
                          retain_original=converted.with_name("without-ramp.map"))


class ArrivalPass(RecordPass):
    """Restore a blocked invasion front only if Crusader regenerates the formation."""

    # A terrain trial retains the editor's output after any storage repairs.
    extra_checks = (storage.PLAYERS,)

    def points(self, data):
        return arrivals.target_points(self.source.invasion_front, self.grid, data[SIGNPOSTS],
                                      self.buildings(data), OFFSET)

    def verify(self, changes, baseline, candidate):
        front = self.source.invasion_front
        before, after = self.points(baseline), self.points(candidate)
        arrivals.verify_table(front, baseline[SIGNPOSTS], candidate[SIGNPOSTS], after)
        arrivals.verify_terrain(front, changes, self.board(), self.board(candidate), baseline, candidate)
        # Compare every remaining layer, object, order and scenario field.
        checked = (3003, 3005, 3045, 3006, 3007, 3021, 3030, SIGNPOSTS)
        self.verify_reopened({**baseline, **{k: candidate[k] for k in checked}}, candidate)
        return dict(first_before=before[0], first_after=after[0], count_before=len(before),
                    count_after=len(after), matched=len(front.points))

    def verify_reopened(self, original, loaded):
        super().verify_reopened(original, loaded)
        self.require(original[SIGNPOSTS] == loaded[SIGNPOSTS], "Signpost table changed on reload.")

    def run(self, editor, converted, progress):
        front = self.source.invasion_front
        data = read_target(converted, *self.layers, TARGET_UNITS, TARGET_BUILDINGS, SIGNPOSTS)
        changes = arrivals.slope(front, self.board(), self.board(data))
        if not changes:
            return None
        report = dict(post=front.post, width=len(front.points), restored=0)
        try:
            before = self.points(data)
        except self.Mismatch as error:
            return {**report, "held": str(error)}
        if before[:len(front.points)] == front.points:
            return None
        progress("checking invasion approach and existing routes")
        return self.apply(editor, converted, changes, arrivals.stage(front, self.grid, changes, data),
                          report, "formation")


class AleDeliveryPass(RecordPass):
    """Opt-in campaign preparation. Only the measured original can request this script."""

    extra_checks = (storage.PLAYERS, 1064)  # Never inherit any live condition results.

    @staticmethod
    def check_source(path):
        need(original_mission8(path), "Ale delivery preparation requires the verified original military mission8.")

    def additions(self, data):
        front = self.source.invasion_front
        self.require(front and len(front.points) == 20 and front.points[0] == (254, 156),
                     "Missing original mission8 approach.")
        points = arrivals.target_points(front, self.grid, data[SIGNPOSTS], self.buildings(data), OFFSET)
        self.require(points[:len(front.points)] == front.points and not any(data[1064])
                     and all(data[k] == v for k, v in self.source.scenario.items()),
                     "Mission8 terrain, conditions or events differ.")
        x, y = points[0]
        cell = int(self.grid.target[self.grid.cell(x, y)])
        self.require(data[3030][cell], "Reinforcement entry is blocked.")
        return scenario.prepare_ale_delivery(data[scenario.EVENT_COUNT], data[scenario.EVENT_RECORDS],
                                             data[scenario.MAP_MARKERS], (x + OFFSET, y + OFFSET, cell))

    def verify(self, groups, baseline, candidate):
        expected = {**baseline, **self.additions(baseline)}
        # Crusader expands marker one into a cell, forty nearby landing
        # coordinates and a count. No other marker or payload may change.
        tag = scenario.MAP_MARKERS
        before, after = expected[tag], candidate[tag]
        self.require(len(after) == len(before) >= 11364 and not any(before[160:11364])
                     and after[160:172] == before[:12] and after[8160:8168] == before[:8]
                     and struct.unpack_from("<I", after, 11360) == (1,), "Unexpected marker expansion.")
        locations = set(struct.iter_unpack("<2I", after[8160:8480]))
        x, y, anchor, _ = scenario.MARKER_ROW.unpack_from(before)
        regions = np.frombuffer(expected[3021], "<u2")
        self.require(len(locations) == 40 and regions[anchor], "Incomplete reinforcement marker.")
        for a, b in locations:
            i = self.grid.cell(a - OFFSET, b - OFFSET)
            self.require(i >= 0 and self.grid.active[i] and max(abs(a - x), abs(b - y)) <= 13
                         and expected[3030][self.grid.target[i]] and regions[self.grid.target[i]] == regions[anchor],
                         "Unexpected reinforcement landing tile.")
        table = bytearray(before)
        for start, stop in ((160, 172), (8160, 8480), (11360, 11364)):
            table[start:stop] = after[start:stop]
        expected[tag] = bytes(table)
        self.verify_reopened(expected, candidate)
        return list(groups)

    def verify_reopened(self, original, loaded):
        super().verify_reopened(original, loaded)
        self.require(original[SIGNPOSTS] == loaded[SIGNPOSTS], "Arrival data changed during script preparation.")

    def run(self, editor, converted, progress):
        progress("verifying the two dormant reinforcement groups in the editor")
        data = read_target(converted, TARGET_BUILDINGS, SIGNPOSTS, 3030, 1064,
                           scenario.MAP_MARKERS, *self.source.scenario)
        sections = self.additions(data)
        report = self.apply(editor, converted, (2, 10), sections, {"restored": 0}, "presets")
        need(report["restored"] == 2, report.get("held", "Could not verify the reinforcement events."))
        return {"marker": list(scenario.MARKER_ROW.unpack_from(sections[scenario.MAP_MARKERS])),
                "presets": report["presets"], "source_sha256": MISSION8_SOURCE,
                "requires_campaign_runtime": True}


class StoragePass(RecordPass):
    """Restore stock and spendable balances in one checked native round trip."""

    def verify(self, changes, baseline, candidate):
        # A no-edit save can normalize building records. Check the quarter
        # and the quarry's own pile link again before trusting the same slots.
        accounts = [change.account for change in changes]
        control, skipped = storage.plan(accounts, self.buildings(baseline), baseline)
        self.require(control == changes and not skipped, "Storage link, quarter or balance changed on reload.")
        expected = {**baseline, **storage.replacements(changes, baseline)}
        self.verify_reopened(expected, candidate)
        return [change.report() for change in changes]

    def run(self, editor, converted, progress):
        tags = [TARGET_BUILDINGS, storage.PLAYERS]
        if any(account.gold_grant or not account.stores for account in self.source.accounts):
            tags.append(storage.STARTING_GOODS)
        data = read_target(converted, *tags)
        changes, skipped = storage.plan(self.source.accounts, self.buildings(data), data)
        report = dict(candidates=len(changes), restored=0, players=[], skipped=skipped)
        if not changes:
            return report
        progress("checking stored goods and player balances")
        return self.apply(editor, converted, changes, storage.replacements(changes, data),
                          report, "players", keep_staged=True)


class GateClosurePass(RecordPass):
    """Require both native gate-state fields and the corresponding path changes."""

    def verify(self, changes, baseline, candidate):
        self.verify_reopened(gates.verify_closures(changes, self.grid, baseline, candidate), candidate)
        return [dict(source=(g.x, g.y), owner=g.owner, facing=g.face, closed=True) for g in changes.values()]

    def run(self, editor, converted, progress):
        data = read_target(converted, *self.layers, TARGET_UNITS, TARGET_BUILDINGS)
        changes, skipped, table = gates.plan_closures(self.source.stone_gates, self.board(), self.board(data),
                                                     self.buildings(data), data[TARGET_BUILDINGS])
        report = dict(candidates=len(changes), restored=0, placed=[], skipped=skipped)
        if not changes:
            return report
        progress("checking closed gate passages")
        return self.apply(editor, converted, changes, {TARGET_BUILDINGS: table}, report, "placed")


class StoneGatePass(RecordPass):
    """Apply health separately so rejected substitutes cannot suppress valid repairs."""

    def verify(self, changes, baseline, candidate):
        expected = gates.with_health(baseline[TARGET_BUILDINGS], changes)
        self.verify_reopened({**baseline, TARGET_BUILDINGS: expected}, candidate)
        return [dict(source=(g.x, g.y), owner=g.owner, kind=g.kind,
                     original_health=(g.current, g.maximum), placed_health=g.health) for g in changes.values()]

    def run(self, editor, converted, progress):
        original = read_target(converted, TARGET_BUILDINGS)
        table = original[TARGET_BUILDINGS]
        changes, skipped = gates.stone_health(self.source.stone_gates, self.buildings(original), table)
        report = dict(candidates=len(changes), restored=0, placed=[], skipped=skipped)
        # An intact legacy gate needs no write when the newly placed native
        # building already matches SH1 gameplay. Keep the difference visible.
        held = {item["source"] for item in skipped}
        normalized = [dict(source=(g.x, g.y), owner=g.owner, original_health=(g.current, g.maximum),
                           placed_health=g.health) for g in self.source.stone_gates
                      if (g.x, g.y) not in held and g.health != (g.current, g.maximum)]
        if normalized:
            report["normalized"] = normalized
        if not changes:
            return report
        progress("checking stone gate health")
        return self.apply(editor, converted, changes, {TARGET_BUILDINGS: gates.with_health(table, changes)},
                          report, "placed", keep_staged=True)


class StoneTowerPass(RecordPass):
    """A native reset of tower damage must not undo accepted gate or storage changes."""

    def verify(self, changes, baseline, candidate):
        expected = gates.with_tower_damage(baseline[TARGET_BUILDINGS], changes)
        self.verify_reopened({**baseline, TARGET_BUILDINGS: expected}, candidate)
        return [dict(source=(t.x, t.y), owner=1, kind=t.kind, current=t.current,
                     maximum=gates.STONE_TOWERS[t.kind][2]) for t in changes.values()]

    def run(self, editor, converted, progress):
        data = read_target(converted, *self.layers, TARGET_UNITS, TARGET_BUILDINGS)
        changes, skipped = gates.tower_health(self.source.damaged_towers, self.board(), self.board(data),
                                             self.buildings(data), data[TARGET_BUILDINGS])
        report = dict(candidates=len(changes), restored=0, placed=[], skipped=skipped)
        if not changes:
            return report
        progress("checking damaged stone towers")
        table = gates.with_tower_damage(data[TARGET_BUILDINGS], changes)
        return self.apply(editor, converted, changes, {TARGET_BUILDINGS: table},
                          report, "placed", keep_staged=True)


class GatePass(BuildingPass):
    """Test adjacent native gates against the completed, unmodified map."""

    def prepare(self, plans, original, placed):
        """The tick that activates a building also advances the existing units.

        Retain the editor's new slots, geometry and allocation state, restoring
        the original actor, group and existing building records before reload.
        Refuse if that tick created, destroyed or displaced an actor.
        """
        actors = crews.crusader_actors
        self.require(actors(original[TARGET_UNITS]) == actors(placed[TARGET_UNITS]),
                     "An actor changed during gate placement.")
        new = gates.additions(plans, self.buildings(original), self.buildings(placed))
        updated = gates.gate_table(original[TARGET_BUILDINGS], placed[TARGET_BUILDINGS], new)
        result = {k: original[k] for k in crews.SECTIONS}
        result[TARGET_BUILDINGS] = updated
        # A single no-build activation tick also decrements this byte in
        # Mission75. Restore the pre-tick bytes only for this measured
        # transition. Any other marker/metadata change rejects the trial.
        old, active = original[scenario.MAP_MARKERS], placed[scenario.MAP_MARKERS]
        if old != active:
            self.require(old[11456:11457] == b"\x03" and active == old[:11456] + b"\x02" + old[11457:],
                         "Unexpected marker metadata change during placement.")
            result[scenario.MAP_MARKERS] = old
        sites = self.grid.target[[i for p in plans for i in p.cells]]
        for k, dtype in ((3003, "<u4"), (3006, "u1"), (3007, "<u2")):
            layer = np.frombuffer(original[k], dtype).copy()
            layer[sites] = np.frombuffer(placed[k], dtype)[sites]
            result[k] = layer.tobytes()
        return result, new

    def verify(self, plans, new, expected, baseline, final):
        buildings = self.buildings(final)
        actual = gates.additions(plans, self.buildings(baseline), buildings)
        self.require(actual == new, "Gate allocation changed during reload.")
        table = final[TARGET_BUILDINGS]
        gates.verify_state(buildings, expected, table)
        original, saved = self.board(baseline), self.board(final)
        gates.verify_buildings(new, baseline[TARGET_BUILDINGS], table, original, saved, OFFSET)
        ids = [struct.unpack_from("<I", table, n * BUILDING_STRIDE + gates.IDENTITY)[0] for n in buildings]
        ids.extend(actor[2] for actor in crews.crusader_actors(final[TARGET_UNITS]).values())
        self.require(0 not in ids and len(set(ids)) == len(ids), "Missing or duplicate global ID.")
        variable = {3003, 3005, 3006, 3007, 3012, 3021, 3030, 3043}
        fixed = {k: v for k, v in baseline.items() if k not in variable}
        fixed[TARGET_BUILDINGS] = table
        self.require(baseline[TARGET_UNITS] == final[TARGET_UNITS], "Unit record changed.")
        self.verify_round_trip(fixed, final)
        for n, p in new.items():
            gates.verify_gate(saved, table, n, p)
        gates.verify_terrain(plans, self.grid, baseline, final, original, saved)

    def run(self, editor, converted, progress):
        tags = (*self.layers, 3021, 3007, TARGET_BUILDINGS, TARGET_UNITS, TARGET_GROUPS,
                TREES, ROCKS, SIGNPOSTS, *self.source.scenario, scenario.MAP_MARKERS)
        original = read_target(converted, *tags)
        plans, skipped = gates.plan(self.source.wooden_gates, self.board(), self.board(original),
                                    self.source.buildings, self.buildings(original))
        report = dict(candidates=len(plans), skipped=skipped, placed=[])
        if not plans:
            return report
        progress("checking adjacent gatehouses")
        paused = editor.ticks.camera["paused"]
        try:
            with tempfile.TemporaryDirectory(dir=converted.parent) as folder:
                folder = Path(folder)
                editor.ticks.camera["paused"] = 1
                editor.load(converted)
                baseline = read_target(editor.save(folder / "control.map"), *tags)
                self.verify_control(original, baseline)
                editor.load(converted)
                for p in plans:
                    editor.build(TURN_TOOLS[gates.SMALL][p.gate.face], p.gate.owner, *p.anchor)
                editor.finish_deployment()
                placed = editor.save(folder / "placed.map")
                updates, new = self.prepare(plans, original, read_target(placed, *tags))
                expected = updates[TARGET_BUILDINGS]
                del original
                staged = folder / "staged.map"
                rewrite.rewrite_map(placed, staged, updates, compressor=encode_dcl_runs)
                del updates
                editor.load(staged, refused=self.Mismatch)
                trial = editor.save(folder / "trial.map")
                candidate = read_target(trial, *tags)
                self.verify(plans, new, expected, baseline, candidate)
                editor.load(trial, refused=self.Mismatch)
                reopened = read_target(editor.save(folder / "reopened.map"), *tags)
                self.verify_round_trip(candidate, reopened)
                self.verify(plans, new, expected, baseline, reopened)
                trial.replace(converted)
                report["placed"] = [p.report() for p in plans]
        except self.Mismatch as error:
            report["held"] = str(error)
            report["skipped"].extend(dict(source=(p.gate.x, p.gate.y), reason=str(error)) for p in plans)
        finally:
            editor.ticks.camera["paused"] = paused
        return report


class WildlifePass:
    """Optional native replay for single-player maps populated only by animals.

    The first save stays intact. Require default animal orders and check an editor
    reload against that baseline before replacing it. Never replay a garrison,
    a relocated herd or a marker-based trigger during this pass.
    """

    def __init__(self, source, editor, ground, converted, work):
        self.source = source
        self.editor = editor
        self.ground = ground
        self.converted = converted
        self.work = work
        self.layers = tuple(k + 2000 for k in LAYERS if k != UNIT_AT)
        self.free_build = neutral_free_build(source)
        if self.free_build:
            self.layers += (3021, 3007, ROCKS, TREES, SIGNPOSTS)
        self.reference = self.ground_data(read_target(converted, *self.layers, TARGET_BUILDINGS))

    def ground_data(self, data):
        # The target table starts with building 1, but building_rows skips
        # the reserved first slot in the source format.
        data[TARGET_BUILDINGS] = list(building_rows(bytes(BUILDING_STRIDE) + data[TARGET_BUILDINGS],
                                                    BUILDING_STRIDE, True))
        if self.free_build:
            posts = data[SIGNPOSTS]
            count, = struct.unpack_from("<i", posts, ARRIVAL_COUNT)
            wildlife.check(0 <= count <= ARRIVAL_SLOTS, "Invalid herd map signposts.")
            data[SIGNPOSTS] = posts[ARRIVALS:ARRIVALS + 16 * count]
            # Only compare identity and location during an unpaused replay.
            # Plant record bytes outside these fields can change over time.
            plants = np.frombuffer(data[TREES], "u1").reshape(-1, TREE_STRIDE)
            data[TREES] = plants[:, [TREE_KIND, TREE_KIND + 1, 98, 99, 100, 101, 104, 105, 106, 107]].tobytes()
        return data

    def snapshot(self, path):
        data = read_target(path, TARGET_UNITS, TARGET_GROUPS, UNIT_AT + 2000)
        herds = wildlife.read(data[TARGET_UNITS], data[TARGET_GROUPS])
        cells = data[UNIT_AT + 2000]
        wildlife.check(len(cells) == 641600, "Unexpected animal index size.")
        occupied = defaultdict(set)
        for herd in herds:
            for animal in herd.members:
                wildlife.check(self.tile(animal.point) == animal.cell, "Incorrect animal cell.")
                occupied[animal.cell].add(animal.number)
        index = np.frombuffer(cells, "<u2")
        wildlife.check(np.count_nonzero(index) == len(occupied)
                       and all(index[i] in actors for i, actors in occupied.items()),
                       "Inconsistent wildlife occupancy.")
        return herds, cells

    def tile(self, point):
        i = self.source.grid.cell(*point)
        wildlife.check(i >= 0 and self.source.grid.active[i], "Herd outside the active map.")
        return int(self.source.grid.target[i])

    def clear(self, index, *, erase):
        def value(tag):
            return np.frombuffer(self.reference[tag + 2000], LAYERS[tag])[index]
        # Native placement accepted the 0x2000 ground flag. Restrict the
        # general delete tool to bare land. The cliff layer stores a slope,
        # including small nonzero values on walkable ground.
        return (value(LOGIC) in ((0, LAND) if erase else (0, LAND, 0x2000, LAND | 0x2000))
                and not value(MARKER) and not value(BUILDING_AT) and value(PATH) and value(CLIFF) <= STEEPEST)

    def place(self, clicks, attempt):
        self.editor.ticks.camera["paused"] = 0
        self.editor.load(self.ground, refused=wildlife.Unsupported)
        for kind, site in clicks:
            wildlife.check(self.clear(self.tile(site), erase=False), "Obstructed herd site.")
            tool = HERD_TOOLS[kind][0]
            self.editor.select(tool, 1)
            self.editor.click(tool, 1, *site, (1, 2, 3))
        # The last rabbit group may still occupy a single tile after 15
        # ticks. At 45 ticks followers dispersed in the native controls.
        # Require the leaders to stay at their original sites in either case.
        for _ in range(45 if self.free_build else 15):
            self.editor.ticks.settle()
        path = self.editor.save(self.work / f"placed-{attempt}.map")
        herds, cells = self.snapshot(path)
        wildlife.check(tuple((h.kind, h.site) for h in herds) == clicks, "Unmatched native herd placement.")
        return path, herds, cells

    def trim(self, path, plan, herds, cells):
        def permitted(point, animals):
            index = self.tile(point)
            return (self.clear(index, erase=True) and all(a.cell == index for a in animals)
                    and struct.unpack_from("<H", cells, index * 2)[0] in {a.number for a in animals})

        if not plan.trim(herds, permitted):
            return path, herds, cells

        def settle(tiles, name):
            # The erase happens on the next unpaused tick, when other
            # animals can also move. Compare with the same tick, no erases.
            self.editor.ticks.camera["paused"] = 1
            self.editor.load(path, refused=wildlife.Unsupported)
            self.editor.select(349, 1)
            for site in tiles:
                self.editor.click(349, 1, *site, (1, 2, 2, 3))
            self.editor.finish_deployment()
            return self.editor.save(self.work / f"{path.stem}-{name}")

        control, previous = self.snapshot(settle((), "control.map"))
        self.check_movement(herds, control)
        # Do not aim at a tile that gains or loses even one occupant
        # between issuing the command and the tick applying it.
        settled = defaultdict(set)
        for herd in control:
            for animal in herd.members:
                settled[animal.point].add(animal)
        selected = plan.trim(herds, lambda point, stack: permitted(point, stack) and settled[point] == set(stack))
        if not selected:
            return path, herds, cells
        trial = settle(selected, "trimmed.map")
        result, current = self.snapshot(trial)
        wildlife.verify_trim(control, result, selected, previous, current)
        return trial, result, current

    @staticmethod
    def check_movement(before, after):
        """Non-leaders can move. Group identity, centres and membership cannot."""
        def roster(herds):
            return [(h.kind, h.number, h.identity, h.leader, h.site,
                     [(a.number, a.identity) for a in h.members]) for h in herds]
        wildlife.check(roster(before) == roster(after), "Herd leader or membership changed during movement.")

    def run(self):
        with SectionReader(self.source.path, max_output_bytes=1 << 24) as reader:
            original = wildlife.read(reader.read(UNITS).data, reader.read(GROUPS).data, source=True)
        baseline, _ = self.snapshot(self.converted)
        if self.free_build:
            for herd in original:
                for animal in herd.members:
                    i = self.source.grid.cell(*animal.point)
                    wildlife.check(i >= 0 and self.source.grid.active[i] and animal.cell == i,
                                   "Source animal cell does not match its coordinates.")
        def allowed(point):
            return self.clear(self.tile(point), erase=False)
        plan = wildlife.Plan(original, baseline, free_build_site=allowed if self.free_build else None)
        report = self.replay(plan, baseline)
        accepted, expected = report["accepted"], report["expected"]
        # A whole stack can be too large to erase. Only try once more when
        # the accepted map already has enough members in every area. This
        # also handles an overpopulated original with no successful replay.
        if accepted != expected and all(a >= e for a, e in zip(accepted, expected)):
            try:
                self.disperse(plan, report)
            except wildlife.Unsupported as error:
                report.setdefault("rejected", []).append({"reason": str(error)})
        if self.free_build:
            # A site total can be exact even with two native controllers.
            # Report the actual split, including the unchanged baseline.
            saved, _ = self.snapshot(self.converted)
            report["native_groups"] = [{"kind": h.kind, "at": h.site, "members": len(h.members),
                                        "source_leader": original[plan.sites[h.kind, h.site]].leader} for h in saved]
        return report

    def disperse(self, plan, report):
        before, _ = self.snapshot(self.converted)
        self.editor.ticks.camera["paused"] = 0
        self.editor.load(self.converted)  # ready() includes the first tick
        for _ in range(14):
            self.editor.ticks.settle()
        path = self.editor.save(self.work / "dispersed.map")
        herds, cells = self.snapshot(path)
        self.check_movement(before, herds)
        candidate, final, cells = self.trim(path, plan, herds, cells)
        if candidate == path:
            return
        counts = plan.counts(final)
        report["trials"].append(counts)
        if counts != report["accepted"] and all(
                e <= n <= a for e, n, a in zip(report["expected"], counts, report["accepted"])):
            self.accept((candidate, final, cells, counts), report)

    def replay(self, plan, baseline):
        expected = tuple(len(h.members) for h in plan.original)
        sites = [{"kind": h.kind, "leader": h.leader, "at": h.site} for h in plan.original]
        report = {"sites": sites, "expected": expected, "before": plan.baseline, "accepted": plan.baseline}
        if plan.baseline == expected:
            return report
        # Sizes depend on when the first predator is placed. Include both
        # middle positions for an odd number of grazing clicks. At most four
        # orders, with one recalibration per order on the same ground.
        initial = plan.clicks(baseline)
        grazers = sum(kind == 44 for kind, _ in initial)
        starts = (grazers,) if grazers == len(initial) else dict.fromkeys(
            (grazers, 0, grazers // 2, (grazers + 1) // 2))
        trials = report["trials"] = []
        candidates = []

        def record(path, herds, cells):
            counts = plan.counts(herds)
            trials.append(counts)
            if plan.improves(counts):
                error = sum(abs(a - b) for a, b in zip(counts, expected))
                candidates.append((error, (path, herds, cells, counts)))
            return counts == expected

        # Keep the untrimmed and uncalibrated candidates too. Removing an
        # excess at one site can worsen the total if another site is short.
        for first in starts:
            sequence = initial
            try:
                for attempt in range(2):
                    order = sequence[:first] + sequence[grazers:] + sequence[first:grazers]
                    path, placed, cells = self.place(order, f"{first}-{attempt}")
                    if record(path, placed, cells):
                        break
                    new = plan.clicks(placed)
                    if new == sequence or attempt:
                        trimmed = self.trim(path, plan, placed, cells)
                        if trimmed[0] != path:
                            record(*trimmed)
                        break
                    sequence = new
            except wildlife.Unsupported as error:
                report.setdefault("rejected", []).append({"order": first, "reason": str(error)})

            # An exact count can still fail reload. Only stop early after
            # validation. Defer other reloads until all orders are measured.
            if candidates and candidates[-1][0] == 0:
                if self.accept(candidates.pop()[1], report):
                    return report
        for _, candidate in sorted(candidates, key=lambda item: item[0]):
            if self.accept(candidate, report):
                break
        return report

    def accept(self, candidate, report):
        path, final, cells, counts = candidate
        try:
            verified = self.verify(path, final, cells)
        except wildlife.Unsupported as error:
            report.setdefault("rejected", []).append({"counts": counts, "reason": str(error)})
            return False
        verified.replace(self.converted)
        report["accepted"] = counts
        return True

    def verify(self, path, final, cells):
        self.editor.ticks.camera["paused"] = 1
        self.editor.load(path, refused=wildlife.Unsupported)
        verified = self.editor.save(self.work / f"{path.stem}-verified.map")
        wildlife.check(self.snapshot(verified) == (final, cells), "Herd changed on editor reload.")
        saved = read_target(verified, *self.layers, TARGET_BUILDINGS, *self.source.scenario, scenario.MAP_MARKERS)
        saved = self.ground_data(saved)
        wildlife.check(all(saved[t] == data for t, data in self.reference.items()), "Native herd replay changed the map.")
        wildlife.check(all(saved[t] == data for t, data in self.source.scenario.items())
                       and not any(saved[scenario.MAP_MARKERS][:scenario.MARKER_BYTES]),
                       "Native herd replay changed the scenario.")
        return verified


def verify_crew_map(source, towers, saved):
    """Keep the original file until the crew save also passes map-level checks."""
    for crew, identity in towers.items():
        if not identity or crews.tower_identity(crew, saved, source.grid) != identity:
            raise crews.CrewMismatch("The crew's platform or tower changed during save.")
    if any(saved[tag] != expected for tag, expected in source.scenario.items()):
        raise crews.CrewMismatch("Crew save changed the scenario.")
    if saved[scenario.MAP_MARKERS][:scenario.MARKER_BYTES] != (source.markers or bytes(scenario.MARKER_BYTES)):
        raise crews.CrewMismatch("Crew save changed the map markers.")


def restore_mixed_towers(editor, source, converted, work_dir, plans):
    """Place an independently controlled actor without transferring its tower.

    Crusader accepts this combination on load but refuses the direct click.
    Give the editor a temporary copy for allocation. Preserve the native
    allocator state and return the tower before checking the result. Only
    replace the conversion if every original actor and site still matches.
    """
    layers = tuple(tag + 2000 for tag in LAYERS if tag != UNIT_AT)
    tags = (*crews.SECTIONS, TARGET_BUILDINGS, *layers)
    before = read_target(converted, *tags)
    temporary = crews.tower_owners(plans, before, source.grid, restoring=False)
    staged = work_dir / "tower-placement.map"
    rewrite.rewrite_map(converted, staged, {TARGET_BUILDINGS: temporary}, compressor=encode_dcl_runs)
    editor.ticks.camera["paused"] = 1
    editor.load(staged)
    for plan in plans:
        place_unit(editor, plan.kind, plan.player, *plan.engine)
    editor.finish_deployment()
    placed = editor.save(work_dir / "tower-placed.map")
    current = read_target(placed, TARGET_BUILDINGS, crews.PLATFORMS)
    original = crews.tower_owners(plans, current, source.grid, restoring=True)
    restored = work_dir / "tower-restored.map"
    rewrite.rewrite_map(placed, restored, {TARGET_BUILDINGS: original}, compressor=encode_dcl_runs)
    editor.load(restored)
    final = editor.save(work_dir / "tower-verified.map")
    saved = read_target(final, *tags, *source.scenario, scenario.MAP_MARKERS)
    crews.verify_mixed_towers(plans, before, saved, source.grid)
    verify_crew_map(source, {}, saved)
    if any(saved[tag] != before[tag] for tag in layers):
        raise crews.CrewMismatch("Mixed tower placement changed terrain or ownership.")
    if list(building_rows(before[TARGET_BUILDINGS], BUILDING_STRIDE, True)) != list(
            building_rows(saved[TARGET_BUILDINGS], BUILDING_STRIDE, True)):
        raise crews.CrewMismatch("Mixed tower placement changed another building.")
    final.replace(converted)


def restore_crews(editor, source, converted, work_dir):
    """Ask the editor for new actor IDs. Link them only after checking their actual saved positions."""
    tags = crews.SECTIONS
    towers = {}
    if source.tower_candidates:
        before = read_target(converted, *tags, crews.PLATFORMS, crews.BUILDINGS, crews.PATHS)
        source.crews = crews.tower_seats(source.tower_candidates, before, source.grid, 2 if source.assault else None)
        if not source.crews:
            return converted
        towers = {plan: crews.tower_identity(plan, before, source.grid) for plan in source.crews}
    else:
        before = read_target(converted, *tags)
    editor.ticks.camera["paused"] = 1
    editor.load(converted)
    for crew in source.crews:
        for x, y in crew.origins:
            place_unit(editor, crews.ENGINEER, crew.player, x, y)
    editor.finish_deployment()
    placed = editor.save(work_dir / "crew-placed.map")
    updates, receipt = crews.attach(source.crews, before, read_target(placed, *tags), source.grid)
    bound = work_dir / "crew-linked.map"
    rewrite.rewrite_map(placed, bound, updates, compressor=encode_dcl_runs)
    del before, updates
    editor.load(bound)
    final = editor.save(work_dir / "crew-verified.map")
    checks = (crews.PLATFORMS, crews.BUILDINGS) if towers else ()
    saved = read_target(final, *tags, *checks, *source.scenario, scenario.MAP_MARKERS)
    crews.verify(receipt, saved)
    verify_crew_map(source, towers, saved)
    # A later paused terrain trial must keep the same two-way binding.
    source.crew_receipt = receipt
    return final.replace(converted)


def convert(game_root, source, work_dir, progress=lambda step: None, *, siege_side=None, prepare_ale_delivery=False):
    """Write work_dir/converted.map and return the report."""
    if prepare_ale_delivery:
        AleDeliveryPass.check_source(source)
    source, work_dir = Source(source, siege_side=siege_side), Path(work_dir)
    placements, held, substituted = plan_buildings(source)
    editor = Editor(game_root, work_dir, source.size)
    editor.create(source.header["kind"], source.header["multiplayer"])

    def place(rows):
        for kind, tool, player, x, y in rows:
            progress(f"building type {kind} at {x},{y}")
            editor.build(tool, player, x, y)
    # Steep ground makes the editor refuse buildings, so they go on flat ground first.
    place(row for row in placements if row[0] in KEEPS)
    for owner, x, y in moved_courtyards(source, placements):
        editor.select(DELETE_TOOL, owner)
        editor.click(DELETE_TOOL, owner, x, y, (1, 2, 3))
    # Keeps and yards turn the ground around them to dirt, so the farms' grass is painted after the keeps.
    blank, painted = editor.save(work_dir / "keeps.map"), work_dir / "painted.map"
    rewrite.rewrite_map(blank, painted, painted_ground(source, read_target(blank, LOGIC + 2000, VISUAL + 2000)))
    editor.load(painted)
    place(row for row in placements if row[0] in ON_OWN_GROUND)
    place(row for row in placements if row[0] not in KEEPS and row[0] not in ON_OWN_GROUND)
    # The editor now and then ignores a click for no visible reason, so ask again for what is missing.
    flat = editor.save(work_dir / "flat.map")
    for attempt in range(1, 1 + RETRIES):
        missing = not_standing(placements, read_target(flat, TARGET_BUILDINGS)[TARGET_BUILDINGS])
        if not missing:
            break
        place(missing)
        flat = editor.save(work_dir / f"flat-{attempt}.map")
    flat_sections = read_target(flat, LOGIC + 2000, VISUAL + 2000, HEIGHT + 2000, GROUND_HEIGHT + 2000, CLIFF + 2000,
                                MARKER + 2000, OWNER + 2000, BUILDING_AT + 2000, ROCKS, TARGET_BUILDINGS)
    # Two rounds, because rewritten sections are stored large and the engine refuses files over about 10 MB.
    raised = work_dir / "raised.map"
    rewrite.rewrite_map(flat, raised, {TARGET_BUILDINGS: raised_buildings(source, flat_sections)})
    progress("loading the map with raised buildings")
    editor.load(raised)
    selected = cliff_trees(source)
    if selected:
        check = read_target(flat, TARGET_UNITS, UNIT_AT + 2000)
        if (has_actor_records(check[TARGET_UNITS], TARGET_UNIT_STRIDE, TARGET_UNIT_KIND)
                or any(check[UNIT_AT + 2000]) or any(flat_sections[MARKER + 2000])):
            selected = {}
    if selected:
        place_plants(source.grid, editor, progress, selected)
    raised = editor.save(work_dir / "raised-native.map")
    early, placed = None, {}
    if selected:
        early = read_target(raised, LOGIC + 2000, MARKER + 2000, TREES)
        ids = np.frombuffer(early[MARKER + 2000], "<u2")[source.grid.target]
        placed = plant_cells(source.grid.active, ids, early[TREES], FIRST_ROCK[3])
        need(placed.items() <= selected.items(), "Unexpected tree in early placement.")

    def deploy(name, folder, misses, deployment=None):
        result = furnish(source, editor, misses, progress, folder / f"{name}-ground.map", placed, deployment)
        if result is None:
            return None
        moves, herd_moves, blocked = result
        if source.assault:
            progress("placing the player's assault force")
            # Each editor click consumes a simulation tick. Once both armies
            # are present, unpaused ticks can kill defenders before the map opens.
            editor.ticks.camera["paused"] = 1
            ground = editor.save(folder / "deployment.map")
            source.assault.plan(source.grid, read_target(ground, 3003, 3004, 3010, 3012, 3030))
            for kind, x, y in source.assault.deployed:
                place_unit(editor, kind, 1, x, y)
            editor.finish_deployment()
        standing, ready = editor.save(folder / f"{name}-standing.map"), folder / f"{name}-ordered.map"
        if deployment and not deployment.verify(standing):
            deployment.report["held"] = "The lord left his post during troop activation."
            return None
        people = read_target(standing, TARGET_GROUPS, TARGET_UNITS)
        if source.assault:
            for attempt in range(RETRIES):
                omissions = source.assault.omissions(people[TARGET_UNITS])
                if not omissions:
                    break
                for kind, x, y in omissions:
                    place_unit(editor, kind, 1, x, y)
                editor.finish_deployment()
                standing = editor.save(folder / f"deployment-retry-{attempt}.map")
                people = read_target(standing, TARGET_GROUPS, TARGET_UNITS)
        # Both sections are large and mostly empty. Write them with runs to stay under the native file limit.
        updates = {TARGET_GROUPS: ordered_groups(source.orders, people[TARGET_GROUPS], people[TARGET_UNITS])}
        if any(source.markers):
            section = read_target(standing, scenario.MAP_MARKERS)[scenario.MAP_MARKERS]
            updates[scenario.MAP_MARKERS] = scenario.with_markers(section, source.markers)
        rewrite.rewrite_map(standing, ready, updates, compressor=encode_dcl_runs)
        progress("loading the map with orders")
        editor.load(ready)
        ordered = editor.save(folder / f"{name}.map")
        if deployment and not deployment.verify(ordered):
            deployment.report["held"] = "The lord left his post during the orders reload."
            return None
        return ordered, misses, moves, herd_moves, blocked

    def finish(name):
        misses, staged = held.copy(), work_dir / f"{name}-staged.map"
        rewrite.rewrite_map(raised, staged, {**source.scenario, **land_layers(source, flat_sections, misses, early)})
        progress("loading the staged map")
        editor.load(staged)
        deployment = None
        if source.formations and source.lord and original_content(source.path, 627818, MISSION7_SOURCE):
            deployment = KeepDeployment(source)
            progress("waiting for the lord to return to the keep before troop placement")
            with tempfile.TemporaryDirectory(dir=work_dir) as folder:
                trial = deploy(name, Path(folder), misses.copy(), deployment)
                if trial is not None:
                    ordered, *details = trial
                    return ordered.replace(work_dir / ordered.name), *details, deployment
            # Keep the original terrain diagnostics but discard the entire
            # failed deployment, including its time, orders and placements.
            editor.ticks.camera["paused"] = 0
            editor.load(staged)
        return *deploy(name, work_dir, misses), deployment

    converted, misses, moves, herd_moves, blocked, deployment = finish("assault" if source.assault else "converted")
    approach = ArrivalRampPass(source) if not source.assault and signposts(source) else None
    # A known invasion formation needs the stronger source-specific test below.
    ramp_report = approach.run(editor, converted, progress) if approach and not source.invasion_front else None
    lowered = ramp_report["restored"] if ramp_report else 0
    herd_report = None
    invasion_herds = (source.header["kind"] == "invasion" and not source.header["multiplayer"]
                      and not any(source.markers) and all(kind in (44, 45) and owner == 0
                                                        for kind, owner, *_ in source.units))
    free_build = neutral_free_build(source)
    rabbit_herds = free_build and any(kind == 46 for kind, *_ in source.units)
    if source.units and not herd_moves and not blocked and (invasion_herds or rabbit_herds):
        progress("checking native herd groups")
        ground = work_dir / "converted-ground-herds.map"
        try:
            with tempfile.TemporaryDirectory(dir=work_dir) as temporary:
                herd_report = WildlifePass(source, editor, ground, converted, Path(temporary)).run()
        except wildlife.Unsupported as error:
            herd_report = {"held": str(error)}
    restored_towers = ()
    if source.header["kind"] == "invasion" and not source.header["multiplayer"]:
        plans = crews.mixed_towers(source.buildings, source.units)
        if plans:
            progress("restoring independently controlled tower units")
            try:
                restore_mixed_towers(editor, source, converted, work_dir, plans)
                restored_towers = plans
            except crews.CrewMismatch as error:
                misses[f"mixed tower placements held: {error}"] += len(plans)
    if source.crews or source.tower_candidates:
        progress("restoring assigned engineers")
        try:
            converted = restore_crews(editor, source, converted, work_dir)
        except crews.CrewMismatch as error:
            if not source.tower_candidates:
                raise
            # The optional tower pass has not replaced the verified baseline.
            # A merge with an existing group must never alter its orders.
            source.crews = ()
            misses[f"tower crews held: {error}"] += len(source.tower_candidates)
    if any(source.markers):
        saved = read_target(converted, scenario.MAP_MARKERS)[scenario.MAP_MARKERS]
        need(saved[:scenario.MARKER_BYTES] == source.markers, "Crusader changed the map markers during save.")
    river_report = RiverPass(source).run(editor, converted, progress) if free_build else None
    access_report = gate_report = stone_report = closure_report = stock_report = tower_report = None
    arrival_report = lord_report = pair_report = formation_report = None
    if source.header["kind"] == "invasion" and not source.header["multiplayer"]:
        access_report = TowerPass(source).run(editor, converted, progress, moves)
        if source.wooden_gates:
            gate_report = GatePass(source).run(editor, converted, progress)
            accepted = len(gate_report["placed"])
            if accepted:
                substituted["wooden gate as adjacent small stone gate"] += accepted
                misses["building type 47"] -= accepted
                if not misses["building type 47"]:
                    del misses["building type 47"]
        if any(g.state for g in source.stone_gates):
            closure_report = GateClosurePass(source).run(editor, converted, progress)
        if any(g.current != g.maximum or g.maximum != gates.STONE_MAX[g.kind] for g in source.stone_gates):
            stone_report = StoneGatePass(source).run(editor, converted, progress)
        if source.accounts:
            stock_report = StoragePass(source).run(editor, converted, progress)
        if source.damaged_towers:
            tower_report = StoneTowerPass(source).run(editor, converted, progress)
        if source.invasion_front:
            arrival_report = ArrivalPass(source).run(editor, converted, progress)
        if source.lord is not None or source.generated_lord:
            lord_report = LordHealthPass(source).run(editor, converted, progress)
            if source.generated_lord:
                lord_report["generated_after_settlement"] = True
        elif any(kind == LORD and owner == 1 for kind, owner, *_ in source.units):
            lord_report = dict(candidates=0, restored=0, players=[],
                               held="No unique active player-one lord in the source unit table.")
        if (source.indoor_engineers == 2 and not source.crews and source.crew_receipt is None
                and original_content(source.path, 627818, MISSION7_SOURCE)):
            pair_report = ForwardPairPass(source).run(editor, converted, progress)
            if pair_report["restored"] and source.formations:
                formation_report = FormationPass(source).run(editor, converted, progress)
    report = compare(source, converted, misses, substituted, lord_health=lord_report)
    if deployment:
        if "held" not in deployment.report:
            need(deployment.verify(converted), "A later editor pass displaced the stationed lord.")
            deployment.report["stationed"] = True
        report["lord_deployment"] = deployment.report
    if lord_report:
        report["lord_health"] = lord_report
    if arrival_report:
        report["invasion_approach"] = arrival_report
        lowered += arrival_report["restored"]
    if tower_report:
        report["stone_towers"] = tower_report
    if stock_report:
        report["stored_goods"] = stock_report
    if source.opening_gold is not None:
        matched = [entry["owner"] for entry in (stock_report or {}).get("players", [])]
        report["opening_gold"] = dict(amount=source.opening_gold, applied_to=matched)
        if 1 not in matched:
            report["opening_gold"]["held"] = "Player one's opening gold could not be verified."
    if closure_report:
        report["gate_closures"] = closure_report
    if stone_report:
        report["stone_gates"] = stone_report
    if gate_report:
        report["wooden_gates"] = gate_report
    if access_report:
        report["tower_access"] = access_report
    if river_report:
        report["river_under_plants"] = river_report
    report["battlement_moves"] = moves
    if restored_towers:
        report["mixed_towers"] = [plan._asdict() for plan in restored_towers]
    report["herd_moves"] = herd_moves
    report["blocked_herds"] = blocked
    if herd_report:
        report["herd_groups"] = herd_report
    restored = sum(len(crew.origins) for crew in source.crews)
    report["assigned_engineers"] = {"source": source.indoor_engineers, "restored": restored}
    if restored < source.indoor_engineers:
        report["assigned_engineers"]["unrestored"] = source.indoor_engineers - restored
    if pair_report:
        report["forward_pair"] = pair_report
    if formation_report:
        report["formations"] = formation_report
    if source.tower_candidates:
        actual = {crew.engine: crew.origins for crew in source.crews}
        report["tower_crews"] = [{"engine": crew.engine, "kind": crew.kind, "source_player": crew.player,
                                  "original": crew.origins,
                                  "placed": actual.get(crew.engine)} for crew in source.tower_candidates]
    if selected:
        need(not any(saved for _, saved in report["units"].values()) and not report["cells"]["units"]["extra"],
             "Actors appeared during early tree placement.")
    if source.assault:
        need(not report["scenario_sections_changed_by_save"], "Native save changed the assault rules.")
        report["assault"] = source.assault.verify(read_target(converted, TARGET_BUILDINGS, TARGET_UNITS))
        need(not any(row["zero_health"] or row["injured"] for row in report["military"] if row["player"] == 1),
             "Player troops took damage before the assault began.")
        converted.rename(work_dir / "converted.map")
    report["cells_lowered_for_arrivals"] = lowered
    if ramp_report:
        report["arrival_ramp"] = ramp_report
    if approach:
        routes = approach.routes(converted)
        if ramp_report and ramp_report["restored"]:
            trial = ramp_report["trial"]
            need(all(trial.get(key) == value for key, value in routes.items()),
                 "A later editor pass changed a verified siege approach.")
        if not routes["usable"] and not routes["reason"]:
            routes["held"] = "No connected landing site found."
        report["arrival_routes"] = routes
    if prepare_ale_delivery:
        need(arrival_report and arrival_report.get("formation", {}).get("matched") == 20,
             "The editor did not verify the full mission8 approach.")
        AleDeliveryPass.check_source(source.path)
        report["ale_delivery"] = AleDeliveryPass(source).run(editor, converted, progress)
    return report


def place_plants(grid, editor, progress, by_cell):
    plants = defaultdict(list)
    for cell, kind in by_cell.items():
        plants[kind].append(cell)
    for kind, cells in sorted(plants.items()):
        if kind not in TREE_TOOLS:
            # Orchards create type 15 automatically. Only the final save can tell us what is missing.
            continue
        progress(f"plant type {kind}")
        editor.select(TREE_TOOLS[kind], 1)
        for x, y in grid.xy[cells].tolist():
            editor.click(TREE_TOOLS[kind], 1, x, y, (1,))


def furnish(source, editor, held, progress, ground_file, placed=(), deployment=None):
    """Add what needs the finished ground: ditches, plants, animals and people."""
    grid, layers = source.grid, source.layers
    logic, markers = layers[LOGIC], layers[MARKER]
    building = layers[BUILDING_AT] > 0
    for label, tool, mask in (("moat", MOAT_TOOL, (logic & MOAT) != 0), ("pitch ditch", DITCH_TOOL, ((logic & PITCH_DITCH) != 0) & ~building)):
        cells = [tuple(cell) for cell in grid.xy[np.flatnonzero(mask & grid.active)].tolist()]
        if cells:
            progress(label)
            editor.select(tool, 1)
            for x, y in plan_moat(cells) if tool == MOAT_TOOL else cells:
                editor.click(tool, 1, x, y, (1, 2, 3))

    remaining = plant_cells(grid.active, markers, source.trees, FIRST_ROCK[1])
    for cell in placed:
        remaining.pop(cell)
    if deployment:
        # Hundreds of plant clicks would advance the lord past the keep.
        # Buildings require live ticks and both herds must activate normally.
        editor.ticks.camera["paused"] = 1
    place_plants(grid, editor, progress, remaining)
    if deployment:
        editor.ticks.camera["paused"] = 0
    herds, herd_moves, blocked = plan_herds(source.units), [], []
    extra = omitted_pack(source.units, herds)
    if herds:
        # Cliff edges can become rock during loading, after terrain transport.
        # Use the native result before any herd can occupy another one's site.
        before = editor.save(ground_file.with_name(ground_file.stem + "-herds.map"))
        tags = (LOGIC, HEIGHT, PATH, BUILDING_AT, UNIT_AT, MARKER, CLIFF)
        ground = read_target(before, *(tag + 2000 for tag in tags))
        herds, herd_moves, blocked = adjust_herds(source, ground, herds)
    for kind, x, y in herds:
        progress(f"herd of type {kind} at {x},{y}")
        editor.select(HERD_TOOLS[kind][0], 1)
        editor.click(HERD_TOOLS[kind][0], 1, x, y, (1, 2, 3))
    # Crusader turns the edge of a steep step into rock, where nobody can be placed.
    edge = editor.save(ground_file)
    if extra and not source.assault and not source.header["multiplayer"]:
        edge = try_extra_pack(source, editor, edge, extra, progress)
    if not source.units:
        return [], herd_moves, blocked
    if deployment:
        edge = deployment.wait(editor, edge)
        if edge is None:
            return None
    stairs = (TowerPass(source).before_units(edge)
              if source.header["kind"] == "invasion" and not source.header["multiplayer"] else ())
    positions = Battlements(source, read_target(edge, 3003, 3005, 3010, 3012, 3030, 3043), stairs)
    rock = (positions.logic & (ROCKY | WALL)) == ROCKY
    # A second terrain attempt starts a new deployment. Keep the actual
    # requested cells so even displaced troops have an auditable counterpart.
    if source.formations:
        source.deployment.clear()
    for kind, owner, x, y in source.units:
        if kind not in UNIT_TOOLS:
            if kind != LORD and kind not in HERD_TOOLS:  # each keep brings its own lord
                held[f"unit type {kind}"] += 1
            continue
        progress(f"unit type {kind} at {x},{y}")
        x, y = positions.position(kind, owner, x, y)
        there = standing_place(grid, rock, layers[HEIGHT], x, y)
        if there != (x, y):
            held["units moved off a cliff edge"] += 1
            x, y = there
        place_unit(editor, kind, max(owner, 1), x, y)
        if source.formations:
            source.deployment.append((kind, max(owner, 1), (x, y)))
    if deployment:
        # In mission7 the first tick creates the actors. The next two
        # populate the engine's state mirrors used for crew assignment.
        # Keep the subsequent orders reload paused.
        for _ in range(3):
            editor.finish_deployment()
    return positions.moves, herd_moves, blocked


def place_unit(editor, kind, player, x, y):
    # The engine needs a tick between placements to finish updating the unit table.
    editor.set_player(player)
    editor.start_action(UNIT_TOOLS[kind])
    editor.click(UNIT_TOOLS[kind], player, x, y, (3,), brush=0)


def military_report(source, table, *, lord_health=None):
    """Read back the actual controller and strength of each side, including the separate assault force."""
    expected = Counter((owner, kind) for kind, owner, _, _ in source.units if kind in UNIT_TOOLS or kind == LORD)
    if source.generated_lord:
        expected[1, LORD] += 1
    if source.assault:
        expected.update({(1, kind): n for kind, n in source.assault.roster.items()})
    for crew in source.crews:
        expected[crew.player, crews.ENGINEER] += len(crew.origins)
    # Raw reads count all injuries. With a verified cap adjustment, a
    # different actor or any subsequent damage invalidates the conversion.
    adjusted = None
    if lord_health and lord_health["restored"] == 1:
        record, = lord_health["players"]
        lord = LordRecord.read(table, source.grid, source=False)
        need(lord is not None and (lord.slot, lord.identity, lord.site, lord.health) ==
             (record["slot"], record["identity"], tuple(record["actual"]), LordHealthPass.placed)
             and LordHealthPass.matches_source(source)
             and (record["source"] is None) == source.generated_lord,
             "Verified lord changed in the final map.")
        adjusted = lord.slot * TARGET_UNIT_STRIDE
    saved, injured, dead = Counter(), Counter(), Counter()
    for start in range(TARGET_UNIT_STRIDE, len(table), TARGET_UNIT_STRIDE):
        kind, = struct.unpack_from("<H", table, start + TARGET_UNIT_KIND)
        if kind not in UNIT_TOOLS and kind != LORD:
            continue
        key = table[start + scenario.TARGET_UNIT_PLAYER], kind
        saved[key] += 1
        current, maximum = struct.unpack_from("<ii", table, start + 968)
        if maximum > 0:
            if current <= 0:
                dead[key] += 1
            elif current < maximum and start != adjusted:
                injured[key] += 1
    return [{"player": player, "kind": kind, "expected": expected[player, kind], "saved": saved[player, kind],
             "injured": injured[player, kind], "zero_health": dead[player, kind]}
            for player, kind in sorted(expected.keys() | saved.keys())]


def compare(source, converted, held, substituted, *, lord_health=None):
    """Read the native save back and count what matches the source."""
    grid, layers, active = source.grid, source.layers, source.grid.active
    saved = {identity: np.frombuffer(data, LAYERS[identity - 2000])[grid.target] for identity, data in
             read_target(converted, *(identity + 2000 for identity in LAYERS)).items()}

    def match(before, after):
        before, after = before & active, after & active
        return {"source": int(before.sum()), "matched": int((before & after).sum()), "extra": int((after & ~before).sum())}

    def rock(markers, first):
        return markers > first
    terrain = {name: match((layers[LOGIC] & bit) != 0, (saved[LOGIC + 2000] & bit) != 0) for name, bit in TERRAIN.items()}
    terrain["trees and plants"] = match((layers[MARKER] > 0) & ~rock(layers[MARKER], FIRST_ROCK[1]),
                                        (saved[MARKER + 2000] > 0) & ~rock(saved[MARKER + 2000], FIRST_ROCK[3]))
    terrain["large rocks"] = match(rock(layers[MARKER], FIRST_ROCK[1]), rock(saved[MARKER + 2000], FIRST_ROCK[3]))
    terrain["units"] = match(layers[UNIT_AT] > 0, saved[UNIT_AT + 2000] > 0)
    inner = active & ((layers[LOGIC] & (BORDER | MOAT)) == 0)
    same = {name: {"source": int(inner.sum()), "matched": int(((before == saved[identity + 2000]) & inner).sum())}
            for name, identity, before in (("height", HEIGHT, layers[HEIGHT]), ("ground height", GROUND_HEIGHT, layers[GROUND_HEIGHT]),
                                           ("surface", VISUAL, crusader_ground(source)))}
    walls = active & ((layers[LOGIC] & saved[LOGIC + 2000] & WALL) != 0)
    terrain["wall owners"] = {"source": int(walls.sum()), "matched": int((walls & (layers[OWNER] == saved[OWNER + 2000])).sum())}
    walkable = layers[PATH] != 0
    sections = read_target(converted, TARGET_BUILDINGS, TARGET_UNITS, TARGET_GROUPS, TREES, *source.scenario)
    plants = compare_plants(source, saved, sections[TREES])
    held = held.copy()
    for kind, counts in plants.items():
        if kind not in TREE_TOOLS and counts["source"] > counts["matched"]:
            held[f"plant type {kind}"] = counts["source"] - counts["matched"]
    table = sections[TARGET_UNITS]
    orders = Counter(str(orders_at(sections[TARGET_GROUPS], start, TARGET_GROUP_ORDERS))
                      for start, members in group_rows(sections[TARGET_GROUPS], TARGET_GROUP_STRIDE, TARGET_GROUP_MEMBER_BYTES)
                      for number in members
                      if struct.unpack_from("<H", table, number * TARGET_UNIT_STRIDE + TARGET_UNIT_KIND)[0] in UNIT_TOOLS)
    made = Counter(kind for start in range(TARGET_UNIT_STRIDE, len(table), TARGET_UNIT_STRIDE)
                   if (kind := struct.unpack_from("<H", table, start + TARGET_UNIT_KIND)[0]))
    units = Counter(kind for kind, _, _, _ in source.units)
    buildings, fidelity = compare_buildings(source.buildings, sections[TARGET_BUILDINGS])
    if getattr(source, "tower_ruins", None):
        # Leave the exact type and ownership comparisons intact. Only credit
        # a substitution after reading back its native geometry and appearance.
        substituted = substituted.copy()
        ruins = {(x, y): slot for slot, (k, owner, x, y, _) in BuildingPass.buildings(sections).items()
                 if k == 39 and owner == 0}
        for index, kind, _, x, y, _ in source.buildings:
            if index not in source.tower_ruins:
                continue
            slot = ruins.get((x, y))
            if slot is None:
                held[f"building type {kind}"] += 1
                continue
            need(source.tower_ruins[index].matches(slot, sections[TARGET_BUILDINGS], saved),
                 f"Crusader changed the tower ruin at {x},{y}.")
            substituted["destroyed tower as neutral castle ruin"] += 1
    header = scenario.read_header(converted)
    return {
        "map": source.path.name, "size": source.size, "kind": source.header["kind"], "converted_kind": header["kind"],
        "multiplayer": source.header["multiplayer"], "scenario": source.scenario_report,
        "scenario_sections_changed_by_save": [i for i, data in source.scenario.items() if sections[i] != data],
        "buildings": buildings, "building_fidelity": fidelity,
        "units": {kind: [units[kind], made[kind]] for kind in sorted(units | made)}, "cells": {**terrain, **same},
        "plants": plants, "military": military_report(source, table, lord_health=lord_health),
        "orders": {"source": dict(Counter(str(row[4]) for row in source.orders if row[0] in UNIT_TOOLS)), "converted": dict(orders)},
        "order_fidelity": compare_orders(source, sections[TARGET_GROUPS], table),
        "walkable_cells": match(walkable, saved[PATH + 2000] != 0),
        "held": dict(held), "substituted": dict(substituted)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--game-root", required=True, type=Path, help="installed Crusader folder, only read")
    parser.add_argument("--source", required=True, type=Path, help="Stronghold 1 map, only read")
    parser.add_argument("--prepare-ale-delivery", action="store_true",
                        help="prepare military mission8 reinforcement records for private campaign tests")
    parser.add_argument("--siege-side", choices=("attack", "defend"),
                        help="player's side for a single-player siege (default: defend)")
    parser.add_argument("--work-dir", required=True, type=Path, help="new folder for converted.map and report.json")
    args = parser.parse_args(argv)
    work_dir = checked_output(args.work_dir, (args.game_root, args.source))
    need(not work_dir.exists() and work_dir.parent.is_dir(), "Use a new work folder under an existing folder.")
    source = args.source.resolve(strict=True)
    work_dir.mkdir()
    step = ["reading the source map"]
    try:
        with native._isolated_working_directory(work_dir):
            report = convert(args.game_root, source, work_dir, lambda text: step.__setitem__(0, text),
                             siege_side=args.siege_side, prepare_ale_delivery=args.prepare_ale_delivery)
    except (OSError, ValueError) as error:
        print(f"Conversion stopped while {step[0]}: {error}", file=sys.stderr, flush=True)
        os._exit(2)  # A failed native call may leave threads that block a normal exit.
    (work_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("map", "kind", "converted_kind", "buildings", "held", "substituted")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
