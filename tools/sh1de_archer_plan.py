"""Fail-closed plan for one native-authored initial standing owner-one Archer.

This is not a general unit record codec. The v202 witness window, initial-owner
consensus and six coordinate words were independently observed in editor saves.
Every other body byte is authenticated by a native-positive fingerprint; no
unknown order, state, animation, ownership or inactive-record field is ignored.
Only a dry active400 standalone invasion and its sole player-one keep qualify.
"""
from dataclasses import dataclass, replace
import hashlib
from pathlib import Path
import struct

import sh1de_map_inventory as maps
from sh1de_map_payload import SectionReader
import sh1de_height_transfer as geometry
import sh1de_gold_objectives as objectives
import sh1de_terrain_transfer as terrain
import shcde_map_rewrite as crusader


# Only validated tile/world coordinates and the independently indexed ordinal
# are zeroed. Separate native author/fresh-process controls at270/243 and160/230
# agree on world centers8*x+4/8*y+4 and the packed1010 ordinal. Other bytes,
# including opaque1066, remain exact. Native-positive body states
# are hashes, not redistributed game records. Ref2/multiple-unit saves remain
# inadmissible even where their first body's fingerprint is known.
KNOWN_NORMALIZED_BODY_HASHES = frozenset((
    "547358a27a5db2506ff641dc394c20b1039e70072797a7be1ac23d3e0528c7cc",
    "ecf506e150881b840eb514647609826d5d4729348b0f9e342266c7818f49d184",
    "7cbd27289c046c6f55b0373b391cea93592771a0698f122112bd23f05007750e",
))
_START, _BYTES = 1048, 1044
_POSITIONS = ((1240,1242),(1268,1270),(1280,1282))


@dataclass(frozen=True, slots=True)
class StandingArcherPlan:
    source_x: int
    source_y: int
    normalized_body_sha256: str
    source_signature: tuple = ()
    source_sha256: str = ""
    target_signature: tuple = ()

    @property
    def target_x(self):
        return self.source_x + 200

    @property
    def target_y(self):
        return self.source_y + 200

    def native_operation(self):
        return dict(mapper=270, player=1, native_x=self.target_x, native_y=self.target_y,
                    brush_size=0, in_game_not_editor=False, constructing_only=False,
                    mouse_states=[3], guarded_editor_tick_after_each=True)

    def as_dict(self):
        return {"kind":"initial_standing_archer", "source_reference":1, "unit_type":22,
                "initial_owner_consensus":[1,1,1], "unique_mutable_owner_proven":False,
                "source":{"x":self.source_x,"y":self.source_y},
                "target":{"x":self.target_x,"y":self.target_y},
                "normalized_body_sha256":self.normalized_body_sha256,
                "source_signature":list(self.source_signature),"source_sha256":self.source_sha256,
                "target_signature":list(self.target_signature),"native_operation":self.native_operation()}


def parse_sections(version, active_size, role, primary, legacy, tile_index):
    """Read one initial placement, refusing every unqualified byte or reference.

    Player-linked words are an initial native-editor consensus, not a claim
    about a uniquely mutable owner field. The whole untouched-body gate is what
    excludes unknown initial orders/state inside this bounded witness window.
    """
    maps.require(type(version) is int and version==202 and type(active_size) is int
                 and active_size==400 and role==(3,1), "Unsupported initial Archer source profile.")
    maps.require(all(type(v) is bytes for v in (primary,legacy,tile_index))
                 and (len(primary),len(legacy),len(tile_index))==(3132000,1566000,160800),
                 "Unsupported Archer primary/legacy/index table shape.")
    maps.require(legacy==primary[:len(legacy)], "Archer legacy and extended tables disagree.")
    found=[]
    ordinal=0
    for y in range(400):
        first=199-y if y<200 else y-200
        for x in range(first,first+2*min(y+1,400-y)):
            ref=struct.unpack_from("<H",tile_index,ordinal*2)[0]
            ordinal+=1
            if ref:
                maps.require(ref==1 and not found, "Only one unique source Archer reference1 is qualified.")
                found.append((x,y))
    maps.require(len(found)==1, "The explicit Archer role requires exactly one initial Archer.")
    maps.require(primary.count(b"\0",0,_START)==_START
                 and primary.count(b"\0",_START+_BYTES)==len(primary)-_START-_BYTES,
                 "Unknown inactive or unreferenced unit data.")
    word=lambda at:struct.unpack_from("<H",primary,at)[0]
    maps.require(word(1186)==22, "Only a stock Archer is qualified.")
    maps.require(tuple(word(at) for at in (1060,1172,1194))==(1,1,1),
                 "Initial Archer player-linked words do not unanimously name player one.")
    point=found[0]
    maps.require(all((word(x),word(y))==point for x,y in _POSITIONS),
                 "Initial standing coordinates and index disagree.")
    maps.require((word(1226),word(1228))==(8*point[0]+4,8*point[1]+4)
                 and struct.unpack_from("<I",primary,1256)[0]==_ordinal(*point,400),
                 "Archer world center or saved position ordinal disagrees with the index.")
    body=bytearray(primary[_START:_START+_BYTES])
    for x,y in _POSITIONS:
        struct.pack_into("<HH",body,x-_START,0,0)
    struct.pack_into("<HH",body,1226-_START,0,0)
    struct.pack_into("<I",body,1256-_START,0)
    digest=hashlib.sha256(body).hexdigest()
    maps.require(digest in KNOWN_NORMALIZED_BODY_HASHES,
                 "Unqualified Archer body/order/state; only untouched native-positive bodies qualify.")
    return StandingArcherPlan(*point,digest)


def read_source(source):
    source=maps.plain(Path(source)); before=maps.signature(source.lstat())
    maps.require(0<before[2]<=8*1024*1024,"Source map exceeds the Archer input bound.")
    objectives._require_invasion(source,before)
    with SectionReader(source,max_output_bytes=3132000) as reader:
        maps.require(reader.directory_version==202,"Unsupported source unit version.")
        declared={row.section_id:row.uncompressed_bytes for row in reader.sections}
        maps.require(all(declared.get(k)==v for k,v in ((1050,4),(1010,160800),(1015,1566000),(2015,3132000))),
                     "Unsupported declared Archer section shape.")
        rows={}
        for key in (1050,1010,1015,2015):
            row=reader.read(key)
            maps.require(row.crc_verified or (key==1050 and row.raw_size_validated),
                         "Archer table lacks verified compressed payload integrity.")
            rows[key]=row.data
        plan=parse_sections(reader.directory_version,struct.unpack("<I",rows[1050])[0],(3,1),
                            rows[2015],rows[1015],rows[1010])
    with source.open("rb") as stream:
        digest=hashlib.file_digest(stream,"sha256").hexdigest()
    maps.require(maps.signature(maps.plain(source).lstat())==before,"Source changed during Archer planning.")
    return replace(plan,source_signature=before,source_sha256=digest)


def source_has_units(source):
    """Classify complete CRC-verified tables, never guess from an empty index.

    The full converter uses this only to choose strict Archer planning instead
    of the no-unit path. True is not admission: every nonempty byte must then
    pass read_source/qualify_source_role or the whole conversion is refused.
    """
    source=maps.plain(Path(source));before=maps.signature(source.lstat())
    present=False
    with SectionReader(source,max_output_bytes=3132000) as reader:
        maps.require(reader.directory_version==202,"Source unit classification requires version202.")
        declared={row.section_id:row.uncompressed_bytes for row in reader.sections}
        for key,extent in ((1010,160800),(1015,1566000),(2015,3132000)):
            maps.require(declared.get(key)==extent,"Unsupported declared source unit table.")
            row=reader.read(key)
            maps.require(row.crc_verified and len(row.data)==extent,"Source unit table lacks verified CRC/extent.")
            present=present or row.data.count(b"\0")!=extent
    maps.require(maps.signature(maps.plain(source).lstat())==before,"Source changed while classifying units.")
    return present


def _ordinal(x,y,size):
    maps.require(type(x) is int and type(y) is int and 0<=y<size,"Archer site is outside the map.")
    first=size//2-1-y if y<size//2 else y-size//2
    width=2*min(y+1,size-y)
    maps.require(first<=x<first+width,"Archer site is outside the packed diamond.")
    row=y*(y+1) if y<size//2 else size*(size+2)//2-(size-y)*(size-y+1)
    return row+x-first


def check_surface(path,plan,*,source=False):
    """Require the exact flat, dry and statically unoccupied 17x17 control.

    This checks placement eligibility; unit-table absence is checked separately.
    It intentionally admits neither nearby keeps nor arbitrary terrain stencils.
    """
    maps.require(isinstance(plan,StandingArcherPlan),"A typed Archer plan is required.")
    shift,size=(0,400) if source else (2000,800)
    xy=(plan.source_x,plan.source_y) if source else (plan.target_x,plan.target_y)
    layers={}
    for key,width in ((1003,4),(1004,2),(1005,1),(1006,1),(1012,2),(1037,1),(1045,1)):
        expected=size*(size+2)//2*width
        if source:
            with SectionReader(Path(path),max_output_bytes=expected) as reader:
                row=reader.read(key)
                maps.require(row.crc_verified,"Source Archer surface lacks CRC.")
                data=row.data
        else:
            data,info=crusader.read_section(path,key+shift,max_section_bytes=expected,with_info=True)
            maps.require(info["crc_verified"],"Target Archer surface lacks CRC.")
        maps.require(len(data)==expected,"Archer surface has an unsupported extent.")
        layers[key]=data
    for y in range(xy[1]-8,xy[1]+9):
        for x in range(xy[0]-8,xy[0]+9):
            at=_ordinal(x,y,size)
            maps.require(struct.unpack_from("<I",layers[1003],at*4)[0]==0x8000
                         and layers[1005][at]==layers[1045][at]==8
                         and layers[1006][at]==layers[1037][at]==0
                         and layers[1004][at*2:at*2+2]==layers[1012][at*2:at*2+2]==b"\0\0",
                         "Archer requires the verified flat/unoccupied 17x17 site.")


def require_empty_target_units(template):
    for key,extent in ((3010,641600),(3015,11680000)):
        data,info=crusader.read_section(template,key,max_section_bytes=extent,with_info=True)
        maps.require(info["crc_verified"] and len(data)==extent and data.count(b"\0")==extent,
                     "Target contains units or unqualified unit records.")


def check_target_index(path,plan):
    data,info=crusader.read_section(path,3010,max_section_bytes=641600,with_info=True)
    maps.require(info["crc_verified"] and len(data)==641600,"Target Archer index lacks verified framing.")
    at=_ordinal(plan.target_x,plan.target_y,800)
    maps.require(struct.unpack_from("<H",data,at*2)[0]==1
                 and data.count(b"\0",0,at*2)==at*2
                 and data.count(b"\0",at*2+2)==len(data)-at*2-2,
                 "Target does not contain exactly the planned Archer reference1.")


def qualify_source_role(source,placement_plan,*,active_size=400):
    maps.require(type(active_size) is int and active_size==400,"Archer replay requires active400.")
    maps.require([op["mapper"] for op in placement_plan["native_operations"]]==[60],
                 "Archer replay requires only the player-one keep.")
    plan=read_source(source)
    maps.require(tuple(placement_plan["source_signature"])==plan.source_signature
                 and placement_plan["source_sha256"]==plan.source_sha256,"Archer and building sources differ.")
    physical=terrain.inspect_physical_terrain(source)
    maps.require(physical["admitted"] and physical["source_signature"]==plan.source_signature,
                 "Archer replay requires qualified dry source terrain.")
    with SectionReader(Path(source),max_output_bytes=4) as reader:
        maps.require(reader.read(1056).data==struct.pack("<i",1066) and reader.read(1057).data==bytes(4),
                     "Initial Archer replay currently requires January1066.")
    check_surface(source,plan,source=True)
    return plan


def prepare_archer(source,template,placement_plan,*,active_size=400):
    plan=qualify_source_role(source,placement_plan,active_size=active_size)
    template=maps.plain(Path(template)); signature=maps.signature(template.lstat())
    require_empty_target_units(template)
    check_surface(template,plan)
    maps.require(maps.signature(Path(source).lstat())==plan.source_signature
                 and maps.signature(template.lstat())==signature,"Archer inputs changed during surface validation.")
    return replace(plan,target_signature=signature)


def copy_native_archer(words,count,capacity,plan):
    """Copy one borrowed tick before the next call; apply stock ID updates in order.

    A subsequent delete/move/type change replaces earlier proof. Empty delta
    batches are not absence/snapshot evidence. Ownership is not inferred from
    render colour: the initial plan and explicit player-one action bind it.
    """
    maps.require(type(count) is int and 0<=count<=capacity//21,"Native record count exceeds complete21-short capacity.")
    seen=set(); state={}; relevant=[]
    for index in range(count):
        at=index*21
        if words[at]!=2:
            continue
        row=[int(words[at+n]) for n in range(21)]
        identity=row[10]; seen.add(identity)
        maps.require(len(seen)<=128,"Archer observation identity bound exceeded.")
        if row[3]==0:
            state.pop(identity,None)
        else:
            state[identity]=row
        if identity==1 or (row[1:3]==[plan.target_x,plan.target_y] and row[20]&255==22):
            maps.require(len(relevant)<64,"Archer observation record bound exceeded.")
            relevant.append(row)
    matching=[row for row in state.values() if row[1:3]==[plan.target_x,plan.target_y] and row[20]&255==22]
    maps.require([row[10] for row in matching]==[1],"First native view lacks exactly the planned type22/reference1.")
    return {"ids":[1],"records":relevant,"final_matching_records":matching,
            "sequential_update_delete":True,"colour_is_owner_provenance":False}
