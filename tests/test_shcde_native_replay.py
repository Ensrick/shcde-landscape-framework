"""Pure replay-boundary tests. No DLL, engine, process or game is loaded."""
from copy import deepcopy
from collections import Counter
import ctypes
from pathlib import Path
import struct
import sys
import tempfile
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


def invasion_map():
    sixth=bytearray(112);struct.pack_into("<I",sixth,80,400)
    data,_=fixture([(1050,0,struct.pack("<I",400))],sixth=bytes(sixth))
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
