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
from test_sh1de_river_plan import wrapped_words
from test_shcde_map_rewrite import fixture as target_fixture, changed
from test_sh1de_height_transfer import section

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


class Keep300Tests(unittest.TestCase):
    """Original keep-only300 fixtures, retaining the observed channel8 edge."""
    PROFILE = (
        (7,2,1282,18,0,6,2,0),(8,2,1282,18,0,6,2,0),(9,2,258,18,0,0,2,0),
        (10,2,1282,18,0,7,2,0),(11,2,1282,18,8,7,2,0),
        (7,3,1282,18,0,6,2,0),(8,3,34050,18,0,6,2,0),(9,3,33026,18,0,0,2,0),
        (10,3,34050,18,0,7,2,0),(11,3,1282,18,10,7,2,0),
        (7,4,258,18,0,0,2,0),(8,4,33026,18,0,0,2,0),(9,4,33026,18,0,0,2,0),
        (10,4,33026,18,0,0,2,0),(11,4,258,18,10,0,2,0),
        (7,5,1282,18,0,8,2,0),(8,5,34050,18,0,8,2,0),(9,5,33026,18,0,0,2,0),
        (10,5,34050,18,0,9,2,0),(11,5,1282,18,10,9,2,0),
        (7,6,1282,18,10,8,2,0),(8,6,1282,18,10,8,2,0),(9,6,258,18,10,0,2,0),
        (10,6,1282,18,10,9,2,0),(11,6,1282,18,10,9,2,0))
    WIDTHS = {1003:4,1005:1,1006:1,1012:2,1037:1,1043:1}

    @staticmethod
    def bundle(x=215,y=176):
        return [(kind,1,x+dx,y+dy) for kind,dx,dy in BUNDLE]

    @staticmethod
    def ordinal(x,y,size=400):
        width=2*min(y+1,size-y)
        first=(size-width)//2
        if not 0<=y<size or not first<=x<first+width:
            raise ValueError("Synthetic coordinate outside storage diamond")
        start=sum(2*min(row+1,size-row) for row in range(y))
        return start+x-first

    @classmethod
    def set_word(cls,layers,identity,x,y,value,*,target=False):
        logical=identity-2000 if target else identity
        width=cls.WIDTHS[logical]
        at=cls.ordinal(x,y,800 if target else 400)*width
        layers[identity][at:at+width]=value.to_bytes(width,"little")

    @classmethod
    def source_layers(cls,x=215,y=176):
        values={1003:bytearray(struct.pack("<I",0x8000)*80400),1005:bytearray(b"\x08"*80400),
                1006:bytearray(80400),1012:bytearray(80400*2),1037:bytearray(80400),1043:bytearray(80400)}
        for dx,dy,logic,height,channel,reference,visual,owner in cls.PROFILE:
            for identity,value in zip(cls.WIDTHS,(logic,height,channel,reference,visual,owner)):
                cls.set_word(values,identity,x+dx,y+dy,value)
        return values

    @classmethod
    def make_source(cls,records=None,layers=None,*,size=300,mismatch=False):
        records=cls.bundle() if records is None else records
        layers=cls.source_layers() if layers is None else layers
        raw=bytearray(712*2000)
        for index,(kind,owner,x,y) in enumerate(records,1):
            at=index*712
            struct.pack_into("<HH",raw,at+0xD0,2,kind)
            struct.pack_into("<H",raw,at+0xD6,owner)
            struct.pack_into("<HH",raw,at+0xEE,x,y)
        legacy=bytes(raw[:712000])
        if mismatch:
            legacy=legacy[:-1]+bytes((legacy[-1]^1,))
        payloads=[(1013,legacy,1),(2013,bytes(raw),1)]
        payloads.extend((identity,bytes(data),cls.WIDTHS[identity]) for identity,data in layers.items())
        entries=[(1050,0,4,struct.pack("<I",size))]
        entries.extend((identity,1,len(data),wrapped_words(data,width)) for identity,data,width in payloads)
        return fixture(version=202,entries=entries)[0]

    @classmethod
    def target_fixture(cls,plan):
        slots=(105,11,90,32,77,54,14,88,6)
        records=bytearray(812*4000)
        identities={}
        for slot,row in zip(slots,plan["expected_target_buildings"]):
            at=slot*812
            struct.pack_into("<HH",records,at+0xD0,2,row["type"])
            struct.pack_into("<H",records,at+0xD6,row["owner"])
            struct.pack_into("<HH",records,at+0xEE,row["x"],row["y"])
            identities[(row["type"],row["owner"],row["x"],row["y"])]=slot
        values={3003:bytearray(struct.pack("<I",0x8000)*320800),3005:bytearray(b"\x08"*320800),
                3006:bytearray(320800),3012:bytearray(320800*2),3037:bytearray(320800),3043:bytearray(320800)}
        for row in plan["keep_platform_observations"]:
            ref=row["reference"]
            reference=0 if ref is None else identities[(ref["type"],ref["owner"],ref["x"]+200,ref["y"]+200)]
            for identity,value in zip(values,(row["logic"],row["height"],row["channel1006"],reference,row["visual_type"],row["stored_owner"])):
                cls.set_word(values,identity,row["source_x"]+200,row["source_y"]+200,value,target=True)
        return {identity:bytes(data) for identity,data in values.items()},bytes(records)

    @classmethod
    def make_target(cls,values,records,*,size=300):
        payloads=[(identity,data,cls.WIDTHS[identity-2000]) for identity,data in values.items()]+[(4013,records,1)]
        entries=[(1050,0,struct.pack("<I",size))]+[(identity,0,wrapped_words(data,width)) for identity,data,width in payloads]
        data,directory=target_fixture(entries=entries,sixth=bytes(80)+struct.pack("<I",size))
        data=bytearray(data)
        for index,(_,raw,_) in enumerate(payloads,1):
            struct.pack_into("<I",data,directory+32+index*4,len(raw))
            struct.pack_into("<I",data,directory+32+(3*200+index)*4,1)
        return bytes(data)

    @classmethod
    def setUpClass(cls):
        cls.source_bytes=cls.make_source()

    def setUp(self):
        temporary=tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name).resolve()
        self.source=self.root/"source.map"
        self.source.write_bytes(self.source_bytes)

    def plan300(self):
        before=self.source.read_bytes()
        plan=keep.plan_placements(self.source,active_size=300)
        self.assertEqual(self.source.read_bytes(),before)
        self.assertTrue(plan["plan_available"])
        return plan

    def test_public300_keep_captures25_semantic_observations_and_preserves400_default(self):
        plan=self.plan300()
        self.assertEqual(keep.plan_keep(self.source,active_size=300),plan)
        self.assertEqual(plan["active_size"],300)
        self.assertEqual(plan["accounted_keep_platform_cells"],25)
        self.assertEqual(plan["wall_candidate_count"],0)
        self.assertEqual(plan["recognized_stonewalls"],[])
        self.assertEqual([op["mapper"] for op in plan["native_operations"]],[60])
        self.assertEqual((plan["native_operations"][0]["native_x"],plan["native_operations"][0]["native_y"]),(418,379))
        self.assertEqual({tuple(row[key] for key in ("type","owner","x","y")) for row in plan["expected_target_buildings"]},
                         {(kind,owner,x+200,y+200) for kind,owner,x,y in self.bundle()})
        observed={(row["source_x"],row["source_y"]):row for row in plan["keep_platform_observations"]}
        self.assertEqual(len(observed),25)
        for dx,dy,logic,height,channel,reference,visual,owner in self.PROFILE:
            row=observed[215+dx,176+dy]
            self.assertEqual((row["logic"],row["height"],row["channel1006"],row["visual_type"],row["stored_owner"]),
                             (logic,height,channel,visual,owner))
            expected=None
            if reference:
                kind,player,x,y=self.bundle()[reference-1]
                expected=dict(type=kind,owner=player,x=x,y=y)
            self.assertEqual(row["reference"],expected)
        self.assertEqual(observed[226,178]["channel1006"],8)
        default=self.root/"default400.map"
        default.write_bytes(source_map(self.bundle()))
        old=keep.plan_keep(default)
        self.assertEqual(keep.plan_keep(default,active_size=400),old)
        self.assertTrue(old["plan_available"])
        self.assertNotIn("active_size",old)
        self.assertNotIn("keep_platform_observations",old)
        self.assertEqual(self.source.read_bytes(),self.source_bytes)

    def test_actual_platform_validator_captures_channels_and_rejects_other_field_drift(self):
        plan=self.plan300()
        values=self.source_layers()
        self.set_word(values,1006,226,178,10)
        cells,observations=keep._keep_platform300({key:bytes(data) for key,data in values.items()},plan)
        self.assertEqual(len(cells),25)
        self.assertEqual(next(row for row in observations if (row["source_x"],row["source_y"])==(226,178))["channel1006"],10)
        for identity,value in ((1003,1283),(1005,19),(1012,7),(1037,0),(1043,1)):
            values=self.source_layers()
            self.set_word(values,identity,222,178,value)
            with self.subTest(field=identity):
                self.assertEqual(keep._keep_platform300({key:bytes(data) for key,data in values.items()},plan),(set(),[]))
        self.assertEqual(self.source.read_bytes(),self.source_bytes)

    def test_300_refuses_extra_placements_outside_active_footprints_and_bad_sizes(self):
        for active in (True,300.0,160,200):
            for operation in (keep.plan_keep,keep.plan_placements):
                with self.subTest(active=active,operation=operation.__name__),self.assertRaises(ValueError):
                    operation(self.source,active_size=active)
        cases=[("outside300",self.bundle(70,150),self.source_layers(70,150)),
               ("wood",self.bundle()+[(3,1,191,211)],self.source_layers())]
        for name,identity,point,value in (("sea",1003,(199,0),1),("river",1003,(199,0),0x100000),
                                          ("impassable",1003,(199,0),128),("footprint",1012,(199,0),6)):
            values=self.source_layers()
            self.set_word(values,identity,*point,value)
            cases.append((name,self.bundle(),values))
        values=self.source_layers()
        for identity,value in zip(self.WIDTHS,(0x100,98,90,0,0,0)):
            self.set_word(values,identity,202,206,value)
        cases.append(("wall",self.bundle(),values))
        for name,records,values in cases:
            before=self.make_source(records,values)
            self.source.write_bytes(before)
            with self.subTest(name=name):
                result=keep.plan_placements(self.source,active_size=300)
                self.assertFalse(result["plan_available"])
                self.assertEqual(result["native_operations"],[])
                self.assertEqual(self.source.read_bytes(),before)
        self.source.write_bytes(self.make_source(mismatch=True))
        with self.assertRaises(ValueError):
            keep.plan_keep(self.source,active_size=300)

    def test_target_checker_resolves_relocated_slots_and_exact_channels_references_identity(self):
        plan=self.plan300()
        values,records=self.target_fixture(plan)
        self.assertIsNone(keep._check_keep_platform300_layers(values,records,plan))
        at=self.ordinal(422,378,800)
        self.assertNotEqual(struct.unpack_from("<H",values[3012],at*2)[0],6)
        target=self.root/"target.map"
        before=self.make_target(values,records)
        target.write_bytes(before)
        self.assertIsNone(keep.check_keep_platform300(target,plan))
        self.assertEqual(target.read_bytes(),before)
        for identity,point,value in ((3003,(426,378),1283),(3005,(426,378),19),(3006,(426,378),10),
                                     (3037,(426,378),0),(3043,(426,378),1),(3012,(422,378),14),(3012,(424,378),54)):
            changed_values=dict(values)
            changed_values[identity]=bytearray(values[identity])
            self.set_word(changed_values,identity,*point,value,target=True)
            changed_values[identity]=bytes(changed_values[identity])
            with self.subTest(field=identity,point=point),self.assertRaises(ValueError):
                keep._check_keep_platform300_layers(changed_values,records,plan)
        changed_records=bytearray(records)
        struct.pack_into("<H",changed_records,54*812+0xD6,2)
        with self.assertRaises(ValueError):
            keep._check_keep_platform300_layers(values,bytes(changed_records),plan)
        info=section(before,4013,True)
        at=info["absolute_offset"]+8
        invalid=changed(before,at,struct.unpack_from("<I",before,at)[0]^1)
        target.write_bytes(invalid)
        with self.assertRaises(ValueError):
            keep.check_keep_platform300(target,plan)
        target.write_bytes(self.make_target(values,records,size=400))
        with self.assertRaises(ValueError):
            keep.check_keep_platform300(target,plan)
        self.assertEqual(self.source.read_bytes(),self.source_bytes)
