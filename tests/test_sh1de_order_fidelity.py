"""Synthetic checks for positional group-order evidence after a native save."""

from pathlib import Path
import struct
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from sh1de_order_fidelity import compare
try:
    import sh1de_convert_map as convert
except ImportError as error:
    if error.name != "numpy":
        raise
    convert = None


STAND, ATTACK = (0, 0, 0), (0, 0, 2)
KINDS = {22, 24}


class OrderFidelityTests(unittest.TestCase):
    def test_merged_group_keeps_only_one_posts_command(self):
        first = (24, 2, 10, 30, (2, 2, 2))
        second = (24, 2, 11, 30, (3, 2, 2))
        merged = (24, 2, 11, 30, (2, 2, 2))
        report = compare([first, second], [first, merged], KINDS)
        self.assertEqual((report["matched"], report["changed"]), (1, 1))
        self.assertEqual([site["x"] for site in report["differences"]], [11])

    def test_same_histogram_at_different_posts_does_not_pass(self):
        source = [(22, 2, 10, 30, STAND), (22, 2, 11, 30, ATTACK)]
        saved = [(22, 2, 11, 30, STAND), (22, 2, 10, 30, ATTACK)]
        report = compare(source, saved, KINDS)
        self.assertEqual((report["changed"], report["matched"]), (2, 0))
        self.assertEqual(report["differences"][0], {
            "player": 2, "kind": 22, "x": 10, "y": 30,
            "source": {str(STAND): 1}, "converted": {str(ATTACK): 1}})

    def test_change_of_controller_kind_or_location_cannot_borrow_orders(self):
        source = [(22, 2, 10, 30, STAND)]
        for other in [(22, 1, 10, 30, STAND), (24, 2, 10, 30, STAND), (22, 2, 10, 31, STAND)]:
            with self.subTest(other=other):
                report = compare(source, [other], KINDS)
                self.assertEqual((report["missing"], report["extra"], report["matched"]), (1, 1, 0))

    def test_stack_counts_are_conserved_without_guessing_actor_identity(self):
        a, b = (22, 2, 10, 30, STAND), (22, 2, 10, 30, ATTACK)
        for source, saved in [([a, b], [b, a]), ([a, b], [a, a]), ([a, a], [a, b])]:
            with self.subTest(source=source, saved=saved):
                report = compare(source, saved, KINDS)
                self.assertEqual((report["ambiguous"], report["matched"], report["changed"]), (2, 0, 0))
        report = compare([a, a, b], [a], KINDS)
        self.assertEqual((report["ambiguous"], report["missing"]), (1, 2))
        report = compare([a], [a, a], KINDS)
        self.assertEqual((report["matched"], report["extra"]), (1, 1))

    def test_assault_uses_remapped_castle_and_excludes_only_generated_army(self):
        castle = (22, 2, 10, 30, STAND)
        saved = [castle, (22, 1, 10, 30, ATTACK), (24, 3, 10, 30, STAND), (44, 1, 10, 30, STAND)]
        report = compare([castle, (45, 0, 10, 30, STAND)], saved, KINDS, assault=True)
        self.assertEqual((report["source"], report["converted"], report["excluded_assault"]), (1, 2, 1))
        self.assertEqual((report["matched"], report["extra"]), (1, 1))

    def test_many_mismatches_keep_full_totals_and_stable_bounded_examples(self):
        source = [(22, 2, x, 30, STAND) for x in range(100)]
        report = compare(iter(source), [], KINDS)
        self.assertEqual(report["missing"], len(source))
        self.assertLess(len(report["differences"]), len(source))
        self.assertEqual(report, compare(reversed(source), [], KINDS))


@unittest.skipIf(convert is None, "The map converter needs numpy.")
class GroupEvidenceTests(unittest.TestCase):
    def tables(self, *, source, player=1):
        """Two archers share one group. Row zero contains a stale copy of its mask."""
        stride, row, shift, command = (1044, 520, 0, 458) if source else (1168, 1672, 200, 1510)
        units, groups = bytearray(stride * 4), bytearray(row * 2)
        for slot in (1, 2):
            start = slot * stride
            struct.pack_into("<HH", units, start + 140, 2, 22)
            units[start + 150] = player
            struct.pack_into("<HH", units, start + 196, shift + slot, shift + 3)
            struct.pack_into("<HH10xI", units, start + 726, 1, 1, 123)
        struct.pack_into("<I8xH", groups, row + 12, 123, 2)
        struct.pack_into("<HH2xB", groups, row + 50, 1, 2, 0b110)
        groups[:row] = groups[row:]
        struct.pack_into("<HH34xH", groups, row + command, 65535, 1, 2)
        return groups, units

    def test_stale_zero_group_is_ignored_only_in_checked_report(self):
        groups, units = self.tables(source=True)
        self.assertEqual(len(convert.source_orders(groups, units)), 4)
        evidence = convert.checked_orders(groups, units, source=True)
        self.assertEqual(evidence, ([(22, 1, x, 3, (65535, 1, 2)) for x in (1, 2)], 0, 0))
        source = SimpleNamespace(order_evidence=evidence, assault=None)
        target, saved = self.tables(source=False)
        struct.pack_into("<H", target, 1672 + 1510, 0)
        report = convert.compare_orders(source, target, saved)
        self.assertEqual((report["changed"], report["matched"]), (2, 0))
        self.assertEqual(report["unavailable"], {"source": 0, "converted": 0})

    def test_inconsistent_group_or_backlink_cannot_attribute_commands(self):
        for field, offset in (("status", 140), ("leader", 726), ("group", 728), ("identity", 740)):
            with self.subTest(field=field):
                groups, units = self.tables(source=True)
                struct.pack_into("<H", units, 2 * 1044 + offset, 0)
                self.assertEqual(convert.checked_orders(groups, units, source=True), ([], 2, 1))
        groups, units = self.tables(source=False)
        # A correct mask count alone cannot establish reciprocal membership.
        groups[1672 + 56] = 0b10
        groups[1672 + 52] = 1
        self.assertEqual(convert.checked_orders(groups, units, source=False), ([], 2, 1))

    def test_assault_remaps_defenders_and_counts_ungrouped_units_separately(self):
        groups, units = self.tables(source=True)
        evidence = convert.checked_orders(groups, units, source=True, assault=True)
        source = SimpleNamespace(order_evidence=evidence, assault=True)
        target, saved = self.tables(source=False, player=2)
        struct.pack_into("<HH", saved, 3 * 1168 + 140, 2, 39)
        saved[3 * 1168 + 150] = 2
        report = convert.compare_orders(source, target, saved)
        self.assertEqual(report["matched"], 2)
        self.assertEqual(report["unavailable"], {"source": 0, "converted": 1})
        self.assertEqual(report["invalid_groups"], {"source": 0, "converted": 0})

    def test_native_split_keeps_real_actor_slots_and_drops_temporary_units(self):
        repair = convert.formations
        units = bytearray(1168 * 10000)
        groups = bytearray(1672 * 4500)

        def add(group, gid, ids, orders):
            base = group * 1672
            struct.pack_into("<H6xI8xH", groups, base + 4, 2, gid, 2)
            struct.pack_into("<HH2xI", groups, base + 50, ids[0], len(ids), sum(1 << n for n in ids))
            struct.pack_into("<HH", groups, base + 1492, len(ids) // 2, 2 * len(ids))
            struct.pack_into("<HH34xH", groups, base + 1510, *orders)
            struct.pack_into("<I", groups, base + 1568, ids[0] // 16)
            for index, n in enumerate(ids, 1):
                struct.pack_into("<2H6xBxI40x2H", units, n * 1168 + 140, 2, 24, 2, gid + index, 300 + n, 304)
                struct.pack_into("<3H8xI", units, n * 1168 + 726, ids[0], group, index, gid)

        def snapshot(counter):
            return {3015: bytes(units), 2016: bytes(groups), 3010: bytes(641600),
                    1016: bytes(groups[:1500 * 1672]), 1035: struct.pack("<I", counter)}

        # The native leader has two neighbours with a different authored command.
        # The temporary group begins in a different 16-slot block from its final leader.
        add(1, 100, [14, 15, 16], (2, 2, 2))
        before = snapshot(104)
        deployed = [(24, 2, (100 + n, 104)) for n in (14, 15, 16)]
        expected = [(4, (2, 2, 2)), (5, (3, 2, 2)), (5, (3, 2, 2))]
        plans = repair.partition(before, KINDS, expected, deployed)
        self.assertEqual([p.members for p in plans], [(14,), (15, 16)])
        wrong_owner = bytearray(before[2016])
        struct.pack_into("<H", wrong_owner, 1672 + 4, 1)
        with self.assertRaises(convert.crews.CrewMismatch):
            repair.partition({**before, 2016: wrong_owner, 1016: wrong_owner[:1500 * 1672]},
                             KINDS, expected, deployed)
        with self.assertRaises(convert.crews.CrewMismatch):
            repair.partition(before, KINDS, expected, list(reversed(deployed)))
        add(2, 104, [18, 19], (65535, 1, 0))
        placed = snapshot(107)
        sites = [(plans[1], ((118, 104), (119, 104)))]
        updated = {**before, **repair.replacements(plans, before, placed, sites)}
        self.assertEqual(updated[3010], before[3010])
        self.assertEqual(updated[1035], placed[1035])
        self.assertEqual(updated[1016], updated[2016][:1500 * 1672])
        self.assertEqual(convert.crews.crusader_actors(updated[3015]), convert.crews.crusader_actors(before[3015]))
        self.assertEqual(struct.unpack_from("<I", updated[2016], 2 * 1672 + 1568)[0], 0)
        self.assertEqual(struct.unpack_from("<3H8xI", updated[3015], 16 * 1168 + 726), (15, 2, 2, 104))
        self.assertEqual(convert.checked_orders(updated[2016], updated[3015], source=False),
                         ([(24, 2, x, 104, row[1]) for x, row in zip((114, 115, 116), expected)], 0, 0))
        for key, offset in ((3015, 19 * 1168 + 730), (3015, 18 * 1168 + 740),
                            (2016, 2 * 1672 + 56), (1016, 2 * 1672 + 12), (1035, 0)):
            broken = bytearray(placed[key])
            broken[offset] = 0 if key == 1035 else broken[offset] ^ 1
            trial = {**placed, key: broken}
            if key == 2016:
                trial[1016] = broken[:1500 * 1672]
            with self.subTest(key=key, offset=offset), self.assertRaises(convert.crews.CrewMismatch):
                repair.replacements(plans, before, trial, sites)

        # Even internally consistent backlinks cannot justify reusing a live group ID.
        def collide(data):
            units, groups = bytearray(data[3015]), bytearray(data[2016])
            struct.pack_into("<I", groups, 1672 + 12, 104)
            for n in (14, 15, 16):
                struct.pack_into("<I", units, n * 1168 + 740, 104)
            return {**data, 3015: units, 2016: groups, 1016: groups[:1500 * 1672]}

        with self.assertRaises(convert.crews.CrewMismatch):
            repair.replacements(plans, collide(before), collide(placed), sites)

        # A stale counter would let the next editor placement reuse a surviving unit ID.
        def stale(data):
            units = bytearray(data[3015])
            struct.pack_into("<I", units, 14 * 1168 + 152, 107)
            return {**data, 3015: units}

        with self.assertRaises(convert.crews.CrewMismatch):
            repair.replacements(plans, stale(before), stale(placed), sites)


if __name__ == "__main__":
    unittest.main()
