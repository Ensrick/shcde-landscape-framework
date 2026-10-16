"""Compare local source/target catalogs and prepared world-frame bindings.

This checks names, numeric slots and library integrity, not pose equivalence,
rendering, game mechanics or ownership. Reports contain metadata, not graphics.
"""
import argparse
from pathlib import Path
import local_installer as installer


def verify(source_path, target_path, library, output):
    bridge = installer.bridge
    source, target = bridge.catalog_at(source_path), bridge.catalog_at(target_path)
    bridge.require(source["game"] == "sh1de" and target["game"] == "shcde", "Expected SH1/SHC catalogs")
    installer.verify_library(library)
    definition = bridge.read_json(library / "library.json")
    world = bridge.read_json(bridge.within(library, definition["editor_pack"]) / "world.json")
    assets = {a["id"]: a for a in bridge.read_json(library / "pack/pack.json")["assets"]}
    source_names = {a["name"] for a in source["objects"] if a["type"] == "Sprite"}
    target_names = {a["name"] for a in target["objects"] if a["type"] == "Sprite"}
    rows = world["resources"]
    bridge.require(len(rows) == len({r["native_name"] for r in rows}), "Duplicate native world name")
    for row in rows:
        name = row["native_name"]
        bridge.require(name in source_names and assets[row["id"]]["source_name"] == name, "World source mismatch")
        family = next(prefix for prefix in installer.WORLD_GROUPS if name.startswith(prefix))
        bridge.require(row["native_group"] == installer.WORLD_GROUPS[family] and row["native_frame"] == int(name[len(family):]), "Wrong native frame identity")
    prepared = {r["native_name"] for r in rows}
    families = []
    for prefix, group in installer.WORLD_GROUPS.items():
        native = {name for name in target_names if name.startswith(prefix)}
        missing = sorted(native - prepared)
        if group != 29:
            bridge.require(not missing, f"Enabled family {prefix} lacks {len(missing)} frames")
        else:
            bridge.require("MAPPER_BIRCH" not in world["commands"], "Unmapped birch must remain unavailable")
        families.append({"family": prefix, "native_group": group, "native_frames": len(native),
                         "prepared_frames": len(native & prepared), "missing_frames": len(missing)})
    bridge.write_json(output, {"schema": 1, "source_fingerprint": source["source_fingerprint"],
        "target_fingerprint": target["source_fingerprint"], "families": families,
        "visual_or_game_acceptance": False})
    print(f"World bindings passed: {len(rows)} imported frame references; birch remains disabled.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-catalog", type=Path, required=True)
    parser.add_argument("--target-catalog", type=Path, required=True)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    verify(args.source_catalog, args.target_catalog, args.library, args.out)
