"""Partial scenario transport; reuse maintained synthetic map/writer fixtures.

No proprietary event bytes, native DLL, game or runtime acceptance is embedded.
The codec deliberately preserves opaque active fields, while the full v202
converter remains a separate refusing contract.
"""
from dataclasses import FrozenInstanceError, replace
import hashlib
import os
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_legacy_scenario as scenario
from test_sh1de_map_inventory import fixture as source_fixture
from test_sh1de_map_payload import compressed
from test_shcde_map_rewrite import fixture as target_fixture
from test_sh1de_height_transfer import section


def role_block(data, role=(3, 1)):
    at = 4
    for _ in range(4):
        at += 4 + struct.unpack_from("<I", data, at)[0]
    length = struct.unpack_from("<I", data, at)[0]
    payload = struct.pack("<ii", *role)
    return data[:at] + struct.pack("<I", len(payload)) + payload + data[at + 4 + length:]


def authored_rows(count):
    # Original generated numbers; include disabled condition bytes, repeat
    # bytes and actions outside the ordinary gold recognizer deliberately.
    result = bytearray(37600)
    for index in range(count):
        row = index * 188
        struct.pack_into("<iiihhiihBB", result, row, index % 12, 1729 + index, 3, 0, 0,
                         index, 999 if index == 0 else 11, 1, index % 3, index % 13)
        result[row + 31:row + 188] = bytes((index * 37 + offset) % 256 for offset in range(157))
    return bytes(result)


class LegacyScenarioTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="lf-legacy-scenario-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve(strict=True)
        self.source, self.base, self.output = (self.root / name for name in ("source.map", "world.map", "out.map"))
        self.records = authored_rows(2)
        self.source_goods = [0] * 25
        for slot, value in ((2, 100), (3, 10), (10, 20), (11, 20), (12, 30), (13, 30), (14, 12), (15, 500), (21, 4), (23, 2)):
            self.source_goods[slot] = value
        self.write_inputs()

    def write_inputs(self, *, version=201, source_size=300, source_role=(3, 1), source_count=2,
                     source_records=None, source_goods=None, source_count_compressed=False,
                     base_size=300, base_role=(3, 1), base_count=0, base_records=None, base_goods=None):
        source_records = self.records if source_records is None else source_records
        source_goods = self.source_goods if source_goods is None else source_goods
        count = struct.pack("<I", source_count)
        original, _ = source_fixture(version=version, entries=[
            (1050, 0, 4, struct.pack("<I", source_size)), (1056, 0, 4, struct.pack("<i", 1729)),
            (1057, 0, 4, struct.pack("<i", 10)), (1058, 0, 100, struct.pack("<25i", *source_goods)),
            compressed(1062, count) if source_count_compressed else (1062, 0, 4, count),
            compressed(1063, source_records), (1999, 0, 13, b"source opaque")], tail=b"retained source tail")
        target, _ = target_fixture(entries=[
            (1050, 0, struct.pack("<I", base_size)), (1056, 0, struct.pack("<i", 1181)),
            (1057, 0, bytes(4)), (1058, 0, struct.pack("<25i", *([0] * 25 if base_goods is None else base_goods))),
            (1062, 0, struct.pack("<I", base_count)), (1063, 1, bytes(45600) if base_records is None else base_records),
            (4013, 1, b"existing world-worker building bytes"), (3015, 1, b"existing world-worker unit bytes"),
            (9999, 0, b"opaque world context")], sixth=bytes(80) + struct.pack("<I", base_size), tail=b"retained world tail")
        self.source.write_bytes(role_block(original, source_role))
        self.base.write_bytes(role_block(target, base_role))

    def prepare(self, **options):
        return scenario.prepare_legacy_scenario(self.source, self.base, source_profile=scenario.PROFILE, **options)

    def test_codec_boundaries_and_every_active_byte_order_are_preserved(self):
        for count in (0, 1, 200):
            with self.subTest(count=count):
                original = authored_rows(count)
                result, details = scenario.transport_active_events(struct.pack("<I", count), original, bytes(4), bytes(45600))
                self.assertEqual(result[1062], struct.pack("<I", count))
                self.assertEqual(len(result[1063]), 45600)
                for index in range(count):
                    self.assertEqual(result[1063][index * 228:index * 228 + 188], original[index * 188:(index + 1) * 188])
                    self.assertEqual(result[1063][index * 228 + 188:(index + 1) * 228], bytes(40))
                self.assertEqual(result[1063][count * 228:], bytes((200 - count) * 228))
                self.assertEqual(details[0], count)

    def test_codec_refuses_bad_framing_nonempty_target_and_mutable_inputs(self):
        ordinary = (struct.pack("<I", 2), self.records, bytes(4), bytes(45600))
        for args in ((bytes(3), *ordinary[1:]), (struct.pack("<I", 201), *ordinary[1:]),
                     (ordinary[0], self.records[:-1], *ordinary[2:]),
                     (*ordinary[:2], struct.pack("<I", 1), ordinary[3]),
                     (*ordinary[:3], b"\x01" + bytes(45599)), (*ordinary[:3], bytes(45599)),
                     (ordinary[0], bytearray(self.records), *ordinary[2:])):
            with self.subTest(lengths=[len(value) for value in args]), self.assertRaises(ValueError):
                scenario.transport_active_events(*args)

    def test_nonzero_inactive_default_refusal_and_explicit_source_tail_hold(self):
        records = bytearray(self.records); records[5 * 188 + 77] = 42
        self.write_inputs(source_records=bytes(records))
        with self.assertRaisesRegex(ValueError, "inactive source"):
            self.prepare()
        plan = self.prepare(inactive_policy=scenario.HOLD_INACTIVE)
        result = scenario.stage_legacy_scenario(plan, self.output)
        inactive = result["inactive_source"]
        self.assertEqual(inactive["nonzero_slots"], [5])
        self.assertEqual(inactive["sha256"], hashlib.sha256(bytes(records)[2 * 188:]).hexdigest())
        self.assertFalse(inactive["copied_to_target"])
        self.assertFalse(result["complete_source_event_table_copied"])
        self.assertEqual(scenario.rewrite.read_section(self.output, 1063)[2 * 228:], bytes(198 * 228))
        with self.assertRaises(ValueError):
            self.prepare(inactive_policy="preserve-all-without-qualification")

    def test_stage_replaces_only_five_sections_with_exact_date_and_all25_goods(self):
        original, base = self.source.read_bytes(), self.base.read_bytes()
        plan = self.prepare()
        result = scenario.stage_legacy_scenario(plan, self.output)
        for sid, expected in plan.replacement_sections:
            self.assertEqual(scenario.rewrite.read_section(self.output, sid), expected)
        self.assertEqual(set(dict(plan.replacement_sections)), set(scenario.SECTIONS))
        for sid in (1050, 4013, 3015, 9999):
            self.assertEqual(scenario.rewrite.read_section(self.output, sid), scenario.rewrite.read_section(self.base, sid))
        self.assertTrue(self.output.read_bytes().endswith(b"retained world tail"))
        self.assertEqual((self.source.read_bytes(), self.base.read_bytes()), (original, base))
        self.assertEqual(result["authored_start_year"], 1729)
        self.assertEqual(result["authored_start_month0"], 10)
        self.assertEqual(result["authored_starting_goods"], self.source_goods)
        for flag in ("action_admission_qualified", "live_stock_delivery_qualified", "native_loading_verified", "full_invasion_converted", "gameplay_verified"):
            self.assertIs(result[flag], False)
        self.assertEqual(list(self.root.glob(".legacy-scenario-*.map")), [])

    def test_source_version_role_size_and_raw_framing_remain_explicit(self):
        cases = ({"version": 202}, {"source_size": 400}, {"source_role": (0, 3)},
                 {"base_size": 400}, {"base_role": (0, 3)}, {"source_count_compressed": True})
        for options in cases:
            with self.subTest(options=options):
                self.write_inputs(**options)
                with self.assertRaises(ValueError): self.prepare()
                self.assertFalse(self.output.exists())
        self.write_inputs()
        with self.assertRaises(ValueError):
            scenario.prepare_legacy_scenario(self.source, self.base, source_profile="sh1de-202")

    def test_crc_and_empty_target_preconditions_are_not_bypassed(self):
        for side in ("source", "base"):
            self.write_inputs()
            path = getattr(self, side)
            data = bytearray(path.read_bytes())
            row = section(bytes(data), 1063, target=side == "base")
            data[row["absolute_offset"] + 8] ^= 1
            path.write_bytes(data)
            with self.subTest(side=side), self.assertRaises(ValueError): self.prepare()
        for options in ({"base_count": 1}, {"base_records": b"\x01" + bytes(45599)}, {"base_records": bytes(45599)}):
            self.write_inputs(**options)
            with self.subTest(options=list(options)), self.assertRaises(ValueError): self.prepare()

    def test_only_qualified_goods_may_differ_and_existing_bounds_remain(self):
        goods = list(self.source_goods); goods[1] = 3
        self.write_inputs(source_goods=goods)
        with self.assertRaisesRegex(ValueError, "Unqualified starting-goods"):
            self.prepare()
        base = [0] * 25; base[1] = 3
        self.write_inputs(source_goods=goods, base_goods=base)
        self.assertEqual(struct.unpack("<25i", dict(self.prepare().replacement_sections)[1058]), tuple(goods))
        for slot, value in ((2, 5001), (3, 201), (15, 10001), (23, -1)):
            source = list(self.source_goods); source[slot] = value
            self.write_inputs(source_goods=source)
            with self.subTest(slot=slot, value=value), self.assertRaises(ValueError): self.prepare()

    def test_plan_owns_immutable_bytes_and_forged_replacements_refuse(self):
        plan = self.prepare()
        with self.assertRaises(FrozenInstanceError): plan.inactive_policy = scenario.HOLD_INACTIVE
        altered = replace(plan, replacement_sections=((1056, b"evil"), *plan.replacement_sections[1:]))
        with patch.object(scenario.rewrite, "rewrite_map") as writer, self.assertRaisesRegex(ValueError, "Prepared scenario"):
            scenario.stage_legacy_scenario(altered, self.output)
        writer.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_stale_world_base_preimages_refuse_even_if_metadata_is_restored(self):
        plan = self.prepare(); before = self.base.stat()
        data = bytearray(self.base.read_bytes())
        row = section(bytes(data), 1057, target=True)
        data[row["absolute_offset"]] = 1
        self.base.write_bytes(data)
        os.utime(self.base, ns=(before.st_atime_ns, before.st_mtime_ns))
        with patch.object(scenario.rewrite, "rewrite_map") as writer, self.assertRaises(ValueError):
            scenario.stage_legacy_scenario(plan, self.output)
        writer.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_source_change_during_encoding_never_publishes_output(self):
        plan = self.prepare(); encoder = scenario.encode_dcl_runs
        def changed(raw, **options):
            self.source.write_bytes(self.source.read_bytes() + b"concurrent source change")
            return encoder(raw, **options)
        with patch.object(scenario, "encode_dcl_runs", side_effect=changed), self.assertRaisesRegex(ValueError, "changed"):
            scenario.stage_legacy_scenario(plan, self.output)
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.glob(".legacy-scenario-*.map")), [])

    def test_failed_draft_verification_is_before_exclusive_publication(self):
        plan = self.prepare(); read = scenario._target_sections
        def wrong(path):
            return () if Path(path).name.startswith(".legacy-scenario-") else read(path)
        with patch.object(scenario, "_target_sections", side_effect=wrong), self.assertRaisesRegex(ValueError, "selected bytes"):
            scenario.stage_legacy_scenario(plan, self.output)
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.glob(".legacy-scenario-*.map")), [])

    def test_same_metadata_input_change_during_encoding_is_caught_by_content_pin(self):
        encoder = scenario.encode_dcl_runs
        for side in ("source", "base"):
            self.write_inputs(); plan = self.prepare(); path = getattr(self, side)
            def changed(raw, **options):
                before = path.stat(); data = bytearray(path.read_bytes())
                data[-1] ^= 1  # Opaque tail: same size and all five selected fields intact.
                path.write_bytes(data)
                os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
                return encoder(raw, **options)
            with self.subTest(side=side), patch.object(scenario, "encode_dcl_runs", side_effect=changed), \
                    self.assertRaisesRegex(ValueError, "content changed"):
                scenario.stage_legacy_scenario(plan, self.output)
            self.assertFalse(self.output.exists())
            self.assertEqual(list(self.root.glob(".legacy-scenario-*.map")), [])

    def test_concurrent_winner_at_final_publication_is_preserved(self):
        plan = self.prepare(); link = os.link
        def winner(source, target):
            if Path(target) == self.output:
                self.output.write_bytes(b"foreign final-boundary winner")
            return link(source, target)
        with patch.object(scenario.os, "link", side_effect=winner), self.assertRaises(FileExistsError):
            scenario.stage_legacy_scenario(plan, self.output)
        self.assertEqual(self.output.read_bytes(), b"foreign final-boundary winner")
        self.assertEqual(list(self.root.glob(".legacy-scenario-*.map")), [])

    def test_existing_output_and_protected_root_refusals_preserve_foreign_bytes(self):
        plan = self.prepare(); self.output.write_bytes(b"foreign existing")
        with self.assertRaises(ValueError): scenario.stage_legacy_scenario(plan, self.output)
        self.assertEqual(self.output.read_bytes(), b"foreign existing")
        with self.assertRaises(ValueError):
            scenario.stage_legacy_scenario(plan, self.root / "blocked.map", protected_roots=(self.root,))
        self.assertFalse((self.root / "blocked.map").exists())

    def test_current_v202_gold_preparer_still_refuses_original201(self):
        with self.assertRaisesRegex(ValueError, "version 202"):
            scenario.objectives.prepare_objectives(self.source, self.base, include_starting_gold=True, preserve_start_date=True)


if __name__ == "__main__":
    unittest.main()
