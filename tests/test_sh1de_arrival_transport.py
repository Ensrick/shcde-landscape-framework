"""Synthetic SH1 signpost records and Crusader timeline rows. No native editor required."""

from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_scenario_transport as scenario
try:
    import numpy as np
    import sh1de_arrival_transport as arrivals
    import sh1de_convert_map as c
    import sh1de_tower_access as access
except ImportError as error:
    if error.name != "numpy":
        raise
    np = None


def invasion(*sizes):
    row = bytearray(scenario.TARGET_STRIDE)
    struct.pack_into("<5i", row, 0, 2, 1100, scenario.INVASION, 0, sum(sizes))
    struct.pack_into(f"<{len(sizes)}i", row, 20, *sizes)
    struct.pack_into("<i", row, 156, 1100)
    return row


def sections(*rows):
    return {1062: struct.pack("<i", len(rows)),
            1063: b"".join(rows).ljust(scenario.EVENT_CAPACITY * scenario.TARGET_STRIDE, b"\0")}


@unittest.skipIf(np is None, "The map converter needs numpy.")
class ArrivalTransport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.grid = c.Grid(200)

    def test_width_rounds_up_per_troop_kind_then_takes_the_largest_wave(self):
        # An event's action shares offset 20 with the first troop count.
        reward = struct.pack("<6i", 2, 1100, scenario.EVENT, 0, 23, 23).ljust(scenario.TARGET_STRIDE, b"\0")
        self.assertEqual(arrivals.wave_width(sections(reward)), 0)
        events = sections(invasion(24), reward, invasion(9, 0, 8, 1), invasion(8))
        self.assertEqual(arrivals.wave_width(events), 4)
        self.assertEqual(arrivals.wave_width(sections(invasion(400))), 50)

    def test_dated_reserve_invasion_includes_equipment_but_ignores_inactive_rows(self):
        row = invasion(50, 0, 70, 0, 0, 0, 0, 0, 16, 3, 0, 0, 0, 4)
        struct.pack_into("<i", row, 4, 1500)
        struct.pack_into("<i", row, 156, 1500)
        timeline = sections(row, invasion(400))
        timeline[1062] = struct.pack("<i", 1)
        self.assertEqual(arrivals.wave_width(timeline), 20)

    def test_one_unsupported_wave_disqualifies_the_whole_plan(self):
        for field in (16, 152, 164, 168):
            with self.subTest(field=field):
                row = invasion(8, 1)
                struct.pack_into("<i", row, field, 1)
                self.assertEqual(arrivals.wave_width(sections(invasion(8), row)), 0)
        for row in (invasion(0), invasion(10, -1), invasion(400, 1)):
            self.assertEqual(arrivals.wave_width(sections(invasion(8), row)), 0)
        valid = sections(invasion(8))
        self.assertEqual(arrivals.wave_width({**valid, 1062: struct.pack("<i", 201)}), 0)
        self.assertEqual(arrivals.wave_width({**valid, 1063: valid[1063][:-1]}), 0)

    post = (252, 167)
    buildings = [(1, 39, 0, 200, 201, 24), (2, 52, 1, *post, 0)]
    points = ((254, 156), (255, 157), (253, 155), (252, 154), (256, 158))

    def write_point(self, data, at, x, y):
        struct.pack_into("<4i", data, at, x, y, self.grid.cell(x, y), 0)

    def signpost(self, points=None):
        points = self.points if points is None else points
        data = bytearray(19752)
        struct.pack_into("<i", data, 9768, len(points))
        struct.pack_into("<i", data, 10472, 2)
        self.write_point(data, 10536, self.post[0], self.post[1] + 2)
        for index, (x, y) in enumerate(points):
            self.write_point(data, 10792 + 16 * index, x, y)
        return data

    def front(self, raw, width=4, buildings=None):
        return arrivals.source_front(self.grid, 200, self.buildings if buildings is None else buildings,
                                     bytes(raw), width)

    def test_front_preserves_native_order_and_uses_the_live_anchor(self):
        data = self.signpost()
        # The legacy single-post array can still describe a different map.
        self.write_point(data, 8952, 82, 230)
        self.write_point(data, 9752, 82, 202)
        front = self.front(data)
        self.assertEqual((front.post, front.points), (self.post, self.points[:4]))
        with self.assertRaises(AttributeError):
            front.points = ()

    def test_reject_inactive_stale_or_ambiguous_post_slots(self):
        for buildings in ([], [(2, 52, 2, *self.post, 0)], [*self.buildings, (7, 52, 1, 197, 124, 0)]):
            self.assertIsNone(self.front(self.signpost(), buildings=buildings))
        for offset, value in ((10472, 1), (10472, 22), (10476, 2), (10532, 22)):
            with self.subTest(offset=offset, value=value):
                data = self.signpost()
                struct.pack_into("<i", data, offset, value)
                self.assertIsNone(self.front(data))
        for offset in (10536, 10552):
            with self.subTest(anchor=offset):
                data = self.signpost()
                self.write_point(data, offset, 197, 126)
                self.assertIsNone(self.front(data))

    def test_reject_incomplete_or_over_capacity_sequences(self):
        for count in (0, -1, 3, 51):
            data = self.signpost()
            struct.pack_into("<i", data, 9768, count)
            self.assertIsNone(self.front(data))
        for width in (0, 6, 51):
            self.assertIsNone(self.front(self.signpost(), width))
        self.assertIsNone(self.front(self.signpost()[:10472]))

    def test_reject_invalid_or_disconnected_arrival_positions(self):
        self.assertIsNone(self.front(self.signpost([(305, 207)]), width=1))
        self.assertIsNone(self.front(self.signpost((*self.points[:4], self.points[1]))))
        # The second case leaves a gap that the next row outside the wave would fill.
        for point in ((252, 245), (251, 153)):
            with self.subTest(point=point):
                self.assertIsNone(self.front(self.signpost((*self.points[:3], point, self.points[3]))))
        for offset in (10536, 10792):
            for field in (8, 12):
                data = self.signpost()
                data[offset + field] ^= 1
                self.assertIsNone(self.front(data))

    def target_table(self, points):
        data = bytearray(533620)
        struct.pack_into("<i", data, 9808, len(points))
        struct.pack_into("<i", data, 10524, 10)

        def point(offset, x, y):
            cell = self.grid.target[self.grid.cell(x, y)]
            struct.pack_into("<4i", data, offset, x + 200, y + 200, cell, 0)

        point(10588, self.post[0], self.post[1] + 2)
        for n, xy in enumerate(points):
            point(10844 + 16 * n, *xy)
        return data

    def route_data(self):
        table = self.target_table(((254, 169),))
        buildings = {10: (52, 1, *self.post, 0)}
        count = len(c.diamond(800))
        layers = {1023: table, 3003: bytearray(count * 4), 3021: bytearray(count * 2), 3030: bytearray(count)}
        cells = [self.grid.target[self.grid.cell(x, 169)] for x in (252, 253, 254)]
        for i, bits in zip(cells, (4, 68, 64)):
            layers[3030][i] = bits
            struct.pack_into("<H", layers[3021], i * 2, 11)
        return layers, cells, buildings

    def test_sites_need_a_reciprocal_passable_route_within_the_anchor_region(self):
        data, (start, middle, end), buildings = self.route_data()

        def read():
            return arrivals.inspect_routes(data, self.grid, buildings)

        self.assertEqual(read()["posts"][0]["sites"], [[254, 169]])
        for tag, i, fmt, value in ((3030, middle, "B", 4), (3030, start, "B", 0), (3030, end, "B", 1),
                                   (3021, middle, "H", 23), (3021, end, "H", 0),
                                   (3003, middle, "I", c.ROCKY), (3003, end, "I", c.SEA)):
            layer = data[tag].copy()
            struct.pack_into("<" + fmt, data[tag], i * struct.calcsize(fmt), value)
            with self.subTest(tag=tag, cell=i, value=value):
                self.assertEqual(read()["usable"], 0)
            data[tag] = layer

    def test_each_post_owns_its_block_even_if_first_or_last_is_empty(self):
        data, _, buildings = self.route_data()
        buildings[11] = (52, 1, 200, 200, 0)
        table = data[1023]
        struct.pack_into("<2I", table, 10524, 10, 11)
        struct.pack_into("<4i", table, 10604, 0, 0, -399, 0)
        struct.pack_into("<I", table, 9808, 0)
        # This next structure is not an extra signpost.
        table[17244] = 1
        result = arrivals.inspect_routes(data, self.grid, buildings)
        self.assertEqual([p["usable"] for p in result["posts"]], [1, 0])
        struct.pack_into("<2I", table, 10524, 11, 10)
        table[10588:10620] = table[10604:10620] + table[10588:10604]
        table[11644:11660], table[10844:10860] = table[10844:10860], bytes(16)
        struct.pack_into("<I", table, 9808, 1)
        result = arrivals.inspect_routes(data, self.grid, buildings)
        self.assertEqual([p["usable"] for p in result["posts"]], [0, 1])
        for offset in (9808, 10528, 10612, 11652, 11656, 11678):
            corrupted = table.copy()
            corrupted[offset] ^= 1
            result = arrivals.inspect_routes({**data, 1023: corrupted}, self.grid, buildings)
            with self.subTest(offset=offset):
                self.assertEqual(result["usable"], 0)
                self.assertTrue(result["reason"])

    def test_siege_uses_live_post_and_exact_derived_marker_list(self):
        grid = c.Grid(400)
        buildings = [(32, 52, 1, 67, 211, 0)]
        raw, markers = bytearray(19752), bytearray(66844)
        struct.pack_into("<i", raw, 9768, 50)
        struct.pack_into("<i", raw, 10472, 32)
        struct.pack_into("<4i", raw, 10536, 67, 213, grid.cell(67, 213), 0)
        struct.pack_into("<4i", markers, 0, 79, 249, grid.cell(79, 249), 1)
        struct.pack_into("<i", markers, 11360, 50)
        for table, start, x in ((raw, 10792, 61), (markers, 160, 79)):
            for i in range(50):
                u, v = x - i, x - i + 198
                struct.pack_into("<4i", table, start + 16 * i, u, v, grid.cell(u, v), 0)
        front = arrivals.siege_front(grid, 400, buildings, raw, markers)
        self.assertEqual(len(front.points), 68)
        for table, offset in ((raw, 10472), (raw, 10536), (raw, 10792), (markers, 11360), (markers, 160)):
            table[offset] ^= 1
            self.assertIsNone(arrivals.siege_front(grid, 400, buildings, raw, markers))
            table[offset] ^= 1
        before = bytearray(1705012)
        struct.pack_into("<4i", before, 0, 279, 449, grid.target[grid.cell(79, 249)], 1)
        after = before.copy()
        struct.pack_into("<i", after, 11360, 50)
        for i, (x, y) in enumerate(front.marker):
            struct.pack_into("<4i", after, 160 + 16 * i, x + 200, y + 200, grid.target[grid.cell(x, y)], 0)
        arrivals.verify_siege_marker(front, before, after, grid, 200)
        for offset in (0, 160, 180, 960, 11360, 11364, len(after) - 1):
            after[offset] ^= 1
            with self.subTest(offset=offset), self.assertRaises(access.Mismatch):
                arrivals.verify_siege_marker(front, before, after, grid, 200)
            after[offset] ^= 1

    def test_target_uses_its_own_slot_projection_and_the_ordered_source_prefix(self):
        front = self.front(self.signpost())
        buildings = {10: (52, 1, *self.post, 0)}

        def read(table):
            return arrivals.target_points(front, self.grid, table, buildings, 200)

        before = self.target_table(((264, 233),))
        after = self.target_table(self.points)
        self.assertEqual(read(after), self.points)
        arrivals.verify_table(front, before, after, read(after))
        for points in (self.points[::-1], self.points[:3]):
            table = self.target_table(points)
            with self.assertRaises(access.Mismatch):
                arrivals.verify_table(front, before, table, read(table))
        for offset in (0, 9804, 9812, 10844 + 16 * 50):
            table = after.copy()
            table[offset] ^= 1
            with self.subTest(offset=offset), self.assertRaises(access.Mismatch):
                arrivals.verify_table(front, before, table, read(table))
        for offset, value in ((9808, 51), (10524, 2), (10588, 451), (10596, 1), (10852, 1), (10856, 1)):
            table = after.copy()
            struct.pack_into("<i", table, offset, value)
            with self.subTest(offset=offset), self.assertRaises(access.Mismatch):
                read(table)
        for invalid in (after[:-1], self.target_table(()), self.target_table(self.points[:1] * 2)):
            with self.assertRaises(access.Mismatch):
                read(invalid)

    def hillside(self):
        def board():
            def layer(dtype="u1"):
                return np.zeros(len(self.grid.xy), dtype)

            return access.Board(self.grid, [], logic=layer("<u4"), height=layer(), ground=layer(),
                                marker=layer("<u2"), owner=layer(), building=layer("<u2"), unit=layer("<u2"),
                                path=layer())

        front = self.front(self.signpost(), width=2)
        source, saved = board(), board()
        # Two neighboring entrances meet at one junction. Only the two
        # links to that junction are absent from the converted hillside.
        route = [(254, y) for y in range(157, 170)] + [(253, 169), (252, 169)]
        for land in (source, saved):
            cells = [self.grid.cell(*xy) for xy in (*front.points, *route)]
            land.height[cells] = land.ground[cells] = 80
            links = list(zip(route, route[1:]))
            if land is source:
                links.extend((point, route[0]) for point in front.points)
            else:
                land.logic[cells[:2]] = c.ROCKY
            for (x, y), (u, v) in links:
                side = access.SIDES.index((u - x, v - y))
                land.path[self.grid.cell(x, y)] |= 1 << side
                land.path[self.grid.cell(u, v)] |= 1 << ((side + 4) % 8)
        return front, source, saved

    def test_slope_refuses_occupied_tiles_or_unsupported_heights(self):
        front, source, saved = self.hillside()
        junction = self.grid.cell(254, 157)
        for board in (source, saved):
            for field in ("building", "marker", "unit"):
                layer = getattr(board, field)
                layer[junction] = 1
                with self.subTest(field=field):
                    self.assertFalse(arrivals.slope(front, source, saved))
                layer[junction] = 0
            board.occupants[junction].append((22, 1))
            self.assertFalse(arrivals.slope(front, source, saved))
            board.occupants.clear()
        self.assertTrue(arrivals.slope(front, source, saved))
        for board in (source, saved):
            board.ground[junction] = board.height[junction] = 81
        self.assertFalse(arrivals.slope(front, source, saved))

    def test_slope_requires_only_the_authored_links_to_reopen(self):
        front, source, saved = self.hillside()
        cell = self.grid.cell
        changes = arrivals.slope(front, source, saved)
        self.assertEqual(changes, {cell(254, 156): 24, cell(255, 157): 24, cell(254, 157): 40,
                                   cell(254, 158): 56, cell(254, 159): 56, cell(254, 160): 72})
        count = c.TARGET_SIZE * (c.TARGET_SIZE // 2 + 1)

        def projected(layer):
            result = np.zeros(count, dtype=layer.dtype)
            result[self.grid.target] = layer
            return result.tobytes()

        def region(board):
            return projected((board.path != 0).astype("<u2") * 7)

        def tile(x, y):
            return self.grid.target[cell(x, y)]

        # An existing cliff immediately beside the planned entrance stays intact.
        saved.logic[cell(253, 155)] = c.ROCKY
        cliffs = projected((saved.logic == c.ROCKY).astype("u1"))
        before = {3003: projected(saved.logic), 3005: projected(saved.height), 3045: projected(saved.ground),
                  3006: cliffs, 3007: bytes(2 * count), 3021: region(saved), 3030: projected(saved.path)}
        staged = arrivals.stage(front, self.grid, changes, before)
        self.assertEqual([staged[3006][tile(*xy)] for xy in front.points], [0, 0])
        self.assertEqual(staged[3006][tile(253, 155)], 1)
        after = {**before, **staged, 3021: region(source), 3030: projected(source.path)}

        def verify(candidate):
            saved.path = np.frombuffer(candidate[3030], "u1")[self.grid.target]
            arrivals.verify_terrain(front, changes, source, saved, before, candidate)

        verify(after)

        def verify_siege(candidate):
            saved.path = np.frombuffer(before[3030], "u1")[self.grid.target]
            source.path = np.frombuffer(candidate[3030], "u1")[self.grid.target].copy()
            arrivals.verify_siege_grade(front, changes, saved, source, before, candidate)

        verify_siege(after)
        entry, junction = tile(254, 156), tile(254, 157)
        # A second, reciprocal exit must also be valid even if the real
        # approach still leads to the signpost through the junction.
        spur = tile(253, 156)
        original = before[3030]
        alternate = bytearray(original)
        alternate[spur] = 1
        before[3030] = alternate
        paths = bytearray(after[3030])
        paths[entry] |= 64
        paths[spur] = 5
        with self.assertRaises(access.Mismatch):
            verify_siege({**after, 3030: paths})
        before[3030] = original
        source.path = np.frombuffer(after[3030], "u1")[self.grid.target].copy()
        for tag, offset, bit in ((3030, junction, 16),  # lost original link down the hill
                                 (3030, junction, 1),   # no return link into the restored entry
                                 (3030, tile(253, 157), 4),  # unrelated cell becomes walkable
                                 (3021, 2 * entry, 1),  # wrong connected region
                                 (3003, 4 * tile(253, 155), c.ROCKY),  # neighboring rock lost
                                 (3005, entry, 1), (3045, entry, 1),
                                 (3007, 2 * entry, 32), (3006, entry, 128), (3006, tile(254, 169), 1)):
            changed = bytearray(after[tag])
            changed[offset] ^= bit
            with self.subTest(tag=tag, offset=offset, bit=bit), self.assertRaises(access.Mismatch):
                verify({**after, tag: changed})
            with self.subTest(siege=True, tag=tag, offset=offset, bit=bit), self.assertRaises(access.Mismatch):
                verify_siege({**after, tag: changed})
            source.path = np.frombuffer(after[3030], "u1")[self.grid.target].copy()
        # Even a reciprocal link between the two entrances must exist in SH1.
        paths = bytearray(after[3030])
        paths[entry] |= 8
        paths[tile(255, 157)] |= 128
        with self.assertRaises(access.Mismatch):
            verify({**after, 3030: paths})

        # Accept that extra link in the source, but remove both connections
        # to the junction. The old region IDs still claim that it is reachable.
        source.path[cell(254, 156)] |= 8
        source.path[cell(255, 157)] |= 128
        paths[entry] = 8
        paths[tile(255, 157)] = 128
        paths[junction] = before[3030][junction]
        with self.assertRaisesRegex(access.Mismatch, "walking route"):
            verify({**after, 3030: paths})
