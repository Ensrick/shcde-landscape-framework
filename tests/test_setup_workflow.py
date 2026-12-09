"""Setup failures and updates use original text fixtures, never real game code."""
from contextlib import chdir
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import local_installer as installer
import setup_workflow as workflow
from test_local_installer import game, library, write


def environment(root):
    sh1, shc = game(root, "sh1de"), game(root, "shcde")
    package = root / "package"
    payload = package / "BepInEx/plugins/LandscapeFramework"
    payload.mkdir(parents=True)
    for name in installer.FRAMEWORK_FILES:
        (payload / name).write_text("original fixture payload: " + name)
    dependencies = []
    for name in ("BepInEx.dll", "SHCDESE.dll", "APIShared.dll", "Assembly-CSharp.dll"):
        path = installer.dependency_path(shc, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("original fixture dependency: " + name)
        dependencies.append({"name": name, "sha256": installer.bridge.sha_file(path)})
    for name in ("winhttp.dll", "BepInEx/core/BepInEx.Preloader.dll"):
        path = shc / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("original fixture loader marker")
    (shc / "doorstop_config.ini").write_text("[General]\nenabled=true\ntarget_assembly=BepInEx\\core\\BepInEx.Preloader.dll\n")
    receipt(package, dependencies)
    return sh1, shc, package


def receipt(package, dependencies):
    payload = package / "BepInEx/plugins/LandscapeFramework"
    write(package / "build-receipt.json", {"schema": 1, "installed": False, "source_commit": "fixture",
        "dependencies": dependencies, "files": [{"path": p.relative_to(package).as_posix(), "sha256": installer.bridge.sha_file(p)} for p in payload.iterdir()]})


class SetupChecks(unittest.TestCase):
    def test_inspection_reuses_connected_store_and_refuses_changed_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            sh1, shc, package = environment(root)
            content = library(root / "existing-store/revisions/fixture", sh1)
            installer.select_revision(root / "existing-store", content)
            with patch.object(installer, "game_running", return_value=False):
                installer.install_framework(shc, content, package)
            result = workflow.inspect(package, sh1, shc, steam_roots=[root])
            self.assertTrue(result["ready"])
            self.assertEqual(result["content_store"], str(root / "existing-store"))
            (content / "library.json").write_text("changed metadata")
            result = workflow.inspect(package, sh1, shc, steam_roots=[root])
            self.assertFalse(result["ready"])
            self.assertIsNone(result["content_store"])
            self.assertIn("manifest changed", result["installed"])

    def test_detects_all_requirements_and_reports_every_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            sh1, shc, package = environment(root)
            result = workflow.inspect(package, steam_roots=[root])
            self.assertTrue(result["ready"])
            with chdir(root):
                relative_package = package.relative_to(root)
                self.assertTrue(workflow.inspect(relative_package, sh1, shc, steam_roots=[root])["ready"])
            self.assertEqual(len(result["checks"]), 8)
            installer.dependency_path(shc, "SHCDESE.dll").write_text("different fixture build")
            installer.dependency_path(shc, "APIShared.dll").unlink()
            result = workflow.inspect(package, sh1, shc, steam_roots=[root])
            rows = {row["key"]: row for row in result["checks"]}
            self.assertFalse(result["ready"])
            self.assertEqual(rows["extender"]["state"], "incompatible")
            self.assertEqual(rows["apishared"]["state"], "missing")
            self.assertEqual(rows["bepinex"]["state"], "ready")
            self.assertEqual(rows["loader"]["state"], "ready")

    def test_disabled_loader_or_partial_installer_is_actionable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1, shc, package = environment(root)
            path = shc / "doorstop_config.ini"
            path.write_text(path.read_text().replace("enabled=true", "enabled=false"))
            (package / "BepInEx/plugins/LandscapeFramework/LandscapeFramework.Game.dll").write_text("damaged download")
            result = workflow.inspect(package, sh1, shc, steam_roots=[root])
            rows = {row["key"]: row for row in result["checks"]}
            self.assertIn("disabled", rows["loader"]["detail"])
            self.assertIn("Extract", rows["package"]["detail"])
            self.assertFalse(result["ready"])

    def test_dependency_failure_stops_before_conversion_or_installation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1, shc, package = environment(root)
            installer.dependency_path(shc, "APIShared.dll").unlink()
            with patch.object(installer, "discover_installs", return_value={"sh1de": [], "shcde": []}), \
                 patch.object(installer, "build_library") as build, \
                 self.assertRaisesRegex(ValueError, "APIShared"):
                workflow.run(package, sh1, shc, root / "store")
            build.assert_not_called()
            self.assertFalse((root / "store").exists())

    def test_guided_setup_installs_and_enables_only_framework_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1, shc, package = environment(root)
            content = library(root / "store/revisions/fixture", sh1)
            installer.select_revision(root / "store", content)
            cfg = shc / "BepInEx/config/Ensrick.LandscapeFramework.cfg"
            cfg.parent.mkdir()
            cfg.write_text("# keep my comments\n[Other]\nExample = keep\n[Prototype]\nEnableEditorPresentation = false\n")
            stages = []
            with patch.object(installer, "discover_installs", return_value={"sh1de": [], "shcde": []}), \
                 patch.object(installer, "build_library", return_value=content) as build, \
                 patch.object(installer, "game_running", return_value=False):
                result = workflow.run(package, sh1, shc, root / "store", editor_mode="enable", stage=lambda n, _: stages.append(n))
            self.assertEqual(stages, [1, 2, 3, 4])
            self.assertTrue(build.call_args.kwargs["include_sources"])
            self.assertIn("Example = keep", cfg.read_text())
            self.assertIn("EnableEditorPresentation = true", cfg.read_text())
            self.assertIn("EnableMixedPlacement = true", cfg.read_text())
            self.assertFalse(result["campaign_playable"])
            self.assertTrue(list((shc / "LandscapeFrameworkBackups").glob("config-*.cfg")))
            self.assertTrue((Path(result["target"]) / "install-receipt.json").is_file())

    def test_editor_settings_preserve_other_sections_and_reject_ambiguity(self):
        before = "# comment\n[Prototype]\nEnableMixedPlacement = false\n[Other]\nEnableMixedPlacement = private\n"
        after = workflow.editor_config(before, "enable")
        self.assertIn("# comment", after)
        self.assertIn("[Other]\nEnableMixedPlacement = private", after)
        self.assertIn("EnableEditorPresentation = true\n[Other]", after)
        for invalid in ("[Prototype]\n[Prototype]\n", "[Prototype]\nEnableMixedPlacement=true\nEnableMixedPlacement=false\n"):
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                workflow.editor_config(invalid, "enable")

    def test_upgrade_retains_verified_backup_outside_plugin_loader(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1, shc, package = environment(root)
            content = library(root / "store/revisions/fixture", sh1)
            installer.select_revision(root / "store", content)
            with patch.object(installer, "game_running", return_value=False):
                target = installer.install_framework(shc, content, package)
                original = (target / "LandscapeFramework.Game.dll").read_text()
                (package / "BepInEx/plugins/LandscapeFramework/LandscapeFramework.Game.dll").write_text("updated fixture framework")
                receipt(package, installer.bridge.read_json(package / "build-receipt.json")["dependencies"])
                installer.install_framework(shc, content, package)
                backups = list((shc / "LandscapeFrameworkBackups").iterdir())
                self.assertEqual(len(backups), 1)
                installer.verify_installed(backups[0])
                self.assertEqual((backups[0] / "LandscapeFramework.Game.dll").read_text(), original)
                self.assertEqual((target / "LandscapeFramework.Game.dll").read_text(), "updated fixture framework")
                self.assertEqual([p.name for p in target.parent.iterdir() if p.name.startswith(".lf-")], [])
                (target / "LandscapeFramework.Game.dll").write_text("user edit")
                with self.assertRaisesRegex(ValueError, "changed"):
                    installer.install_framework(shc, content, package)

    def test_failed_update_rename_restores_previous_installation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1, shc, package = environment(root)
            content = library(root / "store/revisions/fixture", sh1)
            installer.select_revision(root / "store", content)
            with patch.object(installer, "game_running", return_value=False):
                target = installer.install_framework(shc, content, package)
                original = (target / "LandscapeFramework.Game.dll").read_text()
                (package / "BepInEx/plugins/LandscapeFramework/LandscapeFramework.Game.dll").write_text("new fixture")
                receipt(package, installer.bridge.read_json(package / "build-receipt.json")["dependencies"])
                rename = Path.rename
                def fail_staging(path, destination):
                    if path.parent.name.startswith(".lf-install-"):
                        raise OSError("simulated interrupted commit")
                    return rename(path, destination)
                with patch.object(Path, "rename", fail_staging), self.assertRaisesRegex(OSError, "interrupted"):
                    installer.install_framework(shc, content, package)
                installer.verify_installed(target)
                self.assertEqual((target / "LandscapeFramework.Game.dll").read_text(), original)


if __name__ == "__main__":
    unittest.main()
