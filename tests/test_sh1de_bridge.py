"""Synthetic contract tests. No UnityPy, game data or artwork is required."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
import struct
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location("bridge", Path(__file__).resolve().parents[1] / "tools/sh1de_bridge.py")
bridge = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bridge)


def source(name="grass 1", key="a", kind="Sprite"):
    return {"key": key, "container": "resources.assets", "serialized_file": "resources.assets",
            "path_id": "1", "type": kind, "name": name, "exporter": bridge.EXPORTERS.get(kind)}


def catalog(rows=None):
    return {"schema": 1, "game": "sh1de", "complete": True,
            "source_fingerprint": "test-build", "files": [], "objects": rows or [source()]}


class BridgeTests(unittest.TestCase):
    def test_generated_font_texture_is_cataloged_without_inventing_pixels(self):
        row = source("FixtureGeneratedFont", kind="Texture2D")
        data = SimpleNamespace(image_data=b"", m_StreamData=SimpleNamespace(path="", size=0))
        bridge.classify_texture(row, data)
        self.assertFalse(row["stored_pixels"])
        self.assertIsNone(row["exporter"])
        self.assertIn("no stored pixel", row["export_unavailable"])
        for data in (SimpleNamespace(image_data=b"original fixture pixels", m_StreamData=None),
                     SimpleNamespace(image_data=b"", m_StreamData=SimpleNamespace(path="fixture.resource", size=12))):
            row = source("FixtureStoredPixels", kind="Texture2D")
            bridge.classify_texture(row, data)
            self.assertTrue(row["stored_pixels"])
            self.assertEqual(row["exporter"], "texture")

    def test_trimmed_sprite_keeps_logical_canvas_and_unmodified_pivot(self):
        # Reproduces the UIMask geometry without using any source pixels.
        data = SimpleNamespace(m_Rect=SimpleNamespace(width=32.0, height=32.0),
            m_Pivot=SimpleNamespace(x=0.5, y=0.5), m_RD=SimpleNamespace(textureRectOffset=SimpleNamespace(x=2.02675, y=2.02675)))
        self.assertEqual(bridge.sprite_canvas(data, (28, 28)), ((32, 32), (2, 2)))
        self.assertEqual((data.m_Pivot.x, data.m_Pivot.y), (0.5, 0.5))
        data.m_RD.textureRectOffset = SimpleNamespace(x=3, y=5)
        data.m_Rect.height = 24
        self.assertEqual(bridge.sprite_canvas(data, (10, 8)), ((32, 24), (3, 11)))
        self.assertEqual(bridge.sprite_canvas(data, (32, 24)), ((32, 24), (0, 0)))
        with self.assertRaisesRegex(ValueError, "exceeds"):
            bridge.sprite_canvas(data, (40, 24))
        data.m_SpriteAtlas = object()
        with self.assertRaisesRegex(ValueError, "atlas"):
            bridge.sprite_canvas(data, (10, 8))

    def test_noesis_counted_strings_and_dependencies_are_not_part_of_xml(self):
        def field(text):
            data = text.encode("utf-8")
            data = struct.pack("<I", len(data)) + data
            return data + b"\0" * (-len(data) % 4)
        xml = '<ResourceDictionary xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation"/>'
        raw = bytes(28) + field("FixtureUI") + field("Assets/GUI/Fixture.xaml") + field(xml) + b"trailing dependency > bytes"
        uri, text, root = bridge.decode_noesis(raw, "FixtureUI")
        self.assertEqual(uri, "Assets/GUI/Fixture.xaml")
        self.assertEqual(text, xml)
        self.assertTrue(root.tag.endswith("ResourceDictionary"))
        with self.assertRaises(ValueError):
            bridge.decode_noesis(raw, "AnotherName")
        with self.assertRaises(ValueError):
            bridge.decode_noesis(raw[:40], "FixtureUI")
        malicious = '<!DOCTYPE a [<!ENTITY b "bad">]>' + xml
        with self.assertRaises(ValueError):
            bridge.decode_noesis(bytes(28) + field("FixtureUI") + field("Assets/GUI/Fixture.xaml") + field(malicious), "FixtureUI")

    def test_namespaced_ids_and_paths(self):
        self.assertEqual(bridge.checked_id("fixture:terrain/grass-1"), "fixture:terrain/grass-1")
        for value in ("Fixture:grass", "grass", "fixture:../grass", "fixture:foo//bar", "fixture:/foo", "fixture:x/.."):
            with self.subTest(value=value), self.assertRaises(ValueError):
                bridge.checked_id(value)
        for value in ("../escape", "/escape", "C:/escape", "foo\\bar", "a//b", "a/./b", "a/\x00b"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                bridge.relative_path(value)

    def test_recipe_preserves_explicit_source_locator(self):
        cat = catalog()
        recipe = bridge.make_recipe(cat, "fixture:european", cat["objects"])
        self.assertEqual(recipe["assets"], [{"id": "fixture:european/sprite/grass-1", "source_key": "a"}])
        self.assertEqual(bridge.validate_recipe(cat, recipe)[0][1], cat["objects"][0])

    def test_recipe_rejects_ambiguity_instead_of_changing_ids(self):
        rows = [source("grass 1", "a"), source("grass-1", "b")]
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            bridge.make_recipe(catalog(rows), "fixture:european", rows)

    def test_unsupported_assets_are_cataloged_without_promising_export(self):
        row = source(kind="Material")
        self.assertIsNone(row["exporter"])
        with self.assertRaisesRegex(ValueError, "needs an exporter"):
            bridge.make_recipe(catalog([row]), "fixture:european", [row])

    def test_qualified_ids_allow_full_inventory_without_name_collisions(self):
        rows = [source("logo1", "a"), source("logo1", "b")]
        result = bridge.make_recipe(catalog(rows), "fixture:graphics", rows, qualified=True)
        self.assertEqual(len({a["id"] for a in result["assets"]}), 2)

    def test_recipe_rejects_wrong_build_and_duplicate_ids(self):
        cat = catalog()
        recipe = bridge.make_recipe(cat, "fixture:european", cat["objects"])
        wrong = deepcopy(recipe)
        wrong["source_fingerprint"] = "different-build"
        with self.assertRaisesRegex(ValueError, "different source build"):
            bridge.validate_recipe(cat, wrong)
        recipe["assets"].append(recipe["assets"][0])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            bridge.validate_recipe(cat, recipe)

    def test_source_changed_and_traversal(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "source.resource"
            path.write_bytes(b"original synthetic bytes")
            cat = {"files": [{"path": path.name, "bytes": path.stat().st_size, "sha256": bridge.sha_file(path)}]}
            bridge.verify_source(root, cat)
            path.write_bytes(b"different synthetic data")
            with self.assertRaisesRegex(ValueError, "Source changed"):
                bridge.verify_source(root, cat)
            cat["files"][0]["path"] = "../outside"
            with self.assertRaises(ValueError):
                bridge.verify_source(root, cat)

    def test_catalog_errors_are_not_a_success(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "catalog.json"
            cat = catalog()
            cat["complete"] = False
            bridge.write_json(path, cat)
            with self.assertRaisesRegex(ValueError, "scan errors"):
                bridge.catalog_at(path)

    def test_existing_receipts_are_preserved(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "report.json"
            bridge.write_json(path, {"original": True})
            with self.assertRaises(FileExistsError):
                bridge.write_json(path, {"original": False})
            self.assertTrue(bridge.read_json(path)["original"])

    def test_source_key_disambiguates_containers_and_internal_files(self):
        key = bridge.source_key("a.assets", "main", 1)
        self.assertNotEqual(key, bridge.source_key("b.assets", "main", 1))
        self.assertNotEqual(key, bridge.source_key("a.assets", "other", 1))
        self.assertEqual(key, bridge.source_key("a.assets", "main", "1"))

    def test_import_uses_staging_and_preserves_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            root = base / bridge.DATA_DIRS["sh1de"]
            root.mkdir()
            for name in ("resources.assets", "globalgamemanagers"):
                (root / name).write_bytes(b"synthetic serialized data")
            cat = catalog()
            cat["files"] = [{"path": p.name, "bytes": p.stat().st_size, "sha256": bridge.sha_file(p)} for p in root.iterdir()]
            recipe = bridge.make_recipe(cat, "fixture:european", cat["objects"])
            obj = SimpleNamespace(assets_file=SimpleNamespace(name="resources.assets"), path_id=1,
                                  type=SimpleNamespace(name="Sprite"), peek_name=lambda: "grass 1")
            parser = SimpleNamespace(load=lambda path: SimpleNamespace(objects=[obj]))
            output = base / "pack"
            def export(_obj, path):
                path.write_bytes(b"synthetic graphic")
                return {"pivot": [0.5, 0.25], "image_size": [64, 32]}
            with patch.object(bridge, "unitypy", return_value=parser), patch.object(bridge, "export_object", side_effect=export):
                result = bridge.import_pack(base, cat, recipe, output)
            receipt = bridge.read_json(output / "pack.json")
            self.assertEqual(result["assets"], 1)
            self.assertFalse(result["runtime_ready"])
            asset = receipt["assets"][0]
            self.assertEqual(asset["pivot"], [0.5, 0.25])
            self.assertEqual(bridge.sha_file(output / asset["path"]), asset["sha256"])
            self.assertEqual(bridge.verify_pack(output)["verified_assets"], 1)
            (output / asset["path"]).write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "changed graphic"):
                bridge.verify_pack(output)
            bridge.verify_source(root, cat)
            with patch.object(bridge, "unitypy", return_value=parser), patch.object(bridge, "export_object", side_effect=ValueError("decode failed")):
                with self.assertRaisesRegex(ValueError, "decode failed"):
                    bridge.import_pack(base, cat, recipe, base / "failed-pack")
            self.assertFalse((base / "failed-pack").exists())
            self.assertFalse(list(base.glob(".lf-import-*")))

    def test_find_is_explicit_about_type_and_names(self):
        cat = catalog([source(), source("grass 2", "b"), source("grass", "c", "Texture2D")])
        self.assertEqual(len(bridge.matches(cat, "Sprite", prefix="grass ")), 2)
        self.assertEqual(len(bridge.matches(cat, name="GRASS")), 3)


if __name__ == "__main__":
    unittest.main()
