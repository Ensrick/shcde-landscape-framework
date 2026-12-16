"""Source media contracts; no game media or binary fixtures are checked in."""
from pathlib import Path
import hashlib
import json
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_content as content
import local_installer as installer
from test_local_installer import game, library, write


class SourceMediaChecks(unittest.TestCase):
    def test_embedded_font_is_preserved_as_font_data_not_a_fake_texture(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1 = game(root, "sh1de")
            payload = b"\x00\x01\x00\x00Original synthetic font fixture"
            row = {"container": "resources.assets", "serialized_file": "resources.assets", "path_id": "1", "type": "Font", "name": "FixtureFont", "key": "fixture-font"}
            catalog = {"source_fingerprint": "fixture", "objects": [row]}
            plan = content.plan(sh1, catalog)
            obj = SimpleNamespace(assets_file=SimpleNamespace(name="resources.assets"), path_id=1, type=SimpleNamespace(name="Font"),
                                  peek_name=lambda: "FixtureFont", parse_as_object=lambda: SimpleNamespace(m_FontData=payload))
            parser = SimpleNamespace(load=lambda _: SimpleNamespace(objects=[obj]))
            with patch.object(content.bridge, "unitypy", return_value=parser), patch.object(content.bridge, "verify_source"):
                summary = content.import_sources(sh1, catalog, plan, root / "sources", report=lambda _: None)
            asset = installer.bridge.read_json(root / "sources/pack.json")["assets"][0]
            self.assertEqual(asset["source_type"], "Font")
            self.assertEqual(asset["format"], "truetype")
            self.assertFalse(asset["requires_conversion"])
            self.assertEqual((root / "sources" / asset["path"]).read_bytes(), payload)
            self.assertEqual(summary["assets"], 1)

    def test_maps_music_and_loose_data_get_stable_ids_and_original_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1 = game(root, "sh1de")
            relative = installer.bridge.DATA_DIRS["sh1de"] + "/StreamingAssets/"
            files = {relative + "Maps/Fixture.map": "original fixture map", relative + "music/Fixture.wav": "original fixture music",
                     "Assets/GUI/Speech/First.WAV": "original fixture voice one",
                     "Assets/GUI/Speech/Second.ogg": "original fixture voice two",
                     "Assets/GUI/Speech/Third.mp3": "original fixture voice three",
                     "Assets/Text/Fixture.txt": "original fixture text", "Assets/Text/Untrusted.dll": "excluded fixture code"}
            for name, text in files.items():
                path = sh1 / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)
            catalog = {"source_fingerprint": "fixture", "objects": []}
            plan = content.plan(sh1, catalog)
            self.assertEqual(len(plan["files"]), 6)
            self.assertEqual(plan["excluded_files"], ["Assets/Text/Untrusted.dll"])
            previous = {key: plan[key] for key in ("schema", "source_fingerprint", "files", "objects", "excluded_files")}
            previous_hash = hashlib.sha256(json.dumps(previous, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
            self.assertNotEqual(plan["fingerprint"], previous_hash, "Old classification must not reuse the new revision.")
            with patch.object(content.bridge, "verify_source"):
                summary = content.import_sources(sh1, catalog, plan, root / "sources")
            manifest = installer.bridge.read_json(root / "sources/pack.json")
            self.assertFalse(summary["maps_playable"])
            self.assertFalse(summary["campaign_playable"])
            self.assertEqual(summary["requires_conversion"], 1)
            self.assertEqual(summary["categories"], {"map": 1, "music": 1, "audio": 3, "data": 1})
            for row in manifest["assets"]:
                self.assertEqual((root / "sources" / row["path"]).read_text(), files[row["source_relative"]])
                self.assertEqual(row["id"], content.file_id(row["source_relative"]))
            self.assertEqual(installer.bridge.verify_pack(root / "sources")["verified_assets"], 6)

    def test_legacy_loose_speech_is_discoverable_without_rewriting_manifest_rows(self):
        for encoding in ("wav", "ogg", "mp3"):
            with self.subTest(encoding=encoding):
                row = {"category": "data", "format": encoding, "source_type": "SourceFile", "requires_conversion": False}
                self.assertEqual(content.discoverable_category(row), "audio")
                self.assertEqual(row["category"], "data")
                self.assertEqual(content.discoverable_category({**row, "category": "music"}), "music")
                self.assertEqual(content.discoverable_category({**row, "requires_conversion": True}), "data")

    def test_changed_sources_fail_before_copying_and_no_parent_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1 = game(root, "sh1de")
            path = sh1 / "Assets/Text/fixture.txt"
            path.parent.mkdir(parents=True)
            path.write_text("original fixture")
            catalog = {"source_fingerprint": "fixture", "objects": []}
            plan = content.plan(sh1, catalog)
            path.write_text("changed source")
            with self.assertRaisesRegex(ValueError, "changed"):
                content.import_sources(sh1, catalog, plan, root / "sources")
            self.assertFalse((root / "sources").exists())
            with self.assertRaises(ValueError):
                content.file_id("../outside.map")

    def test_compressed_audio_is_never_claimed_decoded_or_playable(self):
        self.assertEqual(content.audio_format(b"FSB5original synthetic audio"), (".fsb", "fmod-bank", True))
        self.assertEqual(content.audio_format(b"RIFF0000WAVEoriginal fixture"), (".wav", "wav", False))
        self.assertEqual(content.audio_format(b"OggSoriginal fixture"), (".ogg", "ogg", False))
        self.assertEqual(content.audio_format(b"unknown fixture")[2], True)

    def test_source_additions_and_output_inside_game_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1 = game(root, "sh1de")
            path = sh1 / "Assets/Text/fixture.txt"
            path.parent.mkdir(parents=True)
            path.write_text("original fixture")
            catalog = {"source_fingerprint": "fixture", "objects": []}
            plan = content.plan(sh1, catalog)
            with self.assertRaisesRegex(ValueError, "separate"):
                content.import_sources(sh1, catalog, plan, sh1 / "ImportedSources")
            (path.parent / "new-fixture.txt").write_text("added fixture")
            with self.assertRaisesRegex(ValueError, "inventory changed"):
                content.verify_files(sh1, plan)

    def test_source_media_manifest_and_files_are_pinned_by_library(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            revision = library(root / "revision", root / "sh1")
            source = revision / "sources/fixture.map"
            source.parent.mkdir()
            source.write_text("original fixture map")
            write(revision / "sources/pack.json", {"schema": 1, "pack_id": "sh1de:sources-v1", "source_game": "sh1de", "source_fingerprint": "fixture",
                "assets": [{"id": "sh1de:file-v1/fixture", "path": "fixture.map", "sha256": installer.bridge.sha_file(source)}]})
            metadata = installer.bridge.read_json(revision / "library.json")
            metadata.update(source_pack="sources", source_pack_manifest_sha256=installer.bridge.sha_file(revision / "sources/pack.json"))
            (revision / "library.json").unlink()
            write(revision / "library.json", metadata)
            installer.verify_library(revision)
            source.write_text("changed fixture map")
            with self.assertRaisesRegex(ValueError, "changed"):
                installer.verify_library(revision)


if __name__ == "__main__":
    unittest.main()
