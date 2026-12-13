"""Known event records built from original numbers, without game data."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_gold_objectives as objectives


def sh1_records():
    records = bytearray(37_600)
    for offset, action, gold in ((0, 0, 123), (188, 1, 456)):
        struct.pack_into("<iiihhiihBB", records, offset, 0, 1066, 3, 0, 0, 0, action, 1, 0, 0)
        struct.pack_into("<hBB", records, offset + 44, gold, 0, 1)
    return records


class GoldObjectiveTests(unittest.TestCase):
    def test_distinct_record_order_thresholds_and_fixed_date_transfer(self):
        source = sh1_records()
        selected = objectives.decode_objectives(b"\x02\x00\x00\x00", source)
        self.assertEqual(selected, (objectives.GoldObjective(123, "win"), objectives.GoldObjective(456, "lose")))
        target = objectives.encode_objectives(selected, bytes(4), bytes(45_600))
        self.assertEqual(target[1062], b"\x02\x00\x00\x00")
        events = target[1063]
        for offset, action, gold in ((0, 0, 123), (228, 1, 456)):
            self.assertEqual(struct.unpack_from("<i", events, offset + 4), (1181,))
            self.assertEqual(struct.unpack_from("<i", events, offset + 20), (action,))
            self.assertEqual(struct.unpack_from("<hBB", events, offset + 44), (gold, 0, 1))
            self.assertEqual(events[offset + 188:offset + 228], bytes(40))
        self.assertEqual(events[456:], bytes(45_600 - 456))
        self.assertEqual(source, sh1_records())

    def test_dated_repeating_or_completed_events_and_additional_conditions_refuse(self):
        for offset, value in ((0, 1), (4, 1), (8, 2), (12, 1), (26, 1), (31, 1), (46, 1), (47, 0)):
            with self.subTest(offset=offset):
                source = sh1_records()
                source[offset] = value
                with self.assertRaisesRegex(ValueError, "source event|Source event"):
                    objectives.decode_objectives(b"\x01\x00\x00\x00", source)

    def test_rejects_out_of_bounds_source_threshold_and_shape(self):
        source = sh1_records()
        struct.pack_into("<h", source, 44, 25001)
        for count, records in ((bytes(3), source), (struct.pack("<I", 201), source),
                               (struct.pack("<I", 1), source[:-1]), (struct.pack("<I", 1), source)):
            with self.subTest(count=count, length=len(records)), self.assertRaises(ValueError):
                objectives.decode_objectives(count, records)

    def test_target_must_be_empty_and_capacity_is_bounded(self):
        goal = objectives.GoldObjective(1, "win")
        for count, records in ((struct.pack("<I", 1), bytes(45_600)),
                               (bytes(4), b"\x01" + bytes(45_599)), (bytes(4), bytes(45_599))):
            with self.subTest(count=count, length=len(records)), self.assertRaisesRegex(ValueError, "empty"):
                objectives.encode_objectives((goal,), count, records)
        with self.assertRaises(ValueError):
            objectives.encode_objectives((goal,) * 201, bytes(4), bytes(45_600))

    def test_ordinary_starting_gold_preserves_every_other_target_good(self):
        source = struct.pack("<25i", *([0] * 15 + [500] + [0] * 9))
        target = struct.pack("<25i", *range(25))
        replacement, amount = objectives.transfer_starting_gold(source, target)
        expected = list(range(25))
        expected[15] = 500
        self.assertEqual(struct.unpack("<25i", replacement), tuple(expected))
        self.assertEqual(amount, 500)

    def test_preserved_source_year_is_written_into_each_native_event(self):
        selected = objectives.decode_objectives(struct.pack("<I", 2), sh1_records())
        result = objectives.encode_objectives(selected, bytes(4), bytes(45_600), target_year=1066)
        self.assertEqual(struct.unpack_from("<i", result[1063], 4), (1066,))
        self.assertEqual(struct.unpack_from("<i", result[1063], 232), (1066,))

    def test_starting_gold_refuses_unverified_size_and_amount(self):
        for source, target in ((bytes(96), bytes(100)), (bytes(100), bytes(96)),
                               (struct.pack("<25i", *([0] * 15 + [-1] + [0] * 9)), bytes(100))):
            with self.subTest(source_size=len(source), target_size=len(target)), self.assertRaises(ValueError):
                objectives.transfer_starting_gold(source, target)


# Original authored control rows, not a shipped mission or game asset. The full
# native saved table hash below independently binds ordering, inactive fields,
# the40-byte extension and unused rows; do not rebuild only the active fields.
DATED_AUTHORED_ROWS = tuple(bytes.fromhex(value) for value in ('000000002a040000030000000000000000000000000000000100000000000000000000000000000000000000e803000100000a0000000a0000000a0000000000000000000000000000000000000000000000000000000000000000000000000000000a0000000000000000000000000000000000050000000500000001000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000', '000000002a040000030000000000000000000000070000000000000000000001000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000', '010000002a0400000300000000000000000000000100000001000000000000000000000000000000000000007b00000100000a0000000a0000000a0000000000000000000000000000000000000000000000000000000000000000000000000000000a0000000000000000000000000000000000050000000500000001000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000'))
DATED_NATIVE_TABLE_SHA256 = 'd94f9b04f9a9c2124e168c040d78bcb924c88a671af192cb4111abb5783d11be'


# Independent native-authored six-row control; no saved game assets in tests.
HAZARD_NATIVE_TARGET_TABLE_SHA256 = "051ba80d0c39b78e1cf4f24e924fb2ab6946667fac3badea5f67dd0b4e7ec862"


def authored_hazard_table():
    table = bytearray(37_600)
    for index, fields in enumerate((
        (1, 1, 11, 0, 10), (2, 0, 12, 0, 0), (3, 0, 19, 0, 0),
        (4, 2, 11, 1, 1), (6, 3, 11, 0, 0), (7, 0, 1, 0, 0),
    )):
        month, data, action, interval, count = fields
        offset = index * 188
        struct.pack_into("<iiihhiihBB", table, offset, month, 1066, 3, 0, 0, data, action, 1, interval, count)
        for slot in (5, 6, 7, 17):
            table[offset + 28 + slot * 4 + 2] = 10
        for slot, value in ((22, 5), (23, 5), (24, 1)):
            struct.pack_into("<h", table, offset + 28 + slot * 4, value)
        if index == 5:
            table[offset + 31] = 1
    return bytes(table)


class DatedObjectiveTests(unittest.TestCase):
    def prepare(self, records=None, count=3, goods=None, target_count=0, target_records=None,
                include_starting_gold=True, preserve_start_date=True, source_crc=True, count_raw=True,
                target_goods=None, require_matching_starting_goods=False, target_count_raw=True, target_crc=True):
        import tempfile
        from types import SimpleNamespace
        from unittest.mock import patch
        import shcde_map_rewrite as crusader

        if records is None:
            records = b"".join(DATED_AUTHORED_ROWS) + bytes(197 * 188)
        if goods is None:
            goods = struct.pack("<25i", *([0] * 15 + [500] + [0] * 9))
        source_fields = {1056: struct.pack("<i", 1066), 1057: bytes(4), 1058: goods,
                         1062: struct.pack("<I", count), 1063: records}
        target_fields = {1056: struct.pack("<i", 1181), 1057: bytes(4),
                         1058: bytes(100) if target_goods is None else target_goods,
                         1062: struct.pack("<I", target_count),
                         1063: bytes(45600) if target_records is None else target_records}

        class Reader:
            directory_version = 202
            def __enter__(self):
                return self
            def __exit__(self, *ignored):
                pass
            def read(self, section):
                return SimpleNamespace(data=source_fields[section],
                    raw_size_validated=count_raw if section == 1062 else section != 1063,
                    crc_verified=section == 1063 and source_crc)

        def target_read(path, section, *, with_info=False, **ignored):
            value = target_fields[section]
            info = {"raw_size_validated": target_count_raw if section == 1062 else section != 1063,
                    "crc_verified": section == 1063 and target_crc}
            return (value, info) if with_info else value

        with tempfile.TemporaryDirectory(prefix="lf-dated-objective-") as temporary:
            directory = Path(temporary).resolve(strict=True)
            source, target = directory / "original.map", directory / "template.map"
            source.write_bytes(b"original")
            target.write_bytes(b"template")
            with patch.object(objectives, "SectionReader", return_value=Reader()), \
                 patch.object(objectives, "_require_invasion"), \
                 patch.object(crusader, "read_section", side_effect=target_read):
                return objectives.prepare_objectives(source, target,
                    include_starting_gold=include_starting_gold, preserve_start_date=preserve_start_date,
                    require_matching_starting_goods=require_matching_starting_goods)

    def test_authored_complete_rows_preserve_the_actual_ordered_native_table(self):
        import hashlib
        source = bytearray(b"".join(DATED_AUTHORED_ROWS) + bytes(197 * 188))
        before = bytes(source)
        target_goods = struct.pack("<25i", *([0] * 15 + [9000] + [0] * 9))
        result, details, _, _ = self.prepare(records=source, target_goods=target_goods)
        self.assertEqual(set(result), {1056, 1058, 1062, 1063})
        self.assertEqual(result[1062], struct.pack("<I", 3))
        self.assertEqual(len(result[1063]), 45600)
        self.assertEqual(hashlib.sha256(result[1063]).hexdigest(), DATED_NATIVE_TABLE_SHA256)
        self.assertEqual(bytes(source), before)
        self.assertEqual(details["dated_timeline"], {"kind": "jan_win_time_on_feb_lose", "rows": [
            {"month": 0, "year": 1066, "action": 0, "condition": 4, "value": 1000, "and_or": 1},
            {"month": 0, "year": 1066, "action": 7, "condition": 0, "value": 0, "and_or": 0},
            {"month": 1, "year": 1066, "action": 1, "condition": 4, "value": 123, "and_or": 1}]})
        expected_goods = [0] * 25
        expected_goods[15] = 500
        self.assertEqual(struct.unpack("<25i", result[1058]), tuple(expected_goods))

    def test_exact_hazard_profile_preserves_native_rows_and_zero_inventory(self):
        from hashlib import sha256
        raw = authored_hazard_table()
        result, details, _, _ = self.prepare(records=raw, count=6, goods=bytes(100),
                                              require_matching_starting_goods=True)
        self.assertEqual(set(result), {1056, 1058, 1062, 1063})
        self.assertEqual((result[1056], result[1058], result[1062]), (struct.pack("<i", 1066), bytes(100), struct.pack("<I", 6)))
        self.assertEqual(sha256(result[1063]).hexdigest(), HAZARD_NATIVE_TARGET_TABLE_SHA256)
        for index in range(6):
            self.assertEqual(result[1063][index * 228:(index + 1) * 228],
                             raw[index * 188:(index + 1) * 188] + bytes(40))
        self.assertEqual(result[1063][6 * 228:], bytes(194 * 228))
        self.assertEqual(details["objectives"], [])
        profile = details["dated_timeline"]
        self.assertEqual(profile["kind"], "feb_to_aug_hazards_auto_lose")
        self.assertEqual([(row["month"], row["action"], row["action_data"], row["condition"],
                           row["repeat_interval"], row["repeat_count"]) for row in profile["rows"]],
                         [(1, 11, 1, None, 0, 10), (2, 12, 0, None, 0, 0), (3, 19, 0, None, 0, 0),
                          (4, 11, 2, None, 1, 1), (6, 11, 3, None, 0, 0), (7, 1, 0, 0, 0, 0)])

    def test_hazard_profile_refuses_unqualified_rows_stock_and_framing(self):
        original = authored_hazard_table()
        for offset in (0, 4, 12, 14, 16, 24, 26, 27, 31, 50, 5 * 188 + 31, 6 * 188):
            changed = bytearray(original)
            changed[offset] ^= 1
            with self.subTest(offset=offset), self.assertRaisesRegex(ValueError, "Hazard timeline"):
                self.prepare(records=bytes(changed), count=6, goods=bytes(100), require_matching_starting_goods=True)
        zero_options = dict(records=original, count=6, goods=bytes(100), require_matching_starting_goods=True)
        goods = bytearray(100)
        struct.pack_into("<i", goods, 2 * 4, 1)
        target_gold = bytearray(100)
        struct.pack_into("<i", target_gold, 15 * 4, 500)
        for changes in ({"count": 5}, {"goods": bytes(goods)}, {"target_goods": bytes(goods)},
                        {"target_goods": bytes(target_gold)}, {"source_crc": False}, {"count_raw": False},
                        {"target_crc": False}, {"target_count_raw": False}, {"target_count": 1},
                        {"target_records": b"x" + bytes(45599)}):
            with self.subTest(changes=tuple(changes)), self.assertRaises(ValueError):
                self.prepare(**(zero_options | changes))

    def test_hazards_remain_unsupported_by_the_standalone_gold_path(self):
        raw = authored_hazard_table()
        with self.assertRaises(ValueError):
            objectives.decode_objectives(struct.pack("<I", 6), raw)
        with self.assertRaises(ValueError):
            self.prepare(records=raw, count=6, goods=bytes(100), preserve_start_date=False)
        with self.assertRaises(ValueError):
            self.prepare(records=raw, count=6, goods=bytes(100))

    def test_direct_gold_codec_and_preparer_defaults_still_refuse_dated_rows(self):
        records = b"".join(DATED_AUTHORED_ROWS) + bytes(197 * 188)
        with self.assertRaises(ValueError):
            objectives.decode_objectives(struct.pack("<I", 3), records)
        for include, preserve in ((False, False), (True, False), (False, True), (1, True), (True, 1)):
            with self.subTest(include=include, preserve=preserve), self.assertRaises(ValueError):
                self.prepare(include_starting_gold=include, preserve_start_date=preserve)

    def test_selected_timeline_rejects_unqualified_header_condition_order_or_tail(self):
        mutations = ((0, 1), (4, 1), (8, 2), (12, 1), (14, 1), (16, 1), (20, 1), (24, 0),
                     (26, 1), (27, 1), (44, 0), (47, 2), (51, 1),
                     (188 + 20, 6), (188 + 24, 1), (188 + 31, 0),
                     (376, 2), (376 + 44, 124), (600, 1))
        for offset, value in mutations:
            with self.subTest(offset=offset):
                records = bytearray(b"".join(DATED_AUTHORED_ROWS) + bytes(197 * 188))
                records[offset] = value
                with self.assertRaises(ValueError):
                    self.prepare(records=records)
        for count in (2, 4):
            with self.subTest(count=count), self.assertRaises(ValueError):
                self.prepare(count=count)
        swapped = DATED_AUTHORED_ROWS[1] + DATED_AUTHORED_ROWS[0] + DATED_AUTHORED_ROWS[2] + bytes(197 * 188)
        with self.assertRaises(ValueError):
            self.prepare(records=swapped)

    def test_timeline_requires_verified_source_economy_and_empty_target(self):
        for changes in ({"goods": bytes(100)}, {"goods": bytes(96)},
                        {"goods": struct.pack("<25i", *([1] + [0] * 14 + [500] + [0] * 9))},
                        {"source_crc": False}, {"count_raw": False},
                        {"target_count": 1}, {"target_records": b"\x01" + bytes(45599)},
                        {"target_records": bytes(45599)}):
            with self.subTest(changes=tuple(changes)), self.assertRaises(ValueError):
                self.prepare(**changes)

    def test_dated_target_requires_the_same_nongold_economy_without_changing_ordinary_gold(self):
        changed = struct.pack("<25i", *range(25))
        with self.assertRaisesRegex(ValueError, "complete starting economy"):
            self.prepare(target_goods=changed)
        result, details, _, _ = self.prepare(records=sh1_records(), count=2, target_goods=changed)
        expected = list(range(25))
        expected[15] = 500
        self.assertEqual(struct.unpack("<25i", result[1058]), tuple(expected))
        self.assertNotIn("dated_timeline", details)

    def test_disabled_condition_parameters_are_retained_without_default_reconstruction(self):
        records = bytearray(b"".join(DATED_AUTHORED_ROWS) + bytes(197 * 188))
        # All188 bytes are declared fields (28-byte header+40four-byte conditions).
        # Disabled slots may retain authored values/types; they never become active.
        struct.pack_into("<hBB", records, 28 + 39 * 4, -14, 17, 0)
        result, _, _, _ = self.prepare(records=records)
        self.assertEqual(result[1063][:188], bytes(records[:188]))
        for slot, row in enumerate(DATED_AUTHORED_ROWS[1:], 1):
            self.assertEqual(result[1063][slot * 228:slot * 228 + 188], row)
        self.assertEqual(result[1063][188:228], bytes(40))
        self.assertEqual(result[1063][684:], bytes(45600 - 684))

    def test_full_invasion_requires_matching_non_gold_stock_in_both_directions(self):
        records = sh1_records()
        for source_amount, template_amount in ((12, 0), (0, 12), (12, 24), (12, 12)):
            with self.subTest(source=source_amount, template=template_amount):
                source_slots = [0] * 25
                template_slots = [0] * 25
                source_slots[1], source_slots[15] = source_amount, 500
                template_slots[1], template_slots[15] = template_amount, 900
                options = dict(records=records, count=1, goods=struct.pack("<25i", *source_slots),
                               target_goods=struct.pack("<25i", *template_slots))
                legacy, _, _, _ = self.prepare(**options)
                template_slots[15] = 500
                self.assertEqual(legacy[1058], struct.pack("<25i", *template_slots))
                if source_amount == template_amount:
                    accepted, _, _, _ = self.prepare(**options, require_matching_starting_goods=True)
                    self.assertEqual(accepted[1058], options["goods"])
                else:
                    with self.assertRaisesRegex(ValueError, r"Non-gold starting goods.*slots 1\."):
                        self.prepare(**options, require_matching_starting_goods=True)


    def test_full_invasion_transfers_all_nine_qualified_slots_and_exact_complete_words(self):
        source_slots = [0] * 25
        amounts = {2: 100, 3: 10, 10: 20, 11: 20, 12: 30, 13: 30, 14: 12, 21: 4, 23: 2}
        for slot, amount in amounts.items():
            source_slots[slot] = amount
        source_slots[15] = 500
        target_slots = [0] * 25
        for index, slot in enumerate(amounts, 1):
            target_slots[slot] = index
        target_slots[15] = 900
        original = bytearray(struct.pack("<25i", *source_slots))
        template = bytearray(struct.pack("<25i", *target_slots))
        result, details, _, _ = self.prepare(records=sh1_records(), count=2, goods=original,
            target_goods=template, require_matching_starting_goods=True)
        self.assertEqual(result[1058], struct.pack("<25i", *source_slots))
        self.assertEqual(original, bytearray(struct.pack("<25i", *source_slots)))
        self.assertEqual(template, bytearray(struct.pack("<25i", *target_slots)))
        expected = objectives.encode_objectives(objectives.decode_objectives(struct.pack("<I", 2), sh1_records()),
                                               bytes(4), bytes(45600), target_year=1066)
        self.assertEqual(result[1062], expected[1062])
        self.assertEqual(result[1063], expected[1063])
        self.assertEqual(result[1056], struct.pack("<i", 1066))
        self.assertEqual(details["starting_gold"], 500)
        self.assertNotIn("dated_timeline", details)
        # Ordinary gold-only transfer still keeps every template non-gold word.
        ordinary, _, _, _ = self.prepare(records=sh1_records(), count=2, goods=original, target_goods=template)
        target_slots[15] = 500
        self.assertEqual(ordinary[1058], struct.pack("<25i", *target_slots))

    def test_full_invasion_uses_verified_editor_bounds_and_refuses_invalid_values_in_either_map(self):
        bounds = {2: 5000, 3: 200, 10: 1000, 11: 1000, 12: 1000, 13: 1000, 14: 200, 21: 200, 23: 200}
        for slot, maximum in bounds.items():
            for side in ("goods", "target_goods"):
                for amount in (-1, maximum + 1):
                    values = [0] * 25
                    values[slot] = amount
                    with self.subTest(slot=slot, side=side, amount=amount), self.assertRaisesRegex(
                            ValueError, "nonnegative|verified editor limit"):
                        self.prepare(records=sh1_records(), count=2, require_matching_starting_goods=True,
                                     **{side: struct.pack("<25i", *values)})
            # Pure admission at each actual table maximum, not a native range claim.
            values = [0] * 25
            values[slot] = maximum
            accepted, _, _, _ = self.prepare(records=sh1_records(), count=2, goods=struct.pack("<25i", *values),
                                             require_matching_starting_goods=True)
            self.assertEqual(accepted[1058], struct.pack("<25i", *values))
            cleared, _, _, _ = self.prepare(records=sh1_records(), count=2, goods=bytes(100),
                target_goods=struct.pack("<25i", *values), require_matching_starting_goods=True)
            self.assertEqual(cleared[1058], bytes(100))
        for side in ("goods", "target_goods"):
            values = [0] * 25
            values[1] = -1
            with self.subTest(side=side), self.assertRaisesRegex(ValueError, "nonnegative"):
                self.prepare(records=sh1_records(), count=2, require_matching_starting_goods=True,
                             **{side: struct.pack("<25i", *values)})

        for side in ("goods", "target_goods"):
            for amount in (-1, 10001):
                values = [0] * 25
                values[15] = amount
                with self.subTest(side=side, gold=amount), self.assertRaisesRegex(
                        ValueError, "Starting gold|nonnegative"):
                    self.prepare(records=sh1_records(), count=2, require_matching_starting_goods=True,
                                 **{side: struct.pack("<25i", *values)})

    def test_full_invasion_does_not_extend_the_exact_dated_economy(self):
        values = [0] * 25
        values[15], values[2] = 500, 100
        with self.assertRaisesRegex(ValueError, "original starting goods"):
            self.prepare(goods=struct.pack("<25i", *values), require_matching_starting_goods=True)
        with self.assertRaisesRegex(ValueError, "complete starting economy"):
            self.prepare(target_goods=struct.pack("<25i", *values), require_matching_starting_goods=True)

    def test_legacy_gold_preparer_receipt_and_output_remain_unchanged(self):
        source = sh1_records()
        result, details, _, _ = self.prepare(records=source, count=2)
        expected = objectives.encode_objectives(objectives.decode_objectives(struct.pack("<I", 2), source),
                                                 bytes(4), bytes(45600), target_year=1066)
        self.assertEqual(result[1062], expected[1062])
        self.assertEqual(result[1063], expected[1063])
        self.assertEqual(details, {"objectives": [{"threshold": 123, "outcome": "win"},
                         {"threshold": 456, "outcome": "lose"}], "source_version": 202,
                         "target_version": 236, "target_event_year": 1066, "starting_gold": 500})
