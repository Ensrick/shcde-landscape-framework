"""Requirements checks use original tiny files, with no Unity or decoder load."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_requirements as verifier
import sh1de_importer as entry
import sh1de_importer_core as core
from test_local_installer import library, write


class RequirementsTests(unittest.TestCase):
    graphic_id = "sh1de:resource-v1/sprite/fixture"
    audio_id = "sh1de:resource-v1/audioclip/test"
    map_id = "sh1de:file-v1/map-test"

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.store = self.root / "store"
        self.revision = library(self.store / "revisions/fixture", self.root / "sh1")
        self.shc = self.root / "shc"
        self.shc.mkdir()
        self.source_manifest = self.revision / "sources/pack.json"
        self.source_manifest.parent.mkdir()
        self.audio = self.source_manifest.parent / "sound.fsb"
        self.audio.write_bytes(b"original tiny audio bank fixture")
        self.map = self.source_manifest.parent / "map.map"
        self.map.write_bytes(b"original tiny source map fixture")
        self.rows = [
            {"id": self.audio_id, "path": "sound.fsb", "sha256": verifier.bridge.sha_file(self.audio),
             "category": "audio", "format": "fmod-bank", "requires_conversion": True},
            {"id": self.map_id, "path": "map.map", "sha256": verifier.bridge.sha_file(self.map),
             "category": "map", "format": "sh1-map", "requires_conversion": True}]
        self.requirements = self.root / "mod-requirements.json"
        self.pin()
        self.require([self.graphic_id, self.audio_id, self.map_id])

    def pin(self):
        write(self.source_manifest, {"schema": 1, "pack_id": "sh1de:sources-v1", "source_game": "sh1de",
                                    "source_fingerprint": "fixture", "assets": self.rows})
        metadata = verifier.bridge.read_json(self.revision / "library.json")
        metadata.update(source_pack="sources", source_pack_manifest_sha256=verifier.bridge.sha_file(self.source_manifest))
        write(self.revision / "library.json", metadata)
        verifier.inventory.installer.select_revision(self.store, self.revision)
        write(self.shc / verifier.inventory.CONTENT_POINTER,
              {"schema": 1, "library_store": str(self.store), "selection": "current.json"})

    def require(self, ids, **extra):
        write(self.requirements, dict(schema=1, provider="sh1de:graphics-v1", assets=ids, **extra))

    def verify(self, **selector):
        return verifier.verify_requirements(requirements=self.requirements, **(selector or {"store": self.store}))

    def snapshot(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def test_all_families_join_actual_hashes_and_do_not_claim_conversion_or_runtime(self):
        before = self.snapshot()
        for selector in ({"store": self.store}, {"library": self.revision}, {"shc_root": self.shc}):
            with self.subTest(selector=selector):
                result = self.verify(**selector)
                self.assertTrue(result["ready"])
                self.assertTrue(result["requirements_satisfied"])
                self.assertEqual(result["verified_assets"], 3)
                self.assertEqual(result["requires_conversion"], 2)
                self.assertFalse(result["runtime_readiness_checked"])
                self.assertFalse(result["game_compatibility_verified"])
                self.assertEqual(result["library_manifest_pinned"], "library" not in selector)
                self.assertEqual(result["requirements_sha256"], verifier.bridge.sha_file(self.requirements))
                self.assertEqual(result["source_pack_manifest_sha256"], verifier.bridge.sha_file(self.source_manifest))
                self.assertEqual(result["pack_manifest_sha256"], verifier.bridge.sha_file(self.revision / "pack/pack.json"))
                self.assertEqual(result["library_manifest_sha256"], verifier.bridge.sha_file(self.revision / "library.json"))
                for row in result["assets"]:
                    self.assertEqual(row["status"], "verified")
                    self.assertEqual(row["sha256"], row["expected_sha256"])
        self.assertEqual(self.snapshot(), before)

    def test_missing_changed_and_missing_file_are_distinct_and_never_success(self):
        self.require([self.graphic_id, self.audio_id, self.map_id, "sh1de:file-v1/not-imported"])
        self.audio.write_bytes(b"corrupt bank")
        self.map.unlink()
        before = self.snapshot()
        result = self.verify()
        self.assertFalse(result["ready"])
        self.assertFalse(result["asset_payloads_verified"])
        self.assertEqual([x["status"] for x in result["assets"]], ["verified", "changed", "unreadable", "missing"])
        self.assertEqual(result["verified_assets"], 1)
        self.assertEqual(self.snapshot(), before)

    def test_only_requested_payloads_are_opened_and_missing_source_pack_is_explicit(self):
        self.require([self.graphic_id])
        actual = verifier._payload_hash
        with patch.object(verifier, "_payload_hash", wraps=actual) as hashing:
            self.assertTrue(self.verify()["ready"])
        self.assertEqual([c.args[0] for c in hashing.call_args_list], [self.revision / "pack/fixture.png"])
        metadata = verifier.bridge.read_json(self.revision / "library.json")
        del metadata["source_pack"]  # An orphan hash does not authenticate an absent pack.
        write(self.revision / "library.json", metadata)
        verifier.inventory.installer.select_revision(self.store, self.revision)
        self.require([self.audio_id])
        result = self.verify()
        self.assertEqual(result["assets"], [{"id": self.audio_id, "status": "missing"}])
        self.assertIsNone(result["source_pack_manifest_sha256"])

    def test_schema_ids_provider_duplicates_and_selector_ambiguity_are_refused(self):
        cases = [{"schema": True, "provider": "sh1de:graphics-v1", "assets": [self.graphic_id]},
                 {"schema": 1, "provider": "other:provider", "assets": [self.graphic_id]},
                 {"schema": 1, "provider": "sh1de:graphics-v1", "assets": []},
                 {"schema": 1, "provider": "sh1de:graphics-v1", "assets": [self.graphic_id, self.graphic_id]},
                 {"schema": 1, "provider": "sh1de:graphics-v1", "assets": [{"id": self.graphic_id}]},
                 {"schema": 1, "provider": "sh1de:graphics-v1", "assets": ["../escape"]}]
        for value in cases:
            with self.subTest(value=value):
                write(self.requirements, value)
                with self.assertRaises(ValueError): self.verify()
        self.require([self.graphic_id])
        with self.assertRaisesRegex(ValueError, "only one"):
            self.verify(store=self.store, library=self.revision)

    def test_tampered_pack_and_cross_family_duplicate_and_unsafe_path_are_refused(self):
        write(self.source_manifest, {"schema": 1, "pack_id": "sh1de:sources-v1", "assets": self.rows})
        with self.assertRaisesRegex(ValueError, "manifest changed"):
            self.verify()
        self.rows[0]["id"] = self.graphic_id
        self.pin()
        with self.assertRaisesRegex(ValueError, "Duplicate library asset"):
            self.verify()
        self.rows[0]["id"] = self.audio_id
        self.rows[0]["path"] = "../outside.fsb"
        self.pin()
        with self.assertRaisesRegex(ValueError, "Unsafe relative path"):
            self.verify()

    def test_library_and_requirements_drift_during_hashing_fail_closed(self):
        actual = verifier._payload_hash
        for changing in (self.revision / "library.json", self.requirements):
            original = changing.read_bytes()
            calls = []
            def change(path):
                value = actual(path)
                if not calls:
                    changing.write_bytes(original + b" ")
                    calls.append(True)
                return value
            with self.subTest(path=changing), patch.object(verifier, "_payload_hash", side_effect=change):
                with self.assertRaisesRegex(ValueError, "changed during verification"):
                    self.verify()
            changing.write_bytes(original)

    def test_current_pointer_can_advance_without_changing_selected_immutable_revision(self):
        actual = verifier._payload_hash
        calls = []
        def advance(path):
            value = actual(path)
            if not calls:
                write(self.store / "current.json", {"schema": 1, "library": "revisions/newer",
                                                    "manifest_sha256": "0" * 64})
                calls.append(True)
            return value
        with patch.object(verifier, "_payload_hash", side_effect=advance):
            result = self.verify()
        self.assertTrue(result["ready"])
        self.assertEqual(result["library"], str(self.revision))

    def test_missing_legacy_source_conversion_status_is_unknown(self):
        del self.rows[0]["requires_conversion"]
        self.pin()
        self.require([self.audio_id])
        result = self.verify()
        self.assertTrue(result["requirements_satisfied"])
        self.assertIsNone(result["assets"][0]["requires_conversion"])
        self.assertEqual(result["conversion_status_unknown"], 1)
        self.assertFalse(result["runtime_readiness_checked"])

    def test_no_library_is_read_only_and_source_only_requirements_provider_is_accepted(self):
        absent = self.root / "absent"
        result = self.verify(store=absent)
        self.assertFalse(result["ready"])
        self.assertEqual(result["status"], "no_library")
        self.assertFalse(absent.exists())
        write(self.requirements, {"schema": 1, "provider": "sh1de:sources-v1", "assets": [self.audio_id]})
        self.assertTrue(self.verify()["ready"])

    def test_headless_cli_dispatch_success_failure_usage_and_sidecar_protection(self):
        with patch.object(core, "detect_installs", return_value={"sh1de": [], "shcde": []}):
            def invoke(number, *arguments):
                result = self.root / f"result{number}.json"
                code = entry.main(["--headless", "verify-requirements", *arguments,
                    "--log-file", str(result.with_suffix(".log")), "--result-file", str(result)])
                return code, json.loads(result.read_text()) if result.exists() else None
            code, result = invoke(0, "--requirements", str(self.requirements), "--store", str(self.store))
            self.assertEqual(code, 0, result)
            self.assertFalse(result["gui_modules_loaded"])
            self.assertTrue(result["result"]["requirements_satisfied"])
            self.audio.write_bytes(b"changed")
            code, result = invoke(1, "--requirements", str(self.requirements), "--store", str(self.store))
            self.assertEqual(code, 1)
            self.assertFalse(result["success"])
            self.assertEqual(invoke(2, "--store", str(self.store))[0], 2)
            self.assertEqual(invoke(3, "--requirements", str(self.requirements), "--store", str(self.store),
                                    "--shc-root", str(self.shc))[0], 2)
            before = self.requirements.read_bytes()
            code = entry.main(["--headless", "verify-requirements", "--requirements", str(self.requirements),
                    "--store", str(self.store), "--log-file", str(self.requirements),
                    "--result-file", str(self.root / "not-written.json")])
            self.assertEqual(code, 2)
            self.assertEqual(self.requirements.read_bytes(), before)
            self.assertFalse((self.root / "not-written.json").exists())


if __name__ == "__main__":
    unittest.main()
