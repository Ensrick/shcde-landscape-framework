"""Exercise actual Git objects, including forced additions and historical leaks."""

from pathlib import Path
import subprocess
import tempfile
import unittest

from tools.check_repository import check_repository, content_error, path_error


class FormatPolicyTests(unittest.TestCase):
    def test_source_and_ui_source_are_allowed(self):
        for path in ("README.md", "src/Plugin.cs", "src/UI/Picker.xaml", "config/pack.json"):
            with self.subTest(path=path):
                self.assertIsNone(path_error(path))

    def test_art_archives_binaries_and_local_files_are_rejected(self):
        for path in (
            "src/texture.png", "src/texture.dds", "src/icon.svg", "src/mod.map",
            "src/pack.zip", "src/mod.dll", "src/model.blend", "textures/notes.md",
            "src/Textures/notes.json", "local/pack.json", "config/settings.local.json",
            "config/../src/Plugin.cs", "vendor/copied.cs",
        ):
            with self.subTest(path=path):
                self.assertIsNotNone(path_error(path))

    def test_disguised_binary_lfs_and_oversized_content_are_rejected(self):
        for data in (
            b"PNG\x00image", b"\xff\xfe", b"x" * (1024 * 1024 + 1),
            b"version https://git-lfs.github.com/spec/v1\noid sha256:abc\nsize 12\n",
        ):
            with self.subTest(prefix=data[:16]):
                self.assertIsNotNone(content_error(data))


class GitObjectTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.git("init", "--initial-branch=main")
        self.git("config", "user.name", "Policy fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.git("config", "commit.gpgsign", "false")
        self.git("config", "core.hooksPath", str(self.root / "no-hooks"))

    def git(self, *args):
        return subprocess.run(
            ["git", "-C", str(self.root), *args], check=True,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        ).stdout

    def stage(self, path, data):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        self.git("add", "-f", "--", path)

    def test_clean_source_passes(self):
        self.stage("src/Plugin.cs", b"// original source\n")
        self.git("commit", "-m", "source fixture")
        self.assertEqual([], check_repository(self.root, history=True))

    def test_forced_texture_addition_fails(self):
        self.stage("src/texture.png", b"synthetic image stand-in\n")
        self.assertTrue(any("texture.png" in error for error in check_repository(self.root)))

    def test_checks_staged_bytes_instead_of_clean_worktree(self):
        self.stage("src/Plugin.cs", b"hidden\x00binary")
        (self.root / "src/Plugin.cs").write_text("// clean worktree\n", encoding="utf-8")
        self.assertTrue(any("binary" in error for error in check_repository(self.root)))

    def test_deleted_historical_texture_still_fails(self):
        self.stage("src/texture.png", b"synthetic image stand-in\n")
        self.git("commit", "-m", "bad historical fixture")
        self.git("rm", "--", "src/texture.png")
        self.stage("README.md", b"source only now\n")
        self.git("commit", "-m", "remove historical fixture")
        self.assertEqual([], check_repository(self.root))
        self.assertTrue(any("texture.png" in error for error in check_repository(self.root, True)))

    def test_symlink_git_mode_is_rejected_even_with_source_extension(self):
        self.stage("src/Plugin.cs", b"// source\n")
        oid = self.git("rev-parse", ":src/Plugin.cs").decode().strip()
        self.git("update-index", "--add", "--cacheinfo", f"120000,{oid},src/link.cs")
        self.assertTrue(any("symlinks" in error for error in check_repository(self.root)))


if __name__ == "__main__":
    unittest.main()
