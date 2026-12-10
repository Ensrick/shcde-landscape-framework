"""Original synthetic archer admission controls; no proprietary map bodies.

The finite native-body policy cannot have an honest synthetic native positive.
Mechanism positives therefore replace ONLY the known-hash policy inside an
explicit fixture context. The original policy still refuses this invented body.
The successor validates all derived position values before masking exactly20
position bytes. Private qualification against native maps is a separate check.
"""
from contextlib import contextmanager
from dataclasses import FrozenInstanceError
import hashlib
import importlib.util
import os
from pathlib import Path
import struct
import sys
import unittest
from unittest import mock


TOOLS = Path(os.environ.get("SH1DE_TEST_TOOLS", Path(__file__).resolve().parents[1] / "tools"))
SUBJECT = Path(os.environ.get("SH1DE_ARCHER_SUBJECT", TOOLS / "sh1de_archer_plan.py"))
sys.path.insert(0, str(TOOLS))
_spec = importlib.util.spec_from_file_location("sh1de_archer_plan_under_test", SUBJECT)
archer = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = archer
_spec.loader.exec_module(archer)

PRIMARY_BYTES, LEGACY_BYTES, TILE_BYTES = 3132000, 1566000, 160800
WINDOW_START, WINDOW_BYTES = 1048, 1044
COORDINATE_WORDS = (1240, 1242, 1268, 1270, 1280, 1282)
WORLD_CENTERS = (1226, 1228)
TILE_ORDINAL = 1256


def ordinal(x, y):
    """Independent packed-diamond arithmetic, also checking fixture coordinates."""
    width = 2 * min(y + 1, 400 - y)
    first = (400 - width) // 2
    if not 0 <= y < 400 or not first <= x < first + width:
        raise ValueError("Synthetic point lies outside the 400 diamond")
    return sum(2 * min(row + 1, 400 - row) for row in range(y)) + x - first


def synthetic_sections(x=270, y=243):
    # This invented opaque pattern is not copied from a game or native save.
    primary = bytearray(PRIMARY_BYTES)
    primary[WINDOW_START:WINDOW_START + WINDOW_BYTES] = bytes(
        (index * 37 + 11) & 255 for index in range(WINDOW_BYTES)
    )
    for absolute in (1060, 1172, 1194):
        struct.pack_into("<H", primary, absolute, 1)
    struct.pack_into("<H", primary, 1186, 22)
    for at_x, at_y in ((1240, 1242), (1268, 1270), (1280, 1282)):
        struct.pack_into("<HH", primary, at_x, x, y)
    struct.pack_into("<HH", primary, WORLD_CENTERS[0], 8 * x + 4, 8 * y + 4)
    struct.pack_into("<I", primary, TILE_ORDINAL, ordinal(x, y))
    tiles = bytearray(TILE_BYTES)
    struct.pack_into("<H", tiles, 2 * ordinal(x, y), 1)
    raw = bytes(primary)
    return raw, raw[:LEGACY_BYTES], bytes(tiles)


def normalized_hash(primary):
    # Six UInt16 tile-coordinate copies, two UInt16 world centers and one
    # UInt32 packed ordinal are exactly20 bytes. Their relationships are checked
    # independently by the actual production parser before policy admission.
    body = bytearray(primary[WINDOW_START:WINDOW_START + WINDOW_BYTES])
    for absolute in COORDINATE_WORDS + WORLD_CENTERS:
        struct.pack_into("<H", body, absolute - WINDOW_START, 0)
    struct.pack_into("<I", body, TILE_ORDINAL - WINDOW_START, 0)
    return hashlib.sha256(body).hexdigest()


def changed_primary(sections, changes):
    primary, _, tiles = sections
    edited = bytearray(primary)
    for offset, value in changes:
        struct.pack_into("<H", edited, offset, value)
    primary = bytes(edited)
    return primary, primary[:LEGACY_BYTES], tiles


@contextmanager
def synthetic_policy(primary):
    """A test-only policy seam, never native-profile or production readiness."""
    digest = normalized_hash(primary)
    with mock.patch.object(archer, "KNOWN_NORMALIZED_BODY_HASHES", frozenset((digest,))):
        yield digest


class StandingArcherPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sections = synthetic_sections()

    def parse(self, sections=None, *, version=202, size=400, role=(3, 1)):
        return archer.parse_sections(version, size, role, *(sections or self.sections))

    def refuses_even_if_body_was_authorized(self, sections, **profile):
        # This isolates the structural/semantic guard from the exact-body guard.
        with synthetic_policy(sections[0]), self.assertRaises(ValueError):
            self.parse(sections, **profile)

    def test_unmodified_native_policy_refuses_an_invented_body(self):
        digest = normalized_hash(self.sections[0])
        self.assertNotIn(digest, archer.KNOWN_NORMALIZED_BODY_HASHES)
        with self.assertRaises(ValueError):
            self.parse()

    def test_coordinate_normalization_and_typed_translation_under_explicit_fixture_policy(self):
        policy_before = archer.KNOWN_NORMALIZED_BODY_HASHES
        digest = normalized_hash(self.sections[0])
        for x, y in ((270, 243), (160, 230), (218, 179)):
            sections = synthetic_sections(x, y)
            with self.subTest(point=(x, y)), synthetic_policy(self.sections[0]):
                plan = self.parse(sections)
                self.assertIsInstance(plan, archer.StandingArcherPlan)
                self.assertEqual((plan.source_x, plan.source_y), (x, y))
                self.assertEqual((plan.target_x, plan.target_y), (x + 200, y + 200))
                self.assertEqual(plan.normalized_body_sha256, digest)
                data = plan.as_dict()
                self.assertEqual((data["source_reference"], data["unit_type"]), (1, 22))
                self.assertEqual(data["initial_owner_consensus"], [1, 1, 1])
                self.assertFalse(data["unique_mutable_owner_proven"])
                self.assertEqual(plan.native_operation(), {
                    "mapper": 270, "player": 1, "native_x": x + 200, "native_y": y + 200,
                    "brush_size": 0, "in_game_not_editor": False, "constructing_only": False,
                    "mouse_states": [3], "guarded_editor_tick_after_each": True,
                })
        self.assertEqual(archer.KNOWN_NORMALIZED_BODY_HASHES, policy_before)

    def test_coordinate_words_are_the_only_bytes_ignored_by_the_fingerprint(self):
        # First/last body bytes and the audited-but-uninterpreted changing words
        # must not silently become animation/state exclusions.
        for offset in (1048, 1066, 1072, 1104, 1108, 1112, 1116, 1124,
                       1184, 1200, 1348, 1720, 1732, 1748, 1752, 1770,
                       1772, 1774, 1892, 1896, 1934, 1940, 1944, 2048, 2080, 2091):
            edited = bytearray(self.sections[0])
            edited[offset] ^= 1
            raw = bytes(edited)
            sections = raw, raw[:LEGACY_BYTES], self.sections[2]
            with self.subTest(offset=offset), synthetic_policy(self.sections[0]), self.assertRaises(ValueError):
                self.parse(sections)

    def test_every_coordinate_copy_must_agree_with_the_native_tile_reference(self):
        for absolute in COORDINATE_WORDS:
            value = struct.unpack_from("<H", self.sections[0], absolute)[0]
            sections = changed_primary(self.sections, ((absolute, value - 1),))
            with self.subTest(offset=absolute):
                self.refuses_even_if_body_was_authorized(sections)
        sections = list(synthetic_sections(160, 230))
        sections[2] = self.sections[2]
        self.refuses_even_if_body_was_authorized(tuple(sections))

    def test_world_centers_must_match_eight_times_each_tile_coordinate_plus_four(self):
        # Authorizing the changed hash cannot bypass this derived-value check.
        for absolute, expected in ((1226, 8 * 270 + 4), (1228, 8 * 243 + 4)):
            for bad in (expected - 4, expected + 8):
                sections = changed_primary(self.sections, ((absolute, bad),))
                with self.subTest(offset=absolute, value=bad):
                    self.refuses_even_if_body_was_authorized(sections)

    def test_saved_packed_ordinal_must_match_the_independent_tile_reference(self):
        primary, _, tiles = self.sections
        expected = ordinal(270, 243)
        for bad in (0, expected - 1, expected + 1, 80400):
            edited = bytearray(primary)
            struct.pack_into("<I", edited, TILE_ORDINAL, bad)
            raw = bytes(edited)
            with self.subTest(value=bad):
                self.refuses_even_if_body_was_authorized((raw, raw[:LEGACY_BYTES], tiles))

    def test_owner_words_require_unanimous_initial_player_one(self):
        cases = [((offset, 2),) for offset in (1060, 1172, 1194)]
        cases += [tuple((offset, owner) for offset in (1060, 1172, 1194)) for owner in (0, 2, 3)]
        for changes in cases:
            with self.subTest(changes=changes):
                self.refuses_even_if_body_was_authorized(changed_primary(self.sections, changes))

    def test_unknown_or_missing_type_is_not_admitted_by_a_known_body_policy(self):
        for kind in (0, 24, 65535):
            with self.subTest(kind=kind):
                self.refuses_even_if_body_was_authorized(changed_primary(self.sections, ((1186, kind),)))

    def test_exactly_one_reference_one_and_no_extra_reference_is_required(self):
        primary, legacy, original = self.sections
        cases = {"none": bytes(TILE_BYTES)}
        for name, at, value in (("ref2_only", ordinal(270, 243), 2),
                                ("unknown_ref", ordinal(270, 243), 3),
                                ("duplicate_ref1", ordinal(160, 230), 1),
                                ("extra_ref2", ordinal(160, 230), 2)):
            tiles = bytearray(original)
            struct.pack_into("<H", tiles, at * 2, value)
            cases[name] = bytes(tiles)
        for name, tiles in cases.items():
            with self.subTest(case=name):
                self.refuses_even_if_body_was_authorized((primary, legacy, tiles))

    def test_every_byte_outside_the_witness_window_must_remain_zero(self):
        for offset in (0, 1047, 2092, 3136, LEGACY_BYTES - 1, PRIMARY_BYTES - 1):
            primary = bytearray(self.sections[0])
            primary[offset] = 1
            raw = bytes(primary)
            with self.subTest(offset=offset):
                self.refuses_even_if_body_was_authorized((raw, raw[:LEGACY_BYTES], self.sections[2]))

    def test_legacy_mirror_must_match_even_when_the_primary_body_is_known(self):
        primary, legacy, tiles = self.sections
        for offset in (0, 1194, LEGACY_BYTES - 1):
            edited = bytearray(legacy)
            edited[offset] ^= 1
            with self.subTest(offset=offset):
                self.refuses_even_if_body_was_authorized((primary, bytes(edited), tiles))

    def test_unknown_profiles_and_wrong_shapes_refuse_without_a_partial_plan(self):
        for profile in ({"version": 201}, {"version": 202.0}, {"size": 300},
                        {"size": 400.0}, {"size": True}, {"role": (0, 3)}):
            with self.subTest(profile=profile):
                self.refuses_even_if_body_was_authorized(self.sections, **profile)
        primary, legacy, tiles = self.sections
        for name, sections in (("primary_short", (primary[:-2], legacy, tiles)),
                               ("primary_long", (primary + b"\0\0", legacy, tiles)),
                               ("legacy_short", (primary, legacy[:-2], tiles)),
                               ("tile_short", (primary, legacy, tiles[:-2])),
                               ("mutable_primary", (bytearray(primary), legacy, tiles))):
            with self.subTest(case=name):
                self.refuses_even_if_body_was_authorized(sections)

    def test_plan_is_immutable(self):
        with synthetic_policy(self.sections[0]):
            plan = self.parse()
        with self.assertRaises(FrozenInstanceError):
            plan.source_x = 0

    def observer_fixture(self):
        with synthetic_policy(self.sections[0]):
            plan = self.parse()
        # Original synthetic tick record, not a copied native or saved body.
        row = [0] * 21
        row[0], row[1], row[2] = 2, plan.target_x, plan.target_y
        row[3], row[10], row[20] = 1, 1, 22
        return plan, row

    def test_first_view_applies_delete_move_and_type_updates_in_native_order(self):
        plan, live = self.observer_fixture()
        deleted = list(live)
        deleted[3] = 0
        moved = list(live)
        moved[1] += 1
        other_type = list(live)
        other_type[20] = 24
        for name, later in (("delete", deleted), ("move", moved), ("type", other_type)):
            with self.subTest(later=name), self.assertRaises(ValueError):
                archer.copy_native_archer(live + later, 2, 42, plan)
        observed = archer.copy_native_archer(deleted + live, 2, 42, plan)
        self.assertEqual(observed["ids"], [1])
        self.assertTrue(observed["sequential_update_delete"])

    def test_first_view_requires_complete_nonempty_matching_records(self):
        plan, live = self.observer_fixture()
        for count, capacity in ((0, 0), (-1, 21), (1, 20), (2, 21), (True, 21), (1.0, 21)):
            with self.subTest(count=count, capacity=capacity), self.assertRaises(ValueError):
                archer.copy_native_archer(live, count, capacity, plan)
        for field, value in ((0, 12), (1, plan.target_x - 1), (3, 0), (10, 2), (20, 24)):
            changed = list(live)
            changed[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                archer.copy_native_archer(changed, 1, 21, plan)

    def test_first_view_returns_owned_words_and_never_uses_colour_as_owner(self):
        plan, live = self.observer_fixture()
        live[7] = 2
        observed = archer.copy_native_archer(live, 1, 21, plan)
        self.assertFalse(observed["colour_is_owner_provenance"])
        live[1] = 0
        self.assertEqual(observed["final_matching_records"][0][1:3], [plan.target_x, plan.target_y])

    def test_first_view_identity_and_retained_evidence_budgets_are_bounded(self):
        # These exact limits cap the public borrowed-buffer helper's owned proof
        # allocation. They are admission bounds, not an inferred game unit limit.
        plan, live = self.observer_fixture()
        for total_ids in (128, 129):
            rows = [list(live)]
            for identity in range(2, total_ids + 1):
                row = list(live)
                row[1], row[10], row[20] = plan.target_x - 1, identity, 24
                rows.append(row)
            words = [word for row in rows for word in row]
            with self.subTest(distinct_ids=total_ids):
                if total_ids == 128:
                    self.assertEqual(archer.copy_native_archer(words, total_ids, len(words), plan)["ids"], [1])
                else:
                    with self.assertRaises(ValueError):
                        archer.copy_native_archer(words, total_ids, len(words), plan)
        self.assertEqual(len(archer.copy_native_archer(live * 64, 64, 21 * 64, plan)["records"]), 64)
        with self.assertRaises(ValueError):
            archer.copy_native_archer(live * 65, 65, 21 * 65, plan)


if __name__ == "__main__":
    unittest.main()
