"""Generate the original, local Moorland grass reference pack."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import struct
import tempfile
import zlib

LANDSCAPE_ID = "landscape-example:moorland"
AUDITED_GAME_HASH = "bc8b6a395f01d48557db413600c8dd8d1fdfd3abdf97bfbbb68a3c56b04fd789"
GRASS_GROUP = 55
GRASS_FRAMES = range(457, 609)
GRASS_ASSET_ID = LANDSCAPE_ID + "/grass"
GRASS_COMMAND = "MAPPER_GRASS"
GRASS_SIZE = (64, 33)
DEFAULT_COLOR = (91, 116, 72)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_json(path: Path, data: dict) -> None:
    path.write_bytes((json.dumps(data, indent=2) + "\n").encode("utf-8"))


def png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def tile_png(color: tuple[int, int, int]) -> bytes:
    """Paint an original grass diamond using geometry and a fixed color pattern."""
    width, height = GRASS_SIZE
    pixels = bytearray()
    for y in range(height):
        pixels.append(0)
        for x in range(width):
            dx = abs(2 * x + 1 - width)
            dy = abs(2 * y + 1 - height)
            if dx * height + dy * width >= width * height:
                pixels.extend((0, 0, 0, 0))
                continue
            variation = (13 * x + 7 * y + 3 * ((x // 3) ^ (y // 2))) % 19 - 9
            shade = variation - dy // 6
            pixels.extend(min(255, max(0, channel + shade)) for channel in color)
            pixels.append(255)
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + png_chunk(b"IHDR", header)
            + png_chunk(b"IDAT", zlib.compress(pixels)) + png_chunk(b"IEND", b""))


def check_destination(output: Path) -> None:
    for path in reversed((output, *output.parents)):
        try:
            details = path.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(details.st_mode) or getattr(details, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f"Linked output paths are unsupported: {path}")
    if output.exists():
        raise FileExistsError(f"Choose a new pack directory: {output}")


def build_pack(output: Path, game_hash: str = AUDITED_GAME_HASH, *,
               color: tuple[int, int, int] = DEFAULT_COLOR) -> dict:
    """Write a new pack directory atomically and return its identity and counts."""
    if not re.fullmatch(r"[0-9a-f]{64}", game_hash):
        raise ValueError("Expected the lowercase SHA-256 of the managed game assembly")
    if len(color) != 3 or any(type(channel) is not int or not 0 <= channel <= 255 for channel in color):
        raise ValueError("Color must contain three integer channels from 0 to 255")
    output = Path(os.path.abspath(output))
    check_destination(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    png = tile_png(color)

    with tempfile.TemporaryDirectory(prefix=".moorland-", dir=output.parent) as temporary:
        staging = Path(temporary) / "Moorland"
        imported = staging / "Imported"
        imported.mkdir(parents=True)
        (imported / "grass.png").write_bytes(png)
        dictionary = (
            '<ResourceDictionary xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" '
            'xmlns:x="http://schemas.microsoft.com/winfx/2006/xaml">\n'
            '  <BitmapImage x:Key="MoorlandAtlas" UriSource="MoorlandAtlas.png"/>\n'
            f'  <CroppedBitmap x:Key="MoorlandGrass" Source="{{StaticResource MoorlandAtlas}}" '
            f'SourceRect="0,0,{GRASS_SIZE[0]},{GRASS_SIZE[1]}"/>\n'
            '</ResourceDictionary>\n'
        ).encode("utf-8")
        (imported / "icons.xaml").write_bytes(dictionary)
        write_json(imported / "pack.json", {
            "schema": 1,
            "pack_id": LANDSCAPE_ID,
            "source_game": "original",
            "assets": [
                {
                    "id": GRASS_ASSET_ID,
                    "source_type": "Sprite",
                    "source_name": "Moorland Grass",
                    "path": "grass.png",
                    "sha256": digest(png),
                    "image_size": GRASS_SIZE,
                    # Audited flat grass has a center anchor at (32, 16.5) in
                    # both its 32- and 33-pixel-tall source reference frames.
                    "pivot": [0.5, 0.5],
                    "pixels_per_unit": 64,
                },
                {
                    "id": LANDSCAPE_ID + "/icon-atlas",
                    "source_type": "Texture2D",
                    "source_name": "MoorlandAtlas",
                    "path": "grass.png",
                    "sha256": digest(png),
                    "image_size": GRASS_SIZE,
                },
                {
                    "id": LANDSCAPE_ID + "/icons",
                    "source_type": "MonoBehaviour",
                    "source_name": "Moorland Icons",
                    "path": "icons.xaml",
                    "sha256": digest(dictionary),
                    "format": "noesis-xaml",
                    "xaml_root": "ResourceDictionary",
                },
            ],
        })
        world = staging / "world.json"
        write_json(world, {
            "schema": 1,
            "landscape": LANDSCAPE_ID,
            "native_assembly_sha256": game_hash,
            "commands": [GRASS_COMMAND],
            "resources": [
                {"id": GRASS_ASSET_ID, "native_name": f"tile_land_macros {frame}",
                 "native_group": GRASS_GROUP, "native_frame": frame}
                for frame in GRASS_FRAMES
            ],
        })
        write_json(staging / "landscape.json", {
            "schema": 1,
            "id": LANDSCAPE_ID,
            "label": "Moorland",
            "imported_pack": "Imported",
            "native_assembly_sha256": game_hash,
            "world_definition_sha256": digest(world.read_bytes()),
            "editor_objects": [
                {"id": LANDSCAPE_ID + "/object/grass", "native_element": "ButtonMETextureGrass",
                 "native_command": GRASS_COMMAND, "label": "Moorland grass",
                 "icons": ["MoorlandGrass"] * 4},
            ],
        })
        check_destination(output)
        staging.rename(output)
    return {"landscape": LANDSCAPE_ID, "native_frames": len(GRASS_FRAMES), "output": str(output)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="New local pack directory")
    parser.add_argument("--game-hash", default=AUDITED_GAME_HASH,
                        help="Lowercase SHA-256 of the managed game assembly")
    args = parser.parse_args()
    try:
        print(json.dumps(build_pack(args.out, args.game_hash)))
    except (OSError, ValueError) as error:
        parser.exit(1, f"Moorland pack: {error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

