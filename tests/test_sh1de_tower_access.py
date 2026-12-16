"""Synthetic tower routes. Native reloads and movement need Crusader."""
from dataclasses import replace
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
try:
    import numpy as np
    import sh1de_convert_map as c
    import sh1de_tower_access as access
except ImportError as error:
    if error.name != "numpy":
        raise
    np = None


@unittest.skipIf(np is None, "The map converter needs numpy.")
class WoodenStairs(unittest.TestCase):
    def cell(self, x, y):
        return self.grid.cell(x + 200, y + 200)

    def board(self):
        n = len(self.grid.xy)
        return access.Board(self.grid, [(22, 2, 201, 201)], logic=np.zeros(n, "<u4"),
                            height=np.full(n, 8, "u1"), ground=np.full(n, 8, "u1"),
                            owner=np.zeros(n, "u1"), marker=np.zeros(n, "<u2"),
                            building=np.zeros(n, "<u2"), unit=np.zeros(n, "<u2"),
                            path=np.zeros(n, "u1"))

    def link(self, board, *points):
        for (x, y), (u, v) in zip(points, points[1:]):
            d = access.SIDES.index((u - x, v - y))
            board.path[self.cell(x, y)] |= 1 << d
            board.path[self.cell(u, v)] |= 1 << ((d + 4) % 8)

    def towers(self):
        self.grid = c.Grid(160)
        self.original, self.placed = old, new = self.board(), self.board()
        for x in range(3):
            for y in range(3):
                i = self.cell(x, y)
                new.building[i] = 7
                if x < 2 and y < 2:
                    old.building[i], old.logic[i] = 3, 0x10000000
        self.link(old, (0, 1), (0, 0), (1, 0), (1, 1))
        self.link(new, (0, 1), (1, 1), (2, 1))
        self.link(new, (1, 0), (1, 1), (1, 2))

    def setUp(self):
        self.towers()
        old, new = self.original, self.placed
        self.outer = ((0, 2), (1, 2), (2, 2), (2, 1))
        self.moved = ((1, 3), (2, 3), (3, 3), (3, 2))
        self.exit = (3, 1)
        self.link(old, (0, 1), *self.outer, self.exit)
        for b in (old, new):
            self.link(b, *self.moved, self.exit)
        for point, h in zip(self.outer, (68, 58, 42, 26)):
            i = self.cell(*point)
            old.logic[i], old.height[i], old.owner[i] = 0x10900, h, 1

    def plan(self):
        return access.plan(self.original, self.placed, (3, 74, 2, 200, 200, 0), 7)

    def test_anchor_and_step_heights_survive_owner_numbering_change(self):
        plan = self.plan()
        self.assertEqual(plan.steps, tuple(self.cell(*p) for p in self.moved))
        self.assertEqual(plan.anchor, (200, 200))
        sites = self.grid.target[list(plan.steps)]
        n = len(c.diamond(800))
        data = {k + 2000: bytes(n * np.dtype(t).itemsize) for k, t in c.LAYERS.items()}
        data[3045] = bytes([8]) * n
        layers = c.TowerPass(SimpleNamespace(grid=self.grid)).changes([plan], data)
        self.assertEqual(layers[c.LOGIC][sites].tolist(), [0x10100] + [0x10900] * 3)
        self.assertEqual(layers[c.OWNER][sites].tolist(), [1] * 4)
        self.assertEqual(layers[c.HEIGHT][sites].tolist(), [68, 58, 42, 26])
        self.assertEqual(layers[c.CLIFF][sites].tolist(), [60, 50, 34, 18])

    def test_existing_crew_terrain_and_shared_routes_take_priority(self):
        new, old = self.placed, self.original
        for layer, point, value in (
                (new.unit, (2, 3), 12), (old.marker, (3, 2), 7), (old.building, (3, 3), 8),
                (new.ground, (3, 2), 26), (old.owner, (2, 2), 0), (old.path, (2, 1), 4),
                (new.logic, (1, 3), c.RIVER), (new.building, (2, 2), 0)):
            i = self.cell(*point)
            saved, layer[i] = layer[i], value
            with self.subTest(point=point, value=value):
                self.assertIsNone(self.plan())
            layer[i] = saved
        new.occupants[self.cell(1, 3)].append((22, 2))
        self.assertIsNone(self.plan())
        del new.occupants[self.cell(1, 3)]
        self.assertIsNotNone(self.plan())
        self.link(new, (1, 2), (1, 3))
        self.assertIsNone(self.plan())

    def bent_run(self):
        self.towers()
        old, new = self.original, self.placed
        upper = ((-1, 0), (-1, 1), (-1, 2))
        run = (*upper, (0, 2), (1, 2))
        self.link(old, (0, 0), *run, (1, 3))
        self.link(new, *upper)
        for b in (old, new):
            self.link(b, (-1, 3), (0, 3), (1, 3))
        for point, h in zip(run, (68, 58, 42, 26, 10)):
            i = self.cell(*point)
            for b in ((old, new) if point in upper else (old,)):
                b.logic[i], b.height[i], b.owner[i] = 0x10900, h, 1
        return upper

    def test_three_surviving_stairs_stay_put_unless_already_occupied(self):
        upper = self.bent_run()
        new = self.placed
        self.assertEqual(self.plan().steps, tuple(self.cell(*p) for p in (*upper, (-1, 3), (0, 3))))
        new.occupants[self.cell(-1, 1)].append((22, 2))
        self.assertIsNone(self.plan())

    def test_covered_stair_pair_requires_both_archers_on_the_same_tower(self):
        self.bent_run()
        old, new = self.original, self.placed
        old.occupants.clear()
        new.occupants.clear()
        corner = self.cell(0, 2)
        old.unit[corner] = 19
        old.occupants[corner] = [(22, 2), (22, 2)]
        seats = [self.cell(0, 1), self.cell(1, 2)]
        for x, y in ((0, 1), (1, 0), (1, 1), (1, 2), (2, 1)):
            new.logic[self.cell(x, y)] = 0x10000000
        tower = (3, 74, 2, 200, 200, 0)

        def before_units():
            return access.plan(old, new, tower, 7, placing=True)

        self.assertIsNone(self.plan())
        proposed = before_units()
        self.assertIsNotNone(proposed)
        source = SimpleNamespace(grid=self.grid, layers={}, units=[(22, 2, 200, 202)] * 2)
        data = {k + 2000: bytes(len(c.diamond(800)) * np.dtype(t).itemsize) for k, t in c.LAYERS.items()}
        placements = c.Battlements(source, data, [proposed])
        self.assertEqual([placements.position(*u) for u in source.units], [(200, 201), (201, 202)])
        self.assertEqual({v['from'] for v in placements.moves}, {(200, 202)})
        self.assertEqual({v['tower'] for v in placements.moves}, {(200, 200)})
        for layer, i, value in ((old.marker, corner, 1), (new.marker, seats[1], 2),
                                (new.unit, seats[0], 7), (new.building, seats[0], 8),
                                (new.logic, seats[0], 0), (old.unit, corner, 0)):
            original, layer[i] = int(layer[i]), value
            self.assertIsNone(before_units())
            layer[i] = original
        for others in ([(22, 2)], [(22, 2), (22, 3)], [(22, 2), (23, 2)], [(22, 2)] * 3):
            old.occupants[corner] = others
            self.assertIsNone(before_units())
        old.occupants[corner] = [(22, 2)] * 2
        for i, seat in enumerate(seats):
            self.assertIsNone(self.plan())
            new.unit[seat] = 7 + i
            new.occupants[seat] = [(22, 2)]
        self.assertIsNone(before_units())
        self.assertEqual(proposed, self.plan())
        new.occupants[seats[1]] = [(22, 3)]
        self.assertIsNone(self.plan())
        new.occupants[seats[1]] = [(22, 2)]
        new.occupants[self.cell(-1, 2)] = [(22, 2)]
        self.assertIsNone(self.plan())

    def test_secondary_flags_cannot_clear_a_remote_or_occupied_tile(self):
        p = self.plan()
        trial = c.TowerPass(SimpleNamespace(grid=self.grid))
        before = np.full(len(c.diamond(800)), 16, "<u2")
        after = before.copy()
        after[self.grid.target[list(p.steps)]] = 0x800
        tile = self.cell(0, 3)
        self.placed.path[tile] = 1
        after[self.grid.target[tile]] = 0

        def check():
            trial.verify_flags([p], {3007: before.tobytes()}, {3007: after.tobytes()}, self.placed)

        check()
        self.placed.unit[tile] = 5
        with self.assertRaises(access.Mismatch):
            check()
        self.placed.unit[tile] = 0
        after[17] = 0
        with self.assertRaises(access.Mismatch):
            check()

    def test_a_shared_exit_rejects_both_plans_regardless_of_order(self):
        p = self.plan()
        other = replace(p, anchor=(195, 197), deck=frozenset((11,)), steps=(12, 13, next(iter(p.exits))),
                        exits=frozenset((14,)))
        self.assertEqual(access.disjoint([p, other]), [])
        self.assertEqual(access.disjoint([other, p]), [])

    def test_reciprocal_path_and_region_partition_both_required(self):
        p = self.plan()
        n = len(c.diamond(800))
        before = np.ones(n, "<u2")
        after = np.full(n, 4, "<u2")
        before[self.grid.target[list(p.deck)]] = 2
        self.link(self.placed, (1, 2), (1, 3))
        access.verify_routes(self.grid, [p], self.placed, before, after)
        neighbor = self.cell(4, 3)
        self.placed.logic[neighbor] = c.WALL
        old = self.placed.path.copy()
        self.link(self.placed, (3, 3), (4, 3))
        with self.assertRaises(access.Mismatch):
            access.verify_routes(self.grid, [p], self.placed, before, after)
        self.placed.path = old
        after[0] = 5
        with self.assertRaises(access.Mismatch):
            access.verify_routes(self.grid, [p], self.placed, before, after)
        after[0] = 4
        self.placed.path[p.steps[0]] &= 0xfe
        with self.assertRaises(access.Mismatch):
            access.verify_routes(self.grid, [p], self.placed, before, after)

    def test_first_reload_only_accepts_complete_large_tower_edges(self):
        trial = c.TowerPass(SimpleNamespace(grid=self.grid))
        n = len(c.diamond(800))
        table = bytearray(812 * 2)
        struct.pack_into("<HH", table, 812 + 0xd0, 2, 78)
        struct.pack_into("<HH", table, 812 + 0xee, 400, 400)
        data = {4013: bytes(table), 3015: bytes(1168), 1023: bytes(12000), 1014: bytes(156)}
        indices = self.grid.target[[self.cell(i, j) for k in range(1, 5) for i, j in ((k, 0), (0, k))]]
        for key, dtype, value in ((3007, "<u2", 0x810), (3003, "<u4", 0x10008000), (3012, "<u2", 1)):
            layer = np.zeros(n, dtype)
            layer[indices] = value
            data[key] = layer.tobytes()
        flags = np.frombuffer(data[3007], "<u2").copy()
        flags[indices] = 0x800
        loaded = {**data, 3007: flags.tobytes()}
        trial.verify_control(data, loaded)
        logic = np.frombuffer(data[3003], "<u4").copy()
        logic[indices[::2]] = 0x10000000
        mixed = {**data, 3003: logic.tobytes()}
        trial.verify_control(mixed, {**mixed, 3007: flags.tobytes()})
        logic[indices[0]] = 0x10000000 | c.ROCKY
        invalid = {**data, 3003: logic.tobytes()}
        with self.assertRaises(access.Mismatch):
            trial.verify_control(invalid, {**invalid, 3007: flags.tobytes()})
        with self.assertRaises(access.Mismatch):
            trial.verify_round_trip(data, loaded)
        flags[indices[0]] = 0x810
        with self.assertRaises(access.Mismatch):
            trial.verify_control(data, {**data, 3007: flags.tobytes()})
