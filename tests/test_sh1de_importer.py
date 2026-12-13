"""Content-only entry contracts, using original tiny metadata fixtures."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import sh1de_importer as entry
import sh1de_importer_core as core
import sh1de_audio_export as audio
from test_local_installer import game, library, write


class ImporterTests(unittest.TestCase):
    def invoke(self, root, args):
        result = root / "logs/result.json"
        code = entry.main(["--headless", *args, "--log-file", str(result.with_suffix(".log")), "--result-file", str(result)])
        return code, json.loads(result.read_text()) if result.is_file() else None

    def test_default_store_is_distinct_and_query_creates_nothing(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)):
            self.assertEqual(core.default_store(), Path(tmp) / "Games/SH1DEContent")
            self.assertFalse(core.default_store().exists())

    def test_import_forwards_profiles_catalog_and_sources_and_reports_its_immutable_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1, shc = game(root, "sh1de"), game(root, "shcde")
            store = root / "independent"
            requirements = root / "requirements.json"
            write(requirements, {"schema": 1, "provider": core.installer.PROVIDER, "assets": ["fixture:asset"]})
            catalog = root / "catalog.json"
            write(catalog, {"schema": 1})
            calls = []
            def build(source, target, destination, **kwargs):
                calls.append((source, target, destination, kwargs))
                first = library(destination / "revisions/first", sh1)
                second = library(destination / "revisions/second", sh1)
                # Simulate another successful import selecting a later revision
                # after this caller's builder releases its store lock.
                core.installer.select_revision(destination, second)
                return first
            with patch.object(core, "detect_installs", return_value={"sh1de": [str(sh1)], "shcde": [str(shc)]}), patch.object(core.installer, "build_library", side_effect=build):
                result = core.import_content(store=store, requirements=requirements, catalog=catalog)
            self.assertTrue(result["ready"])
            self.assertEqual(Path(result["library"]).resolve(), (store / "revisions/first").resolve())
            self.assertTrue(result["asset_payloads_verified"])
            self.assertFalse(result["framework_installed"])
            self.assertEqual(calls[0][3]["profile"], "all")
            self.assertTrue(calls[0][3]["include_sources"])
            self.assertEqual(calls[0][3]["catalog_path"], catalog)
            self.assertEqual(calls[0][3]["requirements"]["assets"], ["fixture:asset"])
            self.assertEqual(json.loads((store / "current.json").read_text())["library"], "revisions/second")
            self.assertFalse((shc / "BepInEx").exists())

    def test_ambiguous_roots_and_missing_requirements_do_not_call_builder(self):
        with patch.object(core, "detect_installs", return_value={"sh1de": ["one", "two"], "shcde": []}), patch.object(core.installer, "build_library") as build:
            with self.assertRaisesRegex(ValueError, "found 2"):
                core.import_content()
            with self.assertRaisesRegex(ValueError, "requirements"):
                core.import_content(profile="required")
            build.assert_not_called()

    def test_connected_store_is_protected_even_when_current_selection_is_corrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1, shc = game(root, "sh1de"), game(root, "shcde")
            store = root / "connected"
            store.mkdir()
            (store / "current.json").write_text("broken existing selection")
            write(shc / core.inventory.CONTENT_POINTER, {"schema": 1, "selection": "current.json", "library_store": str(store)})
            before = (store / "current.json").read_bytes()
            with patch.object(core, "detect_installs", return_value={"sh1de": [str(sh1)], "shcde": [str(shc)]}), patch.object(core.installer, "build_library") as build:
                for output in (store, store / "new-child", sh1 / "content", shc / "content", root):
                    with self.subTest(output=output), self.assertRaises(ValueError):
                        core.import_content(sh1_root=sh1, shc_root=shc, store=output)
                build.assert_not_called()
            self.assertEqual((store / "current.json").read_bytes(), before)

    def test_explicit_target_cannot_reselect_a_store_connected_to_recorded_other_game(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1, a = game(root / "steam-a", "sh1de"), game(root / "steam-a", "shcde")
            b = game(root / "steam-b", "shcde")
            store = root / "content"
            revision = library(store / "revisions/fixture", sh1)
            manifest = json.loads((revision / "library.json").read_text())
            manifest["installations"]["shcde"] = {"root": str(b)}
            write(revision / "library.json", manifest)
            core.installer.select_revision(store, revision)
            write(b / core.inventory.CONTENT_POINTER, {"schema": 1, "selection": "current.json", "library_store": str(store)})
            before = (store / "current.json").read_bytes()
            # B is absent from discovery: its authenticated existing library
            # provenance must still lead us to B's active connection.
            with patch.object(core, "detect_installs", return_value={"sh1de": [str(sh1)], "shcde": [str(a)]}), patch.object(core.installer, "build_library") as build:
                with self.assertRaisesRegex(ValueError, "outside"):
                    core.import_content(sh1_root=sh1, shc_root=a, store=store)
                build.assert_not_called()
            self.assertEqual((store / "current.json").read_bytes(), before)

    def test_all_detected_crusader_pointers_protect_even_a_corrupt_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1, a = game(root / "steam-a", "sh1de"), game(root / "steam-a", "shcde")
            b = game(root / "steam-b", "shcde")
            store = root / "content"
            store.mkdir(); (store / "current.json").write_text("corrupt existing selection")
            write(b / core.inventory.CONTENT_POINTER, {"schema": 1, "selection": "current.json", "library_store": str(store)})
            with patch.object(core, "detect_installs", return_value={"sh1de": [str(sh1)], "shcde": [str(a), str(b)]}), patch.object(core.installer, "build_library") as build:
                with self.assertRaisesRegex(ValueError, "outside"):
                    core.import_content(sh1_root=sh1, shc_root=a, store=store)
                build.assert_not_called()
            self.assertEqual((store / "current.json").read_text(), "corrupt existing selection")

    def test_corrupt_unconnected_current_selection_fails_without_calling_builder(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1, shc = game(root, "sh1de"), game(root, "shcde")
            store = root / "content"
            store.mkdir(); (store / "current.json").write_text("corrupt existing selection")
            with patch.object(core, "detect_installs", return_value={"sh1de": [str(sh1)], "shcde": [str(shc)]}), patch.object(core.installer, "build_library") as build:
                with self.assertRaises(ValueError):
                    core.import_content(sh1_root=sh1, shc_root=shc, store=store)
                build.assert_not_called()
            self.assertEqual((store / "current.json").read_text(), "corrupt existing selection")

    def test_inventory_is_metadata_only_and_missing_store_is_not_created(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = root / "absent"
            self.assertEqual(core.inspect_content(store=store)["status"], "no_library")
            self.assertFalse(store.exists())
            revision = library(root / "converted", root / "sh1")
            (revision / "pack/fixture.png").unlink()
            with patch.object(core.installer, "verify_library", side_effect=AssertionError("must remain metadata-only")):
                result = core.inspect_content(library=revision)
            self.assertTrue(result["metadata_integrity_verified"])
            self.assertFalse(result["asset_payloads_verified"])
            self.assertEqual(result["counts"]["total"], 1)

    @unittest.skipUnless(sys.platform == "linux", "Requires native Linux device link semantics")
    def test_proton_pointer_can_be_read_back_and_protects_the_connected_store(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            shc = game(root, "shcde")
            store = root / "Native Store"
            revision = library(store / "revisions/fixture", root / "source game")
            core.installer.select_revision(store, revision)
            prefix = root / "steamapps/compatdata/3024040/pfx"
            devices = prefix / "dosdevices"
            devices.mkdir(parents=True)
            (devices / "z:").symlink_to("/")
            pointer = shc / core.inventory.CONTENT_POINTER
            found = {"sh1de": [], "shcde": [str(shc)]}
            prepare = ["prepare-proton-pointer", "--store", str(store), "--proton-prefix", str(prefix)]
            with patch.object(core, "detect_installs", return_value=found):
                code, receipt = self.invoke(root / "prepare", prepare)
                self.assertEqual(code, 0, receipt)
                self.assertFalse(pointer.exists())
                self.assertFalse(receipt["result"]["pointer_installed"])
                write(pointer, receipt["result"]["pointer"])
                code, readback = self.invoke(root / "read", ["inventory", "--shc-root", str(shc)])
                self.assertEqual(code, 0, readback)
                self.assertEqual(readback["result"]["library"], str(revision))

                # A damaged store selection cannot turn the installed path into
                # a destination for either the prepare command or inventory.
                selected = store / "current.json"
                selected.write_text("damaged selection")
                for location in (store, prefix):
                    log = location / "unwanted.log"
                    code = entry.main(["--headless", *prepare, "--log-file", str(log)])
                    self.assertEqual(code, 2)
                    self.assertFalse(log.exists())
                self.assertEqual(selected.read_text(), "damaged selection")

    def test_unknown_mutators_and_missing_headless_prefix_never_dispatch(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(core, "detect_installs", return_value={"sh1de": [], "shcde": []}), patch.object(core, "import_content", side_effect=AssertionError("no conversion")):
            for number, command in enumerate(("install", "update", "remove", "setup", "--cli", "--editor")):
                code, result = self.invoke(Path(tmp) / str(number), [command])
                self.assertEqual(code, 2)
                self.assertFalse(result["success"])
            code = entry.main(["import", "--log-file", str(Path(tmp) / "prefix.log"), "--result-file", str(Path(tmp) / "prefix.json")])
            self.assertEqual(code, 2)

    def test_sidecars_are_refused_before_write_under_games_store_or_audio_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1, shc = game(root, "sh1de"), game(root, "shcde")
            store = root / "selected-store"
            found = {"sh1de": [str(sh1)], "shcde": [str(shc)]}
            with patch.object(core, "detect_installs", return_value=found):
                for number, protected in enumerate((sh1, shc, store)):
                    log = protected / "bad.log"
                    code = entry.main(["--headless", "inventory", "--store", str(store), "--log-file", str(log), "--result-file", str(root / f"bad{number}.json")])
                    self.assertEqual(code, 2)
                    self.assertFalse(log.exists())
                    self.assertFalse((root / f"bad{number}.json").exists())
                output = root / "exports"
                code = entry.main(["--headless", "export-audio", "--all-banks", "--vgmstream-archive", str(root / "decoder.zip"),
                    "--store", str(store), "--out-dir", str(output), "--log-file", str(output / "bad.log"), "--result-file", str(root / "bad-audio.json")])
                self.assertEqual(code, 2)
                self.assertFalse(output.exists())

    def test_no_arg_dispatch_calls_only_dedicated_gui(self):
        import types
        fake = types.ModuleType("sh1de_importer_gui")
        calls = []
        fake.main = lambda: calls.append(True)
        with patch.dict(sys.modules, {"sh1de_importer_gui": fake}):
            self.assertEqual(entry.main([]), 0)
        self.assertEqual(calls, [True])

    def test_frozen_marker_headless_dispatch_is_tk_free_in_fresh_process(self):
        # Exercises actual dispatch with windowed/frozen state; a PyInstaller
        # executable still needs its separate packaging/runtime smoke check.
        with tempfile.TemporaryDirectory() as tmp:
            result = Path(tmp) / "result.json"
            code = """import builtins,sys
sys.path.insert(0, TOOLS)
import sh1de_importer_core as core
import sh1de_importer as entry
core.detect_installs=lambda:{'sh1de':[],'shcde':[]}
original=builtins.__import__
def guarded(name,*args,**kwargs):
 if name=='sh1de_importer_gui' or name=='installer_gui' or name=='tkinter' or name.startswith('tkinter.'):
  raise AssertionError('headless imported GUI')
 return original(name,*args,**kwargs)
builtins.__import__=guarded
sys.frozen=True
sys.stdout=None
sys.stderr=None
raise SystemExit(entry.main(['--headless','detect','--log-file',LOG,'--result-file',RESULT]))
"""
            code = "TOOLS=" + repr(str(TOOLS)) + "\nLOG=" + repr(str(result.with_suffix(".log"))) + "\nRESULT=" + repr(str(result)) + "\n" + code
            done = subprocess.run([sys.executable, "-B", "-c", code], capture_output=True, text=True, timeout=15)
            self.assertEqual(done.returncode, 0, done.stderr)
            receipt = json.loads(result.read_text())
            self.assertTrue(receipt["frozen"])
            self.assertEqual(receipt["dispatch"], "headless")
            self.assertFalse(receipt["gui_modules_loaded"])
            self.assertFalse(receipt["framework_installed"])

    def test_audio_routes_existing_backend_without_framework_operations(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(core, "detect_installs", return_value={"sh1de": [], "shcde": []}), patch.object(audio, "export_audio", return_value={"exported": True}) as single, patch.object(audio, "export_all_banks", return_value={"ready": True}) as batch:
            root = Path(tmp)
            code, _ = self.invoke(root / "one", ["export-audio", "--library", str(root / "revision"), "--asset-id", "fixture:bank", "--vgmstream-archive", str(root / "decoder.zip"), "--out", str(root / "exports/one.wav")])
            self.assertEqual(code, 0)
            self.assertEqual(single.call_args.kwargs["asset_id"], "fixture:bank")
            code, _ = self.invoke(root / "all", ["export-audio", "--library", str(root / "revision"), "--all-banks", "--vgmstream-archive", str(root / "decoder.zip"), "--out-dir", str(root / "exports")])
            self.assertEqual(code, 0)
            self.assertEqual(batch.call_count, 1)


if __name__ == "__main__":
    unittest.main()
