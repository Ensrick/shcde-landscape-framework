"""Recover separate authored groups when adjacent troop placements merge.

The editor allocates extra groups on a disposable copy. Only their group
records and the allocator's next identity can cross back. Keep the original
units, their current cells, the game clock, counters and economy.
"""
from collections import defaultdict
from dataclasses import dataclass
import struct

from sh1de_crew_transport import (CELLS, GROUP, GROUP_MIRROR, GROUPS, NEXT_ID, SOURCE, TARGET, UNITS,
                                  _actors, _cell, _health, _need, _snapshot, _translated)
from sh1de_herd_transport import group_link


@dataclass(frozen=True)
class Formation:
    original: int
    parent: int
    kind: int
    player: int
    members: tuple
    orders: tuple
    retain: bool


def assignments(units, groups, kinds):
    """Use the original outdoor placement sequence, including repeated sites.

    Only called after the source's group masks and references have passed
    the independent order audit. Assigned engineers have their own pass.
    """
    result = []
    for n, (kind, _, _, _, _) in _actors(units, SOURCE).items():
        if kind in kinds and not units[n * SOURCE + 856]:
            _, group, _ = group_link(units, n * SOURCE)
            result.append((group, struct.unpack_from("<2H34xH", groups, group * 520 + 458)))
    return tuple(result)


def _check_group(data, groups, group, members, player):
    base = group * GROUP
    table = data[GROUPS]
    mask = sum(1 << n for n in members)
    leader, count = members[0], len(members)
    gid, = struct.unpack_from("<I", table, base + 12)
    _need(group in groups and gid and groups[group][0] == mask
          and struct.unpack_from("<H", table, base + 4)[0] == player
          and struct.unpack_from("<2H", table, base + 50) == (leader, count)
          and struct.unpack_from("<2H", table, base + 1492) == (count // 2, count * 2)
          and struct.unpack_from("<I", table, base + 1568)[0] == leader // 16,
          "Unexpected native formation controller, size, leader or membership.")
    for index, n in enumerate(members, 1):
        _need(group_link(data[UNITS], n * TARGET) == (leader, group, gid)
              and struct.unpack_from("<H", data[UNITS], n * TARGET + 730)[0] == index,
              "Formation has a stale member link or ordinal.")


def partition(before, kinds, authored, deployed):
    """Split only complete groups whose actual roster matches the placement log."""
    actors, groups = _snapshot(before)
    ids = [n for n, a in actors.items() if a[0] in kinds and not before[UNITS][n * TARGET + 856]]
    _need(len(ids) == len(authored) == len(deployed), "Outdoor deployment count changed.")
    parts, parents = defaultdict(dict), {}
    for n, (source, orders), (kind, player, xy) in zip(ids, authored, deployed):
        actor = actors[n]
        _need(actor[:2] == (kind, player) and actor[3] == _translated(xy),
              "Cannot identify an outdoor actor in editor placement order.")
        _, group, _ = group_link(before[UNITS], n * TARGET)
        if not group and kind == 39:
            # The native game creates this controller only after starting play.
            continue
        _need(group in groups and source and parents.setdefault(source, group) == group,
              "An authored group is missing or split across native controllers.")
        parts[group].setdefault((source, kind, player, orders), []).append(n)
    result = []
    for group, children in parts.items():
        if len(children) == 1:
            continue
        _need(len({(k, p) for _, k, p, _ in children}) == 1, "Mixed formation types or owners.")
        members = sorted(n for child in children.values() for n in child)
        _check_group(before, groups, group, members, actors[members[0]][1])
        for (source, kind, player, orders), child in children.items():
            result.append(Formation(source, group, kind, player, tuple(child), orders, members[0] in child))
    return tuple(result)


def placement_sites(plans, before, grid):
    """Independent compact clusters on open cells in the verified mission7 area."""
    actors, _ = _snapshot(before)
    occupied = [(x - 200, y - 200) for _, _, _, (x, y), _ in actors.values()]
    result = []
    for plan in plans:
        if plan.retain:
            continue
        for x in range(155, 239, 8):
            for y in range(165, 245, 8):
                if any(max(abs(x - u), abs(y - v)) < 9 for u, v in occupied):
                    continue
                cells = tuple((x + i % 3, y + i // 3) for i in range(len(plan.members)))
                indices = [_cell(grid, xy) for xy in cells]
                if all(before[3030][j] and struct.unpack_from("<I", before[3003], 4 * j)[0] in (0, 0x8000)
                       and not any(struct.unpack_from("<H", before[k], 2 * j)[0] for k in (CELLS, 3012))
                       for j in indices):
                    result.append((plan, cells))
                    occupied.extend(cells)
                    break
            else:
                continue
            break
        else:
            _need(False, "No separate open cluster for this formation.")
    return result


def _allocated(before, staged, sites):
    old, previous = _snapshot(before)
    actors, groups = _snapshot(staged)
    _need(old.items() <= actors.items() and previous.items() <= groups.items()
          and _health(before[UNITS], old) == _health(staged[UNITS], old)
          and all(group_link(before[UNITS], n * TARGET) == group_link(staged[UNITS], n * TARGET) for n in old),
          "Temporary placement changed an existing actor or group.")
    _need(all(d[GROUP_MIRROR] == d[GROUPS][:1500 * GROUP] and len(d[NEXT_ID]) == 4 for d in (before, staged)),
          "Unexpected native formation tables.")
    fresh = actors.keys() - old.keys()
    slots = {actors[n][3]: n for n in fresh}
    _need(len(slots) == len(fresh) == sum(len(points) for _, points in sites),
          "Temporary placements overlap or are missing.")
    assigned = {}
    for plan, points in sites:
        ids = [slots.get(_translated(xy)) for xy in points]
        _need(all(i in fresh and actors[i][:2] == (plan.kind, plan.player) for i in ids),
              "Wrong formation controller or placement.")
        group = group_link(staged[UNITS], ids[0] * TARGET)[1]
        _need(group not in previous and 0 < group < 1500 and group in groups
              and groups[group][1] == (65535, 1, 0),
              "Unexpected temporary group.")
        _check_group(staged, groups, group, ids, plan.player)
        assigned[plan] = group
    new = set(assigned.values())
    first, = struct.unpack("<I", before[NEXT_ID])
    last, = struct.unpack("<I", staged[NEXT_ID])
    identities = {struct.unpack_from("<I", staged[GROUPS], g * GROUP + 12)[0] for g in new}
    prior_ids = {struct.unpack_from("<I", before[GROUPS], g * GROUP + 12)[0] for g in previous}
    # The counter survives the transaction, so the next allocation must also
    # be safe. The native allocator can leave gaps between successive IDs.
    _need(all(i < first for i in prior_ids) and all(a[2] < first for a in old.values())
          and all(first <= actors[n][2] < last for n in fresh),
          "The native identity counter overlaps a live actor or formation.")
    _need(new == groups.keys() - previous.keys() and len(identities) == len(new) == len(sites)
          and all(first <= i < last for i in identities) and identities.isdisjoint(actors[n][2] for n in fresh),
          "The editor did not allocate independent formation identities.")
    return assigned


def replacements(plans, before, staged, sites):
    """Rebind real members to the new native records. Never copy temporary actors."""
    assigned = _allocated(before, staged, sites)
    units, groups = bytearray(before[UNITS]), bytearray(before[GROUPS])
    for plan in plans:
        group = plan.parent if plan.retain else assigned[plan]
        base = group * GROUP
        if not plan.retain:
            groups[base:base + GROUP] = staged[GROUPS][base:base + GROUP]
        gid, = struct.unpack_from("<I", groups, base + 12)
        leader, count = plan.members[0], len(plan.members)
        struct.pack_into("<2H", groups, base + 50, leader, count)
        mask = sum(1 << n for n in plan.members)
        groups[base + 56:base + 1306] = mask.to_bytes(1250, "little")
        struct.pack_into("<2H", groups, base + 1492, count // 2, 2 * count)
        # The paused editor recomputes the leader's 16-slot block on load.
        struct.pack_into("<I", groups, base + 1568, leader // 16)
        for pos, value in zip((1510, 1512, 1548), plan.orders):
            struct.pack_into("<H", groups, base + pos, value)
        for index, n in enumerate(plan.members, 1):
            struct.pack_into("<3H", units, n * TARGET + 726, leader, group, index)
            struct.pack_into("<I", units, n * TARGET + 740, gid)
    return {UNITS: bytes(units), GROUPS: bytes(groups), GROUP_MIRROR: bytes(groups[:1500 * GROUP]),
            NEXT_ID: staged[NEXT_ID]}
