"""Verify single-bank export with original synthetic bytes and a mocked decoder."""

import hashlib
import json
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import wave
import zipfile

from test_local_installer import installer, library, write

import landscape_installer as entry
import sh1de_audio_export as audio


class AudioExportTests(unittest.TestCase):
    frames = 29
    asset_id = "sh1de:resource-v1/audioclip/synthetic-sound-4f970021bc14255a842a"

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.sh1 = self.root / "source game"
        self.shc = self.root / "target game"
        self.shc.mkdir()
        self.store = self.root / "content store"
        self.library = library(self.store / "revisions/fixture", self.sh1)
        self.manifest = self.library / "library.json"
        self.source_manifest = self.library / "sources/pack.json"
        name = "objects/" + hashlib.sha256(self.asset_id.encode()).hexdigest() + ".fsb"
        self.bank = self.source_manifest.parent / name
        self.bank.parent.mkdir(parents=True)
        self.row = {"id": self.asset_id, "path": name, "source_type": "AudioClip", "source_name": "Synthetic Sound",
                    "source_key": "synthetic-source-key", "format": "fmod-bank", "category": "audio",
                    "requires_conversion": True, "channels": 1, "frequency": 44_100}
        self.archive = self.root / "separately acquired decoder.zip"
        with zipfile.ZipFile(self.archive, "w") as package:
            package.writestr(audio.DECODER_EXE, "synthetic executable marker, never executed")
            package.writestr("libvorbis.dll", "synthetic side-by-side dependency marker")
            package.writestr("README.md", "synthetic archive documentation")
        self.archive_hash = installer.bridge.sha_file(self.archive)
        self.out = self.root / "exported sound.wav"
        self.result_path = self.root / "command result.json"
        self.log_path = self.root / "command output.log"
        self.set_bank()

    def set_bank(self, *, channels=1, rate=44_100, codec=15, streams=1, frames=None):
        marker = b"synthetic data marker"
        frames = self.frames if frames is None else frames
        self.bank.write_bytes(b"FSB5" + struct.pack("<6I", 1, streams, 8, 0, len(marker), codec)
                              + b"\x00" * 32 + struct.pack("<Q", frames << 34) + marker)
        self.row.update(sha256=installer.bridge.sha_file(self.bank), channels=channels, frequency=rate)
        self.pin([self.row])

    def pin(self, rows):
        write(self.source_manifest, {"schema": 1, "source_game": "sh1de", "source_fingerprint": "fixture",
                                     "pack_id": "sh1de:sources-v1", "assets": rows})
        metadata = installer.bridge.read_json(self.manifest)
        metadata.update(source_pack="sources", source_pack_manifest_sha256=installer.bridge.sha_file(self.source_manifest))
        metadata["installations"]["shcde"] = {"root": str(self.shc)}
        write(self.manifest, metadata)
        installer.select_revision(self.store, self.library)
        write(self.shc / audio.inventory.CONTENT_POINTER,
              {"schema": 1, "library_store": str(self.store), "selection": "current.json"})

    def invoke(self, *args):
        code = entry.main(["--headless", "export-audio", *args, "--asset-id", self.asset_id,
                           "--vgmstream-archive", str(self.archive), "--out", str(self.out),
                           "--log-file", str(self.log_path), "--result-file", str(self.result_path)])
        return code, json.loads(self.result_path.read_text(encoding="utf-8"))

    def write_pcm(self, command, *, cwd, **options):
        self.assertTrue(Path(command[0]).is_absolute())
        self.assertEqual(command[1:], ["-i", "-s", "1", "-o", "decoded.wav", "source.fsb"])
        self.assertEqual((cwd / "source.fsb").read_bytes(), self.bank.read_bytes())
        binary_directory = Path(command[0]).parent
        self.assertTrue((binary_directory / "libvorbis.dll").is_file())
        self.assertFalse((binary_directory / "README.md").exists())
        self.assertEqual(options["timeout"], audio.DECODE_TIMEOUT_SECONDS)
        self.assertTrue(options["check"])
        with wave.open(str(cwd / "decoded.wav"), "wb") as writer:
            writer.setparams((self.row["channels"], 2, self.row["frequency"], self.frames, "NONE", "raw"))
            writer.writeframes(struct.pack("<h", -17) * self.frames * self.row["channels"])

    def mock_decoder(self, process):
        constants = patch.multiple(audio, DECODER_ARCHIVE_BYTES=self.archive.stat().st_size,
                                   DECODER_ARCHIVE_SHA256=self.archive_hash)
        worker = patch.object(audio.subprocess, "run", side_effect=process)
        self.addCleanup(constants.stop)
        self.addCleanup(worker.stop)
        constants.start()
        return worker.start()

    def test_success_receipt_preserves_sources_and_distinguishes_se_format(self):
        process = self.mock_decoder(self.write_pcm)
        with patch.object(installer, "game_running", side_effect=AssertionError("Export must not touch the game")):
            for kind, location, rate, channels, pinned in (
                ("--store", self.store, 44_100, 1, True),
                ("--shc-root", self.shc, 22_050, 2, True),
                ("--library", self.library, 44_100, 2, False),
            ):
                with self.subTest(selector=kind):
                    self.set_bank(channels=channels, rate=rate)
                    before = {path: path.read_bytes() for path in (self.bank, self.manifest, self.source_manifest, self.store / "current.json")}
                    code, report = self.invoke(kind, str(location))
                    self.assertEqual(code, 0, report)
                    result = report["result"]
                    self.assertEqual(result["source"], {key: self.row[key] for key in ("id", "path", "sha256", "source_key", "source_name")})
                    self.assertEqual(result["wav"], {"path": str(self.out), "sha256": installer.bridge.sha_file(self.out),
                                                     "channels": channels, "sample_rate": rate, "frames": self.frames, "sample_bits": 16})
                    self.assertEqual(result["se_wav_format_compatible"], rate == 44_100)
                    self.assertFalse(result["runtime_readiness_checked"])
                    self.assertFalse(report["game_launched"])
                    self.assertEqual(result["library_manifest_pinned"], pinned)
                    self.assertEqual(result["decoder"]["archive_sha256"], self.archive_hash)
                    self.assertEqual(before, {path: path.read_bytes() for path in before})
                    self.assertFalse(list(self.root.glob(".lf-audio-*")))
                    self.out.unlink()
        self.assertEqual(process.call_count, 3)

    def test_unpinned_tool_at_expected_size_never_runs(self):
        with (patch.object(audio, "DECODER_ARCHIVE_BYTES", self.archive.stat().st_size),
              patch.object(audio.subprocess, "run") as process):
            code, result = self.invoke("--store", str(self.store))
        self.assertEqual(code, 1, result)
        self.assertIn("published SHA-256", result["error"])
        process.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_manifest_and_source_tampering_and_duplicate_id_never_run(self):
        process = self.mock_decoder(self.write_pcm)
        self.source_manifest.write_bytes(self.source_manifest.read_bytes() + b"\n")
        code, result = self.invoke("--store", str(self.store))
        self.assertEqual(code, 1, result)
        self.assertIn("Source media manifest changed", result["error"])

        self.set_bank()
        self.bank.write_bytes(self.bank.read_bytes() + b"!")
        code, result = self.invoke("--store", str(self.store))
        self.assertEqual(code, 1, result)
        self.assertIn("recorded SHA-256", result["error"])

        self.set_bank()
        self.pin([self.row, self.row])
        code, result = self.invoke("--store", str(self.store))
        self.assertEqual(code, 1, result)
        self.assertIn("found 2", result["error"])
        process.assert_not_called()

    def test_wrong_codec_multiple_streams_and_unbounded_pcm_never_run(self):
        process = self.mock_decoder(self.write_pcm)
        for settings in ({"codec": 7}, {"streams": 2}, {"frames": 100_000_000}):
            with self.subTest(settings=settings):
                self.set_bank(**settings)
                code, result = self.invoke("--store", str(self.store))
                self.assertEqual(code, 1, result)
                self.assertFalse(self.out.exists())
        process.assert_not_called()

    def test_failed_decode_or_truncated_output_is_discarded(self):
        def partial_decode(command, *, cwd, **options):
            self.write_pcm(command, cwd=cwd, **options)
            target = cwd / "decoded.wav"
            data = bytearray(target.read_bytes()[:-2])
            struct.pack_into("<I", data, 4, len(data) - 8)
            target.write_bytes(data)

        process = self.mock_decoder(partial_decode)
        code, result = self.invoke("--store", str(self.store))
        self.assertEqual(code, 1, result)
        self.assertIn("does not match the source frame count", result["error"])
        self.assertFalse(self.out.exists())

        process.side_effect = subprocess.TimeoutExpired("synthetic decoder", 30)
        code, result = self.invoke("--store", str(self.store))
        self.assertEqual(code, 1, result)
        self.assertIn("30-second decode limit", result["error"])
        self.assertFalse(self.out.exists())
        self.assertFalse(list(self.root.glob(".lf-audio-*")))

    def test_never_writes_in_protected_roots_or_overwrites_output(self):
        process = self.mock_decoder(self.write_pcm)
        previous_output = self.out
        for protected in (self.shc, self.store):
            with self.subTest(protected=protected):
                self.out = protected / "protected.wav"
                code, result = self.invoke("--library", str(self.library))
                self.assertEqual(code, 1, result)
                self.assertIn("outside the games and the content library", result["error"])
                self.assertFalse(self.out.exists())
        self.out = previous_output
        self.out.write_text("Existing user output")
        code, result = self.invoke("--store", str(self.store))
        self.assertEqual(code, 1, result)
        self.assertIn("WAV already exists", result["error"])
        self.assertEqual(self.out.read_text(), "Existing user output")
        process.assert_not_called()

    def test_concurrent_output_wins_without_overwrite(self):
        def racing_decode(command, *, cwd, **options):
            self.write_pcm(command, cwd=cwd, **options)
            self.out.write_text("Concurrent user output")

        process = self.mock_decoder(racing_decode)
        code, result = self.invoke("--store", str(self.store))
        self.assertEqual(code, 1, result)
        self.assertEqual(self.out.read_text(), "Concurrent user output")
        process.assert_called_once()

    def test_batch_retains_independent_successes_and_resumes_verified_entries(self):
        rows = []
        for identity in ("sh1de:resource-v1/audioclip/first", "sh1de:resource-v1/audioclip/middle", self.asset_id):
            digest = hashlib.sha256(identity.encode()).hexdigest()
            row = dict(self.row, id=identity, path=f"objects/{digest}.fsb")
            (self.source_manifest.parent / row["path"]).write_bytes(self.bank.read_bytes())
            rows.append(row)
        self.pin(rows)
        out_dir = self.root / "batch wav"
        out_dir.mkdir()
        entries = [out_dir / hashlib.sha256(row["id"].encode()).hexdigest() for row in rows]
        failed = subprocess.CalledProcessError(17, "synthetic decoder")
        process = self.mock_decoder(self.write_pcm)

        def run_batch(*arguments):
            return entry.main(["--headless", "export-audio", "--all-banks", "--out-dir", str(out_dir),
                               "--store", str(self.store), "--vgmstream-archive", str(self.archive),
                               "--log-file", str(self.log_path), *arguments])

        def stop_middle(*args, **kwargs):
            if process.call_count == 2:
                raise failed
            self.write_pcm(*args, **kwargs)

        process.side_effect = stop_middle
        with (patch.object(audio, "_prepare_decoder", wraps=audio._prepare_decoder) as decoder,
              patch.object(audio, "_source_pack", wraps=audio._source_pack) as manifest):
            self.assertEqual(run_batch("--result-file", str(self.result_path)), 1)
            decoder.assert_called_once()
            manifest.assert_called_once()
        self.assertEqual(process.call_count, 3)
        report = json.loads(self.result_path.read_text(encoding="utf-8"))["result"]
        self.assertEqual((report["total_banks"], report["exported"], report["reused"]), (3, 2, 0))
        self.assertEqual([failure["id"] for failure in report["failures"]], [rows[1]["id"]])
        self.assertTrue(entries[0].is_dir())
        self.assertFalse(entries[1].exists())
        self.assertTrue(entries[2].is_dir())
        self.assertFalse(list(out_dir.glob(".lf-audio-*")))

        process.side_effect = self.write_pcm
        process.reset_mock()
        self.assertEqual(run_batch("--result-file", str(self.result_path)), 0)
        process.assert_called_once()
        report = json.loads(self.result_path.read_text(encoding="utf-8"))["result"]
        self.assertTrue(report["ready"])
        self.assertEqual((report["exported"], report["reused"], report["failures"]), (1, 2, []))
        for row, item in zip(rows, entries):
            receipt = json.loads((item / "receipt.json").read_text(encoding="utf-8"))
            self.assertEqual(receipt["source"]["id"], row["id"])
            self.assertEqual(receipt["wav"]["path"], "audio.wav")
            self.assertEqual(receipt["wav"]["sha256"], installer.bridge.sha_file(item / "audio.wav"))

        tampered = entries[0] / "audio.wav"
        altered = tampered.read_bytes()[:-1] + b"!"
        tampered.write_bytes(altered)
        process.reset_mock()
        self.assertEqual(run_batch("--result-file", str(self.result_path)), 1)
        process.assert_not_called()
        report = json.loads(self.result_path.read_text(encoding="utf-8"))["result"]
        self.assertEqual((report["exported"], report["reused"]), (0, 2))
        self.assertEqual(tampered.read_bytes(), altered)
        self.assertEqual([failure["id"] for failure in report["failures"]], [rows[0]["id"]])
        receipt_path = entries[0] / "receipt.json"
        unchanged = receipt_path.read_bytes()
        self.assertEqual(run_batch("--result-file", str(receipt_path)), 2)
        self.assertEqual(receipt_path.read_bytes(), unchanged)
