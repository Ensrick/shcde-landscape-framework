"""Synthetic numeric planes and real file bindings; no engine/Root proof claims.

Classifier/model tests execute actual planner code on complete generated planes.
Factory tests explicitly double the already-qualified keep/decoder leaves while
retaining actual JSON pin readers and file identity bookends. The doubles are
not new native availability, OS lifetime, source CRC or owner qualifications.
"""
from contextlib import contextmanager
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import sh1de_legacy_marsh_plan as subject


class LegacyMarshPlanTests(unittest.TestCase):
    POINTS = ((180, 190), (200, 200), (220, 210), (240, 220))

    @classmethod
    def setUpClass(cls):
        cls.source_dry = tuple(value.to_bytes(width, "little") * subject.height.SOURCE_CELLS
                               for value, (_, width) in zip(subject.DRY[:7], subject.numeric.FIELDS, strict=True))
        cls.base_dry = tuple(value.to_bytes(width, "little") * subject.height.TARGET_CELLS
                             for value, (_, width) in zip((*subject.DRY[:7], 0, 0), subject.keep.FIELDS, strict=True))
        cls.source_occ = (bytes(subject.height.SOURCE_CELLS * 2),) * 4
        cls.base_occ = (bytes(subject.height.TARGET_CELLS * 2),) * 4
        cls.aux = tuple(bytes(extent) for _, _, extent in subject.keep.AUX)
        cls.role = struct.pack("<II", 3, 1) + bytes(18)
        cls.protected = tuple((identity, 0, 0, 0, hashlib.sha256(b"").hexdigest())
                              for identity in (*subject.keep.PROTECTED, 3012, 4013))

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.base, self.source, self.fresh = (self.root / name for name in ("base.map", "source.map", "fresh.map"))
        for path in (self.base, self.source, self.fresh):
            path.write_bytes(path.name.encode())

    @staticmethod
    def source_at(x, y):
        return subject.keep.keep._ordinal(x, y)

    @staticmethod
    def target_at(x, y):
        return subject.height.crusader_cell_ordinal(x + 200, y + 200)

    @staticmethod
    def changed(fields, number, at, value, *, source=False):
        rows = list(fields)
        width = (subject.numeric.FIELDS if source else subject.keep.FIELDS)[number][1]
        raw = bytearray(rows[number]); raw[at * width:(at + 1) * width] = value.to_bytes(width, "little")
        rows[number] = bytes(raw)
        return tuple(rows)

    def source_fields(self, points=None):
        result = self.source_dry
        for xy in self.POINTS if points is None else points:
            result = self.changed(result, 3, self.source_at(*xy), subject.MARSH[3], source=True)
        return result

    def derive(self, *, source=None, source_occ=None, base=None, base_occ=None,
               kept=None, kept_occ=None, geometry=frozenset(), marker=frozenset()):
        return subject._derive_cells(self.source_fields() if source is None else source,
            self.source_occ if source_occ is None else source_occ,
            self.base_dry if base is None else base, self.base_occ if base_occ is None else base_occ,
            self.base_dry if kept is None else kept, self.base_occ if kept_occ is None else kept_occ,
            geometry, marker)

    def model(self):
        cells, held, census = self.derive()
        bindings = tuple(subject.ford._Binding.read(path) for path in (self.base, self.source, self.fresh))
        return subject.LegacyMarshPlan(bindings, self.base, self.source, self.fresh,
            self.base_dry, self.aux, self.protected, self.role, cells, held,
            frozenset(), (frozenset(), frozenset()), tuple((i + 1, 1000 + i) for i in range(11)), census)

    def test_exact_tuple_order_and_source_derived_sorted_mask(self):
        cells, held, census = self.derive()
        self.assertEqual(len(cells), 4)
        self.assertEqual(held, ())
        self.assertEqual([row[1] for row in cells], sorted(self.target_at(*xy) for xy in self.POINTS))
        self.assertTrue(all(row[2] == subject.MARSH for row in cells))
        self.assertEqual(dict(census)["prekeep_candidates"], 4)
        self.assertEqual(dict(census)["postkeep_candidates"], 4)
        adjacent = self.source_fields(((200, 200), (201, 200)))
        self.assertEqual(len(self.derive(source=adjacent)[0]), 2)

    def test_all_source_marsh_bits_have_a_preserved_hold_reason(self):
        source = self.source_fields()
        outside = self.source_at(199, 0)
        source = self.changed(source, 3, outside, subject.MARSH[3], source=True)
        source = self.changed(source, 3, self.source_at(*self.POINTS[0]), subject.MARSH[3] | 1, source=True)
        cells, held, census = self.derive(source=source)
        self.assertEqual(len(cells), 3)
        self.assertEqual(dict(census)["source_marsh_centers"], 5)
        self.assertIn((outside, None, "outside-active300"), held)
        self.assertIn("unmeasured-source-marsh-tuple", [row[2] for row in held])

    def test_center_occupancy_and_each_complete_neighbor_tuple_are_fail_closed(self):
        before, after = self.source_at(*self.POINTS[0]), self.target_at(*self.POINTS[0])
        for number in range(4):
            source_occ = list(self.source_occ); raw = bytearray(source_occ[number])
            struct.pack_into("<H", raw, before * 2, 9); source_occ[number] = bytes(raw)
            cells, held, _ = self.derive(source_occ=tuple(source_occ))
            self.assertEqual(len(cells), 3)
            self.assertIn((before, after, "source-center-occupied"), held)
        neighbor = self.source_at(self.POINTS[0][0] + 1, self.POINTS[0][1])
        for number, value in ((0, 2), (1, 9), (2, 9), (3, subject.river.RIVER), (4, 1), (5, 0), (6, 0)):
            source = self.changed(self.source_fields(), number, neighbor, value, source=True)
            with self.subTest(field=number):
                self.assertIn((before, after, "unmeasured-source-radius-one"), self.derive(source=source)[1])
        target_neighbor = self.target_at(self.POINTS[0][0] + 1, self.POINTS[0][1])
        for which in ("base", "kept"):
            changed = self.changed(self.base_dry, 6, target_neighbor, 0)
            reason = "prekeep-radius-one-not-dry" if which == "base" else "native-kept-radius-one-not-dry"
            with self.subTest(target=which):
                self.assertIn((before, after, reason), self.derive(**{which: changed})[1])

    def test_active_radius_one_and_unrelated_target_palette(self):
        source = self.source_fields((*self.POINTS, (199, 50)))
        self.assertIn("radius-one-exits-active300", [row[2] for row in self.derive(source=source)[1]])
        # Unselected native padding/high palettes are not a global rejection.
        other = subject.height.crusader_cell_ordinal(399, 0)
        base = self.changed(self.base_dry, 3, other, 0x8080)
        base = self.changed(base, 1, other, 20)
        self.assertEqual(len(self.derive(base=base)[0]), 4)

    def test_geometry_marker_holds_union_without_double_counting(self):
        targets = [self.target_at(*xy) for xy in self.POINTS]
        cells, held, census = self.derive(geometry=frozenset(targets[:2]), marker=frozenset(targets[1:3]))
        self.assertEqual([row[1] for row in cells], [targets[3]])
        self.assertEqual(len(held), 3)
        self.assertEqual(dict(census)["geometry_holds"], 2)
        self.assertEqual(dict(census)["marker_holds"], 2)
        self.assertIn("keep-geometry-and-3036-support", [row[2] for row in held])

    def test_keep_support_unions_warm_and_fresh_in_correct_offset_domains(self):
        shape = subject.keep._stencil((400, 400))
        warm = [bytearray(raw) for raw in self.aux]
        fresh = [bytearray(raw) for raw in self.aux]
        struct.pack_into("<H", warm[0], 7 * 2, 9)
        struct.pack_into("<H", fresh[0], 11 * 2, 2)
        fresh[1][700000] = 3  # Byte offset; deliberately beyond terrain ordinal range.
        geometry, support = subject._support(SimpleNamespace(stencil=shape, auxiliary=self.aux),
                                             (tuple(map(bytes, warm)), tuple(map(bytes, fresh))))
        self.assertEqual(len(geometry), 861)
        self.assertEqual(support, (frozenset((7, 11)), frozenset((700000,))))
        with self.assertRaises(ValueError):
            subject._support(SimpleNamespace(stencil=shape, auxiliary=self.aux), ((b"", b""),))

    def test_immutable_model_mask_tick_limit_and_logic_only_expected_fields(self):
        plan = self.model()
        before = plan.base_fields
        expected = plan.expected_fields()
        selected = {row[1] for row in plan.cells}
        differences = {i for i, ((a,), (b,)) in enumerate(zip(struct.iter_unpack("<I", before[3]),
                            struct.iter_unpack("<I", expected[3]), strict=True)) if a != b}
        self.assertEqual(differences, selected)
        self.assertTrue(all(struct.unpack_from("<I", expected[3], at * 4)[0] == subject.MARSH[3] for at in selected))
        self.assertTrue(all(a == b for i, (a, b) in enumerate(zip(before, expected, strict=True)) if i != 3))
        raw = b"".join(struct.pack("<I", at) for at in sorted(selected))
        self.assertEqual(plan.mask_sha256, hashlib.sha256(raw).hexdigest())
        self.assertEqual(plan.tick_limit, 18)
        self.assertFalse(plan.as_dict()["keep_after_marsh_qualified"])
        for key in ("full_conversion_verified", "gameplay_verified", "rendering_verified", "source_units_replayed"):
            self.assertFalse(plan.as_dict()[key])
        with self.assertRaises((AttributeError, TypeError)):
            plan.cells = ()

    def test_model_refuses_mutability_bad_lineage_overlap_and_work_ceiling(self):
        plan = self.model()
        for updates in ({"base_fields": list(plan.base_fields)}, {"cells": plan.cells + plan.cells[:1]},
                        {"role": b""}, {"protected": plan.protected[:-1]},
                        {"inherited_producers": plan.inherited_producers[:-1]},
                        {"inherited_producers": plan.inherited_producers[:-1] + plan.inherited_producers[:1]},
                        {"geometry_support": frozenset((plan.cells[0][1],))},
                        {"keep_aux_support": (frozenset(), frozenset((1024000,)))},
                        {"census": (("source_marsh_centers", 0),)}):
            with self.subTest(updates=list(updates)), self.assertRaises(ValueError):
                replace(plan, **updates)
        with patch.object(subject, "MAX_CELLS", 3), self.assertRaises(ValueError):
            self.derive()
        with patch.object(subject, "MAX_CELLS", 3), self.assertRaises(ValueError):
            replace(plan)

    def test_model_bookend_refuses_same_bytes_replaced_file_identity(self):
        plan = self.model()
        other = self.root / "other.map"; other.write_bytes(self.base.read_bytes())
        os.replace(other, self.base)
        with self.assertRaises(ValueError):
            plan.require_unchanged()

    @staticmethod
    def pin(path):
        return subject.ford._Binding.read(path).public()

    def factory_fixture(self):
        keep_inputs = self.root / "keep-inputs.json"; keep_inputs.write_text('{"fixture":true}')
        receipts = {}; outputs = {}; records = {}
        for i, phase in enumerate(subject.keep.PHASES):
            output = self.root / (phase + ".map"); output.write_text(phase)
            record = {"producer": {"pid": i + 100, "creationFileTime": i + 10000}, "converted": self.pin(output)}
            receipt = self.root / (phase + ".json"); receipt.write_text(json.dumps(record))
            receipts[phase], outputs[phase], records[phase] = receipt, output, record
        inputs = self.root / "marsh-inputs.json"
        value = {"schema": "legacy-marsh-inputs/1", "keep_inputs": self.pin(keep_inputs),
                 "keep_receipts": {phase: self.pin(path) for phase, path in receipts.items()}}
        inputs.write_text(json.dumps(value))
        model = SimpleNamespace(base=self.base, source=self.source, fields=self.base_dry, auxiliary=self.aux,
            bindings=tuple(subject.ford._Binding.read(path) for path in (keep_inputs, self.base, self.source)),
            inherited_producers=tuple((i + 1, i + 1000) for i in range(6)), stencil=subject.keep._stencil((400, 400)))
        completion = {"legacy_keep_verified": True, "independent_reference_verified": True,
                      "fresh_output": records["fresh"]["converted"]}
        return SimpleNamespace(inputs=inputs, value=value, keep_inputs=keep_inputs, receipts=receipts,
            outputs=outputs, records=records, model=model, completion=completion)

    @contextmanager
    def factory_leaves(self, fixture, *, completion=None, auxiliary=None):
        with patch.object(subject.keep, "prepare_legacy_keep", return_value=fixture.model) as prepare, \
             patch.object(subject.keep, "check_legacy_keep_completion", side_effect=completion,
                          return_value=fixture.completion) as completed, \
             patch.object(subject.keep, "_fields", return_value=self.base_dry), \
             patch.object(subject.keep, "_aux", side_effect=auxiliary, return_value=self.aux), \
             patch.object(subject, "_protected", return_value=self.protected), \
             patch.object(subject.keep, "_role", return_value=self.role), \
             patch.object(subject.numeric, "_require_clean_template"), \
             patch.object(subject.ford, "_read_source", return_value=(self.source_fields(), self.source_occ)), \
             patch.object(subject.ford, "_target_occupancy", return_value=self.base_occ):
            yield prepare, completed

    def test_factory_authenticates_keep_chain_and_keeps_original_ford_as_base(self):
        fixture = self.factory_fixture()
        with self.factory_leaves(fixture) as (prepare, completed):
            plan = subject.prepare_legacy_marsh(fixture.inputs)
        prepare.assert_called_once_with(fixture.keep_inputs)
        completed.assert_called_once_with(fixture.model, fixture.receipts)
        self.assertEqual(plan.base, self.base)
        self.assertEqual(plan.kept_fresh, fixture.outputs["fresh"])
        self.assertNotEqual(plan.base, plan.kept_fresh)
        self.assertEqual(len(plan.inherited_producers), 11)
        self.assertTrue(set(fixture.outputs.values()).issubset({row.path for row in plan.bindings}))
        plan.require_unchanged()

    def test_factory_wrong_nested_hash_or_missing_receipt_refuses_before_keep_reads(self):
        for failure in ("keep_inputs", "receipt", "missing"):
            fixture = self.factory_fixture()
            if failure == "keep_inputs": fixture.value["keep_inputs"]["sha256"] = "0" * 64
            if failure == "receipt": fixture.value["keep_receipts"]["reference-fresh"]["sha256"] = "0" * 64
            if failure == "missing": del fixture.value["keep_receipts"]["control"]
            fixture.inputs.write_text(json.dumps(fixture.value))
            with self.factory_leaves(fixture) as (prepare, _), self.assertRaises(ValueError):
                subject.prepare_legacy_marsh(fixture.inputs)
            prepare.assert_not_called()

    def test_factory_refuses_reused_inherited_lifetime_or_unqualified_completion(self):
        fixture = self.factory_fixture()
        fixture.records["control"]["producer"] = {"pid": 1, "creationFileTime": 1000}
        fixture.receipts["control"].write_text(json.dumps(fixture.records["control"]))
        fixture.value["keep_receipts"]["control"] = self.pin(fixture.receipts["control"])
        fixture.inputs.write_text(json.dumps(fixture.value))
        with self.factory_leaves(fixture), self.assertRaises(ValueError):
            subject.prepare_legacy_marsh(fixture.inputs)
        fixture = self.factory_fixture(); fixture.completion["independent_reference_verified"] = False
        with self.factory_leaves(fixture), self.assertRaises(ValueError):
            subject.prepare_legacy_marsh(fixture.inputs)

    def test_factory_late_receipt_or_output_mutation_is_rejected_by_real_bindings(self):
        fixture = self.factory_fixture()
        def completion(*_args):
            record = dict(fixture.records["control"], changed_after_authentication=True)
            fixture.receipts["control"].write_text(json.dumps(record))
            return fixture.completion
        with self.factory_leaves(fixture, completion=completion), self.assertRaises(ValueError):
            subject.prepare_legacy_marsh(fixture.inputs)
        fixture = self.factory_fixture()
        def auxiliary(path):
            if Path(path) == fixture.outputs["reference-fresh"]:
                fixture.outputs["control"].write_text("changed after binding")
            return self.aux
        with self.factory_leaves(fixture, auxiliary=auxiliary), self.assertRaises(ValueError):
            subject.prepare_legacy_marsh(fixture.inputs)


if __name__ == "__main__":
    unittest.main()
