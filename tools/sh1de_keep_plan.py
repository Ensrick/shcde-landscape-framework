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

import sh1de_height_transfer as geometry
import shcde_map_rewrite as crusader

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


def _validate_active_size(active_size):
    maps.require(type(active_size) is int and active_size in (300, 400),
                 "Keep planning requires active size 300 or 400.", "unsupported")


def _inside_active(x, y, active_size):
    if active_size == 400:
        return _inside(x, y)
    local_y = y - 50
    if not 0 <= local_y < 300:
        return False
    width = 2 * min(local_y + 1, 300 - local_y)
    return 200 - width // 2 <= x < 200 + width // 2


def _plan_buildings(source, *, allow_woodcutter=False, active_size=400, _source_version=202):
    """Return source record evidence and, for the audited subset, one native plan.

    Requires v202 requested active-size 300/400 and CRC-verified extended/legacy building arrays
    with an exact legacy prefix. Unsupported or unaudited building records produce
    a refused subset plan, with no native operations. Other entity categories can
    still exist even when all active BUILDING records are accounted for.
    No execution, map output, settings, environment or runtime readiness changes.
    """
    _validate_active_size(active_size)
    maps.require(type(_source_version) is int and _source_version in (201, 202)
                 and (_source_version == 202 or active_size == 300),
                 "Legacy keep source version 201 is limited to explicit active300 planning.", "unsupported")
    source = maps.plain(source)
    signature = maps.signature(source.lstat())
    with SectionReader(source) as reader:
        maps.require(reader.directory_version == _source_version,
                     "Keep planning requires audited Stronghold version 202." if _source_version == 202
                     else "Legacy keep planning requires Stronghold version 201.", "unsupported")
        size = reader.read(1050)
        maps.require(size.raw_size_validated and size.data == struct.pack("<I",active_size),
                     f"Keep planning requires raw active size {active_size}.", "unsupported")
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
              "source_signature":list(signature),"source_version":_source_version,"source_header_sha256":header_hash,
              "building_section":2013,"building_crc32":building_crc,"building_sha256":building_hash,
              "building_record_bytes":RECORD_BYTES,"active_buildings":rows,"unsupported_lifecycle_states":unsupported_states,
              "unsupported_building_records":rows,"missing_keep_bundle_records":[],
              "all_active_buildings_accounted":False,"all_placements_accounted":False,
              "unchecked_placement_categories":list(UNCHECKED_PLACEMENTS),"native_operations":[],
              "native_replay_required":True,"full_conversion_verified":False,"gameplay_verified":False,
              "runtime_readiness_checked":False,"output_written":False}
    if active_size == 300:
        result["active_size"] = 300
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
    if extra or missing or not all(_inside_active(xx,yy,active_size) for _,_,xx,yy in expected):
        return dict(result,reason="Active building records differ from the audited nine-record keep bundle or exceed source bounds.")
    result.update(plan_available=True,supported_keep_subset=True,all_active_buildings_accounted=True,
                  source_keep_anchor=[x,y],target_keep_anchor=[x+200,y+200],
                  target_precondition=f"Fresh Crusader {active_size} invasion editor; no cross-loaded source occupancy",
                  native_operations=[{"mapper":60,"player":1,"native_x":x+203,"native_y":y+203,
                                      "brush_size":1,"in_game_not_editor":False,"constructing_only":False,
                                      "mouse_states":[1,2,2,3],"guarded_editor_tick_after_each":True}],
                  expected_target_buildings=[{"type":k,"owner":1,"x":x+dx+200,"y":y+dy+200} for k,dx,dy in _BUNDLE])
    return result


def _check_keep_footprint300_layers(references, records, plan):
    """Resolve complete target references to source-derived building identities."""
    maps.require(type(plan.get("active_size")) is int and plan["active_size"] == 300
                 and plan.get("plan_available") is True,
                 "Expected an admitted active300 keep plan.")
    maps.require(type(references) is bytes and len(references) == geometry.TARGET_CELLS * 2
                 and type(records) is bytes and len(records) == 812 * 4000,
                 "Active300 target footprint extents differ.")
    slots = {}
    for index in range(4000):
        at = index * 812
        alive, kind = struct.unpack_from("<HH", records, at + 0xD0)
        maps.require(alive in (0, 2), "Target building lifecycle is unaudited.")
        if alive == 2:
            owner, = struct.unpack_from("<H", records, at + 0xD6)
            x, y = struct.unpack_from("<HH", records, at + 0xEE)
            slots[index] = (kind, owner, x, y)
    identities = Counter((row["type"], row["owner"], row["x"], row["y"])
                         for row in plan["expected_target_buildings"])
    maps.require(len(identities) == 9 and Counter(slots.values()) == identities,
                 "Target keep building identities differ.")
    observations = plan.get("keep_footprint_observations")
    maps.require(type(observations) is list and len(observations) == 117,
                 "Expected 117 complete semantic keep-reference observations.")
    expected = {}
    for row in observations:
        maps.require(type(row) is dict and type(row.get("source_x")) is int
                     and type(row.get("source_y")) is int
                     and _inside_active(row["source_x"], row["source_y"], 300),
                     "Invalid source footprint coordinate.")
        reference = row.get("reference")
        maps.require(type(reference) is dict and set(reference) == {"type", "owner", "x", "y"}
                     and all(type(value) is int for value in reference.values()),
                     "Invalid semantic footprint reference.")
        wanted = (reference["type"], reference["owner"], reference["x"] + 200, reference["y"] + 200)
        maps.require(wanted in identities, "Footprint references a building outside the keep bundle.")
        index = geometry.crusader_cell_ordinal(row["source_x"] + 200, row["source_y"] + 200)
        maps.require(index not in expected, "Duplicate source footprint coordinate.")
        expected[index] = wanted
    count = 0
    for index, (reference,) in enumerate(struct.iter_unpack("<H", references)):
        if reference:
            maps.require(index in expected and slots.get(reference) == expected[index],
                         "Target complete semantic keep footprint differs.")
            count += 1
    maps.require(count == 117, "Target complete semantic keep footprint is missing references.")


def check_keep_footprint300(path, plan):
    """Read-only native readback of all 117 references and the 25-cell platform.

    Use the source-bound explicit legacy plan. Both CRC/extent-verified target
    arrays and signature bookends are required. Native target record slots may
    differ from source slots; semantic type/owner/coordinates must match. This
    does not qualify unrelated terrain, other placements, or native lifetime.
    """
    path = maps.plain(path)
    signature = maps.signature(path.lstat())
    check_keep_platform300(path, plan)
    references, info = crusader.read_section(path, 3012, max_section_bytes=geometry.TARGET_CELLS * 2, with_info=True)
    maps.require(info["crc_verified"] and len(references) == geometry.TARGET_CELLS * 2,
                 "Expected CRC-verified complete target building references.")
    records, info = crusader.read_section(path, 4013, max_section_bytes=812 * 4000, with_info=True)
    maps.require(info["crc_verified"] and len(records) == 812 * 4000,
                 "Expected CRC-verified target building records.")
    _check_keep_footprint300_layers(references, records, plan)
    maps.require(maps.signature(maps.plain(path).lstat()) == signature,
                 "Target changed during complete active300 footprint check.", "source_changed")



def plan_keep(source, *, active_size=400):
    """Plan only the exact nine-record keep bundle; preserve the initial contract.

    See plan_placements for the separately qualified woodcutter and isolated-wall
    subset. The explicit active_size300 scope requires the keep-only platform
    layers and captures25 source observations for exact native readback; default
    400 retains the initial building-record-only contract. Neither function claims
    all map placements or gameplay are accounted.
    """
    _validate_active_size(active_size)
    if active_size == 300:
        return _plan_placements300(source)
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


def plan_placements(source, *, active_size=400):
    """Plan the witnessed keep, optional single woodcutter and isolated stonewall.

    This is metadata for guarded native editor replay on a fresh target. The
    woodcutter requires owner1/type3 plus exactly its nine 3x3 building references
    and the observed occupied-land flags. Walls are NOT recognized from nonzero
    section1006: thousands of such bytes occur on native blank terrain. Only the
    exact single-cell stonewall tuple and its flat-base neighbors below qualify.
    Dirt/grass wall underlays, extra wall flags/heights/owners and adjoining walls
    remain unsupported. No layer bytes or opaque object fields are transplanted.
    Troops, other walls, vegetation, rocks and other layers remain unchecked.
    Explicit active_size300 accepts only the keep and observed platform; it
    refuses independent walls, woodcutters and known water/impassable features.
    """
    _validate_active_size(active_size)
    if active_size == 300:
        return _plan_placements300(source)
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


def _keep_platform300(layers, result):
    """Observe channels only after the known 25-cell keep fields validate.

    The 300 native witness has an edge channel8 where the 400 profile has10.
    Every channel is captured and must match the target; no cliff formula or
    coordinate exception is inferred. References carry semantic identities.
    """
    x, y = result["source_keep_anchor"]
    goods = {(row["x"] - x, row["y"] - y): row for row in result["active_buildings"] if row["type"] == 10}
    cells, observations = set(), []
    for dy in range(2, 7):
        for dx in range(7, 12):
            xx, yy = x + dx, y + dy
            if not _inside_active(xx, yy, 300):
                return set(), []
            reference = goods[(7 if dx < 9 else 10, 2 if dy < 4 else 5)] if dx != 9 and dy != 4 else None
            logic = 0x102 | (0x400 if reference else 0) | (0x8000 if 8 <= dx <= 10 and 3 <= dy <= 5 else 0)
            index = _ordinal(xx, yy)
            actual = _cell(layers, index)
            if (actual[0], actual[1], actual[3], actual[4], actual[5]) != (logic, 18, reference["record_index"] if reference else 0, 2, 0):
                return set(), []
            observations.append(dict(source_x=xx, source_y=yy, logic=logic, height=18,
                channel1006=actual[2], reference={key: reference[key] for key in ("type", "owner", "x", "y")} if reference else None,
                visual_type=2, stored_owner=0))
            cells.add(index)
    return cells, observations


def _plan_placements300(source):
    result = _plan_buildings(source, active_size=300)
    result.update(placement_subset="keep-one/active300", recognized_woodcutters=[], recognized_stonewalls=[],
                  unsupported_wall_candidates=[], keep_platform_observations=[], accounted_keep_platform_cells=0,
                  wall_classification_complete=False)
    if not result["plan_available"]:
        return result
    layers = _placement_layers(result["source"], result["source_signature"])
    reason = None
    if any(word & (0x1 | 0x100000 | 0x80) for word, in struct.iter_unpack("<I", layers[1003])):
        reason = "Active300 keep replay excludes sea, river and the known impassable bit."
    platform, observations = _keep_platform300(layers, result)
    if len(platform) != 25:
        reason = "Active300 keep requires its exact 25-cell platform fields and references."
    records = {row["record_index"] for row in result["active_buildings"]}
    for index, (reference,) in enumerate(struct.iter_unpack("<H", layers[1012])):
        if reference and (reference not in records or not _inside_active(*_coordinates(index), 300)):
            reason = "Active300 building footprint exceeds the active diamond or known keep records."
            break
    candidates = [index for index, (word,) in enumerate(struct.iter_unpack("<I", layers[1003]))
                  if index not in platform and (word & 0x100 or layers[1006][index] == 90)]
    result["wall_candidate_count"] = len(candidates)
    if candidates:
        reason = "Active300 independent walls are not qualified."
    if reason:
        return dict(result, plan_available=False, all_active_buildings_accounted=False,
                    native_operations=[], reason=reason)
    result["accounted_keep_platform_cells"] = 25
    result["keep_platform_observations"] = observations
    maps.require(maps.signature(maps.plain(result["source"]).lstat()) == tuple(result["source_signature"]),
                 "Source changed during active300 placement planning.", "source_changed")
    return result


def _check_keep_platform300_layers(layers, records, plan):
    """Check CRC/extent-verified target bytes against the source-bound plan."""
    maps.require(type(plan.get("active_size")) is int and plan["active_size"] == 300
                 and plan.get("plan_available") is True, "Expected an admitted active300 keep plan.")
    widths = ((3003, 4), (3005, 1), (3006, 1), (3012, 2), (3037, 1), (3043, 1))
    maps.require(isinstance(records, bytes) and len(records) == 812 * 4000
                 and all(isinstance(layers.get(identity), bytes) and len(layers[identity]) == geometry.TARGET_CELLS * width
                         for identity, width in widths), "Active300 target platform extents differ.")
    slots = {}
    for index in range(4000):
        at = index * 812
        alive, kind = struct.unpack_from("<HH", records, at + 0xD0)
        maps.require(alive in (0, 2), "Target building lifecycle is unaudited.")
        if alive == 2:
            owner, = struct.unpack_from("<H", records, at + 0xD6)
            x, y = struct.unpack_from("<HH", records, at + 0xEE)
            slots[index] = (kind, owner, x, y)
    expected = Counter((row["type"], row["owner"], row["x"], row["y"]) for row in plan["expected_target_buildings"])
    maps.require(len(expected) == 9 and Counter(slots.values()) == expected, "Target keep building identities differ.")
    observations = plan.get("keep_platform_observations")
    maps.require(isinstance(observations, list) and len(observations) == 25
                 and all(isinstance(row, dict) for row in observations),
                 "Expected 25 active300 platform observations.")
    x, y = plan["source_keep_anchor"]
    maps.require([(row.get("source_x"), row.get("source_y")) for row in observations]
                 == [(x + dx, y + dy) for dy in range(2, 7) for dx in range(7, 12)],
                 "Active300 platform observation coordinates differ.")
    for row in observations:
        maps.require(all(type(row.get(key)) is int for key in ("source_x", "source_y", "logic", "height", "channel1006", "visual_type", "stored_owner"))
                     and _inside_active(row["source_x"], row["source_y"], 300) and 0 <= row["channel1006"] <= 255,
                     "Invalid active300 platform observation.")
        index = geometry.crusader_cell_ordinal(row["source_x"] + 200, row["source_y"] + 200)
        physical, = struct.unpack_from("<I", layers[3003], index * 4)
        reference, = struct.unpack_from("<H", layers[3012], index * 2)
        actual = (physical, layers[3005][index], layers[3006][index], layers[3037][index], layers[3043][index])
        maps.require(actual == (row["logic"], row["height"], row["channel1006"], row["visual_type"], row["stored_owner"]),
                     "Target active300 platform fields differ from source observations.")
        wanted = row["reference"]
        if wanted is None:
            maps.require(reference == 0, "Target active300 platform null reference differs.")
        else:
            maps.require(isinstance(wanted, dict) and set(wanted) == {"type", "owner", "x", "y"}
                         and all(type(value) is int for value in wanted.values()), "Invalid active300 platform reference identity.")
            maps.require(reference != 0 and slots.get(reference) == (wanted["type"], wanted["owner"], wanted["x"] + 200, wanted["y"] + 200),
                         "Target active300 platform reference identity differs.")


def check_keep_platform300(path, plan):
    """Read-only exact platform check after native save/reopen at active size300.

    The source-bound plan comes from plan_placements(..., active_size=300).
    Six fields match exactly; references resolve actual target812-byte records
    without assuming source712-byte record slots survived reconstruction. Both
    target size fields, selected full CRC/extents and signature bookends bind.
    """
    path = maps.plain(path)
    signature = maps.signature(path.lstat())
    geometry._target_size(path, signature, 300)
    layers = {}
    for identity, width in ((3003, 4), (3005, 1), (3006, 1), (3012, 2), (3037, 1), (3043, 1)):
        data, info = crusader.read_section(path, identity, max_section_bytes=geometry.TARGET_CELLS * width, with_info=True)
        maps.require(info["crc_verified"] and len(data) == geometry.TARGET_CELLS * width,
                     "Expected CRC-verified active300 target platform layers.")
        layers[identity] = data
    records, info = crusader.read_section(path, 4013, max_section_bytes=812 * 4000, with_info=True)
    maps.require(info["crc_verified"] and len(records) == 812 * 4000, "Expected CRC-verified target building array.")
    _check_keep_platform300_layers(layers, records, plan)
    maps.require(maps.signature(maps.plain(path).lstat()) == signature,
                 "Target changed during active300 platform check.", "source_changed")



def plan_legacy_keep300(source):
    """Plan the explicit v201/active300 nine-record Player1 keep subset.

    This read-only source plan requires the invasion-role pair (3, 1), exact
    CRC-verified 712-byte building arrays and their 1000-record mirror, the
    witnessed complete 117-cell semantic reference shape, and the existing
    25-cell platform observations. Source record slots remain local identities;
    references are emitted as building type/owner/coordinates for native
    reconstruction with independently assigned target slots.

    Only the keep is classified. River, Ford, other terrain and source units
    remain untransported; their presence outside this footprint is not a claim
    of conversion or permission to copy opaque records. The caller must bind a
    qualified target, local occupancy, protected state and separately owned
    native first/fresh closes. The existing v202 entrypoints are unchanged.
    """
    import sh1de_gold_objectives as objectives

    result = _plan_buildings(source, active_size=300, _source_version=201)
    result.update(placement_subset="legacy201-keep-one/active300",
                  recognized_woodcutters=[], recognized_stonewalls=[],
                  unsupported_wall_candidates=[], wall_classification_complete=False,
                  keep_platform_observations=[], accounted_keep_platform_cells=0,
                  keep_footprint_observations=[], accounted_keep_footprint_cells=0)
    source = maps.plain(result["source"])
    signature = tuple(result["source_signature"])
    objectives._require_invasion(source, signature)
    if not result["plan_available"]:
        return result
    layers = _placement_layers(source, signature)
    platform, observations = _keep_platform300(layers, result)
    if len(platform) != 25:
        return dict(result, plan_available=False, all_active_buildings_accounted=False,
                    native_operations=[], reason="Legacy keep requires its exact 25-cell platform fields and references.")

    # Independently authored and native-reopened controls at asymmetric anchors
    # share this relative reference shape: keep/camp7x7, doors1x1, goods2x2.
    # These are semantic rectangles, not serialized native record bytes.
    widths = {40: 7, 55: 7, 71: 1, 73: 1, 72: 1, 10: 2}
    expected = {}
    for row in result["active_buildings"]:
        extent = widths[row["type"]]
        reference = {key: row[key] for key in ("type", "owner", "x", "y")}
        for dy in range(extent):
            for dx in range(extent):
                xx, yy = row["x"] + dx, row["y"] + dy
                if not _inside_active(xx, yy, 300):
                    return dict(result, plan_available=False, all_active_buildings_accounted=False,
                                native_operations=[], reason="Legacy keep footprint exceeds the active300 diamond.")
                index = _ordinal(xx, yy)
                if index in expected or row["record_index"] == 0:
                    return dict(result, plan_available=False, all_active_buildings_accounted=False,
                                native_operations=[], reason="Legacy keep footprint overlaps or uses an unrepresentable reference slot.")
                expected[index] = (row["record_index"], xx, yy, reference)
    actual = {index: value for index, (value,) in enumerate(struct.iter_unpack("<H", layers[1012])) if value}
    if len(expected) != 117 or actual != {index: item[0] for index, item in expected.items()}:
        return dict(result, plan_available=False, all_active_buildings_accounted=False,
                    native_operations=[], reason="Legacy keep requires its complete exact 117-cell semantic building-reference footprint.")
    result["keep_footprint_observations"] = [
        dict(source_x=xx, source_y=yy, reference=reference)
        for _, (_, xx, yy, reference) in sorted(expected.items())]
    result["accounted_keep_footprint_cells"] = 117
    result["keep_platform_observations"] = observations
    result["accounted_keep_platform_cells"] = 25
    result["unchecked_placement_categories"] = [
        "source troops", "independent walls", "vegetation", "rocks",
        "river/Ford/impassable and other terrain", "other tile-layer placements"]
    maps.require(maps.signature(maps.plain(source).lstat()) == signature,
                 "Source changed during legacy keep planning.", "source_changed")
    return result
