"""Catalog installed Unity graphics and build local, explicitly selected asset packs.

No game files are modified. Catalog locators are build-specific; pack asset IDs
are the stable public contract. This tool does not install a runtime plugin.
"""
from __future__ import annotations

import argparse
from collections import Counter
import gc
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys
import tempfile
import struct
import xml.etree.ElementTree as ET

UNITYPY_VERSION = "1.25.4"
DATA_DIRS = {
    "sh1de": "Stronghold 1 Definitive Edition_Data",
    "shcde": "Stronghold Crusader Definitive Edition_Data",
}
EXPORTERS = {"Sprite": "sprite", "Texture2D": "texture"}
ID_PATTERN = re.compile(r"[a-z0-9][a-z0-9._-]*:[a-z0-9][a-z0-9._/-]*\Z")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def checked_id(value):
    require(isinstance(value, str) and len(value) <= 128 and ID_PATTERN.fullmatch(value)
            and all(part not in ("", ".", "..") for part in value.split(":", 1)[1].split("/")),
            f"Invalid namespaced ID: {value!r}")
    return value


def relative_path(value):
    require(isinstance(value, str) and value and "\\" not in value and ":" not in value,
            f"Expected a relative POSIX path: {value!r}")
    parts = value.split("/")
    require(not value.startswith("/") and all(p not in ("", ".", "..") for p in parts),
            f"Unsafe relative path: {value!r}")
    require(all(not any(ord(c) < 32 for c in p) for p in parts), "Control character in path")
    return PurePosixPath(value)


def within(root, relative):
    path = root.joinpath(*relative_path(relative).parts).resolve()
    require(path.is_relative_to(root.resolve()), f"Path escapes source root: {relative}")
    return path


def sha_file(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, value):
    # Exclusive creation protects previous receipts and user-authored recipes.
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2, allow_nan=False)
        stream.write("\n")


def unitypy():
    try:
        import UnityPy
    except ImportError as error:
        raise ValueError("Install tools/import-requirements.txt in a local virtual environment") from error
    require(UnityPy.__version__ == UNITYPY_VERSION,
            f"Expected UnityPy {UNITYPY_VERSION}; found {UnityPy.__version__}")
    return UnityPy


def data_root(game_root, game):
    root = game_root.resolve()
    if root.name != DATA_DIRS[game]:
        root = root / DATA_DIRS[game]
    require((root / "resources.assets").is_file() and (root / "globalgamemanagers").is_file(),
            f"Not an installed {game} data directory: {root}")
    return root


def source_files(root):
    """Serialized assets, resource companions and StreamingAssets, excluding code."""
    paths = []
    for path in root.iterdir():
        if path.is_file() and (path.suffix.casefold() in (".assets", ".ress", ".resource")
                               or path.name == "globalgamemanagers"
                               or re.fullmatch(r"level\d+", path.name)):
            paths.append(path)
    streaming = root / "StreamingAssets"
    if streaming.is_dir():
        paths.extend(p for p in streaming.rglob("*") if p.is_file())
    for path in sorted(paths):
        require(not path.is_symlink() and path.resolve().is_relative_to(root.resolve()),
                f"Linked source outside data directory: {path.name}")
    return sorted(paths)


def is_container(path):
    if path.suffix.casefold() == ".assets" or path.name == "globalgamemanagers" or re.fullmatch(r"level\d+", path.name):
        return True
    with path.open("rb") as stream:
        return stream.read(8).startswith((b"UnityFS", b"UnityRaw", b"UnityWeb"))


def source_key(container, serialized_file, path_id):
    locator = json.dumps([container, serialized_file, str(path_id)], separators=(",", ":"))
    return hashlib.sha256(locator.encode("utf-8")).hexdigest()


def decode_noesis(raw, expected_name):
    """Read the audited little-endian Unity MonoBehaviour string layout.

    Read exact counted fields, rather than searching arbitrary bytes for XML.
    Unknown layouts are rejected. Returned XAML is data for local review/import;
    importing it does not install or execute a game screen.
    """
    cursor = 28  # GameObject PPtr, enabled/padding, script PPtr (Unity 64-bit IDs).
    def string_field():
        nonlocal cursor
        require(cursor + 4 <= len(raw), "Truncated Noesis field length")
        length = struct.unpack_from("<I", raw, cursor)[0]
        cursor += 4
        require(length <= 8 * 1024 * 1024 and cursor + length <= len(raw), "Invalid Noesis string length")
        value = raw[cursor:cursor + length].decode("utf-8")
        cursor = (cursor + length + 3) & ~3
        return value
    require(string_field() == expected_name, "Unknown MonoBehaviour layout")
    source_uri = string_field()
    relative_path(source_uri)
    require(source_uri.startswith(("Assets/", "Packages/")) and source_uri.endswith(".xaml"),
            "MonoBehaviour is not a Noesis XAML resource")
    text = string_field()
    require("<!DOCTYPE" not in text.upper() and "<!ENTITY" not in text.upper(), "XML entities are not supported")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as error:
        raise ValueError("Invalid Noesis XML") from error
    require(root.tag.startswith("{http://schemas.microsoft.com/winfx/2006/xaml/presentation}"),
            "Unknown Noesis presentation namespace")
    return source_uri, text, root


def classify_texture(row, data):
    stream = data.m_StreamData
    stored = bool(data.image_data) or bool(stream and stream.path and stream.size)
    row["stored_pixels"] = stored
    if not stored:
        row["exporter"] = None
        row["export_unavailable"] = "Runtime-generated texture has no stored pixel data"


def classify_cached_textures(game_root, catalog, report=None):
    """Upgrade older catalogs using source metadata, never texture names."""
    pending = [row for row in catalog["objects"] if row["type"] == "Texture2D" and "stored_pixels" not in row]
    root = data_root(game_root, catalog["game"])
    for container in sorted({row["container"] for row in pending}):
        env = unitypy().load(str(within(root, container)))
        objects = {(Path(obj.assets_file.name).name, str(obj.path_id)): obj for obj in env.objects}
        for row in pending:
            if row["container"] != container:
                continue
            obj = objects.get((row["serialized_file"], row["path_id"]))
            require(obj is not None and obj.type.name == "Texture2D" and (obj.peek_name() or "") == row["name"], "Texture source changed")
            classify_texture(row, obj.parse_as_object())
            if not row["stored_pixels"] and report:
                report(f"Catalog only: {row['name']} — {row['export_unavailable']}.")
        del objects, env
        gc.collect()
    return catalog


def scan(game_root, game, output, report=None):
    require(not output.exists(), "Catalog already exists; choose a new output")
    root = data_root(game_root, game)
    require(not output.resolve().is_relative_to(root), "Catalog output must be outside the game data directory")
    parser = unitypy()
    files, objects, errors = [], [], []
    for path in source_files(root):
        relative = path.relative_to(root).as_posix()
        container = is_container(path)
        files.append({"path": relative, "bytes": path.stat().st_size,
                      "sha256": sha_file(path), "container": container})
        if not container:
            continue
        if report:
            report(f"Reading {relative}")
        else:
            print(f"Scanning {relative}", file=sys.stderr, flush=True)
        env = None
        try:
            env = parser.load(str(path))
            for obj in env.objects:
                # Internal filenames identify objects in bundles. They are never
                # used as filesystem paths or public pack IDs.
                serialized = Path(obj.assets_file.name).name
                name_error = None
                try:
                    name = obj.peek_name() or ""
                except Exception as error:
                    name = ""
                    name_error = type(error).__name__
                row = {"key": source_key(relative, serialized, obj.path_id),
                       "container": relative, "serialized_file": serialized,
                       "path_id": str(obj.path_id), "type": obj.type.name, "name": name,
                       "exporter": EXPORTERS.get(obj.type.name)}
                if obj.type.name == "Texture2D" and not name_error:
                    classify_texture(row, obj.parse_as_object())
                if obj.type.name == "MonoBehaviour" and not name_error:
                    try:
                        uri, _, xml = decode_noesis(obj.get_raw_data(), name)
                        row.update({"exporter": "noesis-xaml", "source_uri": uri,
                                    "xaml_root": xml.tag.rsplit("}", 1)[-1]})
                    except (ValueError, UnicodeError, struct.error):
                        pass  # Other MonoBehaviours are cataloged, never exported as GUI.
                if name_error:
                    row["name_error"] = name_error
                objects.append(row)
        except Exception as error:
            errors.append({"container": relative, "error": f"{type(error).__name__}: {error}"})
        finally:
            del env
            gc.collect()
    files.sort(key=lambda row: row["path"])
    objects.sort(key=lambda row: (row["container"], row["serialized_file"], int(row["path_id"])))
    fingerprint = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    report = {"schema": 1, "game": game, "unitypy": UNITYPY_VERSION,
              "source_fingerprint": fingerprint, "files": files, "objects": objects,
              "counts": dict(sorted(Counter(o["type"] for o in objects).items())),
              "errors": errors, "complete": not errors}
    write_json(output, report)
    return {"objects": len(objects), "files": len(files), "counts": report["counts"], "complete": not errors}


def catalog_at(path):
    catalog = read_json(path)
    require(catalog.get("schema") == 1, "Unsupported catalog schema")
    require(catalog.get("complete") is True, "Catalog has scan errors; inspect errors before generating a pack")
    require(catalog.get("game") in DATA_DIRS, "Unknown source game")
    files = catalog["files"]
    paths = [str(relative_path(row["path"])) for row in files]
    require(len(paths) == len(set(paths)), "Duplicate file in source catalog")
    fingerprint = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    require(catalog.get("source_fingerprint") == fingerprint, "Catalog file table fingerprint mismatch")
    containers = {row["path"] for row in files if row["container"]}
    for row in catalog["objects"]:
        require(row["container"] in containers, "Source object references an uncataloged container")
        require(row["key"] == source_key(row["container"], row["serialized_file"], row["path_id"]),
                "Source locator key mismatch")
    keys = [row["key"] for row in catalog["objects"]]
    require(len(set(keys)) == len(keys), "Duplicate source locator in catalog")
    return catalog


def matches(catalog, asset_type=None, name=None, prefix=None):
    return [row for row in catalog["objects"]
            if (not asset_type or row["type"] == asset_type)
            and (name is None or name.casefold() in row["name"].casefold())
            and (prefix is None or row["name"].startswith(prefix))]


def make_recipe(catalog, pack_id, rows, qualified=False):
    checked_id(pack_id)
    require(rows, "No assets matched")
    namespace, pack_path = pack_id.split(":")
    assets = []
    seen = set()
    for row in rows:
        require(row["exporter"] is not None, f"{row['type']} is cataloged but needs an exporter")
        slug = re.sub(r"[^a-z0-9._-]+", "-", row["name"].lower()).strip("-.")
        require(slug, f"Asset {row['key']} needs an explicit logical ID")
        if qualified:
            # Explicit opt-in for duplicate source names. These IDs are tied to
            # this catalog; public semantic aliases should be authored separately.
            slug = row["key"][:24]
        logical = checked_id(f"{namespace}:{pack_path}/{row['type'].lower()}/{slug}")
        require(logical not in seen, f"Ambiguous asset name {row['name']!r}; select fewer assets or author explicit IDs")
        seen.add(logical)
        assets.append({"id": logical, "source_key": row["key"]})
    return {"schema": 1, "pack_id": pack_id, "source_game": catalog["game"],
            "source_fingerprint": catalog["source_fingerprint"], "assets": assets}


def validate_recipe(catalog, recipe):
    require(recipe.get("schema") == 1, "Unsupported recipe schema")
    checked_id(recipe["pack_id"])
    require(recipe.get("source_game") == catalog["game"], "Recipe source game mismatch")
    require(recipe.get("source_fingerprint") == catalog["source_fingerprint"],
            "Recipe was made for a different source build; recatalog and review the mapping")
    lookup = {row["key"]: row for row in catalog["objects"]}
    ids = set()
    selected = []
    require(isinstance(recipe.get("assets"), list) and recipe["assets"], "Recipe has no assets")
    for entry in recipe["assets"]:
        logical = checked_id(entry["id"])
        require(logical not in ids, f"Duplicate logical asset ID: {logical}")
        ids.add(logical)
        require(entry["source_key"] in lookup, f"Missing source: {entry['source_key']}")
        source = lookup[entry["source_key"]]
        require(source.get("exporter") in {"sprite", "texture", "noesis-xaml"},
                f"No graphics exporter for {source['type']}")
        selected.append((logical, source))
    return selected


def verify_source(root, catalog):
    # Check every companion resource too: image decoding may follow PPtrs into
    # files other than the selected object's serialized container.
    require({p.relative_to(root).as_posix() for p in source_files(root)} ==
            {row["path"] for row in catalog["files"]}, "Source file inventory changed; recatalog the installation")
    for row in catalog["files"]:
        path = within(root, row["path"])
        require(path.is_file() and path.stat().st_size == row["bytes"]
                and sha_file(path) == row["sha256"], f"Source changed or missing: {row['path']}")


def sprite_canvas(data, decoded_size):
    """Restore transparent trimmed margins without scaling or moving the pivot.

    UnityPy returns a tight image for some sprites (e.g. the SH1 UI mask).
    textureRectOffset is measured from the untrimmed rectangle's bottom left;
    PNG coordinates start at the top left. Atlas mismatches need their own audit.
    """
    size = (int(data.m_Rect.width), int(data.m_Rect.height))
    require(size[0] > 0 and size[1] > 0 and size == (data.m_Rect.width, data.m_Rect.height), "Invalid logical sprite rectangle")
    if tuple(decoded_size) == size:
        return size, (0, 0)
    require(not getattr(data, "m_SpriteAtlas", None), "Trimmed sprite atlas needs a verified canvas mapping")
    offset = data.m_RD.textureRectOffset
    left, bottom = round(offset.x), round(offset.y)
    top = size[1] - bottom - decoded_size[1]
    require(left >= 0 and bottom >= 0 and top >= 0 and left + decoded_size[0] <= size[0],
            "Decoded sprite exceeds its logical canvas")
    return size, (left, top)


def export_object(obj, target):
    if obj.type.name == "MonoBehaviour":
        uri, text, root = decode_noesis(obj.get_raw_data(), obj.peek_name() or "")
        target.write_text(text, encoding="utf-8", newline="\n")
        xkey = "{http://schemas.microsoft.com/winfx/2006/xaml}Key"
        return {"format": "noesis-xaml", "source_uri": uri,
                "xaml_root": root.tag.rsplit("}", 1)[-1],
                "resource_keys": [element.attrib[xkey] for element in root if xkey in element.attrib]}
    data = obj.parse_as_object()
    if obj.type.name == "Texture2D":
        storage = {}
        classify_texture(storage, data)
        require(storage["stored_pixels"], "Runtime-generated texture has no stored pixel data")
    image = data.image
    metadata = {}
    if obj.type.name == "Sprite":
        size, offset = sprite_canvas(data, image.size)
        if tuple(image.size) != size:
            from PIL import Image
            metadata.update({"decoded_size": list(image.size), "canvas_offset": list(offset)})
            canvas = Image.new("RGBA", size, (0, 0, 0, 0))
            canvas.paste(image.convert("RGBA"), offset)
            image = canvas
        metadata.update({"rect": {key: getattr(data.m_Rect, key) for key in ("x", "y", "width", "height")},
                         "pivot": [data.m_Pivot.x, data.m_Pivot.y],
                         "pixels_per_unit": data.m_PixelsToUnits,
                         "border": [getattr(data.m_Border, key) for key in ("x", "y", "z", "w")]})
    metadata["image_size"] = list(image.size)
    image.save(target, format="PNG")
    return metadata


def import_pack(game_root, catalog, recipe, output, report=None):
    selected = validate_recipe(catalog, recipe)
    root = data_root(game_root, catalog["game"])
    output = output.resolve()
    require(not output.is_relative_to(root) and not root.is_relative_to(output),
            "Pack output must be separate from the source game data")
    require(not output.exists(), "Pack output already exists; choose a new directory")
    verify_source(root, catalog)
    parser = unitypy()
    by_container = {}
    for logical, source in selected:
        by_container.setdefault(source["container"], []).append((logical, source))
    output.parent.mkdir(parents=True, exist_ok=True)
    # A failed import leaves no partial pack. The final directory appears only
    # after every requested asset and its receipt have been produced.
    with tempfile.TemporaryDirectory(prefix=".lf-import-", dir=output.parent) as temporary:
        staging = Path(temporary) / "pack"
        staging.mkdir()
        receipt = []
        for container, selections in sorted(by_container.items()):
            message = f"Importing {len(selections):,} assets from {container}"
            if report:
                report(message)
            else:
                print(message, file=sys.stderr, flush=True)
            env = parser.load(str(within(root, container)))
            objects = {(Path(o.assets_file.name).name, str(o.path_id)): o for o in env.objects}
            for logical, source in selections:
                obj = objects.get((source["serialized_file"], source["path_id"]))
                require(obj is not None and obj.type.name == source["type"]
                        and (obj.peek_name() or "") == source["name"], f"Source object mismatch: {logical}")
                is_xaml = source.get("exporter") == "noesis-xaml"
                filename = ("gui/" if is_xaml else "graphics/") + hashlib.sha256(logical.encode()).hexdigest() + (".xaml" if is_xaml else ".png")
                target = staging / filename
                target.parent.mkdir(exist_ok=True)
                # Multiple aliases may intentionally reference the same object.
                try:
                    metadata = export_object(obj, target)
                except Exception as error:
                    message = f"Cannot export {source['type']} {source['name']!r} ({logical}): {error}"
                    if report:
                        report(message)
                    raise ValueError(message) from error
                receipt.append({"id": logical, "path": filename, "sha256": sha_file(target),
                                "source_key": source["key"], "source_type": source["type"],
                                "source_name": source["name"], **metadata})
                if report and len(receipt) % 500 == 0:
                    report(f"Converted {len(receipt):,} of {len(selected):,} graphical resources.")
            del objects, env
            gc.collect()
        # Recheck after reading, including resources loaded lazily by UnityPy.
        verify_source(root, catalog)
        write_json(staging / "pack.json", {
            "schema": 1, "pack_id": recipe["pack_id"], "source_game": catalog["game"],
            "source_fingerprint": catalog["source_fingerprint"], "unitypy": UNITYPY_VERSION,
            "runtime_ready": False, "assets": sorted(receipt, key=lambda row: row["id"]),
        })
        staging.rename(output)
    return {"pack_id": recipe["pack_id"], "assets": len(receipt), "runtime_ready": False}


def verify_pack(root, report=None):
    manifest = read_json(root / "pack.json")
    require(manifest.get("schema") == 1, "Unsupported pack schema")
    checked_id(manifest["pack_id"])
    seen = set()
    for number, asset in enumerate(manifest["assets"], 1):
        checked_id(asset["id"])
        require(asset["id"] not in seen, "Duplicate asset ID in pack")
        seen.add(asset["id"])
        path = within(root, asset["path"])
        require(path.is_file() and sha_file(path) == asset["sha256"], f"Missing or changed graphic: {asset['id']}")
        if report and number % 1000 == 0:
            report(f"Checking imported files: {number:,} of {len(manifest['assets']):,}.")
    require(seen, "Empty pack")
    return {"pack_id": manifest["pack_id"], "verified_assets": len(seen)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    scan_cmd = commands.add_parser("scan", help="Inventory installed game data without decoding images")
    scan_cmd.add_argument("--game-root", type=Path, required=True)
    scan_cmd.add_argument("--game", choices=DATA_DIRS, default="sh1de")
    scan_cmd.add_argument("--out", type=Path, required=True)
    for command in ("find", "recipe"):
        sub = commands.add_parser(command)
        sub.add_argument("--catalog", type=Path, required=True)
        sub.add_argument("--type", dest="asset_type")
        sub.add_argument("--name")
        sub.add_argument("--prefix")
        if command == "recipe":
            sub.add_argument("--graphics", action="store_true", help="Select all supported graphical types")
            sub.add_argument("--ui", action="store_true", help="Select audited Noesis XAML objects")
            sub.add_argument("--qualified-ids", action="store_true", help="Use build-specific locator IDs for ambiguous source names")
            sub.add_argument("--pack-id", required=True)
            sub.add_argument("--out", type=Path, required=True)
        else:
            sub.add_argument("--limit", type=int, default=30)
    import_cmd = commands.add_parser("import", help="Build a local graphics pack; never install into a game")
    import_cmd.add_argument("--game-root", type=Path, required=True)
    import_cmd.add_argument("--catalog", type=Path, required=True)
    import_cmd.add_argument("--recipe", type=Path, required=True)
    import_cmd.add_argument("--out", type=Path, required=True)
    verify_cmd = commands.add_parser("verify", help="Check local pack paths and graphics hashes")
    verify_cmd.add_argument("--pack", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "scan":
            result = scan(args.game_root, args.game, args.out)
        elif args.command == "verify":
            result = verify_pack(args.pack)
        else:
            catalog = catalog_at(args.catalog)
            if args.command == "import":
                result = import_pack(args.game_root, catalog, read_json(args.recipe), args.out)
            else:
                rows = matches(catalog, args.asset_type, args.name, args.prefix)
                if args.command == "find":
                    require(args.limit >= 0, "Limit must be non-negative")
                    result = {"matched": len(rows), "objects": rows[:args.limit]}
                else:
                    if args.graphics or args.ui:
                        rows = [row for row in rows if (args.graphics and row["type"] in EXPORTERS)
                                or (args.ui and row.get("exporter") == "noesis-xaml")]
                    result = make_recipe(catalog, args.pack_id, rows, args.qualified_ids)
                    write_json(args.out, result)
                    result = {"pack_id": args.pack_id, "assets": len(rows)}
        print(json.dumps(result, indent=2, ensure_ascii=False))
        return 2 if result.get("complete") is False else 0
    except (ValueError, KeyError, TypeError, OSError) as error:
        print(f"Asset bridge: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
