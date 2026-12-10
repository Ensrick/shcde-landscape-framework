"""Pure Ford classification, publication and retained-lineage regressions.

Source CRC cases borrow maintained map builders. Pipeline cases use real
temporary files, hashes and file identities but explicitly double decoded
native fields/protected state and prior River verification. No fixture JSON
attests a genuine native process, external owner closure or play crossing.
"""
from contextlib import contextmanager, redirect_stdout
from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_legacy_ford as ford
import shcde_native_replay as native
import test_sh1de_river_plan as frames


class LegacyFordTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        guard = patch.object(native.ctypes, "WinDLL", create=True,
                             side_effect=AssertionError("No native loading in pure Ford tests"))
        guard.start(); cls.addClassCleanup(guard.stop)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup); self.root = Path(temporary.name).resolve()
        self.mapping = {}

    def pin(self, path):
        return {"path": str(path), "bytes": path.stat().st_size, "sha256": sha256(path.read_bytes()).hexdigest()}

    def write(self, path, value):
        path.write_text(json.dumps(value) + "\n", encoding="utf8")

    def put(self, fields, size, xy, values):
        at = ford.common._ordinal(*xy, size)
        for raw, (_, width), value in zip(fields, ford.numeric.FIELDS, values, strict=True):
            struct.pack_into({1: "<B", 2: "<H", 4: "<I"}[width], raw, at * width, value)

    def context(self):
        def empty(size):
            count = size * (size + 2) // 2
            return [bytearray(count), bytearray(b"\x08" * count), bytearray(b"\x08" * count),
                    bytearray(count * 4), bytearray(count), bytearray(count * 2), bytearray(b"\xff" * count)]
        source, target = empty(400), empty(800)
        entries = [((200, 200), (0, 0, 8, ford.FORD, 37, 258, 127)),
                   ((210, 200), (0, 0, 8, ford.FORD, 0, 0, 255)),
                   ((220, 200), (0, 0, 8, ford.FORD, 0, 0, 254)),
                   ((230, 200), ford.LOW[0]), ((240, 200), ford.LOW[1]),
                   ((250, 200), ford.PRESERVE),
                   ((260, 200), (0, 11, 11, ford.FORD, 0, 0, 247)),
                   ((270, 200), (0, 0, 8, ford.FORD, 0, 0, 255))]
        for xy, values in entries:
            self.put(source, 400, xy, values)
            before = (*values[:3], 0, *values[4:])
            if xy == (200, 200): before = (*values[:3], 0, 0, 42, 254)
            if xy == (260, 200): before = (*values[:3], 0, 0, 0, 255)
            self.put(target, 800, (xy[0] + 200, xy[1] + 200), before)
        self.put(source, 400, (220, 201), (0, 0, 8, ford.RIVER, 0, 0, 0))
        self.put(target, 800, (420, 401), (0, 0, 8, ford.RIVER, 0, 0, 0))
        source_occ = [bytearray(ford.height.SOURCE_CELLS * 2) for _ in ford.OCCUPANCY]
        target_occ = [bytes(ford.height.TARGET_CELLS * 2) for _ in ford.OCCUPANCY]
        struct.pack_into("<H", source_occ[0], ford.common._ordinal(270, 200, 400) * 2, 1)
        return tuple(map(bytes, source)), tuple(map(bytes, target)), tuple(map(bytes, source_occ)), tuple(target_occ)

    def protected(self):
        return tuple((section, "synthetic archive leaf") for section in
                     (*ford.numeric._STORED_PROTECTED, *ford.numeric._SCALAR_PROTECTED))

    def plan(self):
        source, fields, source_occ, target_occ = self.context()
        rows = ford._classify(source, fields, source_occ, target_occ)
        foci = ford._leaf_foci(rows, source, fields, source_occ, target_occ)
        names = ("inputs.json", "source.map", "numeric.map", "river-stock.json", "river-fresh.json", "river-reference.json",
                 "river-stock.map", "river-fresh.map", "river-reference.map")
        paths = [self.root / name for name in names]
        for path in paths: path.write_bytes(("owned fixture " + path.name).encode())
        for index, key in enumerate(("stock", "fresh", "reference")):
            self.write(paths[3 + index], {"converted": self.pin(paths[6 + index])})
        self.write(paths[0], {"schema": "legacy-ford-inputs/1", "source": self.pin(paths[1]), "numeric_base": self.pin(paths[2]),
            "river_receipts": {key: self.pin(paths[3 + index]) for index, key in enumerate(("stock", "fresh", "reference"))}})
        plan = ford.LegacyFordPlan(paths[0], tuple(ford._Binding.read(path) for path in paths), rows,
                                  paths[7], fields, self.protected(), foci)
        self.mapping[plan.base] = fields
        return plan

    @contextmanager
    def readers(self, plan, *, on_read=None, protected=None):
        def read(path):
            path = Path(path)
            if on_read: on_read(path)
            return self.mapping[path]
        with patch.object(ford.numeric, "_read_fields", side_effect=read), \
                patch.object(ford.numeric, "_protected", side_effect=lambda path: protected(Path(path)) if protected else plan.protected):
            yield

    def chain(self, plan):
        chain, completed = {}, []
        previous_map = plan.base
        for index, phase in enumerate(plan.phases):
            files = {key: self.root / (phase + "-" + key + ".map") for key in ("stage", "first", "fresh", "warm-first", "warm-fresh")}
            for key, path in files.items():
                path.write_bytes(("separate owned " + phase + " " + key).encode())
                self.mapping[path] = plan.expected(phase, before=key.startswith("warm"))
            stage_path, first_path, fresh_path = (self.root / (phase + "-" + key + ".json") for key in ("stage", "first", "fresh"))
            stage = {**plan.as_dict(), "schema": "legacy-ford-stage/1", "phase": phase,
                     "previous": [[self.pin(path) for path in group] for group in completed],
                     "input": self.pin(previous_map), "staged": self.pin(files["stage"])}
            self.write(stage_path, stage)
            def worker(fresh, first=None):
                return {**plan.as_dict(), "schema": "legacy-ford-worker/1", "phase": phase,
                    "close": "fresh" if fresh else "first", "stage_receipt": self.pin(stage_path),
                    "input": first["converted"] if fresh else stage["staged"],
                    "parent_first_receipt": self.pin(first_path) if fresh else None,
                    "warm_input": (first["warm_converted"] if fresh else stage["input"]) if phase == "preserve" else None,
                    "warm_converted": self.pin(files["warm-fresh" if fresh else "warm-first"]) if phase == "preserve" else None,
                    "converted": self.pin(files["fresh" if fresh else "first"]),
                    "producer": {"pid": 800 + index, "creationFileTime": 1001 + 2 * index + int(fresh)},
                    "native_sha256": native.NATIVE_SHA256, "brush_calls": 0,
                    "focus": list(map(list, plan.focus(phase))) * (2 if phase == "preserve" else 1),
                    "tick_count": len(plan.focus(phase)) * (2 if phase == "preserve" else 1),
                    "canaries_all_true": True, "inputs_unchanged": True, "requires_process_retirement": True}
            first = worker(False); self.write(first_path, first)
            fresh = worker(True, first); self.write(fresh_path, fresh)
            paths = (stage_path, first_path, fresh_path)
            chain[phase] = {"files": files, "paths": paths, "stage": stage, "first": first, "fresh": fresh, "completed": tuple(completed)}
            completed.append(paths); previous_map = files["fresh"]
        return chain

    def check_pair(self, plan, item):
        return ford.check_legacy_ford_pair(plan, item["stage"]["phase"], *item["paths"], completed=item["completed"])

    def rewrite_first(self, item, **changes):
        item["first"].update(changes); self.write(item["paths"][1], item["first"])
        item["fresh"]["parent_first_receipt"] = self.pin(item["paths"][1]); self.write(item["paths"][2], item["fresh"])

    def test_partition_keeps_ordinary_derived_tails_and_separates_exact_elevated_and_held(self):
        source, target, so, to = self.context(); rows = ford._classify(source, target, so, to)
        by_x = {ford.common._coordinates(row[0])[0]: row for row in rows}
        self.assertEqual({x: row[4] for x, row in by_x.items()},
                         {200: "ordinary", 210: "ordinary", 220: "ordinary", 230: "low", 240: "low", 250: "preserve", 260: "held", 270: "held"})
        self.assertNotEqual(by_x[200][2][4:], by_x[200][3][4:])
        self.assertEqual(by_x[270][5], "source-center-occupied")
        self.assertEqual(ford._leaf_foci(rows, source, target, so, to), ((410, 400), (420, 400)))

    def test_each_occupancy_channel_and_elevated_radius_is_observed(self):
        self.assertEqual(ford.OCCUPANCY, (1004, 1010, 1012, 1026))
        source, target, so, to = self.context(); center = ford.common._ordinal(210, 200, 400)
        for channel in range(len(ford.OCCUPANCY)):
            own = list(so); raw = bytearray(own[channel]); struct.pack_into("<H", raw, center * 2, 19); own[channel] = bytes(raw)
            rows = ford._classify(source, target, tuple(own), to)
            self.assertEqual(next(row[4] for row in rows if row[0] == center), "held")
            dest = list(to); raw = bytearray(dest[channel]); struct.pack_into("<H", raw, ford.common._ordinal(410, 400, 800) * 2, 19); dest[channel] = bytes(raw)
            with self.subTest(channel=channel), self.assertRaises(ValueError): ford._classify(source, target, so, tuple(dest))
        own = list(so); raw = bytearray(own[-1]); struct.pack_into("<H", raw, ford.common._ordinal(231, 200, 400) * 2, 1); own[-1] = bytes(raw)
        rows = ford._classify(source, target, tuple(own), to)
        self.assertEqual(next(row[4] for row in rows if ford.common._coordinates(row[0]) == (230, 200)), "held")

    def test_compound_outside_cap_and_repeated_low_profile_refuse(self):
        source, target, so, to = self.context()
        for outside in (False, True):
            altered = list(source); raw = bytearray(altered[3]); at = 0 if outside else ford.common._ordinal(210, 200, 400)
            struct.pack_into("<I", raw, at * 4, ford.FORD if outside else ford.FORD | 0x80); altered[3] = bytes(raw)
            with self.subTest(outside=outside), self.assertRaises(ValueError): ford._classify(tuple(altered), target, so, to)
        altered_source, altered_target = [bytearray(x) for x in source], [bytearray(x) for x in target]
        self.put(altered_source, 400, (240, 200), ford.LOW[0]); self.put(altered_target, 800, (440, 400), (*ford.LOW[0][:3], 0, *ford.LOW[0][4:]))
        with self.assertRaises(ValueError): ford._classify(tuple(map(bytes, altered_source)), tuple(map(bytes, altered_target)), so, to)
        pairs = list(ford.numeric._pairs())[:ford.CAPS[0] + 1]
        src = [bytearray(x) for x in source]; dst = [bytearray(x) for x in target]; src[3] = bytearray(len(src[3]))
        for before, after in pairs:
            x, y = ford.common._coordinates(before)
            self.put(src, 400, (x, y), (0, 0, 8, ford.FORD, 0, 0, 255)); self.put(dst, 800, (x + 200, y + 200), (0, 0, 8, 0, 0, 0, 255))
        with self.assertRaises(ValueError): ford._classify(tuple(map(bytes, src)), tuple(map(bytes, dst)), so, to)

    def test_source_reader_checks_real_crc_extents_and_fourth_occupancy_plane(self):
        source, _, occupied, _ = self.context()
        entries = [(1050, 0, 4, struct.pack("<I", 300))]
        for (target_id, width), raw in zip(ford.numeric.FIELDS, source, strict=True):
            entries.append((target_id - 2000, 1, len(raw), frames.wrapped_words(raw, width)))
        for section, raw in zip(ford.OCCUPANCY, occupied, strict=True): entries.append((section, 1, len(raw), frames.wrapped_words(raw, 2)))
        raw = frames.fixture.source_fixture(version=201, entries=entries)[0]
        path = self.root / "crc-source.map"; path.write_bytes(raw)
        self.assertEqual(ford._read_source(path), (source, occupied))
        malformed = bytearray(raw); row = frames.section(raw, 1026)
        crc = struct.unpack_from("<I", malformed, row["absolute_offset"] + 8)[0]
        struct.pack_into("<I", malformed, row["absolute_offset"] + 8, crc ^ 1); path.write_bytes(malformed)
        with self.assertRaises(ValueError): ford._read_source(path)

    def test_factory_requires_real_river_verifier_call_and_pin_before_decoded_leaves(self):
        plan = self.plan(); source, fields, so, to = self.context()
        with patch.object(ford.river, "prepare_legacy_river", return_value=object()), \
                patch.object(ford.river, "check_legacy_river_pair", return_value={}) as verified, \
                patch.object(ford, "_read_source", return_value=(source, so)), patch.object(ford, "_target_occupancy", return_value=to), \
                patch.object(ford.numeric, "_read_fields", return_value=fields), \
                patch.object(ford.numeric, "_require_clean_template"), patch.object(ford.numeric, "_protected", return_value=plan.protected):
            result = ford.prepare_legacy_ford(plan.inputs)
            self.assertEqual(result.base, plan.base); self.assertEqual(result.rows, plan.rows)
            self.assertEqual(tuple(verified.call_args.args[1:]), tuple(str(self.root / ("river-" + name + ".json")) for name in ("stock", "fresh", "reference")))
        with patch.object(ford.river, "prepare_legacy_river", return_value=object()), \
                patch.object(ford.river, "check_legacy_river_pair", side_effect=ValueError("prior proof refused")), \
                patch.object(ford, "_read_source") as read:
            with self.assertRaises(ValueError): ford.prepare_legacy_ford(plan.inputs)
            read.assert_not_called()
        manifest = json.loads(plan.inputs.read_bytes()); manifest["source"]["sha256"] = "0" * 64; self.write(plan.inputs, manifest)
        with patch.object(ford.river, "prepare_legacy_river") as prepare, self.assertRaises(ValueError): ford.prepare_legacy_ford(plan.inputs)
        prepare.assert_not_called()

    def test_model_is_immutable_and_only_current_phase_logic_accumulates(self):
        plan = self.plan()
        with self.assertRaises(FrozenInstanceError): plan.base = self.root
        with self.assertRaises(FrozenInstanceError): plan.bindings[0].sha256 = "0" * 64
        with self.assertRaises(ValueError): replace(plan, rows=list(plan.rows))
        for phase in plan.phases:
            expected = plan.expected(phase); self.assertEqual(expected[:3], plan.fields[:3]); self.assertEqual(expected[4:], plan.fields[4:])
            wanted = {row[1] for row in plan.rows if row[4] in ford.PHASES and ford.PHASES.index(row[4]) <= ford.PHASES.index(phase)}
            actual = {at for at, ((a,), (b,)) in enumerate(zip(struct.iter_unpack("<I", plan.fields[3]), struct.iter_unpack("<I", expected[3]))) if a != b}
            self.assertEqual(actual, wanted)
            self.assertTrue(all(ford.river._word(expected[3], at) == ford.FORD for at in wanted))
        self.assertEqual([len(plan.focus(phase)) * (2 if phase == "preserve" else 1) for phase in plan.phases], [6, 8, 12])
        self.assertFalse(plan.as_dict()["stock_reshaping_equivalence_claimed"])

    def test_complete_fields_and_every_protected_identity_are_required(self):
        plan = self.plan(); path = self.root / "candidate.map"; path.write_bytes(b"owned read leaf")
        self.mapping[path] = plan.expected("ordinary")
        with self.readers(plan): self.assertEqual(ford._check_output(plan, path, "ordinary"), self.pin(path))
        for index in range(7):
            bad = list(plan.expected("ordinary")); raw = bytearray(bad[index]); raw[0] ^= 1; bad[index] = bytes(raw); self.mapping[path] = tuple(bad)
            with self.subTest(field=index), self.readers(plan), self.assertRaises(ValueError): ford._check_output(plan, path, "ordinary")
        self.mapping[path] = plan.expected("ordinary")
        for index in range(len(plan.protected)):
            bad = list(plan.protected); bad[index] = (bad[index][0], "changed")
            with self.subTest(protected=index), self.readers(plan, protected=lambda path: tuple(bad)), self.assertRaises(ValueError): ford._check_output(plan, path, "ordinary")

    def test_full_ordered_pairs_accept_but_wrong_count_input_and_phase_order_refuse(self):
        plan = self.plan(); chain = self.chain(plan)
        with self.readers(plan):
            for phase in plan.phases:
                result = self.check_pair(plan, chain[phase]); self.assertTrue(result["legacy_ford_pair_verified"])
                self.assertFalse(result["stock_reshaping_equivalence_claimed"])
            with self.assertRaises(ValueError): ford.stage_legacy_ford(plan, "low", self.root / "unused.map")
        item = chain["ordinary"]; item["fresh"]["input"] = self.pin(plan.base); self.write(item["paths"][2], item["fresh"])
        with self.readers(plan), self.assertRaises(ValueError): self.check_pair(plan, item)

    def test_cross_phase_process_reuse_and_bad_preserve_warm_lineage_refuse(self):
        plan = self.plan(); chain = self.chain(plan); item = chain["preserve"]
        self.rewrite_first(item, producer=chain["ordinary"]["first"]["producer"])
        with self.readers(plan), self.assertRaises(ValueError): self.check_pair(plan, item)
        chain = self.chain(plan); item = chain["preserve"]
        item["fresh"]["warm_input"] = item["fresh"]["input"]; self.write(item["paths"][2], item["fresh"])
        with self.readers(plan), self.assertRaises(ValueError): self.check_pair(plan, item)

    def test_late_earlier_receipt_or_map_or_current_stage_drift_refuses(self):
        plan = self.plan()
        for which in ("earlier-receipt", "earlier-map", "current-stage"):
            chain = self.chain(plan); current = chain["preserve"]; changed = []
            target = (chain["ordinary"]["paths"][1] if which == "earlier-receipt" else
                      chain["ordinary"]["files"]["first"] if which == "earlier-map" else current["files"]["stage"])
            def drift(path):
                if path == current["files"]["first"] and not changed:
                    target.write_bytes(target.read_bytes() + b" "); changed.append(True)
            with self.subTest(which=which), self.readers(plan, on_read=drift), self.assertRaises(ValueError): self.check_pair(plan, current)
            self.assertTrue(changed)

    def test_output_identity_alias_and_same_bytes_replacement_refuse(self):
        plan = self.plan(); chain = self.chain(plan); item = chain["ordinary"]
        first, fresh = item["files"]["first"], item["files"]["fresh"]
        fresh.unlink(); os.link(first, fresh); item["fresh"]["converted"] = self.pin(fresh); self.write(item["paths"][2], item["fresh"])
        with self.readers(plan), self.assertRaises(ValueError): self.check_pair(plan, item)
        fresh.unlink(); chain = self.chain(plan); item = chain["ordinary"]; first = item["files"]["first"]
        replacement = self.root / "replacement.map"; replacement.write_bytes(first.read_bytes()); changed = []
        def swap(path):
            if path == first and not changed: replacement.replace(first); changed.append(True)
        with self.readers(plan, on_read=swap), self.assertRaises(ValueError): self.check_pair(plan, item)
        self.assertTrue(changed)

    def test_real_logic_plane_writer_uses_full_32bit_extent_and_preserves_opaque_bytes(self):
        plan = self.plan(); logic = plan.fields[3]
        raw, directory = frames.fixture.target_fixture(entries=[(3003, 0, frames.wrapped_words(logic, 4)), (3998, 0, b"opaque retained")])
        # As in the maintained frame builder, install the first row's decoded
        # extent and compression flag together before parsing the final frame.
        raw = bytearray(raw)
        struct.pack_into("<I", raw, directory + 32, len(logic))
        struct.pack_into("<I", raw, directory + 32 + 3 * ford.rewrite.CAPACITY * 4, 1)
        plan.base.write_bytes(raw)
        plan = replace(plan, bindings=tuple(ford._Binding.read(binding.path) for binding in plan.bindings))
        output = self.root / "written.map"
        def decoded(path): return plan.fields if Path(path) == plan.base else plan.expected("ordinary")
        with patch.object(ford.numeric, "_read_fields", side_effect=decoded), patch.object(ford.numeric, "_protected", return_value=plan.protected):
            result = ford.stage_legacy_ford(plan, "ordinary", output)
        self.assertEqual(result["staged"], self.pin(output))
        self.assertEqual(ford.rewrite.read_section(output, 3003, max_section_bytes=len(logic)), plan.expected("ordinary")[3])
        self.assertEqual(ford.rewrite.read_section(output, 3998), b"opaque retained")
        self.assertEqual(list(self.root.glob(".legacy-ford-*.map")), [])

    def test_writer_refusals_do_not_publish_or_delete_unowned_files(self):
        plan = self.plan(); output = self.root / "out.map"; draft = self.root / ".legacy-ford-fixed.map"
        draft.write_bytes(b"foreign preexisting")
        with patch.object(ford.uuid, "uuid4", return_value=SimpleNamespace(hex="fixed")), self.readers(plan), self.assertRaises(ValueError):
            ford.stage_legacy_ford(plan, "ordinary", output)
        self.assertEqual(draft.read_bytes(), b"foreign preexisting"); self.assertFalse(output.exists()); draft.unlink()
        def created(base, path, *args, **kwargs): Path(path).write_bytes(b"owned completed draft"); return {}
        with patch.object(ford.rewrite, "rewrite_map", side_effect=created), self.readers(plan), \
                patch.object(ford, "_check_output", side_effect=ValueError("semantic refusal")), self.assertRaises(ValueError):
            ford.stage_legacy_ford(plan, "ordinary", output)
        self.assertFalse(output.exists()); self.assertEqual(list(self.root.glob(".legacy-ford-*.map")), [])
        def collision(source, target): Path(target).write_bytes(b"independent winner"); raise FileExistsError("winner")
        with patch.object(ford.rewrite, "rewrite_map", side_effect=created), self.readers(plan), \
                patch.object(ford, "_check_output", side_effect=lambda plan, path, phase: self.pin(Path(path))), \
                patch.object(ford.os, "link", side_effect=collision), self.assertRaises(FileExistsError):
            ford.stage_legacy_ford(plan, "ordinary", output)
        self.assertEqual(output.read_bytes(), b"independent winner"); self.assertEqual(list(self.root.glob(".legacy-ford-*.map")), [])

    def test_readonly_cli_rejects_unused_native_or_output_arguments_before_factory(self):
        for args in (["preflight", "--inputs", "inputs.json", "--output", "unused.map"],
                     ["verify", "--inputs", "inputs.json", "--game-root", "unused"]):
            with patch.object(ford, "prepare_legacy_ford") as prepare, redirect_stdout(io.StringIO()):
                self.assertEqual(ford.main(args), 1); prepare.assert_not_called()


if __name__ == "__main__": unittest.main()
