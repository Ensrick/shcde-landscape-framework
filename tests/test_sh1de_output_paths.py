"""Prove output validation runs before any headless log or result writes."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_local_installer import installer, library, write

import landscape_installer as entry
from sh1de_inventory import CONTENT_POINTER, select_library
from sh1de_output_paths import checked_output, protected_roots


class OutputPathTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.sh1 = self.root / "source game"
        self.shc = self.root / "target game"
        self.sh1.mkdir()
        self.shc.mkdir()
        self.store = self.root / "connected store"
        self.revision = library(self.store / "revisions/current", self.sh1)
        installer.select_revision(self.store, self.revision)
        self.pointer = self.shc / CONTENT_POINTER
        write(self.pointer, {"schema": 1, "library_store": str(self.store), "selection": "current.json"})

    def test_protect_legacy_pointer_and_connected_store_without_reading_current(self):
        selection = self.store / "current.json"
        selection.write_text("damaged selection")
        roots = protected_roots(sh1_root=self.sh1, shc_root=self.shc)
        self.assertIn(self.store, roots)
        for path in (self.store, selection, self.root, self.sh1 / "new.wav", self.shc / "log.txt"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "outside the games and the content library"):
                checked_output(path, roots)
        write(self.pointer, {"schema": 1, "library_root": str(self.revision), "library_manifest_sha256": "0" * 64})
        legacy_roots = protected_roots(shc_root=self.shc)
        self.assertIn(self.revision, legacy_roots)
        self.assertIn(self.store, legacy_roots)
        with self.assertRaisesRegex(ValueError, "outside the games and the content library"):
            checked_output(selection, legacy_roots)
        self.assertEqual(checked_output(self.root / "separate" / "sound.wav", roots), self.root / "separate" / "sound.wav")

    def test_selection_protects_an_independent_library_and_its_source_installation(self):
        other = library(self.root / "independent", self.sh1)
        recorded_shc = self.root / "different recorded target"
        recorded_store = self.root / "recorded store"
        recorded_revision = recorded_store / "revisions/previous"
        write(recorded_shc / CONTENT_POINTER, {"schema": 1, "library_root": str(recorded_revision),
                                               "library_manifest_sha256": "0" * 64})
        data = installer.bridge.read_json(other / "library.json")
        data["installations"]["shcde"] = {"root": str(recorded_shc)}
        write(other / "library.json", data)
        selection = select_library(library=other)

        roots = protected_roots(shc_root=self.shc, selection=selection)
        self.assertIn(other, roots)
        self.assertIn(self.sh1, roots)
        self.assertIn(self.store, roots)
        self.assertIn(recorded_store, roots)
        with self.assertRaisesRegex(ValueError, "outside the games and the content library"):
            checked_output(recorded_store / "current.json", roots)

    def test_headless_blocks_sidecars_before_any_writes_even_with_corrupt_current(self):
        current = self.store / "current.json"
        current.write_text("damaged selection")
        source = self.revision / "library.json"
        safe_log = self.root / "external log.txt"
        safe_result = self.root / "external result.json"
        before = {path: path.read_bytes() for path in (source, current, self.pointer)}
        selectors = ["--headless", "inventory", "--shc-root", str(self.shc)]
        with patch.object(installer, "discover_installs", return_value={"sh1de": [str(self.sh1)], "shcde": [str(self.shc)]}):
            for log, result in ((safe_log, current), (source, safe_result),
                                (safe_log, self.sh1 / "unexpected.json"), (self.pointer, safe_result)):
                with self.subTest(log=log, result=result):
                    self.assertEqual(entry.main([*selectors, "--log-file", str(log), "--result-file", str(result)]), 2)
                    self.assertFalse(safe_log.exists())
                    self.assertFalse(safe_result.exists())
        self.assertEqual(before, {path: path.read_bytes() for path in before})
        self.assertFalse((self.sh1 / "unexpected.json").exists())

        # Legacy path-only pointers still protect the versioned store when the
        # revision cannot be selected because the pinned manifest hash is stale.
        write(self.pointer, {"schema": 1, "library_root": str(self.revision), "library_manifest_sha256": "0" * 64})
        with patch.object(installer, "discover_installs", return_value={"sh1de": [str(self.sh1)], "shcde": [str(self.shc)]}):
            self.assertEqual(entry.main([*selectors, "--log-file", str(safe_log), "--result-file", str(current)]), 2)
        self.assertEqual(current.read_bytes(), before[current])
        self.assertFalse(safe_log.exists())

    def test_explicit_revision_with_external_sidecars_still_works(self):
        result = self.root / "valid.json"
        code = entry.main(["--headless", "inventory", "--library", str(self.revision),
                           "--log-file", str(self.root / "valid.log"), "--result-file", str(result)])
        self.assertEqual(code, 0)
        self.assertTrue(json.loads(result.read_text(encoding="utf-8"))["result"]["ready"])

    @unittest.skipUnless(os.name == "nt", "Windows path namespace")
    def test_device_namespaces_cannot_change_path_overlap(self):
        roots = protected_roots(shc_root=self.shc)
        for protocol in ("\\\\?\\", "\\\\.\\", "\\??\\"):
            with self.subTest(protocol=protocol):
                with self.assertRaisesRegex(ValueError, "device and extended paths"):
                    checked_output(protocol + str(self.shc / "game.json"), roots)
                with self.assertRaisesRegex(ValueError, "device and extended paths"):
                    protected_roots(shc_root=protocol + str(self.shc))
                with self.assertRaisesRegex(ValueError, "device and extended paths"):
                    checked_output(self.root / "external.wav", (protocol + str(self.store),))

        independent = library(self.root / "other library", self.sh1)
        data = installer.bridge.read_json(independent / "library.json")
        data["installations"]["shcde"] = {"root": "\\\\?\\" + str(self.shc)}
        write(independent / "library.json", data)
        with self.assertRaisesRegex(ValueError, "device and extended paths"):
            protected_roots(selection=select_library(library=independent))
        write(self.pointer, {"schema": 1, "library_store": "\\\\?\\" + str(self.store),
                             "selection": "current.json"})
        with self.assertRaisesRegex(ValueError, "device and extended paths"):
            protected_roots(shc_root=self.shc)

    def test_existing_link_is_refused_even_when_its_target_is_independent(self):
        separate = self.root / "separate"
        separate.mkdir()
        link = self.root / "linked directory"
        try:
            link.symlink_to(separate, target_is_directory=True)
        except OSError as error:
            self.skipTest(str(error))
        with self.assertRaisesRegex(ValueError, "Linked installer output"):
            checked_output(link / "sound.wav", protected_roots(shc_root=self.shc))
