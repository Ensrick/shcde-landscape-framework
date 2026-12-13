"""Exercise Linux packaging with synthetic fixture bytes and no PyInstaller build."""
import base64
import hashlib
from importlib.metadata import PackagePath
import io
import json
import lzma
import os
from pathlib import Path
import struct
import subprocess
import sys
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import build_sh1de_importer_linux as packaging
import sh1de_linux_provenance as provenance
import verify_sh1de_linux_sources as source_audit


EMPTY_PROVENANCE = {"schema": 1, "components": {}, "files": {}}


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

    def test_frozen_provenance_binds_wheel_and_ubuntu_payloads_and_notices(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = synthetic_bundle(root / packaging.PRODUCT)
            root_file = root / "private-system-path" / "libtk8.6.so"
            root_file.parent.mkdir()
            root_file.write_bytes(elf_header())
            system = "_internal/libtk8.6.so"
            (bundle / system).write_bytes(root_file.read_bytes())
            # The linker inputs and Tk script data can be installed by different packages.
            tk_script = "_internal/_tk_data/tk.tcl"
            script = root_file.parent / "tk.tcl"
            script.write_bytes((bundle / tk_script).read_bytes())
            tcl_script = "_internal/_tcl_data/init.tcl"
            tcl = root_file.parent / "init.tcl"
            tcl.write_bytes((bundle / tcl_script).read_bytes())
            wheel_entry = PackagePath("PIL/_imaging.cpython-313-x86_64-linux-gnu.so")
            wheel_root = root / "private-wheel-path"
            binary = wheel_root / wheel_entry
            binary.parent.mkdir(parents=True)
            binary.write_bytes(elf_header() + b"fixture-wheel")
            wheel_path = f"_internal/{wheel_entry}"
            (bundle / wheel_path).parent.mkdir()
            (bundle / wheel_path).write_bytes(binary.read_bytes())
            digest = hashlib.sha256(binary.read_bytes()).digest()
            wheel_entry.hash = SimpleNamespace(mode="sha256", value=base64.urlsafe_b64encode(digest).decode().rstrip("="))
            notices = bundle / provenance.NOTICE_ROOT
            (notices / "pillow").mkdir()
            (notices / "pillow/LICENSE").write_text("Synthetic wheel license", encoding="utf-8")
            docs, common = root / "doc", root / "common-licenses"
            common.mkdir()
            (common / "LGPL-2.1").write_text("Synthetic common license", encoding="utf-8")
            owners = {root_file: "libtk8.6:amd64", script: "tk8.6-data", tcl: "tcl8.6-data"}
            for owner in owners.values():
                installed_docs = docs / owner.partition(":")[0]
                installed_docs.mkdir(parents=True)
                (installed_docs / "copyright").write_text("Use /usr/share/common-licenses/LGPL-2.1.", encoding="utf-8")
            toc = root / "COLLECT-00.toc"
            inputs = [(system, root_file, "BINARY"), (tk_script, script, "DATA"), (tcl_script, tcl, "DATA"),
                      (wheel_path, binary, "EXTENSION")]
            toc.write_text(repr(([(path.removeprefix("_internal/"), str(source), kind)
                                  for path, source, kind in inputs],)), encoding="utf-8")

            def query(*args):
                if args[0] == "--search":
                    output = "\n".join(f"{owner}: {source}" for source, owner in owners.items())
                else:
                    output = "\n".join(f"{owner}\t8.6.12-1\t{arch or 'all'}\t{source_name}\t8.6.12-1\tinstalled"
                                       for owner, arch, source_name in (("libtk8.6:amd64", "amd64", "tk8.6"),
                                                                       ("tk8.6-data", "", "tk8.6"),
                                                                       ("tcl8.6-data", "", "tcl8.6")))
                return subprocess.CompletedProcess(args, 0, stdout=output)

            distributions = {"PyInstaller": SimpleNamespace(version="6.22.3", files=[]),
                             "pillow": SimpleNamespace(version="12.3.0", files=[wheel_entry],
                                                       locate_file=lambda path: wheel_root / path)}
            sysconfig = {"LIBDIR": str(root), "LDLIBRARY": "libpython.so", "DESTSHARED": str(root / "lib-dynload")}
            with patch.object(provenance, "_dpkg", side_effect=query), \
                    patch.object(provenance.metadata, "distribution", side_effect=distributions.__getitem__), \
                    patch.object(provenance.sysconfig, "get_config_var", side_effect=sysconfig.__getitem__):
                dependency = provenance.collect(bundle, toc, {"PyInstaller": "6.22.3", "pillow": "12.3.0"},
                                                packaging.EXECUTABLE, copyright_root=docs, common_root=common)

            self.assertNotIn("private-", json.dumps(dependency))
            self.assertEqual(dependency["files"][wheel_path], {"component": "wheel/pillow", "source_sha256": digest.hex()})
            self.assertEqual(dependency["files"][tk_script]["component"], "ubuntu/tk8.6-data")
            owner = dependency["components"]["ubuntu/libtk8.6:amd64"]
            self.assertEqual(owner["source_package"], "tk8.6")
            self.assertEqual(owner["source_version"], "8.6.12-1")
            self.assertEqual(owner["source_url"], "https://launchpad.net/ubuntu/+source/tk8.6/8.6.12-1")
            self.assertEqual((bundle / owner["notices"][1]).read_bytes(), (common / "LGPL-2.1").read_bytes())
            package_files = {item.relative_to(bundle).as_posix(): hashlib.sha256(item.read_bytes()).hexdigest()
                             for item in bundle.rglob("*") if item.is_file()}
            provenance.verify(dependency, package_files)
            del package_files[owner["notices"][1]]
            with self.assertRaisesRegex(ValueError, "Missing packaged dependency notice: .*LGPL-2.1"):
                provenance.verify(dependency, package_files)
            package_files[owner["notices"][1]] = hashlib.sha256((common / "LGPL-2.1").read_bytes()).hexdigest()
            package_files[system] = "changed"
            with self.assertRaisesRegex(ValueError, "Frozen dependency bytes changed: .*libtk8.6"):
                provenance.verify(dependency, package_files)

    def test_ubuntu_provenance_refuses_unknown_or_ambiguous_system_owners(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory).resolve() / "libtk8.6.so"
            source.write_bytes(elf_header())
            target = "_internal/libtk8.6.so"
            for output in ("", f"owner-a, owner-b: {source}"):
                with self.subTest(owners=output.partition(":")[0]), \
                        patch.object(provenance, "_dpkg", return_value=subprocess.CompletedProcess([], 0, stdout=output)):
                    with self.assertRaisesRegex(ValueError, "Expected one Ubuntu package owner for .*libtk8.6"):
                        provenance._ubuntu_components({source: target})

    def test_linux_source_audit_binds_refreshed_owner_and_exact_signed_index_descriptor(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "importer.tar.gz"
            ledger = root / "fresh-apt.tsv"
            owner = {"kind": "ubuntu", "name": "libexample:amd64", "version": "2-1",
                     "source_package": "example", "source_version": "2-1"}
            receipt = {"source_commit": "fixture", "dependencies": {"components": {"ubuntu/libexample:amd64": owner}}}
            raw = json.dumps(receipt).encode()
            with tarfile.open(archive, "w:gz") as tar:
                member = tarfile.TarInfo(source_audit.RECEIPT)
                member.size = len(raw)
                tar.addfile(member, io.BytesIO(raw))
            descriptor = b"Synthetic source package descriptor"
            descriptor_hash = hashlib.sha256(descriptor).hexdigest()
            index = lzma.compress(("Package: example\nVersion: 2-1\nDirectory: pool/main/e/example\nChecksums-Sha256:\n"
                                   f" {descriptor_hash} {len(descriptor)} example_2-1.dsc\n\n").encode())
            digest = hashlib.sha256(index).hexdigest()
            signed_output = ("Origin: Ubuntu\nSuite: jammy-security\nCodename: jammy\nSHA256:\n"
                             f" {digest} {len(index)} main/source/Sources.xz\n")
            pocket = {"jammy-security": "https://archive.example.invalid/ubuntu"}
            def download(url, destination, _maximum):
                if url.endswith("/InRelease"):
                    data = b"Synthetic signed archive metadata"
                elif url.endswith("/" + digest):
                    data = index
                else:
                    self.assertTrue(url.endswith("/example_2-1.dsc"))
                    data = descriptor
                destination.write_bytes(data)

            # The fixture supplies parsed output from the GPG boundary. The
            # hosted job still verifies real Ubuntu archive signatures.
            ledger.write_text("libexample:amd64\t2-1\n", encoding="utf-8")
            output = root / "audit"
            with patch.object(source_audit, "POCKETS", pocket), \
                    patch.object(source_audit, "checked_download", side_effect=download), \
                    patch.object(source_audit.subprocess, "run", return_value=SimpleNamespace(stdout=signed_output)):
                source_audit.verify_sources(archive, ledger, output)
                descriptor = b"Changed descriptor bytes"
                with self.assertRaisesRegex(ValueError, "descriptor differs from the signed source index"):
                    source_audit.verify_sources(archive, ledger, root / "tampered")
            report = json.loads((output / "source-audit.json").read_text())
            self.assertEqual(report["ubuntu_sources"][0]["checksums"]["example_2-1.dsc"]["sha256"], descriptor_hash)
            ledger.write_text("libexample:amd64\t2-2\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Packaged Ubuntu owner was not refreshed at this version"):
                source_audit.verify_sources(archive, ledger, root / "stale")

    @unittest.skipUnless(os.name == "posix", "Needs POSIX mode bits and path resolution")
    def test_staging_preserves_archspec_relative_lookup_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bundle = synthetic_bundle(root / packaging.PRODUCT)
            cpu = "_internal/archspec/cpu"
            schema = "_internal/archspec/json/cpu/microarchitectures.json"
            self.assertFalse((bundle / cpu).exists())
            archive = packaging.stage_release(root, ROOT, {}, "test-commit", 1_700_000_000, ("glibc", "2.35"),
                                              dependencies=EMPTY_PROVENANCE)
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
            archive = packaging.stage_release(root, root, {}, "test-commit", 1_700_000_000, ("glibc", "2.35"),
                                              dependencies=EMPTY_PROVENANCE)
            checksum = archive.with_name(archive.name + ".sha256").read_text().split()[0]
            self.assertEqual(checksum, hashlib.sha256(archive.read_bytes()).hexdigest())
            with tarfile.open(archive) as package:
                prefix = packaging.PRODUCT + "/"
                receipt = json.load(package.extractfile(prefix + packaging.RECEIPT))
                self.assertEqual(receipt["platform"], "linux-x64")
                self.assertEqual(receipt["source_commit"], "test-commit")
                self.assertFalse(receipt["decoder_bundled"])
                self.assertEqual(receipt["dependencies"], EMPTY_PROVENANCE)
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
