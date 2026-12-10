"""Focused pure proposal contracts; no native DLL or proprietary map fixture."""
import contextlib
import ctypes
import io
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_legacy_numeric as numeric
import shcde_native_replay as native


class NumericProposalTests(unittest.TestCase):
    def planes(self):
        visual = bytearray(80400); current = bytearray(b"\x08" * 80400); default = bytearray(current)
        logic = bytearray(80400 * 4)
        source = numeric.height._source_cell_ordinal(200, 200)
        target = numeric.height.crusader_cell_ordinal(400, 400)
        visual[source] = 10; current[source] = default[source] = 156
        visual[source + 1] = 32; current[source + 1] = 0
        struct.pack_into("<I", logic, (source + 1) * 4, 0x100000)
        return visual, logic, current, default, source, target

    def test_initial_holds_max_until_later_and_does_not_transport_effect(self):
        visual, logic, current, default, _, target = self.planes()
        inputs = tuple(bytes(value) for value in (visual, logic, current, default))
        first, final, maxima, held, physical = numeric._visual_planes(*inputs, bytes(320800))
        self.assertEqual((first[target], final[target], first[target + 1], final[target + 1]), (0, 8, 0, 0))
        self.assertEqual(maxima, (target,)); self.assertEqual(held, (target + 1,))
        self.assertEqual(dict(physical)["river"], 1)
        self.assertEqual(inputs, tuple(bytes(value) for value in (visual, logic, current, default)))
        # This one-cell contract deliberately does not depend on a shipped224 count.
        self.assertEqual(sum(first), 0); self.assertEqual(sum(final), 8)

    def test_unknown_full_storage_visual_and_unmeasured_tuples_refuse(self):
        visual, logic, current, default, source, _ = self.planes()
        for change in ("padding", "max", "effect"):
            v, l, c, d = (bytearray(value) for value in (visual, logic, current, default))
            if change == "padding": v[0] = 16
            elif change == "max": c[source] = 155
            else: struct.pack_into("<I", l, (source + 1) * 4, 0x100080)
            with self.subTest(change=change), self.assertRaises(ValueError):
                numeric._visual_planes(*(bytes(x) for x in (v, l, c, d)), bytes(320800))

    def plan(self, root):
        source, template = root / "source.map", root / "template.map"
        source.write_bytes(b"source"); template.write_bytes(b"template")
        for name in ("initial.map", "before.map", "fresh.map"):
            (root / name).write_bytes(b"distinct owned identity")
        fields = (bytes(320800), b"\x08" * 320800, b"\x08" * 320800,
                  bytes(1283200), bytes(320800), bytes(641600), bytes(320800))
        final = bytearray(fields[0]); final[10] = 8
        return numeric.LegacyNumericPlan(source, template, numeric.maps.signature(source.lstat()),
            numeric.maps.signature(template.lstat()), fields, bytes(final), (10,), (), (), ("protected",))

    def test_unstable_initial_pair_refuses_before_any_later_write(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve(); plan = self.plan(root)
            drift = list(plan.initial_fields); drift[6] = b"\x01" + drift[6][1:]
            def read(path): return tuple(drift) if Path(path).name == "fresh.map" else plan.initial_fields
            with patch.object(numeric, "_read_fields", side_effect=read), patch.object(numeric, "_write") as writer:
                with self.assertRaisesRegex(ValueError, "not stable"):
                    numeric.stage_legacy_maximum(plan, root / "initial.map", root / "before.map", root / "fresh.map", root / "out.map")
                writer.assert_not_called()

    def test_later_write_changes_only_visual_and_keeps_native_derived_fields(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve(); plan = self.plan(root)
            output = root / "out.map"
            after = (plan.final_visual, *plan.initial_fields[1:])
            def read(path): return after if Path(path) == output else plan.initial_fields
            with patch.object(numeric, "_read_fields", side_effect=read), \
                    patch.object(numeric, "_protected", return_value=plan.protected_template), \
                    patch.object(native, "check_saved_ground", return_value=1196) as ground, \
                    patch.object(numeric, "_write", return_value={}) as writer:
                numeric.stage_legacy_maximum(plan, root / "initial.map", root / "before.map", root / "fresh.map", output)
                self.assertEqual(writer.call_args.args[3], {3037: plan.final_visual})
                ground.assert_called_once_with(root / "initial.map", root / "before.map", root / "fresh.map", active_size=300)

    def test_input_drift_refuses_before_writer(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve(); plan = self.plan(root)
            plan.source.write_bytes(b"changed source")
            with patch.object(numeric.rewrite, "rewrite_map") as writer:
                with self.assertRaisesRegex(ValueError, "changed"):
                    numeric.stage_legacy_numeric(plan, root / "out.map")
                writer.assert_not_called()

    def test_large_opaque_native_record_is_streamed_without_decode(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder).resolve() / "template.map"; path.write_bytes(b"opaque native bytes")
            rows = [{"id": section, "stored_bytes": 1, "absolute_offset": 0, "compression_flag": 1,
                     "uncompressed_bytes": 11680000 if section == 3015 else 1}
                    for section in numeric._STORED_PROTECTED]
            def scalar(path, section, **options):
                self.assertIn(section, numeric._SCALAR_PROTECTED)
                self.assertEqual(options["max_section_bytes"], 4096)
                return b"\0\0\0\0", {"crc_verified": False, "raw_size_validated": True}
            with patch.object(numeric.rewrite, "inspect_file", return_value={"sections": rows}), \
                    patch.object(numeric.rewrite, "read_section", side_effect=scalar):
                self.assertEqual(len(numeric._protected(path)), 13)

    def test_same_native_file_cannot_be_reused_as_a_stable_pair(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve(); plan = self.plan(root)
            with self.assertRaisesRegex(ValueError, "distinct"):
                numeric.check_numeric_pair(plan, root / "initial.map", root / "before.map", root / "before.map")

    def test_unobserved_coarse_stone_context_refuses(self):
        visual, logic, current, default, source, _ = self.planes()
        visual[source] = 64; current[source] = default[source] = 77
        with self.assertRaisesRegex(ValueError, "coarse-stone"):
            numeric._visual_planes(*(bytes(value) for value in (visual, logic, current, default)), bytes(320800))

    def test_failed_prepublication_semantic_check_leaves_no_final_output(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve(); plan = self.plan(root); output = root / "out.map"
            def write(base, draft, replacements, **options):
                Path(draft).write_bytes(b"owned completed draft")
                return {"output": str(draft)}
            with patch.object(numeric.rewrite, "rewrite_map", side_effect=write), \
                    patch.object(numeric, "_read_fields", return_value=()):
                with self.assertRaisesRegex(ValueError, "unselected"):
                    numeric.stage_legacy_numeric(plan, output)
            self.assertFalse(output.exists())
            self.assertEqual(list(root.glob(".legacy-numeric-*.map")), [])

    def test_existing_fixed_uuid_draft_refusal_preserves_foreign_bytes(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve(); plan = self.plan(root); output = root / "out.map"
            draft = root / ".legacy-numeric-fixed.map"; draft.write_bytes(b"foreign preexisting draft")
            with patch.object(numeric.uuid, "uuid4", return_value=SimpleNamespace(hex="fixed")):
                with self.assertRaises(ValueError):
                    numeric.stage_legacy_numeric(plan, output)
            self.assertEqual(draft.read_bytes(), b"foreign preexisting draft")
            self.assertFalse(output.exists())

    def test_final_link_collision_preserves_winner_and_cleans_only_created_draft(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve(); plan = self.plan(root); output = root / "out.map"
            def write(base, draft, replacements, **options):
                Path(draft).write_bytes(b"owned complete draft")
                return {"output": str(draft)}
            def collision(source, target):
                Path(target).write_bytes(b"independent winner")
                raise FileExistsError("concurrent winner")
            with patch.object(numeric.uuid, "uuid4", return_value=SimpleNamespace(hex="fixed")), \
                    patch.object(numeric.rewrite, "rewrite_map", side_effect=write), \
                    patch.object(numeric, "_read_fields", return_value=plan.initial_fields), \
                    patch.object(numeric, "_protected", return_value=plan.protected_template), \
                    patch.object(numeric.os, "link", side_effect=collision):
                with self.assertRaises(FileExistsError):
                    numeric.stage_legacy_numeric(plan, output)
            self.assertEqual(output.read_bytes(), b"independent winner")
            self.assertFalse((root / ".legacy-numeric-fixed.map").exists())

    def test_replaced_draft_identity_is_not_deleted_on_later_refusal(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve(); plan = self.plan(root); output = root / "out.map"
            replacement = root / "replacement.map"; replacement.write_bytes(b"foreign replacement")
            draft = root / ".legacy-numeric-fixed.map"
            def write(base, target, replacements, **options):
                Path(target).write_bytes(b"owned complete draft")
                return {"output": str(target)}
            def refuse(path):
                replacement.replace(path)
                raise ValueError("later semantic refusal")
            with patch.object(numeric.uuid, "uuid4", return_value=SimpleNamespace(hex="fixed")), \
                    patch.object(numeric.rewrite, "rewrite_map", side_effect=write), \
                    patch.object(numeric, "_read_fields", side_effect=refuse):
                with self.assertRaisesRegex(ValueError, "semantic refusal"):
                    numeric.stage_legacy_numeric(plan, output)
            self.assertEqual(draft.read_bytes(), b"foreign replacement")
            self.assertFalse(output.exists())

    def test_cli_verify_is_readonly_and_rejects_unused_phase_arguments(self):
        base = ["--source", "source.map", "--template", "template.map", "--source-profile", numeric.PROFILE]
        plan = Mock(); plan.as_dict.return_value = {"full_map_converted": False}
        with patch.object(numeric, "prepare_legacy_numeric", return_value=plan), \
                patch.object(numeric, "check_numeric_pair") as verify, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(numeric.main(["verify-maximum", *base, "--initial-stage", "initial.map", "--before", "first.map", "--fresh", "fresh.map"]), 0)
            self.assertTrue(verify.call_args.kwargs["maximum"])
        with patch.object(numeric, "prepare_legacy_numeric") as prepare, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(numeric.main(["initial", *base, "--output", "out.map", "--before", "unused.map"]), 1)
            prepare.assert_not_called()

    def test_new_worker_role_is_explicit_and_old_default_dispatch_unchanged(self):
        base = ["--game-root", "game", "--source", "source.map", "--staged", "staged.map", "--working-dir", "owned",
                "--source-sha256", "a" * 64, "--staged-sha256", "b" * 64]
        with patch.object(native, "replay_staged_invasion", return_value={}) as original, \
                patch.object(native, "replay_legacy_numeric_close", return_value={}) as numeric_close, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(native.main(base), 0)
            original.assert_called_once(); numeric_close.assert_not_called()
            self.assertEqual(original.call_args.kwargs["active_size"], 400)
            self.assertEqual(native.main(base + ["--active-size", "300", "--legacy-numeric-close"]), 0)
            numeric_close.assert_called_once(); self.assertEqual(numeric_close.call_args.kwargs["active_size"], 300)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            native.main(base + ["--legacy-numeric-close", "--archer-step", "place"])

    def test_worker_rejects_non300_before_any_native_pin_or_load(self):
        with patch.object(native, "_require_windows_x64"), patch.object(native, "_native_pin") as pin:
            with self.assertRaisesRegex(ValueError, "active300"):
                native.replay_legacy_numeric_close(game_root="game", source="source.map", expected_source_sha256="a" * 64,
                    staged="stage.map", expected_staged_sha256="b" * 64, working_dir="owned", active_size=400)
            pin.assert_not_called()


if __name__ == "__main__":
    with patch.object(ctypes, "WinDLL", create=True, side_effect=AssertionError("Native loading forbidden")):
        unittest.main()
