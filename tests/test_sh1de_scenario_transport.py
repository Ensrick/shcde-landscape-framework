"""Scenario transport on synthetic sections. No game files are needed."""

from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_scenario_transport as scenario


def blank():
    return {identity: bytes(size) for identity, size in scenario.EXTENTS.items()}


def with_rows(sections, *rows):
    sections[scenario.EVENT_COUNT] = struct.pack("<i", len(rows))
    sections[scenario.EVENT_RECORDS] = b"".join(rows).ljust(scenario.EXTENTS[scenario.EVENT_RECORDS], b"\0")
    return sections


def rows_of(target):
    count, = struct.unpack("<i", target[scenario.EVENT_COUNT])
    stride = scenario.TARGET_STRIDE
    return [target[scenario.EVENT_RECORDS][i * stride:(i + 1) * stride] for i in range(count)]


class ScenarioTransportTests(unittest.TestCase):
    def test_invasion_tail_moves_past_the_new_troop_slots(self):
        row = bytearray(scenario.SOURCE_STRIDE)
        struct.pack_into("<3i", row, 0, 4, 1100, scenario.INVASION)
        struct.pack_into("<16i", row, 20, *range(1, 17))
        struct.pack_into("<5i", row, 88, 7, 1101, 12, 2, 5)
        target, report = scenario.transport(with_rows(blank(), bytes(row)))
        result, = rows_of(target)
        self.assertEqual(struct.unpack_from("<16i", result, 20), tuple(range(1, 17)))
        self.assertEqual(struct.unpack_from("<17i", result, 84), (0,) * 17)
        self.assertEqual(struct.unpack_from("<5i", result, 152), (7, 1101, 12, 2, 5))
        self.assertEqual(report["timeline"], {"invasion": 1})

    def test_unnamed_troop_slot_is_refused(self):
        row = bytearray(scenario.SOURCE_STRIDE)
        struct.pack_into("<i", row, 8, scenario.INVASION)
        struct.pack_into("<i", row, 84, 1)
        with self.assertRaisesRegex(ValueError, "unnamed troop"):
            scenario.transport(with_rows(blank(), bytes(row)))

    def test_messages_are_kept_and_reported_as_silent(self):
        message = bytearray(scenario.SOURCE_STRIDE)
        struct.pack_into("<5i", message, 0, 0, 1100, scenario.MESSAGE, 0, 51)
        win = bytearray(scenario.SOURCE_STRIDE)
        struct.pack_into("<6i", win, 0, 0, 1100, scenario.EVENT, 0, 81, 26)
        target, report = scenario.transport(with_rows(blank(), bytes(message), bytes(win)))
        self.assertEqual([row[:188] for row in rows_of(target)], [bytes(message), bytes(win)])
        self.assertEqual(report["silent_messages"], [(0, "message", 51), (1, "win message", 81)])

    def test_building_list_makes_room_for_the_water_pot(self):
        source = [0] * 100
        source[28], source[29], source[63], source[scenario.WOODEN_BARRACKS] = 2, 3, 4, 1
        payload, wooden_only = scenario.transport_buildings(struct.pack("<100h", *source))
        target = struct.unpack("<100h", payload)
        self.assertEqual((target[28], target[29], target[30], target[64]), (2, 0, 3, 4))
        self.assertTrue(wooden_only)
        self.assertEqual((target[scenario.WOODEN_BARRACKS], target[scenario.STONE_BARRACKS]), (0, 1))

    def test_old_maps_without_troop_flags_keep_the_blank_defaults(self):
        sections = {key: value for key, value in blank().items() if key not in scenario.LATER_SECTIONS}
        target, report = scenario.transport(sections)
        self.assertFalse(set(scenario.LATER_SECTIONS) & set(target))
        self.assertEqual(report["defaulted_sections"], list(scenario.LATER_SECTIONS))
        del sections[1056]
        with self.assertRaisesRegex(ValueError, "1056"):
            scenario.transport(sections)

    def test_oldest_maps_get_their_conditions_upgraded(self):
        row = bytearray(scenario.SOURCE_STRIDE)
        struct.pack_into("<3i", row, 0, 2, 1066, scenario.EVENT)
        struct.pack_into("<i", row, 28 + 4 * 5, 1)
        struct.pack_into("<I", row, 28 + 4 * 25, 0x000C0014)
        sections = with_rows({key: value for key, value in blank().items() if key not in scenario.LATER_SECTIONS}, bytes(row))
        result, = rows_of(scenario.transport(sections)[0])
        conditions = struct.unpack_from("<40I", result, 28)
        self.assertEqual({index: value for index, value in enumerate(conditions) if value}, {5: 0x010C0014})
        result, = rows_of(scenario.transport(with_rows(blank(), bytes(row)))[0])
        self.assertEqual(result[:188], bytes(row))  # later maps already use the new layout

    def siege(self, *rows):
        sections = with_rows(blank(), *rows)
        sections[1056], sections[1057] = struct.pack("<i", 1283), struct.pack("<i", 11)
        sections[scenario.START_TROOPS] = struct.pack("<10i", *range(1, 11))
        sections[scenario.SIEGE_EQUIPMENT] = struct.pack("<6i", *range(21, 27))
        return scenario.transport(sections, siege=True)

    def test_siege_attackers_arrive_at_the_start_with_their_engines(self):
        target, report = self.siege()
        invasion, lose, win = rows_of(target)
        self.assertEqual(struct.unpack_from("<3i", invasion), (11, 1283, scenario.INVASION))
        # archers..engineers, then catapult, trebuchet, tower, ram, shield, monk, tunneler
        self.assertEqual(struct.unpack_from("<16i", invasion, 20), (*range(1, 10), 21, 22, 23, 24, 25, 10, 26))
        self.assertEqual(struct.unpack_from("<i", invasion, 16)[0], sum(range(1, 11)) + sum(range(21, 27)))
        self.assertEqual((struct.unpack_from("<2i", lose), struct.unpack_from("<i", lose, 20)[0]), ((11, 1283), 1))
        self.assertEqual((struct.unpack_from("<2i", win), struct.unpack_from("<i", win, 20)[0]), ((0, 1284), 0))
        self.assertTrue(report["siege_as_defence"])
        self.assertFalse(any(target[scenario.START_TROOPS]))

    def test_siege_keeps_its_own_objectives(self):
        own = bytearray(scenario.SOURCE_STRIDE)
        struct.pack_into("<6i", own, 0, 0, 1284, scenario.EVENT, 0, 9, 27)
        win = scenario._event(1, 1284, 26, scenario.NO_ENEMY_ON_MAP)
        target, _ = self.siege(bytes(own), win)
        self.assertEqual([struct.unpack_from("<i", row, 20)[0] for row in rows_of(target)[1:]], [27, 26])

    def test_siege_without_attackers_is_left_alone(self):
        target, report = scenario.transport(blank(), siege=True)
        self.assertEqual(rows_of(target), [])
        self.assertFalse(report["siege_as_defence"])


if __name__ == "__main__":
    unittest.main()
