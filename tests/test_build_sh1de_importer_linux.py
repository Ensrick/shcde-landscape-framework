"""Exercise Linux packaging with synthetic fixture bytes and no PyInstaller build."""
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import build_sh1de_importer_linux as packaging


def elf_header(machine=62):
    header = bytearray(64)
    header[:7] = b"\x7fELF\x02\x01\x01"
    struct.pack_into("<HH", header, 16, 3, machine)
    return header


def synthetic_bundle(directory):
    for name in packaging.REQUIRED_PATHS:
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(elf_header() if name == packaging.EXECUTABLE else name.encode("ascii"))
    (directory / packaging.EXECUTABLE).chmod(0o751)
    return directory


class NativeLinuxPackagingTests(unittest.TestCase):
    def test_linux_pins_skip_windows_and_external_audio(self):
        releases = packaging.pinned_requirements(ROOT)
        self.assertIn("PyInstaller", releases)
        self.assertIn("UnityPy", releases)
        self.assertNotIn("fmod_toolkit", releases)
        self.assertNotIn("pyfmodex", releases)
        self.assertNotIn("pefile", releases)
        self.assertNotIn("pywin32-ctypes", releases)

    def test_only_tpk_ar_uses_a_reviewed_hashed_source_distribution(self):
        wheels = packaging.installation_requirements(ROOT, "wheels")
        all_versions = packaging.installation_requirements(ROOT, "all")
        self.assertEqual(set(all_versions) - set(wheels), {f"tpk_ar=={packaging.TPK_AR_VERSION}"})
        self.assertTrue(any(line.startswith("setuptools==") for line in wheels))
        requirement, = packaging.installation_requirements(ROOT, "source")
        self.assertRegex(requirement, r"^tpk_ar @ https://files\.pythonhosted\.org/.+/tpk_ar-0\.2\.4\.tar\.gz --hash=sha256:[0-9a-f]{64}$")
        with patch.object(packaging, "pinned_requirements", return_value={"tpk_ar": "0.2.5"}):
            with self.assertRaisesRegex(ValueError, "Review the Linux tpk_ar source pin"):
                packaging.installation_requirements(ROOT, "source")

    def test_freeze_only_names_repo_entry_and_toolkit_terms(self):
        type_tree = Path("pinned UnityPy/lzma.tpk")
        with patch.object(packaging, "_unity_type_tree", return_value=type_tree), patch.object(packaging.subprocess, "run") as process:
            packaging.freeze_linux(Path("repository"), Path("owned build"), Path("output"), 1_700_000_000)
        command = process.call_args.args[0]
        self.assertEqual(command[-1], str(Path("repository/tools/sh1de_importer.py")))
        self.assertIn("--onedir", command)
        self.assertNotIn("--version-file", command)
        self.assertNotIn("--collect-all", command)
        self.assertEqual(command[command.index("--hidden-import") + 1], "UnityPy.resources")
        self.assertEqual([command[index + 1] for index, name in enumerate(command) if name == "--exclude-module"],
                         ["fmod_toolkit", "pyfmodex", "readline"])
        self.assertEqual([command[index + 1] for index, name in enumerate(command) if name == "--add-data"],
                         [f"{type_tree}:UnityPy/resources", f'{Path("owned build/ThirdPartyNotices")}:ThirdPartyNotices'])

    def test_elf_validation_rejects_windows_and_wrong_linux_architecture(self):
        with tempfile.TemporaryDirectory() as directory:
            file = Path(directory) / packaging.EXECUTABLE
            file.write_bytes(elf_header())
            packaging._x64_elf(file)
            for data in (b"MZ".ljust(64, b"\0"), elf_header(machine=183), b"\x7fELF"):
                with self.subTest(data=data):
                    file.write_bytes(data)
                    with self.assertRaisesRegex(ValueError, "not a Linux x86-64 ELF"):
                        packaging._x64_elf(file)

    def test_wheel_soname_alias_requires_the_same_admitted_native_target(self):
        alias = "_internal/libaom-18feed01.so.3"
        self.assertTrue(packaging._wheel_alias(alias, "_internal/pillow.libs/libaom-18feed01.so.3", set()))
        self.assertFalse(packaging._wheel_alias(alias, "_internal/UnityPy/libaom-18feed01.so.3", set()))
        self.assertFalse(packaging._wheel_alias(alias, "_internal/pillow.libs/libaom-18feed02.so.3", set()))
        self.assertFalse(packaging._wheel_alias("_internal/libfmod.so", "_internal/pillow.libs/libfmod.so", set()))

    def test_validator_refuses_game_and_external_decoder_payloads(self):
        with tempfile.TemporaryDirectory() as directory:
            bundle = synthetic_bundle(Path(directory) / packaging.PRODUCT)
            for path in ("ordinary.py", "_internal/CrusaderDE.so", "_internal/libvgmstream.so.1",
                         "_internal/UnityPy/resources/original.map", "_internal/UnityPy/resources/music.wav",
                         "_internal/UnityPy/resources/game.dll", "_internal/UnityPy/resources/drawing.png",
                         "_internal/ThirdPartyNotices/fmod_toolkit/license.txt", "_internal/unknown.so.1"):
                with self.subTest(path=path):
                    file = bundle / path
                    file.parent.mkdir(parents=True, exist_ok=True)
                    file.write_text("Unapproved content", encoding="utf-8")
                    with self.assertRaisesRegex(ValueError, "Unexpected frozen payload"):
                        packaging.package_entries(bundle, {"fmod_toolkit": "0.1.3"})
                    file.unlink()

    def test_validator_refuses_readline_extension_and_library(self):
        with tempfile.TemporaryDirectory() as directory:
            bundle = synthetic_bundle(Path(directory) / packaging.PRODUCT)
            for path in ("_internal/libreadline.so.8",
                         "_internal/python3.13/lib-dynload/readline.cpython-313-x86_64-linux-gnu.so",
                         "_internal/pillow.libs/libreadline-abcdef01.so.8"):
                with self.subTest(path=path):
                    file = bundle / path
                    file.parent.mkdir(parents=True, exist_ok=True)
                    file.write_bytes(elf_header())
                    with self.assertRaisesRegex(ValueError, "Unexpected frozen payload"):
                        packaging.package_entries(bundle, {})
                    file.unlink()

    @unittest.skipUnless(os.name == "posix", "Needs POSIX mode bits and path resolution")
    def test_staging_preserves_archspec_relative_lookup_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = synthetic_bundle(root / packaging.PRODUCT)
            cpu = "_internal/archspec/cpu"
            schema = "_internal/archspec/json/cpu/microarchitectures.json"
            self.assertFalse((bundle / cpu).exists())
            archive = packaging.stage_release(root, ROOT, {}, "test-commit", 1_700_000_000, ("glibc", "2.35"))
            extracted = root / "extracted"
            with tarfile.open(archive) as package:
                cpu_entry = package.getmember(packaging.PRODUCT + "/" + cpu)
                schema_entry = package.getmember(packaging.PRODUCT + "/" + schema)
                self.assertTrue(cpu_entry.isdir())
                self.assertTrue(schema_entry.isfile())
                package.extract(cpu_entry, extracted)
                package.extract(schema_entry, extracted)
            lookup = extracted / packaging.PRODUCT / cpu / "../json/cpu/microarchitectures.json"
            self.assertEqual(lookup.read_bytes(), (bundle / schema).read_bytes())

    def test_tarball_preserves_symlinks_and_mode_and_verifies_bytes_deterministically(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            name = packaging.EXECUTABLE
            source = root / name
            source.write_bytes(elf_header())
            entry = packaging.PackageEntry(name, "file", 0o751, 64, hashlib.sha256(elf_header()).hexdigest())
            link = packaging.PackageEntry("_internal/libjpeg.so.8", "symlink", 0o777, target="pillow.libs/libjpeg.so.8")
            folders = [packaging.PackageEntry("_internal", "directory", 0o755)]
            epoch = 1_700_000_000
            one, two = root / "one.tar.gz", root / "two.tar.gz"
            packaging.write_archive(root, one, [entry, link, *folders], epoch)
            packaging.write_archive(root, two, [link, *folders, entry], epoch)
            self.assertEqual(one.read_bytes(), two.read_bytes())
            packaging.verify_archive(one, [entry, link, *folders], epoch)
            with tarfile.open(one) as archive:
                prefix = packaging.PRODUCT + "/"
                self.assertEqual(archive.getmember(prefix + name).mode, 0o751)
                alias = archive.getmember(prefix + link.path)
                self.assertTrue(alias.issym())
                self.assertEqual(alias.linkname, link.target)
            source.write_bytes(elf_header(machine=183))
            three = root / "three.tar.gz"
            packaging.write_archive(root, three, [entry, link, *folders], epoch)
            with self.assertRaisesRegex(ValueError, "Archive payload differs"):
                packaging.verify_archive(three, [entry, link, *folders], epoch)
            with self.assertRaisesRegex(ValueError, "Unexpected archive member"):
                packaging.verify_archive(one, [entry, *folders], epoch)

    @unittest.skipUnless(os.name == "posix", "Real POSIX symlinks and mode bits required")
    def test_staging_accepts_safe_nested_file_links_and_checks_release_receipt(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = synthetic_bundle(root / packaging.PRODUCT)
            docs = root / "docs"
            docs.mkdir()
            for document in (root / "LICENSE", root / "NOTICE", docs / "SH1DE_IMPORTER.md"):
                document.write_text("Licence or documentation fixture", encoding="utf-8")
            libs = bundle / "_internal/pillow.libs"
            libs.mkdir()
            (libs / "libjpeg-abcdef01.so.8").write_bytes(b"fixture library")
            link = bundle / "_internal/libjpeg-abcdef01.so.8"
            link.symlink_to("pillow.libs/libjpeg-abcdef01.so.8")
            (libs / "libjpeg.so.8").symlink_to("../libjpeg-abcdef01.so.8")
            (libs / "libaom-18feed01.so.3").write_bytes(b"fixture aom")
            (bundle / "_internal/libaom-18feed01.so.3").symlink_to("pillow.libs/libaom-18feed01.so.3")
            archive = packaging.stage_release(root, root, {}, "test-commit", 1_700_000_000, ("glibc", "2.35"))
            checksum = archive.with_name(archive.name + ".sha256").read_text().split()[0]
            self.assertEqual(checksum, hashlib.sha256(archive.read_bytes()).hexdigest())
            with tarfile.open(archive) as package:
                prefix = packaging.PRODUCT + "/"
                receipt = json.load(package.extractfile(prefix + packaging.RECEIPT))
                self.assertEqual(receipt["platform"], "linux-x64")
                self.assertEqual(receipt["source_commit"], "test-commit")
                self.assertFalse(receipt["decoder_bundled"])
                entries = {entry["path"]: entry for entry in receipt["files"]}
                self.assertEqual(entries["_internal/pillow.libs/libjpeg.so.8"]["target"], "../libjpeg-abcdef01.so.8")
                self.assertIn("README.md", entries)
                self.assertEqual(entries[packaging.EXECUTABLE]["sha256"], hashlib.sha256(elf_header()).hexdigest())

    @unittest.skipUnless(os.name == "posix", "Real POSIX symlinks required")
    def test_staging_refuses_outside_dangling_cycle_and_directory_links(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = synthetic_bundle(root / packaging.PRODUCT)
            outside = root / "outside"
            outside.write_bytes(b"must not be read")
            link = bundle / "_internal/libjpeg.so.8"
            for target in (str(outside), "../../outside", "missing.so", "libjpeg.so.8", "_tk_data"):
                with self.subTest(target=target):
                    link.symlink_to(target)
                    with self.assertRaisesRegex(ValueError, "package symlink|Package symlink"):
                        packaging.package_entries(bundle, {})
                    link.unlink()


if __name__ == "__main__":
    unittest.main()
