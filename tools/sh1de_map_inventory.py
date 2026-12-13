"""Read-only SH1:DE map layout inventory, never a map converter.

The audited source family has magic FFFFFFFF, directory tag 2036 and the
explicit versions below. Six length-prefixed blocks precede an optional empty
restart marker. The directory has seven words, five 100-element UInt32 arrays
and a trailing word. These structural fields were checked on local SH1 maps;
they do not establish terrain, object, event or objective meanings.

By default, only bounded directory and size headers are read. Explicit section
checks also decode selected payloads and verify their CRCs where available.
This tool does not write, extract or convert maps.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import stat
import struct
import sys

# Keep direct CLI use independent of the caller's current directory, including
# isolated Python. Only this tool's own repository directory is admitted.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from sh1de_content import file_id
from sh1de_bridge import relative_path


# Versions 201 and 202 share this directory framing. Recognition assigns no
# semantics to the additional sections in those versions.
AUDITED_VERSIONS = frozenset({152, 154, 155, 158, 201, 202})
SOURCE_PREFIX = "Stronghold 1 Definitive Edition_Data/StreamingAssets/Maps"
MAX_FILE_BYTES = 128 * 1024 * 1024
MAX_BLOCK_BYTES = 8 * 1024 * 1024
MAX_READ_BYTES = 64 * 1024
MAX_UNCOMPRESSED_BYTES = 1024 * 1024 * 1024
MAX_MAPS = 512


class PreflightError(ValueError):
    def __init__(self, kind, reason, observed=None):
        super().__init__(reason)
        self.kind = kind
        self.observed = observed


def require(condition, reason, kind="invalid", observed=None):
    if not condition:
        raise PreflightError(kind, reason, observed)


def plain(path):
    """Check lexical ancestors before resolving; no junction/symlink traversal."""
    path = Path(os.path.abspath(path))
    for part in (path, *path.parents):
        info = part.lstat()
        require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
                "Linked source paths are not supported.", "unsafe_path")
    require(path.resolve(strict=True) == path, "Source resolves through an alias.", "unsafe_path")
    return path


def signature(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


class HeaderReader:
    def __init__(self, stream, length):
        self.stream, self.length, self.bytes_read = stream, length, 0
        self.digest = hashlib.sha256()

    def read_at(self, offset, count):
        require(offset >= 0 and count >= 0 and offset <= self.length - count, "Truncated map structure.")
        require(self.bytes_read + count <= MAX_READ_BYTES, "Header read budget exceeded.", "unsupported")
        self.stream.seek(offset)
        data = self.stream.read(count)
        require(len(data) == count, "Source changed or ended during a header read.")
        self.bytes_read += count
        # This is an inspected-span witness, NOT a whole-file hash.
        self.digest.update(struct.pack("<QI", offset, count))
        self.digest.update(data)
        return data

    def word(self, offset):
        return struct.unpack("<I", self.read_at(offset, 4))[0]


def inspect_stream(stream, length):
    """Return structural metadata only; leaves all game record semantics unknown."""
    require(0 <= length <= MAX_FILE_BYTES, "Map exceeds the file-size preflight limit.", "unsupported")
    reader = HeaderReader(stream, length)
    magic = reader.word(0)
    require(magic == 0xFFFFFFFF, "Not the audited SH1 source magic.", "unsupported", {"magic": f"{magic:08X}"})
    position, blocks = 4, []
    for _ in range(6):
        size = reader.word(position)
        require(size <= MAX_BLOCK_BYTES, "Preamble block exceeds the preflight limit.", "unsupported")
        position += 4
        require(position <= length - size, "Preamble block is truncated.")
        blocks.append(size)
        position += size
    restart = None
    if blocks[5]:
        restart = reader.word(position)
        require(restart == 0, "Nonempty restart data is outside this map inventory family.", "unsupported")
        position += 4
    directory_offset = position
    tag = reader.word(position)
    require(tag == 2036, "Directory tag is outside the audited SH1 family.", "unsupported", {"directory_tag": tag})
    directory = reader.read_at(position + 4, tag - 4)
    words = struct.unpack("<508I", directory)
    payload_bytes, count, version = words[:3]
    require(version in AUDITED_VERSIONS, "Unreviewed SH1 directory version: " + str(version), "unsupported",
            {"magic": f"{magic:08X}", "directory_tag": tag, "directory_version": version})
    require(count <= 100, "Section count exceeds the 100-slot directory.")
    payload_offset = directory_offset + tag
    require(payload_offset <= length - payload_bytes, "Declared section payload is truncated.")
    rows, ids, end, total = [], set(), 0, 0
    for index in range(count):
        unpacked, stored, section_id, compressed, offset = (words[7 + array * 100 + index] for array in range(5))
        require(section_id not in ids, "Duplicate section ID: " + str(section_id))
        ids.add(section_id)
        require(compressed in (0, 1), "Unknown compression flag: " + str(compressed), "unsupported",
                {"section_id": section_id, "compression_flag": compressed})
        require(offset == end, "Sections are not contiguous in directory order.")
        require(offset <= payload_bytes - stored, "Section exceeds the declared payload.")
        total += unpacked
        require(total <= MAX_UNCOMPRESSED_BYTES, "Declared expansion exceeds the preflight limit.", "unsupported")
        crc = None
        if compressed:
            require(stored >= 12, "Compressed section lacks its size header.")
            declared, compressed_bytes, crc = struct.unpack("<III", reader.read_at(payload_offset + offset, 12))
            require((declared, compressed_bytes) == (unpacked, stored - 12),
                    "Compressed size header differs from the directory.")
        else:
            require(stored == unpacked, "Raw stored and uncompressed sizes differ.")
        rows.append({"id": section_id, "stored_bytes": stored, "uncompressed_bytes": unpacked,
                     "compression_flag": compressed, "relative_offset": offset,
                     "declared_crc32": crc, "contents_verified": False, "semantic_mapping": "unknown"})
        end = offset + stored
    require(end == payload_bytes, "Sections do not cover the declared payload exactly.")
    return {"magic": f"{magic:08X}", "preamble_block_bytes": blocks, "restart_bytes": restart,
            "directory_offset": directory_offset, "directory_tag": tag, "directory_version": version,
            "directory_capacity": 100, "directory_header_words": list(words[:7]),
            "directory_trailing_word": words[-1], "section_count": count,
            "payload_offset": payload_offset, "payload_bytes": payload_bytes,
            "opaque_tail_bytes": length - payload_offset - payload_bytes,
            "total_declared_uncompressed_bytes": total, "sections": rows,
            "header_bytes_read": reader.bytes_read, "inspected_span_sha256": reader.digest.hexdigest(),
            "full_file_sha256": None, "decompressed": False, "crc_verified": False}


def _section_checks(path, structure, requested):
    from sh1de_map_payload import PayloadError, SectionReader

    checks = []
    with SectionReader(path) as reader:
        require(reader.header_sha256 == structure["inspected_span_sha256"],
                "Map header changed before payload checks.")
        for section_id in requested:
            try:
                payload = reader.read(section_id)
            except PayloadError as error:
                checks.append({"id": section_id, "status": error.kind, "reason": str(error)})
                continue
            checks.append({"id": section_id, "status": "verified", "bytes": len(payload.data),
                           "sha256": hashlib.sha256(payload.data).hexdigest(), "crc_verified": payload.crc_verified,
                           "raw_size_validated": payload.raw_size_validated})
            del payload
    return checks


def inspect_file(path, source_relative, *, verify_sections=()):
    """Read one exact local source; retain failures as rows rather than silently omitting maps."""
    relative_path(source_relative)
    result = {"id": file_id(source_relative), "source_relative": source_relative,
              "status": "invalid", "inventory_applicable": False, "requires_conversion": True,
              "conversion_enabled": False, "playable": False, "scenario_role": "unknown", "campaign_order": None}
    try:
        path = plain(path)
        before = path.lstat()
        require(stat.S_ISREG(before.st_mode), "Source is not a regular file.", "unsafe_path")
        with path.open("rb") as stream:
            require(signature(os.fstat(stream.fileno())) == signature(before), "Source identity changed before reading.")
            result["structure"] = inspect_stream(stream, before.st_size)
            require(signature(os.fstat(stream.fileno())) == signature(before), "Source changed during reading.")
        require(signature(path.lstat()) == signature(before), "Source changed after reading.")
        plain(path)
        if verify_sections:
            result["section_checks"] = _section_checks(path, result["structure"], verify_sections)
            require(signature(path.lstat()) == signature(before), "Source changed during verification.")
        result.update(status="recognized_layout", inventory_applicable=True, bytes=before.st_size)
    except PreflightError as error:
        result.update(status=error.kind, reason=str(error))
        if error.observed is not None:
            result["observed"] = error.observed
    except OSError as error:
        result.update(status="unreadable", reason=error.__class__.__name__ + ": " + str(error))
    return result


def inventory(folder, names=None, source_prefix=SOURCE_PREFIX, *, verify_sections=()):
    """Inventory one explicit nonrecursive folder, or its explicitly selected basenames.

    The logical prefix matches the existing importer's source-relative paths.
    It is identity metadata, never an inferred installation or campaign order.
    """
    relative_path(source_prefix)
    verify_sections = tuple(verify_sections)
    if verify_sections:
        require(bool(names), "Select at least one explicit --map for payload verification.")
        require(all(type(section) is int and 0 <= section <= 0xFFFFFFFF for section in verify_sections)
                and len(verify_sections) == len(set(verify_sections)), "Select distinct unsigned section IDs.")
    folder = plain(folder)
    require(folder.is_dir(), "An explicit map folder is required.", "unsafe_path")
    if names is None:
        # Bound enumeration as well as file reads. Never follow subdirectories.
        names = []
        with os.scandir(folder) as entries:
            for index, entry in enumerate(entries):
                require(index < 4096, "Folder entry limit exceeded.", "unsupported")
                if entry.name.lower().endswith(".map"):
                    names.append(entry.name)
                    require(len(names) <= MAX_MAPS, "Map inventory limit exceeded.", "unsupported")
    require(0 < len(names) <= MAX_MAPS, "Select between 1 and 512 map basenames.", "unsupported")
    seen = set()
    for name in names:
        require(isinstance(name, str) and name and Path(name).name == name and "/" not in name and
                "\\" not in name and ":" not in name and name.lower().endswith(".map"),
                "Map selection must contain basenames ending in .map.", "unsafe_path")
        require(name.casefold() not in seen, "Case-insensitive duplicate map selection.", "unsafe_path")
        seen.add(name.casefold())
    rows = [inspect_file(folder / name, source_prefix + "/" + name, verify_sections=verify_sections)
            for name in sorted(names, key=lambda n: (n.casefold(), n))]
    return {"schema": "sh1de-map-inventory/1", "source_prefix": source_prefix, "maps": rows,
            "counts": dict(sorted(Counter(row["status"] for row in rows).items())),
            "read_only": True, "maps_converted": False, "maps_playable": False,
            "campaign_order_inferred": False, "full_content_verified": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--maps-folder", type=Path, required=True, help="Explicit local source map folder; not recursive.")
    parser.add_argument("--map", action="append", dest="names", help="Read only this exact basename; repeat to select several.")
    parser.add_argument("--verify-section", type=int, action="append", default=[],
                        help="Verify a selected section's payload, including its CRC when stored; repeat for several.")
    parser.add_argument("--source-prefix", default=SOURCE_PREFIX, help="Importer-relative identity prefix, never a filesystem destination.")
    args = parser.parse_args(argv)
    try:
        result = inventory(args.maps_folder, args.names, args.source_prefix, verify_sections=args.verify_section)
        code = 0 if all(row["status"] == "recognized_layout"
                        and all(check["status"] == "verified" for check in row.get("section_checks", ()))
                        for row in result["maps"]) else 1
    except (ValueError, OSError) as error:
        result = {"schema": "sh1de-map-inventory/1", "error": str(error), "read_only": True,
                  "maps_converted": False, "maps_playable": False}
        code = 2
    json.dump(result, sys.stdout, ensure_ascii=False, indent=2, allow_nan=False)
    sys.stdout.write("\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
