"""Build a code-only Linux x86-64 release candidate of SH1:DE Content Importer."""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import gzip
import hashlib
import importlib.metadata as metadata
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import stat
import struct
import subprocess
import sys
import sysconfig
import tarfile
import tempfile

import build_installer
from build_sh1de_importer import ART_SUFFIXES, PRODUCT, RECEIPT, REJECTED_SUFFIXES, VERSION
from local_installer import bridge, content
import sh1de_linux_provenance as provenance


EXECUTABLE = PRODUCT
ARCHIVE = f"{PRODUCT}-{VERSION}-linux-x64.tar.gz"
PYTHON_VERSION = (3, 13, 5)
OMIT_PACKAGES = {"fmod_toolkit", "pefile", "pyfmodex", "pywin32-ctypes"}
TPK_AR_VERSION = "0.2.4"
# PyPI publishes this release only as a source distribution. The exact upstream
# pyproject has no native extensions and uses the locked setuptools backend.
TPK_AR_SDIST = (
    "https://files.pythonhosted.org/packages/fa/02/"
    "654a73cbd323970b5c1551881968dbadec1d697984fff5fdd33b66764dfc/tpk_ar-0.2.4.tar.gz"
)
TPK_AR_SHA256 = "d64897e5a0bcddd58e8a7d4dd922f372da984a0f98bc3b460ec869aab906ee78"
WHEEL_LIBRARY_DIRS = {"astc_encoder_py.libs", "etcpak.libs", "pillow.libs", "texture2ddecoder.libs"}
RUNTIME_DIRS = {
    "_tcl_data", "_tk_data", "archspec", "astc_encoder", "etcpak", "lz4", "pil",
    "setuptools", "tcl8", "texture2ddecoder", "thirdpartynotices", "unitypy",
} | WHEEL_LIBRARY_DIRS
LIBRARY_STEMS = {
    "libavif", "libbrotlicommon", "libbrotlidec", "libbrotlienc", "libbsd", "libbz2",
    "libcom_err", "libcrypt", "libcrypto", "libdb", "libdeflate", "libexpat", "libffi",
    "libfontconfig", "libfreetype", "libfribidi", "libgcc_s", "libgcrypt", "libgdbm",
    "libgdbm_compat", "libglib-2.0", "libgpg-error", "libgraphite2", "libgssapi_krb5",
    "libharfbuzz", "libice", "libjbig", "libjpeg", "libk5crypto", "libkeyutils",
    "libkrb5", "libkrb5support", "liblcms2", "liblz4", "liblzma", "libmd", "libmpdec",
    "libncurses", "libncursesw", "libnsl", "libopenjp2", "libpanelw", "libpcre2-8",
    "libpng16", "libpython3.13", "libsasl2", "libselinux", "libsharpyuv",
    "libsm", "libsqlite3", "libssl", "libstdc++", "libtcl8.6", "libtiff", "libtinfo",
    "libtirpc", "libtk8.6", "libuuid", "libwebp", "libwebpdemux", "libwebpmux", "libx11",
    "libxau", "libxcb", "libxdmcp", "libxext", "libxft", "libxrender", "libxss", "libz", "libzstd",
}
LINUX_REJECTED = REJECTED_SUFFIXES | {
    ".dll", ".dylib", ".exe", ".msv", ".pyd", ".sav", ".tar", ".tgz", ".trail",
}
REQUIRED_PATHS = {
    EXECUTABLE, "_internal/_tcl_data/init.tcl", "_internal/_tk_data/tk.tcl",
    "_internal/base_library.zip", "_internal/archspec/json/cpu/microarchitectures.json",
    "_internal/UnityPy/resources/lzma.tpk", "_internal/ThirdPartyNotices/Python-LICENSE.txt",
    "_internal/ThirdPartyNotices/Tcl-LICENSE.txt", "_internal/ThirdPartyNotices/Tk-LICENSE.txt",
    "_internal/ThirdPartyNotices/archspec/LICENSE-MIT",
    "_internal/ThirdPartyNotices/PyInstaller/licenses/COPYING.txt",
    "_internal/ThirdPartyNotices/UnityPy/licenses/LICENSE",
}


@dataclass(frozen=True)
class PackageEntry:
    path: str
    kind: str
    mode: int
    size: int = 0
    sha256: str = ""
    target: str = ""


def pinned_requirements(repo):
    """The Windows lock is authoritative; omit only Windows and unused audio modules."""
    versions = {}
    for name in ("import-requirements.txt", "installer-requirements.txt"):
        for line in (repo / "tools" / name).read_text(encoding="utf-8").splitlines():
            if not line or line.startswith("-r "):
                continue
            package, version = line.split("==")
            if package not in OMIT_PACKAGES:
                versions[package] = version
    return versions


def installation_requirements(repo, kind):
    """Keep the one verified source artifact separate from the wheel-only lock."""
    versions = pinned_requirements(repo)
    if kind == "all":
        return [f"{package}=={version}" for package, version in versions.items()]
    bridge.require(versions.pop("tpk_ar", None) == TPK_AR_VERSION, "Review the Linux tpk_ar source pin after upgrading it")
    if kind == "source":
        return [f"tpk_ar @ {TPK_AR_SDIST} --hash=sha256:{TPK_AR_SHA256}"]
    return [f"{package}=={version}" for package, version in versions.items()]


def _allowed_internal(path, packages):
    parts = path.casefold().split("/")
    if len(parts) < 2 or parts[0] != "_internal":
        return False
    name = parts[-1]
    suffix = PurePosixPath(name).suffix
    if suffix in LINUX_REJECTED or any(word in path.casefold() for word in ("vgmstream", "fmod", "crusaderde", "unityplayer")):
        return False
    # The importer has no interactive Python prompt. Refuse the unused GPL
    # library and its Python extension even inside allowed runtime directories.
    if re.fullmatch(r"(?:readline(?:\.[^.]+)?|libreadline(?:-[0-9a-f]+)?)\.so(?:\.[0-9]+)*", name):
        return False
    if suffix in ART_SUFFIXES:
        return parts[:3] == ["_internal", "_tk_data", "images"] and suffix in {".eps", ".gif"}
    if suffix == ".zip":
        return parts == ["_internal", "base_library.zip"]
    if len(parts) == 2 or parts[1:3] == ["python3.13", "lib-dynload"]:
        if re.fullmatch(r"[a-z0-9_]+\.(?:cpython-313-x86_64-linux-gnu|abi3)\.so", name):
            return True
        library = re.fullmatch(r"(.+?)\.so(?:\.[0-9]+)*", name)
        if len(parts) != 2 or library is None:
            return False
        # Auditwheel adds a content hash to bundled wheel SONAMEs.
        return re.sub(r"-[0-9a-f]{8,64}$", "", library[1]) in LIBRARY_STEMS
    return parts[1] in RUNTIME_DIRS or parts[1] in packages


def _wheel_alias(entry, resolved, packages):
    # PyInstaller exposes nested wheel dependency binaries at the contents root.
    alias = PurePosixPath(entry)
    target = PurePosixPath(resolved)
    return (alias.parent == PurePosixPath("_internal") and target.parent.name.casefold() in WHEEL_LIBRARY_DIRS
            and target.parent.parent == alias.parent and target.name == alias.name
            and re.fullmatch(r"lib[A-Za-z0-9_.+-]+\.so(?:\.[0-9]+)*", alias.name) is not None
            and _allowed_internal(resolved, packages))


def _link_target(root, item, entry):
    target = os.readlink(item)
    bridge.require(target and not target.startswith("/") and not any(c in "\\:" or ord(c) < 32 for c in target),
                   f"Unsafe package symlink: {entry}")
    stack = list(PurePosixPath(entry).parts[:-1])
    for part in PurePosixPath(target).parts:
        if part == "..":
            bridge.require(bool(stack), f"Escaping package symlink: {entry}")
            stack.pop()
        else:
            stack.append(part)
    try:
        resolved = item.resolve(strict=True)
    except (OSError, RuntimeError) as error:
        raise ValueError(f"Unresolved package symlink: {entry}") from error
    bridge.require(resolved.is_relative_to(root) and resolved.is_file(),
                   f"Package symlink requires an in-tree regular file: {entry}")
    return target, resolved.relative_to(root).as_posix()


def _x64_elf(executable):
    with executable.open("rb") as stream:
        header = stream.read(64)
    bridge.require(len(header) == 64 and header[:7] == b"\x7fELF\x02\x01\x01"
                   and struct.unpack_from("<HH", header, 16) in {(2, 62), (3, 62)},
                   "Frozen importer is not a Linux x86-64 ELF executable")


def _file_entry(item, path):
    info = item.lstat()
    bridge.require(stat.S_ISREG(info.st_mode), f"Irregular package entry: {path}")
    return PackageEntry(path, "file", 0o644 | (info.st_mode & 0o111), info.st_size, bridge.sha_file(item))


def package_entries(root, versions):
    """Inspect only an owned frozen tree. File links are preserved, never traversed."""
    bridge.require(root.is_dir() and not root.is_symlink(), "Missing or linked frozen importer")
    root = root.resolve()
    package_metadata = {name.lower().replace("-", "_") + f"-{version}.dist-info"
                        for name, version in versions.items()}
    entries = []
    for item in sorted(root.rglob("*")):
        path = item.relative_to(root).as_posix()
        bridge.relative_path(path)
        info = item.lstat()
        if stat.S_ISDIR(info.st_mode):
            bridge.require(path == "_internal" or path.startswith("_internal/"), f"Unexpected package directory: {path}")
            entries.append(PackageEntry(path, "directory", 0o755))
            continue
        if stat.S_ISLNK(info.st_mode):
            bridge.require(path.startswith("_internal/"), f"Unexpected package symlink: {path}")
            target, resolved = _link_target(root, item, path)
            bridge.require(_allowed_internal(path, package_metadata) or _wheel_alias(path, resolved, package_metadata),
                           f"Unexpected frozen payload: {path}")
            entries.append(PackageEntry(path, "symlink", 0o777, target=target))
            continue
        bridge.require(path == EXECUTABLE or _allowed_internal(path, package_metadata),
                       f"Unexpected frozen payload: {path}")
        entries.append(_file_entry(item, path))
    names = {entry.path for entry in entries if entry.kind != "directory"}
    missing = REQUIRED_PATHS - names
    bridge.require(not missing, "Incomplete frozen importer: " + ", ".join(sorted(missing)))
    bridge.require((root / EXECUTABLE).stat().st_mode & stat.S_IXUSR, "Frozen importer is not executable")
    _x64_elf(root / EXECUTABLE)
    return entries


def write_archive(root, archive, entries, source_epoch):
    """Write deterministic POSIX metadata with no hard links or dereferencing."""
    with archive.open("xb") as raw, gzip.GzipFile(fileobj=raw, filename="", mode="wb", mtime=source_epoch) as compressed:
        with tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as tar:
            named = [PackageEntry("", "directory", 0o755), *sorted(entries, key=lambda entry: entry.path)]
            for entry in named:
                info = tarfile.TarInfo(f"{PRODUCT}/{entry.path}" if entry.path else PRODUCT)
                info.mode = entry.mode
                info.mtime = source_epoch
                if entry.kind == "directory":
                    info.type = tarfile.DIRTYPE
                elif entry.kind == "symlink":
                    info.type = tarfile.SYMTYPE
                    info.linkname = entry.target
                elif entry.kind == "file":
                    info.size = entry.size
                    with (root / entry.path).open("rb") as payload:
                        tar.addfile(info, payload)
                    continue
                else:
                    raise ValueError(f"Unexpected package entry kind: {entry.kind}")
                tar.addfile(info)


def verify_archive(archive, entries, source_epoch):
    """Read back every archived payload, type and mode without extracting links."""
    expected = {PRODUCT: PackageEntry("", "directory", 0o755)}
    expected.update((f"{PRODUCT}/{entry.path}", entry) for entry in entries)
    with tarfile.open(archive, mode="r:gz") as tar:
        for member in tar:
            entry = expected.pop(member.name, None)
            bridge.require(entry is not None and member.mode == entry.mode and member.mtime == source_epoch,
                           f"Unexpected archive member: {member.name}")
            if entry.kind == "directory":
                valid = member.isdir()
            elif entry.kind == "symlink":
                valid = member.issym() and member.linkname == entry.target
            else:
                valid = member.isfile() and member.size == entry.size
                if valid:
                    with tar.extractfile(member) as payload:
                        valid = hashlib.file_digest(payload, "sha256").hexdigest() == entry.sha256
            bridge.require(valid, f"Archive payload differs: {member.name}")
    bridge.require(not expected, "Archive is missing payload entries")


def collect_notices(notices, versions, tcl_notice, tk_notice):
    notices.mkdir()
    python_notice = Path(sysconfig.get_path("stdlib")) / "LICENSE.txt"
    for filename, source in {"Python-LICENSE.txt": python_notice,
                             "Tcl-LICENSE.txt": tcl_notice, "Tk-LICENSE.txt": tk_notice}.items():
        bridge.require(source.is_file() and source.stat().st_size > 0, f"Missing redistribution terms: {source}")
        shutil.copyfile(source, notices / filename)
    for name in versions:
        distribution = metadata.distribution(name)
        for entry in distribution.files or ():
            if ".dist-info/" in entry.as_posix() and any(part.casefold().startswith(("license", "copying", "notice")) for part in entry.parts):
                source = Path(distribution.locate_file(entry))
                if source.is_file():
                    destination = notices / name / Path(*entry.parts[1:])
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, destination)
    bridge.write_json(notices / "versions.json", {"python": sys.version, "packages": versions})


def _unity_type_tree():
    resource = Path(metadata.distribution("UnityPy").locate_file("UnityPy/resources/lzma.tpk"))
    bridge.require(resource.is_file(), f"Missing UnityPy type-tree resource: {resource}")
    return resource


def freeze_linux(repo, work, staging, source_epoch):
    # UnityPy includes a Linux FMOD library. Its imports and the type-tree
    # resource are sufficient for inspected graphics and raw source export.
    command = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--noupx",
               "--name", PRODUCT, "--distpath", str(staging), "--workpath", str(work / "work"),
               "--specpath", str(work), "--paths", str(repo / "tools"),
               "--collect-data", "archspec", "--exclude-module", "fmod_toolkit", "--exclude-module", "pyfmodex",
               "--exclude-module", "readline",
               "--hidden-import", "UnityPy.resources",
               "--runtime-hook", str(repo / "tools/installer_runtime_hook.py"),
               "--add-data", f"{_unity_type_tree()}:UnityPy/resources",
               "--add-data", f'{work / "ThirdPartyNotices"}:ThirdPartyNotices', str(repo / "tools/sh1de_importer.py")]
    environment = dict(os.environ, PYINSTALLER_CONFIG_DIR=str(work / "pyinstaller-cache"),
                       PYTHONHASHSEED="1", SOURCE_DATE_EPOCH=str(source_epoch))
    subprocess.run(command, check=True, env=environment)


def stage_release(staging, repo, versions, commit, source_epoch, libc, *, dependencies):
    payload = staging / PRODUCT
    # archspec opens cpu/../json relative to the module in the PYZ archive.
    # POSIX needs a physical cpu directory to resolve that path.
    content.plain(payload / "_internal/archspec/cpu").mkdir(exist_ok=True)
    entries = package_entries(payload, versions)
    provenance.verify(dependencies, {entry.path: entry.sha256 for entry in entries if entry.kind == "file"})
    for name, source in {"LICENSE": repo / "LICENSE", "NOTICE": repo / "NOTICE",
                         "README.md": repo / "docs/SH1DE_IMPORTER.md"}.items():
        destination = payload / name
        shutil.copyfile(source, destination)
        entries.append(_file_entry(destination, name))
    entries.sort(key=lambda entry: entry.path)
    bridge.write_json(payload / RECEIPT, {
        "schema": 1, "product": PRODUCT, "version": VERSION, "platform": "linux-x64",
        "source_commit": commit, "source_epoch": source_epoch, "python": sys.version, "build_libc": list(libc),
        "build_environment_packages": versions, "dependencies": dependencies,
        "files": [asdict(entry) for entry in entries],
        "framework_bundled": False, "game_assets_included": False, "decoder_bundled": False,
    })
    entries.append(_file_entry(payload / RECEIPT, RECEIPT))
    archive = staging / ARCHIVE
    write_archive(payload, archive, entries, source_epoch)
    verify_archive(archive, entries, source_epoch)
    with archive.with_name(archive.name + ".sha256").open("x", encoding="ascii", newline="\n") as stream:
        stream.write(f"{bridge.sha_file(archive)}  {archive.name}\n")
    return archive


def build(output, tcl_notice, tk_notice):
    repo = Path(__file__).resolve().parents[1]
    libc = platform.libc_ver()
    bridge.require(sys.platform == "linux" and platform.machine().lower() == "x86_64"
                   and sys.maxsize > 2**32 and libc[0] == "glibc", "Build on Linux x86-64 with glibc")
    release_os = platform.freedesktop_os_release()
    bridge.require(release_os.get("ID") == "ubuntu" and release_os.get("VERSION_ID") == "22.04",
                   "Build the Linux release on Ubuntu 22.04 to identify its packaged system libraries")
    bridge.require(sys.implementation.name == "cpython" and sys.version_info[:3] == PYTHON_VERSION,
                   "Build with pinned CPython 3.13.5")
    bridge.require(not build_installer.git(repo, "status", "--porcelain=v1"), "Build from a clean committed checkout")
    commit = build_installer.git(repo, "rev-parse", "HEAD")
    source_epoch = int(build_installer.git(repo, "show", "-s", "--format=%ct", commit))
    local = content.plain(repo / "local").resolve()
    output = content.plain(Path(output).absolute()).resolve()
    bridge.require(output != local and output.is_relative_to(local) and not output.exists(),
                   "Choose a fresh output directory under this checkout's ignored local directory")
    versions = pinned_requirements(repo)
    for name, version in versions.items():
        bridge.require(metadata.version(name) == version, f"Expected {name} {version}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".sh1de-linux-", dir=output.parent) as temporary:
        work = Path(temporary)
        staging = work / "release"
        staging.mkdir()
        collect_notices(work / "ThirdPartyNotices", versions, tcl_notice, tk_notice)
        freeze_linux(repo, work, staging, source_epoch)
        dependencies = provenance.collect(staging / PRODUCT, work / "work" / PRODUCT / "COLLECT-00.toc", versions, EXECUTABLE)
        archive = stage_release(staging, repo, versions, commit, source_epoch, libc, dependencies=dependencies)
        output.mkdir()
        published = []
        try:
            for artifact in (archive, archive.with_name(archive.name + ".sha256")):
                destination = output / artifact.name
                os.link(artifact, destination)
                published.append(destination)
        except OSError:
            for destination in published:
                destination.unlink()
            output.rmdir()
            raise
    return output / ARCHIVE


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--print-requirements", nargs="?", const="all", choices=("all", "wheels", "source"),
                        help="Print the Linux dependency list or either isolated install input")
    parser.add_argument("--out", type=Path, help="Fresh output directory under this checkout's ignored local directory")
    parser.add_argument("--tcl-notice", type=Path, default=Path("/usr/share/doc/libtcl8.6/copyright"))
    parser.add_argument("--tk-notice", type=Path, default=Path("/usr/share/doc/libtk8.6/copyright"))
    args = parser.parse_args()
    if args.print_requirements:
        for requirement in installation_requirements(Path(__file__).resolve().parents[1], args.print_requirements):
            print(requirement)
    elif args.out is not None:
        print(build(args.out, args.tcl_notice, args.tk_notice))
    else:
        parser.error("--out or --print-requirements is required")
