"""Prepare a local SH1:DE European GUI reference pack for the editor prototype.

Consumes a verified local GUI import and audits the installed Crusader HUD slots.
This does not install or launch a game, and does not declare placement support.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
import xml.etree.ElementTree as ET
import sh1de_bridge as bridge

P = "{http://schemas.microsoft.com/winfx/2006/xaml/presentation}"
X = "{http://schemas.microsoft.com/winfx/2006/xaml}"
LABELS = {
    "MAPPER_DIRT": "Earth and stones", "MAPPER_LAND": "Earth", "MAPPER_GRASS": "Grass",
    "MAPPER_OAK": "Oak", "MAPPER_PINE": "Pine", "MAPPER_CHESTNUT": "Chestnut", "MAPPER_BIRCH": "Birch",
}


def slots(xml):
    bridge.require("<!DOCTYPE" not in xml.upper() and "<!ENTITY" not in xml.upper(), "External XML is unsupported")
    result = {}
    for element in ET.fromstring(xml).iter():
        command = element.get("CommandParameter")
        if command not in LABELS or element.tag not in (P + "Button", P + "RadioButton"):
            continue
        name = element.get("Name") or element.get(X + "Name")
        bridge.require(name, f"Unnamed native editor slot for {command}")
        bridge.require(command not in result, f"Ambiguous editor command {command}")
        result[command] = element
    return result


def bindings(source_xml, target_xml):
    source, target = slots(source_xml), slots(target_xml)
    entries = []
    for command, label in LABELS.items():
        bridge.require(command in source and command in target, f"Required editor command absent: {command}")
        icons = []
        for state in range(1, 5):
            values = [value for key, value in source[command].attrib.items() if key.endswith("}PropEx.Sprite" + str(state))]
            bridge.require(len(values) == 1 and values[0].startswith("{StaticResource ") and values[0].endswith("}"),
                           f"Unknown icon state {state} for {command}")
            icons.append(values[0][len("{StaticResource "):-1])
        entries.append({"id": "sh1de:european/object/" + command.lower().replace("_", "-"),
                        "native_element": target[command].get("Name") or target[command].get(X + "Name"),
                        "native_command": command, "label": label, "icons": icons})
    return entries


def gui_recipe(catalog):
    bridge.require(catalog["game"] == "sh1de", "Expected an SH1:DE catalog")
    rows = [a for a in catalog["objects"]
            if (a["type"] == "Texture2D" and a["name"] in ("UI-MasterAtlas", "UI-CandleAtlas"))
            or (a.get("exporter") == "noesis-xaml" and a["name"] in ("UI-MasterAtlas", "UI-CandleAtlas", "HUD_Main"))]
    bridge.require(len(rows) == 5, "Expected five GUI inputs; rescan with Noesis support and inspect duplicate/missing names")
    return bridge.make_recipe(catalog, "sh1de:gui", rows)


def prepare(gui_pack, crusader_root, output):
    bridge.require(not output.exists(), "Output already exists; choose a new pack directory")
    bridge.verify_pack(gui_pack)
    manifest = bridge.read_json(gui_pack / "pack.json")
    bridge.require(manifest["source_game"] == "sh1de", "Expected an SH1:DE GUI import")
    huds = [a for a in manifest["assets"] if a["source_type"] == "MonoBehaviour" and a["source_name"] == "HUD_Main"]
    bridge.require(len(huds) == 1, "GUI import must include one SH1:DE HUD_Main for binding audit")
    source_xml = bridge.within(gui_pack, huds[0]["path"]).read_text(encoding="utf-8")
    root = bridge.data_root(crusader_root, "shcde")
    parser = bridge.unitypy()
    env = parser.load(str(root / "sharedassets1.assets"))
    objects = [o for o in env.objects if o.type.name == "MonoBehaviour" and o.peek_name() == "HUD_Main"]
    bridge.require(len(objects) == 1, "Expected one native Crusader HUD_Main")
    _, target_xml, _ = bridge.decode_noesis(objects[0].get_raw_data(), "HUD_Main")
    editor_objects = bindings(source_xml, target_xml)
    # Whole SH1 game screens are audit inputs only. Only data dictionaries and
    # atlas images are included in the local runtime reference pack.
    assets = [a for a in manifest["assets"] if a["source_type"] == "Texture2D" or a.get("xaml_root") == "ResourceDictionary"]
    bridge.require(assets, "No GUI atlases/dictionaries in import")
    output = output.resolve()
    bridge.require(not output.is_relative_to(root.resolve()), "Output must be outside the game data directory")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".lf-editor-", dir=output.parent) as temporary:
        staging = Path(temporary) / "European"
        staging.mkdir()
        imported = staging / "Imported"
        imported.mkdir()
        for asset in assets:
            path = bridge.within(gui_pack, asset["path"])
            destination = imported / asset["path"]
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, destination)
        filtered = dict(manifest, assets=assets)
        bridge.write_json(imported / "pack.json", filtered)
        bridge.write_json(staging / "landscape.json", {
            "schema": 1, "id": "sh1de:european", "label": "European", "imported_pack": "Imported",
            "native_assembly_sha256": bridge.sha_file(root / "Managed/Assembly-CSharp.dll"),
            "native_hud_sha256": hashlib.sha256(target_xml.encode()).hexdigest(),
            "source_hud_sha256": huds[0]["sha256"], "editor_objects": editor_objects,
        })
        bridge.verify_pack(imported)
        staging.rename(output)
    return {"editor_tools": len(editor_objects), "imported_resources": len(assets), "placement_ready": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    recipe = commands.add_parser("recipe", help="Select the exact five SH1 GUI import inputs")
    recipe.add_argument("--catalog", type=Path, required=True)
    recipe.add_argument("--out", type=Path, required=True)
    build = commands.add_parser("prepare", help="Audit native editor bindings and prepare the local pack")
    build.add_argument("--gui-pack", type=Path, required=True)
    build.add_argument("--crusader-root", type=Path, required=True)
    build.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "recipe":
            value = gui_recipe(bridge.catalog_at(args.catalog))
            bridge.write_json(args.out, value)
            print(json.dumps({"selected_assets": len(value["assets"])}))
        else:
            print(json.dumps(prepare(args.gui_pack, args.crusader_root, args.out), indent=2))
        return 0
    except (ValueError, KeyError, OSError, ET.ParseError) as error:
        print(f"Editor pack: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
