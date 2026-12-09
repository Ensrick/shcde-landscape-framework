"""Bounded, read-only SH1:DE section payloads; no map conversion or semantics.

The altered Python DCL decoder is derived from Mark Adler's blast 1.3 in zlib
v1.3.1, commit 51b7f2abdade71cd9bb0e7a373ef2610ec6f9daf (contrib/blast).
Its original notice is preserved below. This is not the original C source.
Compressed sections require exact output length, DCL termination, no whole-byte
trailer, and the header's standard CRC-32 of uncompressed bytes. Unused bits in
its final byte are permitted, as in blast. Raw sections have size validation
only. No section ID is assigned a terrain/object/event meaning here.

SectionReader owns one validated file handle. Use its context manager, consume
one section at a time, and release each payload before reading the next. The
stream helper instead requires the caller's exclusive, stable, seekable stream.
"""
from __future__ import annotations

from dataclasses import dataclass
import binascii
import os
import stat
import struct

import sh1de_map_inventory as maps

BLAST_NOTICE = """/* blast.h -- interface for blast.c
  Copyright (C) 2003, 2012, 2013 Mark Adler
  version 1.3, 24 Aug 2013

  This software is provided 'as-is', without any express or implied
  warranty.  In no event will the author be held liable for any damages
  arising from the use of this software.

  Permission is granted to anyone to use this software for any purpose,
  including commercial applications, and to alter it and redistribute it
  freely, subject to the following restrictions:

  1. The origin of this software must not be misrepresented; you must not
     claim that you wrote the original software. If you use this software
     in a product, an acknowledgment in the product documentation would be
     appreciated but is not required.
  2. Altered source versions must be plainly marked as such, and must not be
     misrepresented as being the original software.
  3. This notice may not be removed or altered from any source distribution.

  Mark Adler    madler@alumni.caltech.edu
 */"""

DEFAULT_LIMIT = 16 * 1024 * 1024
MAX_SECTION_BYTES = 64 * 1024 * 1024
_LITERAL_RUNS = (
    11, 124, 8, 7, 28, 7, 188, 13, 76, 4, 10, 8, 12, 10, 12, 10, 8, 23, 8, 9, 7, 6, 7,
    8, 7, 6, 55, 8, 23, 24, 12, 11, 7, 9, 11, 12, 6, 7, 22, 5, 7, 24, 6, 11, 9, 6, 7,
    22, 7, 11, 38, 7, 9, 8, 25, 11, 8, 11, 9, 12, 8, 12, 5, 38, 5, 38, 5, 11, 7, 5, 6,
    21, 6, 10, 53, 8, 7, 24, 10, 27, 44, 253, 253, 253, 252, 252, 252, 13, 12, 45, 12,
    45, 12, 61, 12, 45, 44, 173
)
_LENGTH_RUNS = (2, 35, 36, 53, 38, 23)
_DISTANCE_RUNS = (2, 20, 53, 230, 247, 151, 248)
_LENGTH_BASE = (3, 2, 4, 5, 6, 7, 8, 9, 10, 12, 16, 24, 40, 72, 136, 264)
_LENGTH_EXTRA = (0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 3, 4, 5, 6, 7, 8)


class PayloadError(maps.PreflightError):
    """Refusal before a payload is returned; no partial decoded data is exposed."""


def _require(condition, reason, kind="invalid_payload"):
    if not condition:
        raise PayloadError(kind, reason)


def _limits(max_output_bytes, max_input_bytes):
    for limit in (max_output_bytes, max_input_bytes):
        _require(type(limit) is int and 0 < limit <= MAX_SECTION_BYTES,
                 "Section limit must be between 1 and 64 MiB.", "limit")


def _table(runs):
    lengths = [value & 15 for value in runs for _ in range((value >> 4) + 1)]
    counts = tuple(lengths.count(bits) for bits in range(14))
    left = 1
    for bits in range(1, 14):
        left = (left << 1) - counts[bits]
        if left < 0:
            raise RuntimeError("Invalid fixed DCL Huffman table")
    symbols = tuple(symbol for bits in range(1, 14) for symbol, length in enumerate(lengths) if length == bits)
    return counts, symbols


_LITERAL_TABLE, _LENGTH_TABLE, _DISTANCE_TABLE = (_table(runs) for runs in (_LITERAL_RUNS, _LENGTH_RUNS, _DISTANCE_RUNS))


class _Bits:
    def __init__(self, data):
        self.data, self.position, self.buffer, self.available = data, 0, 0, 0

    def take(self, count):
        while self.available < count:
            _require(self.position < len(self.data), "Truncated DCL bitstream.", "invalid_dcl")
            self.buffer |= self.data[self.position] << self.available
            self.position += 1
            self.available += 8
        value = self.buffer & ((1 << count) - 1)
        self.buffer >>= count
        self.available -= count
        return value

    def symbol(self, table):
        counts, symbols = table
        code = first = index = 0
        for length in range(1, 14):
            code |= self.take(1) ^ 1
            count = counts[length]
            if 0 <= code - first < count:
                return symbols[index + code - first]
            index += count
            first = (first + count) << 1
            code <<= 1
        raise PayloadError("invalid_dcl", "Invalid DCL Huffman code.")


def decode_dcl(data, expected_size, *, max_output_bytes=DEFAULT_LIMIT, max_input_bytes=DEFAULT_LIMIT):
    """Return owned immutable bytes, with explicit input/output ceilings.

    Input must be immutable bytes or a contiguous byte view backed by bytes;
    read-only views over mutable buffers are refused. Header/output/truncation,
    backward distance, end marker and trailing whole-byte checks precede return.
    At defaults the input plus growing output and returned copy is about 48 MiB
    worst case, excluding Python overhead. No file, callback or external backend.
    """
    _limits(max_output_bytes, max_input_bytes)
    _require(type(expected_size) is int and 0 <= expected_size <= max_output_bytes,
             "Declared output exceeds the section limit.", "limit")
    view = memoryview(data) if isinstance(data, bytes) else data
    _require(isinstance(view, memoryview) and isinstance(view.obj, bytes) and view.readonly
             and view.ndim == 1 and view.format == "B" and view.c_contiguous,
             "DCL input must be immutable contiguous bytes.")
    _require(len(view) <= max_input_bytes, "Compressed input exceeds the section limit.", "limit")
    bits = _Bits(view)
    literals, dictionary = bits.take(8), bits.take(8)
    _require(literals in (0, 1), "DCL literal mode must be 0 or 1.", "invalid_dcl")
    _require(dictionary in (4, 5, 6), "DCL dictionary must be 4, 5 or 6.", "invalid_dcl")
    output = bytearray()
    while True:
        if bits.take(1):
            symbol = bits.symbol(_LENGTH_TABLE)
            length = _LENGTH_BASE[symbol] + bits.take(_LENGTH_EXTRA[symbol])
            if length == 519:
                break
            extra = 2 if length == 2 else dictionary
            distance = (bits.symbol(_DISTANCE_TABLE) << extra) + bits.take(extra) + 1
            _require(distance <= len(output), "DCL distance precedes the output.", "invalid_dcl")
            _require(length <= expected_size - len(output), "DCL output exceeds the declared size.", "invalid_dcl")
            # Repetition preserves overlapping LZ copies without a Python loop
            # per output byte; the fixed DCL match length never exceeds 518.
            output.extend((output[-distance:] * ((length + distance - 1) // distance))[:length])
        else:
            value = bits.symbol(_LITERAL_TABLE) if literals else bits.take(8)
            _require(len(output) < expected_size, "DCL output exceeds the declared size.", "invalid_dcl")
            output.append(value)
    _require(len(output) == expected_size, "DCL output length differs from its header.", "invalid_dcl")
    _require(bits.position == len(view), "Trailing whole bytes after the DCL end marker.", "invalid_dcl")
    return bytes(output)


def encode_dcl_literals(data, *, dictionary=6, max_input_bytes=DEFAULT_LIMIT, max_output_bytes=DEFAULT_LIMIT):
    """Encode immutable bytes as a deterministic bounded DCL stream.

    This deliberately uses mode 0 literal-value tokens, not LZ optimization.
    ``dictionary`` is the standard header value 4, 5 or 6; no backward copies
    are emitted. The caller owns section framing and CRC. Exact input/output
    limits are checked before allocating the encoded buffer. Memory is bounded
    by the input, one exact encoded bytearray and its returned immutable copy.
    """
    _limits(max_output_bytes, max_input_bytes)
    _require(type(dictionary) is int and dictionary in (4, 5, 6), "DCL dictionary must be 4, 5 or 6.")
    view = memoryview(data) if isinstance(data, bytes) else data
    _require(isinstance(view, memoryview) and isinstance(view.obj, bytes) and view.readonly
             and view.ndim == 1 and view.format == "B" and view.c_contiguous,
             "DCL input must be immutable contiguous bytes.")
    _require(len(view) <= max_input_bytes, "Uncompressed input exceeds the encoder limit.", "limit")
    encoded_size = 2 + (9 * len(view) + 16 + 7) // 8
    _require(encoded_size <= max_output_bytes, "Encoded output exceeds the encoder limit.", "limit")
    output = bytearray(encoded_size)
    output[1] = dictionary  # Mode 0 is already the first zero-initialized byte.
    buffer = available = 0
    position = 2
    for value in view:
        buffer |= value << (available + 1)  # zero literal tag, then its eight bits
        available += 9
        while available >= 8:
            output[position] = buffer & 255
            position += 1
            buffer >>= 8
            available -= 8
    # Tag 1, seven zero wire bits for length symbol 15, eight one extra bits:
    # length 264 + 255 = 519 is the DCL end marker (not a distance/copy token).
    buffer |= 0xFF01 << available
    available += 16
    while available >= 8:
        output[position] = buffer & 255
        position += 1
        buffer >>= 8
        available -= 8
    if available:
        output[position] = buffer & 255  # higher padding bits remain zero
        position += 1
    if position != encoded_size:
        raise RuntimeError("DCL encoder size accounting failed")
    return bytes(output)


def _wire_codes(table):
    """Fixed canonical Huffman codes in DCL's inverted, LSB-first wire order."""
    counts, symbols = table
    result = [None] * len(symbols)
    code = index = 0
    for width in range(1, 14):
        for _ in range(counts[width]):
            wire = sum((((code >> bit) & 1) ^ 1) << (width - 1 - bit) for bit in range(width))
            result[symbols[index]] = wire, width
            index += 1
            code += 1
        code <<= 1
    return tuple(result)


_LENGTH_WIRE_CODES = _wire_codes(_LENGTH_TABLE)
_DISTANCE_ONE_CODE = _wire_codes(_DISTANCE_TABLE)[0]


def _equal_run_tokens(view):
    """Yield (literal, 0) or (0, match_length), with no retained token list."""
    start = 0
    while start < len(view):
        end = start + 1
        value = view[start]
        while end < len(view) and view[end] == value:
            end += 1
        yield value, 0  # Seed the run: distance one must refer to real output.
        remaining = end - start - 1
        while remaining >= 3:
            length = min(518, remaining)
            yield 0, length
            remaining -= length
        for _ in range(remaining):
            yield value, 0
        start = end


def _run_match_code(length, dictionary):
    symbol = next(index for index, (base, extra) in enumerate(zip(_LENGTH_BASE, _LENGTH_EXTRA))
                  if base <= length < base + (1 << extra))
    wire, width = _LENGTH_WIRE_CODES[symbol]
    bits = 1 | (wire << 1) | ((length - _LENGTH_BASE[symbol]) << (width + 1))
    size = 1 + width + _LENGTH_EXTRA[symbol]
    distance, distance_width = _DISTANCE_ONE_CODE
    return bits | (distance << size), size + distance_width + dictionary


def encode_dcl_runs(data, *, dictionary=6, max_input_bytes=DEFAULT_LIMIT, max_output_bytes=DEFAULT_LIMIT):
    """Encode equal-byte runs using only distance-one DCL matches.

    Every run starts with a literal, then uses longest 3..518-byte matches and
    literal tails. Other patterns stay literal; this is not general LZ search.
    Short/incompressible inputs can still grow. Callers requiring a compressed
    size below a native limit must pass that exact max_output_bytes and handle
    refusal. No map framing, CRC or native-size assumption is applied here.

    Two deterministic passes over immutable input compute the exact buffer size
    before allocation, without retaining a per-token list. Limits and ownership
    match encode_dcl_literals; that existing function is unchanged.
    """
    _limits(max_output_bytes, max_input_bytes)
    _require(type(dictionary) is int and dictionary in (4, 5, 6), "DCL dictionary must be 4, 5 or 6.")
    view = memoryview(data) if isinstance(data, bytes) else data
    _require(isinstance(view, memoryview) and isinstance(view.obj, bytes) and view.readonly
             and view.ndim == 1 and view.format == "B" and view.c_contiguous,
             "DCL input must be immutable contiguous bytes.")
    _require(len(view) <= max_input_bytes, "Uncompressed input exceeds the encoder limit.", "limit")
    total_bits = 16  # End marker; the two-byte DCL header is counted separately.
    for value, length in _equal_run_tokens(view):
        total_bits += _run_match_code(length, dictionary)[1] if length else 9
    encoded_size = 2 + (total_bits + 7) // 8
    _require(encoded_size <= max_output_bytes, "Encoded output exceeds the encoder limit.", "limit")
    output = bytearray(encoded_size)
    output[1] = dictionary
    buffer = available = 0
    position = 2
    for value, length in _equal_run_tokens(view):
        bits, width = _run_match_code(length, dictionary) if length else (value << 1, 9)
        buffer |= bits << available
        available += width
        while available >= 8:
            output[position] = buffer & 255
            position += 1
            buffer >>= 8
            available -= 8
    buffer |= 0xFF01 << available
    available += 16
    while available >= 8:
        output[position] = buffer & 255
        position += 1
        buffer >>= 8
        available -= 8
    if available:
        output[position] = buffer & 255
        position += 1
    if position != encoded_size:
        raise RuntimeError("DCL run encoder size accounting failed")
    return bytes(output)


@dataclass(frozen=True)
class SectionInfo:
    section_id: int
    compression_flag: int
    stored_bytes: int
    uncompressed_bytes: int
    absolute_offset: int
    declared_crc32: int | None


@dataclass(frozen=True)
class SectionPayload:
    data: bytes
    section_id: int
    compression_flag: int
    declared_crc32: int | None
    actual_crc32: int | None
    crc_verified: bool
    raw_size_validated: bool
    semantic_mapping: str = "unknown"


def _sections(structure):
    return tuple(SectionInfo(row["id"], row["compression_flag"], row["stored_bytes"], row["uncompressed_bytes"],
                             structure["payload_offset"] + row["relative_offset"], row["declared_crc32"])
                 for row in structure["sections"])


def _read(stream, info, max_output_bytes, max_input_bytes):
    _limits(max_output_bytes, max_input_bytes)
    _require(info.stored_bytes <= max_input_bytes and info.uncompressed_bytes <= max_output_bytes,
             "Selected section exceeds its input/output limit.", "limit")
    stream.seek(info.absolute_offset)
    stored = stream.read(info.stored_bytes)
    _require(isinstance(stored, bytes), "Binary stream must return immutable bytes.")
    _require(len(stored) == info.stored_bytes, "Source changed or ended during the payload read.", "source_changed")
    if not info.compression_flag:
        _require(len(stored) == info.uncompressed_bytes, "Raw section size changed.")
        return SectionPayload(stored, info.section_id, 0, None, None, False, True)
    declared, compressed_size, crc = struct.unpack("<III", stored[:12])
    _require((declared, compressed_size, crc) == (info.uncompressed_bytes, info.stored_bytes - 12, info.declared_crc32),
             "Compressed header changed after structural validation.", "source_changed")
    data = decode_dcl(memoryview(stored)[12:], declared, max_output_bytes=max_output_bytes, max_input_bytes=max_input_bytes)
    actual = binascii.crc32(data) & 0xFFFFFFFF
    _require(actual == crc, "Decoded section CRC-32 differs from its header.", "crc_mismatch")
    return SectionPayload(data, info.section_id, 1, crc, actual, True, False)


def read_section_stream(stream, length, section_id, *, max_output_bytes=DEFAULT_LIMIT, max_input_bytes=DEFAULT_LIMIT):
    """Read one section of a caller-owned, exclusive stable seekable stream.

    No mutation/concurrent reader may change the stream while this runs. Prefer
    SectionReader for actual files: it owns the handle and checks file identity.
    """
    _limits(max_output_bytes, max_input_bytes)
    structure = maps.inspect_stream(stream, length)
    info = next((row for row in _sections(structure) if row.section_id == section_id), None)
    _require(type(section_id) is int and info is not None, "Requested section ID is absent.", "missing_section")
    return _read(stream, info, max_output_bytes, max_input_bytes)


class SectionReader:
    """Own one structurally validated local map; read/release sections serially.

    Structural metadata and each returned payload apply to the same regular-file
    identity/size/mtime. Path replacement, links or changes during a read refuse
    without returning partial output. These metadata bookends are not a whole-file
    cryptographic provenance proof and do not prevent hostile same-metadata writes.
    """
    def __init__(self, path, *, max_output_bytes=DEFAULT_LIMIT, max_input_bytes=DEFAULT_LIMIT):
        _limits(max_output_bytes, max_input_bytes)
        self._path = maps.plain(path)
        before = self._path.lstat()
        _require(stat.S_ISREG(before.st_mode), "Source is not a regular file.", "unsafe_path")
        self._signature = maps.signature(before)
        self._stream = self._path.open("rb")
        self._closed = False
        self._output_limit, self._input_limit = max_output_bytes, max_input_bytes
        try:
            self._check()
            structure = maps.inspect_stream(self._stream, before.st_size)
            self._sections = _sections(structure)
            self._index = {info.section_id: info for info in self._sections}
            self.directory_version = structure["directory_version"]
            self.header_sha256 = structure["inspected_span_sha256"]
            self.file_bytes = before.st_size
            self.opaque_tail_bytes = structure["opaque_tail_bytes"]
            self._check()
        except BaseException:
            self.close()
            raise

    @property
    def sections(self):
        return self._sections

    def _check(self):
        _require(not self._closed, "Section reader is closed.")
        path = maps.plain(self._path)
        _require(maps.signature(path.lstat()) == self._signature and
                 maps.signature(os.fstat(self._stream.fileno())) == self._signature,
                 "Source identity, size or modification time changed.", "source_changed")

    def read(self, section_id):
        self._check()
        _require(type(section_id) is int and section_id in self._index, "Requested section ID is absent.", "missing_section")
        result = _read(self._stream, self._index[section_id], self._output_limit, self._input_limit)
        self._check()
        return result

    def close(self):
        if not self._closed:
            self._closed = True
            self._stream.close()

    def __enter__(self):
        self._check()
        return self

    def __exit__(self, kind, value, traceback):
        try:
            if kind is None:
                self._check()
        finally:
            self.close()


def read_section_file(path, section_id, *, max_output_bytes=DEFAULT_LIMIT, max_input_bytes=DEFAULT_LIMIT):
    """Return one owned payload after file/CRC/length bookends, closing the file."""
    with SectionReader(path, max_output_bytes=max_output_bytes, max_input_bytes=max_input_bytes) as reader:
        return reader.read(section_id)
