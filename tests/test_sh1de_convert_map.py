"""Converter planning and layer mapping on synthetic data. Native placement needs the game."""

from collections import Counter
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
try:
    import numpy as np
    import sh1de_convert_map as convert
except ImportError as error:
    if error.name != "numpy":
        raise
    np = convert = None


@unittest.skipIf(np is None, "The map converter needs numpy.")
class ConvertMapTests(unittest.TestCase):
    def source(self, buildings=(), size=160):
        grid = convert.Grid(size)
        layers = {identity: np.zeros(len(grid.xy), kind) for identity, kind in convert.LAYERS.items()}
        layers[convert.LOGIC][~grid.active] = 0x10
        for identity in (convert.HEIGHT, convert.GROUND_HEIGHT):
            layers[identity][:] = 8
        return SimpleNamespace(grid=grid, layers=layers, buildings=list(buildings), units=[], rocks=b"")

    def flat(self):
        cells = len(convert.diamond(convert.TARGET_SIZE))
        sections = {identity + 2000: bytes(cells * np.dtype(kind).itemsize) for identity, kind in convert.LAYERS.items()}
        return {**sections, convert.ROCKS: bytes(64),
                convert.TARGET_BUILDINGS: bytes(812 * 4)}

    def test_every_source_cell_lands_200_further(self):
        grid, target = convert.Grid(400), convert.diamond(convert.TARGET_SIZE)
        self.assertTrue((target[grid.target] == grid.xy + 200).all())
        self.assertEqual(int(convert.Grid(160).active.sum()), 160 * 162 // 2)
        self.assertEqual(grid.cell(-1, 5), -1)

    def test_unit_rows_keep_stacked_units_and_skip_crews(self):
        table = bytearray(4 + 5 * convert.UNIT_STRIDE)
        for index, inside in ((1, 0), (2, 0), (3, 1)):
            start = 4 + index * convert.UNIT_STRIDE
            struct.pack_into("<H", table, start + 138, 22)
            struct.pack_into("<H", table, start + 12, 2)
            struct.pack_into("<2H", table, start + 192, 50, 60)
            struct.pack_into("<H", table, start + convert.UNIT_INSIDE, inside)
        self.assertEqual(list(convert.unit_rows(table)), [(22, 2, 50, 60)] * 2)

    def test_herds_become_about_as_many_animals(self):
        units = [(44, 0, x, y) for x in range(5) for y in range(4)] + [(44, 0, 100, 100), (22, 1, 1, 1)]
        herds = convert.plan_herds(units)
        self.assertEqual(len(herds), 2)
        self.assertTrue(all((44, 0, x, y) in units for _, x, y in herds))
        self.assertEqual(len(convert.plan_herds([(45, 0, 3, 3)])), 1)
        self.assertEqual(convert.plan_herds([]), [])

    def test_keeps_use_the_crusader_keep_with_the_same_courtyard(self):
        rows = [(1, 10, 1, 60, 60, 0), (2, 42, 1, 50, 50, 0), (3, 43, 2, 80, 80, 0), (4, 44, 3, 90, 90, 0),
                (5, 47, 1, 10, 10, 0), (6, 71, 1, 52, 57, 0)]
        placements, held, substituted = convert.plan_buildings(self.source(rows))
        self.assertEqual(placements, [(42, 61, 1, 50, 50), (43, 61, 2, 81, 82), (44, 62, 3, 90, 90), (10, 52, 1, 60, 60)])
        self.assertEqual(held, Counter({"building type 47": 1}))
        self.assertEqual(substituted, Counter({"keep 3 as keep 2": 1, "keep 4 as keep 2": 1}))

    def test_moat_is_dug_in_squares_that_stay_inside_it(self):
        block = [(x, y) for x in range(10, 17) for y in range(20, 24)]
        self.assertTrue(all(11 <= x <= 15 and 21 <= y <= 22 for x, y in convert.plan_moat(block)))
        dug = {(x + dx, y + dy) for x, y in convert.plan_moat(block + [(17, 20)]) for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
        self.assertLessEqual(set(block) | {(17, 20)}, dug)
        self.assertLessEqual(len(dug), len(block) + 5)

    def test_mines_and_farms_find_their_ground_on_the_flat_map(self):
        grid = convert.Grid(160)
        cells = len(grid.xy)
        layers = {convert.LOGIC: np.full(cells, convert.IRON, "<u4"), convert.VISUAL: np.full(cells, 4, "u1"),
                  convert.BUILDING_AT: np.zeros(cells, "<u2")}
        mine, farm = grid.cell(200, 200), grid.cell(220, 220)
        layers[convert.BUILDING_AT][mine] = 1
        source = SimpleNamespace(grid=grid, layers=layers, buildings=[(1, 5, 1, 200, 200, 0), (2, 30, 1, 220, 220, 0)])
        blank = {convert.LOGIC + 2000: np.full(80400 * 4, convert.LAND, "<u4").tobytes(), convert.VISUAL + 2000: bytes(80400 * 4)}
        painted = convert.painted_ground(source, blank)
        logic = np.frombuffer(painted[convert.LOGIC + 2000], "<u4")[grid.target]
        self.assertEqual((logic[mine], logic[farm]), (convert.LAND | convert.IRON, convert.LAND))
        visual = np.frombuffer(painted[convert.VISUAL + 2000], "u1")[grid.target]
        self.assertEqual((visual[farm], visual[mine]), (convert.GRASS, 0))

    def test_groups_keep_the_orders_of_their_soldiers(self):
        units, groups = bytearray(4 + 1044 * 4), bytearray(520 * 3)
        for number, kind, owner, x, y in ((1, 24, 2, 50, 60), (2, 22, 2, 90, 90), (3, 24, 0, 10, 10)):
            at = 4 + number * 1044
            struct.pack_into("<H", units, at + 138, kind)
            struct.pack_into("<H", units, at + 12, owner)
            struct.pack_into("<2H", units, at + 192, x, y)
        for group, members, orders in ((1, 0b1010, (0, 0, 2)), (2, 0b0100, (65535, 1, 0))):
            struct.pack_into("<H", groups, group * 520 + 24, 2)
            struct.pack_into("<H", groups, group * 520 + 56, members)
            for word, value in zip(convert.GROUP_ORDERS, orders):
                struct.pack_into("<H", groups, group * 520 + word, value)
        known = convert.source_orders(bytes(groups), bytes(units))
        self.assertEqual(known, [(24, 2, 50, 60, (0, 0, 2)), (24, 0, 10, 10, (0, 0, 2)), (22, 2, 90, 90, (65535, 1, 0))])

        placed, formed = bytearray(1168 * 6), bytearray(1672 * 4)
        # Two spearmen near their place, an archer, and a spearman far from any in the source.
        for number, kind, owner, x, y in ((1, 24, 2, 252, 261), (2, 24, 1, 210, 210), (3, 22, 2, 290, 290), (4, 24, 2, 400, 400)):
            struct.pack_into("<H", placed, number * 1168 + 142, kind)
            struct.pack_into("<H", placed, number * 1168 + 16, owner)
            struct.pack_into("<2H", placed, number * 1168 + 196, x, y)
        for group, members in ((1, 0b00110), (2, 0b01000), (3, 0b10000)):
            struct.pack_into("<H", formed, group * 1672 + 24, 2)
            struct.pack_into("<H", formed, group * 1672 + 56, members)
            struct.pack_into("<2H", formed, group * 1672 + 1510, 65535, 1)
        ordered = convert.ordered_groups(known, bytes(formed), bytes(placed))
        self.assertEqual([convert.orders_at(ordered, group * 1672, convert.TARGET_GROUP_ORDERS) for group in (1, 2, 3)],
                         [(0, 0, 2), (65535, 1, 0), (65535, 1, 0)])

    def test_ignored_clicks_are_found(self):
        table = bytearray(812 * 3)
        struct.pack_into("<2H", table, 0xD0, 2, 19)
        struct.pack_into("<2H", table, 0xEE, 250, 260)
        rows = [(19, 1, 1, 50, 60), (33, 73, 1, 70, 80), (41, 61, 1, 90, 90)]
        self.assertEqual(convert.not_standing(rows, bytes(table)), [rows[1]])

    def test_goods_yards_grow_from_a_neighbour(self):
        def yard(x, y):
            return [(10, 70, 1, x + dx, y + dy) for dy in (0, 3) for dx in (0, 3)]
        ordered = convert.yards_in_growing_order(yard(0, 0) + yard(5, 5) + yard(5, 0))
        self.assertCountEqual(ordered, yard(0, 0) + yard(5, 5) + yard(5, 0))
        first = [min(map(ordered.index, yard(*corner))) for corner in ((0, 0), (5, 0), (5, 5))]
        self.assertEqual(first, sorted(first))  # the diagonal yard waits for its neighbour

    def test_units_step_back_from_rock_on_their_own_level(self):
        grid = convert.Grid(160)
        rock, height = np.zeros(len(grid.xy), bool), np.full(len(grid.xy), 8)
        for x in range(196, 202):
            rock[grid.cell(x, 200)] = True
        for x in range(190, 210):
            for y in range(200, 206):
                height[grid.cell(x, y)] = 90
        self.assertEqual(convert.standing_place(grid, rock, height, 190, 200), (190, 200))
        self.assertEqual(convert.standing_place(grid, rock, height, 199, 200), (199, 201))
        self.assertEqual(convert.standing_place(grid, np.ones(len(rock), bool), height, 199, 200), (199, 200))

    def test_only_a_courtyard_the_author_moved_is_deleted(self):
        yard = convert.GOODS_YARD
        source = self.source([(1, 40, 1, 50, 50, 0), (2, yard, 1, 57, 52, 0), (3, 41, 2, 80, 80, 0), (4, yard, 2, 87, 80, 0),
                              (5, 44, 3, 120, 120, 0)])
        placements, _, _ = convert.plan_buildings(source)
        self.assertEqual(convert.moved_courtyards(source, placements), [(2, 88, 83)])

    def test_buildings_take_the_height_of_the_ground(self):
        source = self.source()
        source.layers[convert.GROUND_HEIGHT][source.grid.cell(200, 190)] = 88
        flat = self.flat()
        table = bytearray(flat[convert.TARGET_BUILDINGS])
        struct.pack_into("<2H", table, 812 + 0xD0, 2, 52)
        struct.pack_into("<3H", table, 812 + convert.BUILDING_HEIGHT, 8, 400, 390)
        raised = convert.raised_buildings(source, {**flat, convert.TARGET_BUILDINGS: bytes(table)})
        self.assertEqual(struct.unpack_from("<3H", raised, 812 + convert.BUILDING_HEIGHT), (88, 400, 390))
        self.assertEqual(raised[:812], bytes(812))

    def test_untouched_ground_becomes_grass_and_ore_stays_under_mines(self):
        source = self.source([(7, 5, 1, 200, 200, 0), (8, 30, 1, 210, 200, 0)])
        grid, layers = source.grid, source.layers
        mine, farm, open_land, sea = (grid.cell(x, 200) for x in (200, 210, 220, 230))
        layers[convert.BUILDING_AT][mine], layers[convert.BUILDING_AT][farm] = 7, 8
        layers[convert.LOGIC][[mine, farm]] = convert.IRON | 0x400
        layers[convert.LOGIC][sea] = convert.SEA
        layers[convert.VISUAL][[mine, farm, sea]] = 4, 2, 32
        result = convert.land_layers(source, self.flat(), Counter())
        logic = np.frombuffer(result[convert.LOGIC + 2000], "<u4")[grid.target]
        ground = np.frombuffer(result[convert.VISUAL + 2000], "u1")[grid.target]
        self.assertEqual([int(logic[cell]) for cell in (mine, farm, open_land, sea)],
                         [convert.LAND | convert.IRON, convert.LAND, convert.LAND, convert.SEA])
        self.assertEqual([int(ground[cell]) for cell in (mine, farm, open_land, sea)], [4, convert.GRASS, convert.GRASS, 32])

    def test_high_map_edge_gets_a_slope_the_army_can_climb(self):
        source = self.source([(1, convert.SIGNPOST, 1, 200, 190, 0)])
        grid, layers = source.grid, source.layers
        layers[convert.PATH][:] = 255
        for identity in (convert.HEIGHT, convert.GROUND_HEIGHT):
            layers[identity][:] = 130
        house = grid.cell(200, 160)
        layers[convert.BUILDING_AT][house] = 9
        before = layers[convert.HEIGHT]
        route = convert.arrival_route(source, (200, 190))
        self.assertEqual(route[-1], (200, 192))
        self.assertGreater(convert.lower_arrivals(source), len(route) // 2)
        heights = [int(layers[convert.HEIGHT][grid.cell(*cell)]) for cell in route]
        self.assertEqual(heights[0], 8)
        self.assertLessEqual(max(abs(a - b) for a, b in zip(heights, heights[1:])), convert.STEEPEST)
        self.assertEqual(int(layers[convert.HEIGHT][house]), 130)
        self.assertTrue((before == 130).all())  # the loaded layers stay as read

    def test_open_arrivals_counts_walkable_edge_points(self):
        table = bytearray(convert.ARRIVALS + 16 * convert.ARRIVAL_SLOTS)
        struct.pack_into("<i", table, convert.ARRIVAL_COUNT, 3)
        for index, cell in enumerate((5, 6, 7)):
            struct.pack_into("<3i", table, convert.ARRIVALS + 16 * index, 1, 1, cell)
        logic = np.full(20, convert.LAND, "<u4")
        logic[6] = convert.ROCKY
        sections = {convert.SIGNPOSTS: bytes(table), convert.LOGIC + 2000: logic.tobytes()}
        self.assertEqual(convert.open_arrivals(sections), 2)


if __name__ == "__main__":
    unittest.main()
