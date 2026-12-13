import hashlib
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import make_reference_grass_pack as moorland


class ReferenceGrassPackTests(unittest.TestCase):
    def test_pack_connects_editor_slot_and_all_native_grass_frames(self):
        with TemporaryDirectory() as temp:
            pack = Path(temp) / "Moorland"
            managed_hash = "b" * 64
            moorland.build_pack(pack, managed_hash)
            definition = json.loads((pack / "landscape.json").read_bytes())
            world_bytes = (pack / "world.json").read_bytes()
            world = json.loads(world_bytes)
            self.assertEqual(definition["id"], world["landscape"])
            self.assertEqual(definition["native_assembly_sha256"], managed_hash)
            self.assertEqual(world["native_assembly_sha256"], managed_hash)
            self.assertEqual(definition["world_definition_sha256"], hashlib.sha256(world_bytes).hexdigest())
            [slot] = definition["editor_objects"]
            self.assertEqual(slot["native_element"], "ButtonMETextureGrass")
            self.assertEqual(world["commands"], [slot["native_command"]])
            self.assertEqual(slot["icons"], ["MoorlandGrass"] * 4)
            frames = world["resources"]
            self.assertEqual(
                [(r["native_group"], r["native_frame"], r["native_name"]) for r in frames],
                [(55, frame, f"tile_land_macros {frame}") for frame in range(457, 609)],
            )
            imported = pack / definition["imported_pack"]
            assets = json.loads((imported / "pack.json").read_bytes())["assets"]
            for resource in assets:
                actual_sha = hashlib.sha256((imported / resource["path"]).read_bytes()).hexdigest()
                self.assertEqual(actual_sha, resource["sha256"])
            [sprite] = [asset for asset in assets if asset["source_type"] == "Sprite"]
            self.assertEqual({row["id"] for row in frames}, {sprite["id"]})
            image = (imported / sprite["path"]).read_bytes()
            self.assertEqual(image[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", image[16:24]), (64, 33))


    def test_existing_output_survives_and_two_original_colors_are_distinct(self):
        with TemporaryDirectory() as temp:
            first = Path(temp) / "first"
            second = Path(temp) / "second"
            moorland.build_pack(first)
            original = (first / "Imported" / "grass.png").read_bytes()
            with self.assertRaises(FileExistsError):
                moorland.build_pack(first, color=(92, 113, 138))
            self.assertEqual((first / "Imported" / "grass.png").read_bytes(), original)
            moorland.build_pack(second, color=(92, 113, 138))
            self.assertNotEqual((second / "Imported" / "grass.png").read_bytes(), original)
            invalid = Path(temp) / "invalid"
            with self.assertRaises(ValueError):
                moorland.build_pack(invalid, "wrong")
            self.assertFalse(invalid.exists())


if __name__ == "__main__":
    unittest.main()

