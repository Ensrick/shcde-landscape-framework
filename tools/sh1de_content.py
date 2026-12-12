"""Local source media library. Original maps are retained, never called converted.

Audio payloads are extracted without importing FMOD or running game code. FSB
payloads remain source data until a separately validated decoder is available.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import shutil
import gc

import sh1de_bridge as bridge

ALLOWED_FILES = {".map", ".wav", ".ogg", ".mp3", ".png", ".jpg", ".jpeg",
                 ".webm", ".html", ".css", ".ttf", ".txt", ".tex", ".mlb"}
LOOSE_AUDIO_FORMATS = {"wav", "ogg", "mp3"}


def discoverable_category(row):
    """Correct discovery for older manifests without changing their declared metadata."""
    category = row.get("category", "data")
    if (category == "data" and row.get("source_type") == "SourceFile"
            and row.get("format") in LOOSE_AUDIO_FORMATS and row.get("requires_conversion", False) is False):
        return "audio"
    return category


def loose_category(relative, extension):
    if extension == ".map":
        return "map"
    if extension[1:] in LOOSE_AUDIO_FORMATS:
        music = any(part.casefold() == "music" for part in Path(relative).parts[:-1])
        return "music" if music else "audio"
    return "video" if extension == ".webm" else "data"


def plain(path):
    # Check every existing ancestor, including junctions, before following it.
    for component in (path, *path.parents):
        if component.exists() or component.is_symlink():
            bridge.require(not component.is_symlink() and not getattr(component.lstat(), "st_file_attributes", 0) & 0x400,
                           "Linked source media paths are not supported")
    return path


def file_id(relative):
    bridge.relative_path(relative)
    slug = re.sub(r"[^a-z0-9._-]+", "-", Path(relative).stem.lower()).strip("-.")[:48] or "unnamed"
    digest = hashlib.sha256(relative.encode("utf-8")).hexdigest()[:20]
    return bridge.checked_id(f"sh1de:file-v1/{slug}-{digest}")


def object_id(row):
    key = json.dumps([row["container"], row["type"], row["name"]], ensure_ascii=False, separators=(",", ":"))
    digest = hashlib.sha256(key.encode()).hexdigest()[:20]
    slug = re.sub(r"[^a-z0-9._-]+", "-", row["name"].lower()).strip("-.")[:48] or "unnamed"
    return bridge.checked_id(f"sh1de:resource-v1/{row['type'].lower()}/{slug}-{digest}")


def loose_files(game_root):
    root = plain(game_root.absolute())
    for relative in ("Assets", bridge.DATA_DIRS["sh1de"] + "/Assets",
                     bridge.DATA_DIRS["sh1de"] + "/StreamingAssets"):
        directory = plain(root / relative)
        if not directory.exists():
            continue
        for path in sorted(directory.rglob("*")):
            plain(path)
            if not path.is_file():
                continue
            bridge.relative_path(path.relative_to(root).as_posix())
            yield path


def plan(game_root, catalog):
    root = game_root.absolute()
    candidates = []
    excluded = []
    for path in loose_files(root):
        name = path.relative_to(root).as_posix()
        if path.suffix.lower() not in ALLOWED_FILES:
            excluded.append(name)
            continue
        candidates.append({"source": name, "bytes": path.stat().st_size, "sha256": bridge.sha_file(path)})
    objects = [row for row in catalog["objects"] if row["type"] in ("AudioClip", "TextAsset", "Font")]
    ids = [file_id(row["source"]) for row in candidates] + [object_id(row) for row in objects]
    bridge.require(len(ids) == len(set(ids)), "Ambiguous source media IDs; source mapping review required")
    # Include classification in the revision identity. Reusing a prior source
    # plan must not silently keep its old labels after rebuilding the library.
    definition = {"schema": 1, "loose_category_revision": 2, "source_fingerprint": catalog["source_fingerprint"],
                  "files": candidates, "objects": objects, "excluded_files": excluded}
    definition["fingerprint"] = hashlib.sha256(json.dumps(definition, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return definition


def verify_files(game_root, definition):
    root = game_root.absolute()
    actual = {path.relative_to(root).as_posix() for path in loose_files(root) if path.suffix.lower() in ALLOWED_FILES}
    bridge.require(actual == {row["source"] for row in definition["files"]}, "Source media inventory changed; start conversion again")
    for row in definition["files"]:
        path = plain(game_root / row["source"])
        bridge.require(path.is_file() and path.stat().st_size == row["bytes"] and bridge.sha_file(path) == row["sha256"],
                       "Source media changed: " + row["source"])


def audio_format(payload):
    if payload.startswith(b"OggS"):
        return ".ogg", "ogg", False
    if payload.startswith(b"RIFF") and payload[8:12] == b"WAVE":
        return ".wav", "wav", False
    if payload[4:8] == b"ftyp":
        return ".m4a", "m4a", False
    if payload.startswith((b"FSB4", b"FSB5")):
        return ".fsb", "fmod-bank", True
    return ".audioclip", "unity-audio-source", True


def audio_bytes(data):
    if data.m_AudioData:
        return bytes(data.m_AudioData)
    if data.m_Resource:
        from UnityPy.helpers.ResourceReader import get_resource_data
        bridge.require(data.object_reader is not None, "AudioClip resource reader is missing")
        resource = data.m_Resource
        return get_resource_data(resource.m_Source, data.object_reader.assets_file, resource.m_Offset, resource.m_Size)
    raise ValueError("AudioClip has no embedded or external audio data")


def import_sources(game_root, catalog, definition, output, report=print):
    bridge.require(not output.resolve().is_relative_to(game_root.resolve()) and not game_root.resolve().is_relative_to(output.resolve()),
                   "Source media output must be separate from the source game")
    bridge.require(not output.exists(), "Source media output already exists")
    verify_files(game_root, definition)
    output.mkdir(parents=True)
    assets = []
    for row in definition["files"]:
        relative = row["source"]
        identity = file_id(relative)
        extension = Path(relative).suffix.lower()
        category = loose_category(relative, extension)
        filename = "files/" + hashlib.sha256(identity.encode()).hexdigest() + extension
        target = output / filename
        target.parent.mkdir(exist_ok=True)
        shutil.copy2(plain(game_root / relative), target)
        bridge.require(bridge.sha_file(target) == row["sha256"], "Copied source media changed")
        assets.append({"id": identity, "path": filename, "sha256": row["sha256"],
                       "source_type": "SourceFile", "source_name": Path(relative).name,
                       "source_relative": relative, "format": "sh1-map" if extension == ".map" else extension[1:],
                       "category": category, "requires_conversion": extension == ".map"})
    root = bridge.data_root(game_root, "sh1de")
    containers = {}
    for row in definition["objects"]:
        containers.setdefault(row["container"], []).append(row)
    for container, rows in sorted(containers.items()):
        report(f"Preserving {len(rows):,} audio/data resources from {container}.")
        env = bridge.unitypy().load(str(bridge.within(root, container)))
        lookup = {(Path(obj.assets_file.name).name, str(obj.path_id)): obj for obj in env.objects}
        for row in rows:
            obj = lookup.get((row["serialized_file"], row["path_id"]))
            bridge.require(obj is not None and obj.type.name == row["type"] and (obj.peek_name() or "") == row["name"],
                           "Source media object changed: " + row["name"])
            data = obj.parse_as_object()
            if row["type"] == "AudioClip":
                payload = audio_bytes(data)
                extension, encoding, conversion = audio_format(payload)
                extra = {"channels": data.m_Channels, "frequency": data.m_Frequency, "category": "audio"}
            elif row["type"] == "Font":
                payload = bytes(data.m_FontData or [])
                bridge.require(payload.startswith((b"\x00\x01\x00\x00", b"OTTO", b"ttcf")), "Font has no supported embedded font data: " + row["name"])
                extension, encoding, conversion = ".ttf", "truetype", False
                extra = {"category": "data"}
            else:
                payload = data.m_Script
                if isinstance(payload, str):
                    payload = payload.encode("utf-8", errors="surrogateescape")
                extension, encoding, conversion = ".bytes", "unity-text-source", True
                extra = {"category": "data"}
            bridge.require(payload, "Empty source media: " + row["name"])
            identity = object_id(row)
            filename = "objects/" + hashlib.sha256(identity.encode()).hexdigest() + extension
            target = output / filename
            target.parent.mkdir(exist_ok=True)
            target.write_bytes(payload)
            assets.append({"id": identity, "path": filename, "sha256": bridge.sha_file(target),
                           "source_type": row["type"], "source_name": row["name"], "source_key": row["key"],
                           "format": encoding, "requires_conversion": conversion, **extra})
        del lookup, env, obj, data
        gc.collect()
    verify_files(game_root, definition)
    bridge.verify_source(root, catalog)
    bridge.require(assets, "No source media was found")
    bridge.write_json(output / "pack.json", {"schema": 1, "pack_id": "sh1de:sources-v1", "source_game": "sh1de",
                      "source_fingerprint": catalog["source_fingerprint"], "assets": sorted(assets, key=lambda row: row["id"])})
    summary = {"assets": len(assets), "categories": dict(Counter(row["category"] for row in assets)),
               "requires_conversion": sum(row["requires_conversion"] for row in assets),
               "maps_playable": False, "campaign_playable": False, "excluded_files": definition["excluded_files"]}
    bridge.write_json(output / "summary.json", summary)
    return summary
