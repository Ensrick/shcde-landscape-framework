"""Opt-in installation of the separately downloaded, pinned APIShared release."""
from pathlib import Path
import hashlib
import shutil
import tempfile
import zipfile

import local_installer as installer

APISHARED_SHA256 = "a83714eb5ffaf24b6042cae4c972f0037c11169fdf25d3a1fe912e0d08c53097"
APISHARED_DLL_SHA256 = "2797b06042b0634ccc97ee5d2175c96944f95edfa1924d764776d9a6bde14758"
PREFIX = "BepInEx/plugins/APIShared_Serp/"


def install_apishared(archive, shc, report=print):
    installer.validate_installation(shc, "shcde")
    installer.bridge.require(not installer.game_running(), "Close both games before installing APIShared")
    installer.bridge.require(installer.bridge.sha_file(archive) == APISHARED_SHA256,
        "APIShared archive hash differs from the supported official 0.9.2 release; nothing was installed")
    target = installer.plain_child(shc.resolve(), "BepInEx/plugins/APIShared_Serp")
    with zipfile.ZipFile(archive) as package:
        entries = [entry for entry in package.infolist() if entry.filename.startswith(PREFIX) and not entry.is_dir()]
        names = [entry.filename[len(PREFIX):] for entry in entries]
        installer.bridge.require(len(names) == len(set(names)) and len(names) == 16, "Unexpected APIShared release payload")
        for name in names:
            installer.bridge.relative_path(name)
        expected = {name: hashlib.sha256(package.read(PREFIX + name)).hexdigest() for name in names}
        installer.bridge.require(expected["APIShared.dll"] == APISHARED_DLL_SHA256, "APIShared DLL hash mismatch")
        if target.exists():
            actual = {p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()}
            installer.bridge.require(actual == set(expected), "Existing APIShared differs; automatic replacement refused")
            for name, digest in expected.items():
                installer.bridge.require(installer.bridge.sha_file(installer.plain_child(target, name)) == digest,
                    "Existing APIShared differs; automatic replacement refused: " + name)
            report("APIShared 0.9.2 already matches the complete official plugin.")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=".lf-dependency-", dir=target.parent) as temporary:
                staging = Path(temporary) / "APIShared_Serp"
                staging.mkdir()
                for name in names:
                    path = installer.plain_child(staging, name)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with package.open(PREFIX + name) as source, path.open("xb") as output:
                        shutil.copyfileobj(source, output)
                    installer.bridge.require(installer.bridge.sha_file(path) == expected[name], "APIShared staging hash mismatch")
                installer.bridge.require(not installer.game_running(), "Close both games before installing APIShared")
                installer.bridge.require(not target.exists(), "APIShared appeared during setup; installation stopped")
                staging.rename(target)
            report("Installed the complete official APIShared 0.9.2 plugin (16 files).")
    return {"target": str(target), "archive_sha256": APISHARED_SHA256,
            "version": "0.9.2", "files": [{"path": name, "sha256": digest} for name, digest in sorted(expected.items())]}
