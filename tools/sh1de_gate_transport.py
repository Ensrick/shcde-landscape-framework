"""Preserve fortification health and place adjacent gates where centering would erase towers.

Coordinates in plans and reports are SH1 coordinates. Never infer the travel
axis from the saved paths alone. A closed gate can still link its two roofs.
"""
from collections import Counter
from dataclasses import dataclass
import struct

import numpy as np

from sh1de_tower_access import LAND, STAIR, WOODEN_TOWER, require


WOOD, SMALL = 47, 46
STONE_MAX = {45: 2000, SMALL: 1000}
SOURCE_ROW, ROW = 712, 812
HEALTH, STATE, FACING, IDENTITY = 0x10C, 0x2A2, 0x102, 0xD8
AXIS = {80: (1, 0), 81: (0, 1)}


@dataclass(frozen=True)
class Gate:
    slot: int
    owner: int
    x: int
    y: int
    face: int
    current: int
    maximum: int
    state: int
    kind: int = WOOD

    @property
    def health(self):
        # The SH1 campaign loader and Crusader both normalize an intact
        # legacy small gate to 1000. A damaged one keeps its original HP.
        if self.kind == SMALL and self.current == self.maximum == 2000:
            return STONE_MAX[SMALL], STONE_MAX[SMALL]
        # Only a wooden replacement has a different native material. Keep
        # its full starting HP by leaving it one point short of the cap.
        substitute = self.kind == WOOD and self.current == self.maximum != STONE_MAX[SMALL]
        return self.current, self.maximum + int(substitute)


def read_gates(table, buildings):
    for slot, kind, owner, x, y, _ in buildings:
        if kind == WOOD or kind in STONE_MAX:
            at = slot * SOURCE_ROW
            face, = struct.unpack_from("<H", table, at + FACING)
            yield Gate(slot, owner, x, y, face, *struct.unpack_from("<hH", table, at + HEALTH),
                       table[at + STATE], kind)


def stone_health(gates, buildings, table):
    """Restore authored damage only on unique, matching, pristine native gates."""
    changes, skipped = {}, []
    counts = Counter((g.kind, g.owner, g.x, g.y, g.face) for g in gates)
    for g in gates:
        site = (g.x, g.y)
        key = (g.kind, g.owner, *site, g.face)
        matches = [n for n, row in buildings.items() if row == key]
        if (g.face not in AXIS or not g.owner or g.state not in (0, 2) or g.kind not in STONE_MAX
                or g.maximum not in (STONE_MAX[g.kind], 2000) or not 0 < g.current <= g.maximum):
            reason = "Unsupported stone gate health or state."
        elif len(matches) != 1 or counts[key] != 1:
            reason = "No unique stone gate with matching site, owner and facing."
        else:
            n = matches[0]
            at = n * ROW
            health = struct.unpack_from("<hH", table, at + HEALTH)
            if table[at + STATE] != g.state:
                reason = "Stone gate closure differs."
            elif health == g.health:
                continue
            elif g.maximum != 2000:
                reason = "Unsupported stone gate health."
            elif health != (STONE_MAX[g.kind],) * 2:
                reason = "Existing stone gate already damaged or modified."
            else:
                changes[n] = g
                continue
        skipped.append(dict(source=site, reason=reason))
    return changes, skipped


def with_health(table, changes):
    updated = bytearray(table)
    for n, g in changes.items():
        struct.pack_into("<hH", updated, n * ROW + HEALTH, *g.health)
    return bytes(updated)


# Native frame, footprint width and maximum HP in the two matching invasion forms.
# Some SH1 towers use a different maximum. There is no inferred HP scaling.
STONE_TOWERS = {76: (61, 5, 1200), 77: (136, 6, 1600)}


@dataclass(frozen=True)
class DamagedTower:
    slot: int
    kind: int
    x: int
    y: int
    current: int

    def matches(self, table, slot, stride):
        """Check the record against its own layout, including the native map offset."""
        frame, size, maximum = STONE_TOWERS[self.kind]
        source = stride == SOURCE_ROW
        offset = 0 if source else 200
        at = slot * stride
        return (slot > 0 and at + stride <= len(table)
                and struct.unpack_from("<2I", table, at) == (frame, 52)
                and struct.unpack_from("<HH2xH", table, at + 0xD0) == (2, self.kind, 1)
                and struct.unpack_from("<I", table, at + IDENTITY)[0] != 0
                and struct.unpack_from("<HH6xI", table, at + 0xEE) == (self.x + offset, self.y + offset, size)
                and struct.unpack_from("<hH", table, at + HEALTH) == (self.current if source else maximum, maximum))

    def empty_site(self, original, saved, slot):
        size = STONE_TOWERS[self.kind][1]
        cells = list(square(original.grid, self.x, self.y, size))
        if -1 in cells or not original.grid.active[cells].all():
            return False
        for board, n in ((original, self.slot), (saved, slot)):
            if (np.count_nonzero(board.building == n) != size * size or not (board.building[cells] == n).all()
                    or board.unit[cells].any() or board.marker[cells].any() or any(board.occupants.get(i) for i in cells)):
                return False
        return np.array_equal(original.logic[cells], saved.logic[cells])


def damaged_towers(table, buildings):
    counts = Counter((x, y) for _, _, _, x, y, _ in buildings)
    for slot, kind, owner, x, y, look in buildings:
        if kind not in STONE_TOWERS or owner != 1 or look or counts[x, y] != 1:
            continue
        current, = struct.unpack_from("<h", table, slot * SOURCE_ROW + HEALTH)
        tower = DamagedTower(slot, kind, x, y, current)
        if 0 < current < STONE_TOWERS[kind][2] and tower.matches(table, slot, SOURCE_ROW):
            yield tower


def tower_health(towers, original, saved, buildings, table):
    """Only a unique, pristine, unoccupied native counterpart can receive damage."""
    changes, skipped = {}, []
    for tower in towers:
        site = (tower.x, tower.y)
        matches = [n for n, row in buildings.items() if row[2:4] == site]
        if len(matches) != 1 or buildings[matches[0]] != (tower.kind, 1, *site, 0):
            reason = "No unique stone tower with matching site, owner and type."
        elif not tower.matches(table, matches[0], ROW):
            reason = "Stone tower form or pristine health differs."
        elif not tower.empty_site(original, saved, matches[0]):
            reason = "Stone tower footprint changed or occupied."
        else:
            changes[matches[0]] = tower
            continue
        skipped.append(dict(source=site, reason=reason))
    return changes, skipped


def with_tower_damage(table, changes):
    updated = bytearray(table)
    for slot, tower in changes.items():
        require(tower.matches(table, slot, ROW), "Stone tower changed during reload.")
        struct.pack_into("<h", updated, slot * ROW + HEALTH, tower.current)
    return bytes(updated)


# The three paired invasion controls set byte 0x2A2 in the input. The
# editor then mirrors it at 0xCC and updates the two reciprocal entrances.
# Neither adjacent byte is part of the edit.
CLOSURE_MIRROR = 0xCC


def _portals(grid, g):
    """Each tuple is a deck cell, a ground neighbor and their respective path bits."""
    dx, dy = AXIS[g.face]
    forward = 4 if dx else 16
    backward = 64 if dx else 1
    x, y = g.x + 2, g.y + 2
    for sign, outward, inward in ((-1, backward, forward), (1, forward, backward)):
        deck = grid.cell(x + sign * 2 * dx, y + sign * 2 * dy)
        outside = grid.cell(x + sign * 3 * dx, y + sign * 3 * dy)
        yield deck, outside, outward, inward


def _open_record(table, slot, g):
    at = slot * ROW
    return (slot > 0 and at + ROW <= len(table)
            and struct.unpack_from("<HH2xH", table, at + 0xD0) == (2, SMALL, g.owner)
            and struct.unpack_from("<I", table, at + IDENTITY)[0] != 0
            and struct.unpack_from("<HH6xI", table, at + 0xEE) == (g.x + 200, g.y + 200, 5)
            and struct.unpack_from("<H", table, at + FACING)[0] == g.face
            and struct.unpack_from("<hH", table, at + HEALTH) == (1000, 1000)
            and table[at + STATE] == table[at + CLOSURE_MIRROR] == 0)


def _closure_geometry(g, slot, original, saved):
    cells = square(original.grid, g.x, g.y, 5)
    for board, n in ((original, g.slot), (saved, slot)):
        if (n <= 0 or np.count_nonzero(board.building == n) != 25
                or any(i < 0 or not board.grid.active[i] or board.building[i] != n or board.marker[i]
                       or board.owner[i] != g.owner - 1 or board.logic[i] not in (0x100, 0x8100) for i in cells)
                or not board.connected(cells)):
            return False
    # Troops can stand on the roof, even on a tile above a sealed doorway.
    if any(Counter(original.occupants.get(i, ())) != Counter(saved.occupants.get(i, ())) for i in cells):
        return False
    expected = {i: int(original.path[i]) for i in cells}
    entrances = set()
    for deck, outside, outward, inward in _portals(original.grid, g):
        if (outside < 0 or not original.grid.active[outside] or expected[deck] & outward
                or original.path[outside] & inward or not original.links(outside)
                or saved.links(outside) & cells != {deck} or not saved.links(outside) - cells):
            return False
        expected[deck] |= outward
        entrances.add(outside)
    # Matching the deck bytes alone can miss a lost return link on a flanking tower.
    return all(saved.path[i] == bits and saved.links(i) - entrances == original.links(i)
               for i, bits in expected.items())


def plan_closures(gates, original, saved, buildings, table):
    """Only restore explicitly closed, intact 5x5 stone gates in invasion maps.

    Gate state is not implied by missing paths. Even an open gate can have an
    obstructed approach. Skip uncertain sites without affecting health repairs.
    """
    changes, skipped = {}, []
    gates = tuple(gates)
    counts = Counter((g.x, g.y) for g in gates)
    for g in gates:
        if not g.state:
            continue
        site = (g.x, g.y)
        matches = [n for n, row in buildings.items() if row[2:4] == site]
        if (g.kind != SMALL or not 1 <= g.owner <= 8 or g.face not in AXIS or g.state != 2
                or (g.current, g.maximum) != (1000, 1000)):
            reason = "Unsupported closed gate type, owner, facing, state or health."
        elif (counts[site] != 1 or len(matches) != 1
              or buildings[matches[0]] != (g.kind, g.owner, *site, g.face)):
            reason = "No unique closed gate with matching site, owner and facing."
        elif not _open_record(table, matches[0], g):
            reason = "No pristine open gate at the saved slot."
        elif not _closure_geometry(g, matches[0], original, saved):
            reason = "Gate footprint, roof, occupants or entrance paths differ."
        else:
            changes[matches[0]] = g
            continue
        skipped.append(dict(source=site, reason=reason))
    updated = bytearray(table)
    for n in changes:
        updated[n * ROW + STATE] = 2
    return changes, skipped, bytes(updated)


def verify_closures(changes, grid, before, after):
    """Return the expected control for the caller's full paused-save comparison.

    Neither a roof route nor any unrelated path or region may change. Require
    the exact native mirror write, including on gates with an occupied deck.
    """
    table, paths = bytearray(before[4013]), bytearray(before[3030])
    for n, g in changes.items():
        require(_open_record(table, n, g), "Gate slot changed in the no-edit control.")
        table[n * ROW + STATE] = table[n * ROW + CLOSURE_MIRROR] = 2
        for deck, outside, outward, inward in _portals(grid, g):
            for i, bit in ((deck, outward), (outside, inward)):
                j = grid.target[i]
                require(paths[j] & bit and paths[j] != bit, "Missing or isolated gate approach.")
                paths[j] ^= bit
    require(after[4013] == table, "Unexpected building bytes after gate closure.")
    require(after[3030] == paths and after[3021] == before[3021],
            "Gate closure changed unrelated paths or regions.")
    return {**before, 4013: bytes(table), 3030: bytes(paths)}


@dataclass(frozen=True)
class Placement:
    gate: Gate
    anchor: tuple
    cells: frozenset
    exits: tuple
    flanks: frozenset

    def report(self):
        g = self.gate
        return dict(source=(g.x, g.y), placed=self.anchor, owner=g.owner, facing=g.face, closed=g.state == 2,
                    original_health=(g.current, g.maximum), placed_health=g.health)


def square(grid, x, y, size):
    return frozenset(grid.cell(x + i, y + j) for i in range(size) for j in range(size))


def short_detour(board, placement):
    """Can troops walk around the sealed footprint in the immediate 21x21 area?"""
    x, y = placement.anchor
    start, end = placement.exits
    blocked = set(placement.cells) | {start}
    todo = [start]
    for i in todo:
        for j in board.links(i) - blocked:
            if j == end:
                return True
            u, v = board.grid.xy[j]
            if max(abs(u - x - 2), abs(v - y - 2)) <= 10:
                todo.append(j)
            blocked.add(j)
    return False


def clear(board, cells):
    return (all(i >= 0 and board.grid.active[i] and board.plain(i) for i in cells)
            and np.ptp(board.height[list(cells)]) <= 8)


def approaches(board, placement):
    """Check the vacated passage and the first step beyond the far exit."""
    g = placement.gate
    dx, dy = AXIS[g.face]
    x, y = g.x + 1, g.y + 1
    end = board.grid.xy[placement.exits[1]]
    sign = 1 if (end[0] - x) * dx + (end[1] - y) * dy > 0 else -1

    def at(n):
        return board.grid.cell(x + n * sign * dx, y + n * sign * dy)

    for n in (-2, -1, 0, 7):
        a, b = at(n), at(n + 1)
        if a < 0 or b < 0 or not board.grid.active[a] or b not in board.links(a):
            return False
    return True


def candidate(g, original, saved, source_buildings, target_towers):
    """Require the same two flanking towers and exactly one clear side."""
    if (g.kind != WOOD or g.face not in AXIS or g.state not in (0, 2) or not g.owner
            or g.maximum != 200 or not 0 < g.current <= g.maximum):
        return None, "Unsupported facing, owner, gate state or health."
    grid = original.grid
    cells = square(grid, g.x, g.y, 3)
    if any(i < 0 or not grid.active[i] or original.building[i] != g.slot or original.unit[i]
           or i in original.occupants for i in cells):
        return None, "Incomplete or occupied SH1 gate."
    dx, dy = AXIS[g.face]

    def along(d):
        return grid.cell(g.x + 1 + d * dx, g.y + 1 + d * dy)

    flanks = set()
    for sign in (-1, 1):
        if (along(2 * sign) in original.links(along(sign))) != (g.state == 0):
            return None, "SH1 gate state and ground exits disagree."
        at = grid.cell(g.x + 1 + sign * 2 * dy, g.y + 1 + sign * 2 * dx)
        tower = source_buildings.get(original.building[at]) if at >= 0 else None
        if not tower or tower[:2] != (WOODEN_TOWER, g.owner):
            return None, "No same-owner tower pair."
        slot = target_towers.get(tower[1:])
        if not slot or any(i < 0 or saved.building[i] != slot for i in square(grid, *tower[2:], 3)):
            return None, "Flanking tower missing in Crusader."
        flanks.add(slot)
    if len(flanks) != 2:
        return None, "The same tower occupies both sides."

    choices = []
    for sign in (-1, 1):
        x, y = g.x - 1 + sign * 4 * dx, g.y - 1 + sign * 4 * dy
        sites = square(grid, x, y, 5)
        inner, outer = along(sign), along(7 * sign)
        if not (clear(original, sites) and clear(saved, sites) and clear(original, [outer])
                and clear(saved, [inner]) and clear(saved, [outer])):
            continue
        if any(along((n + 1) * sign) not in saved.links(along(n * sign)) for n in range(1, 7)):
            continue
        p = Placement(g, (x, y), sites, (inner, outer), frozenset(flanks))
        if approaches(saved, p) and not short_detour(saved, p):
            choices.append(p)
    if len(choices) == 1:
        return choices[0], None
    return None, "Both sides eligible." if choices else "No clear side without a short bypass."


def plan(gates, original, saved, buildings, targets):
    source = {n: (k, o, x, y) for n, k, o, x, y, _ in buildings}
    towers = {(o, x, y): n for n, (k, o, x, y, _) in targets.items() if k == WOODEN_TOWER}
    candidates, skipped = [], []
    for g in gates:
        p, reason = candidate(g, original, saved, source, towers)
        if p:
            candidates.append(p)
        else:
            skipped.append(dict(source=(g.x, g.y), reason=reason))
    uses = Counter(i for p in candidates for i in p.cells | set(p.exits))
    final = []
    for p in candidates:
        if any(uses[i] > 1 for i in p.cells | set(p.exits)):
            skipped.append(dict(source=(p.gate.x, p.gate.y), reason="Overlapping gate sites."))
        else:
            final.append(p)
    return final, skipped


def additions(plans, before, placed):
    """Match newly allocated records by owner, anchor and facing, never by slot order."""
    require(before.items() <= placed.items(), "Another building moved or changed.")
    expected = {(SMALL, p.gate.owner, *p.anchor, p.gate.face): p for p in plans}
    new = {n: row for n, row in placed.items() if n not in before}
    require(len(new) == len(plans) and set(new.values()) == set(expected), "Native gate placement differed.")
    return {n: expected[row] for n, row in new.items()}


def gate_table(original, placed, new):
    """Use only allocated Crusader slots and preserve all other building records."""
    table = bytearray(original)
    for n, p in new.items():
        at = n * ROW
        require(n > 0 and at + ROW <= len(table) == len(placed), "Invalid gate slot.")
        table[at:at + ROW] = placed[at:at + ROW]
        struct.pack_into("<hH", table, at + HEALTH, *p.gate.health)
        # Only the low byte is the observed open/closed value. The editor
        # owns the adjacent animation counter and rebuilds both path edges.
        table[at + STATE] = p.gate.state
    return bytes(table)


def verify_state(buildings, expected, actual):
    """An unchanged site alone cannot detect an ID reassignment or a healed gate."""
    for n, (kind, *_) in buildings.items():
        at = n * ROW
        for field in (IDENTITY, HEALTH):
            start = at + field
            require(expected[start:start + 4] == actual[start:start + 4], "Building ID or health changed.")
        if kind in (45, SMALL):
            require(expected[at + STATE] == actual[at + STATE], "Existing gate state changed.")


def verify_buildings(new, before, after, original, saved, offset):
    """Only the new gate slots and a displaced flanking access point may change."""
    expected = bytearray(gate_table(before, after, new))
    for p in new.values():
        for slot in p.flanks:
            at = slot * ROW + 0xFE
            old, current = (struct.unpack_from("<HH", t, at) for t in (before, after))
            if old == current:
                continue
            a, b = (saved.grid.cell(x - offset, y - offset) for x, y in (old, current))
            require(a in p.cells and b >= 0 and saved.grid.active[b] and saved.plain(b)
                    and b in original.links(a) and any(saved.building[j] == slot for _, j in saved.neighbors(b)),
                    "Unverified access change on a flanking tower.")
            expected[at:at + 4] = after[at:at + 4]
    require(after == expected, "Existing building or gate fields changed.")


def verify_gate(board, table, n, p):
    """A roof contact is distinct from a ground entrance."""
    at = n * ROW
    require(struct.unpack_from("<hH", table, at + HEALTH) == p.gate.health
            and table[at + STATE] == p.gate.state, "Gate health or closure changed.")
    require(all(board.building[i] == n and board.logic[i] in (0x100, 0x8100) for i in p.cells)
            and board.connected(p.cells), "Incomplete or disconnected gate footprint.")
    links = board.outside(p.cells)
    require(approaches(board, p), "Gate approach ends at a dead end.")
    expected = set(p.exits) if p.gate.state == 0 else set()
    for e in p.exits:
        x, y = board.grid.xy[e]
        dx, dy = AXIS[p.gate.face]
        portals = {board.grid.cell(x - dx, y - dy), board.grid.cell(x + dx, y + dy)} & p.cells
        require(len(portals) == 1 and board.links(e) & p.cells == (portals if e in expected else set()),
                "Gate passage changed.")
    require(not short_detour(board, p), "Gate has a short bypass.")
    for i in links - expected:
        require(board.building[i] in p.flanks or
                (not board.building[i] and board.logic[i] & 0x100 and board.owner[i] == p.gate.owner - 1),
                "Unexpected connection from a gate roof.")


def verify_regions(before, after, path_changes):
    """Allow region renumbering and only splits/joins incident to changed paths."""
    a, b = (np.frombuffer(data[3021], "<u2") for data in (before, after))
    require(np.array_equal(a == 0, b == 0), "Region coverage changed.")
    if np.array_equal(a, b):
        return
    pairs = (a.astype(np.uint32) << 16) | b
    local = np.unique(pairs[path_changes])
    distinct = np.unique(pairs)
    # A repeated old label indicates a split, a repeated new one a join.
    # Check every participating pair, including a remote fragment of a
    # region that also happens to touch this gate.
    for labels in (distinct >> 16, distinct & 0xffff):
        _, inverse, counts = np.unique(labels, return_inverse=True, return_counts=True)
        require(np.isin(distinct[counts[inverse] > 1], local).all(), "Unrelated region split or merged.")


def secondary_cells(plans, grid, original):
    """Bound off-site native recalculation to the diagonal behind each gate.

    These are the two orientations observed in the paired editor saves.
    Other geometry must be reviewed before expanding the allowed changes.
    """
    cliffs, flags, edges = set(), set(), set()
    for p in plans:
        x, y = p.anchor
        for i in square(grid, x - 6, y - 6, 11) - p.cells:
            if i < 0 or not grid.active[i] or not original.empty(i):
                continue
            u, v = grid.xy[i]
            distance = abs((u - x) - (v - y))
            if distance <= 4 and original.logic[i] in (0, 0x80, STAIR):
                cliffs.add(grid.target[i])
            if distance <= 5 and original.logic[i] in (0, LAND, 0x80, 0x410100):
                flags.add(grid.target[i])
        for i in p.cells:
            for side, j in original.neighbors(i):
                if side % 2 == 0 and j not in p.cells and original.plain(j):
                    edges.add(grid.target[j])
    return cliffs, flags, edges


def verify_terrain(plans, grid, before, after, original, saved):
    """Reject changes outside the native footprint and its measured secondary flags."""
    sites = {i for p in plans for i in p.cells}
    rim = {j for i in sites for _, j in saved.neighbors(i)} - sites
    area = grid.target[list(sites)]
    edges = grid.target[list(rim)]
    cliffs, flags, ground = secondary_cells(plans, grid, original)

    def delta(tag, dtype):
        a, b = (np.frombuffer(d[tag], dtype) for d in (before, after))
        return a, b, np.flatnonzero(a != b)

    for tag, dtype in ((3005, "u1"), (3012, "<u2"), (3043, "u1")):
        _, _, changed = delta(tag, dtype)
        require(np.isin(changed, area).all(), "Gate displaced a building or changed unrelated heights.")
    for p in plans:
        require(all(saved.owner[i] == p.gate.owner - 1 for i in p.cells), "Gate wall belongs to another player.")
    a, b, changed = delta(3003, "<u4")
    outside = np.setdiff1d(changed, area)
    require(ground.issuperset(outside) and (a[outside] == LAND).all() and not b[outside].any(),
            "Unexpected gate terrain change.")
    _, b, changed = delta(3006, "u1")
    outside = np.setdiff1d(changed, area)
    require(cliffs.issuperset(outside) and not b[outside].any(), "Unrelated cliff changed near gate.")
    a, b, changed = delta(3007, "<u2")
    outside = np.setdiff1d(changed, area)
    cleared = np.isin(a[outside], (16, 17, 18, 19, 2064)) & ((a[outside] ^ b[outside]) == 16)
    added = (a[outside] == 0) & np.isin(b[outside], (128, 256, 512))
    require((cleared | added).all() and flags.issuperset(outside[cleared]) and ground.issuperset(outside[added]),
            "Unexpected secondary gate flags.")
    a, b, changed = delta(3030, "u1")
    require(np.array_equal(a == 0, b == 0) and np.isin(changed, np.union1d(area, edges)).all(),
            "Unrelated path or walkability changed near gate.")
    verify_regions(before, after, changed)
    for i in rim:
        allowed = sum(1 << side for side, j in saved.neighbors(i) if j in sites)
        require(not (int(original.path[i]) ^ int(saved.path[i])) & ~allowed, "Unrelated gate approach changed.")
