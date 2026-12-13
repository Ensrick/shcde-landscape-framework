"""Package a code-only Windows installer from a clean committed checkout.

Run inside the isolated environment pinned by installer-requirements.txt. The
only input from the game build is an allowlisted, hash-verified framework stage.
No game installation or local graphics directory is passed to PyInstaller.
"""
from __future__ import annotations
import argparse
import importlib.metadata as metadata
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import local_installer as installer


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def pinned_versions(repo):
    versions = {}
    for filename in ("import-requirements.txt", "installer-requirements.txt"):
        for requirement in (repo / "tools" / filename).read_text().splitlines():
            if not requirement or requirement.startswith("-r "):
                continue
            name, expected = requirement.split("==")
            installer.bridge.require(metadata.version(name) == expected, f"Expected {name} {expected}")
            versions[name] = expected
    return versions


def collect_notices(notices, versions):
    notices.mkdir()
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    installer.bridge.require(python_license.is_file(), "Python redistributable license is missing")
    shutil.copy2(python_license, notices / "Python-LICENSE.txt")
    installer.bridge.require("Scriptics Corporation" in python_license.read_text(encoding="utf-8"),
                             "Python license must include the Tcl redistribution terms")
    toolkit = "tk8.6"
    terms = Path(sys.base_prefix) / "tcl" / toolkit / "license.terms"
    installer.bridge.require(terms.is_file(), f"Missing {toolkit} redistribution terms")
    shutil.copy2(terms, notices / (toolkit + "-license.terms"))
    for name in versions:
        distribution = metadata.distribution(name)
        for entry in distribution.files or []:
            if ".dist-info/" in entry.as_posix() and any(p.casefold().startswith(("license", "copying", "notice")) for p in entry.parts):
                source = Path(distribution.locate_file(entry))
                if source.is_file():
                    destination = notices / name / Path(*entry.parts[1:])
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source, destination)
    installer.bridge.write_json(notices / "versions.json", {"python": sys.version, "packages": versions})


def freeze_windows(repo, work, output, *, entry, name, extra_data=(), extra_args=(), environment=None):
    data = (*extra_data, str(work / "ThirdPartyNotices") + ";ThirdPartyNotices")
    args = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onedir", "--windowed",
            "--name", name, "--distpath", str(output), "--workpath", str(work / "work"),
            "--specpath", str(work), "--paths", str(repo / "tools"), "--collect-all", "UnityPy",
            "--collect-data", "archspec",
            "--exclude-module", "fmod_toolkit", "--exclude-module", "pyfmodex",
            "--runtime-hook", str(repo / "tools/installer_runtime_hook.py"), *extra_args]
    for item in data:
        args.extend(("--add-data", item))
    args.append(str(repo / "tools" / entry))
    subprocess.run(args, check=True, env=environment)


def build(package, output):
    bridge = installer.bridge
    repo = Path(__file__).resolve().parents[1]
    bridge.require(sys.platform == "win32", "Build the Windows installer on Windows")
    bridge.require(not git(repo, "status", "--porcelain=v1"), "Build from a clean committed checkout")
    commit = git(repo, "rev-parse", "HEAD")
    output = output.resolve()
    package = package.resolve()
    bridge.require(not output.exists(), "Output already exists; choose a fresh directory")
    bridge.require(output.is_relative_to(repo / "local"), "Installer build output must be under this checkout's ignored local directory")
    versions = pinned_versions(repo)
    receipt = bridge.read_json(package / "build-receipt.json")
    bridge.require(receipt["source_commit"] == commit, "Framework package must be built from this same source commit")
    allowed = {"LICENSE", "NOTICE", "README.txt", "build-receipt.json"} | {
        "BepInEx/plugins/LandscapeFramework/" + name for name in installer.FRAMEWORK_FILES}
    actual = {p.relative_to(package).as_posix() for p in package.rglob("*") if p.is_file()}
    bridge.require(actual == allowed and not any(p.is_symlink() for p in package.rglob("*")), "Unexpected framework package files")
    for entry in receipt["files"]:
        bridge.require(entry["path"] in allowed and bridge.sha_file(bridge.within(package, entry["path"])) == entry["sha256"], "Framework build receipt mismatch")
    output.mkdir(parents=True)
    # The staging input is explicitly bounded: own code build + third-party notices.
    with tempfile.TemporaryDirectory(prefix="installer-", dir=repo / "local") as temporary:
        work = Path(temporary)
        collect_notices(work / "ThirdPartyNotices", versions)
        freeze_windows(repo, work, output, entry="landscape_installer.py", name="LandscapeFrameworkInstaller",
                       extra_data=(str(package) + ";framework",))
    built = output / "LandscapeFrameworkInstaller"
    shutil.copy2(repo / "tools/Install-LandscapeFramework.ps1", output / "Install-LandscapeFramework.ps1")
    bridge.require(not any(p.suffix.casefold() in {".assets", ".ress", ".unity3d", ".xaml", ".png"} for p in built.rglob("*") if p.is_file()),
                   "Unexpected graphics/container data in code-only installer")
    files = [{"path": p.relative_to(output).as_posix(), "sha256": bridge.sha_file(p)}
             for p in sorted([p for p in built.rglob("*") if p.is_file()] + [output / "Install-LandscapeFramework.ps1"])]
    bridge.write_json(output / "installer-build-receipt.json", {"schema": 1, "source_commit": commit,
        "python": sys.version, "packages": versions, "files": files, "game_assets_included": False,
        "installed": False, "game_launched": False, "placement_ready": False,
        "source_media_import": True, "campaign_playable": False, "appearance_selectors": False,
        "unattended_setup": True, "gui_imported_for_headless": False,
        "apishared_bundled": False})
    shutil.copy2(repo / "docs/LOCAL_INSTALLER.md", output / "README.md")
    shutil.copy2(repo / "docs/MIXED_EDITOR.md", output / "MIXED_EDITOR.md")
    shutil.copy2(repo / "docs/DEPENDENCIES.md", output / "DEPENDENCIES.md")
    shutil.copy2(repo / "docs/SH1_COMPATIBILITY.md", output / "SH1_COMPATIBILITY.md")
    print(f"Code-only installer built: {built / 'LandscapeFrameworkInstaller.exe'}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--framework-package", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    build(args.framework_package, args.out)
