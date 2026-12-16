"""Synthetic adjacent gate placement and persisted gate checks. No game files needed."""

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
    import sh1de_gate_transport as gates
    import sh1de_tower_access as access
except ImportError as error:
    if error.name != "numpy":
        raise
    np = None


@unittest.skipIf(np is None, "The map converter needs numpy.")
class GateTransport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.grid = c.Grid(160)

    def board(self):
        def empty(dtype):
            return np.zeros(len(self.grid.xy), dtype)

        return access.Board(self.grid, [], logic=empty("<u4"), height=empty("u1"), ground=empty("u1"),
                            owner=empty("u1"), marker=empty("<u2"), building=empty("<u2"),
                            unit=empty("<u2"), path=empty("u1"))

    def xy(self, along, across=0):
        return (201 + along, 201 + across) if self.g.face == 80 else (201 + across, 201 + along)

    def cell(self, *point):
        return self.grid.cell(*self.xy(*point))

    def link(self, board, *points):
        for a, b in zip(points, points[1:]):
            x, y = self.xy(*a)
            u, v = self.xy(*b)
            d = access.SIDES.index((u - x, v - y))
            board.path[self.cell(*a)] |= 1 << d
            board.path[self.cell(*b)] |= 1 << ((d + 4) % 8)

    def passage(self, board, sign, *, opened):
        # The 5x5 roof stays connected even with both ground entrances sealed.
        if board is self.saved:
            self.link(board, *((sign * u, 0) for u in range(-2, 2)))
        for v in range(-2, 3):
            self.link(board, *((sign * u, v) for u in range(2, 7)))
        self.link(board, *((4 * sign, v) for v in range(-2, 3)))
        self.link(board, (7 * sign, 0), (8 * sign, 0))
        if opened:
            self.link(board, (sign, 0), (2 * sign, 0))
            self.link(board, (6 * sign, 0), (7 * sign, 0))

    def site(self, face=80, state=0, sides=(1,)):
        self.g = gates.Gate(1, 2, 200, 200, face, 200, 200, state)
        self.old, self.saved = self.board(), self.board()
        self.buildings, self.towers = {}, {}
        self.old.building[list(gates.square(self.grid, 200, 200, 3))] = 1
        for slot, cross in ((2, -3), (3, 2)):
            point = self.xy(-1, cross)
            self.buildings[slot] = (74, 2, *point)
            self.towers[(2, *point)] = slot + 3
            self.old.building[list(gates.square(self.grid, *point, 2))] = slot
            self.saved.building[list(gates.square(self.grid, *point, 3))] = slot + 3
        for sign in (-1, 1):
            if state == 0:
                self.link(self.old, (sign, 0), (2 * sign, 0))
        for sign in sides:
            self.passage(self.old, sign, opened=state == 0)
            self.passage(self.saved, sign, opened=True)

    def candidate(self, **changes):
        return gates.candidate(replace(self.g, **changes), self.old, self.saved, self.buildings, self.towers)[0]

    def bypass(self):
        # Travel on plain ground around the tower pair, without entering the 5x5 gate.
        self.link(self.saved, (1, 0), (0, 0), (-1, 0), (-2, 0),
                  *((-2, v) for v in range(1, 6)), *((u, 5) for u in range(-1, 8)),
                  *((7, v) for v in range(4, -1, -1)))

    def test_source_layout_and_both_travel_axes(self):
        for face, sign, state, anchor in ((80, 1, 0, (203, 199)), (80, -1, 2, (195, 199)),
                                          (81, 1, 2, (199, 203)), (81, -1, 0, (199, 195))):
            with self.subTest(face=face, sign=sign, state=state):
                self.site(face, state, (sign,))
                table = bytearray(712 * 3)
                struct.pack_into("<H", table, 712 + 0x102, face)
                struct.pack_into("<hH", table, 712 + 0x10C, 200, 200)
                table[712 + 0x2A2] = state
                buildings = [(1, 47, 2, 200, 200, 0), (2, 74, 2, 201, 203, 0)]
                self.assertEqual(list(gates.read_gates(table, buildings)), [self.g])
                p = self.candidate()
                self.assertEqual(p.anchor, anchor)
                self.assertEqual(p.exits, (self.cell(sign), self.cell(7 * sign)))
                self.assertEqual(p.flanks, {5, 6})
                self.assertEqual(p.report()["closed"], state == 2)
                self.assertIsNone(self.candidate(state=2 - state))

    def test_require_one_clear_side_matching_towers_and_no_bypass(self):
        self.site(sides=(-1, 1))
        self.assertIsNone(self.candidate())
        self.site()
        for layer, cell, value in ((self.saved.marker, self.cell(3), 1), (self.old.height, self.cell(5), 9),
                                   (self.old.unit, self.cell(0), 7), (self.saved.unit, self.cell(7), 7),
                                   (self.saved.building, self.cell(0, 2), 9), (self.saved.path, self.cell(4), 0),
                                   (self.saved.path, self.cell(0), 0), (self.saved.path, self.cell(8), 0)):
            previous, layer[cell] = layer[cell], value
            self.assertIsNone(self.candidate())
            layer[cell] = previous
        self.saved.occupants[self.cell(3)].append((22, 2))
        self.assertIsNone(self.candidate())
        self.saved.occupants.clear()
        self.assertIsNotNone(self.candidate())
        self.bypass()
        self.assertIsNone(self.candidate())

    def test_reports_keep_overlaps_and_unsupported_gates_out_of_accepted_sites(self):
        self.site()
        buildings = [(n, *record, 0) for n, record in self.buildings.items()]
        targets = {slot: (74, *key, 0) for key, slot in self.towers.items()}
        invalid = replace(self.g, x=180, face=0)
        plans, skipped = gates.plan([invalid, self.g], self.old, self.saved, buildings, targets)
        self.assertEqual([p.report()["source"] for p in plans], [(200, 200)])
        self.assertEqual([item["source"] for item in skipped], [(180, 200)])
        overlap, held = gates.plan([self.g, self.g], self.old, self.saved, buildings, targets)
        self.assertEqual((overlap, len(held)), ([], 2))
        self.assertEqual(len(plans), 1)
        self.assertEqual(len(skipped), 1)

    def test_match_new_slots_by_gate_identity_and_protect_existing_buildings(self):
        self.site()
        first = self.candidate()
        self.site(81, 2, (-1,))
        second = self.candidate()
        before = {2: (74, 2, 200, 198, 0)}
        placed = {**before, 9: (46, 2, *second.anchor, 81), 7: (46, 2, *first.anchor, 80)}
        self.assertEqual(gates.additions([first, second], before, placed), {7: first, 9: second})
        for wrong in ((45, 2, *first.anchor, 80), (46, 1, *first.anchor, 80), (46, 2, *first.anchor, 81),
                      (46, 2, *second.anchor, 80)):
            with self.assertRaises(access.Mismatch):
                gates.additions([first, second], before, {**placed, 7: wrong})
        with self.assertRaises(access.Mismatch):
            gates.additions([first, second], before, {**placed, 2: (74, 1, 200, 198, 0)})

    def test_preserve_building_ids_health_and_original_gate_state(self):
        records = {1: (74, 2, 200, 198, 0), 7: (45, 2, 200, 200, 81), 8: (46, 1, 201, 205, 80)}
        original = bytes(9 * 812)
        for n, fields in ((1, (216, 270)), (7, (217, 268, 674)), (8, (219, 271, 674))):
            for field in fields:
                changed = bytearray(original)
                changed[812 * n + field] = 1
                with self.subTest(slot=n, field=field), self.assertRaises(access.Mismatch):
                    gates.verify_state(records, original, changed)
        changed = bytearray(original)
        changed[812 * 7 + 675] = 1  # Native animation counter, not a closure change.
        gates.verify_state(records, original, changed)

    def test_stone_damage_matches_by_owner_position_facing_and_kind(self):
        source = [(1, 45, 5, 203, 240, 80), (2, 46, 1, 234, 152, 81), (3, 46, 2, 148, 176, 80)]
        old = bytearray(4 * 712)
        table = bytearray(9 * 812)
        slots = {}
        for (i, *site), n, hp, default in zip(source, (7, 2, 4), (1986, 1999, 2000), (2000, 1000, 1000)):
            slots[n] = tuple(site)
            struct.pack_into("<H", old, i * 712 + 258, site[-1])
            struct.pack_into("<HH", old, i * 712 + 268, hp, 2000)
            struct.pack_into("<HH", table, n * 812 + 268, default, default)
        records = list(gates.read_gates(old, source))
        changes, skipped = gates.stone_health(records, slots, table)
        self.assertFalse(skipped)
        # The SH1 loader also starts intact legacy small gates at 1000.
        # Preserve the damaged one without making the intact one stronger.
        self.assertEqual(set(changes), {2, 7})
        result = gates.with_health(table, changes)
        expected = table.copy()
        for n, values in ((7, (1986, 2000)), (2, (1999, 2000)), (4, (1000, 1000))):
            struct.pack_into("<HH", expected, n * 812 + 268, *values)
        self.assertEqual(result, expected)
        self.assertEqual(gates.stone_health(records, slots, result), ({}, []))
        self.assertEqual(gates.stone_health(records[:1] * 2, slots, table)[0], {})
        for field in ("owner", "x", "y", "face", "state", "kind", "current"):
            with self.subTest(field=field):
                wrong = replace(records[0], **{field: 2 if field == "state" else 0})
                planned, held = gates.stone_health([wrong], slots, table)
                self.assertFalse(planned)
                self.assertEqual(len(held), 1)
        self.assertFalse(gates.stone_health(records[:1], {**slots, 8: slots[7]}, table)[0])
        struct.pack_into("<H", table, 7 * 812 + 268, 100)
        self.assertFalse(gates.stone_health(records[:1], slots, table)[0])

    def tower_pair(self, kind, frame, side, current, maximum):
        self.old, self.saved = self.board(), self.board()
        self.source = bytearray(712 * 2)
        self.table = bytearray(812 * 4)
        cells = list(gates.square(self.grid, 200, 201, side))
        for table, board, stride, slot, offset, hp in (
                (self.source, self.old, 712, 1, 0, current), (self.table, self.saved, 812, 3, 200, maximum)):
            at = stride * slot
            struct.pack_into("<II", table, at, frame, 52)
            struct.pack_into("<HH2xHI", table, at + 208, 2, kind, 1, 100 + slot)
            struct.pack_into("<HH6xI", table, at + 238, 200 + offset, 201 + offset, side)
            struct.pack_into("<hH", table, at + 268, hp, maximum)
            board.building[cells] = slot
            board.logic[cells] = 0x10008000
        self.slots = c.BuildingPass.buildings({4013: self.table})
        self.rows = list(c.building_rows(self.source, 712, looks=True))

    def tower_changes(self):
        towers = gates.damaged_towers(self.source, self.rows)
        return gates.tower_health(towers, self.old, self.saved, self.slots, self.table)

    def test_stone_tower_damage_changes_only_current_hp_after_paired_reload(self):
        trial = c.StoneTowerPass(SimpleNamespace(grid=self.grid))
        for form in ((77, 136, 6, 430, 1600), (76, 61, 5, 180, 1200)):
            with self.subTest(kind=form[0]):
                self.tower_pair(*form)
                changes, held = self.tower_changes()
                self.assertEqual((list(changes), held), ([3], []))
                expected = bytearray(self.table)
                struct.pack_into("<h", expected, 3 * 812 + 268, form[3])
                self.assertEqual(gates.with_tower_damage(self.table, changes), expected)
                before = {4013: bytes(self.table), 3015: bytes(c.TARGET_UNIT_STRIDE * 2), 3007: bytes(2),
                          c.SIGNPOSTS: bytes(c.ARRIVALS + 16), c.TREES: bytes(c.TREE_STRIDE)}
                after = {**before, 4013: bytes(expected)}
                self.assertEqual(trial.verify(changes, before, after)[0]["current"], form[3])
                for rejected in (before, {**after, 3015: bytes(c.TARGET_UNIT_STRIDE * 3)},
                                 {**after, 4013: b"\1" + after[4013][1:]}):
                    with self.assertRaises(access.Mismatch):
                        trial.verify(changes, before, rejected)
                with self.assertRaises(access.Mismatch):
                    trial.verify(changes, after, after)

    def test_stone_towers_require_matching_pristine_vacant_native_form(self):
        for current, maximum in ((0, 1200), (1200, 1200), (180, 2000), (2000, 2000)):
            self.tower_pair(76, 61, 5, current, maximum)
            self.assertEqual(self.tower_changes(), ({}, []))
        self.tower_pair(76, 61, 5, 180, 1200)
        self.rows *= 2
        self.assertEqual(self.tower_changes(), ({}, []))
        self.rows.pop()
        self.slots[2] = self.slots[3]
        self.assertFalse(self.tower_changes()[0])
        del self.slots[2]
        for table, at in ((self.source, 712), (self.table, 3 * 812)):
            for field in (0, 4, 210, 214, 238, 248, 270):
                with self.subTest(slot=at, field=field):
                    table[at + field] ^= 1
                    self.assertFalse(self.tower_changes()[0])
                    table[at + field] ^= 1
        cell = self.grid.cell(202, 203)
        for board in (self.old, self.saved):
            for layer in (board.logic, board.building, board.unit, board.marker):
                layer[cell] ^= 1
                self.assertFalse(self.tower_changes()[0])
                layer[cell] ^= 1
            board.occupants[cell].append((22, 1))
            self.assertFalse(self.tower_changes()[0])
            board.occupants.clear()
        self.assertTrue(self.tower_changes()[0])
        struct.pack_into("<h", self.table, 3 * 812 + 268, 1199)
        self.assertFalse(self.tower_changes()[0])

    def closure_site(self, face=80):
        # Small stone gate footprint. The transverse wall access and
        # a defender on a doorway must survive closure of the two ground edges.
        self.g = gates.Gate(6, 5, 199, 199, face, 1000, 1000, 2, 46)
        self.old, self.saved = self.board(), self.board()
        self.slots = {3: (46, 5, 199, 199, face)}
        self.table = bytearray(4 * 812)
        at = 3 * 812
        struct.pack_into("<HH2xHI", self.table, at + 208, 2, 46, 5, 45)
        struct.pack_into("<HH6xI", self.table, at + 238, 399, 399, 5)
        struct.pack_into("<H", self.table, at + 258, face)
        struct.pack_into("<hH", self.table, at + 268, 1000, 1000)
        cells = list(gates.square(self.grid, 199, 199, 5))
        for board, slot in ((self.old, 6), (self.saved, 3)):
            board.building[cells] = slot
            board.owner[cells] = 4
            board.logic[cells] = 0x100
            board.logic[self.cell(0)] = 0x8100
            board.occupants[self.cell(2)].append((30, 5))
            for v in range(-2, 3):
                self.link(board, *((u, v) for u in range(-2, 3)))
            self.link(board, *((0, v) for v in range(-3, 3)))
            for sign in (-1, 1):
                self.link(board, (sign * 3, 0), (sign * 4, 0))
                if board is self.saved:
                    self.link(board, (sign * 2, 0), (sign * 3, 0))

    def closures(self, *records):
        return gates.plan_closures(records or [self.g], self.old, self.saved, self.slots, self.table)

    def test_closed_stone_gate_only_loses_reciprocal_entrance_bits(self):
        def paths(board):
            values = np.zeros(len(c.diamond(800)), dtype="u1")
            values[self.grid.target] = board.path
            return values.tobytes()

        for face in (80, 81):
            with self.subTest(face=face):
                self.closure_site(face)
                changes, held, table = self.closures()
                self.assertEqual((changes, held), ({3: self.g}, []))
                expected = self.table.copy()
                expected[3 * 812 + 674] = 2
                self.assertEqual(table, expected)
                expected[3 * 812 + 204] = 2
                before = {4013: bytes(self.table), 3030: paths(self.saved), 3021: b"same regions"}
                after = {**before, 4013: bytes(expected), 3030: paths(self.old)}
                self.assertEqual(gates.verify_closures(changes, self.grid, before, after), after)
                # Reject any missed half of an entrance, an extra path change,
                # a region rewrite or even a one-byte change in another record.
                for tag, offsets in ((4013, (0, 3 * 812 + 204, 3 * 812 + 674, 3 * 812 + 675)),
                                     (3030, (0, *(self.grid.target[self.cell(i)] for i in (-3, -2, 2, 3)))),
                                     (3021, (0,))):
                    for offset in offsets:
                        value = bytearray(after[tag])
                        value[offset] ^= (before[tag][offset] ^ value[offset]) or 1
                        with self.assertRaises(access.Mismatch):
                            gates.verify_closures(changes, self.grid, before, {**after, tag: bytes(value)})

    def test_only_unique_trusted_small_gate_can_close(self):
        self.closure_site()
        self.assertEqual(self.closures(replace(self.g, state=0)), ({}, [], self.table))
        for field, value in (("kind", 45), ("owner", 0), ("face", 81), ("state", 1),
                             ("slot", 7), ("x", 200), ("current", 999), ("maximum", 2000)):
            with self.subTest(field=field):
                self.assertFalse(self.closures(replace(self.g, **{field: value}))[0])
        self.assertFalse(self.closures(self.g, self.g)[0])
        self.slots[2] = self.slots[3]
        self.assertFalse(self.closures()[0])
        del self.slots[2]
        for field in (204, 208, 210, 214, 238, 248, 258, 268, 270, 674):
            self.table[3 * 812 + field] ^= 1
            self.assertEqual(self.closures()[::2], ({}, self.table))
            self.table[3 * 812 + field] ^= 1
        self.assertTrue(self.closures()[0])

    def test_preserve_roof_access_and_reject_missing_or_obstructed_exits(self):
        self.closure_site()
        for layer, pos, value in ((self.old.owner, (0, 1), 3), (self.saved.building, (1, 0), 0),
                                  (self.old.logic, (0, 0), 0), (self.saved.path, (0, -2), 4),
                                  (self.saved.path, (0, -3), 0), (self.old.path, (-3, 0), 0),
                                  (self.saved.path, (3, 0), 64)):
            cell = self.cell(*pos)
            prior, layer[cell] = layer[cell], value
            self.assertFalse(self.closures()[0])
            layer[cell] = prior
        self.saved.occupants[self.cell(2)].clear()
        self.assertFalse(self.closures()[0])
        self.saved.occupants[self.cell(2)].append((30, 5))
        self.link(self.old, (2, 0), (3, 0))
        self.assertFalse(self.closures()[0])

    def test_accept_native_control_normalization_but_never_transfer_it_to_gate_health(self):
        trial = c.StoneGatePass(SimpleNamespace(grid=self.grid))
        gate = gates.Gate(7, 1, 200, 198, 80, 1999, 2000, 0, 46)
        buildings = bytearray(2 * 812)
        struct.pack_into("<HH2xH", buildings, 812 + 208, 2, 46, 1)
        struct.pack_into("<HH", buildings, 812 + 268, 1000, 1000)
        struct.pack_into("<I", buildings, 812 + 216, 123)
        before = {4013: bytes(buildings), 3015: bytes(c.TARGET_UNIT_STRIDE * 2), 3007: bytes(2),
                  c.SIGNPOSTS: bytes(c.ARRIVALS + 16), c.TREES: bytes(c.TREE_STRIDE)}
        control = before.copy()
        changed = bytearray(before[3015])
        changed[c.TARGET_UNIT_STRIDE + 844] = 1
        control[3015] = bytes(changed)
        trial.verify_control(before, control)
        expected = {**control, 4013: gates.with_health(control[4013], {1: gate})}
        self.assertEqual(trial.verify({1: gate}, control, expected)[0]["placed_health"], (1999, 2000))
        trial.verify_reopened(expected, expected)
        for rejected in (control, {**expected, 3015: before[3015]}, {**expected, 3007: bytes([16, 0])}):
            with self.assertRaises(access.Mismatch):
                trial.verify({1: gate}, control, rejected)
            with self.assertRaises(access.Mismatch):
                trial.verify_reopened(expected, rejected)

    def test_health_reset_closure_roof_and_ground_passage_after_save(self):
        for face, state, health, expected in ((80, 0, 200, (200, 201)), (81, 2, 139, (139, 200))):
            with self.subTest(face=face, state=state):
                self.site(face, state)
                p = self.candidate(current=health)
                original, native = bytes(9 * 812), bytearray([17]) * (9 * 812)
                table = gates.gate_table(original, native, {7: p})
                at = 7 * 812
                self.assertEqual((table[:at], table[at + 812:]), (original[:at], original[at + 812:]))
                self.assertEqual(table[at + 0x2A2:at + 0x2A4], bytes([state, 17]))
                self.assertEqual(struct.unpack_from("<hH", table, at + 0x10C), expected)
                self.assertEqual(p.report()["placed_health"], expected)
                self.saved.building[list(p.cells)] = 7
                self.saved.logic[list(p.cells)] = 0x8100
                self.saved.path.fill(0)
                self.passage(self.saved, 1, opened=state == 0)
                self.link(self.saved, (2, 2), (1, 2))
                gates.verify_gate(self.saved, table, 7, p)
                reset = bytearray(table)
                struct.pack_into("<hH", reset, at + 0x10C, 1000, 1000)
                with self.assertRaises(access.Mismatch):
                    gates.verify_gate(self.saved, reset, 7, p)
                wrong_state = bytearray(table)
                wrong_state[at + 0x2A2] = 2 - state
                with self.assertRaises(access.Mismatch):
                    gates.verify_gate(self.saved, wrong_state, 7, p)
                for cell in (self.cell(4), self.cell(1, 2)):
                    old = self.saved.building[cell]
                    self.saved.building[cell] = 99
                    with self.assertRaises(access.Mismatch):
                        gates.verify_gate(self.saved, table, 7, p)
                    self.saved.building[cell] = old
                self.saved.path.fill(0)
                self.passage(self.saved, 1, opened=state != 0)
                with self.assertRaises(access.Mismatch):
                    gates.verify_gate(self.saved, table, 7, p)
                self.saved.path.fill(0)
                self.passage(self.saved, 1, opened=state == 0)
                self.bypass()
                with self.assertRaises(access.Mismatch):
                    gates.verify_gate(self.saved, table, 7, p)

    def test_a_diagonal_only_connection_is_not_a_gate_entrance(self):
        self.site()
        p = self.candidate()
        table = gates.gate_table(bytes(9 * 812), bytes(9 * 812), {7: p})
        self.saved.building[list(p.cells)] = 7
        self.saved.logic[list(p.cells)] = 0x8100
        self.saved.path.fill(0)
        self.passage(self.saved, 1, opened=False)
        self.assertTrue(gates.approaches(self.saved, p))
        self.link(self.saved, (1, 0), (2, 1))
        self.link(self.saved, (6, 0), (7, 0))
        self.assertEqual(self.saved.outside(p.cells), set(p.exits))
        with self.assertRaises(access.Mismatch):
            gates.verify_gate(self.saved, table, 7, p)

    def test_tower_access_moves_only_from_gate_to_connected_clear_neighbor(self):
        self.site()
        p = self.candidate()
        original = bytearray(9 * 812)
        at = 5 * 812 + 0xfe
        struct.pack_into("<HH", original, at, 403, 401)
        changed = bytearray(gates.gate_table(original, original, {7: p}))
        struct.pack_into("<HH", changed, at, 402, 401)
        gates.verify_buildings({7: p}, original, changed, self.old, self.saved, 200)
        self.saved.unit[self.cell(1)] = 6
        with self.assertRaises(access.Mismatch):
            gates.verify_buildings({7: p}, original, changed, self.old, self.saved, 200)
        self.saved.unit[self.cell(1)] = 0
        struct.pack_into("<HH", original, at, 401, 401)
        with self.assertRaises(access.Mismatch):
            gates.verify_buildings({7: p}, original, changed, self.old, self.saved, 200)

    def test_region_renumbering_and_local_splits_do_not_hide_unrelated_changes(self):
        def regions(*labels):
            return {3021: np.array(labels, dtype="<u2").tobytes()}

        before = regions(0, 1, 1, 1, 2, 3)
        after = regions(0, 5, 6, 5, 7, 8)
        changed = np.array([1, 2])
        gates.verify_regions(before, after, changed)
        gates.verify_regions(after, before, changed)
        for damaged in (regions(1, 5, 6, 5, 7, 8), regions(0, 5, 6, 9, 7, 8), regions(0, 5, 6, 5, 5, 8)):
            with self.assertRaises(access.Mismatch):
                gates.verify_regions(before, damaged, changed)

    def test_secondary_recalculation_excludes_unrelated_cells_and_occupants(self):
        self.site()
        p = self.candidate()
        i = self.cell(-1, -4)  # Offset (-3,-2) along the observed diagonal.
        j = self.cell(8, 0)   # Within the same neighborhood but beyond the gate.
        cliffs, flags, _ = gates.secondary_cells([p], self.grid, self.old)
        self.assertIn(self.grid.target[i], cliffs & flags)
        self.assertNotIn(self.grid.target[j], cliffs | flags)
        self.old.marker[i] = 1
        cliffs, flags, _ = gates.secondary_cells([p], self.grid, self.old)
        self.assertNotIn(self.grid.target[i], cliffs | flags)

    def test_reject_unrelated_geometry_and_gate_owner_loss(self):
        self.site()
        p = self.candidate()
        n = len(c.diamond(800))
        before = {tag: bytes(n * size) for tag, size in (
            (3003, 4), (3005, 1), (3006, 1), (3007, 2), (3012, 2), (3021, 2), (3030, 1), (3043, 1))}
        self.saved.owner[list(p.cells)] = 1
        self.old.path[:] = self.saved.path
        gates.verify_terrain([p], self.grid, before, before, self.old, self.saved)
        for tag, data in before.items():
            wrong = bytearray(data)
            wrong[0] = 1
            with self.subTest(tag=tag), self.assertRaises(access.Mismatch):
                gates.verify_terrain([p], self.grid, before, {**before, tag: wrong}, self.old, self.saved)
        self.saved.owner[self.cell(4)] = 0
        with self.assertRaises(access.Mismatch):
            gates.verify_terrain([p], self.grid, before, before, self.old, self.saved)


if __name__ == "__main__":
    unittest.main()
