"""Converter planning and layer mapping on synthetic data. Native placement needs the game."""

from collections import Counter
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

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
        return SimpleNamespace(grid=grid, layers=layers, buildings=list(buildings), units=[], rocks=b"",
                               assault=None, crews=())

    def flat(self):
        cells = len(convert.diamond(convert.TARGET_SIZE))
        sections = {identity + 2000: bytes(cells * np.dtype(kind).itemsize) for identity, kind in convert.LAYERS.items()}
        return {**sections, convert.ROCKS: bytes(64),
                convert.TARGET_BUILDINGS: bytes(812 * 4)}

    def assault_source(self):
        source = self.source([(1, 41, 1, 190, 170, 0), (2, 52, 1, 200, 198, 0)])
        source.scenario_report = {"attack_roster": {22: 1, 27: 1}}
        source.units = [(55, 1, 191, 173), (22, 1, 188, 178), (28, 3, 180, 180), (28, 0, 181, 180)]
        source.orders = [(22, 1, 188, 178, (0, 0, 2)), (28, 0, 181, 180, (0, 0, 0))]
        source.layers[convert.LOGIC][source.grid.cell(190, 188)] = convert.WALL
        return source

    def test_assault_moves_castle_lord_wall_and_orders_but_preserves_post_and_third_party(self):
        source = self.assault_source()
        plan = convert.SiegeAssault(source)
        self.assertEqual(plan.origin, (200, 200))
        self.assertEqual([row[2] for row in source.buildings], [2, 1])
        self.assertEqual([row[1] for row in source.units], [2, 2, 3])
        self.assertEqual(plan.neutral, {28: 1})
        self.assertEqual(source.orders, [(22, 2, 188, 178, (0, 0, 2))])
        self.assertEqual(source.layers[convert.OWNER][source.grid.cell(190, 188)], 1)
        self.assertEqual(source.layers[convert.OWNER][source.grid.cell(190, 187)], 0)
        for conflict in ("post", "castle", "lord", "troop", "wall"):
            bad = self.assault_source()
            if conflict == "post":
                bad.buildings.pop()
            elif conflict == "castle":
                bad.buildings.append((3, 41, 1, 170, 162, 0))
            elif conflict == "lord":
                bad.units.pop(0)
            elif conflict == "troop":
                bad.units.append((22, 2, 210, 210))
            else:
                bad.layers[convert.OWNER][bad.grid.cell(190, 188)] = 1
            with self.subTest(conflict=conflict), self.assertRaises(ValueError):
                convert.SiegeAssault(bad)

    def test_assault_uses_saved_terrain_and_reciprocal_paths_and_rejects_unreachable_slots(self):
        source, saved = self.assault_source(), self.flat()
        plan = convert.SiegeAssault(source)
        grid = source.grid

        def set_cell(layer, x, y, value):
            raw = np.frombuffer(saved[layer + 2000], convert.LAYERS[layer]).copy()
            raw[grid.target[grid.cell(x, y)]] = value
            saved[layer + 2000] = raw.tobytes()

        set_cell(convert.PATH, 200, 200, 255)
        for i, (dx, dy) in enumerate(convert.SIDES):
            set_cell(convert.PATH, 200 + dx, 200 + dy, 1 << i)  # outgoing only
        with self.assertRaisesRegex(ValueError, "fit"):
            plan.plan(grid, saved)
        set_cell(convert.PATH, 201, 200, 64)
        for layer, value in ((convert.LOGIC, convert.ROCKY), (convert.BUILDING_AT, 1),
                             (convert.UNIT_AT, 5), (convert.MARKER, 3)):
            set_cell(layer, 201, 200, value)
            with self.subTest(layer=layer), self.assertRaisesRegex(ValueError, "fit"):
                plan.plan(grid, saved)
            set_cell(layer, 201, 200, 0)
        plan.plan(grid, saved)
        self.assertEqual(plan.deployed, [(22, 200, 200), (27, 201, 200)])

    def test_editor_refusal_retries_only_the_missing_unit_in_a_reachable_spare(self):
        plan = convert.SiegeAssault(self.assault_source())
        plan.deployed = [(22, 200, 200), (27, 201, 200)]
        plan.spare = [(199, 201), (202, 200)]
        units = bytearray(3 * 1168)
        struct.pack_into("<HH6xB45x2H", units, 1168 + 140, 2, 22, 1, 400, 400)
        self.assertEqual(plan.omissions(units), [(27, 202, 200)])
        self.assertEqual(plan.deployed, [(22, 200, 200), (27, 202, 200)])
        self.assertEqual(plan.spare, [(199, 201)])
        struct.pack_into("<HH6xB45x2H", units, 2 * 1168 + 140, 2, 27, 1, 402, 400)
        self.assertEqual(plan.omissions(units), [])
        struct.pack_into("<H", units, 2 * 1168 + 196, 401)
        with self.assertRaisesRegex(ValueError, "moved"):
            plan.omissions(units)

    def test_zero_color_tower_counts_once_for_its_controller_only(self):
        plan = convert.SiegeAssault(self.assault_source())
        plan.deployed = [(58, 200, 200)]
        troops = bytearray(4 * 1168)
        struct.pack_into("<HH6xB45x2H", troops, 1168 + 140, 2, 58, 2, 375, 380)
        struct.pack_into("<HH6xB45x2H", troops, 2 * 1168 + 140, 2, 58, 1, 400, 400)
        self.assertEqual(plan.omissions(troops), [])
        struct.pack_into("<HH6xB45x2H", troops, 3 * 1168 + 140, 2, 58, 1, 400, 400)
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            plan.omissions(troops)

    def test_assault_requires_all_units_at_their_planned_cells_after_save(self):
        plan = convert.SiegeAssault(self.assault_source())
        plan.deployed = [(22, 200, 200), (27, 201, 200)]
        buildings, units = bytearray(812), bytearray(4 * 1168)
        struct.pack_into("<HH2xH", buildings, 0xD0, 2, 41, 2)
        for n, (kind, owner, x) in enumerate(((55, 2, 390), (22, 1, 400), (27, 1, 401)), 1):
            struct.pack_into("<HH6xB45x2H", units, n * 1168 + 140, 2, kind, owner, x, 400)
        saved = {convert.TARGET_BUILDINGS: buildings, convert.TARGET_UNITS: units}
        self.assertEqual(plan.verify(saved)["troops_verified"], 2)
        for offset, value in ((1168 + 150, 1), (2336 + 196, 401), (3504 + 142, 0), (3504 + 150, 2), (3504 + 140, 1)):
            changed = bytearray(units)
            struct.pack_into("<H", changed, offset, value)
            with self.subTest(offset=offset), self.assertRaises(ValueError):
                plan.verify({**saved, convert.TARGET_UNITS: changed})

    def test_report_separates_ownership_losses_from_injured_and_dead_actors(self):
        source = self.assault_source()
        source.assault = convert.SiegeAssault(source)
        units = bytearray(4 * 1168)
        for index, (player, hp) in enumerate(((1, 9000), (2, 0), (3, 10000)), 1):
            struct.pack_into("<H6xB", units, index * 1168 + 142, 22, player)
            struct.pack_into("<ii", units, index * 1168 + 968, hp, 10000)
        rows = convert.military_report(source, units)
        self.assertEqual([(r["player"], r["expected"], r["saved"], r["injured"], r["zero_health"])
                          for r in rows if r["kind"] == 22],
                         [(1, 1, 1, 1, 0), (2, 1, 1, 0, 1), (3, 0, 1, 0, 0)])
        self.assertTrue(any(r["kind"] == 27 and r["expected"] == 1 and not r["saved"] for r in rows))

    def test_every_source_cell_lands_200_further(self):
        grid, target = convert.Grid(400), convert.diamond(convert.TARGET_SIZE)
        self.assertTrue((target[grid.target] == grid.xy + 200).all())
        self.assertEqual(int(convert.Grid(160).active.sum()), 160 * 162 // 2)
        self.assertEqual(grid.cell(-1, 5), -1)

    def test_early_tree_preserves_a_narrow_ledge_and_avoids_live_maps(self):
        source = self.source()
        source.has_actors, source.orders, source.markers = False, [], b""
        source.header = {"kind": "invasion"}
        source.trees = bytearray(2 * convert.TREE_STRIDE)
        struct.pack_into("<H", source.trees, convert.TREE_STRIDE + convert.TREE_KIND, 1)
        cell = source.grid.cell(200, 200)
        source.layers[convert.MARKER][cell] = 1
        slopes = source.layers[convert.CLIFF]
        slopes[cell] = 6
        self.assertEqual(convert.cliff_trees(source), {cell: 1})
        for dx, dy in ((1, 0), (0, 1)):
            banks = [source.grid.cell(200 + sign * dx, 200 + sign * dy) for sign in (-1, 1)]
            slopes[banks] = convert.STEEPEST + 1
            self.assertEqual(convert.cliff_trees(source), {})
            slopes[banks] = 0
        source.has_actors = True
        self.assertEqual(convert.cliff_trees(source), {})
        source.has_actors, source.markers = False, b"\x01"
        self.assertEqual(convert.cliff_trees(source), {})
        source.markers, source.orders = b"", [(22, 1, 200, 200, (0, 0, 0))]
        self.assertEqual(convert.cliff_trees(source), {})

    def test_river_repair_requires_linked_source_and_native_plants_and_clear_ground(self):
        source = self.source()
        source.header = {"kind": "free build", "multiplayer": False}
        source.markers = b""
        repair = convert.RiverPass(source)
        self.assertTrue(convert.neutral_free_build(source))
        source.units = [(22, 1, 190, 170)]
        self.assertFalse(convert.neutral_free_build(source))
        source.units.clear()
        source.trees = bytearray(3 * convert.TREE_STRIDE)
        saved = self.flat()
        saved[convert.TREES] = bytearray(4 * convert.TREE_STRIDE)
        for k in (3003, 3004, 3010, 3012):
            saved[k] = bytearray(saved[k])

        def plant(table, slot, kind, x, y, cell):
            base = convert.TREE_STRIDE * slot
            struct.pack_into("<H", table, base + convert.TREE_KIND, kind)
            struct.pack_into("<2H2xI", table, base + 98, x, y, cell)

        wet, bare = (source.grid.cell(x, 200) for x in (200, 201))
        source.layers[convert.MARKER][[wet, bare]] = [1, 2]
        source.layers[convert.LOGIC][[wet, bare]] = [convert.RIVER | 0x1000, convert.RIVER | convert.TREE]
        plant(source.trees, 1, 10, 200, 200, wet)
        plant(source.trees, 2, 1, 201, 200, bare)
        i = source.grid.target[wet]
        struct.pack_into("<I", saved[3003], 4 * i, convert.TREE)
        struct.pack_into("<H", saved[3004], 2 * i, 3)
        plant(saved[convert.TREES], 3, 10, 400, 400, i)

        def sites():
            return repair.sites(repair.source_cells(), saved).tolist()

        self.assertEqual(sites(), [wet, bare])
        for key in (3010, 3012):
            saved[key][2 * i] = 1
            self.assertEqual(sites(), [bare])
            saved[key][2 * i] = 0
        plant(saved[convert.TREES], 3, 10, 400, 400, i + 1)
        self.assertEqual(sites(), [bare])
        source.layers[convert.PATH][bare] = 1
        self.assertEqual(sites(), [])
        source.layers[convert.PATH][bare] = 0
        plant(source.trees, 2, 1, 200, 200, bare)
        self.assertEqual(sites(), [])

    def test_river_repair_preserves_unrelated_edges_regions_placements_and_scenario(self):
        source = self.source()
        repair = convert.RiverPass(source)
        cell = source.grid.cell(200, 200)
        i, east, far = (source.grid.target[source.grid.cell(x, 200)] for x in (200, 201, 203))
        before = self.flat()
        before[convert.TREES] = bytes(2 * convert.TREE_STRIDE)
        before[3007] = before[3021] = bytes(len(before[3004]))
        before[1062] = bytes(4)

        def assign(data, key, index, value):
            raw = bytearray(data[key])
            dtype = {3003: "<u4", 3030: "u1", 1062: "<u4"}.get(key, "<u2")
            np.frombuffer(raw, dtype)[index] = value
            data[key] = bytes(raw)

        for index in (i, east, far):
            assign(before, 3021, index, 2)
            assign(before, 3030, index, 0xff)
        after = before.copy()
        assign(after, 3003, i, convert.RIVER)
        assign(after, 3003, east, convert.LAND)
        assign(after, 3007, i, 16)
        assign(after, 3021, i, 0)
        assign(after, 3030, i, 0)
        assign(after, 3030, east, 0xbf)  # lose only the westbound edge
        self.assertEqual(repair.verify([cell], before, after), 1)
        for section, index, value in ((3021, i, 2), (3021, far, 3), (3030, east, 255), (3030, far, 254),
                                      (3003, far, convert.LAND), (3007, far, 16), (3012, east, 1), (1062, 0, 1)):
            invalid = after.copy()
            assign(invalid, section, index, value)
            with self.subTest(section=section, index=index), self.assertRaises(repair.Mismatch):
                repair.verify([cell], before, invalid)
        source.layers[convert.PATH][source.grid.cell(201, 200)] = 64
        with self.assertRaises(repair.Mismatch):
            repair.verify([cell], before, after)

    def test_river_round_trip_keeps_animal_links_and_health_even_if_both_trials_change(self):
        repair = convert.RiverPass(self.source())
        unit = convert.TARGET_UNIT_STRIDE
        table = bytearray(2 * unit)
        struct.pack_into("<2H6xBxI40x2H", table, unit + 140, 2, 46, 0, 121, 441, 410)
        struct.pack_into("<2H10xI", table, unit + 726, 1, 2, 401)
        struct.pack_into("<2i", table, unit + 968, 2000, 2000)
        initial = {convert.TARGET_UNITS: bytes(table), convert.TARGET_BUILDINGS: b"",
                   convert.SIGNPOSTS: bytes(convert.ARRIVALS + 16), convert.TREES: bytes(convert.TREE_STRIDE)}
        repair.verify_round_trip(initial, initial.copy())
        for field in (726, 728, 740, 968, 972):
            table[unit + field] ^= 1
            with self.subTest(field=field), self.assertRaises(repair.Mismatch):
                repair.verify_round_trip(initial, {**initial, convert.TARGET_UNITS: bytes(table)})
            table[unit + field] ^= 1

    def test_ram_requires_reciprocal_source_crew_and_fresh_native_ids(self):
        crew = convert.crews
        grid = convert.Grid(200)
        points = [(189, 180), (189, 178), (190, 179), (186, 181), (191, 181)]

        def actor(data, stride, n, gid, point, kind, state):
            at = n * stride
            x, y = point
            offset = 0 if stride == 1044 else 200
            struct.pack_into("<2H6xBxI40x2H", data, at + 140, 2, kind, 1, gid, x + offset, y + offset)
            for word, value in state.items():
                struct.pack_into("<H", data, at + word, value)
            if offset:
                struct.pack_into("<I", data, at + 212, int(grid.target[grid.cell(x, y)]))
                struct.pack_into("<2i", data, at + 968, 12000, 12000)

        source = bytearray(1044 * 6)
        actor(source, 1044, 1, 11, points[0], 59, {948: 4, 950: 4})
        struct.pack_into("<4H4I", source, 1044 + 788, 2, 3, 4, 5, 12, 13, 14, 15)
        for n, point in enumerate(points[1:], 2):
            actor(source, 1044, n, n + 10, point, 30, {**crew.INSIDE, 926: 1})
        plan, = crew.source_crews(source)
        self.assertEqual((plan.player, plan.engine, *plan.origins), (1, *points))
        for index in (1044 + 950, 1044 + 796, 2088 + 150, 2088 + 926):
            altered = bytearray(source)
            altered[index] = 0
            self.assertFalse(crew.source_crews(altered))

        units = bytearray(10_000 * 1168)
        cells, groups = bytearray(641600), bytearray(4500 * 1672)
        actor(units, 1168, 8, 108, points[0], 59, crew.EMPTY)
        struct.pack_into("<H", cells, int(grid.target[grid.cell(*points[0])]) * 2, 8)
        base = {3015: bytes(units), 3010: bytes(cells), 2016: bytes(groups)}
        for n, point in enumerate(points[1:], 9):
            actor(units, 1168, n, n + 100, point, 30, {**crew.OUTSIDE, 726: 9, 728: 7})
            struct.pack_into("<H", cells, int(grid.target[grid.cell(*point)]) * 2, n)
        group = 7 * 1672
        struct.pack_into("<H", groups, group + 24, 2)
        struct.pack_into("<H", groups, group + 56, 15 << 9)
        struct.pack_into("<2H34xH", groups, group + 1510, 65535, 1, 0)
        placed = {3015: units, 3010: cells, 2016: groups}
        bound, receipt = crew.attach((plan,), base, placed, grid)
        self.assertEqual(struct.unpack_from("<4H4I", bound[3015], 8 * 1168 + 788),
                         (9, 10, 11, 12, 109, 110, 111, 112))
        self.assertEqual(bound[3010], base[3010])
        self.assertNotEqual(bound[3010], placed[3010])
        crew.verify(receipt, bound)
        for tag, index in ((3015, 8 * 1168 + 796), (3015, 9 * 1168 + 926), (2016, group + 56), (3010, 42)):
            damaged = bytearray(bound[tag])
            damaged[index] ^= 1
            with self.subTest(tag=tag, index=index), self.assertRaises(ValueError):
                crew.verify(receipt, {**bound, tag: damaged})

    def test_two_tower_crews_keep_separate_groups_and_reject_shared_or_occupied_seats(self):
        crew = convert.crews
        grid = convert.Grid(200)
        centres = [(180, 180), (200, 200)]
        source = bytearray(1044 * 8)
        original = {key: bytearray(data) for key, data in self.flat().items()
                    if key in (3010, 3012, 3030, 4013)}
        original[3015], original[2016] = bytearray(10000 * 1168), bytearray(4500 * 1672)
        original[4013] = bytearray(4000 * 812)

        def cell(x, y):
            return int(grid.target[grid.cell(x, y)])

        def actor(table, stride, n, kind, owner, point, state):
            x, y = point
            at = stride * n
            shift = 200 if stride == 1168 else 0
            struct.pack_into("<2H6xBxI40x2H", table, at + 140, 2, kind, owner, n + 50, x + shift, y + shift)
            struct.pack_into("<I", table, at + 212, cell(x, y))
            struct.pack_into("<2i", table, at + 968, 10000, 10000)
            for i, v in state.items():
                struct.pack_into("<H", table, at + i, v)

        for n, (x, y) in enumerate(centres, 1):
            k = 41 if n == 1 else 61
            actor(source, 1044, n, k, 1, (x, y), {948: 2, 950: 2})
            actor(original[3015], 1168, n, k, 2, (x, y), crew.EMPTY)
            struct.pack_into("<H", original[3010], 2 * cell(x, y), n)
            struct.pack_into("<HH2xH22xHH", original[4013], n * 812 + 208, 2, 77, 2, x + 197, y + 197)
            for dx in (-2, -1, 0, 1, 2):
                struct.pack_into("<H", original[3012], 2 * cell(x + dx, y), n)
                original[3030][cell(x + dx, y)] = 255
            # An assigned engineer can share its engine's cell in SH1.
            a = n * 2 + 1
            for i, point in enumerate(((x, y), (x + 1, y)), a):
                actor(source, 1044, i, 30, 1, point, {**crew.INSIDE, 926: n})
            struct.pack_into("<4H4I", source, n * 1044 + 788, a, a + 1, 0, 0, a + 50, a + 51, 0, 0)
        candidates = crew.source_crews(source, towers=True)
        plans = crew.tower_seats(candidates, original, grid, 2)
        self.assertEqual([p.origins for p in plans], [((x - 1, y), (x + 1, y)) for x, y in centres])
        source_map = SimpleNamespace(grid=grid, scenario={1062: struct.pack("<i", 3)}, markers=b"")
        saved = {**original, **source_map.scenario, 1096: bytes(convert.scenario.MARKER_BYTES)}
        towers = {p: crew.tower_identity(p, original, grid) for p in plans}
        convert.verify_crew_map(source_map, towers, saved)
        for tag, offset in ((4013, 812 + 214), (3012, 2 * cell(181, 180)), (1062, 0), (1096, 1)):
            damaged = bytearray(saved[tag])
            damaged[offset] ^= 1
            with self.subTest(tag=tag, offset=offset), self.assertRaises(crew.CrewMismatch):
                convert.verify_crew_map(source_map, towers, {**saved, tag: damaged})
        self.assertEqual(crew.tower_seats(candidates, original, grid, 1), ())
        struct.pack_into("<H", source, 1044 + 950, 3)
        self.assertEqual(crew.source_crews(source, towers=True), candidates[1:])

        placed = {key: bytearray(original[key]) for key in crew.SECTIONS}
        for n, point in enumerate((p for plan in plans for p in plan.origins), 10):
            group = 1 if n in (10, 11) else n - 10
            leader = 10 if group == 1 else n
            actor(placed[3015], 1168, n, 30, 2, point, {**crew.OUTSIDE, 726: leader, 728: group})
            struct.pack_into("<H", placed[3010], 2 * cell(*point), n)
            at = group * 1672
            struct.pack_into("<H", placed[2016], at + 24, 2)
            placed[2016][at + 57] |= 1 << (n - 8)
            struct.pack_into("<2H34xH", placed[2016], at + 1510, 65535, 1, 0)
        bound, receipt = crew.attach(plans, original, placed, grid)
        crew.verify(receipt, bound)
        self.assertEqual(bound[3010], original[3010])
        self.assertEqual(struct.unpack_from("<4H4I", bound[3015], 1168 + 788), (10, 11, 0, 0, 60, 61, 0, 0))
        for tag, i in ((3015, 10 * 1168 + 926), (3015, 2 * 1168 + 792), (3015, 1168 + 968),
                       (3015, 1168 + 856), (3015, 1168 + 726), (3015, 1168 + 728), (2016, 1672 + 57)):
            damaged = bytearray(bound[tag])
            damaged[i] ^= 1
            with self.subTest(tag=tag, offset=i), self.assertRaises(ValueError):
                crew.verify(receipt, {**bound, tag: damaged})
        placed[3015][1168 + 728] ^= 1
        with self.assertRaisesRegex(crew.CrewMismatch, "leader or group"):
            crew.attach(plans, original, placed, grid)
        placed[3015][1168 + 728] ^= 1
        placed[2016][1672 + 57] |= 1 << (12 - 8)
        with self.assertRaisesRegex(ValueError, "membership"):
            crew.attach(plans, original, placed, grid)

    def test_mixed_controller_returns_the_tower_to_its_owner_without_transferring_the_unit(self):
        crew = convert.crews
        grid = convert.Grid(200)
        cell = int(grid.target[grid.cell(180, 180)])
        buildings = [(4, 77, 1, 177, 177, 0)]
        plans = crew.mixed_towers(buildings, [(41, 4, 180, 180)])
        self.assertEqual(len(plans), 1)
        self.assertFalse(crew.mixed_towers(buildings, [(41, 1, 180, 180), (41, 4, 181, 180)]))
        before = {3010: bytearray(641600), 3012: bytearray(641600), 4013: bytearray(4000 * 812),
                  3015: bytearray(10000 * 1168), 2016: bytes(4500 * 1672)}
        struct.pack_into("<2H6xBxI40x2H", before[3015], 2 * 1168 + 140, 2, 30, 4, 84, 384, 380)
        struct.pack_into("<H", before[3012], 2 * cell, 4)
        struct.pack_into("<HH2xH22xHH", before[4013], 4 * 812 + 208, 2, 77, 1, 377, 377)
        staged = crew.tower_owners(plans, before, grid, restoring=False)
        self.assertEqual(struct.unpack_from("<H", staged, 4 * 812 + 214)[0], 4)
        self.assertEqual(struct.unpack_from("<H", before[4013], 4 * 812 + 214)[0], 1)
        with self.assertRaises(crew.CrewMismatch):
            crew.tower_owners(plans, before, grid, restoring=True)
        placed = {**before, 4013: staged, 3010: bytearray(before[3010]), 3015: bytearray(before[3015])}
        struct.pack_into("<H", placed[3010], 2 * cell, 1)
        struct.pack_into("<2H6xBxI40x2H", placed[3015], 1168 + 140, 2, 41, 4, 83, 380, 380)
        struct.pack_into("<I", placed[3015], 1168 + 212, cell)
        struct.pack_into("<2i", placed[3015], 1168 + 968, 10000, 10000)
        restored = crew.tower_owners(plans, placed, grid, restoring=True)
        self.assertEqual(restored, before[4013])
        saved = {**placed, 4013: restored}
        crew.verify_mixed_towers(plans, before, saved, grid)
        with self.assertRaises(crew.CrewMismatch):
            crew.tower_owners(plans, saved, grid, restoring=False)
        for tag, offset in ((4013, 4 * 812 + 214), (3015, 1168 + 150), (3015, 1168 + 968),
                            (3015, 1168 + 788), (3015, 1168 + 796), (3015, 1168 + 948),
                            (3015, 1168 + 950), (3015, 2 * 1168 + 926),
                            (3010, 2 * cell), (3010, 2 * cell + 2), (3012, 2 * cell)):
            other = bytearray(saved[tag])
            other[offset] ^= 1
            with self.subTest(tag=tag, offset=offset), self.assertRaises(crew.CrewMismatch):
                crew.verify_mixed_towers(plans, before, {**saved, tag: other}, grid)

    def test_unit_rows_keep_stacked_units_and_skip_crews(self):
        table = bytearray(4 + 5 * convert.UNIT_STRIDE)
        for index, inside in ((1, 0), (2, 0), (3, 1)):
            start = 4 + index * convert.UNIT_STRIDE
            struct.pack_into("<H", table, start + 138, 22)
            table[start + 146] = 2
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

    def test_predator_pack_is_retried_only_if_separate_and_count_improves(self):
        source = self.source()
        source.units = [(45, 0, x, y) for x, size in ((164, 2), (180, 4), (196, 3))
                        for y in range(184, 184 + size)]
        clicks = convert.plan_herds(source.units)
        site = convert.omitted_pack(source.units, clicks)
        self.assertEqual(site, (164, 184))
        self.assertIsNone(convert.omitted_pack(source.units[1:], clicks))
        self.assertIsNone(convert.omitted_pack(source.units, clicks + [(45, *site)]))
        grid = source.grid
        at = int(grid.target[grid.cell(*site)])
        ground = self.flat()
        ground[3030] = bytearray(ground[3030])
        ground[3030][at] = 255

        def snapshot(n):
            units = bytearray((n + 1) * 1168)
            for i in range(1, n + 1):
                struct.pack_into("<2H", units, i * 1168 + 140, 2, 45)
            return {**ground, 3015: units}

        base, trial = Path("ground.map"), Path("trial.map")
        for before, after, expected in ((6, 10, trial), (6, 6, base), (6, 12, base), (7, 11, base)):
            editor = Mock()
            editor.save.return_value = trial
            with self.subTest(before=before, after=after), patch.object(
                    convert, "read_target", side_effect=[snapshot(before), snapshot(after)]):
                result = convert.try_extra_pack(source, editor, base, site, lambda _: None)
                self.assertEqual(result, expected)
                self.assertEqual(editor.click.called, before == 6)
                if before == 6 and expected == base:
                    editor.load.assert_called_once_with(base)
                else:
                    editor.load.assert_not_called()

    def test_wildlife_groups_require_reciprocal_links_and_default_orders(self):
        wildlife = convert.wildlife
        units = bytearray(1500 * 1044)
        groups = bytearray(500 * 520)
        for n in (1, 2, 3):
            offset = n * 1044
            struct.pack_into("<HH6xBxI40xHH12xI", units, offset + 140, 2, 45, 0, n + 80, 170 + n, 160, n + 30)
            struct.pack_into("<HH10xI", units, offset + 726, 1, 1, 80)
        struct.pack_into("<I8x2H22x2H", groups, 520 + 12, 80, 2, 14, 1, 3)
        groups[520 + 56] = 14
        herd, = wildlife.read(units, groups, source=True)
        self.assertEqual((herd.site, len(herd.members)), ((171, 160), 3))
        # A rabbit group is a different controller even with identical
        # default orders, leader references and membership bits.
        for n in (1, 2, 3):
            struct.pack_into("<H", units, n * 1044 + 142, 46)
        with self.assertRaises(wildlife.Unsupported):
            wildlife.read(units, groups, source=True)
        struct.pack_into("<H", groups, 520 + 26, 15)
        rabbits, = wildlife.read(units, groups, source=True)
        self.assertEqual(rabbits, herd._replace(kind=46))
        for table, offset in ((groups, 520 + 56), (groups, 520 + 458), (groups, 520 + 496),
                              (units, 1044 + 150), (units, 1044 + 740), (units, 2088 + 726)):
            with self.subTest(offset=offset):
                table[offset] ^= 1
                with self.assertRaises(wildlife.Unsupported):
                    wildlife.read(units, groups, source=True)
                table[offset] ^= 1

    def test_herd_replay_keeps_the_small_pack_and_splits_a_large_grazing_herd(self):
        wildlife = convert.wildlife

        def group(kind, offset, size, second_site=None):
            site = offset, 150
            members = tuple(wildlife.Animal(n, n + 100, second_site if n != offset and second_site else site, offset)
                            for n in range(offset, offset + size))
            return wildlife.Herd(kind, offset, offset + 200, offset, site, members)

        source = (group(44, 100, 20, (105, 150)), group(44, 130, 6),
                  group(45, 155, 3), group(45, 175, 4))
        baseline = (group(44, 100, 12), group(44, 105, 10), group(44, 130, 10), group(45, 155, 4))
        plan = wildlife.Plan(source, baseline)
        self.assertEqual(plan.baseline, (22, 10, 4, 0))
        self.assertIn((45, (175, 150)), plan.clicks(baseline))
        native = (group(44, 100, 9), group(44, 105, 10), group(44, 130, 11),
                  group(45, 155, 4), group(45, 175, 3))
        result = plan.clicks(native)
        self.assertEqual(result[1], (44, (130, 150)))
        self.assertEqual(result[3:], ((45, (175, 150)), (45, (155, 150))))
        self.assertTrue(plan.improves((20, 6, 3, 4)))
        # An improved total cannot justify losing another group, nor can a
        # closer local count justify increasing the overall population error.
        self.assertFalse(plan.improves((20, 6, 5, 2)))
        self.assertFalse(plan.improves((20, 6, 2, 1)))

        # An extra grazer can be erased. Supplying only 19 for the large
        # herd would require a new click, changing the other groups too.
        uneven = (group(44, 100, 9), group(44, 105, 10), group(44, 130, 12))
        self.assertEqual(plan.clicks(uneven)[1], (44, (130, 150)))
        equal = tuple(group(44, i, 10) for i in (100, 130, 160))
        for old, new in ((12, 9), (9, 11)):
            matched = wildlife.Plan(equal, (*equal[:2], group(44, 160, old)))
            measured = (group(44, 100, new), *equal[1:])
            self.assertEqual(matched.clicks(measured)[0], (44, (160, 150)))

    def test_free_build_plans_rabbits_by_area_and_protects_single_group(self):
        wildlife = convert.wildlife

        def herd(x, count, extras=()):
            points = [(x, 185), *((n, 185) for n in extras)]
            members = tuple(wildlife.Animal(i, i, points[i % len(points)], i) for i in range(count))
            return wildlife.Herd(46, x, x + 100, 0, points[0], members)

        # Six native clicks from the old distance-based plan produced 104
        # rabbits instead of 78. A single group can cover the smallest area.
        source = (herd(75, 32, (73, 78, 74)), herd(195, 27, (193, 197)), herd(325, 19, (323,)))
        old = (herd(73, 15), herd(193, 18), herd(323, 20), herd(197, 16), herd(78, 20), herd(74, 15))
        plan = wildlife.Plan(source, old, free_build_site=lambda p: True)
        self.assertEqual(plan.baseline, (50, 34, 20))
        self.assertEqual(plan.clicks(old), ((46, (75, 185)), (46, (78, 185)), (46, (195, 185)),
                                           (46, (197, 185)), (46, (325, 185))))
        sample = (herd(75, 15), herd(78, 19), herd(195, 18), herd(197, 16), herd(325, 14))
        self.assertEqual(plan.clicks(sample)[1], (46, (325, 185)))
        self.assertTrue(plan.improves((32, 27, 19)))
        self.assertFalse(plan.improves((32, 27, 21)))
        # Equal-sized sites must keep a previously exact single placement.
        tied = (herd(110, 19), herd(140, 19))
        short = (herd(110, 15), herd(140, 19))
        equal = wildlife.Plan(tied, short, free_build_site=lambda p: True)
        self.assertEqual(equal.clicks(short), ((46, (110, 185)), (46, (140, 185))))
        for size, sites in ((21, 1), (22, 2), (36, 2), (37, 3), (42, 3)):
            with self.subTest(size=size):
                layout = wildlife.Plan((herd(90, size, (91, 92)),), (), free_build_site=lambda p: True)
                self.assertEqual(len(layout.clicks(())), sites)
        with self.assertRaises(wildlife.Unsupported):
            wildlife.Plan((herd(90, 43, (91, 92)),), (), free_build_site=lambda p: True)
        with self.assertRaises(wildlife.Unsupported):
            wildlife.Plan(source, old, free_build_site=lambda p: p[0] != 75)
        with self.assertRaises(wildlife.Unsupported):
            wildlife.Plan(source, old, free_build_site=lambda p: p[0] in (75, 195, 325))
        with self.assertRaises(wildlife.Unsupported):
            wildlife.Plan(source, old)

    def test_wildlife_replay_detects_a_changed_first_building_and_plant(self):
        replay = object.__new__(convert.WildlifePass)
        replay.free_build = True
        buildings = bytearray(convert.BUILDING_STRIDE * 2)
        struct.pack_into("<HH", buildings, 0xd0, 2, 52)
        struct.pack_into("<2H", buildings, 0xee, 405, 438)
        plants = bytearray(convert.TREE_STRIDE * 2)
        struct.pack_into("<H", plants, convert.TREE_STRIDE + convert.TREE_KIND, 10)
        struct.pack_into("<2H2xI", plants, convert.TREE_STRIDE + 98, 404, 411, 123)
        posts = bytearray(convert.ARRIVALS + 16)
        struct.pack_into("<i", posts, convert.ARRIVAL_COUNT, 1)

        def state():
            return replay.ground_data({convert.TARGET_BUILDINGS: bytes(buildings), convert.TREES: bytes(plants),
                                       convert.SIGNPOSTS: bytes(posts)})

        saved = state()
        for table, offset in ((buildings, 0xee), (plants, convert.TREE_STRIDE + 104), (posts, convert.ARRIVALS)):
            table[offset] ^= 1
            self.assertNotEqual(state(), saved)
            table[offset] ^= 1
        plants[convert.TREE_STRIDE + 20] ^= 1
        self.assertEqual(state(), saved)

    def test_better_herd_save_survives_failed_order_and_failed_exact_reload(self):
        wildlife = convert.wildlife

        def groups(grazers, predators):
            return (wildlife.Herd(44, 1, 101, 1, (160, 151), (grazer,) * grazers),
                    wildlife.Herd(45, 2, 102, 20, (167, 183), (predator,) * predators))

        grazer = wildlife.Animal(1, 11, (160, 151), 1)
        predator = wildlife.Animal(20, 21, (167, 183), 2)
        prior = groups(12, 3)
        plan = wildlife.Plan(groups(10, 4), prior)
        for later in (wildlife.Unsupported("blocked"), (Path("exact"), groups(10, 4), b"")):
            with self.subTest(later=type(later).__name__):
                replay = object.__new__(convert.WildlifePass)
                replay.converted = Path("ordinary")
                replay.place = Mock(side_effect=[(Path("better"), groups(11, 4), b""), later])
                replay.trim = Mock(side_effect=wildlife.Unsupported("moved"))
                validated = Mock()
                editor = replay.editor = object.__new__(convert.Editor)
                editor.pre_init = Mock()
                editor.load_map = Mock(return_value=0)
                editor.ticks = SimpleNamespace(camera={"paused": 0})

                def validate(path, *_):
                    if path == Path("exact"):
                        return convert.WildlifePass.verify(replay, path, (), b"")
                    self.assertEqual(path, Path("better"))
                    return validated

                replay.verify = validate
                result = replay.replay(plan, prior)
                self.assertEqual(result["accepted"], (11, 4))
                self.assertEqual(len(result["rejected"]), 2)
                validated.replace.assert_called_once_with(replay.converted)

        # A guard failure is not a normal rejection. Do not try another map.
        buffer = Mock()
        buffer.check.side_effect = ValueError("damaged reply")
        with patch.object(convert.native, "_GuardedBuffer", return_value=buffer):
            with self.assertRaisesRegex(ValueError, "damaged reply"):
                replay.accept((Path("exact"), (), b"", (10, 4)), {})

    def test_trim_rechecks_all_occupants_after_the_native_tick(self):
        wildlife = convert.wildlife
        a, b = (170, 190), (171, 190)
        leader = wildlife.Animal(1, 81, a, 1)
        second = wildlife.Animal(2, 82, b, 2)
        third = wildlife.Animal(3, 83, b, 2)
        herd = wildlife.Herd(44, 1, 80, 1, a, (leader, second, third))
        # Waiting for a stack to separate may move a follower. Swapping
        # the leader or silently replacing a member changes the herd.
        moved = second._replace(point=(172, 190), cell=3)
        check = convert.WildlifePass.check_movement
        check((herd,), (herd._replace(members=(leader, moved, third)),))
        for changed in (herd._replace(leader=2, site=b),
                        herd._replace(members=(leader, moved._replace(identity=89), third))):
            with self.assertRaises(wildlife.Unsupported):
                check((herd,), (changed,))
        final = herd._replace(members=(leader,))
        plan = wildlife.Plan((final,), (herd,))
        chosen = plan.trim((herd,), lambda *_: True)
        self.assertEqual(chosen, {b: (second, third)})
        self.assertFalse(plan.trim((herd,), lambda *_: False))
        before, after = struct.pack("<3H", 0, 1, 2), struct.pack("<3H", 0, 1, 0)
        wildlife.verify_trim((herd,), (final,), chosen, before, after)
        with self.assertRaises(wildlife.Unsupported):
            wildlife.verify_trim((herd,), (herd._replace(members=(leader, third)),), {b: (second,)}, before, after)
        with self.assertRaises(wildlife.Unsupported):
            wildlife.verify_trim((herd,), (final,), chosen, before, bytes(len(before)))
        with self.assertRaises(wildlife.Unsupported):
            wildlife.verify_trim((herd,), (final._replace(identity=82),), chosen, before, after)

    def test_rocky_herd_click_needs_a_reciprocal_source_route_and_a_clear_native_exit(self):
        src = self.source()
        src.markers = b""
        grid = src.grid
        cells = [grid.cell(x, 200) for x in range(200, 204)]
        src.layers[convert.PATH][cells] = [4, 68, 68, 64]
        target = {tag: bytearray(v) for tag, v in self.flat().items()}
        a, b, c, d = (int(grid.target[i]) for i in cells)
        target[3003][a * 4] = convert.ROCKY
        target[3003][b * 4] = convert.ROCKY
        target[3030][c], target[3030][d] = 4, 64
        # The last tile is the only exit and another herd's original site.
        points = [(45, 200, 200), (44, 203, 200)]
        moved, changes, blocked = convert.adjust_herds(src, target, points)
        self.assertEqual(moved, [(45, 202, 200), points[1]])
        self.assertEqual(changes, [{"kind": 45, "from": (200, 200), "to": (202, 200)}])
        self.assertEqual(blocked, [])
        for tag, offset, value in ((3030, d, 0), (3010, 2 * c, 1), (3012, 2 * b, 2), (3005, c, 48)):
            changed = bytearray(target[tag])
            changed[offset] = value
            with self.subTest(tag=tag):
                self.assertEqual(convert.adjust_herds(src, {**target, tag: changed}, points),
                                 (points, [], [points[0]]))
        src.layers[convert.PATH][cells[1]] = 4
        self.assertEqual(convert.adjust_herds(src, target, points), (points, [], [points[0]]))

    def test_keeps_use_the_crusader_keep_with_the_same_courtyard(self):
        rows = [(1, 10, 1, 60, 60, 0), (2, 42, 1, 50, 50, 0), (3, 43, 2, 80, 80, 0), (4, 44, 3, 90, 90, 0),
                (5, 47, 1, 10, 10, 0), (6, 71, 1, 52, 57, 0)]
        placements, held, substituted = convert.plan_buildings(self.source(rows))
        self.assertEqual(placements, [(42, 61, 1, 50, 50), (43, 61, 2, 81, 82), (44, 62, 3, 90, 90), (10, 52, 1, 60, 60)])
        self.assertEqual(held, Counter({"building type 47": 1}))
        self.assertEqual(substituted, Counter({"keep 3 as keep 2": 1, "keep 4 as keep 2": 1}))

    def test_saved_building_fields_do_not_change_site_counts(self):
        # One shifted keep, a turned gate, a changed owner, a pond,
        # a duplicate source site and a wooden gate for which no facing is known.
        rows = [(1, 43, 2, 170, 170, 0), (2, 45, 2, 190, 190, 80), (3, 46, 3, 200, 200, 81),
                (4, 39, 1, 210, 210, 24), (5, 104, 1, 215, 215, 25), (6, 100, 1, 220, 220, 8),
                (7, 67, 3, 222, 222, 0), (8, 67, 3, 222, 222, 0), (9, 47, 1, 230, 230, 0)]
        # The target's first record starts at byte zero. Give gates a conflicting
        # variant word so that matching the wrong field cannot pass this check.
        placed = [(41, 2, 171, 172, 0, 0), (45, 2, 190, 190, 81, 80), (46, 1, 200, 200, 81, 80),
                  (39, 0, 210, 210, 0, 25), (104, 0, 215, 215, 0, 346), (100, 1, 221, 220, 0, 8),
                  (67, 3, 222, 222, 0, 99)]
        table = bytearray(812 * len(placed))
        for index, (kind, owner, x, y, turn, look) in enumerate(placed):
            start = 812 * index
            struct.pack_into("<2H", table, start + 0xD0, 2, kind)
            struct.pack_into("<H", table, start + 0xD6, owner)
            struct.pack_into("<2H", table, start + 0xEE, x + 200, y + 200)
            struct.pack_into("<H", table, start + 0x102, turn)
            struct.pack_into("<H", table, start + 0x29C, look)

        sites, fields = convert.compare_buildings(rows, bytes(table))
        self.assertEqual(sites, {"source": 9, "matched": 6, "missing_types": {100: 1, 67: 1, 47: 1}, "extra_types": {100: 1}})
        self.assertEqual(fields["owner"], {"source": 9, "matched": 3, "missing_site": 3,
                                           "different_by_type": {46: 1, 39: 1, 104: 1},
                                           "unknown_source_by_type": {}, "unknown_saved_by_type": {}})
        self.assertEqual(fields["gate_facing"], {"source": 2, "matched": 1, "missing_site": 0,
                                                 "different_by_type": {45: 1},
                                                 "unknown_source_by_type": {}, "unknown_saved_by_type": {}})
        self.assertEqual(fields["variant"], {"source": 3, "matched": 1, "missing_site": 1,
                                            "different_by_type": {39: 1},
                                            "unknown_source_by_type": {}, "unknown_saved_by_type": {}})

    def test_pond_looks_use_only_observed_crusader_save_codes(self):
        # Each pair is a source look and the recorded value after a native
        # save/reload. Raw source zero is not a valid saved pond variant.
        pairs = ((0, 321), (25, 346), (50, 371), (86, 407), (122, 443), (186, 507), (250, 571), (331, 652))

        def compare(kind, source, saved):
            table = bytearray(812)
            struct.pack_into("<2H", table, 0xD0, 2, kind)
            struct.pack_into("<2H", table, 0xEE, 400, 400)
            struct.pack_into("<H", table, 0x29C, saved)
            _, fields = convert.compare_buildings([(1, kind, 1, 200, 200, source)], bytes(table))
            return fields["variant"]

        for source, saved in pairs:
            with self.subTest(source=source, saved=saved):
                self.assertEqual(compare(104, source, saved)["matched"], 1)
        self.assertEqual(compare(104, 25, 321)["different_by_type"], {104: 1})
        for saved in (0, 322, 331):
            with self.subTest(unknown=saved):
                self.assertEqual(compare(104, 0, saved)["unknown_saved_by_type"], {104: 1})
        self.assertEqual(compare(66, 0, 0)["matched"], 1)
        self.assertEqual(compare(66, 0, 321)["unknown_saved_by_type"], {66: 1})

    def test_duplicate_sites_prefer_matching_values_and_exclude_unknown_source_codes(self):
        rows = [(1, 66, 1, 200, 200, 4), (2, 66, 2, 200, 200, 0), (3, 66, 3, 200, 200, 999)]
        table = bytearray(812)
        struct.pack_into("<2H", table, 0xD0, 2, 66)
        struct.pack_into("<H", table, 0xD6, 2)
        struct.pack_into("<2H", table, 0xEE, 400, 400)
        sites, fields = convert.compare_buildings(rows, bytes(table))
        self.assertEqual(sites["matched"], 1)
        self.assertEqual(fields["owner"]["matched"], 1)
        self.assertEqual(fields["variant"], {"source": 3, "matched": 1, "missing_site": 1,
                                            "different_by_type": {}, "unknown_source_by_type": {66: 1},
                                            "unknown_saved_by_type": {}})
        self.assertEqual(convert.compare_buildings(reversed(rows), bytes(table)), (sites, fields))

    def test_moat_is_dug_in_squares_that_stay_inside_it(self):
        block = [(x, y) for x in range(10, 17) for y in range(20, 24)]
        self.assertTrue(all(11 <= x <= 15 and 21 <= y <= 22 for x, y in convert.plan_moat(block)))
        dug = {(x + dx, y + dy) for x, y in convert.plan_moat(block + [(17, 20)]) for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
        self.assertEqual(dug, set(block) | {(17, 20), (17, 21), (17, 22)})

    def test_dense_moat_keeps_coverage_and_edge_tie_breaks(self):
        square = [(x, y) for y in range(10, 16) for x in range(10, 16)]
        # The four corners require four distinct clicks. They suffice for all 36 tiles.
        self.assertEqual(convert.plan_moat(square), [(11, 11), (14, 11), (11, 14), (14, 14)])
        # The second click can overlap two wanted tiles either way. Prefer two
        # uncovered tiles to avoid an extra click and its unwanted spill.
        self.assertEqual(convert.plan_moat([(10, 10), (11, 10), (13, 10), (14, 11)]), [(10, 9), (13, 10)])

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

    def test_farm_squares_stop_at_the_diamond_edge(self):
        source = self.source([(1, 32, 1, 200, 0, 0), (2, 30, 1, 190, 200, 0), (3, 19, 1, 190, 209, 0)], size=400)
        source.layers[convert.VISUAL][:] = 4
        ground = convert.crusader_ground(source)
        x, y = source.grid.xy.T
        farms = ((x >= 200) & (x < 210) & (y < 10)) | ((x >= 190) & (x < 199) & (y >= 200) & (y < 209))
        np.testing.assert_array_equal(ground, np.where(farms, convert.GRASS, 4))
        self.assertTrue((source.layers[convert.VISUAL] == 4).all())

    def test_native_plant_readback_counts_orchards_and_distinguishes_wrong_or_invalid_markers(self):
        source = self.source([(1, 32, 1, 200, 200, 0)])
        source.path, source.size = Path("orchard.map"), 160
        source.header = {"kind": "invasion", "multiplayer": False}
        source.orders, source.scenario, source.scenario_report = [], {}, {}

        def records(kinds):
            data = bytearray((len(kinds) + 1) * convert.TREE_STRIDE)
            for index, kind in enumerate(kinds, 1):
                struct.pack_into("<H", data, index * convert.TREE_STRIDE + convert.TREE_KIND, kind)
            return bytes(data)

        cells = [source.grid.cell(x, 200) for x in range(200, 209)]
        source.trees = records([15, 15, 1, 2, 2, 3])
        source.layers[convert.MARKER][cells] = [1, 2, 3, 4, 5, 6, 99, 0, 2001]
        saved = self.flat()
        markers = np.zeros(len(convert.diamond(convert.TARGET_SIZE)), "<u2")
        # One orchard tree survived under another ID. A different kind on the
        # same cell still counts toward aggregate coverage, but fails the kind check.
        markers[source.grid.target[cells]] = [3, 0, 1, 0, 4001, 88, 0, 2, 0]
        logic = np.zeros(len(markers), "<u4")
        logic[source.grid.target[cells[3]]] = convert.ROCKY
        saved[convert.MARKER + 2000], saved[convert.LOGIC + 2000] = markers.tobytes(), logic.tobytes()
        saved[convert.TREES] = records([2, 3, 15])
        saved[convert.TARGET_UNITS] = saved[convert.TARGET_GROUPS] = b""

        def read_target(path, *identities):
            return {key: saved[key] for key in identities}

        with patch.object(convert, "read_target", read_target), patch.object(convert.scenario, "read_header", return_value=source.header):
            result = convert.compare(source, Path("converted.map"), Counter({"building type 47": 1}), Counter())
        self.assertEqual(result["cells"]["trees and plants"], {"source": 7, "matched": 3, "extra": 1})
        self.assertEqual(result["held"], {"plant type 15": 1, "plant type 0": 1, "building type 47": 1})
        self.assertEqual(result["building_fidelity"]["owner"]["missing_site"], 1)
        plants = result["plants"]
        self.assertEqual(plants[15], {"source": 2, "matched": 1, "extra": 0, "missing": {"no editor tool": 1}})
        self.assertEqual(plants[1]["missing"], {"different plant type": 1})
        self.assertEqual(plants[2]["missing"], {"rocky cell": 1, "large rock marker": 1})
        self.assertEqual(plants[2]["extra"], 1)
        self.assertEqual(plants[3]["missing"], {"invalid target record": 1})
        self.assertEqual(plants[0]["missing"], {"invalid source record": 1})

    def test_groups_keep_the_orders_of_their_soldiers(self):
        units, groups = bytearray(4 + 1044 * 4), bytearray(520 * 3)
        for number, kind, owner, x, y in ((1, 24, 2, 50, 60), (2, 22, 2, 90, 90), (3, 24, 0, 10, 10)):
            at = 4 + number * 1044
            struct.pack_into("<H", units, at + 138, kind)
            units[at + 146] = owner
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
            placed[number * 1168 + 150] = owner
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

    def test_defenders_keep_the_platform_and_reserve_the_equipment_site(self):
        source = self.source()
        source.units = [(22, 1, 200, 200), (22, 1, 201, 201), (41, 1, 201, 201)]
        plan = convert.Battlements(source, self.flat())
        cell = source.grid.cell
        for a, b in ((200, 200), (201, 201), (200, 201), (201, 200), (202, 201)):
            i = cell(a, b)
            source.layers[convert.LOGIC][i] = 0x10000000
            plan.logic[i], plan.building[i], plan.path[i] = 0x10000000, 7, 255
        # The corner becomes solid, and the nearer platform to its east belongs to another tower.
        plan.logic[cell(200, 200)], plan.path[cell(200, 200)] = 0x400, 0
        plan.building[cell(201, 200)] = 8
        self.assertEqual([plan.position(*u) for u in source.units], [(200, 201), (202, 201), (201, 201)])
        self.assertEqual(len(plan.moves), 2)

    def test_full_tower_uses_only_an_adjoining_friendly_wall_within_one_step(self):
        source = self.source()
        cell = source.grid.cell
        source.layers[convert.LOGIC][cell(200, 200)] = 0x10000000
        plan = convert.Battlements(source, self.flat())
        plan.building[cell(200, 200)] = 4
        at = cell(201, 200)
        plan.logic[at], plan.path[at], plan.height[at] = convert.WALL, 255, 10
        self.assertEqual(plan.position(22, 2, 200, 200), (200, 200))
        plan.owner[at], plan.height[at] = 1, 80
        self.assertEqual(plan.position(22, 2, 200, 200), (200, 200))
        plan.height[at] = 10
        self.assertEqual(plan.position(22, 2, 200, 200), (201, 200))

    def test_blocked_wall_position_requires_an_unoccupied_wall_at_same_level_and_owner(self):
        source = self.source()
        plan = convert.Battlements(source, self.flat())
        cell = source.grid.cell
        source.layers[convert.LOGIC][cell(200, 200)] = convert.WALL
        for x, y in ((200, 199), (199, 200), (200, 201), (201, 200)):
            i = cell(x, y)
            plan.logic[i], plan.path[i], plan.height[i] = convert.WALL, 255, 8
        plan.owner[cell(200, 199)] = 1
        plan.height[cell(199, 200)] = 7
        plan.occupied[cell(200, 201)] = 3
        self.assertEqual(plan.position(22, 1, 200, 200), (201, 200))
        self.assertEqual(plan.position(23, 1, 200, 200), (200, 200))
        self.assertEqual(len(plan.moves), 1)
        source.layers[convert.LOGIC][cell(200, 200)] |= 0x400000
        self.assertEqual(plan.position(23, 1, 200, 200), (199, 200))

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
