"""Build a code-only Windows x64 release candidate of SH1:DE Content Importer."""
from __future__ import annotations

import argparse
import os
from pathlib import Path, PurePosixPath
import platform
import shutil
import stat
import sys
import tempfile
import time
import zipfile

import build_installer
from local_installer import bridge, content


PRODUCT = "SH1DEContentImporter"
VERSION = "0.1.0-rc.1"
EXECUTABLE = PRODUCT + ".exe"
ARCHIVE = f"{PRODUCT}-{VERSION}-win-x64.zip"
RECEIPT = "importer-build-receipt.json"
EXCLUDED_PACKAGES = {"fmod_toolkit", "pyfmodex"}
RUNTIME_DIRECTORIES = {
    "_tcl_data", "_tk_data", "archspec", "astc_encoder", "etcpak", "lz4", "pil",
    "setuptools", "tcl8", "texture2ddecoder", "thirdpartynotices", "unitypy",
}
RUNTIME_DLLS = {
    "libcrypto-3.dll", "libffi-8.dll", "libssl-3.dll", "msvcp140.dll",
    "python3.dll", "python313.dll", "tcl86t.dll", "tk86t.dll", "ucrtbase.dll",
    "vcruntime140.dll", "vcruntime140_1.dll", "zlib1.dll",
}
ART_SUFFIXES = {".bmp", ".dds", ".eps", ".gif", ".ico", ".jpeg", ".jpg", ".png", ".svg", ".tga", ".tif", ".tiff", ".webp"}
REJECTED_SUFFIXES = {
    ".acf", ".assets", ".bank", ".bundle", ".fsb", ".map", ".mp3", ".ogg",
    ".res", ".resource", ".ress", ".unity3d", ".wav", ".webm", ".xaml", ".7z", ".rar",
}
REQUIRED_PATHS = {
    EXECUTABLE,
    "_internal/_tcl_data/init.tcl",
    "_internal/_tk_data/tk.tcl",
    "_internal/archspec/json/cpu/microarchitectures.json",
    "_internal/base_library.zip",
    "_internal/python313.dll",
    "_internal/tcl86t.dll",
    "_internal/tk86t.dll",
    "_internal/ThirdPartyNotices/Python-LICENSE.txt",
    "_internal/ThirdPartyNotices/tk8.6-license.terms",
    "_internal/ThirdPartyNotices/archspec/LICENSE-MIT",
    "_internal/ThirdPartyNotices/PyInstaller/licenses/COPYING.txt",
    "_internal/ThirdPartyNotices/UnityPy/licenses/LICENSE",
    "_internal/UnityPy/resources/lzma.tpk",
}


def _linked(path):
    attributes = getattr(path.lstat(), "st_file_attributes", 0)
    return path.is_symlink() or bool(attributes & 0x400)


def _package_paths(root):
    bridge.require(root.is_dir() and not _linked(root), "Missing or linked frozen importer")
    paths = []
    seen = set()
    for item in sorted(root.rglob("*")):
        entry = item.relative_to(root).as_posix()
        bridge.relative_path(entry)
        bridge.require(not _linked(item), f"Linked package entry: {entry}")
        bridge.require(entry.casefold() not in seen, f"Duplicate Windows package path: {entry}")
        seen.add(entry.casefold())
        if item.is_file():
            paths.append(entry)
        else:
            bridge.require(item.is_dir(), f"Irregular package entry: {entry}")
    return paths


def _allowed_internal(path, packages):
    parts = path.lower().split("/")
    if len(parts) < 2 or parts[0] != "_internal":
        return False
    name = parts[-1]
    suffix = PurePosixPath(name).suffix
    root = parts[1]
    if suffix in REJECTED_SUFFIXES or suffix == ".exe":
        return False
    if suffix in ART_SUFFIXES:
        # Tcl/Tk ships its own logo data with its licence.
        return parts[:3] == ["_internal", "_tk_data", "images"] and suffix in {".eps", ".gif"}
    if suffix == ".dll":
        return len(parts) == 2 and (name in RUNTIME_DLLS or name.startswith(("api-ms-win-core-", "api-ms-win-crt-")))
    if suffix == ".zip":
        return parts == ["_internal", "base_library.zip"]
    if len(parts) == 2:
        return suffix == ".pyd"
    return root in RUNTIME_DIRECTORIES or root in packages


def validate_frozen(root, versions):
    """Gate the onedir tree before adding release documentation or archiving."""
    paths = _package_paths(root)
    packages = {name.lower().replace("-", "_") + f"-{version}.dist-info" for name, version in versions.items()
                if name not in EXCLUDED_PACKAGES}
    for entry in paths:
        bridge.require(entry == EXECUTABLE or _allowed_internal(entry, packages), f"Unexpected frozen payload: {entry}")
    missing = REQUIRED_PATHS - set(paths)
    bridge.require(not missing, "Incomplete frozen importer: " + ", ".join(sorted(missing)))
    return paths


def _application_version(path):
    # The prerelease flag and product version are displayed in Windows file properties.
    path.write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers=(0,1,0,1), prodvers=(0,1,0,1), mask=0x3f, flags=0x2,
                    OS=0x40004, fileType=0x1, subtype=0x0, date=(0,0)),
  kids=[StringFileInfo([StringTable('040904b0', [
    StringStruct('FileDescription', 'SH1:DE Content Importer'),
    StringStruct('ProductName', 'SH1:DE Content Importer'),
    StringStruct('OriginalFilename', '{EXECUTABLE}'),
    StringStruct('FileVersion', '{VERSION}'),
    StringStruct('ProductVersion', '{VERSION}'),
  ])]), VarFileInfo([VarStruct('Translation', [1033, 1200])])]
)
""", encoding="utf-8")


def write_zip(root, archive, paths, source_epoch):
    """Archive identical payload bytes with stable ordering, times and permissions."""
    timestamp = time.gmtime(max(source_epoch, 315532800))[:6]  # ZIP dates start in 1980.
    with zipfile.ZipFile(archive, mode="x") as output:
        for entry in sorted(paths):
            info = zipfile.ZipInfo(f"{PRODUCT}/{entry}", date_time=timestamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            mode = 0o755 if entry == EXECUTABLE else 0o644
            info.external_attr = (stat.S_IFREG | mode) << 16
            with (root / entry).open("rb") as source, output.open(info, mode="w") as destination:
                shutil.copyfileobj(source, destination)


def stage_release(root, repo, usage, versions, commit, source_epoch):
    """Create a verified release folder and sibling archive inside owned staging."""
    payload = root / PRODUCT
    paths = validate_frozen(payload, versions)
    docs = {"LICENSE": repo / "LICENSE", "NOTICE": repo / "NOTICE", "README.md": usage}
    for destination, source in docs.items():
        shutil.copy2(source, payload / destination)
    paths = sorted([*paths, *docs])
    files = [{"path": entry, "bytes": (payload / entry).stat().st_size,
              "sha256": bridge.sha_file(payload / entry)} for entry in paths]
    bridge.write_json(payload / RECEIPT, {
        "schema": 1, "product": PRODUCT, "version": VERSION, "platform": "win-x64",
        "source_commit": commit, "source_epoch": source_epoch, "python": sys.version,
        "build_environment_packages": versions, "files": files,
        "framework_bundled": False, "game_assets_included": False, "decoder_bundled": False,
    })
    archive = root / ARCHIVE
    write_zip(payload, archive, [*paths, RECEIPT], source_epoch)
    with zipfile.ZipFile(archive) as output:
        expected = sorted(f"{PRODUCT}/{entry}" for entry in [*paths, RECEIPT])
        bridge.require(output.namelist() == expected and output.testzip() is None, "Importer archive verification failed")
    with archive.with_suffix(".zip.sha256").open("x", encoding="ascii", newline="\n") as stream:
        stream.write(f"{bridge.sha_file(archive)}  {archive.name}\n")
    return archive


def build(output, usage=None):
    repo = Path(__file__).resolve().parents[1]
    bridge.require(sys.platform == "win32" and platform.machine().lower() in {"amd64", "x86_64"}
                   and sys.maxsize > 2**32, "Build the importer using 64-bit Python on Windows x64")
    bridge.require(sys.implementation.name == "cpython" and sys.version_info[:2] == (3, 13),
                   "Build with the pinned CPython 3.13 environment")
    bridge.require(not build_installer.git(repo, "status", "--porcelain=v1"), "Build from a clean committed checkout")
    commit = build_installer.git(repo, "rev-parse", "HEAD")
    source_epoch = int(build_installer.git(repo, "show", "-s", "--format=%ct", commit))

    local = content.plain(repo / "local").resolve()
    output = content.plain(Path(output).absolute()).resolve()
    bridge.require(output != local and output.is_relative_to(local), "Choose a fresh output directory under this checkout's ignored local directory")
    bridge.require(not output.exists(), "Output already exists; choose a fresh directory")
    usage = content.plain(Path(usage).absolute() if usage else repo / "docs/SH1DE_IMPORTER.md").resolve()
    bridge.require(usage.is_relative_to(repo / "docs") and usage.suffix == ".md" and usage.is_file(),
                   "Choose a committed Markdown usage guide under this checkout's docs directory")
    build_installer.git(repo, "ls-files", "--error-unmatch", usage.relative_to(repo).as_posix())
    versions = build_installer.pinned_versions(repo)

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".sh1de-release-", dir=output.parent) as temporary:
        work = Path(temporary)
        staging = work / "release"
        staging.mkdir()
        notices = {name: version for name, version in versions.items() if name not in EXCLUDED_PACKAGES}
        build_installer.collect_notices(work / "ThirdPartyNotices", notices)
        application_version = work / "application-version.txt"
        _application_version(application_version)
        environment = dict(os.environ, PYINSTALLER_CONFIG_DIR=str(work / "pyinstaller-cache"),
                           PYTHONHASHSEED="1", SOURCE_DATE_EPOCH=str(source_epoch))
        build_installer.freeze_windows(repo, work, staging, entry="sh1de_importer.py", name=PRODUCT,
                                       extra_args=("--version-file", str(application_version)), environment=environment)
        stage_release(staging, repo, usage, versions, commit, source_epoch)
        staging.rename(output)
    return output / ARCHIVE


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Fresh output directory under this checkout's ignored local directory")
    parser.add_argument("--usage", type=Path, help="Committed Markdown usage guide (default docs/SH1DE_IMPORTER.md)")
    options = parser.parse_args()
    print(build(options.out, options.usage))
