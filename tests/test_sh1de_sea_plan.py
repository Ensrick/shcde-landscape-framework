"""Original synthetic SEA4 plan/profile checks; no local maps or native calls.

The seven25-cell literals are the narrowly witnessed isolated SEA4 profile.
Run encoding only packages fixture bytes; encoder correctness is tested in the
payload suite. These cases do not admit connected sea or general water terrain.
"""
from dataclasses import FrozenInstanceError, replace
from functools import lru_cache
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_sea_plan as sea
import sh1de_map_inventory as inventory
from sh1de_map_payload import encode_dcl_runs
from test_sh1de_height_transfer import layout, section, array_word
from test_sh1de_map_inventory import fixture as source_fixture
from test_shcde_map_rewrite import fixture as target_fixture, changed


WIDTHS = {1003: 4, 1005: 1, 1045: 1, 1006: 1, 1007: 2, 1030: 1, 1037: 1,
          1004: 2, 1012: 2}
BASELINE = {1003: 32768, 1005: 8, 1045: 8, 1006: 0, 1007: 16, 1030: 255,
            1037: 0, 1004: 0, 1012: 0}
PROFILE = {
    1003: (32768, 32768, 32768, 32768, 32768,
           32768, 0, 0, 0, 32768,
           32768, 0, 1, 0, 32768,
           32768, 0, 0, 0, 32768,
           32768, 32768, 32768, 32768, 32768),
    1005: (8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 0, 8, 8,
           8, 8, 8, 8, 8, 8, 8, 8, 8, 8),
    1045: (8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 0, 8, 8,
           8, 8, 8, 8, 8, 8, 8, 8, 8, 8),
    1006: (0, 0, 0, 0, 0, 0, 8, 8, 0, 0, 0, 8, 0, 0, 0,
           0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
    1007: (16, 16, 16, 16, 16, 16, 19, 18, 16, 16, 16, 17, 256, 16, 16,
           16, 16, 16, 16, 16, 16, 16, 16, 16, 16),
    1030: (255, 255, 255, 255, 255, 255, 247, 239, 223, 255,
           255, 251, 0, 191, 255, 255, 253, 254, 127, 255,
           255, 255, 255, 255, 255),
    1037: (0,) * 25,
}
SOURCE_POINT = (218, 179)
TARGET_POINT = (418, 379)
FORMATS = {1: "<B", 2: "<H", 4: "<I"}


@lru_cache(maxsize=2)
def rows(size):
    """Build the test oracle by walking rows, independent of the product formula."""
    result, offset = [], 0
    for y in range(size):
        width = 2 * min(y + 1, size - y)
        result.append((offset, (size - width) // 2, width))
        offset += width
    return tuple(result)


def ordinal(x, y, size):
    if not 0 <= y < size:
        raise ValueError("Synthetic point outside rows")
    offset, first, width = rows(size)[y]
    if not first <= x < first + width:
        raise ValueError("Synthetic point outside diamond")
    return offset + x - first


def put(layers, identity, xy, value, *, target=False):
    size = 800 if target else 400
    struct.pack_into(FORMATS[WIDTHS[identity]], layers[identity],
                     ordinal(*xy, size) * WIDTHS[identity], value)


def layers(*, target=False, profiled=False, point=None):
    size = 800 if target else 400
    count = size * (size + 2) // 2
    result = {identity: bytearray(struct.pack(FORMATS[width], BASELINE[identity]) * count)
              for identity, width in WIDTHS.items()}
    if profiled:
        point = point or (TARGET_POINT if target else SOURCE_POINT)
        for identity, values in PROFILE.items():
            for index, value in enumerate(values):
                put(result, identity, (point[0] + index % 5 - 2,
                                       point[1] + index // 5 - 2), value, target=target)
    return result


@lru_cache(maxsize=32)
def wrapped(data):
    encoded = encode_dcl_runs(data)
    return struct.pack("<III", len(data), len(encoded), zlib.crc32(data) & 0xFFFFFFFF) + encoded


def map_bytes(values, *, target=False, version=None, active=400, header_active=400):
    entries = [(1050, 0, struct.pack("<I", active))]
    for identity, data in values.items():
        entries.append((identity + (2000 if target else 0), 0, wrapped(bytes(data))))
    if not target:
        source_entries = [(1050, 0, 4, entries[0][2])]
        source_entries.extend((identity, 1, len(values[identity]), stored)
                              for identity, _, stored in entries[1:])
        return source_fixture(version=202 if version is None else version,
                              entries=source_entries, tail=b"source opaque tail")[0]
    # The existing builder supplies the preamble/directory layout. Store our
    # already-encoded wrappers as raw bytes, then declare their decoded extent
    # and compression flag. This avoids literal encoders' large bit lists.
    result, directory = target_fixture(entries=entries,
        sixth=bytes(80) + struct.pack("<I", header_active), tail=b"target opaque tail")
    result = bytearray(result)
    for index, (identity, data) in enumerate(values.items(), 1):
        struct.pack_into("<I", result, directory + 32 + index * 4, len(data))
        struct.pack_into("<I", result, directory + 32 + (3 * 200 + index) * 4, 1)
    if version is not None:
        struct.pack_into("<I", result, directory + 12, version)
    return bytes(result)


class SeaPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source_bytes = map_bytes(layers(profiled=True))
        cls.template_bytes = map_bytes(layers(target=True), target=True)
        cls.saved_bytes = map_bytes(layers(target=True, profiled=True), target=True)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / "source.map"
        self.template = self.root / "template.map"
        self.source.write_bytes(self.source_bytes)
        self.template.write_bytes(self.template_bytes)

    def assert_unchanged(self, source=None, target=None):
        self.assertEqual(self.source.read_bytes(), self.source_bytes if source is None else source)
        self.assertEqual(self.template.read_bytes(), self.template_bytes if target is None else target)
        self.assertEqual(set(self.root.iterdir()), {self.source, self.template})

    def refuse(self, source=None, target=None):
        source = self.source_bytes if source is None else source
        target = self.template_bytes if target is None else target
        self.source.write_bytes(source)
        self.template.write_bytes(target)
        with self.assertRaises(ValueError):
            sea.prepare_sea(self.source, self.template)
        self.assert_unchanged(source, target)

    def test_prepare_returns_frozen_bound_plan_and_exact_semantic_receipt(self):
        plan = sea.prepare_sea(self.source, self.template)
        self.assertIsInstance(plan, sea.SeaPlan)
        self.assertEqual((plan.source_x, plan.source_y, plan.source_ordinal), (218, 179, 32418))
        self.assertEqual((plan.target_x, plan.target_y, plan.target_ordinal), (418, 379, 144418))
        self.assertEqual(plan.source_ordinal, ordinal(*SOURCE_POINT, 400))
        self.assertEqual(plan.target_ordinal, ordinal(*TARGET_POINT, 800))
        self.assertEqual(plan.source_signature, inventory.signature(self.source.lstat()))
        self.assertEqual(plan.target_signature, inventory.signature(self.template.lstat()))
        self.assertIsInstance(plan.source_signature, tuple)
        self.assertIsInstance(plan.target_signature, tuple)
        expected = {"kind": "isolated_sea4", "mapper": 4,
                    "source": {"x": 218, "y": 179, "ordinal": 32418},
                    "target": {"x": 418, "y": 379, "ordinal": 144418}}
        self.assertEqual(plan.as_dict(), expected)
        changed_receipt = plan.as_dict()
        changed_receipt["source"]["x"] = -1
        self.assertEqual(plan.as_dict(), expected)
        with self.assertRaises(FrozenInstanceError):
            plan.source_x = 0
        self.assert_unchanged()

    def test_no_sea_returns_none_and_distant_other_words_are_not_interpreted(self):
        for profiled in (False, True):
            source = layers(profiled=profiled)
            put(source, 1003, (50, 200), 0x88000)
            before = map_bytes(source)
            self.source.write_bytes(before)
            with self.subTest(profiled=profiled):
                plan = sea.prepare_sea(self.source, self.template)
                if profiled:
                    self.assertIsInstance(plan, sea.SeaPlan)
                else:
                    self.assertIsNone(plan)
                self.assert_unchanged(before)

    def test_combined_multiple_river_and_impassable_words_are_refused(self):
        for name, point, word in (("combined", SOURCE_POINT, 0x8001),
                                  ("multiple", (173, 233), 1),
                                  ("river", (50, 200), 0x108000),
                                  ("impassable", (50, 200), 0x8080)):
            source = layers(profiled=True)
            put(source, 1003, point, word)
            with self.subTest(name=name):
                self.refuse(source=map_bytes(source))

    def test_source_profile_occupancy_halo_and_storage_edge_are_guarded(self):
        # Exercise the production surface guard on immutable decoded fixtures.
        # The public framing/CRC and representative refusal paths remain below
        # and in the seven unchanged test groups; avoid re-encoding each matrix.
        for identity in PROFILE:
            source = layers(profiled=True)
            if identity == 1003:
                point, value = (217, 179), 32768
            else:
                point, value = SOURCE_POINT, PROFILE[identity][12] + 1
            put(source, identity, point, value)
            immutable = {key: bytes(data) for key, data in source.items()}
            with self.subTest(profile_field=identity), self.assertRaises(ValueError):
                sea._check_surface(immutable, *SOURCE_POINT, 400, sea=True)
        for identity in (1004, 1012):
            source = layers(profiled=True)
            put(source, identity, (226, 187), 7)
            immutable = {key: bytes(data) for key, data in source.items()}
            with self.subTest(occupancy_halo=identity), self.assertRaises(ValueError):
                sea._check_surface(immutable, *SOURCE_POINT, 400, sea=True)
        # Native-authored outer surface values are outside the five-cell-wide
        # effect; the wider17x17 fence checks occupancy, not surface equality.
        source = layers(profiled=True)
        for dx, dy in ((4, -8), (4, 5)):
            for identity, value in ((1003, 0), (1005, 9), (1045, 9), (1006, 1)):
                put(source, identity, (218 + dx, 179 + dy), value)
        immutable = {key: bytes(data) for key, data in source.items()}
        self.assertIsNone(sea._check_surface(immutable, *SOURCE_POINT, 400, sea=True))
        edge = layers(profiled=True, point=(199, 4))
        immutable_edge = {key: bytes(data) for key, data in edge.items()}
        with self.subTest(raw_edge=True), self.assertRaises(ValueError):
            sea._check_surface(immutable_edge, 199, 4, 400, sea=True)
        self.assert_unchanged()
        # Keep real file readers and planner admission in representative tests.
        source = layers(profiled=True)
        put(source, 1007, SOURCE_POINT, 257)
        with self.subTest(public_profile=True):
            self.refuse(source=map_bytes(source))
        source = layers(profiled=True)
        put(source, 1004, (226, 187), 7)
        with self.subTest(public_occupancy=True):
            self.refuse(source=map_bytes(source))
        with self.subTest(public_edge=True):
            self.refuse(source=map_bytes(edge))

    def test_target_requires_restored_effect_baseline_and_clear_occupancy_halo(self):
        for identity in PROFILE:
            target = layers(target=True)
            put(target, identity, TARGET_POINT, BASELINE[identity] ^ 1, target=True)
            immutable = {key: bytes(data) for key, data in target.items()}
            with self.subTest(target_field=identity), self.assertRaises(ValueError):
                sea._check_surface(immutable, *TARGET_POINT, 800, sea=False)
        for identity in (1004, 1012):
            target = layers(target=True)
            put(target, identity, (426, 387), 1, target=True)
            immutable = {key: bytes(data) for key, data in target.items()}
            with self.subTest(target_occupancy=identity), self.assertRaises(ValueError):
                sea._check_surface(immutable, *TARGET_POINT, 800, sea=False)
        # Check the legitimate outer surface directly; actual staged/reopened
        # maps have their separate native-derived pure qualification.
        target = layers(target=True)
        for dx, dy in ((4, -8), (4, 5)):
            for identity, value in ((1003, 0), (1005, 9), (1045, 9), (1006, 1)):
                put(target, identity, (418 + dx, 379 + dy), value, target=True)
        immutable = {key: bytes(data) for key, data in target.items()}
        self.assertIsNone(sea._check_surface(immutable, *TARGET_POINT, 800, sea=False))
        self.assert_unchanged()
        # Retain public-reader refusals for the unrestored center-height0 and
        # for an already-painted SEA4 target instead of a pre-stroke baseline.
        target = layers(target=True)
        put(target, 1005, TARGET_POINT, 0, target=True)
        put(target, 1045, TARGET_POINT, 0, target=True)
        self.refuse(target=map_bytes(target, target=True))
        self.refuse(target=self.saved_bytes)

    def test_envelope_crc_width_and_layer_presence_are_required(self):
        for target, original, identity in ((False, self.source_bytes, 1003),
                                            (True, self.template_bytes, 3037)):
            row = section(original, identity, target)
            offset = row["absolute_offset"] + 8
            invalid = changed(original, offset, struct.unpack_from("<I", original, offset)[0] ^ 1)
            with self.subTest(target_crc=target):
                self.refuse(target=invalid) if target else self.refuse(source=invalid)
        for target in (False, True):
            value = layers(target=target, profiled=not target)
            value[1007] = value[1007][:-1]
            with self.subTest(target_width=target):
                invalid = map_bytes(value, target=target)
                self.refuse(target=invalid) if target else self.refuse(source=invalid)
            original = self.template_bytes if target else self.source_bytes
            missing = array_word(original, 3030 if target else 1030, 2, 8888, target)
            with self.subTest(target_missing=target):
                self.refuse(target=missing) if target else self.refuse(source=missing)
        self.refuse(source=map_bytes(layers(profiled=True), version=201))
        self.refuse(source=map_bytes(layers(profiled=True), active=399))
        self.refuse(target=map_bytes(layers(target=True), target=True, version=235))
        self.refuse(target=map_bytes(layers(target=True), target=True, active=399))
        self.refuse(target=map_bytes(layers(target=True), target=True, header_active=399))

    def test_saved_and_reopened_checker_requires_exact_fields_and_occupancy(self):
        plan = sea.prepare_sea(self.source, self.template)
        saved, reopened = self.root / "saved.map", self.root / "reopened.map"
        saved.write_bytes(self.saved_bytes)
        reopened.write_bytes(self.saved_bytes)
        self.assertIsNone(sea.check_sea_profile(saved, plan))
        self.assertIsNone(sea.check_sea_profile(reopened, plan))
        self.assertEqual(saved.read_bytes(), self.saved_bytes)
        self.assertEqual(reopened.read_bytes(), self.saved_bytes)
        outer = layers(target=True, profiled=True)
        for dx, dy in ((4, -8), (4, 5)):
            for identity, value in ((1003, 0), (1005, 9), (1045, 9), (1006, 1)):
                put(outer, identity, (418 + dx, 379 + dy), value, target=True)
        outer_bytes = map_bytes(outer, target=True)
        reopened.write_bytes(outer_bytes)
        self.assertIsNone(sea.check_sea_profile(reopened, plan))
        self.assertEqual(reopened.read_bytes(), outer_bytes)
        for identity, point, value in ((1007, TARGET_POINT, 257),
                                       (1004, (426, 387), 1),
                                       (1012, (426, 387), 1),
                                       (1006, TARGET_POINT, 8)):
            target = layers(target=True, profiled=True)
            put(target, identity, point, value, target=True)
            invalid = map_bytes(target, target=True)
            reopened.write_bytes(invalid)
            with self.subTest(field=identity), self.assertRaises(ValueError):
                sea.check_sea_profile(reopened, plan)
            self.assertEqual(reopened.read_bytes(), invalid)
        with self.assertRaises(ValueError):
            sea.check_sea_profile(self.template, plan)
        self.assertEqual(self.source.read_bytes(), self.source_bytes)
        self.assertEqual(self.template.read_bytes(), self.template_bytes)
        self.assertEqual(set(self.root.iterdir()), {self.source, self.template, saved, reopened})

    def test_source_drift_during_target_read_refuses_without_publishing(self):
        original = sea.crusader.read_section
        mutations = []

        def mutate(path, *args, **options):
            if not mutations:
                mutations.append(True)
                self.source.write_bytes(self.source_bytes + b"concurrent source change")
            return original(path, *args, **options)

        with patch.object(sea.crusader, "read_section", side_effect=mutate):
            with self.assertRaises(ValueError):
                sea.prepare_sea(self.source, self.template)
        self.assertEqual(mutations, [True])
        self.assertEqual(self.source.read_bytes(), self.source_bytes + b"concurrent source change")
        self.assertEqual(self.template.read_bytes(), self.template_bytes)
        self.assertEqual(set(self.root.iterdir()), {self.source, self.template})

    def test_public_plan_rejects_mutable_types_and_inconsistent_geometry(self):
        plan = sea.prepare_sea(self.source, self.template)
        for fields in ({"source_signature": list(plan.source_signature)},
                       {"target_signature": list(plan.target_signature)},
                       {"source_signature": (1, 2, 3, [])},
                       {"source_x": True}, {"source_y": 179.0},
                       {"source_ordinal": plan.source_ordinal + 1},
                       {"target_x": plan.target_x + 1},
                       {"target_ordinal": plan.target_ordinal + 1}):
            with self.subTest(fields=tuple(fields)), self.assertRaises((ValueError, TypeError)):
                replace(plan, **fields)
        with self.assertRaises(ValueError):
            sea.check_sea_profile(self.template, plan.as_dict())
        self.assert_unchanged()


if __name__ == "__main__":
    unittest.main()



def connected_layers(points, *, target=False):
    """Original synthetic observations, not a claimed native postprofile."""
    value=layers(target=target)
    shift=200 if target else 0
    for x,y in points:
        for identity,word in ((1003,1),(1005,0),(1045,0)):
            put(value,identity,(x+shift,y+shift),word,target=target)
    x,y=points[0][0]-1,points[0][1]-1
    for identity,word in ((1003,0),(1006,8),(1007,0x123),(1030,247)):
        put(value,identity,(x+shift,y+shift),word,target=target)
    return value


def connected_test_plan(shape="straight3", *, source_signature=(1,2,3,4),target_signature=(5,6,7,8)):
    points=((173,233),(174,233),(175,233))
    if shape=="L5":
        points+=((175,234),(175,235))
    value=connected_layers(points)
    cells=tuple(sorted({(x+dx,y+dy) for x,y in points for dx in range(-2,3) for dy in range(-2,3)},key=lambda p:(p[1],p[0])))
    observed=tuple((identity,WIDTHS[identity],tuple(struct.unpack_from(FORMATS[WIDTHS[identity]],value[identity],ordinal(x,y,400)*WIDTHS[identity])[0] for x,y in cells)) for identity in PROFILE)
    effects=tuple((identity,tuple(xy for xy,word in zip(cells,words) if word!=BASELINE[identity])) for identity,width,words in observed)
    return sea.ConnectedSeaPlan(source_signature,target_signature,shape,
        tuple((x,y,ordinal(x,y,400)) for x,y in points),tuple((x+200,y+200,ordinal(x+200,y+200,800)) for x,y in points),cells,observed,effects)


class ConnectedSeaPlanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dry_target=map_bytes(layers(target=True),target=True)

    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name).resolve()
        self.source=self.root/"source.map";self.target=self.root/"template.map";self.saved=self.root/"saved.map"
        self.target.write_bytes(self.dry_target)

    def test_dynamic_observations_translate_and_original_singleton_callable_stays_strict(self):
        for anchor,shape in (((173,233),"straight3"),((219,179),"L5")):
            points=tuple((anchor[0]+dx,anchor[1]+dy) for dx,dy in (((0,0),(1,0),(2,0)) if shape=="straight3" else ((0,0),(1,0),(2,0),(2,1),(2,2))))
            self.source.write_bytes(map_bytes(connected_layers(points)))
            self.saved.write_bytes(map_bytes(connected_layers(points,target=True),target=True))
            plan=sea.prepare_sea_replay(self.source,self.target)
            self.assertIsInstance(plan,sea.ConnectedSeaPlan)
            self.assertEqual(plan.shape,shape)
            self.assertEqual(len(plan.comparison_cells),35 if shape=="straight3" else 45)
            self.assertEqual([(x,y) for x,y,o in plan.source_cells],list(points))
            self.assertEqual([(x,y) for x,y,o in plan.target_cells],[(x+200,y+200) for x,y in points])
            self.assertIsNone(sea.check_sea_replay(self.saved,plan))
            with self.assertRaisesRegex(ValueError,"exactly one"):sea.prepare_sea(self.source,self.target)
            receipt=plan.as_dict();self.assertEqual(receipt["kind"],"connected_sea4")
            self.assertEqual(set(receipt["comparison"]["source_fields_sha256"]),set(str(k) for k in PROFILE))
            self.assertNotIn("signature",str(receipt));self.assertNotIn(str(self.root),str(receipt))
            receipt["source"][0]["x"]=-1;self.assertEqual(plan.source_cells[0][0],anchor[0])
            with self.assertRaises(FrozenInstanceError):plan.shape="square9"

    def test_each_observed_field_is_exact_and_display_plus16_is_not_normalized(self):
        points=((173,233),(174,233),(175,233),(175,234),(175,235))
        self.source.write_bytes(map_bytes(connected_layers(points)))
        plan=sea.prepare_sea_replay(self.source,self.target)
        self.saved.write_bytes(map_bytes(connected_layers(points,target=True),target=True))
        valid=connected_layers(points,target=True)
        for identity in PROFILE:
            altered={k:bytes(v) for k,v in valid.items()}
            data=bytearray(altered[identity]);index=ordinal(372,432,800)*WIDTHS[identity]
            old=struct.unpack_from(FORMATS[WIDTHS[identity]],data,index)[0]
            struct.pack_into(FORMATS[WIDTHS[identity]],data,index,old+(16 if identity==1007 else 1))
            altered[identity]=bytes(data)
            with self.subTest(section=identity),patch.object(sea,"_read_target",return_value=altered):
                with self.assertRaisesRegex(ValueError,"field mismatch"):sea.check_sea_replay(self.saved,plan)
        altered=connected_layers(points,target=True);put(altered,1012,(381,441),1,target=True)
        with patch.object(sea,"_read_target",return_value={k:bytes(v) for k,v in altered.items()}):
            with self.assertRaisesRegex(ValueError,"occupied"):sea.check_sea_replay(self.saved,plan)

    def test_other_components_or_orientations_and_square9_refuse_without_writes(self):
        shapes=(((173,233),(173,234),(173,235)),
                ((173,233),(174,233),(176,233)),
                ((173,233),(174,233),(175,233),(173,234),(173,235)),
                tuple((x,y) for y in range(233,236) for x in range(173,176)))
        for points in shapes:
            data=map_bytes(connected_layers(points));self.source.write_bytes(data)
            with self.subTest(points=points),self.assertRaises(ValueError):sea.prepare_sea_replay(self.source,self.target)
            self.assertEqual(self.source.read_bytes(),data)
            self.assertEqual(self.target.read_bytes(),self.dry_target)

    def test_connected_source_and_target_still_require_full_crc_extent_and_dry_reset(self):
        points=((173,233),(174,233),(175,233))
        original=map_bytes(connected_layers(points));self.source.write_bytes(original)
        row=section(original,1007,False)
        corrupt=changed(original,row["absolute_offset"]+8,struct.unpack_from("<I",original,row["absolute_offset"]+8)[0]^1)
        self.source.write_bytes(corrupt)
        with self.assertRaises(ValueError):sea.prepare_sea_replay(self.source,self.target)
        short=connected_layers(points);short[1030]=short[1030][:-1]
        self.source.write_bytes(map_bytes(short))
        with self.assertRaises(ValueError):sea.prepare_sea_replay(self.source,self.target)
        self.source.write_bytes(original)
        for identity in PROFILE:
            target=layers(target=True)
            put(target,identity,(373,433),BASELINE[identity]^1,target=True)
            with self.subTest(dry_field=identity),patch.object(sea,"_read_target",return_value={k:bytes(v) for k,v in target.items()}):
                with self.assertRaisesRegex(ValueError,"dry staged reset"):sea.prepare_sea_replay(self.source,self.target)
        plan=sea.prepare_sea_replay(self.source,self.target)
        with self.assertRaises(ValueError):replace(plan,comparison_cells=plan.comparison_cells[:-1])
        with self.assertRaises(ValueError):replace(plan,effect_cells=())
        with self.assertRaises(ValueError):replace(plan,shape="square9")


    def test_stage_resets_only_connected_water_centers_and_retains_the_observed_witness(self):
        import sh1de_stage_invasion as stage
        points=((173,233),(174,233),(175,233))
        source_values=connected_layers(points)
        self.source.write_bytes(map_bytes(source_values))
        source_signature=inventory.signature(self.source.lstat());target_signature=inventory.signature(self.target.lstat())
        prepared={3005:sea.geometry.embed_height_layer(bytes(source_values[1005]),bytes([8])*320800),
                  3045:sea.geometry.embed_height_layer(bytes(source_values[1045]),bytes([8])*320800)}
        original=prepared.copy()
        entities={"plan_available":True,"recognized_woodcutters":[],"recognized_stonewalls":[],"source_signature":source_signature}
        metadata={"source_signature":source_signature,"target_signature":target_signature}
        with patch.object(stage,"plan_placements",return_value=entities), \
             patch.object(stage,"_require_empty_source_unit_tables"), \
             patch.object(stage.height,"prepare_heights",return_value=(prepared,{},source_signature,target_signature)), \
             patch.object(stage.terrain,"prepare_terrain",return_value=({3037:bytes(320800)},metadata)), \
             patch.object(stage.objectives,"prepare_objectives",return_value=({}, {}, source_signature,target_signature)), \
             patch.object(stage.crusader,"rewrite_map",return_value={}) as writer:
            result=stage.stage_invasion(self.source,self.target,self.root/"out.map")
        replacements=writer.call_args.args[2]
        centers={ordinal(x+200,y+200,800) for x,y in points}
        for identity in (3005,3045):
            expected=bytearray(original[identity])
            for index in centers:expected[index]=8
            self.assertEqual(replacements[identity],bytes(expected))
        self.assertEqual(result["sea_replay"]["shape"],"straight3")
        self.assertEqual(len(result["sea_replay"]["source"]),3)
        self.assertFalse((self.root/"out.map").exists())
        square=tuple((x,y) for y in range(233,236) for x in range(173,176))
        self.source.write_bytes(map_bytes(connected_layers(square)))
        with patch.object(stage.crusader,"rewrite_map") as writer:
            with self.assertRaises(stage.terrain.PhysicalTerrainAdmissionError):
                stage.stage_invasion(self.source,self.target,self.root/"square.map")
            writer.assert_not_called()
        self.assertFalse((self.root/"square.map").exists())
