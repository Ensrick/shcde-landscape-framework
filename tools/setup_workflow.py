"""GUI-independent setup checks and one guided install operation."""
from __future__ import annotations

import configparser
import os
from pathlib import Path
import re
import shutil
import tempfile
import uuid

import local_installer as installer

LINKS = {
    "bepinex": "https://docs.bepinex.dev/articles/user_guide/installation/index.html",
    "extender": "https://gitlab.com/rawra-stronghold-crusader/shcde-script-extender",
    "apishared": "https://github.com/SHCDE-APIShared/APIShared/releases/tag/APIShared/v0.9.2",
}
LABELS = {"sh1de": "Stronghold: Definitive Edition", "shcde": "Stronghold Crusader: Definitive Edition",
          "bepinex": "BepInEx 5", "loader": "BepInEx startup loader", "extender": "Script Extender 2.14.1",
          "apishared": "Serp's APIShared 0.9.2", "game": "Supported Crusader game files", "package": "Framework installer files"}


def group(name):
    if name in ("BepInEx.dll", "Mono.Cecil.dll", "MonoMod.RuntimeDetour.dll", "MonoMod.Utils.dll"):
        return "bepinex"
    if name == "APIShared.dll":
        return "apishared"
    if name == "SHCDESE.dll" or name in ("System.Text.Json.dll", "System.Memory.dll", "R3.dll", "Microsoft.Extensions.Logging.Abstractions.dll") or name.startswith("RedBird."):
        return "extender"
    return "game"


def loader_status(root):
    missing = [name for name in ("winhttp.dll", "doorstop_config.ini", "BepInEx/core/BepInEx.Preloader.dll") if not (root / name).is_file()]
    if missing:
        return "missing", "Missing " + ", ".join(missing) + ". Install the documented Windows x64 BepInEx loader."
    config = configparser.ConfigParser(interpolation=None)
    config.read(root / "doorstop_config.ini", encoding="utf-8-sig")
    # BepInEx 5's doorstop 3 uses [UnityDoorstop]; v4 uses [General].
    sections = {name.casefold(): name for name in config.sections()}
    section = sections.get("unitydoorstop") or sections.get("general")
    if section is None or config.get(section, "enabled", fallback="").casefold() not in ("true", "1", "yes"):
        return "incompatible", "The BepInEx startup loader is disabled or its configuration is unsupported."
    target = config.get(section, "targetassembly", fallback=config.get(section, "target_assembly", fallback=""))
    if target.replace("\\", "/").casefold() != "bepinex/core/bepinex.preloader.dll":
        return "incompatible", "The startup loader points to another preloader. Use the documented BepInEx 5 configuration."
    return "ready", "Startup files present and enabled. Actual game startup still needs in-game verification."


def inspect(package, sh1=None, shc=None, steam_roots=None):
    package = package.resolve()
    found = installer.discover_installs(steam_roots)
    paths = {"sh1de": str(sh1) if sh1 else next(iter(found["sh1de"]), ""),
             "shcde": str(shc) if shc else next(iter(found["shcde"]), "")}
    rows = []
    valid = {}
    def add(key, state, detail):
        rows.append({"key": key, "label": LABELS[key], "state": state, "detail": detail, "link": LINKS.get(key)})
    for kind, path in paths.items():
        try:
            if not path:
                add(kind, "missing", "Not found. Install through Steam or choose its game folder.")
                continue
            evidence = installer.validate_installation(Path(path), kind)
            valid[kind] = Path(evidence["root"])
            add(kind, "ready", evidence["root"])
        except (OSError, ValueError, KeyError, TypeError) as error:
            add(kind, "incompatible", str(error))
    try:
        receipt = installer.bridge.read_json(package / "build-receipt.json")
        installer.bridge.require(receipt.get("schema") == 1 and receipt.get("installed") is False, "Invalid framework build receipt")
        payload = package / "BepInEx/plugins/LandscapeFramework"
        installer.bridge.require({path.name for path in payload.iterdir()} == installer.FRAMEWORK_FILES, "Unexpected framework package payload")
        hashes = {row["path"]: row["sha256"] for row in receipt["files"]}
        for name in installer.FRAMEWORK_FILES:
            path = installer.plain_child(payload, name)
            installer.bridge.require(installer.bridge.sha_file(path) == hashes.get(path.relative_to(package).as_posix()), "Installer file changed: " + name)
        dependencies = receipt["dependencies"]
        installer.bridge.require(all(any(group(entry["name"]) == key for entry in dependencies) for key in ("bepinex", "extender", "apishared", "game")),
                                 "Framework dependency receipt is incomplete")
        add("package", "ready", "Bundled framework files match their build receipt.")
    except (OSError, ValueError, KeyError, TypeError) as error:
        dependencies = []
        add("package", "incompatible", "Extract the complete installer folder again. " + str(error))
    for key in ("bepinex", "loader", "extender", "apishared", "game"):
        if "shcde" not in valid:
            add(key, "unknown", "Choose a valid Crusader game folder first.")
            continue
        if key == "loader":
            try:
                state, detail = loader_status(valid["shcde"])
                add(key, state, detail)
            except (OSError, configparser.Error, UnicodeError) as error:
                add(key, "incompatible", "Cannot read startup loader configuration: " + str(error))
            continue
        entries = [entry for entry in dependencies if group(entry["name"]) == key]
        if not entries:
            add(key, "unknown", "The installer dependency receipt is unavailable.")
            continue
        missing, changed = [], []
        try:
            for entry in entries:
                path = installer.dependency_path(valid["shcde"], entry["name"])
                if not path.is_file():
                    missing.append(entry["name"])
                elif installer.bridge.sha_file(path) != entry["sha256"]:
                    changed.append(entry["name"])
            detail = []
            if missing:
                detail.append("Missing: " + ", ".join(missing))
            if changed:
                detail.append("Different build: " + ", ".join(changed))
            add(key, "missing" if missing else "incompatible" if changed else "ready",
                ". ".join(detail) if detail else "Matches this framework build's supported file hashes.")
        except (OSError, ValueError) as error:
            add(key, "incompatible", str(error))
    installed = "Not installed"
    content_store = None
    if "shcde" in valid:
        try:
            target = installer.plain_child(valid["shcde"], "BepInEx/plugins/LandscapeFramework")
            if target.exists():
                installer.verify_installed(target)
                pointer = installer.bridge.read_json(target / "content-library.json")
                installer.bridge.require(pointer.get("schema") == 1 and pointer.get("selection") == "current.json", "Unknown installed library pointer")
                store = Path(pointer["library_store"])
                installer.bridge.require(store.is_absolute(), "Installed content store must be absolute")
                selection = installer.bridge.read_json(installer.plain_child(store, "current.json"))
                manifest = installer.plain_child(store, selection["library"]) / "library.json"
                installer.bridge.require(selection.get("schema") == 1 and installer.bridge.sha_file(manifest) == selection.get("manifest_sha256"), "Installed library manifest changed")
                content_store = str(store)
                installed = "Installed; setup can safely update this copy"
        except (OSError, ValueError, KeyError, TypeError) as error:
            installed = "Needs attention: " + str(error)
            rows.append({"key": "installed", "label": "Existing framework", "state": "incompatible", "detail": str(error), "link": None})
    return {"paths": paths, "found": found, "checks": rows, "ready": all(row["state"] == "ready" for row in rows), "installed": installed, "content_store": content_store}


def editor_config(text, mode):
    if mode not in ("enable", "disable"):
        raise ValueError("Choose enable or disable for the experimental editor")
    value = "true" if mode == "enable" else "false"
    lines = text.splitlines()
    headers = [i for i, line in enumerate(lines) if line.strip() == "[Prototype]"]
    installer.bridge.require(len(headers) <= 1, "Duplicate [Prototype] sections in framework settings; review the file manually")
    if not headers:
        lines += ["", "[Prototype]"]
        start, end = len(lines), len(lines)
    else:
        start = headers[0] + 1
        end = next((i for i in range(start, len(lines)) if re.fullmatch(r"\s*\[[^\]]+\]\s*", lines[i])), len(lines))
    for key in ("EnableEditorPresentation", "EnableMixedPlacement"):
        matches = [i for i in range(start, end) if re.match(r"\s*" + key + r"\s*=", lines[i])]
        installer.bridge.require(len(matches) <= 1, "Duplicate editor setting: " + key)
        if matches:
            lines[matches[0]] = key + " = " + value
        else:
            lines.insert(end, key + " = " + value)
            end += 1
    return "\n".join(lines) + "\n"


def configure_editor(shc, mode):
    if mode == "keep":
        return None
    installer.bridge.require(not installer.game_running(), "Close both games before changing the experimental editor settings")
    path = installer.plain_child(shc, "BepInEx/config/Ensrick.LandscapeFramework.cfg")
    before = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    after = editor_config(before, mode)
    if before == after:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        backup = installer.plain_child(shc, "LandscapeFrameworkBackups/config-" + uuid.uuid4().hex + ".cfg")
        backup.parent.mkdir(exist_ok=True)
        shutil.copy2(path, backup)
    with tempfile.TemporaryDirectory(prefix=".lf-settings-", dir=path.parent) as temporary:
        staging = Path(temporary) / "settings.cfg"
        staging.write_text(after, encoding="utf-8", newline="\n")
        os.replace(staging, path)
    return path


def run(package, sh1, shc, store, profile="all", requirements=None, include_sources=True,
        editor_mode="keep", report=print, stage=lambda number, title: None, catalog_path=None):
    stage(1, "Checking games and dependencies")
    state = inspect(package, sh1, shc)
    failures = [row["label"] + ": " + row["detail"] for row in state["checks"] if row["state"] != "ready"]
    installer.bridge.require(not failures, "Setup needs attention before conversion:\n" + "\n".join(failures))
    installer.bridge.require(not installer.game_running(), "Close both games, then try setup again")
    sh1, shc = Path(state["paths"]["sh1de"]), Path(state["paths"]["shcde"])
    if editor_mode != "keep":
        path = installer.plain_child(shc, "BepInEx/config/Ensrick.LandscapeFramework.cfg")
        editor_config(path.read_text(encoding="utf-8-sig") if path.exists() else "", editor_mode)
    stage(2, "Converting your local SH1 content")
    library = installer.build_library(sh1, shc, store, profile, requirements, catalog_path,
                                      report=report, include_sources=include_sources)
    stage(3, "Installing Landscape Framework")
    target = installer.install_framework(shc, library, package, report=report)
    warnings = []
    try:
        configure_editor(shc, editor_mode)
    except (OSError, ValueError) as error:
        warnings.append("The framework was installed, but its editor setting could not be saved: " + str(error))
    stage(4, "Setup complete")
    metadata = installer.bridge.read_json(library / "library.json")
    return {"target": str(target), "library": str(library), "editor_mode": editor_mode, "warnings": warnings,
            "source_summary": metadata.get("source_summary"), "campaign_playable": False}
