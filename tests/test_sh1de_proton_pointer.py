"""Offline pointer codec checks; real device-link fixtures run only on Linux.

No Wine, Proton process, game, asset decoder or actual prefix is invoked/modified.
The Linux fixtures use an owned temporary prefix and tiny original metadata.
"""
import json
import os
from pathlib import Path, PurePosixPath
import sys
import tempfile
import unittest
from unittest.mock import patch

from test_local_installer import installer, library, write
import sh1de_proton_pointer as proton


class PointerCodecTests(unittest.TestCase):
    def test_canonical_components_round_trip_preserves_case_spaces_and_unicode(self):
        for value in ("/", "/home/deck/Games/SH1DE Content", "/run/media/deck/Card/MyStore", "/home/deck/Möds/CONTENT"):
            with self.subTest(value=value):
                parts = proton._native_parts(value)
                windows = "Z:\\" + "\\".join(parts)
                self.assertEqual(str(PurePosixPath("/", *proton._windows_parts(windows))), value)
                # Public codec: hold only the native I/O boundary here. The real
                # existing-prefix and filesystem behavior is exercised below on Linux.
                with patch.object(proton, "_prefix_mapping") as mapping, patch.object(proton, "_checked_native", return_value=Path(value)):
                    self.assertEqual(proton.windows_location(value, "prefix"), windows)
                    self.assertEqual(proton.native_location(windows, "prefix"), Path(value))
                    self.assertEqual(mapping.call_count, 4)

    def test_unsafe_native_paths_refuse_before_prefix_or_store_access(self):
        for value in ("relative", "//server/share", "/home//deck", "/home/../deck", "/home/./deck", "/home/name.",
                      "/home/name ", "/home/CON.txt", "/home/LPT1", "/home/com¹.txt", "/home/colon:name", "/home/a\\b",
                      "/home/a?b", "/home/a*b", "/home/a|b", '/home/a"b', "/home/a<b", "/home/a>b", "/home/line\nfeed"):
            with self.subTest(value=value), patch.object(proton, "_prefix_mapping") as mapping:
                with self.assertRaises(ValueError):
                    proton.windows_location(value, "prefix")
                mapping.assert_not_called()

    def test_noncanonical_or_unsafe_windows_paths_refuse_before_prefix_access(self):
        for value in ("/home/deck", "C:\\store", "z:\\store", "Z:store", "Z:/store", "Z:\\\\server", "Z:\\a\\..\\b", "Z:\\a\\.\\b",
                      "Z:\\a\\", "Z:\\foo.", "Z:\\foo ", "Z:\\AUX", "Z:\\x:stream", "Z:\\x?", "Z:\\NUL.txt", "Z:\\LPT².txt"):
            with self.subTest(value=value), patch.object(proton, "_prefix_mapping") as mapping:
                with self.assertRaises(ValueError):
                    proton.native_location(value, "prefix")
                mapping.assert_not_called()

    @unittest.skipIf(sys.platform == "linux", "Non-Linux refusal is tested on other hosts")
    def test_non_linux_preparation_refuses_without_metadata_reads(self):
        with patch.object(proton.inventory, "select_library") as selected:
            with self.assertRaisesRegex(ValueError, "requires native Linux"):
                proton.prepare_pointer(store="/home/deck/store", prefix="/tmp/pfx")
            selected.assert_not_called()


@unittest.skipUnless(sys.platform == "linux", "Requires actual Linux symlink/path semantics, no Wine")
class NativePrefixTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.prefix = self.root / "compatdata/3024040/pfx"
        (self.prefix / "dosdevices").mkdir(parents=True)
        self.link = self.prefix / "dosdevices/z:"
        self.link.symlink_to("/")
        self.store = self.root / "Native Store"
        self.library = library(self.store / "revisions/fixture", self.root / "source game")
        installer.select_revision(self.store, self.library)

    def test_prepare_schema_and_inverse_match_exact_store_without_writes_or_processes(self):
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file() and not p.is_symlink()}
        with patch("subprocess.run", side_effect=AssertionError("No external process")):
            result = proton.prepare_pointer(store=self.store, prefix=self.prefix)
        self.assertEqual(result["pointer"], {"schema": 1, "library_store": "Z:" + str(self.store).replace("/", "\\"), "selection": "current.json"})
        self.assertEqual(proton.native_location(result["pointer"]["library_store"], self.prefix), self.store)
        self.assertTrue(result["metadata_integrity_verified"])
        self.assertTrue(result["library_manifest_pinned"])
        self.assertFalse(result["asset_payloads_verified"])
        self.assertFalse(result["runtime_readiness_checked"])
        self.assertFalse(result["pointer_installed"])
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file() and not p.is_symlink()})

    def test_mapping_missing_changed_or_plain_link_refuses(self):
        self.link.unlink()
        with self.assertRaises(FileNotFoundError):
            proton.prepare_pointer(store=self.store, prefix=self.prefix)
        self.link.symlink_to(self.root)
        with self.assertRaisesRegex(ValueError, "symlink to /"):
            proton.prepare_pointer(store=self.store, prefix=self.prefix)
        self.link.unlink()
        self.link.mkdir()
        with self.assertRaisesRegex(ValueError, "symlink to /"):
            proton.prepare_pointer(store=self.store, prefix=self.prefix)

    def test_linked_paths_case_aliases_and_ambiguous_siblings_refuse(self):
        alias = self.root / "linked"
        alias.symlink_to(self.store, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "Linked"):
            proton.windows_location(alias, self.prefix)
        wrong_case = str(self.store).replace("Native Store", "native store")
        with self.assertRaisesRegex(ValueError, "case alias"):
            proton.windows_location(wrong_case, self.prefix)
        (self.root / "native store").mkdir()
        with self.assertRaisesRegex(ValueError, "case alias"):
            proton.windows_location(self.store, self.prefix)

    def test_corrupt_selected_manifest_and_pack_are_refused(self):
        metadata = self.library / "library.json"
        original = metadata.read_bytes()
        metadata.write_bytes(original + b"\n")
        with self.assertRaisesRegex(ValueError, "Selected library manifest changed"):
            proton.prepare_pointer(store=self.store, prefix=self.prefix)
        metadata.write_bytes(original)
        pack = self.library / "pack/pack.json"
        pack.write_bytes(pack.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "Local pack manifest changed"):
            proton.prepare_pointer(store=self.store, prefix=self.prefix)

    def test_missing_suffix_stays_mappable_for_disconnected_store_protection(self):
        missing = self.root / "not created/store"
        windows = proton.windows_location(missing, self.prefix)
        self.assertEqual(proton.native_location(windows, self.prefix), missing)
        self.assertFalse(missing.exists())

    def test_concurrent_mapping_change_refuses(self):
        select = proton.inventory.select_library
        def change(*args, **kwargs):
            selected = select(*args, **kwargs)
            if change.calls:
                self.link.unlink()
                self.link.symlink_to(self.root)
            change.calls += 1
            return selected
        change.calls = 0
        with patch.object(proton.inventory, "select_library", side_effect=change):
            with self.assertRaisesRegex(ValueError, "symlink to /"):
                proton.prepare_pointer(store=self.store, prefix=self.prefix)


    def test_concurrent_selected_revision_change_refuses(self):
        alternate = library(self.store / "revisions/next", self.root / "source game")
        select = proton.inventory.select_library
        def advance(*args, **kwargs):
            selected = select(*args, **kwargs)
            installer.select_revision(self.store, alternate)
            return selected
        with patch.object(proton.inventory, "select_library", side_effect=advance):
            with self.assertRaisesRegex(ValueError, "Selected library changed during"):
                proton.prepare_pointer(store=self.store, prefix=self.prefix)
