"""Installer contracts use original text fixtures, never game binaries or art."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import local_installer as installer


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def game(root, kind):
    appid, executable = installer.APPS[kind]
    path = root / "steamapps/common" / kind
    path.mkdir(parents=True)
    (path / executable).write_text("synthetic executable stand-in")
    data = path / installer.bridge.DATA_DIRS[kind]
    data.mkdir()
    for filename in ("resources.assets", "globalgamemanagers"):
        (data / filename).write_text("synthetic installation marker")
    (root / f"steamapps/appmanifest_{appid}.acf").write_text(
        f'"AppState" {{ "appid" "{appid}" "installdir" "{kind}" "StateFlags" "4" "LastOwner" "DO NOT COPY" }}')
    return path


def source(name, kind="Sprite", key=None, container="resources.assets"):
    return {"key": key or name, "container": container, "path_id": "1", "type": kind,
            "name": name, "exporter": installer.bridge.EXPORTERS.get(kind)}


def catalog():
    rows = [source("tile_land_macros 1"), source("oak"), source("logo1", "Texture2D"),
            source("logo1", "Texture2D", key="other-logo", container="sharedassets1.assets")]
    for name in ("UI-MasterAtlas", "UI-CandleAtlas"):
        rows.append(source(name, "Texture2D", key="texture-" + name))
    for name in ("UI-MasterAtlas", "UI-CandleAtlas", "HUD_Main"):
        rows.append(dict(source(name, "MonoBehaviour", key="xaml-" + name), exporter="noesis-xaml"))
    return {"game": "sh1de", "source_fingerprint": "fixture", "objects": rows}


def library(root, sh1):
    (root / "pack").mkdir(parents=True)
    (root / "pack/fixture.png").write_text("original synthetic graphic stand-in")
    write(root / "pack/pack.json", {"schema": 1, "pack_id": installer.PROVIDER, "source_game": "sh1de", "source_fingerprint": "fixture",
        "assets": [{"id": "sh1de:resource-v1/sprite/fixture", "path": "fixture.png", "sha256": installer.bridge.sha_file(root / "pack/fixture.png")}]})
    (root / "Editor/European/Imported").mkdir(parents=True)
    (root / "Editor/European/Imported/fixture.xaml").write_text("original synthetic dictionary stand-in")
    write(root / "Editor/European/Imported/pack.json", {"schema": 1, "pack_id": "fixture:gui", "assets": [
        {"id": "fixture:dictionary", "path": "fixture.xaml", "sha256": installer.bridge.sha_file(root / "Editor/European/Imported/fixture.xaml")}]})
    write(root / "library.json", {"schema": 1, "provider": installer.PROVIDER, "source_game": "sh1de", "source_fingerprint": "fixture",
        "pack": "pack", "pack_manifest_sha256": installer.bridge.sha_file(root / "pack/pack.json"), "editor_pack": "Editor/European",
        "installations": {"sh1de": {"root": str(sh1)}}})
    return root


class InstallerTests(unittest.TestCase):
    def test_vdf_escapes_nested_and_rejects_ambiguity(self):
        self.assertEqual(installer.vdf(' // comment\n"libraryfolders" {"0" {"path" "C:\\\\Steam"}}'),
                         {"libraryfolders": {"0": {"path": "C:\\Steam"}}})
        for text in ('"a" {', '"a" "b" }', '"a" "b" "a" "c"', '"a" run.exe'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                installer.vdf(text)

    def test_both_steam_installations_detected_but_never_claim_ownership(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1, shc = game(root, "sh1de"), game(root, "shcde")
            found = installer.discover_installs([root])
            self.assertEqual(found, {"sh1de": [str(sh1)], "shcde": [str(shc)]})
            evidence = installer.validate_installation(sh1, "sh1de")
            self.assertNotIn("DO NOT COPY", json.dumps(evidence))
            self.assertNotIn("ownership_verified", evidence)
            manifest = root / "steamapps/appmanifest_2140020.acf"
            manifest.write_text(manifest.read_text().replace('"StateFlags" "4"', '"StateFlags" "6"'))
            with self.assertRaisesRegex(ValueError, "Finish"):
                installer.validate_installation(sh1, "sh1de")
            self.assertEqual(installer.discover_installs([root])["sh1de"], [])

    def test_stable_ids_ignore_unity_path_id_and_distinguish_same_names(self):
        row = source("logo1", "Texture2D")
        self.assertEqual(installer.resource_id(row), installer.resource_id(dict(row, path_id="987654", key="changed-locator")))
        self.assertNotEqual(installer.resource_id(row), installer.resource_id(dict(row, container="sharedassets1.assets")))
        self.assertNotEqual(installer.resource_id(row), installer.resource_id(dict(row, name="Logo1")))

    def test_invalid_secondary_library_list_keeps_primary_detection(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1 = game(root, "sh1de")
            (root / "steamapps/libraryfolders.vdf").write_text('"libraryfolders" { incomplete')
            self.assertEqual(installer.discover_installs([root])["sh1de"], [str(sh1)])

    def test_profiles_and_dependent_mod_requirements(self):
        cat = catalog()
        self.assertEqual(len(installer.library_recipe(cat)["assets"]), 6)
        self.assertEqual(len(installer.library_recipe(cat, "all")["assets"]), 9)
        oak = installer.resource_id(cat["objects"][1])
        required = {"schema": 1, "provider": installer.PROVIDER, "assets": [oak]}
        result = installer.library_recipe(cat, "required", required)
        self.assertIn(oak, [a["id"] for a in result["assets"]])
        self.assertEqual(len(result["assets"]), 6)
        previous = installer.resource_id(cat["objects"][2])
        expanded = installer.library_recipe(cat, "required", required, {previous})
        self.assertIn(previous, [a["id"] for a in expanded["assets"]])
        with self.assertRaisesRegex(ValueError, "disappeared"):
            installer.library_recipe(cat, "european", previous_ids={"fixture:old-resource"})
        required["assets"] = ["fixture:missing"]
        with self.assertRaisesRegex(ValueError, "unavailable"):
            installer.library_recipe(cat, "required", required)
        cat["objects"].append(dict(cat["objects"][0], key="second", path_id="2"))
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            installer.library_recipe(cat, "all")

    def test_reject_library_in_either_game(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            installations = {name: {"root": str(root / name)} for name in installer.APPS}
            for name in installer.APPS:
                with self.assertRaises(ValueError):
                    installer.separate_output(root / name / "content", installations)
            with self.assertRaises(ValueError):
                installer.separate_output(root, installations)
            self.assertEqual(installer.separate_output(root / "cache", installations), root / "cache")

    def test_fresh_install_receipt_and_removal_preserve_library_and_other_plugins(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1, shc = game(root, "sh1de"), game(root, "shcde")
            content = library(root / "store/revisions/fixture", sh1)
            installer.select_revision(root / "store", content)
            payload = root / "package/BepInEx/plugins/LandscapeFramework"
            payload.mkdir(parents=True)
            for filename in installer.FRAMEWORK_FILES:
                (payload / filename).write_text("synthetic framework payload " + filename)
            write(root / "package/build-receipt.json", {"schema": 1, "source_commit": "fixture-commit", "installed": False, "dependencies": [],
                "files": [{"path": p.relative_to(root / "package").as_posix(), "sha256": installer.bridge.sha_file(p)} for p in payload.iterdir()]})
            (shc / "BepInEx/plugins/AnotherMod").mkdir(parents=True)
            other = shc / "BepInEx/plugins/AnotherMod/keep.txt"
            other.write_text("untouched mod")
            with patch.object(installer, "game_running", return_value=True), self.assertRaisesRegex(ValueError, "Close"):
                installer.install_framework(shc, content, root / "package")
            with patch.object(installer, "game_running", return_value=False):
                target = installer.install_framework(shc, content, root / "package")
                pointer = installer.bridge.read_json(target / "content-library.json")
                self.assertEqual(pointer["library_store"], str(root / "store"))
                self.assertFalse(any(p.suffix in (".png", ".xaml") for p in target.iterdir()))
                self.assertEqual(installer.install_framework(shc, content, root / "package"), target)
                changed = target / "LandscapeFramework.Game.dll"
                original = changed.read_text()
                changed.write_text("user modification")
                with self.assertRaisesRegex(ValueError, "changed"):
                    installer.remove_framework(shc)
                changed.write_text(original)
                extra = target / "user-note.txt"
                extra.write_text("keep this unowned file")
                with self.assertRaisesRegex(ValueError, "additional"):
                    installer.remove_framework(shc)
                self.assertEqual(extra.read_text(), "keep this unowned file")
                extra.unlink()
                installed = {p.name: p.read_bytes() for p in target.iterdir()}
                with patch.object(installer, "game_running", return_value=True), self.assertRaisesRegex(ValueError, "Close"):
                    installer.remove_framework(shc)
                self.assertEqual({p.name: p.read_bytes() for p in target.iterdir()}, installed)

                # Exercise the production remover, not a model of its deletion loop.
                # A per-file remover can delete one file then fail on the next; its
                # subsequent retry must not become blocked by its own partial work.
                unlink = Path.unlink
                removed = []
                def fail_after_one_file(path, *args, **kwargs):
                    if path.parent == target:
                        if removed:
                            raise OSError("injected removal unlink failure")
                        removed.append(path.name)
                    return unlink(path, *args, **kwargs)
                first_error = None
                with patch.object(Path, "unlink", fail_after_one_file):
                    try:
                        installer.remove_framework(shc)
                    except OSError as error:
                        first_error = error
                if first_error is not None:
                    try:
                        installer.remove_framework(shc)
                    except (OSError, ValueError) as retry_error:
                        self.fail(f"Removal deleted {len(removed)} file(s) then failed ({first_error}); retry refused: {retry_error}")
                self.assertFalse(target.exists())
                backups = shc / "LandscapeFrameworkBackups"
                retired = list(backups.iterdir())
                self.assertEqual(len(retired), 1)
                self.assertEqual({p.name: p.read_bytes() for p in retired[0].iterdir()}, installed)

                # A failed whole-directory move must keep every file and receipt
                # byte available; clearing the transient fault makes retry succeed.
                target = installer.install_framework(shc, content, root / "package")
                installed = {p.name: p.read_bytes() for p in target.iterdir()}
                rename = Path.rename
                def fail_retirement(path, destination):
                    if path == target:
                        raise OSError("injected removal rename failure")
                    return rename(path, destination)
                with patch.object(Path, "rename", fail_retirement), self.assertRaisesRegex(OSError, "rename failure"):
                    installer.remove_framework(shc)
                self.assertEqual({p.name: p.read_bytes() for p in target.iterdir()}, installed)
                installer.verify_installed(target)
                before = set(backups.iterdir())
                self.assertIsNone(installer.remove_framework(shc))
                self.assertFalse(target.exists())
                retired_again = set(backups.iterdir()) - before
                self.assertEqual(len(retired_again), 1)
                self.assertEqual({p.name: p.read_bytes() for p in retired_again.pop().iterdir()}, installed)
                self.assertTrue((content / "pack/fixture.png").exists())
                self.assertEqual(other.read_text(), "untouched mod")

    def test_tampered_library_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = library(Path(tmp) / "library", Path(tmp) / "sh1")
            self.assertEqual(installer.verify_library(root)["verified_assets"], 1)
            (root / "pack/fixture.png").write_text("changed")
            with self.assertRaisesRegex(ValueError, "changed"):
                installer.verify_library(root)

    def test_failed_conversion_publishes_no_revision_and_releases_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sh1, shc = game(root, "sh1de"), game(root, "shcde")
            data = shc / installer.bridge.DATA_DIRS["shcde"]
            (data / "Managed").mkdir()
            (data / "Managed/Assembly-CSharp.dll").write_text("synthetic assembly marker")
            (data / "sharedassets1.assets").write_text("synthetic HUD container marker")
            cached_catalog = root / "catalog.json"
            cached_catalog.write_text("{}")
            store = root / "store"
            with patch.object(installer.bridge, "catalog_at", return_value=catalog()), \
                    patch.object(installer.bridge, "verify_source"), \
                    patch.object(installer.bridge, "import_pack", side_effect=OSError("conversion interrupted")):
                with self.assertRaisesRegex(OSError, "interrupted"):
                    installer.build_library(sh1, shc, store, catalog_path=cached_catalog, report=lambda _: None)
            self.assertEqual(list(store.iterdir()), [])

    def test_multiple_mods_reuse_store_selection_without_rewriting_plugin(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            content = library(root / "revisions/first", Path(tmp) / "sh1")
            installer.select_revision(root, content)
            self.assertEqual(installer.previous_resource_ids(root), {"sh1de:resource-v1/sprite/fixture"})
            second = library(root / "revisions/second", Path(tmp) / "sh1")
            installer.select_revision(root, second)
            self.assertEqual(installer.bridge.read_json(root / "current.json")["library"], "revisions/second")
            self.assertTrue((content / "pack/fixture.png").exists())


if __name__ == "__main__":
    unittest.main()
