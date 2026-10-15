"""Reject non-source Git objects before pushing; use --history to include old trees.

Reads staged/committed blobs, not potentially different working-tree files.
This format gate complements content review; it cannot identify all encoded art
or secrets hidden in otherwise permitted text.
"""

from __future__ import annotations

import argparse
from functools import lru_cache
from pathlib import Path, PurePosixPath
import subprocess
import sys


MAX_BYTES = 1024 * 1024
ROOT_FILES = frozenset({
    "README.md", "LICENSE", "NOTICE", "CONTRIBUTING.md", "AGENTS.md",
    ".gitignore", ".gitattributes", ".editorconfig", ".gitlab-ci.yml",
    "global.json",
})
SOURCE_ROOTS = frozenset({"src", "config", "tools", "tests"})
SOURCE_SUFFIXES = frozenset({
    ".cs", ".csproj", ".sln", ".slnx", ".props", ".targets", ".py", ".ps1",
    ".sh", ".json", ".toml", ".xml", ".xaml", ".txt", ".md", ".cfg", ".ini",
})
LOCAL_PARTS = frozenset({
    "local", "private", "art", "assets", "assets_src", "textures", "sprites",
    "bundles", "dist", "build", "bin", "obj", "vendor", "deps", "packages",
    "node_modules", ".venv", "__pycache__", ".pytest_cache", ".vs", ".idea",
    ".vscode", ".git",
})


def path_error(path: str) -> str | None:
    parts = PurePosixPath(path).parts
    if not parts or path.startswith("/") or "\\" in path or ":" in path:
        return "invalid repository-relative path"
    if any(part in {".", ".."} for part in path.split("/")):
        return "path traversal is forbidden"
    if any(ord(char) < 32 for char in path):
        return "control characters in path"
    if any(part.casefold() in LOCAL_PARTS for part in parts):
        return "local, artwork or generated-output directory"
    if ".local." in parts[-1].casefold() or parts[-1].casefold().startswith(".env"):
        return "machine-local configuration"
    if path in ROOT_FILES or path == ".githooks/pre-push":
        return None
    suffix = PurePosixPath(path).suffix.casefold()
    if parts[0] == "docs" and suffix in {".md", ".json"}:
        return None
    if parts[0] in SOURCE_ROOTS and suffix in SOURCE_SUFFIXES:
        return None
    if path.startswith(".github/workflows/") and suffix in {".yml", ".yaml"}:
        return None
    if path.startswith(".github/") and suffix == ".md":
        return None
    return "not an approved source/documentation path and format"


def content_error(data: bytes) -> str | None:
    if len(data) > MAX_BYTES:
        return "exceeds the 1 MiB source-file limit"
    try:
        value = data.decode("utf-8")
    except UnicodeDecodeError:
        return "binary or non-UTF-8 content"
    if any(ord(char) < 32 and char not in "\t\n\r" for char in value):
        return "binary/control content"
    if value.lstrip("\ufeff").startswith("version https://git-lfs.github.com/spec/v1"):
        return "Git LFS pointers are forbidden in the code-only repository"
    return None


def git(root: Path, *args: str) -> bytes:
    return subprocess.run(
        ["git", "-C", str(root), *args], check=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    ).stdout


def check_repository(root: Path, history: bool = False) -> list[str]:
    entries: set[tuple[str, str, str]] = set()
    errors: list[str] = []
    for record in git(root, "ls-files", "--stage", "-z").split(b"\0"):
        if not record:
            continue
        header, raw_path = record.split(b"\t", 1)
        mode, oid, stage = header.decode("ascii").split()
        path = raw_path.decode("utf-8")
        if stage != "0":
            errors.append(f"{path}: unresolved merge entry")
        entries.add((mode, oid, path))

    if history:
        # All reachable branches and tags matter, including deleted old artwork.
        for commit in git(root, "rev-list", "--all").decode("ascii").splitlines():
            for record in git(root, "ls-tree", "-rz", "--full-tree", commit).split(b"\0"):
                if not record:
                    continue
                header, raw_path = record.split(b"\t", 1)
                mode, _kind, oid = header.decode("ascii").split()
                entries.add((mode, oid, raw_path.decode("utf-8")))

    @lru_cache(maxsize=1024)
    def blob_error(oid: str) -> str | None:
        size = int(git(root, "cat-file", "-s", oid))
        if size > MAX_BYTES:
            return "exceeds the 1 MiB source-file limit"
        return content_error(git(root, "cat-file", "blob", oid))

    for mode, oid, path in sorted(entries):
        if mode not in {"100644", "100755"}:
            reason = "symlinks and submodules are forbidden"
        else:
            reason = path_error(path) or blob_error(oid)
        if reason:
            errors.append(f"{path} [{oid[:12]}]: {reason}")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", action="store_true", help="also inspect all reachable commits")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    try:
        errors = check_repository(root, args.history)
    except (subprocess.CalledProcessError, UnicodeError, ValueError) as error:
        print(f"Repository check could not complete: {error}", file=sys.stderr)
        return 1
    if errors:
        print("Repository policy failed:\n" + "\n".join(errors), file=sys.stderr)
        return 1
    scope = "index and reachable history" if args.history else "index"
    print(f"Repository policy passed ({scope}; source/documentation only).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
