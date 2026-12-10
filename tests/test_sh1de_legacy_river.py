"""Pure legacy River contracts, using production planner/verifier functions.

CRC-framed source cases borrow the maintained map fixture builders. Numeric
completion/clean-template readers are explicit leaves there. Receipt cases
use real temporary files, hashes and identities, but explicitly double decoded
native map/role/protected readers. They do not attest genuine native workers,
external Job closure, native terrain outcomes or gameplay.
"""
from contextlib import contextmanager, ExitStack, redirect_stdout, redirect_stderr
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
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_legacy_river as river
import shcde_native_replay as native
import sh1de_gold_objectives as objectives
import test_sh1de_river_plan as frames


class LegacyRiverTests(unittest.TestCase):
    POINTS = ((200, 200), (201, 200))

    @classmethod
    def setUpClass(cls):
        guard = patch.object(native.ctypes, "WinDLL", create=True,
                             side_effect=AssertionError("No native loading in pure River tests"))
        guard.start(); cls.addClassCleanup(guard.stop)

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source, self.base = self.root / "source.map", self.root / "base.map"
        self.source.write_bytes(b"synthetic source identity")
        self.base.write_bytes(b"synthetic prepared numeric identity")
        self.output_paths = {name: self.root / (name + ".map") for name in ("stock", "fresh", "reference")}
        for name, path in self.output_paths.items():
            path.write_bytes(("separate synthetic native output " + name).encode())

    def public_pin(self, path):
        return {"path": str(path), "bytes": path.stat().st_size, "sha256": sha256(path.read_bytes()).hexdigest()}

    def source_planes(self, *, held=True, ford=True):
        logic = bytearray(river.geometry.SOURCE_CELLS * 4)
        visual = bytearray(river.geometry.SOURCE_CELLS)
        current = bytearray(b"\x08" * river.geometry.SOURCE_CELLS)
        defaults = bytearray(current)
        for number, xy in enumerate(self.POINTS):
            at = river.common._ordinal(*xy, 400)
            struct.pack_into("<I", logic, at * 4, river.RIVER)
            current[at] = 0
            if held and number == 0: visual[at] = 32
        if ford:
            at = river.common._ordinal(202, 200, 400)
            struct.pack_into("<I", logic, at * 4, river.FORD)
        return tuple(bytes(value) for value in (logic, visual, current, defaults))

    def base_fields(self):
        count = river.geometry.TARGET_CELLS
        current = bytearray(b"\x08" * count)
        for x, y in self.POINTS:
            current[river.common._ordinal(x + 200, y + 200, 800)] = 0
        return (bytes(count), bytes(current), b"\x08" * count, bytes(count * 4),
                bytes(count), struct.pack("<H", 16) * count, b"\xff" * count)

    def protected(self):
        # A declared decoded-reader leaf, not a claim about a native archive.
        return tuple((section, "synthetic preserved identity") for section in
                     (*river.numeric._STORED_PROTECTED, *river.numeric._SCALAR_PROTECTED))

    def plan(self):
        fields = self.base_fields()
        cells = river._derive_centers(*self.source_planes(), fields)
        return river.LegacyRiverPlan(self.source, self.base,
            river.maps.signature(self.source.stat()), river.maps.signature(self.base.stat()),
            self.public_pin(self.source)["sha256"], self.public_pin(self.base)["sha256"],
            *cells, fields, self.protected())

    def fields(self, plan, *, bank=True, path_value=0):
        result = list(plan.base_fields); logic = bytearray(result[3]); path = bytearray(result[6])
        for _, _, at in plan.target_cells:
            struct.pack_into("<I", logic, at * 4, river.RIVER)
        extra = river.common._ordinal(399, 399, 800)
        if bank: struct.pack_into("<I", logic, extra * 4, river.LAND)
        path[extra] = path_value
        result[3], result[6] = bytes(logic), bytes(path)
        return tuple(result)

    def altered(self, fields, index, at, value):
        result = list(fields); raw = bytearray(result[index]); width = river.numeric.FIELDS[index][1]
        struct.pack_into({1: "<B", 2: "<H", 4: "<I"}[width], raw, at * width, value)
        result[index] = bytes(raw)
        return tuple(result)

    @contextmanager
    def factory_leaves(self, planes=None, *, role=(3, 1)):
        planes = planes or self.source_planes(); fields = self.base_fields()
        layers = {1005: planes[2], 1045: planes[3]}
        with patch.object(river.geometry, "_legacy_source_heights", return_value=(layers, (), "header", 0, role)), \
                patch.object(river.numeric, "_require_clean_template") as clean, \
                patch.object(river.numeric, "_read_fields", return_value=fields), \
                patch.object(river.numeric, "_protected", return_value=self.protected()):
            yield clean

    def prepare(self):
        return river.prepare_legacy_river(self.source, self.base, source_profile=river.PROFILE,
            expected_source_sha256=self.public_pin(self.source)["sha256"],
            expected_base_sha256=self.public_pin(self.base)["sha256"])

    def test_public_preflight_uses_real_source_crc_and_rejects_wrong_role_or_version(self):
        planes = self.source_planes()
        raw = frames.frame_bytes({1003: planes[0], 1037: planes[1]}, version=201, active=300)
        self.source.write_bytes(raw)
        with self.factory_leaves() as clean:
            plan = self.prepare()
            clean.assert_called_once_with(self.base, river.maps.signature(self.base.stat()))
            self.assertEqual(len(plan.target_cells), 2)
            self.assertEqual(plan.held_effect_ordinals, (plan.target_cells[0][2],))
        with self.factory_leaves(role=(1, 1)), self.assertRaises(ValueError): self.prepare()
        wrong_version = frames.frame_bytes({1003: planes[0], 1037: planes[1]}, version=202, active=300)
        self.source.write_bytes(wrong_version)
        with self.factory_leaves(), self.assertRaises(ValueError): self.prepare()
        bad = bytearray(raw); row = frames.section(raw, 1003)
        crc = struct.unpack_from("<I", bad, row["absolute_offset"] + 8)[0]
        struct.pack_into("<I", bad, row["absolute_offset"] + 8, crc ^ 1)
        self.source.write_bytes(bad)
        with self.factory_leaves(), self.assertRaises(ValueError): self.prepare()

    def test_profile_and_hash_refusals_precede_nested_reads(self):
        for profile, source_hash, base_hash in (("v202", "a" * 64, "b" * 64),
                (river.PROFILE, "A" * 64, "b" * 64), (river.PROFILE, "a" * 64, "short")):
            with self.subTest(profile=profile, source_hash=source_hash), patch.object(river, "_pin") as read:
                with self.assertRaises(ValueError):
                    river.prepare_legacy_river(self.source, self.base, source_profile=profile,
                        expected_source_sha256=source_hash, expected_base_sha256=base_hash)
                read.assert_not_called()
        with patch.object(river.numeric, "_require_clean_template") as clean, self.assertRaises(ValueError):
            river.prepare_legacy_river(self.source, self.base, source_profile=river.PROFILE,
                expected_source_sha256="0" * 64, expected_base_sha256=self.public_pin(self.base)["sha256"])
        clean.assert_not_called()

    def test_complete_source_mask_and_each_center_tuple_are_guarded(self):
        planes, fields = self.source_planes(), self.base_fields()
        source, target, ford, held = river._derive_centers(*planes, fields)
        self.assertEqual(tuple((x + 200, y + 200) for x, y, _ in source), tuple(row[:2] for row in target))
        self.assertEqual(len(ford), 1); self.assertEqual(held, (target[0][2],))
        at = source[0][2]
        for case in ("compound", "visual", "height", "default", "outside", "compound-ford"):
            values = [bytearray(value) for value in planes]
            if case == "compound": struct.pack_into("<I", values[0], at * 4, river.RIVER | 0x80)
            elif case == "visual": values[1][at] = 64
            elif case == "height": values[2][at] = 1
            elif case == "default": values[3][at] = 0
            elif case == "outside": struct.pack_into("<I", values[0], 0, river.RIVER)
            else: struct.pack_into("<I", values[0], river.common._ordinal(202, 200, 400) * 4, river.FORD | 0x80)
            with self.subTest(case=case), self.assertRaises(ValueError):
                river._derive_centers(*(bytes(value) for value in values), fields)
        with self.assertRaises(ValueError): river._derive_centers(planes[0][:-1], *planes[1:], fields)
        with self.assertRaises(ValueError): river._derive_centers(bytearray(planes[0]), *planes[1:], fields)
        bad_base = self.altered(fields, 3, target[0][2], river.LAND)
        with self.assertRaises(ValueError): river._derive_centers(*planes, bad_base)

    def test_work_bound_rejects_empty_and_oversized_complete_source_sets(self):
        logic = bytearray(river.geometry.SOURCE_CELLS * 4)
        other = bytes(river.geometry.SOURCE_CELLS); defaults = b"\x08" * len(other)
        base = list(self.base_fields()); base[1] = bytes(river.geometry.TARGET_CELLS)
        with self.assertRaises(ValueError): river._derive_centers(bytes(logic), other, other, defaults, tuple(base))
        for source, _ in list(river.numeric._pairs())[:river.MAX_CENTERS + 1]:
            struct.pack_into("<I", logic, source * 4, river.RIVER)
        with self.assertRaises(ValueError): river._derive_centers(bytes(logic), other, other, defaults, tuple(base))

    def test_plan_is_frozen_and_translation_order_footprint_and_tick_bound_are_real(self):
        plan = self.plan()
        with self.assertRaises(FrozenInstanceError): plan.base = self.source
        self.assertEqual(plan.tick_limit, 4 * len(plan.target_cells) + 2)
        self.assertEqual(plan.point_sha256, sha256(b"".join(struct.pack("<HHI", *row) for row in plan.target_cells)).hexdigest())
        self.assertTrue(plan.footprint.issuperset(row[2] for row in plan.target_cells))
        for changes in ({"source_cells": list(plan.source_cells)},
                {"target_cells": tuple(reversed(plan.target_cells))},
                {"source_cells": (plan.source_cells[0],) * 2, "target_cells": (plan.target_cells[0],) * 2},
                {"target_cells": ((401, 400, plan.target_cells[0][2]), *plan.target_cells[1:])},
                {"source_cells": plan.source_cells * (river.MAX_CENTERS + 1), "target_cells": plan.target_cells * (river.MAX_CENTERS + 1)}):
            with self.subTest(changes=tuple(changes)), self.assertRaises(ValueError): replace(plan, **changes)
        sx, sy = 199, 50; src = (sx, sy, river.common._ordinal(sx, sy, 400))
        dst = (sx + 200, sy + 200, river.common._ordinal(sx + 200, sy + 200, 800))
        with self.assertRaises(ValueError): replace(plan, source_cells=(src,), target_cells=(dst,), held_effect_ordinals=())

    def test_native_derived_bank_and_path_counts_are_diagnostics_not_a_fitted_mask(self):
        plan = self.plan()
        for bank, expected in ((False, 0), (True, 1)):
            result = river._check_fields(plan, self.fields(plan, bank=bank), plan.protected_base)
            self.assertEqual(result["native_bank_changes"], expected)
            self.assertEqual(result["native_path_changes"], 1)

    def test_output_primary_mask_bank_locality_held_ford_and_protected_failures_refuse(self):
        plan = self.plan(); fields = self.fields(plan); center = plan.target_cells[0][2]
        outside = river.common._ordinal(500, 400, 800)
        cases = [("missing-center", self.altered(fields, 3, center, 0)),
                 ("extra-river", self.altered(fields, 3, outside, river.RIVER)),
                 ("outside-bank", self.altered(fields, 3, outside, river.LAND)),
                 ("unmeasured-bank", self.altered(fields, 3, river.common._ordinal(399, 399, 800), river.LAND | 0x80)),
                 ("compound-center", self.altered(fields, 3, center, river.RIVER | 0x80)),
                 ("held-ford", self.altered(fields, 3, plan.ford_ordinals[0], river.LAND)),
                 ("introduced-ford", self.altered(fields, 3, outside, river.FORD)),
                 ("outside-path", self.altered(fields, 6, outside, 0))]
        cases.extend(("held-plane-" + str(index), self.altered(fields, index, center, 1)) for index in (0, 1, 2, 4, 5))
        for name, changed in cases:
            with self.subTest(name=name), self.assertRaises(ValueError): river._check_fields(plan, changed, plan.protected_base)
        for index in range(len(plan.protected_base)):
            changed = list(plan.protected_base); changed[index] = (changed[index][0], "changed")
            with self.subTest(protected=index), self.assertRaises(ValueError): river._check_fields(plan, fields, tuple(changed))
        with self.assertRaises(ValueError): river._check_fields(plan, fields[:-1], plan.protected_base)

    def receipt(self, plan, name):
        fresh = name == "fresh"; count = len(plan.target_cells)
        producer = {"stock": (400, 1001), "fresh": (400, 1002), "reference": (500, 1003)}[name]
        return {"schema": "legacy-river-worker/1", "phase": "fresh" if fresh else "stock",
            "source_profile": river.PROFILE, "active_size": 300, "source": plan.source_pin(), "numeric_base": plan.base_pin(),
            "native_sha256": native.NATIVE_SHA256, "center_count": count, "tick_count": 4 if fresh else plan.tick_limit,
            "action_count": 0 if fresh else 4 * count, "select_count": 0 if fresh else count, "path_or_refresh_calls": 0,
            "center_identity_sha256": plan.point_sha256, "canaries_all_true": True, "inputs_unchanged": True,
            "river_output_verified": True, "requires_process_retirement": True, "full_conversion_verified": False,
            "gameplay_verified": False, "rendering_verified": False,
            "producer": dict(zip(("pid", "creationFileTime"), producer)), "input": self.public_pin(self.output_paths["stock"]) if fresh else plan.base_pin(),
            "parent_stock_receipt": None, "converted": self.public_pin(self.output_paths[name])}

    def receipts(self, plan, mutate=None):
        rows = {name: self.receipt(plan, name) for name in self.output_paths}
        if mutate: mutate(rows)
        paths = {name: self.root / (name + ".json") for name in rows}
        def write(name): paths[name].write_text(json.dumps(rows[name]) + "\n", encoding="utf8")
        write("stock")
        if rows["fresh"]["parent_stock_receipt"] is None:
            rows["fresh"]["parent_stock_receipt"] = self.public_pin(paths["stock"])
        write("fresh"); write("reference")
        return paths, rows

    @contextmanager
    def output_readers(self, plan, *, variants=None, on_read=None):
        fields = {path: self.fields(plan) for path in self.output_paths.values()}
        if variants: fields.update(variants)
        def read(path):
            if on_read: on_read(Path(path))
            return fields[Path(path)]
        with patch.object(river.numeric, "_read_fields", side_effect=read), \
                patch.object(river.numeric, "_protected", return_value=plan.protected_base), \
                patch.object(objectives, "_require_invasion"):
            yield

    def verify(self, plan, paths):
        return river.check_legacy_river_pair(plan, paths["stock"], paths["fresh"], paths["reference"])

    def test_receipt_role_operation_counts_source_base_and_scope_are_typed(self):
        plan = self.plan(); valid = self.receipt(plan, "stock")
        river.validate_legacy_receipt(plan, valid, phase="stock")
        changes = {"active_size": True, "tick_count": True, "select_count": 0, "path_or_refresh_calls": 1,
                   "center_identity_sha256": "0" * 64, "canaries_all_true": False,
                   "requires_process_retirement": False, "gameplay_verified": True,
                   "source": plan.base_pin(), "numeric_base": plan.source_pin(),
                   "producer": {"pid": True, "creationFileTime": 1}}
        for key, value in changes.items():
            row = deepcopy(valid); row[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError): river.validate_legacy_receipt(plan, row, phase="stock")

    def test_three_real_file_identities_and_process_pairs_accept_without_claiming_retirement(self):
        plan = self.plan(); paths, _ = self.receipts(plan); before = set(self.root.iterdir())
        with self.output_readers(plan): result = self.verify(plan, paths)
        self.assertTrue(result["legacy_river_pair_verified"])
        self.assertTrue(result["independent_reference_verified"])
        self.assertFalse(result["full_conversion_verified"])
        self.assertNotIn("ownedJobClosed", result)
        self.assertEqual(set(self.root.iterdir()), before)
        # Same PID with different creation times is a distinct process pair;
        # these are metadata fixtures, not evidence that native processes ran.

    def test_fresh_parent_and_independent_reference_lineage_cannot_be_substituted(self):
        plan = self.plan()
        mutations = (lambda rows: rows["fresh"].update(input=plan.base_pin()),
                     lambda rows: rows["fresh"].update(parent_stock_receipt={"path": "wrong", "bytes": 1, "sha256": "0" * 64}),
                     lambda rows: rows["reference"].update(input=rows["stock"]["converted"]),
                     lambda rows: rows["reference"].update(producer=rows["stock"]["producer"]))
        for index, mutate in enumerate(mutations):
            paths, _ = self.receipts(plan, mutate)
            with self.subTest(case=index), self.output_readers(plan), self.assertRaises(ValueError): self.verify(plan, paths)

    def test_output_pins_and_all_seven_reference_fields_are_independently_rechecked(self):
        plan = self.plan()
        for key, value in (("sha256", "0" * 64), ("bytes", 1)):
            paths, _ = self.receipts(plan, lambda rows: rows["fresh"]["converted"].update({key: value}))
            with self.subTest(pin=key), self.output_readers(plan), self.assertRaises(ValueError): self.verify(plan, paths)
        paths, _ = self.receipts(plan)
        # Both path values satisfy individual locality, yet a different valid
        # reference endpoint must fail complete seven-field branch equality.
        variant = self.fields(plan, path_value=1)
        with self.output_readers(plan, variants={self.output_paths["reference"]: variant}), self.assertRaises(ValueError): self.verify(plan, paths)

    def test_aliasing_a_native_output_file_does_not_supply_an_independent_reference(self):
        plan = self.plan(); reference = self.output_paths["reference"]
        reference.unlink(); os.link(self.output_paths["stock"], reference)
        paths, _ = self.receipts(plan)
        with self.output_readers(plan), self.assertRaises(ValueError): self.verify(plan, paths)

    def test_receipt_drift_during_output_reads_refuses_after_full_checks(self):
        plan = self.plan(); paths, _ = self.receipts(plan); changed = []
        def drift(path):
            if not changed:
                with paths["stock"].open("a", encoding="utf8") as stream: stream.write(" ")
                changed.append(True)
        with self.output_readers(plan, on_read=drift), self.assertRaises(ValueError): self.verify(plan, paths)
        self.assertTrue(changed)

    def test_input_drift_refuses_before_receipts_or_outputs_are_read(self):
        plan = self.plan(); self.base.write_bytes(b"changed numeric base")
        with patch.object(river, "_read_receipt") as reader, self.assertRaises(ValueError):
            river.check_legacy_river_pair(plan, "stock.json", "fresh.json", "reference.json")
        reader.assert_not_called()

    def test_same_bytes_replacement_during_output_read_is_not_the_pinned_file(self):
        plan = self.plan(); paths, _ = self.receipts(plan)
        target = self.output_paths["stock"]; replacement = self.root / "replacement.map"
        replacement.write_bytes(target.read_bytes())
        self.assertNotEqual((replacement.stat().st_dev, replacement.stat().st_ino),
                            (target.stat().st_dev, target.stat().st_ino))
        original_hash = self.public_pin(target)["sha256"]; changed = []
        def swap(path):
            if path == target and not changed:
                replacement.replace(target); changed.append(True)
        with self.output_readers(plan, on_read=swap), self.assertRaises(ValueError): self.verify(plan, paths)
        self.assertTrue(changed)
        self.assertEqual(self.public_pin(target)["sha256"], original_hash)

    def test_later_output_read_cannot_mutate_an_already_checked_stock_file(self):
        plan = self.plan(); stock = self.output_paths["stock"]; original = stock.read_bytes()
        for trigger in ("fresh", "reference"):
            stock.write_bytes(original); paths, _ = self.receipts(plan); changed = []
            def drift(path):
                if path == self.output_paths[trigger] and not changed:
                    stock.write_bytes(original + b"late drift"); changed.append(True)
            with self.subTest(trigger=trigger), self.output_readers(plan, on_read=drift), self.assertRaises(ValueError):
                self.verify(plan, paths)
            self.assertTrue(changed)

    def test_actual_stock_loop_keeps_two_settle_ticks_and_every_ordered_mapper14_state(self):
        plan = self.plan(); events = []
        class Editor:
            selected = 14
            def set_player(self, player): events.append(("player", player))
            def start_action(self, mapper): events.append(("select", mapper)); return self.selected
            def action(self, *args): events.append(("action", args)); return -1
        class Ticks:
            def __init__(self): self.log = []
            def run(self, label, *, focus):
                events.append(("tick", focus)); self.log.append({"focus": focus})
        editor, ticks = Editor(), Ticks()
        outcome = native._apply_legacy_river_stock(editor, ticks, plan)
        first = plan.target_cells[0][:2]
        expected = [("player", 1), ("tick", first), ("tick", first)]
        for x, y, _ in plan.target_cells:
            expected.append(("select", 14))
            for state in (1, 2, 2, 3):
                expected.extend((("action", (14, x, y, 1, 1, 0, 0, state)), ("tick", (x, y))))
        self.assertEqual(events, expected)
        self.assertEqual(len(ticks.log), plan.tick_limit)
        self.assertEqual((outcome["action_count"], outcome["select_count"], outcome["negative_action_returns"]),
                         (4 * len(plan.target_cells), len(plan.target_cells), 4 * len(plan.target_cells)))
        events.clear(); editor.selected = 0; ticks = Ticks()
        with self.assertRaises(ValueError): native._apply_legacy_river_stock(editor, ticks, plan)
        self.assertFalse(any(kind == "action" for kind, *_ in events))
        self.assertEqual(len(ticks.log), 2)

    def test_legacy_tick_admission_precedes_buffers_and_normal_budgets_remain_unchanged(self):
        plan = self.plan(); editor = object()
        # A deliberately corrupted typed instance exercises the worker's own
        # resource guard, separately from the dataclass constructor's refusal.
        oversized = object.__new__(river.LegacyRiverPlan)
        for name in plan.__dataclass_fields__: object.__setattr__(oversized, name, getattr(plan, name))
        object.__setattr__(oversized, "target_cells", (plan.target_cells[0],) * (river.MAX_CENTERS + 1))
        with patch.object(native._Ticks, "__init__", return_value=None) as allocate:
            for invalid in (None, {"target_cells": plan.target_cells}, oversized):
                with self.subTest(invalid=type(invalid).__name__), self.assertRaises(ValueError):
                    native._LegacyRiverTicks(editor, invalid)
            allocate.assert_not_called()
            selected = native._LegacyRiverTicks(editor, plan)
            allocate.assert_called_once_with(editor, active_size=300)
            self.assertEqual((selected.tick_limit, selected.time_limit), (plan.tick_limit, 40))
        tiny = {**native._TICK_SPEC, "memory": 8, "radar": 8, "selected": 8}
        for old_plan, limit in ((None, 13), (frames.river_test_plan("single"), 13),
                                (frames.river_test_plan("straight3"), 18)):
            calls = []
            class OrdinaryEditor:
                def bind(self, *args):
                    def leaf(*values): calls.append(True); return 0
                    return leaf
            with self.subTest(limit=limit), patch.object(native, "_TICK_SPEC", tiny):
                ordinary = native._Ticks(OrdinaryEditor(), river=old_plan)
                self.assertEqual((ordinary.tick_limit, ordinary.time_limit), (limit, 25))
                for number in range(limit): ordinary.run("bounded-" + str(number))
                with self.assertRaises(ValueError): ordinary.run("excess")
                self.assertEqual(len(calls), limit)
                expired = native._Ticks(OrdinaryEditor(), river=old_plan); expired.started -= 26
                with self.assertRaises(ValueError): expired.run("expired")
                self.assertEqual(len(calls), limit)

    def test_readonly_cli_requires_the_independent_reference_and_has_no_output_argument(self):
        args = ["--source", "source.map", "--base", "base.map", "--source-profile", river.PROFILE,
                "--source-sha256", "a" * 64, "--base-sha256", "b" * 64,
                "--stock-receipt", "stock.json", "--fresh-receipt", "fresh.json", "--reference-receipt", "reference.json"]
        plan = object()
        with patch.object(river, "prepare_legacy_river", return_value=plan), \
                patch.object(river, "check_legacy_river_pair", return_value={"legacy_river_pair_verified": True}) as verify, \
                redirect_stdout(io.StringIO()):
            self.assertEqual(river.main(args), 0)
            verify.assert_called_once_with(plan, Path("stock.json"), Path("fresh.json"), Path("reference.json"))
        for invalid in (args[:-2], [*args, "--output", "not-allowed.map"]):
            with self.subTest(args=invalid), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit): river.main(invalid)

    def test_native_cli_dispatch_is_explicit_and_unused_river_arguments_refuse(self):
        base = ["--game-root", "game", "--source", "source.map", "--staged", "staged.map", "--working-dir", "owned",
                "--source-sha256", "a" * 64, "--staged-sha256", "b" * 64]
        river_args = ["--legacy-river-base", "base.map", "--legacy-river-base-sha256", "c" * 64]
        common = dict(game_root=Path("game"), source=Path("source.map"), expected_source_sha256="a" * 64,
                      staged=Path("staged.map"), expected_staged_sha256="b" * 64, working_dir=Path("owned"))
        with patch.object(native, "replay_staged_invasion", return_value={}) as normal, \
                patch.object(native, "replay_legacy_numeric_close", return_value={}) as numeric, \
                patch.object(native, "replay_legacy_river", return_value={}) as legacy, \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(native.main(base), 0)
            normal.assert_called_once_with(**common, active_size=400)
            numeric.assert_not_called(); legacy.assert_not_called()
            self.assertEqual(native.main([*base, "--active-size", "300", "--legacy-numeric-close"]), 0)
            numeric.assert_called_once_with(**common, active_size=300)
            self.assertEqual(native.main([*base, "--active-size", "300", "--legacy-river-stock", *river_args]), 0)
            legacy.assert_called_once_with(**common, active_size=300, base=Path("base.map"),
                expected_base_sha256="c" * 64, stock_receipt=None, fresh=False)
            self.assertEqual(native.main([*base, "--active-size", "300", "--legacy-river-fresh", *river_args,
                                          "--legacy-river-stock-receipt", "stock.json"]), 0)
            self.assertEqual(legacy.call_count, 2)
            self.assertEqual(legacy.call_args.kwargs, {**common, "active_size": 300, "base": Path("base.map"),
                "expected_base_sha256": "c" * 64, "stock_receipt": Path("stock.json"), "fresh": True})
            before = (normal.call_count, numeric.call_count, legacy.call_count)
            for invalid in ([*base, *river_args], [*base, "--legacy-numeric-close", *river_args],
                            [*base, "--legacy-river-stock-receipt", "unused.json"],
                            [*base, "--legacy-river-stock"], [*base, "--legacy-river-fresh"]):
                with self.subTest(invalid=invalid): self.assertEqual(native.main(invalid), 1)
                self.assertEqual((normal.call_count, numeric.call_count, legacy.call_count), before)
            for flags in (("--legacy-river-stock", "--legacy-river-fresh"),
                          ("--legacy-numeric-close", "--legacy-river-stock")):
                with self.subTest(flags=flags), self.assertRaises(SystemExit): native.main([*base, *flags])
                self.assertEqual((normal.call_count, numeric.call_count, legacy.call_count), before)

    def test_native_worker_requires_each_digest_before_native_pin_or_editor_startup(self):
        good = dict(game_root=self.root / "unread-game", source=self.source,
                    expected_source_sha256="a" * 64, staged=self.root / "staged.map", expected_staged_sha256="b" * 64,
                    working_dir=self.root / "not-created", base=self.base, expected_base_sha256="c" * 64, active_size=300)
        with patch.object(native, "_require_windows_x64") as windows, \
                patch.object(native, "_native_pin") as pin, patch.object(native, "NativeEditor") as editor:
            for key in ("expected_source_sha256", "expected_staged_sha256", "expected_base_sha256"):
                for invalid in (None, "short", "A" * 64):
                    with self.subTest(key=key, invalid=invalid), self.assertRaises(ValueError):
                        native.replay_legacy_river(**{**good, key: invalid})
                    windows.assert_not_called(); pin.assert_not_called(); editor.assert_not_called()
            self.assertFalse(good["working_dir"].exists())


if __name__ == "__main__": unittest.main()
