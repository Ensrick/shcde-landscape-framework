"""Qualify a private Linux build against current signed Ubuntu source indexes."""
import argparse
import json
import lzma
from pathlib import Path, PurePosixPath
import subprocess
import tarfile
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import urlopen

import sh1de_bridge as bridge


ARCHIVE = "https://archive.ubuntu.com/ubuntu"
POCKETS = {"jammy": ARCHIVE, "jammy-updates": ARCHIVE, "jammy-security": "https://security.ubuntu.com/ubuntu"}
KEYRING = "/usr/share/keyrings/ubuntu-archive-keyring.gpg"
RECEIPT = "SH1DEContentImporter/importer-build-receipt.json"


def checked_download(url, destination, maximum):
    with urlopen(url, timeout=20) as source:
        data = source.read(maximum + 1)
    bridge.require(len(data) <= maximum, f"Ubuntu metadata exceeds the byte limit: {url}")
    with destination.open("xb") as output:
        output.write(data)


def fields(lines):
    """Read one Debian control paragraph, including multiline checksum fields."""
    result = {}
    for line in lines:
        if line[0].isspace():
            result[field] += "\n" + line.strip()
        else:
            field, value = line.split(":", 1)
            bridge.require(field not in result, "Duplicate Ubuntu metadata field")
            result[field] = value.strip()
    return result


def checksums(value):
    result = {}
    for line in value.splitlines():
        if line:
            digest, size, name = line.split()
            bridge.require(name not in result, "Duplicate Ubuntu checksum entry")
            result[name] = {"sha256": digest, "size": int(size)}
    return result


def source_requests(receipt, refreshed):
    requests = {}
    for owner in receipt["dependencies"]["components"].values():
        if owner["kind"] == "ubuntu":
            binary, version = owner["name"], owner["version"]
            bridge.require(refreshed.get(binary) == version, f"Packaged Ubuntu owner was not refreshed at this version: {binary}")
            requests.setdefault((owner["source_package"], owner["source_version"]), []).append(binary)
    bridge.require(requests, "No Ubuntu dependency provenance found in the Linux archive")
    return requests


def signed_index(output, pocket, origin, requested):
    base = f"{origin}/dists/{pocket}"
    signature = output / f"{pocket}.InRelease"
    checked_download(base + "/InRelease", signature, 512 * 1024)
    signed = subprocess.run(["gpgv", "--keyring", KEYRING, "--output", "-", str(signature)],
                            check=True, capture_output=True, text=True, encoding="utf-8", timeout=20)
    release = fields(line for line in signed.stdout.splitlines() if line)
    bridge.require(release["Origin"] == "Ubuntu" and release["Suite"] == pocket and release["Codename"] == "jammy",
                   f"Unexpected signed Ubuntu archive identity: {pocket}")
    expected = checksums(release["SHA256"])["main/source/Sources.xz"]
    sources = output / f"{pocket}.Sources.xz"
    url = f"{base}/main/source/by-hash/SHA256/{expected['sha256']}"
    try:
        checked_download(url, sources, 8 * 1024**2)
    except HTTPError as error:
        if error.code != 404:
            raise
        checked_download(f"{base}/main/source/Sources.xz", sources, 8 * 1024**2)
    bridge.require(sources.stat().st_size == expected["size"] and bridge.sha_file(sources) == expected["sha256"],
                   f"Ubuntu Sources index differs from signed {pocket} metadata")
    matches = {}
    with lzma.open(sources, "rt", encoding="utf-8") as file:
        maximum = 64 * 1024**2
        text = file.read(maximum + 1)
    bridge.require(len(text) <= maximum, f"Ubuntu Sources index is too large: {pocket}")
    for stanza in text.split("\n\n"):
        if stanza:
            row = fields(stanza.splitlines())
            key = (row["Package"], row["Version"])
            if key in requested:
                bridge.require(key not in matches, f"Duplicate signed Ubuntu source record: {key}")
                matches[key] = row
    return matches


def verify_sources(archive, apt_versions, output):
    with tarfile.open(archive, "r:gz") as package:
        receipt = json.load(package.extractfile(RECEIPT))
    entries = [line.split("\t") for line in apt_versions.read_text(encoding="utf-8").splitlines()]
    refreshed = dict(entries)
    bridge.require(len(refreshed) == len(entries), "Duplicate refreshed Ubuntu package identity")
    requested = source_requests(receipt, refreshed)
    output.mkdir()
    records = {}
    for pocket, origin in POCKETS.items():
        for key, row in signed_index(output, pocket, origin, requested).items():
            directory = bridge.relative_path(row["Directory"])
            bridge.require(directory.parts[:2] == ("pool", "main"), "Unexpected Ubuntu source pool")
            parts = checksums(row["Checksums-Sha256"])
            if key in records:
                bridge.require(records[key]["checksums"] == parts, f"Signed Ubuntu indexes disagree on source {key}")
                continue
            name, = [filename for filename in parts if filename.endswith(".dsc")]
            bridge.require(PurePosixPath(name).name == name, "Unexpected Ubuntu source descriptor name")
            dsc = output / name
            url = f"{origin}/{directory.as_posix()}/{quote(name)}"
            checked_download(url, dsc, 256 * 1024)
            bridge.require(dsc.stat().st_size == parts[name]["size"] and bridge.sha_file(dsc) == parts[name]["sha256"],
                           f"Ubuntu descriptor differs from the signed source index: {name}")
            records[key] = {"package": key[0], "version": key[1], "binary_packages": sorted(requested[key]),
                            "signed_pocket": pocket, "directory_url": f"{origin}/{directory.as_posix()}/",
                            "checksums": parts}
    missing = sorted(requested.keys() - records.keys())
    bridge.require(not missing, f"Refreshed Ubuntu source is absent from official signed indexes: {missing}")
    bridge.write_json(output / "source-audit.json", {
        "schema": 1, "archive_sha256": bridge.sha_file(archive), "source_commit": receipt["source_commit"],
        "refreshed_packages": refreshed, "ubuntu_sources": [records[key] for key in sorted(records)],
        "source_tarballs_included": False,
    })


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("apt_versions", type=Path)
    parser.add_argument("output", type=Path)
    arguments = parser.parse_args()
    verify_sources(arguments.archive, arguments.apt_versions, arguments.output)
