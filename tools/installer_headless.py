"""Unattended setup: no GUI imports, dialogs, browser, input or game launch.

Exit codes: 0 success, 1 failed operation/unready checks, 2 invalid arguments,
3 installed with a configuration warning. JSON and logs also work in a windowed EXE.
"""
from pathlib import Path
import argparse
import contextlib
import configparser
from datetime import datetime, timezone
import io
import json
import os
import sys
import tempfile
import traceback

import local_installer as installer
import setup_workflow as workflow
import sh1de_inventory
from sh1de_output_paths import checked_output, protected_roots


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError(message)


def parser():
    result = Parser(description=__doc__)
    result.add_argument("action", choices=("setup", "check", "verify", "remove", "update", "inventory", "export-audio"), nargs="?", default="setup")
    result.add_argument("--framework-package", type=Path)
    result.add_argument("--sh1-root", type=Path)
    result.add_argument("--shc-root", type=Path)
    content = result.add_mutually_exclusive_group()
    content.add_argument("--store", type=Path)
    content.add_argument("--library", type=Path, help="Use a converted revision; inventory reads metadata only")
    result.add_argument("--profile", choices=("all", "european", "required"), default="all")
    result.add_argument("--requirements", type=Path)
    result.add_argument("--catalog", type=Path)
    result.add_argument("--graphics-only", action="store_true")
    result.add_argument("--editor", choices=("keep", "enable", "disable"), default="keep")
    result.add_argument("--apishared-archive", type=Path, help="Opt in to installing the separate official APIShared 0.9.2 ZIP")
    audio = result.add_argument_group("export-audio options")
    audio.add_argument("--asset-id", help="Exact source asset ID of one imported FSB5 Vorbis bank")
    audio.add_argument("--all-banks", action="store_true", help="Export or verify each imported bank sequentially")
    audio.add_argument("--vgmstream-archive", type=Path, help="Official vgmstream r2168 Windows x64 ZIP, acquired separately")
    audio.add_argument("--out", type=Path, help="New local .wav file outside the game installations and content store")
    audio.add_argument("--out-dir", type=Path, help="Existing local directory for resumable per-bank exports")
    result.add_argument("--log-file", type=Path)
    result.add_argument("--result-file", type=Path)
    return result


def roots(args, found=None):
    if found is None:
        found = installer.discover_installs()
    paths = {}
    for kind, explicit in (("sh1de", args.sh1_root), ("shcde", args.shc_root)):
        if explicit:
            paths[kind] = explicit.resolve()
        elif len(found[kind]) == 1:
            paths[kind] = Path(found[kind][0])
        else:
            if args.action == "remove" and kind == "sh1de":
                continue
            raise ValueError(f"Expected one {kind} installation, found {len(found[kind])}; supply --{'sh1' if kind == 'sh1de' else 'shc'}-root")
        installer.validate_installation(paths[kind], kind)
    return paths


def require_ready(state):
    failures = [row["label"] + ": " + row["detail"] for row in state["checks"] if row["state"] != "ready"]
    installer.bridge.require(not failures, "Setup needs attention:\n" + "\n".join(failures))


def installed_state(shc, sh1, full=True):
    target = installer.plain_child(shc, "BepInEx/plugins/LandscapeFramework")
    receipt = installer.verify_installed(target)
    pointer = installer.bridge.read_json(target / "content-library.json")
    installer.bridge.require(pointer.get("schema") == 1 and pointer.get("selection") == "current.json", "Unknown installed library pointer")
    store = Path(pointer["library_store"])
    selection = installer.bridge.read_json(installer.plain_child(store, "current.json"))
    library = installer.plain_child(store, selection["library"])
    installer.bridge.require(selection.get("schema") == 1 and installer.bridge.sha_file(library / "library.json") == selection.get("manifest_sha256"),
        "Selected library manifest changed")
    metadata = installer.bridge.read_json(library / "library.json")
    for kind, root in (("sh1de", sh1), ("shcde", shc)):
        installer.bridge.require(Path(metadata["installations"][kind]["root"]).resolve() == root.resolve(), "Library was built for a different game installation: " + kind)
    if full:
        installer.verify_library(library, report=lambda line: print(line, flush=True))
    graphics = installer.bridge.read_json(installer.plain_child(library, metadata["pack"]) / "pack.json")
    config = installer.plain_child(shc, "BepInEx/config/Ensrick.LandscapeFramework.cfg")
    settings = configparser.ConfigParser(interpolation=None)
    settings.read(config, encoding="utf-8-sig")
    editor_settings = {key: settings.getboolean("Prototype", key, fallback=False)
                       for key in ("EnableEditorPresentation", "EnableMixedPlacement")}
    return {"target": str(target), "library": str(library), "source_commit": receipt["source_commit"],
            "graphics": len(graphics["assets"]), "source_summary": metadata.get("source_summary"),
            "config_path": str(config), "config_sha256": installer.bridge.sha_file(config) if config.is_file() else None,
            "editor_settings": editor_settings, "installed": True,
            "content_integrity_verified": full, "campaign_playable": False, "game_launched": False}


def operate(args, package, *, found=None, selection=None):
    if args.action == "export-audio":
        import sh1de_audio_export
        if args.all_banks:
            return sh1de_audio_export.export_all_banks(archive=args.vgmstream_archive, out_dir=args.out_dir,
                                                       shc_root=args.shc_root, store=args.store, library=args.library,
                                                       selection=selection)
        return sh1de_audio_export.export_audio(asset_id=args.asset_id, archive=args.vgmstream_archive, out=args.out,
                                               shc_root=args.shc_root, store=args.store, library=args.library,
                                               selection=selection)
    if args.action == "inventory":
        installer.bridge.require(not args.apishared_archive, "--apishared-archive only applies to setup")
        return sh1de_inventory.inventory(shc_root=args.shc_root, store=args.store, library=args.library)
    paths = roots(args, found)
    shc, sh1 = paths["shcde"], paths.get("sh1de")
    if args.action == "remove":
        installer.bridge.require(not args.apishared_archive, "--apishared-archive only applies to setup")
        installer.remove_framework(shc)
        return {"removed": True, "content_preserved": True, "shared_dependencies_preserved": True}
    state = workflow.inspect(package, sh1, shc)
    if args.action == "check":
        installer.bridge.require(not args.apishared_archive, "Check is read-only; --apishared-archive only applies to setup")
        return state
    dependency = None
    if args.apishared_archive:
        installer.bridge.require(args.action == "setup", "--apishared-archive only applies to setup")
        require_ready({"checks": [row for row in state["checks"] if row["key"] != "apishared"]})
        import installer_dependencies
        receipt = installer.bridge.read_json(package / "build-receipt.json")
        installer.bridge.require(any(row["name"] == "APIShared.dll" and row["sha256"] == installer_dependencies.APISHARED_DLL_SHA256 for row in receipt["dependencies"]),
            "This framework build does not support the pinned APIShared release")
        dependency = installer_dependencies.install_apishared(args.apishared_archive, shc)
        state = workflow.inspect(package, sh1, shc)
    require_ready(state)
    if args.action == "verify":
        return installed_state(shc, sh1)
    if args.action == "update":
        installer.bridge.require(not args.library and not args.store and args.editor == "keep", "Code-only update preserves the existing library and editor settings")
        installer.update_framework(shc, package)
        result = installed_state(shc, sh1, full=False)
        result["code_only_update"] = True
        return result
    installer.bridge.require(not installer.game_running(), "Close both games before setup")
    if args.library:
        cfg = installer.plain_child(shc, "BepInEx/config/Ensrick.LandscapeFramework.cfg")
        if args.editor != "keep":
            workflow.editor_config(cfg.read_text(encoding="utf-8-sig") if cfg.exists() else "", args.editor)
        library = args.library.resolve()
        metadata = installer.bridge.read_json(library / "library.json")
        for kind, root in paths.items():
            installer.bridge.require(Path(metadata["installations"][kind]["root"]).resolve() == root.resolve(), "Library was built for a different game installation: " + kind)
        print("Verifying the existing content library and installing the framework.", flush=True)
        target = installer.install_framework(shc, library, package, report=lambda line: print(line, flush=True))
        warnings = []
        try:
            workflow.configure_editor(shc, args.editor)
        except (OSError, ValueError) as error:
            warnings.append("Framework installed; editor settings need attention: " + str(error))
        result = {"target": str(target), "library": str(library), "warnings": warnings}
    else:
        store = args.store or (Path(state["content_store"]) if state.get("content_store") else Path(os.environ.get("LOCALAPPDATA", Path.home())) / "LandscapeFramework/Content")
        result = workflow.run(package, sh1, shc, store, args.profile,
            installer.bridge.read_json(args.requirements) if args.requirements else None,
            not args.graphics_only, args.editor, catalog_path=args.catalog,
            report=lambda line: print(line, flush=True), stage=lambda number, title: print(f"{number}/4 {title}", flush=True))
    result.update(installed_state(shc, sh1, full=False))
    result["content_integrity_verified"] = True  # install_framework verified every asset before committing.
    result["editor_mode"] = args.editor
    result["dependency"] = dependency
    return result


def write_result(path, result):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".lf-result-", dir=path.parent) as temporary:
        staging = Path(temporary) / "result.json"
        installer.bridge.write_json(staging, result)
        os.replace(staging, path)


def in_batch_entry(path, directory):
    if directory is None or not path.is_relative_to(directory) or path == directory:
        return False
    entry = path.relative_to(directory).parts[0].lower()
    return len(entry) == 64 and all(character in "0123456789abcdef" for character in entry)


def _arguments(argv):
    args = parser().parse_args(argv)
    if args.action == "setup" and not args.library and args.profile == "required" and not args.requirements:
        raise ValueError("--profile required needs --requirements")
    audio = (args.asset_id, args.vgmstream_archive, args.out, args.all_banks, args.out_dir)
    if args.action == "export-audio":
        single = args.asset_id and args.out and not (args.all_banks or args.out_dir)
        batch = args.all_banks and args.out_dir and not (args.asset_id or args.out)
        if not (args.vgmstream_archive and (single or batch)):
            raise ValueError("export-audio needs --vgmstream-archive and either --asset-id with --out or --all-banks with --out-dir")
        if args.apishared_archive or args.sh1_root:
            raise ValueError("export-audio selects an imported library and does not take --apishared-archive or --sh1-root")
    elif any(audio):
        raise ValueError("Audio export options only apply to export-audio")
    return args


def _output_roots(locations, args):
    """Find known inputs before opening any user-selected log or report."""
    action = args.action if args is not None else None
    shc = locations.shc_root
    found = None
    selection = None
    if action in ("inventory", "export-audio") or locations.store or locations.library:
        if not (shc or locations.store or locations.library):
            found = installer.discover_installs()
            if len(found["shcde"]) == 1:
                shc = found["shcde"][0]
        if shc or locations.store or locations.library:
            try:
                selection = sh1de_inventory.select_library(shc_root=shc, store=locations.store, library=locations.library)
            except (OSError, ValueError):
                # Protect the explicit roots and connected pointer even when the
                # ensuing operation must diagnose an invalid selected revision.
                pass

    if selection is None and found is None and not (locations.sh1_root and shc):
        found = installer.discover_installs()
    targets = (shc,) if shc else (found or {}).get("shcde", ())
    exports = [path for path in (locations.library, locations.store) if path is not None]
    if locations.sh1_root is None:
        exports.extend((found or {}).get("sh1de", ()))
    for target in targets or (None,):
        exports.extend(protected_roots(sh1_root=locations.sh1_root, shc_root=target, selection=selection))
    return exports, found, selection


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    # Recover output locations even when the remaining arguments are invalid.
    output = Parser(add_help=False)
    output.add_argument("--log-file", type=Path)
    output.add_argument("--result-file", type=Path)
    output.add_argument("--out", type=Path)
    output.add_argument("--out-dir", type=Path)
    output.add_argument("--vgmstream-archive", type=Path)
    output.add_argument("--store", type=Path)
    output.add_argument("--library", type=Path)
    output.add_argument("--sh1-root", type=Path)
    output.add_argument("--shc-root", type=Path)
    locations, _ = output.parse_known_args(argv)
    arguments_help = io.StringIO()
    args = argument_error = argument_exit = None
    with contextlib.redirect_stdout(arguments_help):
        try:
            args = _arguments(argv)
        except ValueError as error:
            argument_error = str(error)
        except SystemExit as error:
            argument_exit = int(error.code or 0)

    directory = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "LandscapeFramework/Logs"
    stem = "headless-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    log_candidate = locations.log_file or directory / (stem + ".log")
    result_candidate = locations.result_file or log_candidate.with_suffix(".json")
    try:
        blocked_roots, found, selection = _output_roots(locations, args)
        log_path = checked_output(log_candidate, blocked_roots)
        result_path = checked_output(result_candidate, blocked_roots)
    except (OSError, ValueError) as error:
        if sys.stderr is not None:
            print(error, file=sys.stderr)
        return 2
    audio_paths = {path.resolve() for path in (locations.out, locations.vgmstream_archive) if path is not None}
    batch = locations.out_dir.resolve() if locations.out_dir else None
    if (log_path == result_path or audio_paths.intersection((log_path, result_path))
            or any(path == batch or in_batch_entry(path, batch) for path in (log_path, result_path))):
        return 2
    result = {"schema": 1, "success": False, "action": None, "exit_code": 1,
              "log_file": str(log_path), "result_file": str(result_path), "game_launched": False}
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8", buffering=1) as log:
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            print("Unattended setup started " + datetime.now(timezone.utc).isoformat(), flush=True)
            try:
                if argument_error is not None:
                    result["exit_code"] = 2
                    raise ValueError(argument_error)
                if argument_exit is not None:
                    print(arguments_help.getvalue(), end="")
                    raise SystemExit(argument_exit)
                result["action"] = args.action
                bundled = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "framework"
                data = operate(args, (args.framework_package or bundled).resolve(), found=found, selection=selection)
                result["result"] = data
                code = 1 if data.get("ready") is False else 3 if data.get("warnings") else 0
                result.update(success=code == 0, exit_code=code)
            except SystemExit as error:
                result.update(success=error.code == 0, exit_code=int(error.code or 0))
            except Exception as error:
                result["error"] = str(error)
                traceback.print_exc()
            result["gui_modules_loaded"] = any(name == "installer_gui" or name == "tkinter" or name.startswith("tkinter.") for name in sys.modules)
            print(json.dumps(result, indent=2), flush=True)
    write_result(result_path, result)
    return result["exit_code"]
