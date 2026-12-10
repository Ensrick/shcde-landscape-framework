"""File-only controls for invasion orchestration. No native worker is started."""
from hashlib import sha256
from copy import deepcopy
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_convert_invasion as convert
from test_shcde_map_rewrite import fixture
from test_sh1de_sea_plan import connected_test_plan
from test_sh1de_river_plan import river_test_plan


def digest(data):
    return sha256(data).hexdigest()


def singleton_sea():
    return {"kind": "isolated_sea4", "mapper": 4,
            "source": {"x": 173, "y": 233, "ordinal": 52484},
            "target": {"x": 373, "y": 433, "ordinal": 186084}}


def native_map(buildings, *, changed_gold=False, active_size=400):
    table = bytearray(4000 * 812)
    for index, row in enumerate(buildings):
        offset = index * 812
        struct.pack_into("<HH", table, offset + 0xD0, 2, row["type"])
        struct.pack_into("<H", table, offset + 0xD6, row["owner"])
        struct.pack_into("<HH", table, offset + 0xEE, row["x"], row["y"])
    entries = [(1050, 0, struct.pack("<I", active_size)), (4013, 0, bytes(table))]
    for identity in (1056, 1057, 1058, 1062, 1063, 3037):
        marker = 0xAE if changed_gold and identity == 1058 else identity % 255
        entries.append((identity, 0, bytes((marker,))))
    data, _ = fixture(entries, sixth=bytes(80) + struct.pack("<I", active_size))
    offset = 4
    for _ in range(4):
        offset += 4 + struct.unpack_from("<I", data, offset)[0]
    old_size = struct.unpack_from("<I", data, offset)[0]
    return data[:offset] + struct.pack("<III", 8, 3, 1) + data[offset + 4 + old_size:]


class ConvertInvasionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        kinds = (40, 71, 72, 73, 55, 10, 10, 10, 10)
        cls.buildings = [dict(type=kind, owner=1, x=396 + index, y=399) for index, kind in enumerate(kinds)]
        cls.staged_bytes = native_map([])
        cls.reopened_bytes = native_map(cls.buildings)
        cls.wrong_content = native_map(cls.buildings, changed_gold=True)

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.game = self.root / "game"
        self.scratch = self.root / "scratch"
        self.game.mkdir()
        self.scratch.mkdir()
        self.source = self.root / "source.map"
        self.template = self.root / "template.map"
        self.output = self.root / "output.map"
        self.source.write_bytes(b"synthetic original")
        self.template.write_bytes(b"synthetic clean template")
        self.source_hash = digest(self.source.read_bytes())

    def stage(self, source, template, output, *, protected_roots, _allow_standing_archer, sea=False, river=False):
        self.assertEqual((source, template), (self.source, self.template))
        self.assertIs(_allow_standing_archer, True)
        output.write_bytes(self.staged_bytes)
        operation = dict(mapper=60, player=1, native_x=399, native_y=399, brush_size=1,
                         in_game_not_editor=False, constructing_only=False, mouse_states=[1, 2, 2, 3],
                         guarded_editor_tick_after_each=True)
        receipt = {
            "native_replay_required": True,
            "placement_plan": dict(source_sha256=self.source_hash, plan_available=True, native_replay_required=True,
                                   native_operations=[operation], expected_target_buildings=self.buildings,
                                   recognized_woodcutters=[], recognized_stonewalls=[]),
            "map": dict(output=str(output), source_sha256=digest(template.read_bytes()),
                        output_sha256=digest(self.staged_bytes), output_bytes=len(self.staged_bytes)),
        }
        if sea:
            receipt["sea_replay"] = connected_test_plan(sea).as_dict() if isinstance(sea,str) else singleton_sea()
        if river:
            receipt["river_replay"] = river_test_plan(river).as_dict()
        return receipt

    def worker(self, game_root, source, staged, working_dir, case, sea=False, river=False):
        self.assertEqual((game_root, source.sha256, staged.sha256),
                         (self.game, self.source_hash, digest(self.staged_bytes)))
        self.assertFalse(working_dir.exists())
        working_dir.mkdir()
        contents = self.wrong_content if case == "payload" else self.reopened_bytes

        def saved(leaf):
            path = working_dir / leaf
            path.write_bytes(contents)
            return dict(path=str(path), bytes=len(contents), sha256=digest(contents))

        receipt = dict(native_replay_verified=True, inputs_unchanged=True, requires_process_retirement=True,
                       source_sha256=source.sha256, staged_sha256=staged.sha256,
                       native_sha256=convert.native.NATIVE_SHA256, converted=saved("converted.map"),
                       reopened=saved("reopened.map"), verified_buildings=len(self.buildings),
                       gameplay_verified=False, rendering_verified=False, full_conversion_verified=False)
        if sea or case == "unexpected-sea":
            if isinstance(sea,str):
                plan=connected_test_plan(sea)
                actions=[dict(mapper=4,state=state,result=-1,native_x=x,native_y=y)
                         for x,y,o in plan.target_cells for state in (1,2,2,3)]
                actions += [dict(mapper=60,state=state,result=-1) for state in (1,2,2,3)]
                receipt.update(sea_replay=plan.as_dict(),recognized_sea_cells=len(plan.source_cells),
                               verified_sea_neighborhoods=len(plan.source_cells),actions=actions)
            else:
                receipt.update(sea_replay=singleton_sea(), recognized_sea_cells=1, verified_sea_neighborhoods=1,
                               actions=[dict(mapper=mapper, state=state, result=-1)
                                        for mapper in (4, 60) for state in (1, 2, 2, 3)])
        elif case == "land-receipt":
            receipt.update(sea_replay=None, recognized_sea_cells=0, verified_sea_neighborhoods=0,
                           actions=[dict(mapper=60, state=state, result=-1) for state in (1, 2, 2, 3)])
        if river or case == "unexpected-river":
            observed=river_test_plan(river if river else "single")
            actions=[dict(mapper=14,state=state,result=-1,native_x=x,native_y=y)
                     for x,y,_ in observed.target_cells for state in (1,2,2,3)]
            actions += [dict(mapper=60,state=state,result=-1) for state in (1,2,2,3)]
            ticks=[dict(label="settle",canaries=True)]
            ticks += [dict(label="river",canaries=True,focus=[x,y]) for x,y,_ in observed.target_cells for _ in range(4)]
            ticks += [dict(label="keep",canaries=True) for _ in range(4)]
            ticks += [dict(label="reopen",canaries=True,focus=list(observed.target_cells[-1][:2]))]
            receipt.update(river_replay=observed.as_dict(),recognized_river_cells=len(observed.target_cells),
                           verified_river_neighborhoods=len(observed.target_cells),actions=actions,ticks=ticks)
        if case == "hash":
            receipt["reopened"]["sha256"] = "0" * 64
        elif case == "path":
            receipt["reopened"]["path"] = str(self.source)
        elif case == "source":
            self.source.write_bytes(b"changed original")
        elif case == "stage":
            staged.path.write_bytes(self.staged_bytes + b"x")
        elif case == "collision":
            self.output.write_bytes(b"concurrent winner")
        elif case == "sea-location":
            receipt["sea_replay"]["target"]["x"] += 1
        elif case == "sea-coordinate-type":
            receipt["sea_replay"]["target"]["x"] = float(receipt["sea_replay"]["target"]["x"])
        elif case == "sea-count":
            receipt["verified_sea_neighborhoods"] = True
        elif case == "sea-missing":
            receipt.pop("sea_replay")
        elif case == "sea-after-keep":
            actions = receipt["actions"]
            receipt["actions"] = actions[4:] + actions[:4]
        elif case == "sea-building-count":
            receipt["verified_buildings"] -= 1
        elif case == "sea-action-land-only":
            receipt["actions"] = [dict(mapper=4, state=1, result=-1)]
        elif case == "connected-hash":
            receipt["sea_replay"]["comparison"]["source_fields_sha256"]["1007"]="0"*64
        elif case == "connected-order":
            actions=receipt["actions"]
            receipt["actions"]=actions[4:8]+actions[:4]+actions[8:]
        elif case == "connected-partial":
            receipt["actions"].pop(1)
        elif case == "connected-count":
            receipt["verified_sea_neighborhoods"]=1
        if case=="river-count":
            receipt["verified_river_neighborhoods"]=True
        elif case=="river-hash":
            receipt["river_replay"]["comparison"]["source_fields_sha256"]["1007"]="0"*64
        elif case=="river-normalization":
            receipt["river_replay"]["target_logic"]["source_coordinates"].pop()
        elif case=="river-order":
            receipt["actions"]=receipt["actions"][4:]+receipt["actions"][:4]
        elif case=="river-focus":
            receipt["ticks"][1]["focus"][0]+=1
        elif case=="river-cadence":
            receipt["ticks"].pop(1)
        (working_dir / "replay-result.json").write_text(json.dumps(receipt), encoding="utf-8")

    def convert(self, case="good", output=None, *, sea=False, river=False):
        output = self.output if output is None else output

        def stage(*args, **kwargs):
            return self.stage(*args, sea=sea, river=river, **kwargs)

        with patch.object(convert, "_require_windows"), patch.object(convert, "stage_invasion", stage), \
             patch.object(convert, "_run_worker", side_effect=lambda *args: self.worker(*args, case=case, sea=sea, river=river)), \
             patch.object(convert.native,"prepare_sea",side_effect=lambda src,stg: None if case=="connected-proof" else connected_test_plan(sea,source_signature=convert.maps.signature(src.lstat()),target_signature=convert.maps.signature(stg.lstat()))), \
             patch.object(convert.native,"check_sea_profile",side_effect=ValueError("connected readback refused") if case=="connected-readback" else None), \
             patch.object(convert.native,"prepare_river",side_effect=lambda src,stg: None if case=="river-proof" else river_test_plan(river or "single",source_signature=convert.maps.signature(src.lstat()),target_signature=convert.maps.signature(stg.lstat()))), \
             patch.object(convert.native,"check_river_profile",side_effect=ValueError("river readback refused") if case=="river-readback" else None):
            return convert.convert_invasion(self.source, self.template, output, game_root=self.game, scratch_dir=self.scratch)

    def test_publishes_byte_exact_native_reopen_and_cleans_scratch(self):
        result = self.convert()
        self.assertEqual(self.output.read_bytes(), self.reopened_bytes)
        self.assertEqual(result["map"]["output_sha256"], digest(self.reopened_bytes))
        self.assertTrue(result["native_replay_verified"])
        self.assertFalse(result["gameplay_verified"])
        self.assertEqual(list(self.scratch.iterdir()), [])
        with self.assertRaisesRegex(ValueError, "fresh output"):
            self.convert()

    def test_publishes_exact_sea_reopen_only_with_matching_singleton_receipt(self):
        result = self.convert(sea=True)
        self.assertEqual(result["sea_replay"], singleton_sea())
        self.assertEqual(result["verified_sea_neighborhoods"], 1)
        self.assertEqual(self.output.read_bytes(), self.reopened_bytes)
        self.assertEqual(result["map"]["output_sha256"], digest(self.reopened_bytes))
        self.assertFalse(result["gameplay_verified"])
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_mismatched_sea_authority_and_reopened_content_cannot_publish(self):
        cases = (("sea-location", "sea witness differs"), ("sea-coordinate-type", "sea witness differs"),
                 ("sea-missing", "sea witness differs"), ("sea-count", "sea counts differ"),
                 ("sea-after-keep", "sea actions before"), ("sea-building-count", "building count differs"),
                 ("hash", "length or SHA-256"), ("payload", "changed staged section 1058"))
        for case, reason in cases:
            with self.subTest(case=case), self.assertRaisesRegex(ValueError, reason):
                self.convert(case, sea=True)
            self.assertFalse(self.output.exists())
            self.assertEqual(list(self.scratch.iterdir()), [])

    def test_land_only_plan_refuses_unsolicited_sea_receipt_or_action(self):
        land_output = self.root / "land.map"
        self.convert("land-receipt", output=land_output)
        self.assertEqual(land_output.read_bytes(), self.reopened_bytes)
        for case, reason in (("unexpected-sea", "sea counts differ"), ("sea-action-land-only", "land-only plan")):
            with self.subTest(case=case), self.assertRaisesRegex(ValueError, reason):
                self.convert(case)
            self.assertFalse(self.output.exists())

    def test_mismatched_worker_receipts_and_changed_inputs_cannot_publish(self):
        cases = (("hash", "length or SHA-256"), ("path", "exact owned map"),
                 ("payload", "changed staged section 1058"), ("source", "changed before publication"),
                 ("stage", "changed before publication"))
        for case, reason in cases:
            with self.subTest(case=case):
                with self.assertRaisesRegex(ValueError, reason):
                    self.convert(case)
                self.assertFalse(self.output.exists())
                self.assertEqual(list(self.scratch.iterdir()), [])
                self.source.write_bytes(b"synthetic original")

    def test_refuses_game_output_and_preserves_a_racing_winner(self):
        with self.assertRaisesRegex(ValueError, "outside the games"):
            self.convert(output=self.game / "unsafe.map")
        self.assertEqual(list(self.game.iterdir()), [])
        with self.assertRaises(FileExistsError):
            self.convert("collision")
        self.assertEqual(self.output.read_bytes(), b"concurrent winner")
        self.assertEqual(list(self.root.glob(".sh1de-replay-*")), [])

    def test_regular_interpreter_and_bounded_worker_command(self):
        with patch.object(sys, "frozen", True, create=True):
            with self.assertRaisesRegex(ValueError, "regular Windows x64 Python"):
                convert._require_windows()
        timeout = subprocess.TimeoutExpired("controlled worker", convert.REPLAY_TIMEOUT_SECONDS)
        with patch.object(subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True), \
             patch.object(subprocess, "run", side_effect=timeout) as run:
            with self.assertRaisesRegex(ValueError, "60-second limit"):
                convert._run_worker(self.game, convert._MapPin.read(self.source), convert._MapPin.read(self.template),
                                    self.scratch / "fresh worker")
        (command,), options = run.call_args
        self.assertEqual(command[:3], [sys.executable, "-I", "-B"])
        self.assertEqual(Path(command[3]).name, "shcde_native_replay.py")
        self.assertEqual(dict(zip(command[4::2], command[5::2])), {
            "--game-root": str(self.game), "--source": str(self.source), "--source-sha256": self.source_hash,
            "--staged": str(self.template), "--staged-sha256": digest(self.template.read_bytes()),
            "--working-dir": str(self.scratch / "fresh worker"),
        })
        self.assertEqual(options["timeout"], convert.REPLAY_TIMEOUT_SECONDS)
        self.assertEqual(options["creationflags"], 0x08000000)
        self.assertEqual(options["cwd"], self.scratch)
        self.assertEqual(options["env"]["TEMP"], str(self.scratch))


    def test_connected_witness_actions_and_independent_readback_precede_publication(self):
        for shape,count in (("straight3",3),("L5",5)):
            with self.subTest(shape=shape):
                output=self.root/(shape+".map")
                result=self.convert(sea=shape,output=output)
                self.assertEqual(result["sea_replay"],connected_test_plan(shape).as_dict())
                self.assertEqual(result["recognized_sea_cells"],count)
                self.assertEqual(result["verified_sea_neighborhoods"],count)
                self.assertEqual(output.read_bytes(),self.reopened_bytes)
                self.assertEqual(list(self.scratch.iterdir()),[])

    def test_connected_receipt_inventions_and_field_refusals_cannot_publish(self):
        for case,reason in (("connected-hash","sea witness differs"),("connected-order","action coordinates"),
                            ("connected-partial","sea actions before"),("connected-count","sea counts differ"),
                            ("connected-proof","pinned source/staged observations"),("connected-readback","connected readback refused")):
            with self.subTest(case=case),self.assertRaisesRegex(ValueError,reason):
                self.convert(case,sea="L5")
            self.assertFalse(self.output.exists())
            self.assertEqual(list(self.scratch.iterdir()),[])
        square={"kind":"connected_sea4","shape":"square9","mapper":4,"source":[],"target":[]}
        with self.assertRaisesRegex(ValueError,"Unsupported connected"):
            convert._verify_sea_receipt({},square,{"native_operations":[{"mapper":60}]})


    def test_river_receipts_and_independent_observations_precede_publication(self):
        for shape,count in (("single",1),("straight3",3),("bent3",3)):
            with self.subTest(shape=shape):
                output=self.root/("river-"+shape+".map")
                result=self.convert(river=shape,output=output)
                self.assertEqual(result["river_replay"],river_test_plan(shape).as_dict())
                self.assertEqual((result["recognized_river_cells"],result["verified_river_neighborhoods"]),(count,count))
                self.assertEqual(output.read_bytes(),self.reopened_bytes)
                self.assertIsNone(result.get("sea_replay"))
                self.assertFalse(result["gameplay_verified"])
                self.assertEqual(list(self.scratch.iterdir()),[])

    def test_river_receipt_counts_fields_cadence_and_rebinding_refuse_before_publish(self):
        cases=(("river-count","river counts differ"),("river-hash","river witness differs"),
               ("river-normalization","river witness differs"),("river-order","complete river actions"),
               ("river-focus","per-action focused ticks"),("river-cadence","tick cadence"),
               ("river-proof","pinned source/staged observations"),("river-readback","river readback refused"))
        for case,reason in cases:
            with self.subTest(case=case),self.assertRaisesRegex(ValueError,reason):
                self.convert(case,river="straight3")
            self.assertFalse(self.output.exists());self.assertEqual(list(self.scratch.iterdir()),[])

    def test_nonriver_and_mixed_receipts_cannot_gain_river_replay(self):
        with self.assertRaisesRegex(ValueError,"unsolicited river counts"):
            self.convert("unexpected-river")
        self.assertFalse(self.output.exists());self.assertEqual(list(self.scratch.iterdir()),[])
        with self.assertRaisesRegex(ValueError,"Mixed sea/river"):
            self.convert(sea=True,river="single")
        self.assertFalse(self.output.exists());self.assertEqual(list(self.scratch.iterdir()),[])
        bad=deepcopy(river_test_plan("single").as_dict());bad["shape"]="L5"
        with self.assertRaisesRegex(ValueError,"Unsupported river shape"):
            convert._verify_river_receipt({},bad,{"native_operations":[{"mapper":60}]})

    def archer_controller(self, *, detected=True, failure=None):
        """Execute the real controller with explicit native-child boundaries.

        The existing base-map receipt verifier and final atomic publisher stay
        real. Archer child execution/verification are controlled seams here;
        their actual record/action contracts have separate native-worker tests.
        """
        events = []
        unit = convert.archers.StandingArcherPlan(270, 243, "a" * 64)
        real_base_verifier = convert._verify_replay
        real_publish = convert._publish
        final_bytes = self.reopened_bytes + b"controlled fresh archer bytes"

        def stage(source, template, output, *, protected_roots, **options):
            # The stage owns the single CRC-backed classification pass. The
            # controller branches on its actual receipt rather than rescanning.
            self.assertEqual(options, {"_allow_standing_archer": True})
            events.append("stage")
            result = self.stage(source, template, output, protected_roots=protected_roots,
                                _allow_standing_archer=True)
            if detected:
                result["archer_replay"] = unit.as_dict()
            return result

        def worker(game, source, base, working, **options):
            role = options.get("archer_step", "keep")
            self.assertFalse(self.output.exists())
            events.append("run-" + role)
            if role == "keep":
                self.assertEqual(options, {"defer_standing_archer": True} if detected else {})
                self.worker(game, source, base, working, case="good")
                receipt_path = working / "replay-result.json"
                receipt = json.loads(receipt_path.read_text(encoding="utf8"))
                if detected and failure != "base-deferral":
                    receipt.update(standing_archer_deferred=True, units_replayed=False)
                receipt_path.write_text(json.dumps(receipt), encoding="utf8")
            else:
                self.assertEqual(options, {"archer_step": role})
                self.assertEqual(events[-2], "verify-base" if role == "place" else "verify-place")
                self.assertFalse(working.exists())
                working.mkdir()
                leaf = "converted.map" if role == "place" else "reopened.map"
                contents = self.reopened_bytes + b"controlled placed archer bytes" if role == "place" else final_bytes
                (working / leaf).write_bytes(contents)
            events.append("returned-" + role)

        def verify_base(*args, **options):
            self.assertEqual(events[-1], "returned-keep")
            self.assertEqual(options.get("deferred_archer", False), detected)
            value = real_base_verifier(*args, **options)
            events.append("verify-base")
            return value

        def verify_archer(working, source, base, placement, step):
            self.assertEqual(events[-1], "returned-" + step)
            self.assertEqual(source.path, self.source)
            self.assertEqual(placement["source_sha256"], self.source_hash)
            self.assertEqual(base.path.parent.name, "replay" if step == "place" else "archer-place")
            if failure == step:
                raise ValueError("controlled Archer " + step + " refusal")
            leaf = "converted.map" if step == "place" else "reopened.map"
            saved = convert._MapPin.read(working / leaf)
            source.require_unchanged()
            base.require_unchanged()
            events.append("verify-" + step)
            return saved, {"step": step, "controlled_native_boundary": True}

        def publish(*args):
            self.assertEqual(events[-1], "verify-reopen" if detected else "verify-base")
            events.append("publish")
            return real_publish(*args)

        with patch.object(convert, "_require_windows"), \
             patch.object(convert.archers, "prepare_archer", return_value=unit,
                          side_effect=ValueError("controlled Archer eligibility refusal") if failure == "eligibility" else None), \
             patch.object(convert.archers, "read_source", return_value=unit), \
             patch.object(convert, "stage_invasion", side_effect=stage), \
             patch.object(convert, "_run_worker", side_effect=worker), \
             patch.object(convert, "_verify_replay", side_effect=verify_base), \
             patch.object(convert, "_verify_archer_replay", side_effect=verify_archer) as archer_verify, \
             patch.object(convert, "_publish", side_effect=publish):
            result = convert.convert_invasion(self.source, self.template, self.output,
                                             game_root=self.game, scratch_dir=self.scratch)
            self.assertEqual(archer_verify.call_count, 2 if detected else 0)
        return result, events, final_bytes

    def test_auto_archer_detection_runs_and_verifies_each_fresh_child_before_publish(self):
        result, events, expected = self.archer_controller()
        self.assertEqual(events, ["stage", "run-keep", "returned-keep", "verify-base",
                                  "run-place", "returned-place", "verify-place",
                                  "run-reopen", "returned-reopen", "verify-reopen", "publish"])
        self.assertEqual(self.output.read_bytes(), expected)
        self.assertEqual(result["map"]["output_sha256"], digest(expected))
        self.assertTrue(result["archer_replay"]["editor_verified"])
        self.assertFalse(result["archer_replay"]["gameplay_verified"])
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_auto_empty_source_preserves_one_base_child_without_archer_role(self):
        result, events, _ = self.archer_controller(detected=False)
        self.assertEqual(events, ["stage", "run-keep", "returned-keep", "verify-base", "publish"])
        self.assertNotIn("archer_replay", result)
        self.assertEqual(self.output.read_bytes(), self.reopened_bytes)
        self.assertEqual(list(self.scratch.iterdir()), [])

    def test_auto_archer_eligibility_deferral_or_child_verification_failure_cannot_publish(self):
        for failure, reason in (("eligibility", "eligibility refusal"),
                                ("base-deferral", "explicitly defer Archer"),
                                ("place", "Archer place refusal"),
                                ("reopen", "Archer reopen refusal")):
            with self.subTest(failure=failure), self.assertRaisesRegex(ValueError, reason):
                self.archer_controller(failure=failure)
            self.assertFalse(self.output.exists())
            self.assertEqual(list(self.scratch.iterdir()), [])


class Active300PublicationTests(unittest.TestCase):
    def test_exact_receipt_and_source_observations_bind_both_outputs_before_publication(self):
        from test_shcde_native_replay import plan
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            source_path = root / "source.map"
            staged_path = root / "staged.map"
            source_path.write_bytes(b"synthetic original")
            staged_path.write_bytes(native_map([], active_size=300))
            working = root / "worker"
            working.mkdir()
            source = convert._MapPin.read(source_path)
            staged = convert._MapPin.read(staged_path)
            candidate = plan()
            observations = [{"source_x": 222, "channel1006": 8}]
            candidate.update(active_size=300, source_sha256=source.sha256, source_signature=source.signature,
                             keep_platform_observations=observations)
            rows = {}
            for name in ("converted", "reopened"):
                output = working / (name + ".map")
                output.write_bytes(native_map(candidate["expected_target_buildings"], active_size=300))
                pin = convert._MapPin.read(output)
                rows[name] = {"path": str(output), "bytes": pin.size, "sha256": pin.sha256}
            receipt = dict(native_replay_verified=True, inputs_unchanged=True, requires_process_retirement=True,
                source_sha256=source.sha256, staged_sha256=staged.sha256, native_sha256=convert.native.NATIVE_SHA256,
                **rows, verified_buildings=9, active_size=300, verified_keep_platform_cells=25,
                keep_platform_observations=observations, normalized_perimeter_cells=1196,
                actions=[dict(mapper=60, state=state, result=-1) for state in (1, 2, 2, 3)],
                ticks=[dict(canaries=True, focus=[418, 379]) for _ in range(6)],
                gameplay_verified=False, rendering_verified=False, full_conversion_verified=False)
            receipt_path = working / "replay-result.json"
            def save_receipt(value):
                receipt_path.write_text(json.dumps(value), encoding="utf8")
            save_receipt(receipt)
            with patch.object(convert.native, "plan_placements", return_value=candidate), \
                 patch.object(convert.native, "check_keep_platform300") as platform, \
                 patch.object(convert.native, "check_saved_ground", return_value=1196):
                reopened, result = convert._verify_replay(working, source, staged, candidate, active_size=300)
                self.assertEqual(reopened.path, working / "reopened.map")
                self.assertEqual(platform.call_count, 2)
                for mutation in ("size", "count", "observation", "focus", "cadence", "action"):
                    invalid = deepcopy(receipt)
                    if mutation == "size": invalid["active_size"] = 400
                    elif mutation == "count": invalid["verified_keep_platform_cells"] = True
                    elif mutation == "observation": invalid["keep_platform_observations"][0]["channel1006"] = 10
                    elif mutation == "focus": invalid["ticks"][0]["focus"][0] += 1
                    elif mutation == "cadence": invalid["ticks"].pop()
                    else: invalid["actions"][0]["mapper"] = 4
                    save_receipt(invalid)
                    with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                        convert._verify_replay(working, source, staged, candidate, active_size=300)
                save_receipt(receipt)
                platform.side_effect = ValueError("actual platform drift")
                with self.assertRaisesRegex(ValueError, "actual platform drift"):
                    convert._verify_replay(working, source, staged, candidate, active_size=300)

    def test_cli_routes_size_only_when_explicitly_selected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            source = type("Pin", (), {"path": root / "source.map", "sha256": "a" * 64})()
            staged = type("Pin", (), {"path": root / "staged.map", "sha256": "b" * 64})()
            for size in (400, 300):
                working = root / str(size) / "worker"
                working.parent.mkdir()
                # The launcher is Windows-only. This mock checks its argv on
                # Linux too, where subprocess has no Windows creation flags.
                with patch.object(convert.subprocess, "CREATE_NO_WINDOW", 0x08000000, create=True), \
                     patch.object(convert.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as launch:
                    convert._run_worker(root, source, staged, working, active_size=size)
                command = launch.call_args.args[0]
                self.assertEqual("--active-size" in command, size == 300)
                if size == 300:
                    self.assertEqual(command[-2:], ["--active-size", "300"])
                self.assertEqual(launch.call_args.kwargs["timeout"], 60)


if __name__ == "__main__":
    unittest.main()
