"""File-only controls for invasion orchestration. No native worker is started."""
from hashlib import sha256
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


def digest(data):
    return sha256(data).hexdigest()


def singleton_sea():
    return {"kind": "isolated_sea4", "mapper": 4,
            "source": {"x": 173, "y": 233, "ordinal": 52484},
            "target": {"x": 373, "y": 433, "ordinal": 186084}}


def native_map(buildings, *, changed_gold=False):
    table = bytearray(4000 * 812)
    for index, row in enumerate(buildings):
        offset = index * 812
        struct.pack_into("<HH", table, offset + 0xD0, 2, row["type"])
        struct.pack_into("<H", table, offset + 0xD6, row["owner"])
        struct.pack_into("<HH", table, offset + 0xEE, row["x"], row["y"])
    entries = [(1050, 0, struct.pack("<I", 400)), (4013, 0, bytes(table))]
    for identity in (1056, 1057, 1058, 1062, 1063, 3037):
        marker = 0xAE if changed_gold and identity == 1058 else identity % 255
        entries.append((identity, 0, bytes((marker,))))
    data, _ = fixture(entries, sixth=bytes(80) + struct.pack("<I", 400))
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

    def stage(self, source, template, output, *, protected_roots, sea=False):
        self.assertEqual((source, template), (self.source, self.template))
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
            receipt["sea_replay"] = singleton_sea()
        return receipt

    def worker(self, game_root, source, staged, working_dir, case, sea=False):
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
            receipt.update(sea_replay=singleton_sea(), recognized_sea_cells=1, verified_sea_neighborhoods=1,
                           actions=[dict(mapper=mapper, state=state, result=-1)
                                    for mapper in (4, 60) for state in (1, 2, 2, 3)])
        elif case == "land-receipt":
            receipt.update(sea_replay=None, recognized_sea_cells=0, verified_sea_neighborhoods=0,
                           actions=[dict(mapper=60, state=state, result=-1) for state in (1, 2, 2, 3)])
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
        (working_dir / "replay-result.json").write_text(json.dumps(receipt), encoding="utf-8")

    def convert(self, case="good", output=None, *, sea=False):
        output = self.output if output is None else output

        def stage(*args, **kwargs):
            return self.stage(*args, sea=sea, **kwargs)

        with patch.object(convert, "_require_windows"), patch.object(convert, "stage_invasion", stage), \
             patch.object(convert, "_run_worker", side_effect=lambda *args: self.worker(*args, case=case, sea=sea)):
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


if __name__ == "__main__":
    unittest.main()
