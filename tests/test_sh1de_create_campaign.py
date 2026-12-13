"""Filesystem controls for author manifests. Map bodies are synthetic."""

import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_create_campaign as author


class CreateCampaignTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.output = self.root / "campaign.json"
        self.maps = self.root / "Maps"
        self.maps.mkdir()
        self.first = self.maps / "z-première.map"
        self.second = self.maps / "a-finale.map"
        self.first.write_bytes(b"A" * 65_539)
        self.second.write_bytes(b"B" * author.MIN_MAP_BYTES)
        self.first_relative = self.first.relative_to(self.root).as_posix()
        self.second_relative = self.second.relative_to(self.root).as_posix()
        self.missions = [("first", self.first_relative), ("second", self.second_relative)]

    def test_command_preserves_managed_schema_order_paths_and_exact_hashes(self):
        stdout = io.StringIO()
        args = ["--output", str(self.output), "--campaign-id", "local-invasions",
                "--mission", "first", self.first_relative, "--mission", "second", self.second_relative]
        with patch.object(author.importer, "detect_installs", return_value={}), contextlib.redirect_stdout(stdout):
            self.assertEqual(author.main(args), 0)
        data = self.output.read_bytes()
        document = json.loads(data.decode("utf-8"))
        receipt = json.loads(stdout.getvalue())
        self.assertFalse(data.startswith(b"\xef\xbb\xbf"))
        self.assertEqual(document, {
            "schema": 1, "campaign_id": "local-invasions", "mission_type": "invasion",
            "missions": [
                {"id": "first", "map": self.first_relative, "sha256": hashlib.sha256(self.first.read_bytes()).hexdigest()},
                {"id": "second", "map": self.second_relative, "sha256": hashlib.sha256(self.second.read_bytes()).hexdigest()},
            ],
        })
        self.assertEqual(receipt["manifest_sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(receipt["mission_count"], 2)

    def test_refuses_traversal_absolute_and_managed_reserved_paths(self):
        bad_paths = ("../outer.map", str(self.first), "Maps//file.map", "Maps/./file.map",
                     "Maps/COM¹.map", "Maps/NUL.map", "Maps/ends. /child.map",
                     "Maps/bad\x7f.map", "Maps/file.sav", "x" * 1021 + ".map")
        for relative in bad_paths:
            with self.subTest(relative=relative), self.assertRaises(ValueError):
                author.create_campaign(self.output, "local-invasions", [("first", relative)])
        self.assertFalse(self.output.exists())

    def test_refuses_duplicates_invalid_ids_count_and_wrong_map_size(self):
        too_short = self.maps / "small.map"
        too_short.write_bytes(b"A")
        bad_inputs = [
            ("invalid id", self.missions),
            ("a" * 129, self.missions),
            ("local", []),
            ("local", [("first", self.first_relative), ("first", self.second_relative)]),
            ("local", [("first", too_short.relative_to(self.root).as_posix())]),
            ("local", [(str(number), self.first_relative) for number in range(author.MAX_MISSIONS + 1)]),
        ]
        for campaign_id, missions in bad_inputs:
            with self.subTest(campaign_id=campaign_id, count=len(missions)), self.assertRaises(ValueError):
                author.create_campaign(self.output, campaign_id, missions)
        self.assertFalse(self.output.exists())

    def test_refuses_protected_and_existing_outputs_without_changing_them(self):
        with self.assertRaises(ValueError):
            author.create_campaign(self.output, "local", self.missions, read_only_roots=(self.root,))
        self.assertFalse(self.output.exists())
        self.output.write_bytes(b"prior bytes")
        with self.assertRaises(FileExistsError):
            author.create_campaign(self.output, "local", self.missions)
        self.assertEqual(self.output.read_bytes(), b"prior bytes")

    def test_concurrent_publisher_is_preserved(self):
        original_fsync = os.fsync

        def publish_other(fd):
            original_fsync(fd)
            self.output.write_bytes(b"concurrent winner")

        with patch.object(author.os, "fsync", side_effect=publish_other), self.assertRaises(FileExistsError):
            author.create_campaign(self.output, "local", self.missions)
        self.assertEqual(self.output.read_bytes(), b"concurrent winner")
        self.assertEqual(list(self.root.glob(".campaign-*.tmp")), [])

    def test_refuses_map_changed_after_hash_and_removes_draft(self):
        original_fsync = os.fsync

        def change_input(fd):
            original_fsync(fd)
            with self.first.open("ab") as source:
                source.write(b"changed")

        with patch.object(author.os, "fsync", side_effect=change_input), self.assertRaisesRegex(OSError, "Map changed"):
            author.create_campaign(self.output, "local", self.missions)
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.glob(".campaign-*.tmp")), [])

    @unittest.skipIf(os.name == "nt", "Windows symlink creation can require privileges.")
    def test_refuses_linked_map_and_output_components(self):
        (self.root / "link.map").symlink_to(self.first)
        with self.assertRaisesRegex(ValueError, "Linked source"):
            author.create_campaign(self.output, "local", [("first", "link.map")])
        alias = self.root / "alias"
        alias.symlink_to(self.maps, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "Linked installer output"):
            author.create_campaign(alias / "campaign.json", "local", self.missions)
        self.assertFalse((self.maps / "campaign.json").exists())


if __name__ == "__main__":
    unittest.main()
