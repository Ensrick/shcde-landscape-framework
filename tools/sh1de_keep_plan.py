"""Read-only v202 Player1 keep replay plan, not a complete map conversion.

Two isolated source/target native editor controls at asymmetric positions witness
mapper60's keep anchor=(clickX-3,clickY-3), target global coordinates=source+200,
and the same nine owner/type/relative-position records below. Native reload kept
them. SH1 records are712 bytes; Crusader records are812: no opaque record is copied.

plan_keep accepts only the exact keep-one/doors/camp/four-goods-yard subset.
plan_placements adds the separately witnessed woodcutter/isolated-wall scope.
Troops, other walls, vegetation, rocks and other tile-layer placements are
NOT classified here; all_placements_accounted and conversion/gameplay flags stay
false. A stonewall control independently changed layers without a building record.
Replay requires a fresh target editor, never the orphan occupancy from a raw
cross-game load. This module does not load a DLL, write a map or join the importer.
"""
from collections import Counter
import hashlib
import os
import struct

import sh1de_map_inventory as maps
from sh1de_map_payload import SectionReader

RECORD_BYTES = 712
RECORD_COUNT = 2000
# Building type, x/y relative to the keep-one anchor. Ownership is Player1.
_BUNDLE = ((40,0,0),(71,2,7),(73,3,7),(72,4,7),(55,0,8),
           (10,7,2),(10,10,2),(10,7,5),(10,10,5))
UNCHECKED_PLACEMENTS = ("troops", "walls", "vegetation", "rocks", "other tile-layer placements")


def _inside(x, y):
    if not 0 <= y < 400:
        return False
    width = 2 * (y + 1) if y < 200 else 2 * (400 - y)
    return 200 - width // 2 <= x < 200 + width // 2


def _plan_buildings(source, *, allow_woodcutter=False):
    """Return source record evidence and, for the audited subset, one native plan.

    Requires v202 active-size 400 and CRC-verified extended/legacy building arrays
    with an exact legacy prefix. Unsupported or unaudited building records produce
    a refused subset plan, with no native operations. Other entity categories can
    still exist even when all active BUILDING records are accounted for.
    No execution, map output, settings, environment or runtime readiness changes.
    """
    source = maps.plain(source)
    signature = maps.signature(source.lstat())
    with SectionReader(source) as reader:
        maps.require(reader.directory_version == 202, "Keep planning requires audited Stronghold version 202.", "unsupported")
        size = reader.read(1050)
        maps.require(size.raw_size_validated and size.data == struct.pack("<I",400),
                     "Keep planning requires raw active size 400.", "unsupported")
        extended, legacy = reader.read(2013), reader.read(1013)
        maps.require(extended.crc_verified and legacy.crc_verified
                     and len(extended.data) == RECORD_BYTES * RECORD_COUNT
                     and len(legacy.data) == RECORD_BYTES * 1000,
                     "Expected CRC-verified v202 building arrays with 712-byte records.", "unsupported")
        maps.require(legacy.data == extended.data[:len(legacy.data)], "Legacy/extended building arrays disagree.")
        header_hash = reader.header_sha256
        raw = extended.data
        building_hash = hashlib.sha256(raw).hexdigest()
        building_crc = extended.actual_crc32
    rows, unsupported_states = [], []
    for index in range(RECORD_COUNT):
        offset = index * RECORD_BYTES
        alive, kind = struct.unpack_from("<HH",raw,offset+0xD0)
        if alive not in (0,2):
            unsupported_states.append({"record_index":index,"lifecycle_state":alive})
        if alive == 2:
            owner = struct.unpack_from("<H",raw,offset+0xD6)[0]
            x,y = struct.unpack_from("<HH",raw,offset+0xEE)
            rows.append({"record_index":index,"type":kind,"owner":owner,"x":x,"y":y})
    with source.open("rb") as stream:
        maps.require(maps.signature(os.fstat(stream.fileno())) == signature, "Source changed before keep evidence hash.", "source_changed")
        digest = hashlib.file_digest(stream,"sha256").hexdigest()
        maps.require(maps.signature(os.fstat(stream.fileno())) == signature, "Source changed during keep evidence hash.", "source_changed")
    maps.require(maps.signature(maps.plain(source).lstat()) == signature, "Source changed during keep planning.", "source_changed")
    result = {"plan_available":False,"supported_keep_subset":False,"source":str(source),"source_sha256":digest,
              "source_signature":list(signature),"source_version":202,"source_header_sha256":header_hash,
              "building_section":2013,"building_crc32":building_crc,"building_sha256":building_hash,
              "building_record_bytes":RECORD_BYTES,"active_buildings":rows,"unsupported_lifecycle_states":unsupported_states,
              "unsupported_building_records":rows,"missing_keep_bundle_records":[],
              "all_active_buildings_accounted":False,"all_placements_accounted":False,
              "unchecked_placement_categories":list(UNCHECKED_PLACEMENTS),"native_operations":[],
              "native_replay_required":True,"full_conversion_verified":False,"gameplay_verified":False,
              "runtime_readiness_checked":False,"output_written":False}
    keeps = [row for row in rows if row["type"] == 40 and row["owner"] == 1]
    if unsupported_states or len(keeps) != 1:
        return dict(result,reason="Expected one Player1 keep-one and only audited lifecycle states 0/2.")
    keep = keeps[0]
    x,y = keep["x"],keep["y"]
    expected = Counter((kind,1,x+dx,y+dy) for kind,dx,dy in _BUNDLE)
    wood = [row for row in rows if row["type"] == 3 and row["owner"] == 1] if allow_woodcutter else []
    # The first additive scope is one independently authored woodcutter. More
    # records remain unsupported rather than implying untested batch replay.
    if len(wood) > 1:
        return dict(result,reason="Only one woodcutter is qualified in the current placement subset.")
    selected = [row for row in rows if row not in wood]
    actual = Counter((row["type"],row["owner"],row["x"],row["y"]) for row in selected)
    extra = list((actual-expected).elements())
    missing = list((expected-actual).elements())
    result.update(unsupported_building_records=[dict(type=k,owner=o,x=xx,y=yy) for k,o,xx,yy in extra],
                  missing_keep_bundle_records=[dict(type=k,owner=o,x=xx,y=yy) for k,o,xx,yy in missing])
    if extra or missing or not all(_inside(xx,yy) for _,_,xx,yy in expected):
        return dict(result,reason="Active building records differ from the audited nine-record keep bundle or exceed source bounds.")
    result.update(plan_available=True,supported_keep_subset=True,all_active_buildings_accounted=True,
                  source_keep_anchor=[x,y],target_keep_anchor=[x+200,y+200],
                  target_precondition="Fresh Crusader 400 invasion editor; no cross-loaded source occupancy",
                  native_operations=[{"mapper":60,"player":1,"native_x":x+203,"native_y":y+203,
                                      "brush_size":1,"in_game_not_editor":False,"constructing_only":False,
                                      "mouse_states":[1,2,2,3],"guarded_editor_tick_after_each":True}],
                  expected_target_buildings=[{"type":k,"owner":1,"x":x+dx+200,"y":y+dy+200} for k,dx,dy in _BUNDLE])
    return result



def plan_keep(source):
    """Plan only the exact nine-record keep bundle; preserve the initial contract.

    See plan_placements for the separately qualified woodcutter and isolated-wall
    subset. Neither function claims all map placements or gameplay are accounted.
    """
    return _plan_buildings(source)


def _ordinal(x, y):
    maps.require(_inside(x,y), "Placement coordinate is outside the source diamond.")
    width = 2*(y+1) if y < 200 else 2*(400-y)
    start = y*(y+1) if y < 200 else 80400-(400-y)*(401-y)
    return start+x-(200-width//2)


def _coordinates(index):
    start = 0
    for y in range(400):
        width = 2*(y+1) if y < 200 else 2*(400-y)
        if index < start+width:
            return 200-width//2+index-start,y
        start += width
    raise ValueError("Invalid source cell ordinal")


def _placement_layers(source, signature):
    layers = {}
    with SectionReader(source) as reader:
        for identity,width in ((1003,4),(1005,1),(1006,1),(1012,2),(1037,1),(1043,1)):
            value = reader.read(identity)
            maps.require(value.crc_verified and len(value.data)==80400*width,
                         "Expected CRC-verified fixed v202 placement/terrain layers.")
            layers[identity] = value.data
    maps.require(maps.signature(maps.plain(source).lstat())==tuple(signature),
                 "Source changed during placement layer checks.","source_changed")
    return layers


def _cell(layers,index):
    return (struct.unpack_from("<I",layers[1003],index*4)[0],layers[1005][index],layers[1006][index],
            struct.unpack_from("<H",layers[1012],index*2)[0],layers[1037][index],layers[1043][index])


def _keep_platform_cells(layers,result):
    # Both native positions give this exact 5x5 raised stockpile platform. Its
    # IsWall bit includes gaps between the four goods records; never infer those
    # 25 cells to be independent stonewalls or ignore them by position alone.
    x,y=result["source_keep_anchor"]
    goods={(row["x"]-x,row["y"]-y):row["record_index"] for row in result["active_buildings"] if row["type"]==10}
    cells=set()
    for dy in range(2,7):
        for dx in range(7,12):
            if not _inside(x+dx,y+dy):
                return set()
            reference=0
            if dx!=9 and dy!=4:
                reference=goods[(7 if dx<9 else 10,2 if dy<4 else 5)]
            logic=0x102 | (0x400 if reference else 0) | (0x8000 if 8<=dx<=10 and 3<=dy<=5 else 0)
            expected=(logic,18,10 if dx==11 or dy==6 else 0,reference,2,0)
            index=_ordinal(x+dx,y+dy)
            if _cell(layers,index)!=expected:
                return set()
            cells.add(index)
    return cells


def plan_placements(source):
    """Plan the witnessed keep, optional single woodcutter and isolated stonewall.

    This is metadata for guarded native editor replay on a fresh target. The
    woodcutter requires owner1/type3 plus exactly its nine 3x3 building references
    and the observed occupied-land flags. Walls are NOT recognized from nonzero
    section1006: thousands of such bytes occur on native blank terrain. Only the
    exact single-cell stonewall tuple and its flat-base neighbors below qualify.
    Dirt/grass wall underlays, extra wall flags/heights/owners and adjoining walls
    remain unsupported. No layer bytes or opaque object fields are transplanted.
    Troops, other walls, vegetation, rocks and other layers remain unchecked.
    """
    result = _plan_buildings(source,allow_woodcutter=True)
    result.update(placement_subset="keep-one/one-woodcutter/one-isolated-flat-base-stonewall",
                  recognized_woodcutters=[],recognized_stonewalls=[],unsupported_wall_candidates=[])
    if not result["plan_available"]:
        return result
    layers = _placement_layers(result["source"],result["source_signature"])
    woods = [row for row in result["active_buildings"] if row["type"]==3 and row["owner"]==1]
    for row in woods:
        x,y= row["x"],row["y"]
        if not all(_inside(x+dx,y+dy) for dx in range(3) for dy in range(3)):
            return dict(result,plan_available=False,all_active_buildings_accounted=False,native_operations=[],reason="Woodcutter footprint is outside the source diamond.")
        expected = {_ordinal(x+dx,y+dy) for dx in range(3) for dy in range(3)}
        actual = {i for i,(identity,) in enumerate(struct.iter_unpack("<H",layers[1012])) if identity==row["record_index"]}
        if actual!=expected or any(_cell(layers,i)[0]!=0x8400 for i in expected):
            return dict(result,plan_available=False,all_active_buildings_accounted=False,native_operations=[],reason="Woodcutter record lacks its exact observed occupied-land 3x3 footprint.")
        result["recognized_woodcutters"].append(dict(row))
        result["expected_target_buildings"].append({"type":3,"owner":1,"x":x+200,"y":y+200})
        result["native_operations"].append({"mapper":51,"player":1,"native_x":x+201,"native_y":y+201,
             "brush_size":1,"in_game_not_editor":False,"constructing_only":False,
             "mouse_states":[1,2,2,3],"guarded_editor_tick_after_each":True})
    keep_platform=_keep_platform_cells(layers,result)
    result["accounted_keep_platform_cells"]=len(keep_platform)
    candidates=[]
    for i,(logic,) in enumerate(struct.iter_unpack("<I",layers[1003])):
        if i not in keep_platform and (logic&0x100 or layers[1006][i]==90):
            candidates.append(i)
    result["wall_candidate_count"] = len(candidates)
    result["wall_classification_complete"] = False
    # This is a single isolated native witness, not an adjacency/style algorithm.
    for i in candidates:
        x,y=_coordinates(i)
        reason=None
        if len(candidates)!=1:
            reason="Only one isolated stonewall cell is currently qualified"
        elif _cell(layers,i)!=(0x100,98,90,0,0,0):
            reason="Wall flags/height/channel/building/visual/owner tuple is unaudited"
        elif not all(_inside(x+dx,y+dy) and _cell(layers,_ordinal(x+dx,y+dy))==(0x8000,8,0,0,0,0)
                     for dx in (-1,0,1) for dy in (-1,0,1) if dx or dy):
            reason="Wall surrounding terrain differs from the observed flat native base"
        if reason:
            result["unsupported_wall_candidates"].append({"x":x,"y":y,"reason":reason,"tuple":list(_cell(layers,i))})
        else:
            result["recognized_stonewalls"].append({"x":x,"y":y,"logic":0x100,"height":98,"channel1006":90,
                "visual_type":0,"stored_owner":0,"ownership_semantics_verified":False})
            result["native_operations"].append({"mapper":25,"player":1,"native_x":x+200,"native_y":y+200,
                "brush_size":1,"in_game_not_editor":False,"constructing_only":False,
                "mouse_states":[1,2,2,3],"guarded_editor_tick_after_each":True})
    if result["unsupported_wall_candidates"]:
        return dict(result,plan_available=False,native_operations=[],reason="Source contains unaudited wall candidates.")
    result["unchecked_placement_categories"]=["troops","other wall types/adjacency","vegetation","rocks","other tile-layer placements"]
    maps.require(maps.signature(maps.plain(result["source"]).lstat())==tuple(result["source_signature"]),
                 "Source changed during placement planning.","source_changed")
    return result
