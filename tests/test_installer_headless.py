"""Scripted install and dependency safeguards, using original text fixtures."""
import builtins
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import installer_dependencies as dependencies
import landscape_installer as entry
import local_installer as installer
from test_setup_workflow import environment, receipt
from test_local_installer import library, write


class HeadlessTests(unittest.TestCase):
    def invoke(self, root, args):
        result = root / "logs with spaces/result.json"
        code = entry.main(["--headless", *args, "--log-file", str(result.with_suffix(".log")), "--result-file", str(result)])
        return code, json.loads(result.read_text())

    def test_headless_detection_never_imports_gui_even_when_tk_unavailable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1, shc, package = environment(root)
            original = builtins.__import__
            def no_gui(name, *args, **kwargs):
                if name.startswith("tkinter") or name == "installer_gui":
                    raise AssertionError("Headless operation attempted a GUI import")
                return original(name, *args, **kwargs)
            with patch.object(builtins, "__import__", no_gui), patch.object(installer, "discover_installs", return_value={"sh1de": [str(sh1)], "shcde": [str(shc)]}):
                code, result = self.invoke(root, ["check", "--framework-package", str(package)])
            self.assertEqual(code, 0)
            self.assertTrue(result["result"]["ready"])
            self.assertFalse(result["gui_modules_loaded"])
            self.assertNotIn("installer_gui", sys.modules)

    def test_ambiguous_detection_and_invalid_arguments_produce_json_without_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(installer, "discover_installs", return_value={"sh1de": ["first", "second"], "shcde": []}):
                code, result = self.invoke(root, ["check"])
            self.assertEqual(code, 1)
            self.assertIn("found 2", result["error"])
            code, result = self.invoke(root, ["setup", "--unknown"])
            self.assertEqual(code, 2)
            self.assertIn("unrecognized", result["error"])
            code, result = self.invoke(root, ["setup", "--profile", "required"])
            self.assertEqual(code, 2)

    def test_unready_check_is_read_only_and_reports_every_missing_requirement(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1, shc, package = environment(root)
            installer.dependency_path(shc, "APIShared.dll").unlink()
            installer.dependency_path(shc, "SHCDESE.dll").unlink()
            with patch.object(installer, "discover_installs", return_value={"sh1de": [str(sh1)], "shcde": [str(shc)]}):
                code, result = self.invoke(root, ["check", "--framework-package", str(package)])
            self.assertEqual(code, 1)
            self.assertFalse(result["success"])
            self.assertEqual(sum(row["state"] == "missing" for row in result["result"]["checks"]), 2)
            self.assertFalse((shc / "BepInEx/plugins/LandscapeFramework").exists())

    def test_install_verify_idempotent_remove_reinstall_and_detect_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1, shc, package = environment(root)
            content = library(root / "store/revisions/fixture", sh1)
            metadata = installer.bridge.read_json(content / "library.json")
            metadata["installations"]["shcde"] = {"root": str(shc)}
            write(content / "library.json", metadata)
            installer.select_revision(root / "store", content)
            args = ["--framework-package", str(package)]
            setup = ["setup", *args, "--library", str(content), "--editor", "enable"]
            with patch.object(installer, "discover_installs", return_value={"sh1de": [str(sh1)], "shcde": [str(shc)]}), patch.object(installer, "game_running", return_value=False):
                for action in (setup, setup, ["verify", *args]):
                    code, result = self.invoke(root, action)
                    self.assertEqual(code, 0, result)
                    self.assertTrue(result["result"]["content_integrity_verified"])
                    self.assertTrue(all(result["result"]["editor_settings"].values()))
                code, result = self.invoke(root, ["remove"])
                self.assertEqual(code, 0)
                self.assertTrue(content.is_dir())
                self.assertTrue(installer.dependency_path(shc, "APIShared.dll").is_file())
                code, result = self.invoke(root, setup)
                self.assertEqual(code, 0, result)
                (content / "pack/fixture.png").write_text("changed by user")
                code, result = self.invoke(root, ["verify", *args])
                self.assertEqual(code, 1)
                self.assertIn("changed graphic", result["error"])

    def test_conversion_path_and_configuration_warning_have_distinct_results(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1, shc, package = environment(root)
            content = library(root / "store/revisions/fixture", sh1)
            metadata = installer.bridge.read_json(content / "library.json")
            metadata["installations"]["shcde"] = {"root": str(shc)}
            write(content / "library.json", metadata)
            installer.select_revision(root / "store", content)
            with patch.object(installer, "discover_installs", return_value={"sh1de": [str(sh1)], "shcde": [str(shc)]}), patch.object(installer, "game_running", return_value=False), patch.object(installer, "build_library", return_value=content) as build, patch("setup_workflow.configure_editor", side_effect=OSError("fixture read-only config")):
                code, result = self.invoke(root, ["setup", "--framework-package", str(package), "--store", str(root / "store"), "--editor", "enable"])
            self.assertEqual(code, 3, result)
            self.assertTrue(result["result"]["installed"])
            self.assertFalse(result["success"])
            self.assertIn("read-only config", result["result"]["warnings"][0])
            self.assertEqual(build.call_args.args[3], "all")
            self.assertTrue(build.call_args.kwargs["include_sources"])

    def test_code_only_update_preserves_content_and_settings_without_reimport(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1, shc, package = environment(root)
            content = library(root / "store/revisions/fixture", sh1)
            metadata = installer.bridge.read_json(content / "library.json")
            metadata["installations"]["shcde"] = {"root": str(shc)}
            write(content / "library.json", metadata)
            installer.select_revision(root / "store", content)
            with patch.object(installer, "discover_installs", return_value={"sh1de": [str(sh1)], "shcde": [str(shc)]}), patch.object(installer, "game_running", return_value=False):
                code, result = self.invoke(root, ["setup", "--framework-package", str(package), "--library", str(content), "--editor", "enable"])
                self.assertEqual(code, 0, result)
                target = Path(result["result"]["target"])
                pointer = (target / "content-library.json").read_bytes()
                config = (shc / "BepInEx/config/Ensrick.LandscapeFramework.cfg").read_bytes()
                (content / "pack/fixture.png").write_text("player-edited local art must be preserved")
                (package / "BepInEx/plugins/LandscapeFramework/LandscapeFramework.Game.dll").write_text("original fixture code update")
                receipt(package, installer.bridge.read_json(package / "build-receipt.json")["dependencies"])
                with patch.object(installer, "verify_library", side_effect=AssertionError("Code update must not rescan/reimport art")):
                    code, result = self.invoke(root, ["update", "--framework-package", str(package)])
                self.assertEqual(code, 0, result)
                self.assertTrue(result["result"]["code_only_update"])
                self.assertFalse(result["result"]["content_integrity_verified"])
                self.assertEqual((target / "content-library.json").read_bytes(), pointer)
                self.assertEqual((shc / "BepInEx/config/Ensrick.LandscapeFramework.cfg").read_bytes(), config)
                self.assertEqual((content / "pack/fixture.png").read_text(), "player-edited local art must be preserved")
                self.assertEqual((target / "LandscapeFramework.Game.dll").read_text(), "original fixture code update")
                (target / "LandscapeFramework.Game.dll").write_text("uncommitted local plugin changes")
                code, result = self.invoke(root, ["update", "--framework-package", str(package)])
                self.assertEqual(code, 1)
                self.assertEqual((target / "LandscapeFramework.Game.dll").read_text(), "uncommitted local plugin changes")

    def test_corrupt_selection_and_running_game_stop_installation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1, shc, package = environment(root)
            content = library(root / "store/revisions/fixture", sh1)
            installer.select_revision(root / "store", content)
            selection = root / "store/current.json"
            value = installer.bridge.read_json(selection)
            value["manifest_sha256"] = "changed"
            write(selection, value)
            with patch.object(installer, "game_running", return_value=False), self.assertRaisesRegex(ValueError, "manifest changed"):
                installer.install_framework(shc, content, package)
            with patch.object(installer, "game_running", return_value=True), self.assertRaisesRegex(ValueError, "Close both games"):
                installer.install_framework(shc, content, package)
            self.assertFalse((shc / "BepInEx/plugins/LandscapeFramework").exists())


class DependencyTests(unittest.TestCase):
    def fixture(self, root, unsafe=False):
        archive = root / "official-fixture.zip"
        names = ["APIShared.dll"] + [f"Patches/original-fixture-{i}.txt" for i in range(15)]
        if unsafe:
            names[-1] = "../escape.txt"
        with zipfile.ZipFile(archive, "w") as package:
            for name in names:
                package.writestr(dependencies.PREFIX + name, "original fixture: " + name)
        digest = hashlib.sha256(b"original fixture: APIShared.dll").hexdigest()
        return archive, digest

    def test_unknown_archive_refused_and_complete_verified_release_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, shc, _ = environment(root)
            target = installer.dependency_path(shc, "APIShared.dll").parent
            (target / "APIShared.dll").unlink()
            target.rmdir()
            archive, digest = self.fixture(root)
            with patch.object(installer, "game_running", return_value=False):
                with self.assertRaisesRegex(ValueError, "archive hash"):
                    dependencies.install_apishared(archive, shc)
                self.assertFalse(target.exists())
                with patch.object(dependencies, "APISHARED_SHA256", installer.bridge.sha_file(archive)), patch.object(dependencies, "APISHARED_DLL_SHA256", digest):
                    first = dependencies.install_apishared(archive, shc, report=lambda _: None)
                    self.assertEqual(len(first["files"]), 16)
                    self.assertEqual(dependencies.install_apishared(archive, shc, report=lambda _: None), first)
                    (target / "APIShared.dll").write_text("user modified")
                    with self.assertRaisesRegex(ValueError, "replacement refused"):
                        dependencies.install_apishared(archive, shc)
                    self.assertEqual((target / "APIShared.dll").read_text(), "user modified")

    def test_bad_paths_and_failed_publish_leave_no_installed_dependency(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _, shc, _ = environment(root)
            target = installer.dependency_path(shc, "APIShared.dll").parent
            (target / "APIShared.dll").unlink()
            target.rmdir()
            with patch.object(installer, "game_running", return_value=False):
                archive, digest = self.fixture(root, unsafe=True)
                with patch.object(dependencies, "APISHARED_SHA256", installer.bridge.sha_file(archive)), self.assertRaises(ValueError):
                    dependencies.install_apishared(archive, shc)
                self.assertFalse(target.exists())
                archive, digest = self.fixture(root)
                with patch.object(dependencies, "APISHARED_SHA256", installer.bridge.sha_file(archive)), patch.object(dependencies, "APISHARED_DLL_SHA256", digest), patch.object(Path, "rename", side_effect=OSError("simulated publish interruption")), self.assertRaisesRegex(OSError, "interruption"):
                    dependencies.install_apishared(archive, shc)
                self.assertFalse(target.exists())
                self.assertEqual(list(target.parent.glob(".lf-dependency-*")), [])


if __name__ == "__main__":
    unittest.main()
