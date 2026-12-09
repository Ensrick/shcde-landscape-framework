"""Resolve the exact native payloads collected by the Linux importer freezer."""
from __future__ import annotations

import ast
import base64
from collections import defaultdict
import importlib.metadata as metadata
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import sysconfig
from urllib.parse import quote

import sh1de_bridge as bridge


TOOLKIT_DATA = ("_internal/_tcl_data/", "_internal/_tk_data/", "_internal/tcl8/")
NOTICE_ROOT = "_internal/ThirdPartyNotices/"
COPYRIGHT_ROOT = Path("/usr/share/doc")
COMMON_ROOT = Path("/usr/share/common-licenses")
PACKAGE_NAME = re.compile(r"[a-z0-9][a-z0-9+.-]+")
VERSION = re.compile(r"[0-9][a-zA-Z0-9.+:~\-]*")
COMMON_LICENSE = re.compile(r"/usr/share/common-licenses/([A-Za-z0-9][A-Za-z0-9.+-]*)")


def _collected_sources(toc):
    # COLLECT-00.toc in the pinned PyInstaller version stores final destination,
    # original source and type. The raw TOC contains private paths and stays local.
    with toc.open("rb") as stream:
        raw = stream.read(2 * 1024**2 + 1)
    bridge.require(len(raw) <= 2 * 1024**2, "PyInstaller collection table is too large")
    (entries,) = ast.literal_eval(raw.decode("utf-8"))
    sources = {}
    for name, original, kind in entries:
        path = "_internal/" + bridge.relative_path(name).as_posix()
        if kind in {"BINARY", "EXTENSION"} or (kind == "DATA" and path.startswith(TOOLKIT_DATA)):
            source = Path(original)
            bridge.require(path not in sources and source.is_absolute() and source.is_file(),
                           f"Invalid or duplicate original in PyInstaller collection table: {path}")
            sources[path] = source
    return sources


def _staged_dependencies(payload, executable):
    observed = set()
    for file in payload.rglob("*"):
        if file.is_symlink() or not file.is_file():
            continue
        path = file.relative_to(payload).as_posix()
        with file.open("rb") as stream:
            native = stream.read(4) == b"\x7fELF"
        if path != executable and (native or path.startswith(TOOLKIT_DATA)):
            observed.add(path)
    return observed


def _wheel_files(versions, originals):
    wheel_files = {}
    for name, version in versions.items():
        distribution = metadata.distribution(name)
        bridge.require(distribution.version == version, f"Unexpected frozen dependency version: {name}")
        for entry in distribution.files or ():
            location = Path(distribution.locate_file(entry)).resolve()
            if location in originals:
                bridge.require(location not in wheel_files and entry.hash is not None and entry.hash.mode == "sha256",
                               f"Missing or ambiguous wheel RECORD ownership: {name}/{entry.name}")
                wheel_files[location] = (name, entry.hash.value)
    return wheel_files


def _dpkg(*args):
    return subprocess.run(["dpkg-query", *args], capture_output=True, text=True, encoding="utf-8",
                          env=dict(os.environ, LC_ALL="C.UTF-8"), timeout=30)


def _dpkg_paths(source):
    resolved = source.resolve(strict=True)
    aliases = {source, resolved}
    # dpkg records lexical installation paths, which can differ on merged-/usr.
    for path in (source, resolved):
        name = str(path)
        if name.startswith(("/lib/", "/usr/lib/")):
            alias = Path(name[4:] if name.startswith("/usr/") else "/usr" + name)
            if alias.resolve() == resolved:
                aliases.add(alias)
    return aliases


def _ubuntu_components(originals):
    if not originals:
        return {}, {}
    aliases = {source: _dpkg_paths(source) for source in originals}
    paths = set().union(*aliases.values())
    result = _dpkg("--search", "--", *map(str, sorted(paths)))
    owners = defaultdict(set)
    for line in result.stdout.splitlines():
        packages, marker, path = line.partition(": ")
        if marker and Path(path) in paths:
            owners[Path(path)].update(packages.split(", "))
    by_file = {}
    for source, path in originals.items():
        matches = set().union(*(owners[alias] for alias in aliases[source]))
        bridge.require(len(matches) == 1, f"Expected one Ubuntu package owner for {path}; found {len(matches)}")
        by_file[source] = matches.pop()

    fmt = "${binary:Package}\\t${Version}\\t${Architecture}\\t${source:Package}\\t${source:Version}\\t${db:Status-Status}\\n"
    result = _dpkg("--show", "--showformat=" + fmt, "--", *sorted(set(by_file.values())))
    bridge.require(result.returncode == 0, "Cannot read the owning Ubuntu package versions")
    components = {}
    for row in result.stdout.splitlines():
        name, version, arch, source_name, source_version, status = row.split("\t")
        bare = name.partition(":")[0]
        bridge.require(name in by_file.values() and name not in components and status == "installed"
                       and PACKAGE_NAME.fullmatch(bare) and PACKAGE_NAME.fullmatch(source_name)
                       and VERSION.fullmatch(version) and VERSION.fullmatch(source_version)
                       and arch in {"amd64", "all"} and name in {bare, f"{bare}:{arch}"},
                       "Invalid Ubuntu binary/source package identity")
        components[name] = {"kind": "ubuntu", "name": name, "version": version, "architecture": arch,
                            "source_package": source_name, "source_version": source_version,
                            "source_url": f"https://launchpad.net/ubuntu/+source/{source_name}/{quote(source_version, safe='')}"}
    bridge.require(set(components) == set(by_file.values()), "Incomplete Ubuntu package identities")
    return by_file, components


def _ubuntu_notices(notices, components, copyright_root, common_root):
    for name, component in sorted(components.items()):
        bare = name.partition(":")[0]
        original = copyright_root / bare / "copyright"
        bridge.require(original.is_file() and original.resolve().is_relative_to(copyright_root.resolve()),
                       f"Missing installed Ubuntu copyright for {name}")
        raw = original.read_bytes()
        bridge.require(raw, f"Empty installed Ubuntu copyright for {name}")
        relative = f"Ubuntu/{bare}/copyright.txt"
        destination = notices / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(raw)
        links = [NOTICE_ROOT + relative]
        licenses = {match.rstrip(".") for match in COMMON_LICENSE.findall(raw.decode("utf-8", errors="replace"))}
        for license_name in sorted(licenses):
            original = common_root / license_name
            bridge.require(original.is_file() and original.stat().st_size > 0
                           and original.resolve().is_relative_to(common_root.resolve()),
                           f"Missing Ubuntu common license {license_name} referenced by {name}")
            relative = f"Ubuntu/common-licenses/{license_name}"
            destination = notices / relative
            if not destination.exists():
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(original, destination)
            links.append(NOTICE_ROOT + relative)
        component["notices"] = links


def collect(payload, toc, versions, executable, *, copyright_root=COPYRIGHT_ROOT, common_root=COMMON_ROOT):
    """Return public, path-free provenance for native files and Tcl/Tk payloads."""
    notices = payload / NOTICE_ROOT
    originals = _collected_sources(toc)
    observed = _staged_dependencies(payload, executable)
    bridge.require(set(originals) == observed,
                   "Frozen dependencies and PyInstaller sources differ: " + ", ".join(sorted(observed ^ originals.keys())))
    canonical = {path: original.resolve(strict=True) for path, original in originals.items()}
    wheels = _wheel_files(versions, set(canonical.values()))
    python_library = (Path(sysconfig.get_config_var("LIBDIR")) / sysconfig.get_config_var("LDLIBRARY")).resolve()
    python_extensions = Path(sysconfig.get_config_var("DESTSHARED")).resolve()
    python_version = ".".join(map(str, sys.version_info[:3]))
    components = {
        "cpython": {"kind": "cpython", "version": python_version,
                    "source_url": f"https://github.com/python/cpython/tree/v{python_version}",
                    "notices": [NOTICE_ROOT + "Python-LICENSE.txt"]},
        "pyinstaller": {"kind": "wheel", "name": "PyInstaller", "version": versions["PyInstaller"],
                        "source_url": f"https://pypi.org/project/PyInstaller/{versions['PyInstaller']}/#files",
                        "notices": [NOTICE_ROOT + "PyInstaller/licenses/COPYING.txt"]},
    }
    files = {executable: {"component": "pyinstaller"}, "_internal/base_library.zip": {"component": "cpython"}}
    system = {}
    for path, source in sorted(canonical.items()):
        digest = bridge.sha_file(source)
        record = {"source_sha256": digest}
        if source in wheels:
            name, wheel_hash = wheels[source]
            encoded = base64.urlsafe_b64encode(bytes.fromhex(digest)).rstrip(b"=").decode("ascii")
            bridge.require(encoded == wheel_hash, f"Frozen dependency differs from its wheel RECORD: {path}")
            key = f"wheel/{name}"
            if key not in components:
                license_paths = sorted(item.relative_to(payload).as_posix() for item in (notices / name).rglob("*")
                                       if item.is_file() and item.stat().st_size > 0)
                bridge.require(license_paths, f"Missing redistributed wheel notices for {name}")
                components[key] = {"kind": "wheel", "name": name, "version": versions[name],
                                   "source_url": f"https://pypi.org/project/{name}/{versions[name]}/#files",
                                   "notices": license_paths}
            record["component"] = key
        elif source == python_library or source.parent == python_extensions:
            record["component"] = "cpython"
        else:
            system[originals[path]] = path
        files[path] = record

    owners, ubuntu = _ubuntu_components(system)
    _ubuntu_notices(notices, ubuntu, copyright_root, common_root)
    components.update((f"ubuntu/{name}", component) for name, component in ubuntu.items())
    for path, original in originals.items():
        if original in owners:
            files[path]["component"] = f"ubuntu/{owners[original]}"
    return {"schema": 1, "components": components, "files": files}


def verify(provenance, package_files):
    """Bind dependency origins and notices to the immutable package inventory."""
    for path, record in provenance["files"].items():
        bridge.require(path in package_files and record["component"] in provenance["components"],
                       f"Missing frozen dependency or its provenance: {path}")
        if "source_sha256" in record:
            bridge.require(package_files[path] == record["source_sha256"], f"Frozen dependency bytes changed: {path}")
    for component in provenance["components"].values():
        for path in component["notices"]:
            bridge.require(path in package_files, f"Missing packaged dependency notice: {path}")
