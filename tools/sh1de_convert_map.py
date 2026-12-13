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
import json
import os
from pathlib import Path
import struct
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np

import shcde_map_rewrite as rewrite
import shcde_native_replay as native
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
TARGET_BUILDINGS = 4013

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
    52: 59, 62: 176, 63: 177, 65: 175, 67: 98, 74: 110, 75: 111, 76: 112, 77: 113, 78: 114, 79: 119, 87: 116, 88: 117,
    89: 118, 92: 305, 93: 306, 94: 307, 95: 308, 96: 309, 97: 310, 98: 311, 99: 312, 103: 324,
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
UNIT_STRIDE, UNIT_INSIDE = 1044, 852
BUILDING_HEIGHT = 0xEC
# Crusader's signpost section: the map-edge points its armies arrive at, as (x, y, cell, 0).
SIGNPOST, SIGNPOSTS, ARRIVAL_COUNT, ARRIVALS, ARRIVAL_SLOTS = 52, 1023, 10524 - 0x2CC, 10524 + 0x140, 50
SIDES = ((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1))  # bit order of the path layer
UNIT_REACH, RAMP_STEP, STEEPEST, RAMP_REACH = 6, 3, 16, 2  # people still walk up 16 in one cell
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


class Source:
    """Everything the converter uses from one Stronghold 1 map."""

    def __init__(self, path):
        self.path = Path(path)
        self.header = scenario.read_header(self.path)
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
                siege=self.header["kind"] == "siege" and not self.header["multiplayer"])
            building_table, unit_table, group_table = read(BUILDINGS), read(UNITS), read(GROUPS)
        self.buildings = list(building_rows(building_table, 712, looks=True))
        self.units = list(unit_rows(unit_table))
        self.orders = source_orders(group_table, unit_table)


def building_rows(table, stride, looks=False):
    """(index, type, owner, x, y, look) of every standing building. A gate's look is the way it faces."""
    for start in range(stride, len(table) - stride + 1, stride):
        alive, kind = struct.unpack_from("<2H", table, start + 0xD0)
        if alive == 2:
            owner, = struct.unpack_from("<H", table, start + 0xD6)
            field = TURN_FIELD if kind in TURN_TOOLS else VARIANT_FIELD
            look = struct.unpack_from("<H", table, start + field)[0] if looks else 0
            yield (start // stride, kind, owner, *struct.unpack_from("<2H", table, start + 0xEE), look)


def unit_rows(table):
    """(type, owner, x, y) of every unit out in the open, including several on one tile.

    Crews inside siege engines and people inside their workplace are skipped:
    Crusader makes its own when the engine or building works.
    """
    for start in range(4 + UNIT_STRIDE, len(table) - UNIT_STRIDE + 1, UNIT_STRIDE):
        kind, = struct.unpack_from("<H", table, start + 138)
        if kind and not struct.unpack_from("<H", table, start + UNIT_INSIDE)[0]:
            yield (kind, struct.unpack_from("<H", table, start + 12)[0], *struct.unpack_from("<2H", table, start + 192))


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
                rows.append((kind, struct.unpack_from("<H", units, at + 12)[0], *struct.unpack_from("<2H", units, at + 192), orders))
    return rows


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
            owner, = struct.unpack_from("<H", units, at + 16)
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


def record_kind(trees, index):
    start = index * TREE_STRIDE
    return struct.unpack_from("<H", trees, start + TREE_KIND)[0] if start + TREE_STRIDE <= len(trees) else 0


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


def plan_buildings(source):
    """Return (placements in build order, Counter of held types, Counter of substitutes)."""
    held, substituted, placements = Counter(), Counter(), []
    def rank(row):
        kind = row[1]
        return (0 if kind in KEEPS else 1 if kind == GOODS_YARD else 2 if kind in TOWERS else 3 if kind in GATES else 4, row[0])
    for index, kind, owner, x, y, look in sorted(source.buildings, key=rank):
        if kind in PARENT_MAKES:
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
    """Centres for a tool that always digs a three by three square, with as little spill as possible."""
    def square(x, y):
        return [(x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]
    wanted, dug, centres = set(cells), set(), []
    for cell in cells:
        if wanted.issuperset(square(*cell)):
            centres.append(cell)
            dug.update(square(*cell))
    for cell in cells:
        if cell not in dug:
            best = min(square(*cell), key=lambda centre: (len(set(square(*centre)) - wanted), -len(set(square(*centre)) & (wanted - dug))))
            centres.append(best)
            dug.update(square(*best))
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


def arrival_route(source, start):
    """Cells walked in Stronghold 1 from a signpost to the nearest map edge, edge first. Empty if none."""
    grid, path, logic = source.grid, source.layers[PATH], source.layers[LOGIC]
    start = start[0], start[1] + 2  # the engine's own search starts below the post
    if grid.cell(*start) < 0:
        return []
    before, queue = {start: None}, [start]
    for here in queue:
        open_sides = int(path[grid.cell(*here)])
        for side, (dx, dy) in enumerate(SIDES):
            there = here[0] + dx, here[1] + dy
            cell = grid.cell(*there)
            if cell < 0 or there in before:
                continue
            if int(logic[cell]) & BORDER:
                route = []
                while here is not None:
                    route.append(here)
                    here = before[here]
                return route
            if open_sides >> side & 1:
                before[there] = here
                queue.append(there)
    return []


def lower_arrivals(source):
    """Slope the ground down to the map edge along each signpost's route, and count the changed cells.

    Crusader resets the outermost strip to height 8, so an edge on high ground becomes a cliff
    and no army can walk in.
    """
    grid, layers = source.grid, source.layers
    for identity in (HEIGHT, GROUND_HEIGHT, CLIFF):
        layers[identity] = layers[identity].copy()
    keep = (layers[BUILDING_AT] > 0) | ((layers[LOGIC] & (BORDER | WALL | ROCKY)) != 0)
    lowered = set()
    for post in signposts(source):
        route = arrival_route(source, post)
        # Reach the signpost's own height a little before the post, as gently as the route allows.
        rise = max((int(layers[HEIGHT][grid.cell(*cell)]) for cell in route[-3:]), default=8) - 8
        slope = min(STEEPEST, max(RAMP_STEP, -(-rise // max(1, len(route) - 4))))
        for step, (x, y) in enumerate(route):
            limit = 8 + slope * step
            if limit > 255:
                break
            for dx in range(-RAMP_REACH, RAMP_REACH + 1):
                for dy in range(-RAMP_REACH, RAMP_REACH + 1):
                    cell = grid.cell(x + dx, y + dy)
                    if cell >= 0 and not keep[cell] and layers[HEIGHT][cell] > limit:
                        layers[HEIGHT][cell] = limit
                        layers[GROUND_HEIGHT][cell] = min(limit, layers[GROUND_HEIGHT][cell])
                        layers[CLIFF][cell] = 0
                        lowered.add(cell)
    return len(lowered)


def open_arrivals(sections):
    """How many of the map-edge points the engine found for its signposts can be walked on."""
    table, logic = sections[SIGNPOSTS], np.frombuffer(sections[LOGIC + 2000], "<u4")
    count, = struct.unpack_from("<i", table, ARRIVAL_COUNT)
    points = [struct.unpack_from("<3i", table, ARRIVALS + 16 * index) for index in range(max(0, min(count, ARRIVAL_SLOTS)))]
    return sum(0 < cell < len(logic) and not int(logic[cell]) & (ROCKY | SEA) for _, _, cell in points)


def crusader_ground(source):
    """The source's ground textures as Crusader draws and farms them."""
    ground = source.layers[VISUAL]
    ground = np.where(ground == UNTOUCHED, GRASS, ground)
    for _, kind, _, x, y, _ in source.buildings:
        side = FARM_SIDES.get(kind, 0)
        ground[((source.grid.xy >= (x, y)) & (source.grid.xy < (x + side, y + side))).all(axis=1)] = GRASS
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


def land_layers(source, flat, held):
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

    def load(self, path):
        reply, name = native._GuardedBuffer(c_int32, 128), str(path).encode("utf-16-le")
        self.pre_init(160, 0, 0, 0, reply.pointer)
        status = int(self.load_map(name, len(name), reply.pointer, 1))
        reply.check()
        need(status > 0 and reply.pointer[1] == self.active_size, "Crusader refused the staged map.")
        self.ready()

    def save(self, path):
        need(not path.exists(), "Native output already exists.")
        name, half = str(path).encode("utf-16-le"), self.active_size // 2
        status = int(self.save_map(name, len(name), half, half, -1, -1, 0, 0, 1))
        need(status > 0 and path.is_file(), "Crusader could not save the map.")
        return path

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


def convert(game_root, source, work_dir, progress=lambda step: None):
    """Write work_dir/converted.map and return the report."""
    source, work_dir = Source(source), Path(work_dir)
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
    raised = editor.save(work_dir / "raised-native.map")

    def finish(name):
        misses, staged = held.copy(), work_dir / f"{name}-staged.map"
        rewrite.rewrite_map(raised, staged, {**source.scenario, **land_layers(source, flat_sections, misses)})
        progress("loading the staged map")
        editor.load(staged)
        furnish(source, editor, misses, progress, work_dir / f"{name}-ground.map")
        standing, ready = editor.save(work_dir / f"{name}-standing.map"), work_dir / f"{name}-ordered.map"
        people = read_target(standing, TARGET_GROUPS, TARGET_UNITS)
        # Written with runs: the group table is large, nearly empty, and would not fit the engine's file limit.
        rewrite.rewrite_map(standing, ready, {TARGET_GROUPS: ordered_groups(source.orders, people[TARGET_GROUPS], people[TARGET_UNITS])},
                            compressor=encode_dcl_runs)
        progress("loading the map with orders")
        editor.load(ready)
        return editor.save(work_dir / f"{name}.map"), misses
    converted, misses = finish("converted")
    lowered = 0
    if signposts(source) and not open_arrivals(read_target(converted, SIGNPOSTS, LOGIC + 2000)):
        lowered = lower_arrivals(source)
        if lowered:
            converted.rename(work_dir / "without-ramp.map")
            converted, misses = finish("ramped")
            converted = converted.rename(work_dir / "converted.map")
    report = compare(source, converted, misses, substituted)
    report["cells_lowered_for_arrivals"] = lowered
    return report


def furnish(source, editor, held, progress, ground_file):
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

    plants = defaultdict(list)
    for cell in np.flatnonzero(grid.active & (markers > 0) & (markers <= FIRST_ROCK[1])):
        plants[record_kind(source.trees, int(markers[cell]))].append(cell)
    for kind, cells in sorted(plants.items()):
        if kind not in TREE_TOOLS:
            held[f"plant type {kind}"] += len(cells)
            continue
        progress(f"plant type {kind}")
        editor.select(TREE_TOOLS[kind], 1)
        for x, y in grid.xy[cells].tolist():
            editor.click(TREE_TOOLS[kind], 1, x, y, (1,))
    for kind, x, y in plan_herds(source.units):
        progress(f"herd of type {kind} at {x},{y}")
        editor.select(HERD_TOOLS[kind][0], 1)
        editor.click(HERD_TOOLS[kind][0], 1, x, y, (1, 2, 3))
    # Crusader turns the edge of a steep step into rock, where nobody can be placed.
    edge = editor.save(ground_file)
    rock = (np.frombuffer(read_target(edge, LOGIC + 2000)[LOGIC + 2000], "<u4")[grid.target] & (ROCKY | WALL)) == ROCKY
    for kind, owner, x, y in source.units:
        if kind not in UNIT_TOOLS:
            if kind != LORD and kind not in HERD_TOOLS:  # each keep brings its own lord
                held[f"unit type {kind}"] += 1
            continue
        progress(f"unit type {kind} at {x},{y}")
        there = standing_place(grid, rock, layers[HEIGHT], x, y)
        if there != (x, y):
            held["units moved off a cliff edge"] += 1
            x, y = there
        editor.set_player(max(owner, 1))
        editor.start_action(UNIT_TOOLS[kind])
        # One tick per unit is required: without it the engine overruns its unit tables.
        editor.click(UNIT_TOOLS[kind], max(owner, 1), x, y, (3,), brush=0)


def compare(source, converted, held, substituted):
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
    sections = read_target(converted, TARGET_BUILDINGS, TARGET_UNITS, TARGET_GROUPS, *source.scenario)
    table = sections[TARGET_UNITS]
    orders = Counter(str(orders_at(sections[TARGET_GROUPS], start, TARGET_GROUP_ORDERS))
                      for start, members in group_rows(sections[TARGET_GROUPS], TARGET_GROUP_STRIDE, TARGET_GROUP_MEMBER_BYTES)
                      for number in members
                      if struct.unpack_from("<H", table, number * TARGET_UNIT_STRIDE + TARGET_UNIT_KIND)[0] in UNIT_TOOLS)
    made = Counter(kind for start in range(TARGET_UNIT_STRIDE, len(table), TARGET_UNIT_STRIDE)
                   if (kind := struct.unpack_from("<H", table, start + TARGET_UNIT_KIND)[0]))
    units = Counter(kind for kind, _, _, _ in source.units)
    wanted = Counter((SAME_KEEP.get(kind, kind), x + SHIFTED.get(kind, (0, 0))[0], y + SHIFTED.get(kind, (0, 0))[1])
                     for _, kind, _, x, y, _ in source.buildings)
    found = Counter((kind, x - OFFSET, y - OFFSET) for _, kind, _, x, y, _ in building_rows(b"\0" * 812 + sections[TARGET_BUILDINGS], 812))
    header = scenario.read_header(converted)
    return {
        "map": source.path.name, "size": source.size, "kind": source.header["kind"], "converted_kind": header["kind"],
        "multiplayer": source.header["multiplayer"], "scenario": source.scenario_report,
        "scenario_sections_changed_by_save": [i for i, data in source.scenario.items() if sections[i] != data],
        "buildings": {"source": sum(wanted.values()), "matched": (wanted & found).total(),
                      "missing_types": dict(Counter(kind for kind, _, _ in (wanted - found).elements())),
                      "extra_types": dict(Counter(kind for kind, _, _ in (found - wanted).elements()))},
        "units": {kind: [units[kind], made[kind]] for kind in sorted(units | made)}, "cells": {**terrain, **same},
        "orders": {"source": dict(Counter(str(row[4]) for row in source.orders if row[0] in UNIT_TOOLS)), "converted": dict(orders)},
        "walkable_cells": match(walkable, saved[PATH + 2000] != 0),
        "held": dict(held), "substituted": dict(substituted)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--game-root", required=True, type=Path, help="installed Crusader folder, only read")
    parser.add_argument("--source", required=True, type=Path, help="Stronghold 1 map, only read")
    parser.add_argument("--work-dir", required=True, type=Path, help="new folder for converted.map and report.json")
    args = parser.parse_args(argv)
    work_dir = checked_output(args.work_dir, (args.game_root, args.source))
    need(not work_dir.exists() and work_dir.parent.is_dir(), "Use a new work folder under an existing folder.")
    source = args.source.resolve(strict=True)
    work_dir.mkdir()
    step = ["reading the source map"]
    try:
        with native._isolated_working_directory(work_dir):
            report = convert(args.game_root, source, work_dir, lambda text: step.__setitem__(0, text))
    except (OSError, ValueError) as error:
        print(f"Conversion stopped while {step[0]}: {error}", file=sys.stderr, flush=True)
        os._exit(2)  # A failed native call may leave threads that block a normal exit.
    (work_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: report[key] for key in ("map", "kind", "converted_kind", "buildings", "held", "substituted")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
