"""Export locally imported Vorbis banks through a separately supplied decoder."""

from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import zipfile

import sh1de_inventory as inventory
from sh1de_output_paths import checked_output, protected_roots


installer = inventory.installer
bridge = installer.bridge
DECODER_VERSION = "r2168"
DECODER_ARCHIVE_BYTES = 4_574_355
DECODER_ARCHIVE_SHA256 = "692d45070852a35c1fa42726aa3c9de528e44eec925d37d99b1074256b99a229"
DECODER_EXE = "vgmstream-cli.exe"
LINUX_DECODER_ARCHIVE_BYTES = 3_545_186
LINUX_DECODER_ARCHIVE_SHA256 = "2dfdfddda68e0e36e62f20dc050a4e45f4bc3318c7efeadf8a063df646d57c84"
LINUX_DECODER_EXE = "vgmstream-cli"
LINUX_DECODER_EXE_BYTES = 7_780_232
LINUX_DECODER_EXE_SHA256 = "e736da315053bf91796d01eca18b54cbcc2d5b328eecdaf15786e7838251f581"
MAX_DECODER_FILES_BYTES = 16 * 1024 * 1024
MAX_BANK_BYTES = 32 * 1024 * 1024
MAX_PCM_BYTES = 32 * 1024 * 1024
MAX_RECEIPT_BYTES = 64 * 1024
DECODE_TIMEOUT_SECONDS = 30


def _bounded_bytes(path, limit, label):
    bridge.require(path.is_file(), f"Missing {label}: {path}")
    with path.open("rb") as stream:
        status = os.fstat(stream.fileno())
        bridge.require(stat.S_ISREG(status.st_mode) and 0 < status.st_size <= limit,
                       f"Invalid {label} size: {path}")
        payload = stream.read(status.st_size + 1)
    bridge.require(len(payload) == status.st_size, f"{label} changed while reading")
    return payload


def _source_pack(selection):
    bridge.require("source_pack" in selection.metadata, "Selected revision has no imported source media")
    return selection.source_pack()


def _bank_id_hash(asset_id):
    return hashlib.sha256(bridge.checked_id(asset_id).encode("utf-8")).hexdigest()


def _bank(root, row):
    asset_id = row.get("id")
    bridge.require(row.get("source_type") == "AudioClip" and row.get("format") == "fmod-bank",
                   f"Selected asset is not an imported FMOD audio bank: {asset_id}")
    filename = "objects/" + _bank_id_hash(asset_id) + ".fsb"
    bridge.require(row.get("path") == filename, f"Unexpected source bank path: {asset_id}")
    payload = _bounded_bytes(installer.plain_child(root, filename), MAX_BANK_BYTES, "source bank")
    bridge.require(hashlib.sha256(payload).hexdigest() == row.get("sha256"),
                   f"Source bank differs from recorded SHA-256: {asset_id}")
    return payload


def _bank_shape(payload, row):
    # FSB5's first sample header stores decoded frame count in its upper 30 bits.
    # Decode and codec metadata parsing are delegated to vgmstream.
    bridge.require(len(payload) >= 68 and payload[:4] == b"FSB5", "Only FSB5 banks are supported")
    version, streams, sample_headers, names, sample_data, codec = struct.unpack_from("<6I", payload, 4)
    bridge.require(version in (0, 1) and streams == 1 and codec == 15,
                   "Only single-stream FSB5 Vorbis banks are supported")
    base_header = 60 if version == 1 else 64
    bridge.require(sample_headers >= 8 and sample_data > 0
                   and base_header + sample_headers + names + sample_data == len(payload),
                   "Invalid FSB5 section sizes")
    frames = struct.unpack_from("<Q", payload, base_header)[0] >> 34
    channels, rate = row.get("channels"), row.get("frequency")
    bridge.require(type(channels) is int and channels in (1, 2)
                   and type(rate) is int and 4_000 <= rate <= 192_000,
                   "Only mono or stereo audio with a recorded source sample rate is supported")
    bridge.require(0 < frames * channels * 2 <= MAX_PCM_BYTES, "Decoded PCM would exceed the single-bank export size limit")
    return channels, rate, frames


@dataclass(frozen=True)
class _DecoderDescriptor:
    platform: str
    label: str
    archive_bytes: int
    archive_sha256: str
    executable: str


def _decoder_platform():
    if sys.platform == "win32":
        return "win-x64"
    if sys.platform == "linux" and platform.machine().lower() in ("x86_64", "amd64"):
        return "linux-x64"
    raise ValueError("Audio export supports Windows or native Linux x64 with the matching vgmstream archive")


def _decoder_descriptor():
    if _decoder_platform() == "win-x64":
        return _DecoderDescriptor("win-x64", "Windows x64", DECODER_ARCHIVE_BYTES,
                                  DECODER_ARCHIVE_SHA256, DECODER_EXE)
    # Official r2168 Linux ZIP: one static ELF64 x86-64 executable, no shared libraries.
    # Pins are independently checked against the upstream release asset and ZIP contents.
    return _DecoderDescriptor("linux-x64", "Linux x64", LINUX_DECODER_ARCHIVE_BYTES,
                              LINUX_DECODER_ARCHIVE_SHA256, LINUX_DECODER_EXE)


def _decoder(archive, destination, descriptor=None):
    descriptor = descriptor or _decoder_descriptor()
    payload = _bounded_bytes(archive, descriptor.archive_bytes, "vgmstream archive")
    bridge.require(len(payload) == descriptor.archive_bytes
                   and hashlib.sha256(payload).hexdigest() == descriptor.archive_sha256,
                   f"Use the official vgmstream {DECODER_VERSION} {descriptor.label} ZIP with the published SHA-256")
    with zipfile.ZipFile(io.BytesIO(payload)) as package:
        if descriptor.platform == "linux-x64":
            files = package.infolist()
            bridge.require(len(files) == 1 and files[0].filename == descriptor.executable
                           and files[0].file_size == LINUX_DECODER_EXE_BYTES
                           and files[0].external_attr >> 16 == stat.S_IFREG | 0o755,
                           "Invalid vgmstream Linux decoder package contents")
        else:
            files = [entry for entry in package.infolist()
                     if entry.filename == descriptor.executable or entry.filename.lower().endswith(".dll")]
        names = [entry.filename for entry in files]
        bridge.require(descriptor.executable in names and len(set(name.lower() for name in names)) == len(names)
                       and sum(entry.file_size for entry in files) <= MAX_DECODER_FILES_BYTES,
                       "Invalid vgmstream decoder package contents")
        for entry in files:
            name = bridge.relative_path(entry.filename)
            bridge.require(len(name.parts) == 1 and not entry.is_dir()
                           and stat.S_IFMT(entry.external_attr >> 16) in (0, stat.S_IFREG),
                           "Unexpected vgmstream archive member path or type")
            target_path = destination / name.name
            with package.open(entry) as source, target_path.open("xb") as target:
                shutil.copyfileobj(source, target, length=64 * 1024)
    executable = destination / descriptor.executable
    if descriptor.platform == "linux-x64":
        bridge.require(bridge.sha_file(executable) == LINUX_DECODER_EXE_SHA256,
                       "vgmstream Linux executable differs from the pinned SHA-256")
        # Set only the owned temporary executable's permissions; never trust ZIP extraction modes.
        executable.chmod(0o700)
    return executable


@contextmanager
def _external_dll_search():
    bundled_directory = getattr(sys, "_MEIPASS", None)
    if os.name != "nt" or bundled_directory is None:
        yield
        return

    # PyInstaller's Windows DLL search path is inherited by external processes.
    # Restore it after the child exits in this synchronous headless action.
    import ctypes
    set_directory = ctypes.WinDLL("kernel32", use_last_error=True).SetDllDirectoryW
    set_directory.argtypes = (ctypes.c_wchar_p,)
    set_directory.restype = ctypes.c_int
    if not set_directory(None):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        yield
    finally:
        if not set_directory(bundled_directory):
            raise ctypes.WinError(ctypes.get_last_error())


def _decode(decoder, staging):
    # The child receives fixed filenames/options and a minimal environment. In particular,
    # frozen POSIX applications must not pass their bundled LD_LIBRARY_PATH/LD_PRELOAD
    # (or user decoder overrides) to this separately acquired static executable.
    descriptor = _decoder_descriptor()
    if descriptor.platform == "win-x64":
        windows = os.environ.get("SystemRoot", r"C:\Windows")
        environment = {"SystemRoot": windows, "PATH": str(Path(windows) / "System32"),
                       "TEMP": str(staging), "TMP": str(staging)}
        search = _external_dll_search()
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        environment = {"PATH": "/usr/bin:/bin", "LANG": "C", "TMPDIR": str(staging),
                       "TEMP": str(staging), "TMP": str(staging)}
        search = nullcontext()
        creationflags = 0
    try:
        with search:
            subprocess.run([str(decoder), "-i", "-s", "1", "-o", "decoded.wav", "source.fsb"],
                           cwd=staging, env=environment, timeout=DECODE_TIMEOUT_SECONDS, check=True,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=creationflags)
    except subprocess.TimeoutExpired as error:
        raise ValueError(f"vgmstream exceeded the {DECODE_TIMEOUT_SECONDS}-second decode limit") from error
    except subprocess.CalledProcessError as error:
        raise ValueError(f"vgmstream could not decode the selected bank (exit {error.returncode})") from error


def _wav(path, shape):
    channels, rate, frames = shape
    frame_bytes = channels * 2
    sample_bytes = frames * frame_bytes
    # The pinned CLI emits standard RIFF PCM with a 44-byte header when loops
    # are ignored. Check its exact lengths and audio parameters before hashing.
    header = struct.pack("<4sI8sIHHIIHH4sI", b"RIFF", 36 + sample_bytes, b"WAVEfmt ", 16,
                         1, channels, rate, rate * frame_bytes, frame_bytes, 16, b"data", sample_bytes)
    bridge.require(path.is_file(), "vgmstream did not produce a WAV")
    with path.open("rb") as stream:
        bridge.require(os.fstat(stream.fileno()).st_size == len(header) + sample_bytes,
                       "Decoded WAV size does not match the source frame count")
        bridge.require(stream.read(len(header)) == header, "Decoded WAV did not match source frames, channels or sample rate")
        stream.seek(0)
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _prepare_decoder(archive, staging):
    descriptor = _decoder_descriptor()
    decoder = _decoder(inventory.content.plain(Path(archive).absolute()), staging, descriptor)
    return decoder, {"name": "vgmstream", "version": DECODER_VERSION, "archive_sha256": descriptor.archive_sha256,
                     "executable_sha256": bridge.sha_file(decoder)}


def _decode_bank(bank, shape, decoder, staging):
    (staging / "source.fsb").write_bytes(bank)
    _decode(decoder, staging)
    wav = staging / "decoded.wav"
    return wav, _wav(wav, shape)


def _receipt(selection, row, decoder_info, output, shape, wav_hash):
    channels, rate, frames = shape
    return {"exported": True, "library": str(selection.root), "library_manifest_sha256": selection.digest,
            "library_manifest_pinned": selection.pinned, "source": {key: row.get(key) for key in
                ("id", "path", "sha256", "source_key", "source_name")},
            "decoder": decoder_info,
            "wav": {"path": str(output), "sha256": wav_hash, "channels": channels,
                    "sample_rate": rate, "frames": frames, "sample_bits": 16},
            "se_wav_format_compatible": rate == 44_100, "runtime_readiness_checked": False}


def export_audio(*, asset_id, archive, out, shc_root=None, store=None, library=None, selection=None):
    """Copy, decode, verify and publish one bank without changing its library."""
    if selection is None:
        selection = inventory.select_library(shc_root=shc_root, store=store, library=library)
    output = checked_output(out, protected_roots(shc_root=shc_root, selection=selection))
    bridge.require(output.suffix.lower() == ".wav" and output.parent.is_dir(),
                   "Choose a .wav output in an existing export directory")
    bridge.require(not output.exists(), f"WAV already exists: {output}")
    bridge.checked_id(asset_id)
    root, rows = _source_pack(selection)
    matches = [row for row in rows if isinstance(row, dict) and row.get("id") == asset_id]
    bridge.require(len(matches) == 1, f"Expected one source asset for {asset_id}, found {len(matches)}")
    row = matches[0]
    bank = _bank(root, row)
    shape = _bank_shape(bank, row)
    with tempfile.TemporaryDirectory(prefix=".lf-audio-", dir=output.parent) as temporary:
        staging = Path(temporary)
        decoder, decoder_info = _prepare_decoder(archive, staging)
        wav_path, wav_hash = _decode_bank(bank, shape, decoder, staging)
        # Same-volume atomic publication must fail when a concurrent export won.
        if os.name == "nt":
            wav_path.rename(output)
        else:
            os.link(wav_path, output)

    return _receipt(selection, row, decoder_info, output, shape, wav_hash)


def _export_entry(selection, root, row, output, working, decoder, decoder_info):
    entry = installer.plain_child(output, _bank_id_hash(row["id"]))
    bank = _bank(root, row)
    shape = _bank_shape(bank, row)
    if entry.exists():
        receipt_path = installer.plain_child(entry, "receipt.json")
        wav_path = installer.plain_child(entry, "audio.wav")
        previous = json.loads(_bounded_bytes(receipt_path, MAX_RECEIPT_BYTES, "batch receipt"))
        expected = _receipt(selection, row, decoder_info, "audio.wav", shape, _wav(wav_path, shape))
        bridge.require(previous == expected, f"Existing batch entry differs from source or receipt: {entry}")
        return False

    with tempfile.TemporaryDirectory(prefix="bank-", dir=working) as temporary:
        staging = Path(temporary)
        wav, wav_hash = _decode_bank(bank, shape, decoder, staging)
        complete = staging / "entry"
        complete.mkdir()
        wav.rename(complete / "audio.wav")
        bridge.write_json(complete / "receipt.json", _receipt(selection, row, decoder_info, "audio.wav", shape, wav_hash))
        # Move both files into view at once. The result of a concurrent successful
        # publisher is always a nonempty directory and cannot be replaced.
        bridge.require(not entry.exists(), f"Batch entry already exists: {entry}")
        complete.rename(entry)
    return True


def export_all_banks(*, archive, out_dir, shc_root=None, store=None, library=None, selection=None):
    """Resume a sequential local export, preserving every validated entry."""
    if selection is None:
        selection = inventory.select_library(shc_root=shc_root, store=store, library=library)
    output = checked_output(out_dir, protected_roots(shc_root=shc_root, selection=selection))
    bridge.require(output.is_dir(), "Choose an existing directory for batch WAV exports")
    root, rows = _source_pack(selection)
    banks = {}
    for row in rows:
        bridge.require(isinstance(row, dict), "Invalid source asset metadata")
        asset_id = bridge.checked_id(row.get("id"))
        if row.get("format") == "fmod-bank":
            bridge.require(asset_id not in banks, f"Duplicate source bank ID: {asset_id}")
            banks[asset_id] = row
    bridge.require(banks, "Selected revision has no imported FMOD audio banks")

    exported = reused = 0
    failures = []
    with tempfile.TemporaryDirectory(prefix=".lf-audio-", dir=output) as temporary:
        working = Path(temporary)
        decoder, decoder_info = _prepare_decoder(archive, working)
        for asset_id in sorted(banks):
            try:
                if _export_entry(selection, root, banks[asset_id], output, working, decoder, decoder_info):
                    exported += 1
                else:
                    reused += 1
            except (OSError, ValueError) as error:
                failures.append({"id": asset_id, "error": str(error)})

    return {"ready": not failures, "output_directory": str(output), "library": str(selection.root),
            "library_manifest_sha256": selection.digest, "total_banks": len(banks),
            "exported": exported, "reused": reused, "failures": failures, "runtime_readiness_checked": False}
