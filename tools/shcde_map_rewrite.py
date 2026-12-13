"""Bounded fixed-section rewrite of Crusader v236/tag 4036 maps, without semantics.

Unknown sections, unused directory slots/words, preamble and opaque tail retain
exact bytes. Replacements keep IDs/order, compression flags and decoded lengths.
Only the payload total, stored lengths/offsets and changed DCL wrappers change.
The writer never publishes over an existing path. It verifies selected source
CRCs and compressor round trips, then publishes one complete same-volume file.
No game load, conversion validity or event/object meaning is inferred.
"""
from contextlib import contextmanager
import binascii
import hashlib
import os
from pathlib import Path
import stat
import struct
import tempfile

import sh1de_map_inventory as maps
import sh1de_map_payload as payload
from sh1de_map_payload import encode_dcl_literals
from sh1de_output_paths import checked_output

MAGIC = 0xFFFFFFFE
DIRECTORY_TAG = 4036
VERSION = 236
CAPACITY = 200
MAX_FILE_BYTES = maps.MAX_FILE_BYTES
MAX_REPLACEMENT_BYTES = 64 * 1024 * 1024
_COPY_BYTES = 1024 * 1024
require = maps.require


def inspect_stream(stream, length):
    """Inspect bounded structural fields only; unknown section bodies stay opaque."""
    require(type(length) is int and 0 <= length <= MAX_FILE_BYTES, "Map exceeds the rewrite file limit.")
    reader = maps.HeaderReader(stream, length)
    require(reader.word(0) == MAGIC, "Expected Crusader magic FFFFFFFE.", "unsupported")
    position, blocks = 4, []
    for _ in range(6):
        size = reader.word(position)
        require(size <= maps.MAX_BLOCK_BYTES, "Preamble block exceeds the rewrite limit.")
        position += 4
        require(position <= length - size, "Truncated preamble block.")
        blocks.append(size)
        position += size
    restart = None
    if blocks[-1]:
        restart = reader.word(position)
        require(restart == 0, "Nonempty restart data is unsupported.", "unsupported")
        position += 4
    directory_offset = position
    require(reader.word(position) == DIRECTORY_TAG, "Expected Crusader directory tag 4036.", "unsupported")
    words = struct.unpack("<1008I", reader.read_at(position + 4, DIRECTORY_TAG - 4))
    total, count, version = words[:3]
    require(version == VERSION, "Only Crusader directory version 236 is supported.", "unsupported")
    require(0 < count <= CAPACITY, "Invalid section count.")
    payload_offset = position + DIRECTORY_TAG
    require(payload_offset <= length - total, "Truncated declared payload.")
    end, expanded, ids, rows = 0, 0, set(), []
    for index in range(count):
        unpacked, stored, identity, flag, offset = (words[7 + array * CAPACITY + index] for array in range(5))
        require(identity not in ids, "Duplicate section ID.")
        ids.add(identity)
        require(flag in (0, 1), "Unsupported compression flag.", "unsupported")
        require(offset == end and offset <= total - stored, "Noncontiguous or out-of-range section.")
        expanded += unpacked
        require(expanded <= maps.MAX_UNCOMPRESSED_BYTES, "Declared expansion exceeds the rewrite limit.")
        crc = None
        if flag:
            require(stored >= 12, "Compressed section lacks its wrapper.")
            declared, encoded, crc = struct.unpack("<III", reader.read_at(payload_offset + offset, 12))
            require((declared, encoded) == (unpacked, stored - 12), "Compressed wrapper lengths differ from directory.")
        else:
            require(stored == unpacked, "Raw section size differs from directory.")
        rows.append({"id": identity, "index": index, "compression_flag": flag, "uncompressed_bytes": unpacked,
                     "stored_bytes": stored, "relative_offset": offset, "absolute_offset": payload_offset + offset,
                     "declared_crc32": crc, "contents_verified": False, "semantic_mapping": "unknown"})
        end += stored
    require(end == total, "Sections do not cover the declared payload exactly.")
    return {"magic": MAGIC, "directory_tag": DIRECTORY_TAG, "directory_version": VERSION,
            "directory_offset": directory_offset, "payload_offset": payload_offset, "payload_bytes": total,
            "directory_capacity": CAPACITY, "section_count": count, "sections": rows,
            "preamble_block_bytes": blocks, "restart_bytes": restart,
            "opaque_tail_bytes": length - payload_offset - total, "file_bytes": length,
            "all_contents_verified": False, "semantic_mapping": "unknown"}


def _stable(path, stream, signature):
    require(maps.signature(os.fstat(stream.fileno())) == signature
            and maps.signature(maps.plain(path).lstat()) == signature,
            "Source changed during map access.", "source_changed")


@contextmanager
def _source(path, *, postcheck=True):
    path = maps.plain(path)
    status = path.lstat()
    require(stat.S_ISREG(status.st_mode) and status.st_size <= MAX_FILE_BYTES, "Expected a bounded regular map file.")
    signature = maps.signature(status)
    with path.open("rb") as stream:
        _stable(path, stream, signature)
        yield path, stream, status.st_size, signature
        if postcheck:
            _stable(path, stream, signature)


def inspect_file(path):
    with _source(path) as (_, stream, length, _):
        return inspect_stream(stream, length)


def _limit(limit):
    require(type(limit) is int and 0 < limit <= payload.MAX_SECTION_BYTES, "Section limit must be between 1 and 64 MiB.")


def _row(layout, identity):
    require(type(identity) is int, "Section ID must be an integer.")
    row = next((row for row in layout["sections"] if row["id"] == identity), None)
    require(row is not None, "Requested section ID is absent.", "missing_section")
    return row


def _read(stream, row, limit):
    _limit(limit)
    require(row["uncompressed_bytes"] <= limit and row["stored_bytes"] <= payload.MAX_SECTION_BYTES,
            "Selected section exceeds its input/output limit.", "limit")
    stream.seek(row["absolute_offset"])
    stored = stream.read(row["stored_bytes"])
    require(len(stored) == row["stored_bytes"], "Selected section was truncated.", "source_changed")
    actual = None
    if row["compression_flag"]:
        declared, encoded, crc = struct.unpack("<III", stored[:12])
        require((declared, encoded, crc) == (row["uncompressed_bytes"], len(stored) - 12, row["declared_crc32"]),
                "Selected compressed wrapper changed.", "source_changed")
        data = payload.decode_dcl(memoryview(stored)[12:], declared, max_output_bytes=limit,
                                  max_input_bytes=payload.MAX_SECTION_BYTES)
        actual = binascii.crc32(data) & 0xFFFFFFFF
        require(actual == crc, "Selected section CRC-32 mismatch.", "crc_mismatch")
    else:
        data = stored
    info = dict(row, actual_crc32=actual, crc_verified=bool(row["compression_flag"]),
                raw_size_validated=not row["compression_flag"], contents_verified=True)
    return data, info


def read_section(path, section_id, *, max_section_bytes=payload.DEFAULT_LIMIT, with_info=False):
    """Return bytes only after exact size/DCL/CRC checks; raw sections have no CRC.

    with_info=True returns (bytes, metadata), including actual/declared CRC and
    source offsets. No successful check of other opaque sections is implied.
    """
    with _source(path) as (_, stream, length, _):
        result = _read(stream, _row(inspect_stream(stream, length), section_id), max_section_bytes)
        return result if with_info else result[0]


def _copy(source, target, start, count):
    source.seek(start)
    while count:
        block = source.read(min(count, _COPY_BYTES))
        require(block, "Source ended during map copy.", "source_changed")
        target.write(block)
        count -= len(block)


def _hash(stream):
    stream.seek(0)
    digest = hashlib.sha256()
    while block := stream.read(_COPY_BYTES):
        digest.update(block)
    return digest.hexdigest()


def rewrite_map(source, output, replacements, *, compressor=None, protected_roots=(),
                max_section_bytes=payload.DEFAULT_LIMIT, expected_signature=None):
    """Write a fresh, independently verified map with fixed decoded-size replacements.

    compressor is a trusted bounded callable(bytes)->DCL bytes, not a wrapper.
    expected_signature optionally binds a prior semantic read to the same source
    identity/size/mtime before any temporary output. The default compressor is
    encode_dcl_literals from the existing payload module. Every
    changed compressed result is decoded and byte-compared before publication.
    Callers supply protected game/library roots; source itself is always guarded.
    File identity/size/mtime checks detect ordinary concurrent changes, not hostile
    same-metadata rewrites. Atomic hard-link publication requires filesystem support.
    """
    _limit(max_section_bytes)
    require(isinstance(replacements, dict) and len(replacements) <= CAPACITY, "Expected a bounded section replacement dictionary.")
    require(all(type(k) is int and isinstance(v, bytes) for k, v in replacements.items()), "Replacements must map integer IDs to immutable bytes.")
    require(sum(map(len, replacements.values())) <= MAX_REPLACEMENT_BYTES, "Combined replacements exceed 64 MiB.", "limit")
    with _source(source, postcheck=False) as (source, stream, length, signature):
        require(expected_signature is None or expected_signature == signature,
                "Source differs from the expected initial signature.", "source_changed")
        output = checked_output(output, (source, *protected_roots))
        require(output.parent.is_dir() and not output.exists(), "Choose a fresh output in an existing independent directory.", "unsafe_path")
        parent = output.parent.stat()
        layout = inspect_stream(stream, length)
        source_hash = _hash(stream)
        encoded, changed, source_checks = {}, [], []
        for identity, data in replacements.items():
            row = _row(layout, identity)
            require(len(data) == row["uncompressed_bytes"], "Fixed-section replacement changes its decoded length.")
            original, info = _read(stream, row, max_section_bytes)
            source_checks.append({k: v for k, v in info.items() if k != "semantic_mapping"})
            if data == original:
                continue
            if row["compression_flag"]:
                bound = min(payload.MAX_SECTION_BYTES, len(data) * 9 // 8 + 16)
                if compressor is None:
                    packed = encode_dcl_literals(data, max_input_bytes=max_section_bytes, max_output_bytes=bound)
                else:
                    packed = compressor(data)
                require(isinstance(packed, bytes) and 0 < len(packed) <= bound, "Compressor result exceeds its encoded bound.")
                require(payload.decode_dcl(packed, len(data), max_output_bytes=max_section_bytes, max_input_bytes=bound) == data,
                        "Compressor round trip differs from replacement.")
                stored = struct.pack("<III", len(data), len(packed), binascii.crc32(data) & 0xFFFFFFFF) + packed
            else:
                stored = data
            encoded[identity] = stored
            changed.append(identity)
        total = sum(len(encoded.get(row["id"], b"")) if row["id"] in encoded else row["stored_bytes"] for row in layout["sections"])
        new_length = length - layout["payload_bytes"] + total
        require(new_length <= MAX_FILE_BYTES, "Rewritten map exceeds the file limit.", "limit")
        stream.seek(layout["directory_offset"])
        directory = bytearray(stream.read(DIRECTORY_TAG))
        struct.pack_into("<I", directory, 4, total)
        offset = 0
        for row in layout["sections"]:
            stored = len(encoded[row["id"]]) if row["id"] in encoded else row["stored_bytes"]
            struct.pack_into("<I", directory, 4 + 4 * (7 + CAPACITY + row["index"]), stored)
            struct.pack_into("<I", directory, 4 + 4 * (7 + 4 * CAPACITY + row["index"]), offset)
            offset += stored
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w+b", prefix=".shc-rewrite-", suffix=".tmp", dir=output.parent, delete=False) as target:
                temporary = Path(target.name)
                _copy(stream, target, 0, layout["directory_offset"])
                target.write(directory)
                for row in layout["sections"]:
                    if row["id"] in encoded:
                        target.write(encoded[row["id"]])
                    else:
                        _copy(stream, target, row["absolute_offset"], row["stored_bytes"])
                _copy(stream, target, layout["payload_offset"] + layout["payload_bytes"], layout["opaque_tail_bytes"])
                target.flush()
                os.fsync(target.fileno())
                require(target.tell() == new_length, "Rewritten output length mismatch.")
                result = inspect_stream(target, new_length)
                for identity, data in replacements.items():
                    require(_read(target, _row(result, identity), max_section_bytes)[0] == data, "Written replacement differs.")
                output_hash = _hash(target)
                checked_output(output, (source, *protected_roots))
                current = maps.plain(output.parent).stat()
                require((current.st_dev, current.st_ino) == (parent.st_dev, parent.st_ino), "Output directory changed.", "unsafe_path")
            # Both names are on the same volume. link() atomically refuses a
            # concurrent winner, unlike os.replace or POSIX rename.
            # Complete source checks before commit: a later source edit must not
            # report this already-published complete output as a failed write.
            _stable(source, stream, signature)
            os.link(temporary, output)
            return {"source": str(source), "source_sha256": source_hash, "source_bytes": length,
                    "output": str(output), "output_sha256": output_hash, "output_bytes": new_length,
                    "replaced_sections": sorted(changed), "selected_source_checks": source_checks,
                    "preamble_preserved": True, "opaque_sections_preserved": True, "opaque_tail_preserved": True,
                    "directory_version": VERSION, "directory_tag": DIRECTORY_TAG,
                    "runtime_readiness_checked": False, "semantic_mapping": "unknown"}
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
