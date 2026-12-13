"""Verify release packaging with original byte fixtures and no real frozen build."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import build_installer
import build_sh1de_importer as packaging


def synthetic_bundle(directory):
    directory.mkdir()
    for name in packaging.REQUIRED_PATHS | {"_internal/_tk_data/images/tai-ku.gif"}:
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f"Synthetic input for {name}".encode())
    return directory


class ImporterPackagingTests(unittest.TestCase):
    def test_packager_refuses_game_decoder_and_generated_content(self):
        with tempfile.TemporaryDirectory() as temporary:
            bundle = synthetic_bundle(Path(temporary) / packaging.PRODUCT)
            packages = {"fmod_toolkit": "0.1.3"}
            self.assertIn(packaging.EXECUTABLE, packaging.validate_frozen(bundle, packages))
            for payload in (
                "unlisted.txt",
                "_internal/framework/BepInEx/plugins/LandscapeFramework/LandscapeFramework.Game.dll",
                "_internal/Assembly-CSharp.dll",
                "_internal/UnityPy/resources/portrait.png",
                "_internal/UnityPy/resources/sample.assets",
                "_internal/ThirdPartyNotices/hidden.zip",
                "_internal/vgmstream-cli.exe",
                "_internal/fmod_toolkit-0.1.3.dist-info/METADATA",
            ):
                with self.subTest(payload=payload):
                    path = bundle / payload
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text("Unapproved content", encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "Unexpected frozen payload"):
                        packaging.validate_frozen(bundle, packages)
                    path.unlink()
            (bundle / "_internal/archspec/json/cpu/microarchitectures.json").unlink()
            with self.assertRaisesRegex(ValueError, "Incomplete frozen importer.*microarchitectures"):
                packaging.validate_frozen(bundle, packages)

    def test_archive_receipt_covers_executable_dependencies_and_usage(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            bundle = synthetic_bundle(root / packaging.PRODUCT)
            usage = root / "usage.md"
            for path in (root / "LICENSE", root / "NOTICE", usage):
                path.write_text(f"Original {path.name} fixture", encoding="utf-8")
            epoch = 1_700_000_000
            archive = packaging.stage_release(root, root, usage, {}, "fixture-commit", epoch)
            checksum = archive.with_suffix(".zip.sha256").read_text().split()[0]
            self.assertEqual(checksum, hashlib.sha256(archive.read_bytes()).hexdigest())

            with zipfile.ZipFile(archive) as package:
                prefix = packaging.PRODUCT + "/"
                receipt = json.loads(package.read(prefix + packaging.RECEIPT))
                self.assertEqual(receipt["source_commit"], "fixture-commit")
                self.assertFalse(receipt["framework_bundled"])
                paths = [entry["path"] for entry in receipt["files"]]
                self.assertTrue({"README.md", "LICENSE", "NOTICE", packaging.EXECUTABLE} <= set(paths))
                self.assertEqual(package.namelist(), [prefix + path for path in sorted([*paths, packaging.RECEIPT])])
                for entry in receipt["files"]:
                    payload = package.read(prefix + entry["path"])
                    self.assertEqual(len(payload), entry["bytes"])
                    self.assertEqual(hashlib.sha256(payload).hexdigest(), entry["sha256"])

            for path in [*paths, packaging.RECEIPT]:
                os.utime(bundle / path, (epoch + 1000, epoch + 1000))
            second = root / "second.zip"
            packaging.write_zip(bundle, second, [packaging.RECEIPT, *reversed(paths)], epoch)
            self.assertEqual(archive.read_bytes(), second.read_bytes())

    def test_framework_and_importer_use_same_frozen_decoder_and_toolkit_inputs(self):
        repo = Path("fixture repo")
        work = repo / "work"
        output = repo / "output"
        with patch.object(build_installer.subprocess, "run") as process:
            build_installer.freeze_windows(repo, work, output, entry="sh1de_importer.py", name=packaging.PRODUCT)
            importer_command = process.call_args.args[0]
            framework_data = str(repo / "framework") + ";framework"
            build_installer.freeze_windows(repo, work, output, entry="landscape_installer.py",
                                           name="LandscapeFrameworkInstaller", extra_data=(framework_data,))
            framework_command = process.call_args.args[0]
        for command in (importer_command, framework_command):
            self.assertIn("--onedir", command)
            self.assertIn("--windowed", command)
            self.assertIn("archspec", command)
            self.assertIn("UnityPy", command)
            self.assertIn("fmod_toolkit", command)
        self.assertIn(framework_data, framework_command)
        self.assertNotIn(framework_data, importer_command)
        self.assertEqual(importer_command[-1], str(repo / "tools/sh1de_importer.py"))


if __name__ == "__main__":
    unittest.main()
