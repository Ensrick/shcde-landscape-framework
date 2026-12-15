"""Recover native wildlife group sizes without changing counters or inventing animals.

A Crusader click creates several animals. A delete stroke removes a whole tile.
Only attempt corrections on maps whose actors are all neutral wildlife
with complete reciprocal group links. Unsupported layouts keep the
normal editor conversion.
"""
from collections import defaultdict
from itertools import combinations
from typing import NamedTuple
import struct

# The editor allocates separate controllers for grazers, predators and
# rabbits. Both titles use controller roles 13, 14 and 15 respectively.
ANIMAL_ROLES = {13: 44, 14: 45, 15: 46}


class Unsupported(ValueError):
    """This herd cannot be reproduced with the verified editor operations."""


def check(condition, reason):
    if not condition:
        raise Unsupported(reason)


class Animal(NamedTuple):
    number: int
    identity: int
    point: tuple
    cell: int


class Herd(NamedTuple):
    kind: int
    number: int
    identity: int
    leader: int
    site: tuple
    members: tuple


def group_link(units, offset):
    """Leader slot, controller slot and controller identity on one unit."""
    return struct.unpack_from("<HH10xI", units, offset + 726)


def target_health(units, offset):
    """Current and maximum health on a Crusader animal."""
    return struct.unpack_from("<ii", units, offset + 968)


def read(units, groups, *, source=False):
    """Return live herds in allocation order, with coordinates in SH1 space.

    SH1 and Crusader use the same offsets here when the four-byte unit table
    prefix is included. Validate both directions of every membership, even
    when several actors share a tile. Group zero and actor zero are reserved.
    """
    stride, row, mask_bytes, shift = (1044, 520, 188, 0) if source else (1168, 1672, 1250, 200)
    check(len(units) == stride * (1500 if source else 10000)
          and len(groups) == row * (500 if source else 4500), "Unknown animal tables.")
    by_group = defaultdict(list)
    live = set()
    identities = set()
    for n in range(1, len(units) // stride):
        at = n * stride
        status, kind = struct.unpack_from("<HH", units, at + 140)
        if not kind:
            continue
        owner, gid, x, y, cell = struct.unpack_from("<BxI40xHH12xI", units, at + 150)
        check(status == 2 and kind in ANIMAL_ROLES.values() and owner == 0 and gid and gid not in identities,
              "Expected only live neutral animals.")
        if not source:
            health, maximum = target_health(units, at)
            check(health == maximum > 0, "Unexpected animal health.")
        leader, number, ref = group_link(units, at)
        check(leader and number and ref, "Unassigned animal.")
        live.add(n)
        identities.add(gid)
        by_group[number].append((kind, leader, ref, Animal(n, gid, (x - shift, y - shift), cell)))
    result = []
    references = set()
    for at in range(0, len(groups), row):
        ref, state, role, leader, count = struct.unpack_from("<I8x2H22x2H", groups, at + 12)
        if state != 2:
            continue
        number = at // row
        mask = int.from_bytes(groups[at + 56:at + 56 + mask_bytes], "little")
        if not role and not mask and not count:
            continue
        orders = 458 if source else 1510
        check(struct.unpack_from("<2H34xH", groups, at + orders) == (0, 0, 0),
              "Non-default animal orders.")
        entries = by_group.pop(number, ())
        kind = ANIMAL_ROLES.get(role)
        check(ref not in references and kind is not None and len(entries) == count > 0 and leader in live
              and all(item[:3] == (kind, leader, ref) for item in entries),
              "Inconsistent herd controller, leader or reference.")
        references.add(ref)
        members = tuple(item[3] for item in entries)
        centre = next((a.point for a in members if a.number == leader), None)
        check(centre and mask == sum(1 << a.number for a in members), "Invalid herd membership.")
        result.append(Herd(kind, number, ref, leader, centre, members))
    check(not by_group and result, "Missing herd groups.")
    return tuple(sorted(result, key=lambda h: h.leader))


class Plan:
    """Match each native group to one source herd before considering a retry."""

    def __init__(self, original, baseline, *, free_build_site=None):
        self.original = original
        self.sites = {}
        owners = defaultdict(set)
        for i, herd in enumerate(original):
            for animal in herd.members:
                owners[herd.kind, animal.point].add(i)
        clicks = defaultdict(list)
        for herd in baseline:
            ids = owners[herd.kind, herd.site]
            check(len(ids) == 1, "Ambiguous herd location.")
            i = next(iter(ids))
            clicks[i].append(herd.site)
            check((herd.kind, herd.site) not in self.sites, "Duplicate animal click.")
            self.sites[herd.kind, herd.site] = i
        # A large grazing herd needs two placements. Keep its two actual sites.
        # A single placement can use the original leader, even if a straggler
        # was much closer to another pack.
        self.targets = []
        for i, herd in enumerate(original):
            sites = clicks[i]
            if free_build_site is not None:
                selected = self.free_build_sites(herd, sites, owners, free_build_site)
                for point in selected:
                    self.sites[herd.kind, point] = i
                self.targets.append(tuple(selected))
                continue
            check(herd.kind in (44, 45), "Rabbit replay requires a free build map.")
            check(len(sites) <= 1 or (herd.kind == 44 and len(sites) == 2),
                  "No verified grouping for these herd sites.")
            if len(sites) < 2:
                # One click can produce at most twelve grazers in the
                # controls. A larger authored group can use its other
                # original site as well as the leader's position.
                split = herd.kind == 44 and len(herd.members) > 12 and herd.site not in sites
                sites = [herd.site, *sites] if split else [herd.site]
                key = herd.kind, herd.site
                check(len(owners[key]) == 1 and self.sites.get(key, i) == i, "Shared herd centre.")
                self.sites[key] = i
            self.targets.append(tuple(sites))
        self.baseline = self.counts(baseline)

    @staticmethod
    def free_build_sites(herd, sites, owners, allowed):
        """Start at the original leader, adding only authored sites in that herd.

        A previous conversion may have over-seeded the area. Measured native
        clicks produced up to 12 grazers or 21 rabbits. More than two rabbit
        clicks are useful on the largest sites, where two maximum rolls would
        otherwise both be needed. Never assume the next click's size.
        """
        count = len(herd.members)
        if herd.kind == 44:
            check(count <= 24, "No measured layout for this grazing herd.")
            needed = 1 if count <= 12 else 2
        else:
            check(herd.kind == 46 and count <= 42, "No measured layout for this rabbit group.")
            needed = 1 if count <= 21 else 2 if count <= 36 else 3
        check(len(owners[herd.kind, herd.site]) == 1 and allowed(herd.site), "Blocked or shared leader site.")
        chosen = [herd.site]
        if needed == 1:
            return chosen
        choices = {a.point for a in herd.members if len(owners[herd.kind, a.point]) == 1
                   and a.point != herd.site and allowed(a.point)}
        check(len(choices) >= needed - 1, "Not enough distinct clear animal sites.")
        while len(chosen) < needed:
            # Prefer proven sites. Separate clicks within the same area so
            # there is room for the followers to leave the leader's tile.
            def rank(point):
                x, y = point
                return point in sites, min((x - p)**2 + (y - q)**2 for p, q in chosen), point
            selected = max(choices, key=rank)
            choices.remove(selected)
            chosen.append(selected)
        return chosen

    def counts(self, herds):
        counts = [0] * len(self.original)
        for herd in herds:
            i = self.sites.get((herd.kind, herd.site))
            check(i is not None, "Native herd has shifted from its assigned site.")
            counts[i] += len(herd.members)
        return tuple(counts)

    def improves(self, counts):
        """Neither regional counts nor totals for either kind may get worse."""
        improved = False
        for kind in ANIMAL_ROLES.values():
            before = after = 0
            for i, herd in enumerate(self.original):
                if herd.kind == kind:
                    old = self.baseline[i] - len(herd.members)
                    new = counts[i] - len(herd.members)
                    if abs(new) > abs(old):
                        return False
                    before += old
                    after += new
                    improved |= abs(new) < abs(old)
            if abs(after) > abs(before):
                return False
        return improved

    def clicks(self, measured):
        """Use an observed sequence of native sizes. Never assume it repeats."""
        result = []
        for kind in ANIMAL_ROLES.values():
            free = [i for i, herd in enumerate(measured) if herd.kind == kind]
            pending = [i for i, herd in enumerate(self.original) if herd.kind == kind]
            if len(free) != sum(len(self.targets[i]) for i in pending):
                # The old click budget may have omitted a whole pack.
                # Measure all its sites before assigning by observed size.
                result.extend((kind, site) for i in pending for site in self.targets[i])
                continue
            assigned = {}
            sizes = {i: len(measured[i].members) for i in free}
            if kind == 46:
                # Protect single-click rabbit sites. A short placement there
                # cannot be offset by a larger second click in the same area.
                def priority(n):
                    wanted = len(self.original[n].members)
                    return -wanted, abs(self.baseline[n] - wanted)

                for i in sorted(pending, key=priority):
                    if len(self.targets[i]) == 1:
                        wanted = len(self.original[i].members)
                        n = min(free, key=lambda j: (sizes[j] < wanted, abs(sizes[j] - wanted)))
                        assigned[n] = self.targets[i][0]
                        free.remove(n)
            for i in pending:
                amount = len(self.targets[i])
                if amount < 2:
                    continue
                wanted = len(self.original[i].members)
                # A choice cannot consume more than 'amount' slots of the
                # same size. Keep only that many from the measured sequence.
                choices = defaultdict(list)
                for n in free:
                    if len(choices[sizes[n]]) < amount:
                        choices[sizes[n]].append(n)
                options = combinations(sorted(n for ns in choices.values() for n in ns), amount)
                # A surplus can be trimmed. A deficit requires another click.
                def distance(slots):
                    delta = sum(sizes[n] for n in slots) - wanted
                    return delta < 0, abs(delta)

                for slot, site in zip(min(options, key=distance), self.targets[i]):
                    assigned[slot] = site
                    free.remove(slot)
            # Match ascending supplies to ascending demands. Among ties,
            # protect sites already exact on the baseline from either an
            # undersized or an oversized replacement.
            singles = defaultdict(list)
            for i in pending:
                if kind != 46 and len(self.targets[i]) == 1:
                    singles[len(self.original[i].members)].append(i)
            available = iter(sorted(free, key=sizes.get))
            for wanted in sorted(singles):
                sites = sorted(singles[wanted], key=lambda i: abs(self.baseline[i] - wanted))
                slots = [next(available) for _ in sites]
                slots.sort(key=lambda n: abs(sizes[n] - wanted))
                for slot, i in zip(slots, sites):
                    assigned[slot] = self.targets[i][0]
            result.extend((kind, assigned[n]) for n in sorted(assigned))
        return tuple(result)

    def trim(self, herds, permitted):
        """Pick whole, unshared tiles without leaders. No partial stack deletion.

        Native deletion is delayed until the next unpaused tick. Decide the
        complete set up front, using the actual occupants rather than just the
        single ID that appears in the ground index.
        """
        by_tile = defaultdict(list)
        by_area = defaultdict(dict)
        counts = self.counts(herds)
        for h in herds:
            for animal in h.members:
                by_tile[animal.point].append((h, animal))
        for point, stack in sorted(by_tile.items()):
            h = stack[0][0]
            if any(group != h or animal.number == h.leader for group, animal in stack):
                continue
            i = self.sites[h.kind, h.site]
            if counts[i] > len(self.original[i].members):
                members = tuple(a for _, a in stack)
                if permitted(point, members):
                    by_area[i][point] = members
        chosen = {}
        for i, choices in by_area.items():
            surplus = counts[i] - len(self.original[i].members)
            # Find the closest attainable reduction without undershooting.
            options = {0: ()}
            for point, members in choices.items():
                for size, sites in list(options.items()):
                    new = size + len(members)
                    if new <= surplus and (new not in options or len(options[new]) > len(sites) + 1):
                        options[new] = sites + (point,)
            chosen.update((point, choices[point]) for point in options[max(options)])
        return chosen


def verify_trim(before, after, tiles, cells_before, cells_after):
    """Compare against an unedited copy after exactly the same editor tick."""
    removed = {a for group in tiles.values() for a in group}
    members = {a for herd in before for a in herd.members}
    removed_ids = {a.number for a in removed}
    check(removed and removed == {a for a in members if a.point in tiles}
          and all(h.leader not in removed_ids for h in before),
          "Removal would touch a leader or a different actor.")
    expected = tuple(h._replace(members=tuple(a for a in h.members if a not in removed)) for h in before)
    check(after == expected, "Unexpected change to another animal or group.")
    cells = bytearray(cells_before)
    for point, stack in tiles.items():
        index = stack[0].cell
        check(0 <= index < len(cells) // 2 and all(a.point == point and a.cell == index for a in stack)
              and struct.unpack_from("<H", cells, index * 2)[0] in {a.number for a in stack},
              "Unexpected animal cell before deletion.")
        struct.pack_into("<H", cells, index * 2, 0)
    check(cells == cells_after, "Unexpected animal occupancy after deletion.")
