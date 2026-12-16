"""Conservative stair layouts for a 2x2 wooden tower enlarged to 3x3.

All cell indices here are in the original map's diamond. Only a native
save can supply the new path bits, cliffs and region labels.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np

SIDES = ((0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1))
LAND, LANDING, STAIR = 0x8000, 0x10100, 0x10900
WOODEN_TOWER, ARCHER = 74, 22
# Descending, relative to the unchanged north-west corner. The first
# run wraps the enlarged corner. The second keeps its three upper steps.
RUNS = (
    (((0, 2), (1, 2), (2, 2), (2, 1)), ((1, 3), (2, 3), (3, 3), (3, 2))),
    (((-1, 0), (-1, 1), (-1, 2), (0, 2), (1, 2)), ((-1, 0), (-1, 1), (-1, 2), (-1, 3), (0, 3))),
)


class Mismatch(ValueError):
    """A guarded editor pass must retain the unmodified conversion."""


def require(ok, reason):
    if not ok:
        raise Mismatch(reason)


@dataclass(frozen=True)
class Plan:
    anchor: tuple
    owner: int
    building: int
    deck: frozenset
    steps: tuple
    heights: tuple
    retained: frozenset
    exits: frozenset
    # Original step and requested deck cells, in the source diamond.
    placements: tuple = ()

    @property
    def island(self):
        return self.deck | self.retained


class Board:
    """A read-only view of either game's geometry at source coordinates."""

    def __init__(self, grid, actors, *, logic, height, ground, marker, owner, building, unit, path):
        self.grid = grid
        self.logic, self.height, self.ground = logic, height, ground
        self.marker, self.owner, self.building, self.unit, self.path = marker, owner, building, unit, path
        self.occupants = defaultdict(list)
        for kind, player, x, y in actors:
            self.occupants[grid.cell(x, y)].append((kind, player))

    def neighbors(self, i):
        x, y = self.grid.xy[i]
        for side, (dx, dy) in enumerate(SIDES):
            j = self.grid.cell(x + dx, y + dy)
            if j >= 0 and self.grid.active[j]:
                yield side, j

    def links(self, i):
        return {j for side, j in self.neighbors(i)
                if int(self.path[i]) & (1 << side) and int(self.path[j]) & (1 << ((side + 4) % 8))}

    def outside(self, cells):
        return {j for i in cells for j in self.links(i) if j not in cells}

    def connected(self, cells):
        seen = {next(iter(cells))}
        while more := self.outside(seen) & cells:
            seen.update(more)
        return seen == cells

    def empty(self, i):
        return not (self.building[i] or self.marker[i] or self.unit[i] or i in self.occupants)

    def plain(self, i):
        return self.empty(i) and self.path[i] and self.logic[i] in (0, LAND)

    def roster(self, cells):
        return Counter(actor for i in cells for actor in self.occupants.get(i, ()))


def _covered_pair(original, saved, owner, cell, deck, placing):
    """A bent stair's penultimate step can become the enlarged tower's solid corner.

    The two adjacent deck tiles replace that shared position. Check vacancies
    before issuing clicks, then require those same two occupied tiles in the
    native save. No unit is allowed on a step whose terrain will change.
    """
    origin = cell(0, 2)
    seats = (cell(0, 1), cell(1, 2))
    actor = (ARCHER, owner)
    if (original.building[origin] or original.marker[origin] or not original.unit[origin]
            or original.occupants.get(origin) != [actor, actor]
            or saved.path[origin] or saved.unit[origin] or saved.occupants.get(origin)):
        return ()
    for i in deck:
        expected = not placing and i in seats
        if (saved.marker[i] or not saved.logic[i] & 0x10000000
                or bool(saved.unit[i]) != expected
                or saved.occupants.get(i, []) != ([actor] if expected else [])):
            return ()
    if not placing and saved.unit[seats[0]] == saved.unit[seats[1]]:
        return ()
    return tuple((origin, i) for i in seats)


def plan(original, saved, tower, target_id, *, placing=False):
    """Recognize a private route lost specifically to the larger footprint."""
    number, kind, owner, x, y, _ = tower
    if kind != WOODEN_TOWER or not owner or not target_id:
        return None

    def cell(u, v):
        return original.grid.cell(x + u, y + v)

    nearby = {cell(u, v) for u in range(-1, 4) for v in range(-1, 4)}
    if -1 in nearby or any(not original.grid.active[i] or original.building[i] not in (0, number)
                           or saved.building[i] not in (0, target_id) for i in nearby):
        return None
    small = {cell(u, v) for u in range(2) for v in range(2)}
    large = {cell(u, v) for u in range(3) for v in range(3)}
    deck = frozenset(cell(u, v) for u in range(3) for v in range(3) if u == 1 or v == 1)
    crew = original.roster(small)
    if (any(original.building[i] != number or not original.logic[i] & 0x10000000 for i in small)
            or any(saved.building[i] != target_id or bool(saved.path[i]) != (i in deck) for i in large)
            or not original.connected(small) or saved.outside(deck) or not saved.connected(deck)):
        return None

    placements = ()
    if crew:
        if placing or set(crew) != {(ARCHER, owner)} or saved.roster(deck) != crew:
            return None
    else:
        placements = _covered_pair(original, saved, owner, cell, deck, placing)
        if not placements or any(original.unit[i] for i in small):
            return None

    for old, new in RUNS:
        chain = tuple(cell(*p) for p in old)
        if placements and chain[-2] != placements[0][0]:
            continue
        if any(original.logic[i] != STAIR or original.owner[i] != owner - 1
               or not (original.empty(i) or (placements and i == chain[-2])) for i in chain):
            continue
        heights = tuple(int(original.height[i]) for i in chain)
        if (any(not 0 < a - b <= 16 for a, b in zip(heights, heights[1:]))
                or any(j not in original.links(i) for i, j in zip(chain, chain[1:]))
                or not original.links(chain[0]) & small
                or original.outside(small | set(chain[:-1])) != {chain[-1]}):
            continue
        exits = original.outside(small | set(chain))
        if not exits or any(original.building[i] or original.logic[i] not in (0, LAND) for i in exits):
            continue
        steps = tuple(cell(*p) for p in new)
        retained = frozenset(chain) - large
        if (not retained.issubset(steps) or saved.outside(retained)
                or any(not saved.empty(i) or saved.logic[i] != STAIR or saved.owner[i] != owner - 1
                       or saved.height[i] != original.height[i] for i in retained)
                or any(not original.plain(i) or not saved.plain(i) for i in set(steps) - retained)
                or any(h <= saved.ground[i] for i, h in zip(steps, heights))):
            continue
        exits = frozenset(i for i in exits - set(steps) if saved.plain(i))
        if exits:
            return Plan((x, y), owner, target_id, deck, steps, heights, retained, exits, placements)
    return None


def disjoint(plans):
    """Skip both candidates when their edits or exit paths would overlap."""
    footprints = [p.deck | set(p.steps) | p.exits for p in plans]
    uses = Counter(i for cells in footprints for i in cells)
    return [p for p, cells in zip(plans, footprints) if all(uses[i] == 1 for i in cells)]


def verify_routes(grid, plans, saved, before, after):
    """Check actual reciprocal links and partition changes, ignoring renumbering."""
    ignore = np.zeros(len(before), dtype=bool)
    for p in plans:
        require(saved.connected(p.deck) and saved.outside(p.deck) == {p.steps[0]}
                and all(j in saved.links(i) for i, j in zip(p.steps, p.steps[1:]))
                and saved.links(p.steps[-1]) & p.exits, "Stairs do not connect to the original ground exit.")
        # A hillside can meet the penultimate step as well as the foot.
        # Do not open shortcuts to another wall or a neighboring tower
        # even if its region already matches the intended destination.
        run = set(p.steps)
        for i in p.steps:
            for j in saved.links(i) - run - p.deck:
                require(i in p.steps[-2:] and not saved.building[j] and not saved.marker[j]
                        and saved.logic[j] in (0, LAND)
                        and any(before[grid.target[j]] == before[grid.target[e]] for e in p.exits),
                        "Unexpected side connection on stairs.")
        joined = grid.target[list(p.deck | set(p.steps) | p.exits)]
        require(after[joined[0]] and (after[joined] == after[joined[0]]).all(),
                "Deck and exit are in separate regions.")
        ignore[grid.target[list(p.island)]] = True
    require(np.array_equal(before == 0, after == 0), "Region coverage changed.")
    shared = (before != 0) & ~ignore
    pairs = np.unique((before[shared].astype(np.uint32) << 16) | after[shared])
    require(len(pairs) == len(np.unique(pairs >> 16)) == len(np.unique(pairs & 65535)),
            "A ground region split or merged.")
