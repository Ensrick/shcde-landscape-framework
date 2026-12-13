"""Pure replay-boundary tests. No DLL, engine, process or game is loaded."""
from copy import deepcopy
from collections import Counter
from contextlib import contextmanager, ExitStack, nullcontext
import json
import ctypes
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import shcde_native_replay as replay
from test_shcde_map_rewrite import fixture


def plan():
    anchor=(415,376)
    rows=[{"type":kind,"owner":1,"x":anchor[0]+dx,"y":anchor[1]+dy}
          for kind,dx,dy in ((40,0,0),(71,2,7),(73,3,7),(72,4,7),(55,0,8),(10,7,2),(10,10,2),(10,7,5),(10,10,5))]
    return {"plan_available":True,"native_replay_required":True,"recognized_woodcutters":[],"recognized_stonewalls":[],
            "expected_target_buildings":rows,"native_operations":[{"mapper":60,"player":1,"native_x":418,"native_y":379,
                "brush_size":1,"in_game_not_editor":False,"constructing_only":False,"mouse_states":[1,2,2,3],
                "guarded_editor_tick_after_each":True}]}


def invasion_map(active_size=400):
    sixth=bytearray(112);struct.pack_into("<I",sixth,80,active_size)
    data,_=fixture([(1050,0,struct.pack("<I",active_size))],sixth=bytes(sixth))
    position=4
    for _ in range(4):
        position+=4+struct.unpack_from("<I",data,position)[0]
    old=struct.unpack_from("<I",data,position)[0]
    return data[:position]+struct.pack("<III",8,3,1)+data[position+4+old:]


class NativeReplayBoundaryTests(unittest.TestCase):
    def test_only_exact_editor_operation_shapes_qualify(self):
        original=plan()
        self.assertEqual(sum(replay.validate_plan(original).values()),9)
        for field,value in (("mapper",39),("player",2),("brush_size",True),("native_x",999),
                            ("in_game_not_editor",True),("constructing_only",True),("mouse_states",[1,3]),
                            ("guarded_editor_tick_after_each",False)):
            with self.subTest(field=field):
                altered=deepcopy(original);altered["native_operations"][0][field]=value
                with self.assertRaises(ValueError):replay.validate_plan(altered)
        altered=deepcopy(original);altered["native_operations"][0]["extra_option"]=1
        with self.assertRaises(ValueError):replay.validate_plan(altered)
        altered=deepcopy(original);altered["expected_target_buildings"][0]["owner"]=2
        with self.assertRaises(ValueError):replay.validate_plan(altered)

    def test_typed_canaries_detect_both_boundaries_before_native_use(self):
        for kind in (ctypes.c_int16,ctypes.c_int32,ctypes.c_uint8):
            buffer=replay._GuardedBuffer(kind,7)
            buffer.check()
            buffer.storage[0]=0
            with self.assertRaisesRegex(ValueError,"prefix"):buffer.check()
            buffer.storage[0]=0x35
            buffer.storage[buffer.GUARD+7]=0
            with self.assertRaisesRegex(ValueError,"suffix"):buffer.check()
        with self.assertRaises(ValueError):replay._GuardedBuffer(ctypes.c_int16,14700001)
        with self.assertRaises(ValueError):replay._GuardedBuffer(ctypes.c_int16,True)

    def test_audited_building_identity_fields_and_lifecycle(self):
        data=bytearray(4000*812)
        struct.pack_into("<HH",data,812+0xD0,2,40)
        struct.pack_into("<H",data,812+0xD6,1)
        struct.pack_into("<HH",data,812+0xEE,415,376)
        self.assertEqual(replay.active_buildings(bytes(data)),Counter({(40,1,415,376):1}))
        struct.pack_into("<H",data,812+0xD0,1)
        with self.assertRaisesRegex(ValueError,"lifecycle"):replay.active_buildings(bytes(data))
        with self.assertRaises(ValueError):replay.active_buildings(b"short")

    def test_height_checks_allow_only_measured_wall_transition(self):
        index=replay.geometry.crusader_cell_ordinal(402,406)
        before=bytes([8])*320800;after=bytearray(before);after[index]=98
        default=before
        data={(str(p),3045):default for p in ("staged","saved","reopened")}
        data.update({("staged",3005):before,("saved",3005):bytes(after),("reopened",3005):bytes(after)})
        def read(path,identity):return data[str(path),identity]
        with patch.object(replay.crusader,"read_section",side_effect=read):
            self.assertEqual(replay.check_saved_ground("staged","saved","reopened",[{"x":202,"y":206}]),0)
            with self.assertRaises(ValueError):replay.check_saved_ground("staged","saved","reopened")
            after[index+50]=9
            data["saved",3005]=data["reopened",3005]=bytes(after)
            with self.assertRaisesRegex(ValueError,"beyond"):replay.check_saved_ground("staged","saved","reopened",[{"x":202,"y":206}])

    def test_completed_native_file_publication_refuses_existing_output(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary).resolve()
            editor=object.__new__(replay.NativeEditor)
            editor.root=root;editor.drafts=root/"drafts";editor.drafts.mkdir()
            data=invasion_map()
            def fake_save(argument,length,*unused):
                Path(argument[:length].decode("utf-16-le")).write_bytes(data)
                return 1
            editor.save_map=Mock(side_effect=fake_save)
            result=editor.save("converted.map")
            self.assertEqual((root/"converted.map").read_bytes(),data)
            self.assertEqual(result["bytes"],len(data))
            calls=editor.save_map.call_count
            with self.assertRaisesRegex(ValueError,"already exists"):editor.save("converted.map")
            self.assertEqual(editor.save_map.call_count,calls)
            self.assertEqual((root/"converted.map").read_bytes(),data)
            self.assertEqual(list(editor.drafts.iterdir()),[])

    def test_unqualified_native_cohort_is_rejected_without_dll_loading(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary).resolve()
            (root/"Stronghold Crusader Definitive Edition.exe").write_text("original synthetic marker")
            dll=root/replay.NATIVE_RELATIVE;dll.parent.mkdir(parents=True);dll.write_bytes(b"unqualified")
            with patch.object(replay.ctypes,"WinDLL",create=True) as load:
                with self.assertRaisesRegex(ValueError,"SHA-256"):replay._native_pin(root)
                load.assert_not_called()
            self.assertFalse(replay._loaded_once)


    def test_successful_control_minus_one_actions_are_not_status_failures(self):
        # Every retained successful native keep/wood/wall stroke returned -1.
        # Actual placement success is checked later from saved objects/layers.
        editor=Mock();editor.start_action.return_value=60;editor.action.return_value=-1
        ticks=Mock()
        actions=replay._apply_operations(editor,ticks,plan())
        self.assertEqual([item["result"] for item in actions],[-1,-1,-1,-1])
        self.assertEqual([item["state"] for item in actions],[1,2,2,3])
        self.assertEqual(ticks.run.call_count,4)
        editor.action.reset_mock();editor.start_action.return_value=0
        with self.assertRaisesRegex(ValueError,"did not start"):
            replay._apply_operations(editor,ticks,plan())
        editor.action.assert_not_called()


    def test_both_admission_hashes_are_required_before_any_native_input_access(self):
        for source_hash,staged_hash in ((None,"a"*64),("a"*64,None),("a"*64,"bad"),(True,"a"*64)):
            with self.subTest(source=source_hash,staged=staged_hash),patch.object(replay,"_native_pin") as native:
                with self.assertRaisesRegex(ValueError,"mandatory"):
                    replay.prepare_replay(game_root="unused",source="unused",expected_source_sha256=source_hash,
                        staged="unused",expected_staged_sha256=staged_hash,working_dir="unused")
                native.assert_not_called()


def sea_plan():
    return replay.SeaPlan(source_signature=(1,2,3,4),target_signature=(5,6,7,8),
        source_x=173,source_y=233,source_ordinal=52484,
        target_x=373,target_y=433,target_ordinal=replay.geometry.crusader_cell_ordinal(373,433))


class SingletonSeaReplayTests(unittest.TestCase):
    def test_singleton_sea_actions_use_exact_typed_focus_and_preserve_raw_minus_one(self):
        sea=sea_plan();editor=Mock();ticks=Mock()
        editor.start_action.return_value=4;editor.action.return_value=-1
        actions=replay._apply_sea(editor,ticks,sea)
        self.assertEqual(actions,[{"mapper":4,"state":state,"result":-1} for state in (1,2,2,3)])
        self.assertEqual([call.args for call in editor.action.call_args_list],
                         [(4,373,433,1,1,0,0,state) for state in (1,2,2,3)])
        self.assertEqual([call.kwargs for call in ticks.run.call_args_list],[{"focus":(373,433)}]*4)
        editor.action.reset_mock();editor.start_action.return_value=0
        with self.assertRaisesRegex(ValueError,"SEA4 mapper"):
            replay._apply_sea(editor,ticks,sea)
        editor.action.assert_not_called()
        editor.reset_mock();ticks.reset_mock()
        self.assertEqual(replay._apply_sea(editor,ticks,None),[])
        editor.assert_not_called();ticks.run.assert_not_called()

    def test_focus_uses_witnessed_camera_operands_without_relaxing_tick_budget(self):
        call=Mock(return_value=0);editor=Mock();editor.bind.return_value=call
        spec={**replay._TICK_SPEC,"memory":8,"radar":8,"selected":8}
        with patch.object(replay,"_TICK_SPEC",spec):
            ticks=replay._Ticks(editor)
        ticks.run("original")
        old=dict(zip(replay._TICK_ORDER,call.call_args.args))
        self.assertEqual([old[k] for k in ("mouseOverX","mouseOverY","screenCentrePosX","screenCentrePosY","scrBoundsLeft","scrBoundsRight")],[-1,-1,200,199,94,106])
        self.assertNotIn("focus",ticks.log[0])
        ticks.run("sea",focus=(373,433))
        focused=dict(zip(replay._TICK_ORDER,call.call_args.args))
        self.assertEqual([focused[k] for k in ("mouseOverX","mouseOverY","screenCentrePosX","screenCentrePosY","screenCentreTileX","screenCentreTileY","scrBoundsLeft","scrBoundsRight","scrBoundsTop","scrBoundsBottom")],[373,433,140,193,373,433,64,76,190,277])
        self.assertEqual(ticks.log[-1]["focus"],[373,433])
        count=call.call_count
        with self.assertRaises(ValueError):ticks.run("bad-focus",focus=(True,433))
        self.assertEqual(call.call_count,count)
        for n in range(11):ticks.run("remaining-"+str(n))
        with self.assertRaisesRegex(ValueError,"budget"):ticks.run("fourteenth")
        self.assertEqual(call.call_count,13)

    def test_sea_ground_exception_is_exactly_one_height_and_default_center(self):
        sea=sea_plan();center=sea.target_ordinal
        before=bytes([8])*replay.geometry.TARGET_CELLS
        after=bytearray(before);after[center]=0
        data={(str(p),k):before for p in ("staged","saved","reopened") for k in (3005,3045)}
        for p in ("saved","reopened"):
            for k in (3005,3045):data[p,k]=bytes(after)
        with patch.object(replay.crusader,"read_section",side_effect=lambda p,k:data[str(p),k]):
            self.assertEqual(replay.check_saved_ground("staged","saved","reopened",sea=sea),0)
            with self.assertRaises(ValueError):replay.check_saved_ground("staged","saved","reopened")
            altered=bytearray(after);altered[center+1]=0
            data["saved",3045]=data["reopened",3045]=bytes(altered)
            with self.assertRaisesRegex(ValueError,"outside"):replay.check_saved_ground("staged","saved","reopened",sea=sea)
            data["saved",3045]=data["reopened",3045]=bytes(after)
            data["saved",3005]=data["reopened",3005]=bytes(altered)
            with self.assertRaisesRegex(ValueError,"beyond"):replay.check_saved_ground("staged","saved","reopened",sea=sea)
            data["saved",3005]=bytes(after)
            with self.assertRaisesRegex(ValueError,"reopen changed"):replay.check_saved_ground("staged","saved","reopened",sea=sea)

    def test_sea_stage_refusal_propagates_before_native_entry_or_output_creation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root=Path(temporary).resolve();source=root/"source.map";staged=root/"staged.map"
            source.write_bytes(b"synthetic original");staged.write_bytes(b"synthetic staged")
            candidate=plan();candidate["source_sha256"]="a"*64
            def pin(path,expected=None):
                return {"path":str(path),"bytes":1,"sha256":expected,"signature":(1,2,3,4) if path==source else (5,6,7,8)}
            with patch.object(replay,"_native_pin",return_value={}),patch.object(replay,"_pin",side_effect=pin),patch.object(replay.objectives,"_require_invasion"),patch.object(replay.geometry,"_target_size"),patch.object(replay.maps,"inspect_stream",return_value={"directory_version":202}),patch.object(replay,"plan_placements",return_value=candidate),patch.object(replay.archers,"source_has_units",return_value=False),patch.object(replay.terrain,"inspect_physical_terrain",return_value={"unsupported_feature_counts":{"river":0}}),patch.object(replay,"prepare_sea",side_effect=ValueError("unprepared sea")),patch.object(replay,"NativeEditor") as native:
                with self.assertRaisesRegex(ValueError,"unprepared sea"):
                    replay.prepare_replay(game_root=root,source=source,expected_source_sha256="a"*64,
                        staged=staged,expected_staged_sha256="b"*64,working_dir=root/"output")
                native.assert_not_called()
            self.assertFalse((root/"output").exists())

    def test_native_replay_still_requires_windows_before_preparing_any_input(self):
        with patch.object(replay, "os", SimpleNamespace(name="posix")), patch.object(replay, "prepare_replay") as prepare:
            with self.assertRaisesRegex(ValueError, "requires an isolated Windows x64 worker"):
                replay.replay_staged_invasion(game_root=None, source=None, expected_source_sha256="a"*64,
                    staged=None, expected_staged_sha256="b"*64, working_dir=None)
            prepare.assert_not_called()

    def test_direct_worker_orders_sea_before_keep_and_verifies_both_native_outputs(self):
        # Native I/O is replaced; the real worker orchestrator and action paths
        # run. Actual binary profiles/CRC admission live in SeaPlan's own tests.
        from test_sh1de_sea_plan import connected_test_plan
        for kind in ("none","single","straight3","L5"):
            has_sea=kind!="none"
            with self.subTest(sea=kind),tempfile.TemporaryDirectory() as temporary:
                root=Path(temporary).resolve();out=root/"owned";staged=root/"staged.map";staged.write_bytes(b"synthetic")
                sea=(sea_plan() if kind=="single" else connected_test_plan(kind)) if has_sea else None
                count=len(sea.target_cells) if isinstance(sea,replay.ConnectedSeaPlan) else int(has_sea)
                candidate=plan();expected=replay.validate_plan(candidate)
                admitted={"working_dir":out,"native":{},"source":{},"staged":{"path":str(staged)},"plan":candidate,"expected":expected,"sea":sea}
                editor=Mock();editor.start_action.side_effect=lambda mapper:mapper;editor.action.return_value=-1
                def save(name):
                    path=out/name;path.write_bytes(b"synthetic native output")
                    return {"path":str(path),"bytes":path.stat().st_size,"sha256":"c"*64}
                editor.save.side_effect=save;ticks=Mock();ticks.log=[]
                with patch.object(replay,"_require_windows_x64"),patch.object(replay,"prepare_replay",return_value=admitted),patch.object(replay,"NativeEditor",return_value=editor),patch.object(replay,"_Ticks",return_value=ticks),patch.object(replay,"_isolated_working_directory",side_effect=lambda p:nullcontext()),patch.object(replay.crusader,"read_section",return_value=b"opaque"),patch.object(replay,"active_buildings",return_value=expected),patch.object(replay,"check_saved_ground",return_value=0),patch.object(replay,"check_placement_layers"),patch.object(replay,"check_sea_profile") as verify,patch.object(replay,"_unchanged"):
                    result=replay.replay_staged_invasion(game_root=root,source=root/"source.map",expected_source_sha256="a"*64,
                        staged=staged,expected_staged_sha256="b"*64,working_dir=out)
                self.assertEqual([item["mapper"] for item in result["actions"]],[4]*(4*count)+[60]*4)
                self.assertEqual(result["sea_replay"],sea.as_dict() if has_sea else None)
                self.assertEqual(result["recognized_sea_cells"],count)
                self.assertEqual(result["verified_sea_neighborhoods"],count)
                self.assertEqual([call.args[0] for call in verify.call_args_list],[out/"converted.map",out/"reopened.map"] if has_sea else [])
                self.assertEqual(json.loads((out/"replay-result.json").read_bytes())["sea_replay"],result["sea_replay"])
                self.assertEqual(result["verified_buildings"],9)



class ConnectedSeaReplayTests(unittest.TestCase):
    def test_verified_batch_preserves_every_stroke_and_defers_one_tick(self):
        from test_sh1de_sea_plan import connected_test_plan
        for shape,count in (("straight3",3),("L5",5)):
            sea=connected_test_plan(shape);editor=Mock();ticks=Mock()
            editor.start_action.return_value=4;editor.action.return_value=-1
            actions=replay._apply_sea(editor,ticks,sea)
            self.assertEqual(len(actions),4*count)
            self.assertEqual([call.args for call in editor.action.call_args_list],
                [(4,x,y,1,1,0,0,state) for x,y,o in sea.target_cells for state in (1,2,2,3)])
            self.assertEqual([(a["native_x"],a["native_y"]) for a in actions],[(x,y) for x,y,o in sea.target_cells for _ in range(4)])
            self.assertTrue(all(a["result"]==-1 for a in actions))
            ticks.run.assert_called_once_with("sea4-connected-commit",focus=sea.target_cells[-1][:2])

    def test_ground_allows_only_the_exact_connected_center_set(self):
        from test_sh1de_sea_plan import connected_test_plan
        sea=connected_test_plan("L5");centers={cell[2] for cell in sea.target_cells}
        before=bytes([8])*320800;after=bytearray(before)
        for index in centers:after[index]=0
        data={(p,k):before for p in ("staged","saved","reopened") for k in (3005,3045)}
        for p in ("saved","reopened"):
            for k in (3005,3045):data[p,k]=bytes(after)
        with patch.object(replay.crusader,"read_section",side_effect=lambda p,k:data[str(p),k]):
            self.assertEqual(replay.check_saved_ground("staged","saved","reopened",sea=sea),0)
            altered=bytearray(after);altered[min(centers)-1]=0
            data["saved",3045]=data["reopened",3045]=bytes(altered)
            with self.assertRaisesRegex(ValueError,"outside"):replay.check_saved_ground("staged","saved","reopened",sea=sea)


class RiverReplayTests(unittest.TestCase):
    def test_complete_river_strokes_keep_per_action_focus_and_raw_results(self):
        from test_sh1de_river_plan import river_test_plan
        for shape, count in (("single", 1), ("straight3", 3)):
            river=river_test_plan(shape);editor=Mock();ticks=Mock()
            editor.start_action.return_value=14;editor.action.return_value=-1
            actions=replay._apply_river(editor,ticks,river)
            self.assertEqual([call.args for call in editor.action.call_args_list],
                             [(14,x,y,1,1,0,0,state) for x,y,_ in river.target_cells for state in (1,2,2,3)])
            self.assertEqual([row["result"] for row in actions],[-1]*(4*count))
            self.assertEqual([call.kwargs for call in ticks.run.call_args_list],
                             [{"focus":(x,y)} for x,y,_ in river.target_cells for _ in range(4)])
            editor.reset_mock();ticks.reset_mock();editor.start_action.return_value=0
            with self.assertRaisesRegex(ValueError,"river mapper"):
                replay._apply_river(editor,ticks,river)
            editor.action.assert_not_called();ticks.run.assert_not_called()
        editor.reset_mock();ticks.reset_mock()
        self.assertEqual(replay._apply_river(editor,ticks,None),[])
        self.assertEqual(editor.method_calls,[]);self.assertEqual(ticks.method_calls,[])

    def test_only_typed_three_cell_river_can_raise_the_original_tick_ceiling(self):
        from test_sh1de_river_plan import river_test_plan
        self.assertEqual(replay._river_tick_limit(),13)
        self.assertEqual(replay._river_tick_limit(river_test_plan("single")),13)
        river=river_test_plan("straight3")
        self.assertEqual(replay._river_tick_limit(river),18)
        for value in ({"target_cells":[1,2,3]},True,SimpleNamespace(target_cells=[1,2,3])):
            with self.assertRaisesRegex(ValueError,"typed bounded"):
                replay._river_tick_limit(value)
        call=Mock(return_value=0);editor=Mock();editor.bind.return_value=call
        spec={**replay._TICK_SPEC,"memory":8,"radar":8,"selected":8}
        with patch.object(replay,"_TICK_SPEC",spec):
            ticks=replay._Ticks(editor,river=river)
        for n in range(18):
            ticks.run("bounded-river-"+str(n),focus=river.target_cells[-1][:2])
        with self.assertRaisesRegex(ValueError,"budget"):
            ticks.run("nineteenth")
        self.assertEqual(call.call_count,18)

    def test_river_ground_restores_current_height_without_changing_default(self):
        from test_sh1de_river_plan import river_test_plan
        for shape in ("single","straight3"):
            river=river_test_plan(shape);centers={cell[2] for cell in river.target_cells}
            before=bytes([8])*320800;after=bytearray(before)
            for index in centers:after[index]=0
            data={(p,k):before for p in ("staged","saved","reopened") for k in (3005,3045)}
            data["saved",3005]=data["reopened",3005]=bytes(after)
            with patch.object(replay.crusader,"read_section",side_effect=lambda p,k:data[str(p),k]):
                self.assertEqual(replay.check_saved_ground("staged","saved","reopened",river=river),0)
                with self.assertRaises(ValueError):
                    replay.check_saved_ground("staged","saved","reopened")
                bad=bytearray(before);bad[min(centers)]=0
                data["saved",3045]=data["reopened",3045]=bytes(bad)
                with self.assertRaisesRegex(ValueError,"default height"):
                    replay.check_saved_ground("staged","saved","reopened",river=river)
                data["saved",3045]=data["reopened",3045]=before
                bad=bytearray(after);bad[min(centers)+50]=0
                data["saved",3005]=data["reopened",3005]=bytes(bad)
                with self.assertRaisesRegex(ValueError,"beyond"):
                    replay.check_saved_ground("staged","saved","reopened",river=river)

    def test_river_admission_is_typed_bound_and_keep_only_before_native_entry(self):
        from test_sh1de_river_plan import river_test_plan
        for case in ("valid","untyped","stale","wood"):
            with self.subTest(case=case),tempfile.TemporaryDirectory() as temporary:
                root=Path(temporary).resolve();game=root/"game";game.mkdir()
                source=root/"source.map";staged=root/"staged.map"
                source.write_bytes(b"original synthetic input");staged.write_bytes(b"original synthetic stage")
                ss=replay.maps.signature(source.lstat());ts=replay.maps.signature(staged.lstat())
                candidate=plan();candidate["source_sha256"]="a"*64
                if case=="wood":
                    candidate["native_operations"].append({**candidate["native_operations"][0],"mapper":51,"native_x":402,"native_y":406})
                    candidate["recognized_woodcutters"]=[{"x":202,"y":206}]
                    candidate["expected_target_buildings"].append({"type":3,"owner":1,"x":402,"y":406})
                river=river_test_plan(source_signature=ss,target_signature=ts)
                if case=="untyped":river={"shape":"single"}
                if case=="stale":river=river_test_plan()
                def pin(path,expected=None):
                    return {"path":str(path),"bytes":1,"sha256":expected,"signature":ss if path==source else ts}
                with patch.object(replay,"_native_pin",return_value={}),patch.object(replay,"_pin",side_effect=pin),patch.object(replay.objectives,"_require_invasion"),patch.object(replay.geometry,"_target_size"),patch.object(replay.maps,"inspect_stream",return_value={"directory_version":202}),patch.object(replay,"plan_placements",return_value=candidate),patch.object(replay.archers,"source_has_units",return_value=False),patch.object(replay.terrain,"inspect_physical_terrain",return_value={"unsupported_feature_counts":{"river":1}}),patch.object(replay,"prepare_river",return_value=river),patch.object(replay,"prepare_sea") as sea,patch.object(replay.crusader,"read_section",return_value=bytes(4000*812)),patch.object(replay,"_unchanged"),patch.object(replay,"NativeEditor") as native:
                    kwargs=dict(game_root=game,source=source,expected_source_sha256="a"*64,staged=staged,expected_staged_sha256="b"*64,working_dir=root/"output")
                    if case=="valid":
                        result=replay.prepare_replay(**kwargs)
                        self.assertIs(result["river"],river);self.assertIsNone(result["sea"])
                    else:
                        with self.assertRaises(ValueError):replay.prepare_replay(**kwargs)
                    sea.assert_not_called();native.assert_not_called()
                self.assertFalse((root/"output").exists())

    def test_real_worker_orchestrator_applies_river_before_keep_and_checks_both_saves(self):
        # Native I/O/calls are explicit stand-ins; the actual orchestrator,
        # typed action path, ordering, receipt and verification dispatch run.
        from test_sh1de_river_plan import river_test_plan
        for shape in ("single","straight3"):
            with self.subTest(shape=shape),tempfile.TemporaryDirectory() as temporary:
                river=river_test_plan(shape);root=Path(temporary).resolve();out=root/"owned"
                staged=root/"staged.map";staged.write_bytes(b"synthetic stage")
                candidate=plan();expected=replay.validate_plan(candidate)
                admitted={"working_dir":out,"native":{},"source":{},"staged":{"path":str(staged)},"plan":candidate,"expected":expected,"sea":None,"river":river}
                editor=Mock();editor.start_action.side_effect=lambda mapper:mapper;editor.action.return_value=-1
                def save(name):
                    path=out/name;path.write_bytes(b"synthetic native output")
                    return {"path":str(path),"bytes":path.stat().st_size,"sha256":"c"*64}
                editor.save.side_effect=save;ticks=Mock();ticks.log=[]
                ticks.run.side_effect=lambda label,**kwargs:ticks.log.append({"label":label,"canaries":True,**({"focus":list(kwargs["focus"])} if "focus" in kwargs else {})})
                with patch.object(replay,"_require_windows_x64"),patch.object(replay,"prepare_replay",return_value=admitted),patch.object(replay,"NativeEditor",return_value=editor),patch.object(replay,"_Ticks",return_value=ticks) as constructor,patch.object(replay,"_isolated_working_directory",side_effect=lambda p:nullcontext()),patch.object(replay.crusader,"read_section",return_value=b"opaque"),patch.object(replay,"active_buildings",return_value=expected),patch.object(replay,"check_saved_ground",return_value=0),patch.object(replay,"check_placement_layers"),patch.object(replay,"check_sea_profile") as sea,patch.object(replay,"check_river_profile") as verify,patch.object(replay,"_unchanged"):
                    result=replay.replay_staged_invasion(game_root=root,source=root/"source.map",expected_source_sha256="a"*64,staged=staged,expected_staged_sha256="b"*64,working_dir=out)
                constructor.assert_called_once_with(editor,river=river)
                count=len(river.target_cells)
                self.assertEqual([row["mapper"] for row in result["actions"]],[14]*(4*count)+[60]*4)
                self.assertEqual(len(result["ticks"]),4*count+6)
                self.assertEqual((result["recognized_river_cells"],result["verified_river_neighborhoods"]),(count,count))
                self.assertEqual(result["river_replay"],river.as_dict());self.assertIsNone(result["sea_replay"])
                self.assertEqual([call.args[0] for call in verify.call_args_list],[out/"converted.map",out/"reopened.map"])
                sea.assert_not_called()


class Active300ReplayTests(unittest.TestCase):
    def test_explicit_size_binds_the_centered_diamond_and_keep_only_plan(self):
        candidate = plan()
        candidate["active_size"] = 300
        self.assertEqual(sum(replay.validate_plan(candidate, active_size=300).values()), 9)
        # Same storage coordinates, but the selected active diamond is smaller.
        replay._active_coordinate(400, 200)
        with self.assertRaises(ValueError):
            replay._active_coordinate(400, 200, active_size=300)
        for size in (True, 160, 200, 301):
            with self.subTest(size=size), self.assertRaises(ValueError):
                replay.validate_plan(candidate, active_size=size)
        candidate["native_operations"].append(dict(candidate["native_operations"][0], mapper=51))
        with self.assertRaisesRegex(ValueError, "only the player-one keep"):
            replay.validate_plan(candidate, active_size=300)

    def test_exact_camera_operands_and_focused_ticks_keep_the_original_budget(self):
        call = Mock(return_value=0)
        editor = Mock()
        editor.bind.return_value = call
        ticks = replay._Ticks(editor, active_size=300)
        ticks.run("settle", focus=(418, 379))
        values = dict(zip(replay._TICK_ORDER, call.call_args.args))
        self.assertEqual([values[key] for key in ("screenCentrePosX", "screenCentrePosY",
                         "scrBoundsLeft", "scrBoundsRight", "scrBoundsTop", "scrBoundsBottom")],
                         [188, 152, 88, 100, 131, 218])
        self.assertEqual((values["mouseOverX"], values["mouseOverY"]), (418, 379))
        ticks.run("asymmetric", focus=(373, 433))
        values = dict(zip(replay._TICK_ORDER, call.call_args.args))
        self.assertEqual([values[key] for key in ("screenCentrePosX", "screenCentrePosY",
                         "scrBoundsLeft", "scrBoundsRight", "scrBoundsTop", "scrBoundsBottom")],
                         [90, 143, 39, 51, 140, 227])
        with self.assertRaisesRegex(ValueError, "require the admitted keep focus"):
            ticks.run("unfocused")
        self.assertEqual(call.call_count, 2)
        self.assertEqual(ticks.tick_limit, 13)
        ticks.log *= 7
        with self.assertRaisesRegex(ValueError, "budget"):
            ticks.run("too-many", focus=(418, 379))

    def test_native_save_uses_selected_size_center_without_overwriting(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            editor = object.__new__(replay.NativeEditor)
            editor.active_size = 300
            editor.root = root
            editor.drafts = root / "drafts"
            editor.drafts.mkdir()
            data = invasion_map(300)
            def save(argument, length, *operands):
                self.assertEqual(operands, (150, 150, -1, -1, 0, 0, 1))
                Path(argument[:length].decode("utf-16-le")).write_bytes(data)
                return 1
            editor.save_map = Mock(side_effect=save)
            editor.save("converted.map")
            self.assertEqual((root / "converted.map").read_bytes(), data)
            with self.assertRaisesRegex(ValueError, "already exists"):
                editor.save("converted.map")
            self.assertEqual(editor.save_map.call_count, 1)

    def test_perimeter_is_exact_zero_to_eight_independently_of_default_heights(self):
        perimeter = set()
        for row in range(300):
            width = 2 * min(row + 1, 300 - row)
            start = replay.geometry.crusader_cell_ordinal(400 - width // 2, row + 250)
            perimeter.update((start, start + 1, start + width - 2, start + width - 1))
        self.assertEqual(len(perimeter), 1196)
        before = bytearray([8]) * 320800
        defaults = bytearray(before)
        for number, index in enumerate(sorted(perimeter)):
            before[index] = 0
            defaults[index] = 8 + number % 5
        after = bytes([8]) * 320800
        table = {("staged", 3005): bytes(before), ("saved", 3005): after, ("reopened", 3005): after}
        table.update({(path, 3045): bytes(defaults) for path in ("staged", "saved", "reopened")})
        with patch.object(replay.crusader, "read_section", side_effect=lambda path, section: table[path, section]):
            self.assertEqual(replay.check_saved_ground("staged", "saved", "reopened", active_size=300), 1196)
            with self.assertRaisesRegex(ValueError, "beyond"):
                replay.check_saved_ground("staged", "saved", "reopened")
            changed = bytearray(after)
            changed[min(perimeter)] = 0
            table["saved", 3005] = table["reopened", 3005] = bytes(changed)
            with self.assertRaisesRegex(ValueError, "incomplete"):
                replay.check_saved_ground("staged", "saved", "reopened", active_size=300)
            table["saved", 3005] = table["reopened", 3005] = after
            changed = bytearray(after)
            changed[replay.geometry.crusader_cell_ordinal(400, 400)] = 9
            table["saved", 3005] = table["reopened", 3005] = bytes(changed)
            with self.assertRaisesRegex(ValueError, "beyond"):
                replay.check_saved_ground("staged", "saved", "reopened", active_size=300)

    def test_worker_checks_both_platforms_and_records_six_focused_ticks(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            out = root / "owned"
            staged = root / "staged.map"
            staged.write_bytes(b"synthetic stage")
            candidate = plan()
            candidate.update(active_size=300, keep_platform_observations=[{"source_x": 222, "channel1006": 8}])
            expected = replay.validate_plan(candidate, active_size=300)
            admitted = {"working_dir": out, "native": {}, "source": {}, "staged": {"path": str(staged)},
                        "plan": candidate, "expected": expected, "sea": None}
            editor = Mock()
            editor.start_action.return_value = 60
            editor.action.return_value = -1
            def save(name):
                path = out / name
                path.write_bytes(b"synthetic native output")
                return {"path": str(path), "bytes": path.stat().st_size, "sha256": "c" * 64}
            editor.save.side_effect = save
            ticks = Mock()
            ticks.log = []
            ticks.run.side_effect = lambda label, **kwargs: ticks.log.append(
                {"label": label, "canaries": True, "focus": list(kwargs["focus"])})
            with patch.object(replay, "_require_windows_x64"), patch.object(replay, "prepare_replay", return_value=admitted), \
                 patch.object(replay, "NativeEditor", return_value=editor) as constructor, \
                 patch.object(replay, "_Ticks", return_value=ticks), \
                 patch.object(replay, "_isolated_working_directory", side_effect=lambda path: nullcontext()), \
                 patch.object(replay.crusader, "read_section", return_value=b"opaque"), \
                 patch.object(replay, "active_buildings", return_value=expected), \
                 patch.object(replay, "check_saved_ground", return_value=1196), \
                 patch.object(replay, "check_placement_layers"), patch.object(replay, "check_keep_platform300") as verify, \
                 patch.object(replay, "_unchanged"):
                result = replay.replay_staged_invasion(game_root=root, source=root / "source.map",
                    expected_source_sha256="a" * 64, staged=staged, expected_staged_sha256="b" * 64,
                    working_dir=out, active_size=300)
            constructor.assert_called_once_with(root, out, active_size=300)
            self.assertEqual([call.args[0] for call in verify.call_args_list], [out / "converted.map", out / "reopened.map"])
            self.assertEqual([row["focus"] for row in result["ticks"]], [[418, 379]] * 6)
            self.assertEqual(result["verified_keep_platform_cells"], 25)
            self.assertEqual(result["active_size"], 300)
            self.assertFalse(result["gameplay_verified"])


class StandingArcherReplayTests(unittest.TestCase):
    """Exercise production orchestration; native/editor/serialized-map boundaries are doubles."""

    @contextmanager
    def _context(self, root, step, *, changed_layer=False, bad_index=False):
        game = root / "game"
        game.mkdir()
        native_file = game / "synthetic.dll"
        native_file.write_bytes(b"original synthetic native pin")
        source = root / "source.map"
        base = root / "base.map"
        source.write_bytes(b"original synthetic source")
        base.write_bytes(b"original synthetic prepared keep")
        source_pin = replay._pin(source)
        base_pin = replay._pin(base)
        native_pin = replay._pin(native_file)
        candidate = plan()
        candidate.update(source_sha256=source_pin["sha256"], source_signature=source_pin["signature"])
        expected = replay.validate_plan(candidate)
        unit = replay.archers.StandingArcherPlan(270, 243, "0" * 64,
            source_signature=source_pin["signature"], source_sha256=source_pin["sha256"])
        out = root / "owned"
        events = []
        words = [0] * 21
        copied = []
        editor = Mock()
        editor.load.side_effect = lambda path: events.append(("load", path))
        editor.set_mode.side_effect = lambda *args: events.append(("mode", args))
        editor.set_player.side_effect = lambda player: events.append(("player", player))
        editor.start_action.side_effect = lambda mapper: events.append(("start", mapper)) or 270
        editor.action.side_effect = lambda *args: events.append(("action", args)) or -1

        def save(name):
            events.append(("save", name))
            # A fresh-view proof must own its data before this next native call.
            if copied:
                words[20] = 24
            path = out / name
            path.write_bytes(b"synthetic completed output")
            saved_pin = replay._pin(path)
            return {key: saved_pin[key] for key in ("path", "bytes", "sha256")}

        editor.save.side_effect = save
        ticks = SimpleNamespace(log=[], buffers={"data": SimpleNamespace(pointer=words)}, spec={"memory": 21})

        def tick(label, **options):
            events.append(("tick", label))
            self.assertEqual(options, {"focus": (470, 443), "unit_view": True})
            ticks.log.append({"label": label, "focus": [470, 443], "canaries": True})
            words[:] = [0] * 21
            for offset, value in ((0, 2), (1, 470), (2, 443), (3, 1), (10, 1), (20, 22)):
                words[offset] = value
            return 1

        ticks.run = tick
        actual_copy = replay.archers.copy_native_archer

        def copy(pointer, count, capacity, actual_unit):
            events.append(("copy", len(ticks.log)))
            self.assertIs(pointer, words)
            self.assertIs(actual_unit, unit)
            result = actual_copy(pointer, count, capacity, actual_unit)
            copied.append(True)
            return result

        def read(path, identity, **unused):
            value = ("synthetic section " + str(identity)).encode("ascii")
            if changed_layer and Path(path).parent == out and identity == 1058:
                return value + b" changed"
            return value

        def index(path, actual_unit):
            self.assertIs(actual_unit, unit)
            if bad_index and Path(path).parent == out:
                raise ValueError("synthetic saved index disagreement")

        lifetime = []
        with ExitStack() as stack:
            patches = (
                patch.object(replay, "_require_windows_x64"),
                patch.object(replay, "_native_pin", return_value=native_pin),
                patch.object(replay.objectives, "_require_invasion"),
                patch.object(replay.geometry, "_target_size"),
                patch.object(replay, "plan_placements", return_value=candidate),
                patch.object(replay.archers, "qualify_source_role", return_value=unit),
                patch.object(replay.archers, "check_surface"),
                patch.object(replay.archers, "require_empty_target_units"),
                patch.object(replay.archers, "check_target_index", side_effect=index),
                patch.object(replay.archers, "copy_native_archer", side_effect=copy),
                patch.object(replay.crusader, "read_section", side_effect=read),
                patch.object(replay, "active_buildings", return_value=expected),
                patch.object(replay, "_isolated_working_directory", side_effect=lambda path: nullcontext()),
                patch.object(replay, "_native_lifetime", lifetime),
            )
            for item in patches:
                stack.enter_context(item)
            constructor = stack.enter_context(patch.object(replay, "NativeEditor", return_value=editor))
            tick_constructor = stack.enter_context(patch.object(replay, "_Ticks", return_value=ticks))
            arguments = dict(game_root=game, source=source, expected_source_sha256=source_pin["sha256"],
                staged=base, expected_staged_sha256=base_pin["sha256"], working_dir=out, step=step)
            yield SimpleNamespace(arguments=arguments, out=out, events=events, editor=editor, ticks=ticks,
                constructor=constructor, tick_constructor=tick_constructor, lifetime=lifetime,
                source=source, base=base)

    def test_fixed_archer_lifetimes_copy_first_view_and_keep_minus_one_non_oracle(self):
        for step in ("place", "reopen"):
            with self.subTest(step=step), tempfile.TemporaryDirectory() as temporary:
                with self._context(Path(temporary).resolve(), step) as context:
                    result = replay.replay_standing_archer(**context.arguments)
                    context.constructor.assert_called_once_with(context.arguments["game_root"], context.out)
                    context.tick_constructor.assert_called_once_with(context.editor)
                    self.assertEqual(context.lifetime, [context.ticks])
                    self.assertEqual(result["observation"]["ids"], [1])
                    self.assertEqual(result["observation"]["final_matching_records"][0][20], 22)
                    self.assertEqual(json.loads((context.out / "archer-result.json").read_text()), result)
                    self.assertEqual(result["verified_buildings"], 9)
                    for key in ("gameplay_verified", "rendering_verified", "full_conversion_verified"):
                        self.assertIs(result[key], False)
                    names = [row[0] for row in context.events]
                    if step == "place":
                        context.editor.start_action.assert_called_once_with(270)
                        context.editor.action.assert_called_once_with(270, 470, 443, 0, 1, 0, 0, 3)
                        self.assertEqual(result["actions"][0]["raw_result"], -1)
                        self.assertIs(result["actions"][0]["raw_result_is_success_proof"], False)
                        self.assertEqual([row[1] for row in context.events if row[0] == "tick"],
                            ["archer-baseline-0", "archer-baseline-1", "archer-first-post-create"])
                        self.assertLess(names.index("save"), names.index("copy"))
                    else:
                        context.editor.start_action.assert_not_called()
                        context.editor.action.assert_not_called()
                        self.assertEqual(result["actions"], [])
                        self.assertEqual([row[1] for row in context.events if row[0] == "tick"], ["archer-first-fresh-view"])
                        self.assertLess(names.index("copy"), names.index("save"))

    def test_actual_unit_view_keeps_cursor_off_map_and_checks_both_canary_boundaries(self):
        call = Mock(return_value=0)
        editor = Mock()
        editor.bind.return_value = call
        ticks = replay._Ticks(editor)
        ticks.run("unit-first", focus=(470, 443), unit_view=True)
        values = dict(zip(replay._TICK_ORDER, call.call_args.args))
        self.assertEqual((values["mouseOverX"], values["mouseOverY"]), (-1, -1))
        self.assertEqual((values["screenCentreTileX"], values["screenCentreTileY"]), (470, 443))
        self.assertEqual((ticks.tick_limit, len(ticks.log)), (13, 1))
        with self.assertRaisesRegex(ValueError, "Unit views"):
            ticks.run("missing-focus", unit_view=True)
        with self.assertRaisesRegex(ValueError, "Unit views"):
            ticks.run("nonboolean", focus=(470, 443), unit_view=1)
        self.assertEqual(call.call_count, 1)
        data = ticks.buffers["data"]
        data.storage[0] = 0
        with self.assertRaisesRegex(ValueError, "prefix"):
            ticks.run("corrupt-before", focus=(470, 443), unit_view=True)
        self.assertEqual(call.call_count, 1)
        data.storage[0] = 0x35
        def corrupt_during_call(*arguments):
            data.storage[data.GUARD + data.count] = 0
            return 0
        call.side_effect = corrupt_during_call
        with self.assertRaisesRegex(ValueError, "suffix"):
            ticks.run("corrupt-after", focus=(470, 443), unit_view=True)
        self.assertEqual(call.call_count, 2)
        self.assertEqual(len(ticks.log), 1)

    def test_archer_admission_and_output_disagreements_never_publish_success(self):
        arguments = dict(game_root="unused", source="unused.map", expected_source_sha256="a" * 64,
            staged="base.map", expected_staged_sha256="b" * 64, working_dir="not-created", step="place")
        with patch.object(replay, "os", SimpleNamespace(name="posix")), \
             patch.object(replay, "_native_pin") as pin, patch.object(replay, "NativeEditor") as native:
            with self.assertRaisesRegex(ValueError, "Windows"):
                replay.replay_standing_archer(**arguments)
            pin.assert_not_called()
            native.assert_not_called()
        for changed in ({"step": "other"}, {"active_size": 300}, {"active_size": True}):
            with self.subTest(changed=changed), patch.object(replay, "_require_windows_x64"), \
                 patch.object(replay, "_native_pin") as pin, patch.object(replay, "NativeEditor") as native:
                with self.assertRaisesRegex(ValueError, "explicit active400"):
                    replay.replay_standing_archer(**dict(arguments, **changed))
                pin.assert_not_called()
                native.assert_not_called()
        with tempfile.TemporaryDirectory() as temporary:
            with self._context(Path(temporary).resolve(), "place") as context, \
                 patch.object(replay.maps, "inspect_stream", return_value={"directory_version": 202}), \
                 patch.object(replay.archers, "source_has_units", return_value=True):
                with self.assertRaisesRegex(ValueError, "Keep-only replay refuses"):
                    replay.prepare_replay(**{key: value for key, value in context.arguments.items() if key != "step"})
                context.constructor.assert_not_called()
                self.assertFalse(context.out.exists())
        for changed in ({"changed_layer": True}, {"bad_index": True}):
            with self.subTest(changed=changed), tempfile.TemporaryDirectory() as temporary:
                with self._context(Path(temporary).resolve(), "place", **changed) as context:
                    with self.assertRaisesRegex(ValueError, "static placement layers|saved index disagreement"):
                        replay.replay_standing_archer(**context.arguments)
                    self.assertFalse((context.out / "archer-result.json").exists())
