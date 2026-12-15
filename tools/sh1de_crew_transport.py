"""Preserve complete engineer assignments using IDs allocated by the native editor.

Use the original controller and reciprocal links to find candidates. Place
the engineers while paused, activate them together, check their actual groups
and ground cells, then attach them. Recheck the links after editor reload.
"""
from collections import Counter, defaultdict
import struct
from typing import NamedTuple

SECTIONS = UNITS, CELLS, GROUPS = (3015, 3010, 2016)
SOURCE, TARGET, GROUP = 1044, 1168, 1672
RAM, ENGINEER = 59, 30
TOWER_ENGINES = (41, 61)
PLATFORMS, BUILDINGS, PATHS = 3012, 4013, 3030
# These offsets include the four-byte table prefix in both formats. The
# two late state mirrors at +1124 and +1132 exist only in Crusader.
EMPTY = {704: 6, 706: 0, 708: 6, 856: 0, 1124: 6, 1132: 1}
OUTSIDE = {704: 2, 706: 0, 708: 0, 814: 0, 856: 0, 878: 1, 924: 0, 1124: 0, 1132: 1}
INSIDE = {704: 5, 706: 5, 708: 5, 814: 512, 856: 1, 878: 1, 924: 3}
MANNED = dict.fromkeys(EMPTY, 0)
SEATED = {**INSIDE, 1124: 5, 1132: 0}
ORDERS = (1, 1, 0)


class Crew(NamedTuple):
    player: int
    engine: tuple
    origins: tuple
    kind: int = RAM


class MixedTower(NamedTuple):
    """An authored tower and its independently controlled, centre-mounted actor."""
    engine: tuple
    owner: int
    player: int
    kind: int


class Binding(NamedTuple):
    crews: dict
    memberships: dict
    actors: dict
    groups: dict
    cells: bytes
    health: dict


class CrewMismatch(ValueError):
    """Native placement cannot retain the original crew without changing other actors."""


def _need(ok, reason):
    if not ok:
        raise CrewMismatch(reason)


def _actors(table, stride):
    # Kind, controller, global ID, coordinates and cell index.
    result = {}
    for n in range(1, len(table) // stride):
        live, kind, player, gid, x, y = struct.unpack_from("<2H6xBxI40x2H", table, n * stride + 140)
        if live == 2 and kind:
            result[n] = (kind, player, gid, (x, y), struct.unpack_from("<I", table, n * stride + 212)[0])
    return result


def _matches(table, base, profile):
    return all(struct.unpack_from("<H", table, base + pos)[0] == value for pos, value in profile.items())


def _links(table, stride, actors):
    claimed, indoor = Counter(), defaultdict(set)
    for n, (kind, *_) in actors.items():
        base = n * stride
        if kind in (39, 40, 41, 58, 59, 60, 61):
            claimed.update(struct.unpack_from("<4H", table, base + 788))
        if kind == ENGINEER and struct.unpack_from("<H", table, base + 856)[0]:
            indoor[struct.unpack_from("<H", table, base + 926)[0]].add(n)
    return claimed, indoor


def source_crews(table, *, towers=False):
    """Read only complete, unambiguous P1 assignments. Keep unused slots empty."""
    actors = _actors(table, SOURCE)
    gids = Counter(a[2] for a in actors.values())
    claimed, indoor = _links(table, SOURCE, actors)
    plans = []
    size = 2 if towers else 4
    for n, (kind, player, gid, point, _) in actors.items():
        if kind not in (TOWER_ENGINES if towers else (RAM,)) or player != 1 or not gid or gids[gid] != 1:
            continue
        base = n * SOURCE
        if not _matches(table, base, {704: 0, 706: 0, 708: 0, 856: 0, 948: size, 950: size}):
            continue
        ids = struct.unpack_from("<4H", table, base + 788)
        refs = struct.unpack_from("<4I", table, base + 796)
        if any(ids[size:] + refs[size:]) or len(indoor[n]) != size or set(ids[:size]) != indoor[n]:
            continue
        if not all(ref and gids[ref] == claimed[i] == 1 and actors[i][:3] == (ENGINEER, player, ref)
                   and _matches(table, i * SOURCE, INSIDE)
                   and struct.unpack_from("<I", table, i * SOURCE + 928)[0] == 0
                   for i, ref in zip(ids[:size], refs[:size])):
            continue
        origins = tuple(actors[i][3] for i in ids[:size])
        if towers or len({point, *origins}) == 5:
            plans.append(Crew(player, point, origins, kind))
    return tuple(plans)


def crusader_actors(table):
    """Return live units keyed by native slot, including identity, owner and position."""
    return _actors(table, TARGET)


def _snapshot(sections):
    table, cells, groups = (sections[k] for k in SECTIONS)
    _need((len(table), len(cells), len(groups)) == (10000 * TARGET, 641600, 4500 * GROUP),
          "Unexpected Crusader crew section lengths.")
    actors = crusader_actors(table)
    _need(all(not struct.unpack_from("<H", table, n * TARGET + 142)[0] or n in actors
              for n in range(1, len(table) // TARGET)), "Inactive actor in crew placement.")
    gids = {a[2] for a in actors.values()}
    _need(0 not in gids and len(gids) == len(actors), "Expected unique live global IDs.")
    active = {}
    for g in range(0, len(groups), GROUP):
        if struct.unpack_from("<H", groups, g + 24)[0] == 2:
            members = int.from_bytes(groups[g + 56:g + 1306], "little")
            active[g // GROUP] = members, struct.unpack_from("<2H34xH", groups, g + 1510)
    return actors, active


def _cell(grid, xy):
    i = grid.cell(*xy)
    _need(i >= 0 and grid.active[i], "Placement outside the active source map.")
    return int(grid.target[i])


def _translated(xy):
    return xy[0] + 200, xy[1] + 200


def tower_identity(crew, sections, grid):
    """Identify the controlled tower shared by the engine and both seats.

    Compare the native ID and kind, not the entire building record. Editor
    ticks can legitimately change timers unrelated to the placement.
    """
    platforms, buildings = sections[PLATFORMS], sections[BUILDINGS]
    _need(len(platforms) == 641600 and len(buildings) == 4000 * 812,
          "Unexpected platform or building table size.")
    tower, = struct.unpack_from("<H", platforms, 2 * _cell(grid, crew.engine))
    if not 0 < tower < len(buildings) // 812:
        return None
    alive, kind, owner, a, b = struct.unpack_from("<HH2xH22xHH", buildings, 812 * tower + 208)
    if alive != 2 or kind not in (77, 78) or owner != crew.player or (a + 3, b + 3) != _translated(crew.engine):
        return None
    if any(struct.unpack_from("<H", platforms, 2 * _cell(grid, xy))[0] != tower for xy in crew.origins):
        return None
    return tower, kind


def mixed_towers(buildings, units):
    """The native mixed-owner controls cover type 41 on a type 77 tower."""
    sites = {(x + 3, y + 3): owner for _, kind, owner, x, y, _ in buildings if kind == 77}
    return tuple(MixedTower((x, y), sites[x, y], player, kind) for kind, player, x, y in units
                 if kind == 41 and (x, y) in sites and 1 <= player <= 8
                 and 1 <= sites[x, y] <= 8 and sites[x, y] != player)


def tower_owners(plans, sections, grid, *, restoring):
    """Only change the temporary editor copy, never the original map or an actor.

    The placement command requires the tower's controller to match the
    new actor. After placement, keep the editor's new global IDs, counters
    and indexes. Undo only this temporary change in the native building
    records. Check the expected owner, site and type in both directions.
    """
    table = bytearray(sections[BUILDINGS])
    touched = set()
    for plan in plans:
        old, new = (plan.player, plan.owner) if restoring else (plan.owner, plan.player)
        identity = tower_identity(Crew(old, plan.engine, ()), sections, grid)
        _need(identity and identity[1] == 77 and identity[0] not in touched,
              "Ambiguous or missing tower for mixed ownership.")
        tower = identity[0]
        touched.add(tower)
        if not restoring:
            _need(len(sections[CELLS]) == 641600 and
                  not struct.unpack_from("<H", sections[CELLS], 2 * _cell(grid, plan.engine))[0],
                  "Tower centre already occupied.")
        struct.pack_into("<H", table, tower * 812 + 214, new)
    return bytes(table)


def _unassigned(table, base):
    # A paused placement does not yet have the same animation state as
    # a ticking engine. Both must have empty local/global IDs and counts.
    return not any(table[base + 788:base + 812]) and not any(table[base + 948:base + 952])


def verify_mixed_towers(plans, before, saved, grid):
    """Require exact existing positions, groups and health, plus only the requested actors."""
    old, previous = _snapshot(before)
    actors, groups = _snapshot(saved)
    table = saved[UNITS]
    _need(previous == groups and old.items() <= actors.items()
          and _health(before[UNITS], old) == _health(table, old)
          and _memberships(before[UNITS], old) == _memberships(table, old),
          "Mixed tower placement changed an existing actor or order.")
    cells = bytearray(before[CELLS])
    added = actors.keys() - old.keys()
    engineer_hosts = {struct.unpack_from("<H", table, n * TARGET + 926)[0]
                      for n, actor in actors.items() if actor[0] == ENGINEER}
    for plan in plans:
        site = Crew(plan.owner, plan.engine, ())
        tower = tower_identity(site, before, grid)
        _need(tower and tower == tower_identity(site, saved, grid), "Mixed tower identity changed.")
        i = _cell(grid, plan.engine)
        n, = struct.unpack_from("<H", saved[CELLS], 2 * i)
        _need(n in added and actors[n][:2] == (plan.kind, plan.player)
              and actors[n][3:] == (_translated(plan.engine), i), "Incorrect mixed tower placement.")
        hp, maximum = _health(table, (n,))[n]
        _need(_unassigned(table, n * TARGET) and n not in engineer_hosts,
              "Unexpected crew reference on mixed tower.")
        _need(hp == maximum > 0 and _matches(table, n * TARGET, {856: 0, 726: 0, 728: 0}),
              "Unexpected mixed tower actor state.")
        struct.pack_into("<H", cells, 2 * i, n)
        added.remove(n)
    _need(not added and cells == saved[CELLS], "Unexpected mixed tower occupancy change.")


def tower_seats(candidates, before, grid, player):
    """Find free placement cells on the existing centre-mounted engine's own tower.

    The editor can merge engineers into a nearby outdoor group. Keep three
    tiles clear of such groups and independently verify memberships after
    placing. On a siege assault the entire garrison now belongs to P2.
    """
    actors, _ = _snapshot(before)
    _need(len(before[PATHS]) == 320800, "Unexpected tower path table size.")
    outside = [a[3] for a in actors.values() if a[:2] == (ENGINEER, player)]
    taken, plans = set(), []
    for crew in candidates:
        x, y = crew.engine
        centre = _cell(grid, crew.engine)
        host, = struct.unpack_from("<H", before[CELLS], 2 * centre)
        identity = tower_identity(crew._replace(player=player), before, grid)
        if not identity or host not in actors or actors[host][:2] != (crew.kind, player):
            continue
        tower, _ = identity
        free = []
        for dx in range(x - 3, x + 4):
            for dy in range(y - 3, y + 4):
                xy = dx, dy
                if xy not in crew.origins and max(abs(dx - x), abs(dy - y)) > 2:
                    continue
                index = _cell(grid, xy)
                if (xy not in taken and before[PATHS][index]
                        and struct.unpack_from("<H", before[PLATFORMS], 2 * index)[0] == tower
                        and not struct.unpack_from("<H", before[CELLS], 2 * index)[0]
                        and all(max(abs(dx + 200 - u), abs(dy + 200 - v)) > 3 for u, v in outside)):
                    free.append(xy)
        if len(free) < 2:
            continue
        # Keep all unblocked original cells, then minimize displacement.
        def cost(pair):
            distances = [(p[0] - q[0]) ** 2 + (p[1] - q[1]) ** 2 for p, q in zip(pair, crew.origins)]
            span = max(abs(a - b) for a, b in zip(*pair))
            return sum(d != 0 for d in distances), sum(distances), span, pair

        pair = min(((p, q) for p in free for q in free if p != q), key=cost)
        taken.update(pair)
        plans.append(crew._replace(player=player, origins=pair))
    return tuple(plans)


def _health(table, actors):
    return {n: struct.unpack_from("<2i", table, n * TARGET + 968) for n in actors}


def _memberships(table, actors):
    # A unit's own leader and group references can drift independently
    # of the group membership masks. Both sides must survive a reload.
    return {n: struct.unpack_from("<2H", table, n * TARGET + 726) for n in actors}


def _references(ids, actors):
    slots = (*ids, *([0] * (4 - len(ids))))
    return (*slots, *(actors[n][2] if n else 0 for n in slots))


def attach(plans, before, placed, grid):
    """Bind only fresh native actors and groups. Existing troops and orders must stay intact."""
    old, previous = _snapshot(before)
    actors, groups = _snapshot(placed)
    health = _health(placed[UNITS], actors)
    affiliations = _memberships(placed[UNITS], actors)
    _need(_memberships(before[UNITS], old).items() <= affiliations.items(),
          "Existing unit changed leader or group during placement.")
    _need(old.items() <= actors.items() and previous.items() <= groups.items()
          and _health(before[UNITS], old).items() <= health.items(), "Existing army, health or orders changed.")
    fresh = actors.keys() - old.keys()
    at = {actors[n][3]: n for n in fresh}
    required = [_translated(p) for crew in plans for p in crew.origins]
    _need(plans and len(fresh) == len(at) == len(required) and set(at) == set(required),
          "Expected exact placements for every new engineer.")
    claimed, indoor = _links(placed[UNITS], TARGET, actors)
    units, cells, orders = (bytearray(placed[k]) for k in SECTIONS)
    added = groups.keys() - previous.keys()
    bindings, memberships = {}, {}
    for crew in plans:
        total = len(crew.origins)
        _need((crew.kind == RAM and crew.player == 1 and total == 4)
              or (crew.kind in TOWER_ENGINES and crew.player in (1, 2) and total == 2),
              "Unsupported engine or crew size.")
        centre = _cell(grid, crew.engine)
        engine, = struct.unpack_from("<H", cells, 2 * centre)
        _need(engine in old and engine not in bindings and not indoor[engine]
              and old[engine][:2] == (crew.kind, crew.player)
              and old[engine][3:] == (_translated(crew.engine), centre), "Expected one matching empty engine.")
        base = engine * TARGET
        for table in (before[UNITS], placed[UNITS]):
            _need(_matches(table, base, EMPTY) and _unassigned(table, base), "Expected an unassigned engine.")
        ids = tuple(at[_translated(p)] for p in crew.origins)
        bindings[engine] = ids
        mask = sum(1 << n for n in ids)
        for n, point in zip(ids, crew.origins):
            offset, cell = n * TARGET, _cell(grid, point)
            _need(actors[n][:2] == (ENGINEER, crew.player) and actors[n][4] == cell
                  and struct.unpack_from("<H", cells, 2 * cell)[0] == n
                  and not claimed[n] and health[n][0] == health[n][1] > 0
                  and _matches(units, offset, OUTSIDE) and not any(units[offset + 926:offset + 932]),
                  "Unexpected outdoor engineer state or cell reference.")
            leader, group = affiliations[n]
            # Separate tower placements can make two groups for one pair. No
            # group may cover two engines or include existing outdoor troops.
            _need(group in added and leader in ids and groups[group][0] & (1 << leader)
                  and not groups[group][0] & ~mask and groups[group][1] == (65535, 1, 0)
                  and [g for g, (members, _) in groups.items() if members & (1 << n)] == [group],
                  "Unexpected crew membership or orders.")
            if crew.kind == RAM:
                _need(leader == min(ids) and groups[group][0] == mask, "Expected one complete ram group.")
            memberships[n] = leader, group
            struct.pack_into("<H", cells, 2 * cell, 0)
            struct.pack_into("<H", units, offset + 926, engine)
            for pos, value in SEATED.items():
                struct.pack_into("<H", units, offset + pos, value)
        for pos, value in MANNED.items():
            struct.pack_into("<H", units, base + pos, value)
        struct.pack_into("<4H4I", units, base + 788, *_references(ids, actors))
        struct.pack_into("<2H", units, base + 948, total, total)
    _need(cells == before[CELLS] and added == {g for _, g in memberships.values()},
          "Unexpected group or ground index change.")
    for group in added:
        _need(len({leader for leader, g in memberships.values() if g == group}) == 1,
              "Conflicting crew group leaders.")
        # Preserve the other orders and the 34 bytes between order fields.
        struct.pack_into("<H", orders, group * GROUP + 1510, ORDERS[0])
        groups[group] = groups[group][0], ORDERS
    receipt = Binding(bindings, affiliations, actors, groups, bytes(cells), health)
    return {UNITS: bytes(units), CELLS: receipt.cells, GROUPS: bytes(orders)}, receipt


def verify(receipt, saved):
    """Reject a changed roster, references, ground index, orders, health or crew state."""
    actors, groups = _snapshot(saved)
    units = saved[UNITS]
    _need(_memberships(units, actors) == receipt.memberships, "Crew save changed a leader or group.")
    _need(actors == receipt.actors and groups == receipt.groups and saved[CELLS] == receipt.cells
          and _health(units, actors) == receipt.health, "Crew save changed the army, orders, health or ground index.")
    claimed, indoor = _links(units, TARGET, actors)
    for engine, ids in receipt.crews.items():
        base = engine * TARGET
        _need(_matches(units, base, MANNED) and indoor[engine] == set(ids)
              and struct.unpack_from("<4H4I", units, base + 788) == _references(ids, actors)
              and struct.unpack_from("<2H", units, base + 948) == (len(ids), len(ids)), "Engine lost its crew.")
        for n in ids:
            offset = n * TARGET
            _need(claimed[n] == 1 and _matches(units, offset, SEATED)
                  and struct.unpack_from("<HI", units, offset + 926) == (engine, 0), "Engineer lost its engine or group.")
