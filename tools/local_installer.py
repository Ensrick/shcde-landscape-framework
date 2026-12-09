"""Player-side SH1:DE library builder and conservative code-only installation.

Steam manifests identify installations, not account entitlement. The runtime
checks Steam subscriptions before exposing the generated resources. No login,
download, app-ID override, Steam initialization or game launch happens here.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import uuid
from contextlib import contextmanager

import sh1de_bridge as bridge
import prepare_sh1de_editor as editor
import sh1de_content as content

APPS = {"sh1de": (2140020, "Stronghold 1 Definitive Edition.exe"),
        "shcde": (3024040, "Stronghold Crusader Definitive Edition.exe")}
PROVIDER = "sh1de:graphics-v1"
FRAMEWORK_FILES = {"LandscapeFramework.Game.dll", "LandscapeFramework.Core.dll", "info.json"}
WORLD_FAMILIES = ("tile_land_macros ", "tile_land8 ", "tile_land3 ", "tile_land_and_stones ",
                  "tile_chevrons ", "tile_cliffs ", "Tree_Oak-", "tree_pine-", "Tree_Chestnut-", "tree_birch-")
WORLD_GROUPS = dict(zip(WORLD_FAMILIES, (55, 2, 12, 60, 3, 9, 70, 30, 31, 29)))


def plain_child(root, relative):
    """Refuse linked install/cache components, including Windows junctions."""
    path = root
    for part in bridge.relative_path(relative).parts:
        path = path / part
        if path.exists() or path.is_symlink():
            attributes = getattr(path.lstat(), "st_file_attributes", 0)
            bridge.require(not path.is_symlink() and not attributes & 0x400, "Linked framework/library paths are not supported")
    return bridge.within(root, relative)


@contextmanager
def library_lock(store):
    lock = store / ".library-lock"
    try:
        stream = lock.open("x", encoding="utf-8")
    except FileExistsError as error:
        raise ValueError("Another conversion may be running. If a previous installer crashed, close it and remove .library-lock in the selected storage folder.") from error
    try:
        with stream:
            stream.write(str(os.getpid()))
        yield
    finally:
        lock.unlink()


def select_revision(store, revision):
    relative = revision.relative_to(store).as_posix()
    # Temporary and final files are on the same volume; old selection remains on failure.
    with tempfile.TemporaryDirectory(prefix=".lf-select-", dir=store) as temporary:
        pointer = Path(temporary) / "current.json"
        bridge.write_json(pointer, {"schema": 1, "library": relative,
                                   "manifest_sha256": bridge.sha_file(revision / "library.json")})
        os.replace(pointer, store / "current.json")


def previous_resource_ids(store, report=None):
    pointer = store / "current.json"
    if not pointer.exists():
        return set()
    current = bridge.read_json(pointer)
    bridge.require(current.get("schema") == 1, "Unknown stored library selection")
    root = plain_child(store, current["library"])
    bridge.require(bridge.sha_file(root / "library.json") == current["manifest_sha256"], "Stored library selection changed")
    if report:
        report("Checking the existing content library before retaining its resources.")
    verify_library(root, report=report)
    metadata = bridge.read_json(root / "library.json")
    return {asset["id"] for asset in bridge.read_json(bridge.within(root, metadata["pack"]) / "pack.json")["assets"]}


def vdf(text):
    """Small non-executing parser for Steam's quoted KeyValues text format."""
    tokens = []
    cursor = 0
    pattern = re.compile(r'\s+|//[^\n]*|[{}]|"(?:\\.|[^"\\])*"')
    while cursor < len(text):
        match = pattern.match(text, cursor)
        bridge.require(match is not None, "Unsupported Steam manifest syntax")
        token = match.group()
        cursor = match.end()
        if token.isspace() or token.startswith("//"):
            continue
        if token.startswith('"'):
            token = re.sub(r'\\([\\"])', r'\1', token[1:-1])
            tokens.append(("text", token))
        else:
            tokens.append((token, token))
    cursor = 0
    def block(nested=False):
        nonlocal cursor
        result = {}
        while cursor < len(tokens):
            kind, key = tokens[cursor]
            cursor += 1
            if kind == "}":
                bridge.require(nested, "Unmatched Steam manifest brace")
                return result
            bridge.require(kind == "text" and cursor < len(tokens), "Invalid Steam manifest key")
            kind, value = tokens[cursor]
            cursor += 1
            bridge.require(key not in result, "Duplicate Steam manifest key")
            bridge.require(kind in ("text", "{"), "Invalid Steam manifest value")
            result[key] = block(True) if kind == "{" else value
        bridge.require(not nested, "Truncated Steam manifest")
        return result
    return block()


def validate_installation(game_root, game):
    root = game_root.resolve(strict=True)
    appid, executable = APPS[game]
    bridge.require((root / executable).is_file(), f"Select the {game} game folder containing {executable}")
    bridge.data_root(root, game)
    manifest = root.parent.parent / f"appmanifest_{appid}.acf"
    bridge.require(root.parent.name.casefold() == "common" and manifest.is_file(),
                   f"Steam installation manifest {appid} is missing; install/verify the game in Steam")
    state = vdf(manifest.read_text(encoding="utf-8-sig"))["AppState"]
    bridge.require(state.get("appid") == str(appid) and state.get("installdir") == root.name,
                   f"Steam manifest does not match the selected {game} folder")
    bridge.require(int(state.get("StateFlags", "0")) == 4,
                   f"Finish the {game} installation/update in Steam first")
    # Never store Steam's LastOwner or other account identifiers in receipts.
    return {"appid": appid, "root": str(root), "buildid": state.get("buildid", ""),
            "manifest_sha256": bridge.sha_file(manifest)}


def discover_installs(steam_roots=None):
    roots = list(steam_roots or [])
    if steam_roots is None and sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
                roots.append(Path(winreg.QueryValueEx(key, "SteamPath")[0]))
        except OSError:
            pass
        roots.append(Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam")
    elif steam_roots is None and sys.platform == "linux":
        home = Path.home()
        data = Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share")
        if not data.is_absolute():
            data = home / ".local/share"
        flatpak = home / ".var/app/com.valvesoftware.Steam"
        roots.extend((data / "Steam", home / ".local/share/Steam", home / ".steam/steam",
                      home / ".steam/root", flatpak / ".local/share/Steam", flatpak / "data/Steam",
                      home / "snap/steam/common/.local/share/Steam"))
    libraries = set()
    for root in roots:
        libraries.add(root.resolve())
        config = root / "steamapps/libraryfolders.vdf"
        if config.is_file():
            try:
                entries = vdf(config.read_text(encoding="utf-8-sig")).get("libraryfolders", {})
                bridge.require(isinstance(entries, dict), "Invalid Steam library list")
            except (OSError, ValueError, TypeError):
                continue  # Still inspect the primary library already added above.
            for value in entries.values():
                if isinstance(value, dict) and isinstance(value.get("path"), str):
                    libraries.add(Path(value["path"]).resolve())
    result = {game: [] for game in APPS}
    for library in sorted(libraries):
        for game, (appid, _) in APPS.items():
            manifest = library / f"steamapps/appmanifest_{appid}.acf"
            if not manifest.is_file():
                continue
            try:
                folder = vdf(manifest.read_text(encoding="utf-8-sig"))["AppState"]["installdir"]
                bridge.relative_path(folder)
                root = library / "steamapps/common" / folder
                validate_installation(root, game)
                result[game].append(str(root))
            except (ValueError, KeyError, TypeError, OSError):
                continue
    return result


def resource_id(row):
    """Versioned semantic source identity, deliberately independent of path_id.

    Container, exact name and type must remain stable. Source renames/moves need
    explicit alias review; duplicate semantic sources are rejected, never numbered.
    """
    key = json.dumps([row["container"], row["type"], row["name"]], ensure_ascii=False, separators=(",", ":"))
    digest = hashlib.sha256(key.encode()).hexdigest()[:20]
    slug = re.sub(r"[^a-z0-9._-]+", "-", row["name"].lower()).strip("-.")[:48] or "unnamed"
    return bridge.checked_id(f"sh1de:resource-v1/{row['type'].lower()}/{slug}-{digest}")


def library_recipe(catalog, profile="european", requirements=None, previous_ids=(), source_ids=()):
    bridge.require(catalog["game"] == "sh1de", "Expected an SH1:DE source catalog")
    rows = [row for row in catalog["objects"] if row.get("exporter") in ("sprite", "texture", "noesis-xaml")]
    by_id = {}
    for row in rows:
        identity = resource_id(row)
        bridge.require(identity not in by_id, f"Ambiguous semantic source {row['name']!r}; mapping review required")
        by_id[identity] = row
    gui_keys = {entry["source_key"] for entry in editor.gui_recipe(catalog)["assets"]}
    if profile == "european":
        selected = {key: row for key, row in by_id.items() if row["key"] in gui_keys
                    or (row["type"] == "Sprite" and row["name"].startswith(WORLD_FAMILIES))}
    elif profile == "all":
        selected = by_id
    elif profile == "required":
        bridge.require(requirements and requirements.get("schema") == 1
                       and requirements.get("provider") == PROVIDER, "Unsupported mod resource requirements")
        ids = requirements.get("assets")
        bridge.require(isinstance(ids, list) and ids and len(ids) == len(set(ids)), "Empty or duplicate required resource IDs")
        for identity in ids:
            bridge.checked_id(identity)
            bridge.require(identity in by_id or identity in source_ids,
                           f"Required source unavailable with the selected content: {identity}. Enable source media for non-graphics assets.")
        # Include the reference GUI inputs so every profile can prepare the same editor pack.
        selected = {key: row for key, row in by_id.items() if key in ids or row["key"] in gui_keys}
    else:
        raise ValueError("Unknown library profile")
    for identity in previous_ids:
        bridge.require(identity in by_id, f"Previously required resource disappeared; mapping review required: {identity}")
        selected[identity] = by_id[identity]
    bridge.require(selected, "No resources selected")
    return {"schema": 1, "pack_id": PROVIDER, "source_game": "sh1de",
            "source_fingerprint": catalog["source_fingerprint"],
            "assets": [{"id": key, "source_key": row["key"]} for key, row in sorted(selected.items())]}


def separate_output(output, installations):
    output = output.resolve()
    for info in installations.values():
        root = Path(info["root"]).resolve()
        bridge.require(not output.is_relative_to(root) and not root.is_relative_to(output),
                       "The local library must be outside both game installations")
    return output


def build_library(sh1_root, shc_root, store, profile="european", requirements=None, catalog_path=None, report=print,
                  include_sources=False):
    installations = {game: validate_installation(root, game) for game, root in (("sh1de", sh1_root), ("shcde", shc_root))}
    store = separate_output(store, installations)
    store.mkdir(parents=True, exist_ok=True)
    # Catalogs are reused only after a complete source hash/inventory check.
    with library_lock(store), tempfile.TemporaryDirectory(prefix=".lf-library-", dir=store) as temporary:
        staging = Path(temporary) / "revision"
        staging.mkdir()
        report("Validating source files / cataloging SH1:DE. This may take several minutes.")
        if catalog_path:
            catalog = bridge.catalog_at(catalog_path)
            bridge.verify_source(bridge.data_root(sh1_root, "sh1de"), catalog)
            if profile == "all":
                bridge.classify_cached_textures(sh1_root, catalog, report=report)
            bridge.write_json(staging / "catalog.json", catalog)
        else:
            bridge.scan(sh1_root, "sh1de", staging / "catalog.json", report=report)
            catalog = bridge.catalog_at(staging / "catalog.json")
        previous_graphics = previous_resource_ids(store, report=report)
        previous_sources = set()
        if (store / "current.json").is_file():
            old_root = plain_child(store, bridge.read_json(store / "current.json")["library"])
            old_metadata = bridge.read_json(old_root / "library.json")
            if "source_pack" in old_metadata:
                include_sources = True  # Never remove resources needed by earlier consumers.
                previous_sources = {row["id"] for row in bridge.read_json(plain_child(old_root, old_metadata["source_pack"]) / "pack.json")["assets"]}
        source_plan = content.plan(sh1_root, catalog) if include_sources else None
        source_ids = set()
        if source_plan:
            source_ids = {content.file_id(row["source"]) for row in source_plan["files"]} | {content.object_id(row) for row in source_plan["objects"]}
            bridge.require(previous_sources <= source_ids, "Previously imported source media disappeared; source mapping review required")
        recipe = library_recipe(catalog, profile, requirements, previous_graphics, source_ids)
        revision = hashlib.sha256(("world-adapter-3\n" + json.dumps(recipe, sort_keys=True, separators=(",", ":"))).encode()).hexdigest()
        if source_plan:
            revision = hashlib.sha256((revision + "\nsource-import-1\n" + source_plan["fingerprint"]).encode()).hexdigest()
        # The target game bindings also change when Crusader is updated.
        target_data = bridge.data_root(shc_root, "shcde")
        game_hash = bridge.sha_file(target_data / "Managed/Assembly-CSharp.dll")
        hud_container_hash = bridge.sha_file(target_data / "sharedassets1.assets")
        destination = plain_child(store, "revisions/" + revision + "-" + game_hash[:16] + "-" + hud_container_hash[:16])
        if destination.exists():
            report("Checking the existing converted library before reuse.")
            verify_library(destination, report=report)
            select_revision(store, destination)
            report("Reusing the verified local library.")
            return destination
        bridge.write_json(staging / "recipe.json", recipe)
        report(f"Converting {len(recipe['assets']):,} graphical resources locally. No game files will change.")
        bridge.import_pack(sh1_root, catalog, recipe, staging / "pack", report=report)
        source_metadata = {}
        if source_plan:
            report("Copying SH1 maps, music, media and audio source data into the local library.")
            summary = content.import_sources(sh1_root, catalog, source_plan, staging / "sources", report=report)
            source_metadata = {"source_pack": "sources", "source_pack_manifest_sha256": bridge.sha_file(staging / "sources/pack.json"),
                               "source_summary": summary}
        report("Preparing the European editor GUI and checking native bindings.")
        # prepare() accepts any verified import containing the five GUI inputs;
        # feed only that subset to avoid copying a full graphics library again.
        pack = bridge.read_json(staging / "pack/pack.json")
        gui_keys = {a["source_key"] for a in editor.gui_recipe(catalog)["assets"]}
        gui_view = Path(temporary) / "gui-view"
        gui_view.mkdir()
        gui_assets = [a for a in pack["assets"] if a["source_key"] in gui_keys]
        for asset in gui_assets:
            target = gui_view / asset["path"]
            target.parent.mkdir(exist_ok=True)
            shutil.copy2(bridge.within(staging / "pack", asset["path"]), target)
        bridge.write_json(gui_view / "pack.json", dict(pack, assets=gui_assets))
        editor.prepare(gui_view, shc_root, staging / "Editor/European")
        world = []
        for asset in pack["assets"]:
            if asset["source_type"] != "Sprite":
                continue
            for prefix, group in WORLD_GROUPS.items():
                if asset["source_name"].startswith(prefix):
                    suffix = asset["source_name"][len(prefix):]
                    bridge.require(suffix.isascii() and suffix.isdigit(), "Unknown native frame naming convention")
                    world.append({"id": asset["id"], "native_name": asset["source_name"], "native_group": group, "native_frame": int(suffix)})
                    break
        bridge.write_json(staging / "Editor/European/world.json", {
            "schema": 1, "landscape": "sh1de:european", "resources": world,
            "native_assembly_sha256": game_hash,
            "commands": ["MAPPER_LAND", "MAPPER_DIRT", "MAPPER_GRASS", "MAPPER_OAK", "MAPPER_PINE", "MAPPER_CHESTNUT"],
            "unsupported": {"MAPPER_BIRCH": "SH1 birch has 73 frames; Crusader expects up to 148. A verified pose mapping is required."},
        })
        bridge.write_json(staging / "library.json", {
            "schema": 1, "provider": PROVIDER, "source_game": "sh1de", "profile": profile,
            "source_fingerprint": catalog["source_fingerprint"], "pack": "pack",
            "pack_manifest_sha256": bridge.sha_file(staging / "pack/pack.json"),
            "editor_pack": "Editor/European", "installations": installations,
            "world_definition_sha256": bridge.sha_file(staging / "Editor/European/world.json"),
            "ownership_verified": False, "placement_ready": False,
            **source_metadata,
        })
        report("Verifying all imported resources before publishing the library. This can take several minutes.")
        verify_library(staging, report=report)
        destination.parent.mkdir(exist_ok=True)
        # No existing revision is replaced; failures leave the previous library intact.
        staging.rename(destination)
        select_revision(store, destination)
        report(f"Local library ready: {destination}")
        return destination


def verify_library(root, report=None):
    library = bridge.read_json(root / "library.json")
    bridge.require(library.get("schema") == 1 and library.get("provider") == PROVIDER
                   and library.get("source_game") == "sh1de", "Unsupported local library")
    pack = plain_child(root, library["pack"])
    bridge.require(bridge.sha_file(pack / "pack.json") == library["pack_manifest_sha256"], "Local pack manifest changed")
    result = bridge.verify_pack(pack, report=report)
    manifest = bridge.read_json(pack / "pack.json")
    for number, asset in enumerate(manifest["assets"], 1):
        plain_child(pack, asset["path"])
        if report and number % 5000 == 0:
            report(f"Finalizing imported files: {number:,} of {len(manifest['assets']):,}.")
    bridge.require(manifest["source_game"] == "sh1de" and manifest["pack_id"] == PROVIDER
                   and manifest["source_fingerprint"] == library["source_fingerprint"], "Local library source mismatch")
    editor_root = plain_child(root, library["editor_pack"])
    bridge.verify_pack(editor_root / "Imported")
    if "world_definition_sha256" in library:
        bridge.require(bridge.sha_file(editor_root / "world.json") == library["world_definition_sha256"], "World definition changed")
    if "source_pack" in library:
        sources = plain_child(root, library["source_pack"])
        bridge.require(bridge.sha_file(sources / "pack.json") == library["source_pack_manifest_sha256"], "Source media manifest changed")
        source_manifest = bridge.read_json(sources / "pack.json")
        bridge.require(source_manifest.get("pack_id") == "sh1de:sources-v1" and source_manifest.get("source_game") == "sh1de"
                       and source_manifest.get("source_fingerprint") == library["source_fingerprint"], "Source media provider mismatch")
        bridge.verify_pack(sources, report=report)
        for asset in source_manifest["assets"]:
            plain_child(sources, asset["path"])
    return result


def dependency_path(shc_root, name):
    bridge.require(Path(name).name == name and "/" not in name and "\\" not in name, "Invalid dependency filename")
    managed = shc_root / bridge.DATA_DIRS["shcde"] / "Managed"
    if name in ("BepInEx.dll", "Mono.Cecil.dll", "MonoMod.RuntimeDetour.dll", "MonoMod.Utils.dll"):
        return shc_root / "BepInEx/core" / name
    if name == "APIShared.dll":
        return shc_root / "BepInEx/plugins/APIShared_Serp" / name
    if name == "SHCDESE.dll" or name in ("System.Text.Json.dll", "System.Memory.dll", "R3.dll", "Microsoft.Extensions.Logging.Abstractions.dll") or name.startswith("RedBird."):
        return shc_root / "BepInEx/plugins/000shcdese" / name
    if name == "CrusaderDE.dll":
        return managed.parent / "Plugins/x86_64" / name
    return managed / name


def framework_payload(package, shc_root):
    package = package.resolve()
    receipt = bridge.read_json(package / "build-receipt.json")
    bridge.require(receipt.get("schema") == 1 and receipt.get("installed") is False, "Expected a staged framework build package")
    root = package / "BepInEx/plugins/LandscapeFramework"
    bridge.require(root.is_dir() and {p.name for p in root.iterdir()} == FRAMEWORK_FILES, "Unexpected framework package payload")
    recorded = {a["path"]: a["sha256"] for a in receipt["files"]}
    for filename in FRAMEWORK_FILES:
        path = root / filename
        bridge.require(bridge.sha_file(path) == recorded.get(path.relative_to(package).as_posix()), f"Framework payload changed: {filename}")
    for entry in receipt["dependencies"]:
        path = dependency_path(shc_root, entry["name"])
        bridge.require(path.is_file() and bridge.sha_file(path) == entry["sha256"],
                       f"Missing or incompatible dependency: {entry['name']}. Install the documented version separately.")
    return root


def verify_installed(target):
    receipt = bridge.read_json(plain_child(target, "install-receipt.json"))
    allowed = FRAMEWORK_FILES | {"content-library.json"}
    bridge.require(receipt.get("schema") == 1 and len(receipt["files"]) == len(allowed)
                   and {row["path"] for row in receipt["files"]} == allowed, "Unknown install receipt payload")
    bridge.require({p.name for p in target.iterdir()} == allowed | {"install-receipt.json"},
                   "Framework directory has additional files; preserve/review them before updating or removing")
    for entry in receipt["files"]:
        path = plain_child(target, entry["path"])
        bridge.require(path.is_file() and bridge.sha_file(path) == entry["sha256"], "Installed files changed; automatic update/removal refused")
    return receipt


def game_running():
    """Conservative Windows process check; never start, stop or attach to a game."""
    if os.name != "nt":
        return False
    import subprocess
    result = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True,
                            creationflags=subprocess.CREATE_NO_WINDOW, check=True)
    return any(exe.casefold() in result.stdout.casefold() for _, exe in APPS.values())


def install_framework(shc_root, library, package, report=None):
    validate_installation(shc_root, "shcde")
    # Revalidate both copies at the moment of installation, not just conversion.
    metadata = bridge.read_json(library / "library.json")
    validate_installation(Path(metadata["installations"]["sh1de"]["root"]), "sh1de")
    verify_library(library, report=report)
    bridge.require(not game_running(), "Close both games before installing the framework")
    payload = framework_payload(package, shc_root)
    library = library.resolve()
    store = library.parent.parent
    bridge.require(library.parent.name == "revisions" and (store / "current.json").is_file(), "Select a generated library revision from the content store")
    selection = bridge.read_json(store / "current.json")
    bridge.require(selection.get("schema") == 1 and bridge.sha_file(library / "library.json") == selection.get("manifest_sha256"),
                   "Selected library manifest changed")
    bridge.require(plain_child(store, selection["library"]) == library, "Select the current generated library revision")
    pointer = {"schema": 1, "library_store": str(store), "selection": "current.json"}
    pointer_bytes = (json.dumps(pointer, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    return commit_framework(shc_root, payload, pointer_bytes, bridge.read_json(package / "build-receipt.json")["source_commit"])


def update_framework(shc_root, package):
    """Update only code, preserving the exact connected library pointer/settings.

    This checks installation/selection metadata, not every imported image. Full
    asset verification remains the separate verify command and runtime lookups.
    """
    validate_installation(shc_root, "shcde")
    bridge.require(not game_running(), "Close both games before updating the framework")
    target = plain_child(shc_root.resolve(), "BepInEx/plugins/LandscapeFramework")
    verify_installed(target)
    pointer_bytes = (target / "content-library.json").read_bytes()
    pointer = json.loads(pointer_bytes)
    bridge.require(pointer.get("schema") == 1 and pointer.get("selection") == "current.json", "Unsupported installed library pointer")
    store = Path(pointer["library_store"])
    selected = bridge.read_json(plain_child(store, "current.json"))
    manifest = plain_child(store, selected["library"]) / "library.json"
    bridge.require(selected.get("schema") == 1 and bridge.sha_file(manifest) == selected.get("manifest_sha256"), "Selected library manifest changed")
    metadata = bridge.read_json(manifest)
    bridge.require(metadata.get("schema") == 1 and metadata.get("provider") == PROVIDER and
                   Path(metadata["installations"]["shcde"]["root"]).resolve() == shc_root.resolve(),
                   "Installed library belongs to a different game or provider")
    validate_installation(Path(metadata["installations"]["sh1de"]["root"]), "sh1de")
    payload = framework_payload(package, shc_root)
    return commit_framework(shc_root, payload, pointer_bytes, bridge.read_json(package / "build-receipt.json")["source_commit"])


def commit_framework(shc_root, payload, pointer_bytes, source_commit):
    target = plain_child(shc_root.resolve(), "BepInEx/plugins/LandscapeFramework")
    bridge.require(not game_running(), "Close both games before changing framework files")
    if target.exists():
        verify_installed(target)
        # Resource-only updates follow the store selection on next game launch;
        # they do not rewrite plugin files or invalidate the removal receipt.
        if (target / "content-library.json").read_bytes() == pointer_bytes and all(
                bridge.sha_file(target / name) == bridge.sha_file(payload / name) for name in FRAMEWORK_FILES):
            return target
    target.parent.mkdir(parents=True, exist_ok=True)
    # Backups stay outside BepInEx so its recursive loader cannot load old DLLs.
    with tempfile.TemporaryDirectory(prefix=".lf-install-", dir=target.parent) as temporary:
        staging = Path(temporary) / "LandscapeFramework"
        shutil.copytree(payload, staging)
        (staging / "content-library.json").write_bytes(pointer_bytes)
        files = [{"path": p.name, "sha256": bridge.sha_file(p)} for p in sorted(staging.iterdir())]
        bridge.write_json(staging / "install-receipt.json", {
            "schema": 1, "source_commit": source_commit,
            "files": files, "library_preserved_on_remove": True})
        backup = None
        if target.exists():
            verify_installed(target)  # Recheck after staging, before touching the old installation.
            backup = plain_child(shc_root.resolve(), "LandscapeFrameworkBackups/" + uuid.uuid4().hex)
            backup.parent.mkdir(exist_ok=True)
            target.rename(backup)
        try:
            staging.rename(target)
        except BaseException:
            if backup is not None:
                backup.rename(target)
            raise
    return target


def remove_framework(shc_root):
    validate_installation(shc_root, "shcde")
    bridge.require(not game_running(), "Close both games before removing the framework")
    target = plain_child(shc_root.resolve(), "BepInEx/plugins/LandscapeFramework")
    bridge.require(not target.is_symlink() and target.resolve().is_relative_to(shc_root.resolve()), "Unsafe installed framework path")
    verify_installed(target)
    allowed = FRAMEWORK_FILES | {"content-library.json"}
    # Each exact known file was checked; no recursive deletion of user content.
    for filename in allowed | {"install-receipt.json"}:
        (target / filename).unlink()
    target.rmdir()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("detect")
    check = commands.add_parser("check", help="Inspect games, loader and dependencies without changing them")
    check.add_argument("--package", type=Path, required=True)
    check.add_argument("--sh1-root", type=Path)
    check.add_argument("--shc-root", type=Path)
    setup = commands.add_parser("setup", help="Check, convert local content and install/update the framework")
    setup.add_argument("--package", type=Path, required=True)
    setup.add_argument("--sh1-root", type=Path, required=True)
    setup.add_argument("--shc-root", type=Path, required=True)
    setup.add_argument("--store", type=Path, required=True)
    setup.add_argument("--profile", choices=("european", "all", "required"), default="all")
    setup.add_argument("--requirements", type=Path)
    setup.add_argument("--catalog", type=Path)
    setup.add_argument("--graphics-only", action="store_true")
    setup.add_argument("--editor", choices=("keep", "enable", "disable"), default="keep")
    build = commands.add_parser("build")
    build.add_argument("--sh1-root", type=Path, required=True)
    build.add_argument("--shc-root", type=Path, required=True)
    build.add_argument("--store", type=Path, required=True)
    build.add_argument("--profile", choices=("european", "all", "required"), default="european")
    build.add_argument("--requirements", type=Path)
    build.add_argument("--catalog", type=Path)
    build.add_argument("--include-sources", action="store_true", help="Also preserve maps, music, media and embedded audio source data locally")
    install = commands.add_parser("install")
    install.add_argument("--shc-root", type=Path, required=True)
    install.add_argument("--library", type=Path, required=True)
    install.add_argument("--package", type=Path, required=True)
    remove = commands.add_parser("remove")
    remove.add_argument("--shc-root", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "detect":
            print(json.dumps(discover_installs(), indent=2))
        elif args.command == "check":
            import setup_workflow
            result = setup_workflow.inspect(args.package, args.sh1_root, args.shc_root)
            print(json.dumps(result, indent=2))
            return 0 if result["ready"] else 1
        elif args.command == "setup":
            import setup_workflow
            result = setup_workflow.run(args.package, args.sh1_root, args.shc_root, args.store, args.profile,
                bridge.read_json(args.requirements) if args.requirements else None,
                not args.graphics_only, args.editor, catalog_path=args.catalog,
                stage=lambda number, title: print(f"{number}/4 {title}", flush=True))
            print(json.dumps(result, indent=2))
        elif args.command == "build":
            build_library(args.sh1_root, args.shc_root, args.store, args.profile,
                          bridge.read_json(args.requirements) if args.requirements else None, args.catalog,
                          report=lambda message: print(message, flush=True), include_sources=args.include_sources)
        elif args.command == "install":
            print(install_framework(args.shc_root, args.library, args.package))
        else:
            remove_framework(args.shc_root)
        return 0
    except (ValueError, KeyError, TypeError, OSError) as error:
        print(f"Landscape installer: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
