"""Recover elevated invasion entrances when Crusader chose a different edge.

Both games regenerate arrivals from the signpost. Only terrain is staged.
The editor must derive the requested formation and its navigation itself.
All plan coordinates use the smaller Stronghold diamond.
"""
from dataclasses import dataclass
import struct

import numpy as np

import sh1de_scenario_transport as scenario
from sh1de_tower_access import LAND, Mismatch, SIDES, require


SIGNPOST, SIGNPOSTS, CAPACITY = 52, 1023, 50
COUNT, SLOTS, POINTS = 9808, 10524, 10844
ROCK, EDGE_HEIGHT, STEP = 0x80, 8, 16
POINT = struct.Struct("<4i")


# Section 1023 has sixteen slot and anchor records, but only eight observed
# blocks of fifty landing sites. Another structure begins at byte 17244.
_ROUTE_BLOCKS = 8
BLOCK_END = POINTS + _ROUTE_BLOCKS * CAPACITY * POINT.size
_ROUTE_CELLS = 800 * 802 // 2
_ROUTE_OFFSET = 200
_SEA = 1


def _route_blocks(table, grid, buildings):
    """Return native block order, resolving every slot to a standing post."""
    require(len(table) == 533620, "Unexpected Crusader signpost table.")
    slots = struct.unpack_from("<16I", table, SLOTS)
    posts = {slot: row for slot, row in buildings.items() if row[0] == SIGNPOST}
    n = len(posts)
    require(n <= _ROUTE_BLOCKS and all(slots[:n]) and not any(slots[n:]) and set(slots[:n]) == set(posts),
            "Unsupported, missing or repeated signpost slot.")
    anchors = SLOTS + 16 * 4
    stride = CAPACITY * POINT.size
    require(not any(table[anchors + n * POINT.size:POINTS])
            and not any(table[POINTS + n * stride:BLOCK_END]),
            "Unexpected inactive signpost data.")

    def resolve(record):
        a, b, cell, reserved = record
        i = grid.cell(a - _ROUTE_OFFSET, b - _ROUTE_OFFSET)
        require(not reserved and i >= 0 and grid.active[i] and cell == grid.target[i],
                "Invalid signpost coordinates, cell or reserved field.")
        return i

    blocks = []
    last_count = 0
    for j, slot in enumerate(slots[:n]):
        _, owner, x, y, _ = posts[slot]
        post = grid.cell(x, y)
        require(post >= 0 and grid.active[post], "Signpost outside active map.")
        anchor = POINT.unpack_from(table, anchors + j * POINT.size)
        begin = POINTS + j * stride
        sites = []
        for row, record in enumerate(POINT.iter_unpack(table[begin:begin + stride])):
            if any(record):
                require(row == len(sites), "Gap in arrival block.")
                sites.append(resolve(record))
        require(len(sites) == len(set(sites)), "Repeated site in arrival block.")
        # A post without a landing can have the engine's packed (0, 0)
        # sentinel. It cannot claim sites belonging to a different post.
        if anchor == (0, 0, -399, 0) and not sites:
            start = None
        else:
            start = resolve(anchor)
            delta = (anchor[0] - _ROUTE_OFFSET - x, anchor[1] - _ROUTE_OFFSET - y)
            require(delta in ((0, 2), (-1, 1), (-1, 0)), "Unverified signpost anchor offset.")
        blocks.append((slot, owner, post, start, sites))
        last_count = len(sites)

    # The editor leaves only the LAST block's length in this field. Previous
    # blocks can contain different numbers of sites, including none.
    count, = struct.unpack_from("<I", table, COUNT)
    require(count == last_count, "Last arrival block count differs.")
    return blocks


def _connected_sites(grid, start, sites, walkable, regions, paths):
    """Walk only reciprocal links inside the anchor's active, passable region."""
    if start is None or not walkable[start]:
        return []
    pending = {i for i in sites if walkable[i] and regions[i] == regions[start]}
    seen = {start}
    queue = [start]
    for i in queue:
        if not pending:
            break
        x, y = grid.xy[i]
        links = int(paths[i])
        for side, (dx, dy) in enumerate(SIDES):
            if not links & (1 << side):
                continue
            neighbor = grid.cell(x + dx, y + dy)
            if (neighbor < 0 or neighbor in seen or not walkable[neighbor]
                    or regions[neighbor] != regions[start]
                    or not int(paths[neighbor]) & (1 << ((side + 4) % 8))):
                continue
            seen.add(neighbor)
            queue.append(neighbor)
            pending.discard(neighbor)
            # A site can coincide with its anchor. Even then require an exit.
            if i == start:
                pending.discard(start)
    return [i for i in sites if i in seen] if len(seen) > 1 else []


def inspect_routes(sections, grid, buildings):
    """Audit a saved Crusader map. Coordinates in the result use the SH1 grid.

    The total counts usable post/site pairs. Two posts may share sites.
    Invalid metadata rejects the whole table. A valid but disconnected
    block contributes zero. This does not establish which post a wave uses.
    """
    try:
        blocks = _route_blocks(sections.get(SIGNPOSTS, b""), grid, buildings)

        def layer(tag, dtype):
            raw = sections.get(tag, b"")
            require(len(raw) == _ROUTE_CELLS * np.dtype(dtype).itemsize, f"Invalid route layer {tag}.")
            return np.frombuffer(raw, dtype)[grid.target]

        logic, regions, paths = layer(3003, "<u4"), layer(3021, "<u2"), layer(3030, "u1")
    except Mismatch as error:
        return {"usable": 0, "posts": [], "reason": str(error)}

    walkable = grid.active & ((logic & (ROCK | _SEA)) == 0) & (regions != 0) & (paths != 0)
    posts = []
    for slot, owner, post, start, sites in blocks:
        usable = _connected_sites(grid, start, sites, walkable, regions, paths)
        posts.append({"slot": int(slot), "owner": int(owner), "post": grid.xy[post].tolist(),
                      "anchor": grid.xy[start].tolist() if start is not None else None,
                      "region": int(regions[start]) if start is not None else 0,
                      "count": len(sites), "usable": len(usable), "sites": grid.xy[usable].tolist()})
    return {"usable": sum(post["usable"] for post in posts), "posts": posts, "reason": ""}


def wave_width(sections):
    """Budget a landing place per eight of each kind in the largest wave.

    Keep the equipment slots in the budget. Spawned units can share a
    cell, and the equipment does not necessarily appear on the first tick.
    Restrict the trial to plain invasions using the map's own signpost.
    """
    count, = struct.unpack("<I", sections[scenario.EVENT_COUNT])
    records = sections[scenario.EVENT_RECORDS]
    if count > scenario.EVENT_CAPACITY or len(records) != scenario.EVENT_CAPACITY * scenario.TARGET_STRIDE:
        return 0
    width = 0
    for index in range(0, count * scenario.TARGET_STRIDE, scenario.TARGET_STRIDE):
        if struct.unpack_from("<I", records, index + 8)[0] != scenario.INVASION:
            continue
        total, *sizes = struct.unpack_from("<34I", records, index + 16)
        point, _, _, origin, marker = struct.unpack_from("<5I", records, index + 152)
        if not total or sum(sizes) != total or point or marker or origin:
            return 0
        width = max(width, sum((size + 7) // 8 for size in sizes))
    return width if width <= CAPACITY else 0


@dataclass(frozen=True)
class Front:
    post: tuple
    points: tuple


@dataclass(frozen=True)
class SiegeFront:
    post: tuple
    arrivals: tuple
    marker: tuple

    @property
    def points(self):
        # A marker and post can share an approach. Lower each tile once.
        return tuple(dict.fromkeys(self.arrivals + self.marker))


def siege_front(grid, size, buildings, raw, markers):
    """Read the two observed SH1 siege layouts on the negative x-y edge.

    Only the first marker can participate here. Unlike an ordinary
    invasion its own list of landing sites can extend beyond the post's.
    """
    posts = [row for row in buildings if row[1] == SIGNPOST]
    if len(posts) != 1 or size != 400 or len(raw) != 19752 or len(markers) != 66844:
        return None
    slot, _, owner, x, y, _ = posts[0]
    anchor = grid.cell(x, y + 2)
    if (owner != 1 or slot <= 0 or anchor < 0 or not grid.active[anchor]
            or struct.unpack_from("<16I", raw, 10472) != (slot,) + (0,) * 15
            or POINT.unpack_from(raw, 10536) != (x, y + 2, anchor, 0)
            or any(raw[10552:10792]) or any(raw[11592:17192])
            or struct.unpack_from("<I", raw, 9768)[0] != CAPACITY):
        return None

    def block(data, offset):
        sites = []
        for a, b, i, spare in POINT.iter_unpack(data[offset:offset + CAPACITY * POINT.size]):
            if spare or i < 0 or grid.cell(a, b) != i or not grid.active[i] or b - a != size // 2 - 2:
                return ()
            sites.append((a, b))
        return tuple(sites) if len(set(sites)) == CAPACITY else ()

    sites = block(raw, 10792)
    if not sites or any(markers[POINT.size:scenario.MARKER_BYTES]) or any(markers[960:8160]):
        return None
    count, = struct.unpack_from("<I", markers, 11360)
    marker = ()
    if any(markers[:POINT.size]):
        a, b, cell, active = POINT.unpack_from(markers)
        marker = block(markers, scenario.MARKER_BYTES)
        if (count != CAPACITY or active != 1 or cell < 0 or grid.cell(a, b) != cell
                or not grid.active[cell] or not set(marker).intersection(sites)):
            return None
    elif count or any(markers[scenario.MARKER_BYTES:960]):
        return None
    return SiegeFront((x, y), sites, marker)


def siege_grade(front, source, saved):
    """Limit the grade to one walkable step per tile, including diagonals.

    Start with the finished map. Repeating placement on a slope can
    remove trees and change unit IDs, groups and already painted cells.
    """
    grid, changes = saved.grid, {}
    for x, y in front.points:
        edge = grid.cell(x, y)
        require(source.path[edge] and not saved.path[edge] and saved.logic[edge] == ROCK,
                "Expected a blocked source landing at the cliff.")
        for dx in range(-7, 8):
            for dy in range(-7, dx + 1):
                i = grid.cell(x + dx, y + dy)
                limit = EDGE_HEIGHT + STEP * (1 + max(abs(dx), abs(dy)))
                if i < 0 or not grid.active[i] or saved.height[i] <= limit:
                    continue
                require(saved.height[i] <= 130 and
                        saved.height[i] == saved.ground[i] == source.height[i] == source.ground[i],
                        "Unsupported siege approach height.")
                for board in (source, saved):
                    require(not board.building[i] and not board.unit[i] and i not in board.occupants
                            and not (int(board.logic[i]) & ~(LAND | ROCK | 0x3000)),
                            "Approach overlaps a structure, unit or unsupported terrain.")
                changes[i] = min(changes.get(i, limit), limit)
        require(changes.get(edge) == EDGE_HEIGHT + STEP, "Unsupported landing height.")
    return changes


def verify_siege_grade(front, changes, original, saved, before, after):
    """Retain every walking link, allow reciprocal access only at the new sites."""
    grid = saved.grid
    sites = {grid.cell(*xy) for xy in front.points}
    targets = set(grid.target[list(sites)])
    vicinity = set(changes)
    for i in changes:
        vicinity.update(j for _, j in saved.neighbors(i))
    local = set(grid.target[list(vicinity)])

    def delta(tag, dtype):
        a, b = (np.frombuffer(data[tag], dtype) for data in (before, after))
        moved = set(np.flatnonzero(a != b))
        require(moved <= local, f"Unrelated terrain change in section {tag}.")
        return a, b, moved

    for tag in (3005, 3045):
        _, b, moved = delta(tag, "u1")
        require(moved == set(grid.target[list(changes)]) and
                all(b[grid.target[i]] == h for i, h in changes.items()), "Unexpected ramp height.")
    _, faces, moved = delta(3006, "u1")
    require(all(faces[j] <= 16 or faces[j] in range(32, 113, 16) for j in moved),
            "Unexpected siege cliff shape.")
    a, b, moved = delta(3007, "<u2")
    require(all(not ((int(a[j]) | int(b[j])) & ~0x813) for j in moved), "Unexpected slope flags.")
    a, b, moved = delta(3003, "<u4")
    require(targets <= moved and all((a[j] == ROCK and b[j] == 0) if j in targets else
            (a[j] in (LAND, LAND | 0x2000, LAND | 0x3000) and b[j] == int(a[j]) - LAND)
            for j in moved), "Unexpected ground change on the approach.")
    a, b, moved = delta(3021, "<u2")
    start = grid.cell(front.post[0], front.post[1] + 2)
    anchor = grid.target[start]
    require(moved == targets and a[anchor] and all(a[j] == 0 and b[j] == a[anchor] for j in moved),
            "Landing outside the signpost region.")
    regions = b[grid.target]
    walkable = grid.active & ((saved.logic & (ROCK | _SEA)) == 0) & (regions != 0) & (saved.path != 0)
    require(len(_connected_sites(grid, start, sites, walkable, regions, saved.path)) == len(sites),
            "Missing route to a signpost or marker landing site.")
    a, b, moved = delta(3030, "u1")
    require(not (a & ~b).any() and set(np.flatnonzero((a == 0) & (b != 0))) == targets,
            "The approach closed a path or opened unrelated ground.")
    for i in vicinity:
        if grid.target[i] not in moved:
            continue
        links = saved.links(i)
        gained = int(saved.path[i]) ^ int(original.path[i])
        allowed = sum(1 << side for side, j in saved.neighbors(i)
                      if (i in sites or j in sites) and j in links and walkable[i] and walkable[j]
                      and regions[i] == regions[j])
        require(not gained & ~allowed, "Unrelated or one-way approach link.")


def verify_siege_marker(front, before, after, grid, offset):
    """Only the engine's derived landing list and count may change."""
    if not front.marker:
        require(before == after, "Map markers changed.")
        return
    expected = bytearray(before)
    require(len(before) == len(after) == 1705012 and not any(before[160:960]) and not any(before[11360:11364]),
            "Unexpected marker table.")
    for n, (x, y) in enumerate(front.marker):
        POINT.pack_into(expected, 160 + n * POINT.size, x + offset, y + offset, grid.target[grid.cell(x, y)], 0)
    struct.pack_into("<I", expected, 11360, CAPACITY)
    require(expected == after, "The editor changed the marker or its formation.")


def source_front(grid, size, buildings, raw, width):
    """Read one live extended signpost. The legacy copy can contain stale coordinates."""
    if not 0 < width <= CAPACITY or len(raw) != 19752:
        return None
    posts = [row for row in buildings if row[1] == SIGNPOST]
    if len(posts) != 1:
        return None
    slot, _, owner, x, y, _ = posts[0]
    count, = struct.unpack_from("<I", raw, 9768)
    anchor = grid.cell(x, y + 2)
    if (not width <= count <= CAPACITY or slot <= 0 or owner != 1 or anchor < 0 or not grid.active[anchor]
            or struct.unpack_from("<16I", raw, 10472) != (slot,) + (0,) * 15
            or POINT.unpack_from(raw, 10536) != (x, y + 2, anchor, 0) or any(raw[10552:10792])):
        return None
    points = []
    for i in range(count):
        a, b, j, reserved = POINT.unpack_from(raw, 10792 + i * POINT.size)
        if j < 0 or grid.cell(a, b) != j or not grid.active[j] or reserved:
            return None
        points.append((a, b))
    if len(set(points)) != count:
        return None
    front = points[:width]
    # Only this orientation has paired height, route and spawn controls.
    xs = [a for a, _ in front]
    if max(xs) - min(xs) + 1 != width or any(a - b != size // 2 - 2 for a, b in front):
        return None
    return Front((x, y), tuple(front))


def target_points(front, grid, table, buildings, offset):
    """Validate the live Crusader slot and anchor independently of source order."""
    require(len(table) == 533620, "Unexpected Crusader signpost table.")
    posts = [(n, row) for n, row in buildings.items() if row[0] == SIGNPOST]
    require(len(posts) == 1, "Expected a single native signpost.")
    slot, (_, owner, x, y, _) = posts[0]
    require((x, y) == front.post and owner == 1 and slot > 0
            and struct.unpack_from("<16I", table, SLOTS) == (slot,) + (0,) * 15,
            "Signpost owner, slot or location differs.")
    anchor = grid.cell(x, y + 2)
    require(anchor >= 0 and not any(table[SLOTS + 64 + POINT.size:POINTS]) and POINT.unpack_from(table, SLOTS + 64)
            == (x + offset, y + 2 + offset, grid.target[anchor], 0), "Signpost anchor differs.")
    count, = struct.unpack_from("<I", table, COUNT)
    require(0 < count <= CAPACITY, "Invalid Crusader arrival count.")
    points = []
    for i in range(count):
        a, b, cell, reserved = POINT.unpack_from(table, POINTS + i * POINT.size)
        xy = (a - offset, b - offset)
        j = grid.cell(*xy)
        require(not reserved and j >= 0 and grid.active[j] and grid.target[j] == cell, "Invalid arrival site.")
        points.append(xy)
    require(len(set(points)) == count, "Repeated arrival site.")
    return tuple(points)


def slope(front, source, saved):
    """Find a local height cap, retaining the authored height wherever it fits.

    Crusader treats drops over 16 toward the height-8 boundary as rock.
    Across the strip, a diagonal step can traverse two contour lines.
    Along its ends, taper in both axes to keep neighboring paths open.
    Only a paired native reload can decide whether the result is safe.
    """
    grid = source.grid
    changes = {}
    for x, y in front.points:
        edge = grid.cell(x, y)
        if not (source.path[edge] and source.logic[edge] == 0 and
                not saved.path[edge] and saved.logic[edge] == ROCK):
            return {}
        # The demonstrated footprint covers ground up to height 80.
        # Any unsupported steeper transition must fail the paired path check.
        for dx in range(-3, 4):
            for dy in range(dx, 4):
                depth = dy - dx
                steps = max(abs(dx), abs(dy), 1 + depth // 2 if depth else 0)
                ceiling = EDGE_HEIGHT + STEP * (steps + 1)
                i = grid.cell(x + dx, y + dy)
                if i < 0 or not grid.active[i] or source.height[i] <= ceiling:
                    continue
                if (source.height[i] > 80 or source.logic[i] not in (0, LAND) or saved.logic[i] not in (0, LAND, ROCK)
                        or not source.path[i] or not source.empty(i) or not saved.empty(i)
                        or not source.ground[i] == source.height[i] == saved.ground[i] == saved.height[i]):
                    return {}
                changes[i] = min(changes.get(i, ceiling), ceiling)
        if changes.get(edge) != EDGE_HEIGHT + STEP:
            return {}
    return changes


def stage(front, grid, changes, sections):
    """Keep existing cliff rocks beside the new strip until the engine rebuilds paths."""
    records = {k: bytearray(sections[k]) for k in (3003, 3005, 3006, 3045)}
    for i, height in changes.items():
        j = grid.target[i]
        records[3005][j] = records[3045][j] = height
        records[3006][j] = 0
    for xy in front.points:
        j = grid.target[grid.cell(*xy)]
        struct.pack_into("<I", records[3003], 4 * j, 0)
    return {k: bytes(v) for k, v in records.items()}


def verify_terrain(front, changes, source, saved, before, after):
    """Check every path byte. New links must touch the restored edge and exist in SH1."""
    grid = source.grid
    entries = {grid.cell(*xy) for xy in front.points}
    sites = set(grid.target[list(entries)])
    vicinity = set(changes)
    for i in changes:
        vicinity.update(j for _, j in source.neighbors(i))
    nearby = set(grid.target[list(vicinity)])

    def delta(tag, dtype):
        a, b = (np.frombuffer(data[tag], dtype) for data in (before, after))
        changed = set(np.flatnonzero(a != b))
        require(changed <= nearby, "Terrain changed beyond the arrival slope.")
        return a, b, changed

    for tag in (3005, 3045):
        _, heights, moved = delta(tag, "u1")
        require(moved == set(grid.target[list(changes)]) and
                all(heights[grid.target[i]] == h for i, h in changes.items()), "Arrival heights changed.")
    # The editor recalculates cliff faces on both sides of a grade.
    # Reject unobserved output shapes and changes beneath other placements.
    _, faces, cliffs = delta(3006, "u1")
    require(all(faces[j] <= 16 or faces[j] in (32, 48, 64) for j in cliffs), "Unexpected cliff shape.")
    flags, updated, slopes = delta(3007, "<u2")
    require(all(updated[j] in (0, 1, 16, 17, 18, 2049) and not (int(flags[j]) & ~0x813)
                for j in slopes), "Unexpected secondary terrain flags.")
    logic, terrain, moved = delta(3003, "<u4")
    touched = cliffs | slopes | moved
    for i in vicinity:
        j = grid.target[i]
        if j in touched:
            require(source.empty(i) and saved.empty(i) and source.logic[i] in (0, LAND, 0x2000)
                    and logic[j] in (0, LAND, ROCK, 0x2000), "Slope changed occupied ground.")
    require(sites <= moved and all(terrain[j] == 0 and logic[j] == (ROCK if j in sites else LAND)
                                  for j in moved), "Unrelated change to ground or rocks.")
    region, final, moved = delta(3021, "<u2")
    anchor = grid.target[grid.cell(front.post[0], front.post[1] + 2)]
    require(moved == sites and region[anchor] and all(region[j] == 0 and final[j] == region[anchor]
                                                     for j in sites), "Arrival region mismatch.")
    old, paths, moved = delta(3030, "u1")
    require(not (old & ~paths).any() and set(np.flatnonzero((old == 0) & (paths != 0))) == sites,
            "Arrival slope closed a path or opened unrelated ground.")
    for i in vicinity:
        j = grid.target[i]
        if j not in moved:
            continue
        gained = int(paths[j]) ^ int(old[j])
        allowed = 0
        for side, neighbor in source.neighbors(i):
            reverse = 1 << ((side + 4) % 8)
            if ((i in entries or neighbor in entries) and int(source.path[neighbor]) & reverse
                    and int(paths[grid.target[neighbor]]) & reverse):
                allowed |= 1 << side
        require(gained & allowed & int(source.path[i]) == gained, "Unexpected arrival link.")

    # A region ID alone cannot prove that the strip has an inland exit.
    # Trace reciprocal links from the signpost, stopping once all sites join.
    wave = {grid.cell(front.post[0], front.post[1] + 2)}
    seen = set()
    while wave and not entries <= seen:
        seen.update(wave)
        wave = {j for i in wave for j in saved.links(i)} - seen
    require(entries <= seen, "No walking route between arrival tiles and signpost.")


def verify_table(front, baseline, candidate, points, *, ordered=True):
    if ordered:
        require(points[:len(front.points)] == front.points, "The native formation differs from the source.")
    else:
        require(set(points) == set(front.arrivals), "The original landing sites were not restored.")
    stop = POINTS + CAPACITY * POINT.size
    require(baseline[:COUNT] == candidate[:COUNT] and baseline[COUNT + 4:POINTS] == candidate[COUNT + 4:POINTS]
            and baseline[stop:] == candidate[stop:], "Other signpost data changed.")
