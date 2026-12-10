"""Synthetic building subsets only; no native process or proprietary map fixtures."""
import binascii
from pathlib import Path
import struct
import sys
import tempfile
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import sh1de_keep_plan as keep
from sh1de_map_payload import encode_dcl_runs
from test_sh1de_map_inventory import fixture

BUNDLE = ((40,0,0),(71,2,7),(73,3,7),(72,4,7),(55,0,8),(10,7,2),(10,10,2),(10,7,5),(10,10,5))


def source_map(records, *, version=202, size=400, mismatch=False, extra_state=None, layers=None):
    raw=bytearray(712*2000)
    for i,(kind,owner,x,y) in enumerate(records,1):
        off=i*712
        struct.pack_into("<HH",raw,off+0xD0,2,kind)
        struct.pack_into("<H",raw,off+0xD6,owner)
        struct.pack_into("<HH",raw,off+0xEE,x,y)
    if extra_state is not None:
        struct.pack_into("<H",raw,100*712+0xD0,extra_state)
    legacy=bytes(raw[:712000])
    if mismatch:legacy=legacy[:-1]+bytes([legacy[-1]^1])
    def compressed(identity, data):
        encoded=encode_dcl_runs(data)
        return identity,1,len(data),struct.pack("<III",len(data),len(encoded),binascii.crc32(data)&0xFFFFFFFF)+encoded
    entries=[(1050,0,4,struct.pack("<I",size)),compressed(1013,legacy),compressed(2013,bytes(raw))]
    entries.extend(compressed(identity,bytes(data)) for identity,data in (layers or {}).items())
    result,_=fixture(version=version,entries=entries)
    return result


class KeepPlanTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.source=self.root/"source.map"

    def plan(self, records, **kwargs):
        data=source_map(records,**kwargs)
        self.source.write_bytes(data)
        result=keep.plan_keep(self.source)
        self.assertEqual(self.source.read_bytes(),data)
        self.assertEqual(list(self.root.iterdir()),[self.source])
        return result

    def bundle(self,x=215,y=176):
        return [(k,1,x+dx,y+dy) for k,dx,dy in BUNDLE]

    def test_two_asymmetric_keep_controls_produce_exact_native_replay_points(self):
        for x,y,point in ((215,176,(418,379)),(170,230,(373,433))):
            with self.subTest(anchor=(x,y)):
                result=self.plan(self.bundle(x,y))
                self.assertTrue(result["plan_available"])
                self.assertTrue(result["all_active_buildings_accounted"])
                operation=result["native_operations"][0]
                self.assertEqual((operation["mapper"],operation["player"],operation["native_x"],operation["native_y"]),(60,1,*point))
                self.assertEqual(len(result["expected_target_buildings"]),9)
                self.assertEqual(result["target_keep_anchor"],[x+200,y+200])
                self.assertFalse(result["all_placements_accounted"])
                self.assertIn("walls",result["unchecked_placement_categories"])
                self.assertFalse(result["full_conversion_verified"])
                self.assertFalse(result["gameplay_verified"])
                self.assertFalse(result["output_written"])

    def test_additional_woodcutter_is_explicitly_unsupported_without_operations(self):
        result=self.plan(self.bundle()+[(3,1,191,211)])
        self.assertFalse(result["plan_available"])
        self.assertEqual(result["native_operations"],[])
        self.assertEqual(result["unsupported_building_records"],[{"type":3,"owner":1,"x":191,"y":211}])
        self.assertFalse(result["all_active_buildings_accounted"])

    def test_missing_duplicate_wrong_owner_or_keep_variant_refuses(self):
        records=self.bundle()
        cases=(records[:-1],records+[records[1]],[(k,2,x,y) for k,_,x,y in records],
               [(41 if k==40 else k,o,x,y) for k,o,x,y in records],[],self.bundle(0,0))
        for rows in cases:
            with self.subTest(rows=rows):
                result=self.plan(rows)
                self.assertFalse(result["plan_available"])
                self.assertEqual(result["native_operations"],[])

    def test_unaudited_lifecycle_and_legacy_disagreement_refuse(self):
        result=self.plan(self.bundle(),extra_state=1)
        self.assertFalse(result["plan_available"])
        self.assertEqual(result["unsupported_lifecycle_states"],[{"record_index":100,"lifecycle_state":1}])
        with self.assertRaisesRegex(ValueError,"arrays disagree"):
            self.plan(self.bundle(),mismatch=True)

    def test_wrong_source_version_or_size_refuses(self):
        for options in ({"version":201},{"size":200}):
            with self.subTest(options=options),self.assertRaises(ValueError):
                self.plan(self.bundle(),**options)

    def test_selected_crc_drift_is_not_a_plan(self):
        self.source.write_bytes(source_map(self.bundle()))
        from sh1de_map_payload import SectionReader
        with SectionReader(self.source) as reader:
            offset=next(r.absolute_offset for r in reader.sections if r.section_id==2013)
        raw=bytearray(self.source.read_bytes())
        raw[offset+8]^=1
        self.source.write_bytes(raw)
        with self.assertRaisesRegex(ValueError,"CRC"):
            keep.plan_keep(self.source)


    def layers(self):
        return {1003:bytearray(struct.pack("<I",0x8000)*80400),1005:bytearray(b"\x08"*80400),
                1006:bytearray(80400),1012:bytearray(80400*2),1037:bytearray(80400),1043:bytearray(80400)}

    def set_cell(self,layers,x,y,values):
        # Independent ordinal formula for the exact fixed diamond contract.
        width=2*(y+1) if y<200 else 2*(400-y)
        start=y*(y+1) if y<200 else 80400-(400-y)*(401-y)
        i=start+x-(200-width//2)
        for section,width,value in zip((1003,1005,1006,1012,1037,1043),(4,1,1,2,1,1),values):
            layers[section][i*width:(i+1)*width]=value.to_bytes(width,"little")

    def placement_plan(self,records,layers):
        self.source.write_bytes(source_map(records,layers=layers))
        before=self.source.read_bytes()
        result=keep.plan_placements(self.source)
        self.assertEqual(self.source.read_bytes(),before)
        self.assertFalse(result["all_placements_accounted"])
        self.assertFalse(result["full_conversion_verified"])
        return result

    def test_woodcutter_needs_exact_record_reference_footprint(self):
        layers=self.layers()
        rows=self.bundle()+[(3,1,191,211)]
        for y in range(211,214):
            for x in range(191,194):
                self.set_cell(layers,x,y,(0x8400,8,0,10,0,0))
        result=self.placement_plan(rows,layers)
        self.assertTrue(result["plan_available"])
        self.assertEqual([x["mapper"] for x in result["native_operations"]],[60,51])
        self.assertEqual((result["native_operations"][1]["native_x"],result["native_operations"][1]["native_y"]),(392,412))
        self.assertFalse(keep.plan_keep(self.source)["plan_available"])
        self.set_cell(layers,190,211,(0x8400,8,0,10,0,0))
        bad=self.placement_plan(rows,layers)
        self.assertFalse(bad["plan_available"])
        self.assertEqual(bad["native_operations"],[])

    def test_native_keep_stockpile_platform_is_not_an_independent_wall(self):
        layers=self.layers()
        # Exact normalized values witnessed at BOTH asymmetric keep positions.
        profile=((7,2,1282,0,6),(8,2,1282,0,6),(9,2,258,0,0),(10,2,1282,0,7),(11,2,1282,10,7),
                 (7,3,1282,0,6),(8,3,34050,0,6),(9,3,33026,0,0),(10,3,34050,0,7),(11,3,1282,10,7),
                 (7,4,258,0,0),(8,4,33026,0,0),(9,4,33026,0,0),(10,4,33026,0,0),(11,4,258,10,0),
                 (7,5,1282,0,8),(8,5,34050,0,8),(9,5,33026,0,0),(10,5,34050,0,9),(11,5,1282,10,9),
                 (7,6,1282,10,8),(8,6,1282,10,8),(9,6,258,10,0),(10,6,1282,10,9),(11,6,1282,10,9))
        for dx,dy,logic,channel,reference in profile:
            self.set_cell(layers,215+dx,176+dy,(logic,18,channel,reference,2,0))
        result=self.placement_plan(self.bundle(),layers)
        self.assertTrue(result["plan_available"])
        self.assertEqual(result["accounted_keep_platform_cells"],25)
        self.assertEqual(result["recognized_stonewalls"],[])
        self.assertEqual(result["wall_candidate_count"],0)
        # A new style/extra flag cannot be hidden just because it occupies this area.
        self.set_cell(layers,222,178,(0x100,98,90,6,2,0))
        self.assertFalse(self.placement_plan(self.bundle(),layers)["plan_available"])

    def test_isolated_wall_requires_full_flat_base_tuple(self):
        layers=self.layers()
        self.set_cell(layers,202,206,(0x100,98,90,0,0,0))
        result=self.placement_plan(self.bundle(),layers)
        self.assertTrue(result["plan_available"])
        self.assertEqual([x["mapper"] for x in result["native_operations"]],[60,25])
        self.assertEqual((result["native_operations"][1]["native_x"],result["native_operations"][1]["native_y"]),(402,406))
        for values in ((0x101,98,90,0,0,0),(0x100,98,89,0,0,0),(0x100,98,90,0,16,0),(0x8000,98,90,0,0,0)):
            with self.subTest(values=values):
                self.set_cell(layers,202,206,values)
                bad=self.placement_plan(self.bundle(),layers)
                self.assertFalse(bad["plan_available"])
                self.assertEqual(bad["native_operations"],[])
        self.set_cell(layers,202,206,(0x100,98,90,0,0,0))
        self.set_cell(layers,201,206,(0x8000,9,0,0,0,0))
        self.assertFalse(self.placement_plan(self.bundle(),layers)["plan_available"])

    def test_ordinary_nonzero_channel_is_not_a_wall_and_multiple_walls_refuse(self):
        layers=self.layers()
        self.set_cell(layers,202,206,(0,18,10,0,0,0))
        result=self.placement_plan(self.bundle(),layers)
        self.assertTrue(result["plan_available"])
        self.assertEqual(result["wall_candidate_count"],0)
        self.set_cell(layers,202,206,(0x100,98,90,0,0,0))
        self.set_cell(layers,210,210,(0x100,98,90,0,0,0))
        result=self.placement_plan(self.bundle(),layers)
        self.assertFalse(result["plan_available"])
        self.assertEqual(len(result["unsupported_wall_candidates"]),2)
