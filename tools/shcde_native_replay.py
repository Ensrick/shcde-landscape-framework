"""Windows x64 CPU editor replay for the audited original custom-invasion subset.

Caller MUST run this worker in an isolated, externally memory/time-bounded process,
with a fresh owned working directory, and retire that process on success or error.
The DLL is process-lifetime state: no safe unload/reuse is claimed. Internal tick
budgets cannot interrupt a stuck native call; the external owner must contain it.
Importing this module performs no native load, subprocess, file write or network I/O.
Default invasion replay admits only v202 source, v236/tag4036 target and scenario/subtype(3,1).
Explicit legacy-river-stock/fresh roles own a partial nativeRiver14 stage and
require separate first/fresh/independent-reference verification before completion.
An explicit legacy-numeric-close role performs one partial original201/active300
numeric close only; its caller owns the ordered pair verification and other holds.
Active400 is the default. Explicit active300 supports only a dry player-one keep.
Supported plans are keep60, optional single woodcutter51 and isolated stonewall25.
An exact singleton, horizontal straight3 or measured L5 may precede a sole keep60.
One river center, horizontal straight3 or the measured bent3 may precede that keep.
Other water refuses. River normalizes only its qualified nonriver halo logic.
This worker verifies editor save/reopen, not rendering, gameplay or a complete port.
"""
from collections import Counter
from contextlib import contextmanager
import ctypes
from ctypes import POINTER, byref, c_int16, c_int32, c_uint8, c_void_p, cast, sizeof, string_at
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import time
import uuid

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import sh1de_map_inventory as maps
import sh1de_gold_objectives as objectives
import sh1de_height_transfer as geometry
from sh1de_keep_plan import plan_placements, check_keep_platform300
# Keep the existing worker validation call names for callers that replace pure
# validation. The dispatchers preserve singleton behavior and add connected plans.
from sh1de_sea_plan import (SeaPlan, ConnectedSeaPlan, prepare_sea_replay as prepare_sea,
                            check_sea_replay as check_sea_profile)
from sh1de_river_plan import RiverPlan, prepare_river, check_river_profile
import sh1de_terrain_transfer as terrain
from sh1de_rocky_plan import RockyPlan, prepare_rocky, check_rocky_profile
from sh1de_map_payload import SectionReader
from sh1de_sea_plan import _coordinates as _source_coordinates
from sh1de_output_paths import checked_output
import shcde_map_rewrite as crusader
import sh1de_archer_plan as archers

NATIVE_SHA256 = "fbcb93195fc7efca9bdac5204852efdd76f9818f59a6711750d77c9cef2831e2"
NATIVE_BYTES = 3451392
NATIVE_RELATIVE = "Stronghold Crusader Definitive Edition_Data/Plugins/x86_64/CrusaderDE.dll"
MAX_MAP_BYTES = 8 * 1024 * 1024
_loaded_once = False
_native_lifetime = []


def need(condition, message):
    if not condition:
        raise ValueError(message)


def _hash(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _pin(path, expected=None):
    path = maps.plain(path)
    before = path.lstat()
    need(path.is_file() and 0 < before.st_size <= MAX_MAP_BYTES, "Expected a bounded regular input file")
    digest = _hash(path)
    need(maps.signature(path.lstat()) == maps.signature(before), "Input changed while hashing")
    if expected is not None:
        need(type(expected) is str and len(expected)==64 and all(c in "0123456789abcdef" for c in expected), "Expected a lowercase SHA-256 pin")
        need(digest == expected, "Input differs from the admitted SHA-256")
    return {"path":str(path),"bytes":before.st_size,"sha256":digest,"signature":maps.signature(before)}


def _unchanged(pin):
    current = _pin(Path(pin["path"]), pin["sha256"])
    need(current["signature"] == pin["signature"], "Input identity or metadata changed")


def _native_pin(game_root):
    root = maps.plain(Path(game_root))
    need(root.is_dir() and (root / "Stronghold Crusader Definitive Edition.exe").is_file(), "Select the installed Crusader game directory")
    pin = _pin(root / NATIVE_RELATIVE, NATIVE_SHA256)
    need(pin["bytes"] == NATIVE_BYTES, "Unsupported native DLL size")
    return pin


def _require_active_size(active_size):
    need(type(active_size) is int and active_size in (300, 400),
         "Invasion replay supports only active sizes 300 and 400")


def _active_coordinate(x, y, *, active_size=400):
    _require_active_size(active_size)
    need(type(x) is int and type(y) is int, "Placement coordinates must be integers")
    margin = (800 - active_size) // 2
    row = y - margin
    need(0 <= row < active_size, "Placement is outside the selected active domain")
    width = 2 * min(row + 1, active_size - row)
    need(400 - width // 2 <= x < 400 + width // 2, "Placement is outside the active diamond")
    return geometry.crusader_cell_ordinal(x, y)


def validate_plan(plan, *, active_size=400):
    """Pure fail-closed validation of the current original-invasion operation shape."""
    need(isinstance(plan,dict) and plan.get("plan_available") is True and plan.get("native_replay_required") is True,
         "A qualified original placement plan is required")
    _require_active_size(active_size)
    if active_size == 300:
        need(type(plan.get("active_size")) is int and plan["active_size"] == 300, "Missing active-300 placement witness")
    operations=plan.get("native_operations")
    need(isinstance(operations,list) and 1<=len(operations)<=3, "Unsupported placement operation count")
    fields={"mapper","player","native_x","native_y","brush_size","in_game_not_editor","constructing_only","mouse_states","guarded_editor_tick_after_each"}
    for op in operations:
        need(isinstance(op,dict) and set(op)==fields, "Unsupported placement operation fields")
        need(type(op["mapper"]) is int and type(op["player"]) is int and op["player"]==1
             and type(op["brush_size"]) is int and op["brush_size"]==1, "Unsupported mapper/player/brush")
        need(op["in_game_not_editor"] is False and op["constructing_only"] is False
             and op["guarded_editor_tick_after_each"] is True
             and op["mouse_states"]==[1,2,2,3] and all(type(x) is int for x in op["mouse_states"]), "Unsupported editor action semantics")
        _active_coordinate(op["native_x"],op["native_y"], active_size=active_size)
    mappers=[x["mapper"] for x in operations]
    need(active_size != 300 or mappers == [60], "Active-300 replay supports only the player-one keep")
    need(mappers in ([60],[60,51],[60,25],[60,51,25]), "Only the audited original keep/woodcutter/wall order is supported")
    need(len(plan.get("recognized_woodcutters",[]))==mappers.count(51)
         and len(plan.get("recognized_stonewalls",[]))==mappers.count(25), "Plan diagnostics disagree with operations")
    rows=plan.get("expected_target_buildings")
    need(isinstance(rows,list) and len(rows)==9+mappers.count(51), "Unsupported expected building set")
    expected=Counter()
    for row in rows:
        need(isinstance(row,dict) and set(row)=={"type","owner","x","y"}
             and all(type(row[k]) is int for k in row) and row["owner"]==1, "Invalid expected building identity")
        _active_coordinate(row["x"],row["y"], active_size=active_size)
        expected[row["type"],row["owner"],row["x"],row["y"]]+=1
    kinds=Counter(row["type"] for row in rows)
    need(kinds==Counter({40:1,71:1,72:1,73:1,55:1,10:4,**({3:1} if 51 in mappers else {})}), "Unsupported building kinds")
    return expected


def active_buildings(data):
    """Read only the independently audited v236 identity fields, not opaque object state."""
    need(isinstance(data,bytes) and len(data)==4000*812, "Unexpected native building table length")
    rows=Counter()
    for offset in range(0,len(data),812):
        alive,kind=struct.unpack_from("<HH",data,offset+0xD0)
        need(alive in (0,2), "Unsupported native building lifecycle state")
        if alive==2:
            owner=struct.unpack_from("<H",data,offset+0xD6)[0]
            x,y=struct.unpack_from("<HH",data,offset+0xEE)
            rows[kind,owner,x,y]+=1
    return rows


def prepare_replay(*,game_root,source,expected_source_sha256,staged,expected_staged_sha256,working_dir,active_size=400,
                   defer_standing_archer=False):
    """Read/validate exact inputs only; no directory creation or native load."""
    _require_active_size(active_size)
    size_options = {"active_size": active_size} if active_size != 400 else {}
    for digest in (expected_source_sha256,expected_staged_sha256):
        need(type(digest) is str and len(digest)==64 and all(c in "0123456789abcdef" for c in digest),
             "Both admitted input SHA-256 pins are mandatory")
    native=_native_pin(game_root)
    source_pin=_pin(Path(source),expected_source_sha256)
    staged_pin=_pin(Path(staged),expected_staged_sha256)
    source=Path(source_pin["path"]);staged=Path(staged_pin["path"])
    need(source.suffix.casefold()==staged.suffix.casefold()==".map", "Only separate original invasion .map files qualify")
    objectives._require_invasion(source,source_pin["signature"])
    objectives._require_invasion(staged,staged_pin["signature"])
    geometry._target_size(staged,staged_pin["signature"], **size_options)
    with source.open("rb") as stream:
        layout=maps.inspect_stream(stream,source_pin["bytes"])
        need(layout["directory_version"]==202, "Unsupported source invasion version")
        # Source geometry is the selected raw1050 size plus fixed layer extents
        # checked by plan_placements. Its preamble is NOT the v236 target layout.
    plan=plan_placements(source, **size_options)
    need(plan["source_sha256"]==expected_source_sha256, "Source changed during plan preparation")
    expected=validate_plan(plan, **size_options)
    need(type(defer_standing_archer) is bool,"Expected the fixed Archer deferral policy")
    has_units=archers.source_has_units(source)
    need(has_units==defer_standing_archer,
         "Keep-only replay refuses source units unless the full converter explicitly owns their later Archer phases")
    deferred=None
    if defer_standing_archer:
        deferred=archers.prepare_archer(source,staged,plan,active_size=active_size)
    # Recompute the source terrain plan against the exact staged reset rather
    # than trusting a receipt or accepting an arbitrary water bypass flag.
    physical=terrain.inspect_physical_terrain(source, **size_options)
    sea=None
    river=None
    rocky=None
    if active_size == 300:
        need(physical["admitted"], "Active-300 replay requires qualified dry terrain")
        heights, _, source_signature, target_signature = geometry.prepare_heights(source, staged, active_size=300)
        visual, visual_info = terrain.prepare_terrain(source, staged, active_size=300)
        need(source_signature == source_pin["signature"] == visual_info["source_signature"]
             and target_signature == staged_pin["signature"] == visual_info["target_signature"],
             "Active-300 source or staged layers changed during preparation")
        for identity, data in {**heights, **visual}.items():
            need(data == crusader.read_section(staged, identity),
                 "Active-300 staged height/visual layers differ from the pinned source")
    elif physical["unsupported_feature_counts"]["river"]:
        river=prepare_river(source,staged)
        need(isinstance(river,RiverPlan), "A typed admitted river plan is required")
        need([op["mapper"] for op in plan["native_operations"]]==[60],
             "River replay currently requires the independently qualified sole keep composition")
        need(river.source_signature==source_pin["signature"] and river.target_signature==staged_pin["signature"],
             "River inputs changed during preparation")
    elif physical["unsupported_feature_counts"].get("impassable_bit_0x80",0):
        rocky=prepare_rocky(source,staged)
        need(isinstance(rocky,RockyPlan), "A typed admitted Rocky plan is required")
        need([op["mapper"] for op in plan["native_operations"]]==[60],
             "Rocky replay currently requires the independently qualified sole keep composition")
        need(rocky.source_signature==source_pin["signature"] and rocky.target_signature==staged_pin["signature"],
             "Rocky inputs changed during preparation")
    else:
        sea=prepare_sea(source,staged)
        if sea is not None:
            need(isinstance(sea,(SeaPlan,ConnectedSeaPlan)), "A typed admitted SEA4 plan is required")
            need([op["mapper"] for op in plan["native_operations"]]==[60],
                 "SEA4 currently requires the independently qualified sole keep composition")
            need(sea.source_signature==source_pin["signature"] and sea.target_signature==staged_pin["signature"],
                 "SEA4 inputs changed during preparation")
    need(not active_buildings(crusader.read_section(staged,4013)), "Staged target already contains active buildings")
    out=checked_output(working_dir,(Path(game_root),source,staged))
    need(not out.exists() and out.parent.is_dir(), "Use a fresh nonexistent working directory under an existing owned parent")
    for pin in (native,source_pin,staged_pin):_unchanged(pin)
    result={"native":native,"source":source_pin,"staged":staged_pin,"working_dir":out,"plan":plan,"expected":expected,"sea":sea}
    if river is not None:
        result["river"]=river
    if rocky is not None:
        result["rocky"]=rocky
    if deferred is not None:
        result["deferred_archer"]=deferred
    return result


class NativeEditor:
    """One process-lifetime editor. Caller must externally bound/retire this isolated process.

    All native writable paths are owned scratch paths. Loading/saving is limited
    to v236 custom invasions of the selected active size (400 by default).
    Never construct in the GUI/import process or reuse this module for a second native lifetime.
    """
    active_size = 400

    def __init__(self,game_root,working_dir,*,active_size=400):
        global _loaded_once
        _require_active_size(active_size)
        self.active_size = active_size
        need(os.name=="nt" and sizeof(c_void_p)==8 and sizeof(c_int16)==2 and sizeof(c_int32)==4, "Native replay requires Windows x64")
        need(not _loaded_once, "Retire the isolated process after its one native editor lifetime")
        self.pin=_native_pin(game_root)
        self.root=maps.plain(Path(working_dir))
        need(self.root.is_dir() and not any(self.root.iterdir()), "Native editor requires a fresh empty owned directory")
        self.assets=self.root/"scratch-assets";self.saves=self.root/"scratch-saves";self.drafts=self.root/"native-drafts"
        for path in (self.assets,self.saves,self.drafts):path.mkdir()
        _loaded_once=True
        _native_lifetime.append(self)
        native=Path(self.pin["path"])
        with os.add_dll_directory(str(native.parent)):
            self.library=ctypes.WinDLL(str(native),winmode=0x1100)
        self.set_path=self.bind("DLL_SetPath",c_int32,ctypes.c_char_p,c_int32,ctypes.c_char_p,c_int32,ctypes.c_char_p,c_int32)
        self.pre_init=self.bind("DLL_PreInitMap_Editor",None,c_int32,c_int32,c_int32,c_int32,c_void_p)
        self.load_map=self.bind("DLL_LoadSaveGame",c_int32,ctypes.c_char_p,c_int32,c_void_p,c_int32)
        self.save_map=self.bind("DLL_SaveSaveGame",c_int32,ctypes.c_char_p,c_int32,*(c_int32,)*7)
        self.set_mode=self.bind("DLL_SetAppMode",None,c_int32,c_int32)
        self.set_player=self.bind("DLL_SetEditorPlayer",None,c_int32)
        self.start_action=self.bind("DLL_StartMapAction",c_int32,c_int32)
        self.action=self.bind("DLL_MapAction",c_int32,*(c_int32,)*8)
        # Retain encoded buffers for the entire editor lifetime, even though the
        # qualified wrapper's native calls receive explicit byte lengths.
        self.paths=[str(x).encode("utf-16-le") for x in (self.assets,str(self.saves)+"\\",self.saves)]
        self.set_path(*(v for data in self.paths for v in (data,len(data))))

    def bind(self,name,returns,*arguments):
        function=getattr(self.library,name);function.restype=returns;function.argtypes=arguments
        return function

    def load(self,path):
        pin=_pin(Path(path));path=Path(pin["path"])
        objectives._require_invasion(path,pin["signature"])
        geometry._target_size(path,pin["signature"], active_size=self.active_size)
        reply=_GuardedBuffer(c_int32,128)
        self.pre_init(160,0,0,0,reply.pointer);reply.check()
        argument=str(path).encode("utf-16-le")
        status=int(self.load_map(argument,len(argument),reply.pointer,1));reply.check()
        need(status>0 and reply.pointer[1]==self.active_size, "Native editor refused the qualified invasion geometry")
        _unchanged(pin)
        self.set_mode(11,0);self.set_player(1)

    def save(self,name):
        need(name in ("converted.map","reopened.map"), "Unsupported worker output name")
        final=checked_output(self.root/name,())
        need(not final.exists(), "Native output already exists")
        draft_dir=self.drafts/uuid.uuid4().hex;draft_dir.mkdir()
        draft=draft_dir/name
        argument=str(draft).encode("utf-16-le")
        status=int(self.save_map(argument,len(argument),self.active_size//2,self.active_size//2,-1,-1,0,0,1))
        need(status>0 and draft.is_file(), "Native editor save failed")
        pin=_pin(draft)
        objectives._require_invasion(draft,pin["signature"])
        geometry._target_size(draft,pin["signature"], active_size=self.active_size)
        # Publish only the completed native file and atomically refuse a racing
        # existing output. The caller owns every draft, including failed ones.
        os.link(draft,final)
        retained=False
        try:
            draft.unlink();draft_dir.rmdir()
        except OSError:
            retained=True
        return {"path":str(final),"bytes":pin["bytes"],"sha256":pin["sha256"],"draft_retained":retained}


_TICK_ORDER = ('data', 'radarMap', 'flattenedLandscape', 'mouseOverX', 'mouseOverY', 'shiftPressed', 'ctrlPressed', 'altPressed', 'retData', 'paused', 'ambientSoundChannel1', 'ambientSoundChannel2', 'speechSoundChannel1', 'speechSoundChannel2', 'musicPlaying', 'musicAboutToLoop', 'binkPlaying', 'screenCentrePosX', 'screenCentrePosY', 'screenTilesWide', 'screenTilesHigh', 'radarMapWidth', 'radarMapHeight', 'radarZoom', 'screenZoom', 'SH1RtsControls', 'troopMoveMode', 'screenCentreTileX', 'screenCentreTileY', 'choreBuffer', 'selectedChimpsBuffer', 'mpFrameSkip', 'buildingOverDepth', 'troopOverdepth', 'scrBoundsLeft', 'scrBoundsRight', 'scrBoundsTop', 'scrBoundsBottom')
_POINTER_TYPES = {"data": POINTER(c_int16),"radarMap": POINTER(c_uint8),"retData": POINTER(c_uint8),"choreBuffer": POINTER(c_uint8),"selectedChimpsBuffer": POINTER(c_int32)}
_TICK_SPEC = dict(memory=14700000,radar=800*800*4,selected=20000,game_center=(400,400),order=_TICK_ORDER,return_field_extent=2836)

class _GuardedBuffer:
    """Fixed native payload plus checked canaries; not OS guard pages."""
    GUARD = 32

    def __init__(self, kind, count):
        need(kind in (c_int16, c_int32, c_uint8) and type(count) is int and 0 < count <= 14700000, "Invalid fixed native buffer")
        self.count = count
        self.storage = (kind * (count + 2 * self.GUARD))()
        for index in range(self.GUARD):
            self.storage[index] = 0x35
            self.storage[self.GUARD + count + index] = 0x6A
        self.pointer = cast(byref(self.storage, self.GUARD * sizeof(kind)), POINTER(kind))

    def check(self):
        need(all(self.storage[i] == 0x35 for i in range(self.GUARD)), "Native buffer prefix changed")
        end = self.GUARD + self.count
        need(all(self.storage[end + i] == 0x6A for i in range(self.GUARD)), "Native buffer suffix changed")


def _river_tick_limit(river=None):
    # The original limit stays unchanged. Only the typed three-cell river needs
    # 1 settle + 12 focused water ticks + 4 keep ticks + 1 focused reopen.
    if river is None:
        return 13
    need(isinstance(river,RiverPlan) and len(river.target_cells) in (1,3),
         "Only a typed bounded river plan can select its tick budget")
    return 18 if len(river.target_cells)==3 else 13


def _focus300(focus):
    """Pure existing North-camera operands shared by legacy preflight and ticks."""
    _active_coordinate(*focus,active_size=300)
    a,b=focus[0]-250,focus[1]-250
    diagonal=a+b-150
    signed_half=diagonal//2 if diagonal>=0 else -((-diagonal)//2)
    north=300-diagonal
    tile_x=a-signed_half+north//2-1
    tile_y=north+150-tile_x-2
    row,col=449-tile_x-tile_y,(tile_x-tile_y+150)//2
    need(1<=row<=300 and 1<=col<150,"Active-300 focus is outside the witnessed interior")
    return dict(screenCentrePosX=2*col,screenCentrePosY=300-row,
        scrBoundsLeft=max(1,col-6),scrBoundsRight=min(150,col+6),
        scrBoundsTop=max(1,row-17),scrBoundsBottom=min(300,row+70))


class _Ticks:
    def __init__(self, editor, *, river=None, active_size=400):
        _require_active_size(active_size)
        need(active_size != 300 or river is None, "River replay is not qualified on active-300 maps")
        self.active_size = active_size
        self.tick_limit = _river_tick_limit(river)
        self.time_limit = 25
        self.spec = _TICK_SPEC
        self.buffers = {
            "data": _GuardedBuffer(c_int16, self.spec["memory"]),
            "radarMap": _GuardedBuffer(c_uint8, self.spec["radar"]),
            "choreBuffer": _GuardedBuffer(c_uint8, 1000000),
            "selectedChimpsBuffer": _GuardedBuffer(c_int32, self.spec["selected"]),
            # Saved explicit field extents are 2548/2836. A 4096-byte ceiling
            # leaves headroom; this is not a runtime Marshal.SizeOf assertion.
            "retData": _GuardedBuffer(c_uint8, 4096),
        }
        need(len(_TICK_ORDER) == 38, "Tick declaration cardinality drift")
        self.call = editor.bind("DLL_RunTick", c_int32,
                               *(_POINTER_TYPES.get(name, c_int32) for name in self.spec["order"]))
        self.log = []
        self.started = time.monotonic()

    def run(self, label, *, focus=None, unit_view=False):
        need(type(unit_view) is bool and (not unit_view or (focus is not None and self.active_size==400)),
             "Unit views require the fixed active400 focused camera")
        need(len(self.log) < self.tick_limit and time.monotonic() - self.started < getattr(self,"time_limit",25), "Diagnostic tick budget exceeded")
        for buffer in self.buffers.values():
            buffer.check()
        values = {name: 0 for name in self.spec["order"]}
        values.update({name: buffer.pointer for name, buffer in self.buffers.items()})
        values.update(
            mouseOverX=-1, mouseOverY=-1, paused=0,
            # Deliberate fixed North/midpoint camera diagnostic, not a Unity
            # camera readback. Screen and game centers are DIFFERENT spaces.
            screenCentrePosX=200, screenCentrePosY=199,
            screenTilesWide=10, screenTilesHigh=30,
            radarMapWidth=124, radarMapHeight=124, radarZoom=1, screenZoom=1,
            screenCentreTileX=self.spec["game_center"][0],
            screenCentreTileY=self.spec["game_center"][1],
            buildingOverDepth=-49, troopOverdepth=0,
        )
        if len(self.spec["order"]) == 38:
            # N400, North, game400/400 -> local199/199 -> row201/column100.
            # Saved zero-motion PreCalc bounds at target/current zoom1:
            # col +/- W/2 +/-1; row-H/2-2 .. row+H/2+4+51.
            values.update(scrBoundsLeft=94, scrBoundsRight=106,
                          scrBoundsTop=184, scrBoundsBottom=271)
        if focus is not None:
            need(isinstance(focus,tuple) and len(focus)==2, "Expected one typed SEA4 focus coordinate")
            _active_coordinate(*focus, active_size=self.active_size)
            # Exact focused North-camera operands from the matched SEA4 native
            # controls. The ordinary placement path above remains unchanged.
            a,b=focus[0]-200,focus[1]-200
            diagonal=a+b-200
            q,t=a-diagonal//2,400-diagonal
            tile_x=q+t//2-1
            tile_y=t+200-(tile_x+1)-1
            row,col=599-tile_x-tile_y,(tile_x-tile_y+200)//2
            values.update(mouseOverX=focus[0],mouseOverY=focus[1],
                          screenCentrePosX=2*col,screenCentrePosY=400-row,
                          screenCentreTileX=focus[0],screenCentreTileY=focus[1],
                          scrBoundsLeft=max(1,col-6),scrBoundsRight=min(400,col+6),
                          scrBoundsTop=max(1,row-17),scrBoundsBottom=min(400,row+70))
        if self.active_size == 300:
            need(focus is not None, "Active-300 ticks require the admitted keep focus")
            # The measured active300 camera uses truncation toward zero. The
            # existing active400 operand calculation above is deliberately kept.
            values.update(_focus300(focus))
        if unit_view:
            # Stock Archer controls used an off-map cursor independently of
            # their focused camera. Do not let hover change the unit view.
            values.update(mouseOverX=-1,mouseOverY=-1)
        need(set(values) == set(self.spec["order"]), "Unexpected tick operand")
        count = int(self.call(*(values[name] for name in self.spec["order"])))
        for buffer in self.buffers.values():
            buffer.check()
        # Saved wrappers store this result as numTiles. Zero is legitimate.
        # This broad allocation bound is NOT a decoded render-record proof.
        need(0 <= count <= self.spec["memory"], "Native numTiles outside backing allocation bound")
        self.log.append(dict(label=label, numTiles=count, canaries=True,
                             returnPrefixHex=string_at(self.buffers["retData"].pointer, 32).hex()))
        if focus is not None:
            self.log[-1]["focus"]=list(focus)
        return count


def check_saved_ground(staged, saved, reloaded, walls=(), sea=None, *, river=None, active_size=400):
    _require_active_size(active_size)
    need(active_size != 300 or (not walls and sea is None and river is None), "Active-300 ground replay supports only a dry keep")
    need(river is None or isinstance(river,RiverPlan), "A typed river ground plan is required")
    need(sea is None or river is None, "Mixed sea/river ground replay is not qualified")
    before = crusader.read_section(staged, 3005)
    canonical = crusader.read_section(saved, 3005)
    defaults = crusader.read_section(staged, 3045)
    saved_defaults=crusader.read_section(saved,3045)
    reopened_defaults=crusader.read_section(reloaded,3045)
    need(all(len(data) == geometry.TARGET_CELLS for data in
             (before, canonical, defaults, saved_defaults, reopened_defaults)),
         "Native height/default layer extent differs")
    sea_cells=set()
    if sea is None:
        need(saved_defaults==defaults==reopened_defaults,
             "Native placement or reopen changed the prepared default height")
    else:
        sea_cells={sea.target_ordinal} if isinstance(sea,SeaPlan) else {cell[2] for cell in sea.target_cells}
        need(all(len(data)==geometry.TARGET_CELLS for data in (before,canonical,defaults,saved_defaults,reopened_defaults)),
             "SEA4 height/default layer extent differs")
        need(all((before[index],canonical[index],defaults[index],saved_defaults[index])==(8,0,8,0) for index in sea_cells),
             "SEA4 did not restore the exact staged height/default center")
        need(saved_defaults==reopened_defaults and all(a==b for i,(a,b) in enumerate(zip(defaults,saved_defaults)) if i not in sea_cells),
             "Native SEA4 changed default heights outside its centers or on reopening")
    river_cells=set()
    if river is not None:
        river_cells={cell[2] for cell in river.target_cells}
        need(all(len(data)==geometry.TARGET_CELLS for data in (before,canonical,defaults,saved_defaults,reopened_defaults)),
             "River height/default layer extent differs")
        need(all((before[index],canonical[index],defaults[index],saved_defaults[index])==(8,0,8,8) for index in river_cells),
             "River did not restore the exact staged current-height center while retaining default8")
    need(canonical == crusader.read_section(reloaded, 3005), "Fresh editor reopen changed native heights")
    perimeter = set()
    margin = (800 - active_size) // 2
    for local_row in range(active_size):
        row = margin + local_row
        active_width = 2 * min(local_row + 1, active_size - local_row)
        start = geometry.crusader_cell_ordinal(400 - active_width // 2, row)
        perimeter.update((start, start + 1, start + active_width - 2, start + active_width - 1))
    wall_cells = {geometry.crusader_cell_ordinal(wall["x"] + 200, wall["y"] + 200) for wall in walls}
    need(all((before[index], canonical[index], defaults[index]) == (8, 98, 8) for index in wall_cells),
         "Isolated stonewall did not build from the qualified base height")
    changes = [index for index, (source, target) in enumerate(zip(before, canonical))
               if source != target and index not in wall_cells and index not in sea_cells and index not in river_cells]
    need(all(index in perimeter and before[index] == 0 and canonical[index] == (8 if active_size == 300 else defaults[index]) for index in changes),
         "Native placement or save changed heights beyond the witnessed perimeter normalization")
    if active_size == 300:
        need(set(changes) == perimeter and len(perimeter) == 1196, "Active-300 native perimeter normalization is incomplete")
    return len(changes)


def check_placement_layers(path, plan):
    if not plan["recognized_woodcutters"] and not plan["recognized_stonewalls"]:
        return
    layers = {section: crusader.read_section(path, section) for section in (3003, 3006, 3012, 3043)}
    for wall in plan["recognized_stonewalls"]:
        index = geometry.crusader_cell_ordinal(wall["x"] + 200, wall["y"] + 200)
        flags = struct.unpack_from("<I", layers[3003], index * 4)[0]
        building_index = struct.unpack_from("<H", layers[3012], index * 2)[0]
        need((flags, layers[3006][index], building_index, layers[3043][index]) == (0x100, 90, 0, 0),
             "Native stonewall did not retain the matched logic, material and owner")
    records = crusader.read_section(path, 4013)
    for wood in plan["recognized_woodcutters"]:
        x, y = wood["x"] + 200, wood["y"] + 200
        structure_slots = []
        for index in range(4000):
            start = index * 812
            alive, kind = struct.unpack_from("<HH", records, start + 0xD0)
            coordinates = struct.unpack_from("<HH", records, start + 0xEE)
            if (alive, kind, coordinates) == (2, 3, (x, y)):
                structure_slots.append(index)
        need(len(structure_slots) == 1, "Missing native woodcutter record")
        footprint = {geometry.crusader_cell_ordinal(x + dx, y + dy) for dx in range(3) for dy in range(3)}
        observed = {index for index, (slot,) in enumerate(struct.iter_unpack("<H", layers[3012]))
                    if slot == structure_slots[0]}
        flags_matched = all(struct.unpack_from("<I", layers[3003], index * 4)[0] == 0x8400
                            for index in footprint)
        need(observed == footprint and flags_matched,
             "Native woodcutter does not have the matched 3Ã—3 occupied-land footprint")


def _apply_sea(editor,ticks,sea):
    if sea is None:
        return []
    if isinstance(sea,ConnectedSeaPlan):
        # Qualified batching retains every complete stroke, but defers the tick
        # until the bounded measured component ends. Singleton cadence below is
        # deliberately unchanged.
        editor.set_player(1)
        actions=[]
        for x,y,ordinal in sea.target_cells:
            _active_coordinate(x,y)
            need(int(editor.start_action(4))==4, "Native connected SEA4 mapper did not start")
            for state in (1,2,2,3):
                value=int(editor.action(4,x,y,1,1,0,0,state))
                actions.append({"mapper":4,"state":state,"result":value,"native_x":x,"native_y":y})
        ticks.run("sea4-connected-commit",focus=sea.target_cells[-1][:2])
        return actions
    need(isinstance(sea,SeaPlan), "A typed isolated SEA4 plan is required")
    focus=(sea.target_x,sea.target_y)
    _active_coordinate(*focus)
    editor.set_player(1)
    need(int(editor.start_action(4))==4, "Native SEA4 mapper did not start")
    actions=[]
    for index,state in enumerate((1,2,2,3)):
        value=int(editor.action(4,*focus,1,1,0,0,state))
        actions.append({"mapper":4,"state":state,"result":value})
        ticks.run(f"sea4-{index}",focus=focus)
    return actions


def _apply_river(editor,ticks,river):
    if river is None:
        return []
    need(isinstance(river,RiverPlan), "A typed admitted river plan is required")
    editor.set_player(1)
    actions=[]
    for cell_number,(x,y,ordinal) in enumerate(river.target_cells):
        focus=(x,y)
        _active_coordinate(*focus)
        need(int(editor.start_action(14))==14, "Native river mapper did not start")
        for index,state in enumerate((1,2,2,3)):
            value=int(editor.action(14,x,y,1,1,0,0,state))
            actions.append({"mapper":14,"state":state,"result":value,"native_x":x,"native_y":y})
            # Unlike the independently qualified sea batch, river retains one
            # focused tick after EACH action, exactly as its native controls.
            ticks.run(f"river14-{cell_number}-{index}",focus=focus)
    return actions


def check_rocky_placement(source, staged, path, placement_plan):
    """Bind the sole keep's full footprint to source semantic identities.

    Record slots may differ across games. No opaque building bytes are copied
    or required equal. Source plan/provenance must already be freshly bound;
    this checker verifies both complete reference arrays, all active identities,
    and unchanged objective/visual/default/organism/object payloads per output.
    Rocky stencil/occupancy and the existing ground check remain independent.
    """
    source=maps.plain(Path(source))
    signature=tuple(placement_plan["source_signature"])
    need(maps.signature(source.lstat())==signature, "Rocky footprint source changed")
    slots={row["record_index"]:(row["type"],row["owner"],row["x"]+200,row["y"]+200)
           for row in placement_plan["active_buildings"]}
    with SectionReader(source,max_output_bytes=geometry.SOURCE_CELLS*2) as reader:
        value=reader.read(1012)
        need(value.crc_verified and len(value.data)==geometry.SOURCE_CELLS*2,
             "Rocky source footprint needs CRC and exact extent")
        references=value.data
    expected={}
    for at,(slot,) in enumerate(struct.iter_unpack("<H",references)):
        if slot:
            need(slot in slots, "Rocky source has an orphan building reference")
            x,y=_source_coordinates(at)
            expected[geometry.crusader_cell_ordinal(x+200,y+200)]=slots[slot]
    records=crusader.read_section(path,4013)
    need(active_buildings(records)==validate_plan(placement_plan), "Rocky saved building identities differ")
    target_slots={}
    for slot in range(4000):
        at=slot*812
        alive,kind=struct.unpack_from("<HH",records,at+0xD0)
        if alive==2:
            owner=struct.unpack_from("<H",records,at+0xD6)[0]
            x,y=struct.unpack_from("<HH",records,at+0xEE)
            target_slots[slot]=(kind,owner,x,y)
    references,info=crusader.read_section(path,3012,max_section_bytes=geometry.TARGET_CELLS*2,with_info=True)
    need(info["crc_verified"] and len(references)==geometry.TARGET_CELLS*2,
         "Rocky target footprint needs CRC and exact extent")
    actual={}
    for at,(slot,) in enumerate(struct.iter_unpack("<H",references)):
        if slot:
            need(slot in target_slots, "Rocky target has an orphan building reference")
            actual[at]=target_slots[slot]
    need(actual==expected, "Rocky keep footprint differs from the translated source")
    for identity in (1056,1057,1058,1062,1063,3037,3045,3004,3015):
        need(crusader.read_section(path,identity)==crusader.read_section(staged,identity),
             "Rocky replay changed a prepared objective/visual/default/occupancy/object layer")
    need(maps.signature(source.lstat())==signature, "Rocky footprint source changed during verification")
    return len(expected)


def _apply_rocky(editor,ticks,rocky):
    need(isinstance(rocky,RockyPlan), "A typed admitted Rocky plan is required")
    x,y,_=rocky.target_cells[0]
    _active_coordinate(x,y)
    editor.set_player(1)
    need(int(editor.start_action(10))==10, "Native rocky mapper did not start")
    actions=[]
    for index,state in enumerate((1,2,2,3)):
        value=int(editor.action(10,x,y,1,1,0,0,state))
        actions.append({"mapper":10,"state":state,"result":value,"native_x":x,"native_y":y})
        ticks.run(f"rocky10-{index}",focus=(x,y))
    return actions


def _apply_operations(editor,ticks,plan,*,active_size=400):
    actions=[]
    for op in plan["native_operations"]:
        mapper=op["mapper"];editor.set_player(op["player"])
        need(int(editor.start_action(mapper))==mapper, "Native mapper did not start")
        for index,state in enumerate(op["mouse_states"]):
            value=int(editor.action(mapper,op["native_x"],op["native_y"],1,op["player"],0,0,state))
            # The qualified editor returns -1 even for successful strokes;
            # this is not a status code. Saved semantic readback decides.
            actions.append({"mapper":mapper,"state":state,"result":value})
            if active_size == 300:
                ticks.run(f"place-{mapper}-{index}", focus=(op["native_x"], op["native_y"]))
            else:
                ticks.run(f"place-{mapper}-{index}")
    return actions


@contextmanager
def _isolated_working_directory(path):
    previous=Path.cwd()
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    kernel.SetErrorMode.argtypes=(ctypes.c_uint,);kernel.SetErrorMode.restype=ctypes.c_uint
    old_mode=kernel.SetErrorMode(0x0001|0x0002|0x8000)
    try:
        os.chdir(path)
        yield
    finally:
        os.chdir(previous)
        kernel.SetErrorMode(old_mode)


def _require_windows_x64():
    need(os.name=="nt" and sizeof(c_void_p)==8, "Native replay requires an isolated Windows x64 worker")


def replay_staged_invasion(*,game_root,source,expected_source_sha256,staged,expected_staged_sha256,working_dir,active_size=400,
                           defer_standing_archer=False):
    """Replay exact admitted files in one caller-owned isolated process.

    Hashes come from the existing stage receipt. working_dir must not exist and
    must be outside game/source/staged paths. Success produces converted.map and
    reopened.map, never overwriting a file. Failure artifacts remain for the owner.
    No native call can be timed out safely in-process: the owner must assign OS
    memory/CPU/deadline containment before this call and retire the process after it.
    """
    _require_active_size(active_size)
    need(type(defer_standing_archer) is bool,"Expected the fixed Archer deferral policy")
    size_options = {"active_size": active_size} if active_size != 400 else {}
    _require_windows_x64()
    game_root=maps.plain(Path(game_root))
    prepared=prepare_replay(game_root=game_root,source=source,expected_source_sha256=expected_source_sha256,
        staged=staged,expected_staged_sha256=expected_staged_sha256,working_dir=working_dir,
        **size_options,**({"defer_standing_archer":True} if defer_standing_archer else {}))
    out=prepared["working_dir"];out.mkdir()
    staged=Path(prepared["staged"]["path"]);plan=prepared["plan"];sea=prepared["sea"];river=prepared.get("river")
    rocky=prepared.get("rocky")
    need(sum(value is not None for value in (sea,river,rocky))<=1, "Mixed terrain replay is not qualified")
    with _isolated_working_directory(out):
        editor=NativeEditor(game_root,out, **size_options)
        editor.load(staged);editor.set_mode(14,10)
        ticks=_Ticks(editor,river=river) if river is not None else _Ticks(editor, **size_options)
        _native_lifetime.append(ticks)
        focus_options = {}
        if active_size == 300:
            keep = plan["native_operations"][0]
            focus_options["focus"] = (keep["native_x"], keep["native_y"])
        ticks.run("settle-staged-invasion", **focus_options)
        actions=_apply_sea(editor,ticks,sea)
        if river is not None:
            actions.extend(_apply_river(editor,ticks,river))
        if rocky is not None:
            actions.extend(_apply_rocky(editor,ticks,rocky))
        actions.extend(_apply_operations(editor,ticks,plan, **size_options))
        saved=editor.save("converted.map");saved_path=Path(saved["path"])
        need(active_buildings(crusader.read_section(saved_path,4013))==prepared["expected"], "Native building identities differ from the admitted plan")
        editor.load(saved_path)
        if sea is not None:
            editor.set_mode(14,10)
            ticks.run("reopen-sea4",focus=(sea.target_x,sea.target_y) if isinstance(sea,SeaPlan) else sea.target_cells[-1][:2])
        if river is not None:
            editor.set_mode(14,10)
            ticks.run("reopen-river14",focus=river.target_cells[-1][:2])
        if rocky is not None:
            editor.set_mode(14,10)
            ticks.run("reopen-rocky10",focus=rocky.target_cells[0][:2])
        if active_size == 300:
            editor.set_mode(14,10)
            ticks.run("reopen-active300", **focus_options)
        reopened=editor.save("reopened.map");reopened_path=Path(reopened["path"])
        need(active_buildings(crusader.read_section(reopened_path,4013))==prepared["expected"], "Native reopen changed building identities")
        for identity in (1056,1057,1058,1062,1063,3037):
            data=crusader.read_section(staged,identity)
            need(data==crusader.read_section(saved_path,identity)==crusader.read_section(reopened_path,identity), "Native replay changed staged gold/objective/visual data")
        if river is not None:
            normalized=check_saved_ground(staged,saved_path,reopened_path,plan["recognized_stonewalls"],river=river)
        else:
            normalized=check_saved_ground(staged,saved_path,reopened_path,plan["recognized_stonewalls"],sea, **size_options)
        for path in (saved_path,reopened_path):
            check_placement_layers(path,plan)
            if active_size == 300:
                check_keep_platform300(path, plan)
            if sea is not None:
                check_sea_profile(path,sea)
            if river is not None:
                check_river_profile(path,river)
            if rocky is not None:
                check_rocky_profile(path,rocky)
                check_rocky_placement(source,staged,path,plan)
        for pin in (prepared["native"],prepared["source"],prepared["staged"]):_unchanged(pin)
    result={"native_replay_verified":True,"gameplay_verified":False,"rendering_verified":False,
        "full_conversion_verified":False,"requires_process_retirement":True,
        "source_sha256":expected_source_sha256,"staged_sha256":expected_staged_sha256,
        "native_sha256":NATIVE_SHA256,"converted":saved,"reopened":reopened,
        "verified_buildings":sum(prepared["expected"].values()),"normalized_perimeter_cells":normalized,
        "recognized_woodcutters":len(plan["recognized_woodcutters"]),"recognized_stonewalls":len(plan["recognized_stonewalls"]),
        "recognized_sea_cells":len(sea.target_cells) if isinstance(sea,ConnectedSeaPlan) else int(sea is not None),
        "verified_sea_neighborhoods":len(sea.target_cells) if isinstance(sea,ConnectedSeaPlan) else int(sea is not None),
        "sea_replay":sea.as_dict() if sea is not None else None,
        "ticks":ticks.log,"actions":actions,"inputs_unchanged":True,
        "result_file":str(out/"replay-result.json")}
    if active_size == 300:
        result.update(active_size=300, verified_keep_platform_cells=25,
                      keep_platform_observations=plan["keep_platform_observations"])
    if river is not None:
        result.update(recognized_river_cells=len(river.target_cells),verified_river_neighborhoods=len(river.target_cells),
                      river_replay=river.as_dict())
    if rocky is not None:
        result.update(recognized_rocky_cells=1,verified_rocky_neighborhoods=1,rocky_replay=rocky.as_dict())
    if defer_standing_archer:
        need(isinstance(prepared.get("deferred_archer"),archers.StandingArcherPlan),"Missing typed deferred Archer plan")
        result.update(standing_archer_deferred=True,units_replayed=False)
    # A dedicated fresh receipt avoids parsing native stdout as JSON. The outer
    # controller must accept only this complete success record and rehash outputs.
    draft=out/(".result-"+uuid.uuid4().hex+".tmp")
    encoded=(json.dumps(result,indent=2)+"\n").encode("utf8")
    with draft.open("xb") as stream:
        stream.write(encoded);stream.flush();os.fsync(stream.fileno())
    os.link(draft,out/"replay-result.json")
    try:
        draft.unlink()
    except OSError:
        pass  # Owned redundant receipt; success publication already completed.
    return result


def replay_standing_archer(*,game_root,source,expected_source_sha256,staged,expected_staged_sha256,
                           working_dir,step,active_size=400):
    """One fixed placement or independent fresh-view lifetime after keep replay.

    Separate externally contained CLI children preserve the measured stock
    cadence: settled full keep -> one release/save -> first borrowed unit tick;
    then a fresh native lifetime loads that save without any creation action.
    Camera updates are deltas, so no same-context camera switch is a snapshot.
    The parent waits for both children and verifies their bytes before publishing.
    """
    _require_windows_x64()
    need(type(active_size) is int and active_size==400 and step in ("place","reopen"),
         "Only the explicit active400 standing-Archer steps qualify")
    native=_native_pin(game_root)
    source_pin=_pin(Path(source),expected_source_sha256)
    base_pin=_pin(Path(staged),expected_staged_sha256)
    source=Path(source_pin["path"]);base=Path(base_pin["path"])
    need(source.suffix.casefold()==base.suffix.casefold()==".map","Archer replay requires separate map files")
    objectives._require_invasion(base,base_pin["signature"])
    geometry._target_size(base,base_pin["signature"])
    buildings=plan_placements(source)
    expected=validate_plan(buildings)
    unit=archers.qualify_source_role(source,buildings)
    need(unit.source_sha256==expected_source_sha256 and unit.source_signature==source_pin["signature"],
         "Archer source changed during preparation")
    need(active_buildings(crusader.read_section(base,4013))==expected,"Archer input lacks the exact source-derived keep")
    archers.check_surface(base,unit)
    if step=="place":
        archers.require_empty_target_units(base)
    else:
        archers.check_target_index(base,unit)
    protected={key:crusader.read_section(base,key,max_section_bytes=geometry.TARGET_CELLS*2)
               for key in (1056,1057,1058,1062,1063,3005,3045,3037,3012)}
    out=checked_output(working_dir,(Path(game_root),source,base))
    need(not out.exists() and out.parent.is_dir(),"Use a fresh owned Archer context")
    for pin in (native,source_pin,base_pin):_unchanged(pin)
    out.mkdir()
    operation=unit.native_operation(); xy=(unit.target_x,unit.target_y)
    actions=[]
    with _isolated_working_directory(out):
        editor=NativeEditor(game_root,out)
        editor.load(base);editor.set_mode(14,10);editor.set_player(1)
        ticks=_Ticks(editor);_native_lifetime.append(ticks)
        if step=="place":
            # These two baseline ticks match the stock author control. Serialized
            # table checks above prove absence; empty deltas are not that proof.
            ticks.run("archer-baseline-0",focus=xy,unit_view=True)
            ticks.run("archer-baseline-1",focus=xy,unit_view=True)
            started=int(editor.start_action(270))
            need(started>=0,"Native stock Archer mapper selection refused")
            arguments=[270,*xy,0,1,0,0,3]
            raw=int(editor.action(*arguments))
            actions.append({"arguments":arguments,"start_result":started,"raw_result":raw,
                            "raw_result_is_success_proof":False})
            saved=editor.save("converted.map")
            count=ticks.run("archer-first-post-create",focus=xy,unit_view=True)
        else:
            # Copy the first native view before another RunTick borrows this data.
            count=ticks.run("archer-first-fresh-view",focus=xy,unit_view=True)
        observation=archers.copy_native_archer(ticks.buffers["data"].pointer,count,ticks.spec["memory"],unit)
        if step=="reopen":
            saved=editor.save("reopened.map")
        path=Path(saved["path"])
        archers.check_target_index(path,unit)
        need(active_buildings(crusader.read_section(path,4013))==expected,"Archer replay changed keep identities")
        for key,data in protected.items():
            need(crusader.read_section(path,key,max_section_bytes=geometry.TARGET_CELLS*2)==data,
                 "Archer replay changed prepared settings/objectives/static placement layers")
        for pin in (native,source_pin,base_pin):_unchanged(pin)
    result={"schema":"standing-archer-native-replay/1","step":step,"native_replay_verified":True,
            "archer_editor_view_verified":True,"producer_pid":os.getpid(),"source_sha256":expected_source_sha256,
            "input_sha256":expected_staged_sha256,"native_sha256":NATIVE_SHA256,
            "archer_plan":unit.as_dict(),"saved":saved,"actions":actions,"observation":observation,
            "ticks":ticks.log,"verified_buildings":sum(expected.values()),"inputs_unchanged":True,
            "requires_process_retirement":True,"gameplay_verified":False,"rendering_verified":False,
            "full_conversion_verified":False}
    encoded=(json.dumps(result,indent=2)+"\n").encode("utf8")
    need(len(encoded)<=64*1024,"Archer receipt exceeds its fixed bound")
    with (out/"archer-result.json").open("xb") as stream:
        stream.write(encoded);stream.flush();os.fsync(stream.fileno())
    return result


def replay_legacy_numeric_close(*,game_root,source,expected_source_sha256,staged,expected_staged_sha256,
                                working_dir,active_size=400):
    """One isolated native close for an explicit partial legacy numeric stage.

    This is not invasion replay or source admission. The caller must use the
    source-derived numeric planner, hold the original/template signatures, own
    the fixed three-close initial and two-close later sequence, and validate
    each stable pair before any further composition. A receipt here proves one
    bounded close only. No entity, scenario, physical-feature or effect mapping
    is implied. Existing default v202 replay remains a separate dispatch.
    """
    import sh1de_legacy_numeric as numeric
    _require_windows_x64()
    need(type(active_size) is int and active_size==300, "Legacy numeric close requires explicit active300")
    game_root=maps.plain(Path(game_root))
    native_pin=_native_pin(game_root)
    source_pin=_pin(Path(source),expected_source_sha256)
    staged_pin=_pin(Path(staged),expected_staged_sha256)
    source=Path(source_pin["path"]);staged=Path(staged_pin["path"])
    need(source.suffix.casefold()==staged.suffix.casefold()==".map", "Numeric inputs must be .map files")
    _,_,_,_,role=geometry._legacy_source_heights(source,300,source_pin["signature"])
    need(role==(3,1), "Legacy numeric source requires measured original201 invasion role")
    objectives._require_invasion(staged,staged_pin["signature"])
    numeric._read_fields(staged)
    out=checked_output(working_dir,(game_root,source,staged))
    need(not out.exists() and out.parent.is_dir(), "Use a fresh numeric working directory under an owned parent")
    for pin in (native_pin,source_pin,staged_pin):_unchanged(pin)
    out.mkdir()
    with _isolated_working_directory(out):
        editor=NativeEditor(game_root,out,active_size=300)
        editor.load(staged);editor.set_mode(14,10)
        ticks=_Ticks(editor,active_size=300);_native_lifetime.append(ticks)
        # The four measured active300 North-camera operands are fixed numeric
        # initialization, not source-map IDs or an arbitrary camera scheduler.
        for number,focus in enumerate(((373,433),(402,400),(418,379),(435,418)),1):
            ticks.run("legacy-numeric-"+str(number),focus=focus)
        saved=editor.save("converted.map");saved_path=Path(saved["path"])
        numeric._read_fields(saved_path)
        need(numeric._protected(staged)==numeric._protected(saved_path), "Numeric close changed protected containers")
        for pin in (native_pin,source_pin,staged_pin):_unchanged(pin)
    result={"numeric_close_verified":True,"native_replay_verified":False,"full_conversion_verified":False,
        "source_profile":numeric.PROFILE,"source_sha256":expected_source_sha256,
        "staged_sha256":expected_staged_sha256,"native_sha256":NATIVE_SHA256,
        "converted":saved,"active_size":300,"ticks":ticks.log,"brush_calls":0,
        "path_or_refresh_calls":0,"requires_process_retirement":True,
        "gameplay_verified":False,"rendering_verified":False,"inputs_unchanged":True}
    draft=out/(".numeric-result-"+uuid.uuid4().hex+".tmp")
    encoded=(json.dumps(result,indent=2)+"\n").encode("utf8")
    with draft.open("xb") as stream:
        stream.write(encoded);stream.flush();os.fsync(stream.fileno())
    os.link(draft,out/"numeric-result.json")
    try:
        draft.unlink()
    except OSError:
        pass
    return result


class _LegacyRiverTicks(_Ticks):
    """Only the explicit immutable legacy plan selects a larger count ceiling.

    The existing count/clock/canary checks are inherited without resets. Only
    this typed role selects22450/40 maximum; normal13/18-call paths stay25s.
    """
    def __init__(self,editor,plan):
        import sh1de_legacy_river as legacy
        need(isinstance(plan,legacy.LegacyRiverPlan) and 0<len(plan.target_cells)<=legacy.MAX_CENTERS
             and plan.tick_limit==4*len(plan.target_cells)+2 and plan.tick_limit<=22450,
             "A bounded immutable legacy River plan is required before native buffers")
        super().__init__(editor,active_size=300)
        self.tick_limit=plan.tick_limit
        self.time_limit=40


def _current_worker_identity():
    """Actual current Windows process identity; called only inside explicit worker."""
    from ctypes.wintypes import FILETIME
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    kernel.GetCurrentProcess.argtypes=();kernel.GetCurrentProcess.restype=c_void_p
    kernel.GetProcessTimes.argtypes=(c_void_p,POINTER(FILETIME),POINTER(FILETIME),POINTER(FILETIME),POINTER(FILETIME))
    kernel.GetProcessTimes.restype=c_int32
    created,exited,kernel_time,user_time=FILETIME(),FILETIME(),FILETIME(),FILETIME()
    need(bool(kernel.GetProcessTimes(kernel.GetCurrentProcess(),byref(created),byref(exited),byref(kernel_time),byref(user_time))),
         "Cannot read actual native worker process identity")
    return {"pid":os.getpid(),"creationFileTime":(int(created.dwHighDateTime)<<32)|int(created.dwLowDateTime)}


def _apply_legacy_river_stock(editor,ticks,plan):
    """Actual mapper14 and four-state cadence; no field or derived-data writer."""
    import sh1de_legacy_river as legacy
    need(isinstance(plan,legacy.LegacyRiverPlan) and len(plan.target_cells)<=legacy.MAX_CENTERS,
         "A bounded legacy River plan is required")
    editor.set_player(1)
    first=plan.target_cells[0][:2]
    for number in (1,2):ticks.run("river300-initial-"+str(number),focus=first)
    actions=selections=negative=0; digest=hashlib.sha256()
    for number,(x,y,ordinal) in enumerate(plan.target_cells,1):
        need(int(editor.start_action(14))==14,"Native legacy River mapper did not start")
        selections+=1
        for index,state in enumerate((1,2,2,3)):
            result=int(editor.action(14,x,y,1,1,0,0,state))
            # The observed -1 is legitimate, not a success/failure boolean.
            digest.update(struct.pack("<6i",14,x,y,state,result,1))
            actions+=1;negative+=result<0
            ticks.run("river300-"+str(number)+"-"+str(index),focus=(x,y))
    need(len(ticks.log)==plan.tick_limit,"Legacy River tick count differs")
    return {"action_count":actions,"select_count":selections,"negative_action_returns":negative,
            "action_identity_sha256":digest.hexdigest()}


def replay_legacy_river(*,game_root,source,expected_source_sha256,staged,expected_staged_sha256,
                        working_dir,base,expected_base_sha256,stock_receipt=None,fresh=False,active_size=400):
    """One partial stock or genuine fresh River worker; owner must retire process.

    Original numeric base stays independently pinned for both roles. Fresh
    must consume the exact stock output and its receipt. Completion belongs
    to the read-only first/fresh/independent-reference checker, never this
    single-worker receipt. No Ford, actor, scenario or full-port admission.
    """
    import sh1de_legacy_river as legacy
    need(type(fresh) is bool and type(active_size) is int and active_size==300,"Explicit legacy River role requires active300")
    for digest in (expected_source_sha256,expected_staged_sha256,expected_base_sha256):legacy._digest(digest)
    need((stock_receipt is not None)==fresh,"Only fresh River requires its stock receipt")
    _require_windows_x64();game_root=maps.plain(Path(game_root));native_pin=_native_pin(game_root)
    plan=legacy.prepare_legacy_river(source,base,source_profile=legacy.PROFILE,
        expected_source_sha256=expected_source_sha256,expected_base_sha256=expected_base_sha256)
    staged_pin=_pin(Path(staged),expected_staged_sha256);staged=Path(staged_pin["path"])
    parent_pin=None
    if fresh:
        parent,parent_pin=legacy._read_receipt(stock_receipt)
        parent_identity=_pin(Path(stock_receipt),parent_pin["sha256"])
        legacy.validate_legacy_receipt(plan,parent,phase="stock")
        need(legacy._public_pin(staged_pin)==legacy._public_pin(parent["converted"]),"Fresh must load exact stock output")
        legacy.check_legacy_river_output(plan,staged)
    else:
        need(legacy._public_pin(staged_pin)==plan.base_pin(),"Stock must start independently from its numeric base")
    producer=_current_worker_identity()
    if fresh:need(legacy._producer(producer)!=legacy._producer(parent["producer"]),"Fresh requires a different process lifetime")
    out=checked_output(working_dir,(game_root,plan.source,plan.base,staged))
    need(not out.exists() and out.parent.is_dir(),"Use a fresh River working directory under an owned parent")
    plan.require_unchanged();_unchanged(staged_pin);_unchanged(native_pin)
    out.mkdir();started=time.monotonic()
    with _isolated_working_directory(out):
        editor=NativeEditor(game_root,out,active_size=300)
        editor.load(staged);editor.set_mode(14,10)
        ticks=_Ticks(editor,active_size=300) if fresh else _LegacyRiverTicks(editor,plan)
        _native_lifetime.append(ticks)
        if fresh:
            for number,focus in enumerate(((373,433),(402,400),(418,379),(435,418)),1):
                ticks.run("river300-fresh-"+str(number),focus=focus)
            operations={"action_count":0,"select_count":0}
        else:operations=_apply_legacy_river_stock(editor,ticks,plan)
        saved=editor.save("converted.map")
        _,diagnostics,actual=legacy.check_legacy_river_output(plan,Path(saved["path"]))
        need(actual==legacy._public_pin(saved),"Native River output pin differs")
        expected_ticks=4 if fresh else plan.tick_limit
        need(len(ticks.log)==expected_ticks and all(row["canaries"] is True for row in ticks.log),"River tick/canary result differs")
        plan.require_unchanged();_unchanged(staged_pin);_unchanged(native_pin)
        if fresh:
            need(legacy._read_receipt(stock_receipt)[1]==parent_pin,"Parent stock receipt changed")
            _unchanged(parent_identity)
    result={**plan.as_dict(),"schema":"legacy-river-worker/1","phase":"fresh" if fresh else "stock",
        "input":legacy._public_pin(staged_pin),"converted":saved,"native_sha256":NATIVE_SHA256,
        "producer":producer,"parent_stock_receipt":parent_pin,"tick_count":len(ticks.log),**operations,
        "path_or_refresh_calls":0,"canaries_all_true":True,"inputs_unchanged":True,"river_output_verified":True,
        "requires_process_retirement":True,"diagnostics":diagnostics,"elapsed_seconds":time.monotonic()-started}
    encoded=(json.dumps(result,indent=2)+"\n").encode("utf8")
    need(len(encoded)<=64*1024,"River receipt exceeds its fixed bound")
    draft=out/(".river-result-"+uuid.uuid4().hex+".tmp")
    with draft.open("xb") as stream:
        stream.write(encoded);stream.flush();os.fsync(stream.fileno())
    os.link(draft,out/"river-result.json")
    try:draft.unlink()
    except OSError:pass
    return result


def main(argv=None):
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    for flag in ("game-root","source","staged","working-dir"):
        parser.add_argument("--"+flag,type=Path,required=True)
    parser.add_argument("--source-sha256",required=True);parser.add_argument("--staged-sha256",required=True)
    parser.add_argument("--active-size",type=int,choices=(300,400),default=400)
    roles=parser.add_mutually_exclusive_group()
    roles.add_argument("--archer-step",choices=("place","reopen"))
    roles.add_argument("--defer-standing-archer",action="store_true")
    roles.add_argument("--legacy-numeric-close",action="store_true")
    roles.add_argument("--legacy-river-stock",action="store_true")
    roles.add_argument("--legacy-river-fresh",action="store_true")
    parser.add_argument("--legacy-river-base",type=Path)
    parser.add_argument("--legacy-river-base-sha256")
    parser.add_argument("--legacy-river-stock-receipt",type=Path)
    args=parser.parse_args(argv)
    try:
        river_role=args.legacy_river_stock or args.legacy_river_fresh
        if river_role:
            need(args.legacy_river_base is not None and args.legacy_river_base_sha256 is not None,"Legacy River requires its original numeric base pin")
            replay=replay_legacy_river
            options=dict(base=args.legacy_river_base,expected_base_sha256=args.legacy_river_base_sha256,
                         stock_receipt=args.legacy_river_stock_receipt,fresh=args.legacy_river_fresh)
        else:
            need(args.legacy_river_base is None and args.legacy_river_base_sha256 is None and args.legacy_river_stock_receipt is None,
                 "River-only arguments require an explicit River role")
            replay=(replay_legacy_numeric_close if args.legacy_numeric_close else
                    replay_staged_invasion if args.archer_step is None else replay_standing_archer)
            options=({} if args.legacy_numeric_close else
                     ({"defer_standing_archer":True} if args.defer_standing_archer else {}) if args.archer_step is None else {"step":args.archer_step})
        result=replay(game_root=args.game_root,source=args.source,expected_source_sha256=args.source_sha256,
            staged=args.staged,expected_staged_sha256=args.staged_sha256,working_dir=args.working_dir,
            active_size=args.active_size,**options)
    except (ValueError,OSError,RuntimeError) as error:
        print(json.dumps({"native_replay_verified":False,"error":str(error),"requires_process_retirement":True}),file=sys.stderr)
        return 1
    print(json.dumps(result,indent=2))
    return 0


if __name__=="__main__":
    raise SystemExit(main())
