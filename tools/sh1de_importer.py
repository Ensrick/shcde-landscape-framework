"""SH1:DE Content Importer: GUI by default, content-only unattended commands.

``--headless`` commands never import Tk. Exit codes:
0 success, 1 operation failed/unavailable, 2 invalid arguments/output locations.
No framework install, update, remove, dependency setup or game launch route exists.
"""
from pathlib import Path
import argparse
import contextlib
from datetime import datetime, timezone
import json
import sys
import tempfile
import traceback
import uuid


class UsageError(ValueError):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(message)

    def _print_message(self, message, file=None):
        # A windowed PyInstaller EXE has no console streams.
        if message and file is not None:
            file.write(message)


def parser():
    result = Parser(description=__doc__, allow_abbrev=False)
    result.add_argument("action", choices=("detect", "import", "inventory", "verify-requirements", "export-audio",
                                           "prepare-proton-pointer"))
    result.add_argument("--sh1-root", type=Path)
    result.add_argument("--shc-root", type=Path)
    selection = result.add_mutually_exclusive_group()
    selection.add_argument("--store", type=Path)
    selection.add_argument("--library", type=Path)
    result.add_argument("--profile", choices=("all", "european", "required"))
    result.add_argument("--requirements", type=Path)
    result.add_argument("--catalog", type=Path)
    result.add_argument("--graphics-only", action="store_true")
    result.add_argument("--asset-id")
    result.add_argument("--all-banks", action="store_true")
    result.add_argument("--vgmstream-archive", type=Path)
    result.add_argument("--proton-prefix", type=Path)
    result.add_argument("--out", type=Path)
    result.add_argument("--out-dir", type=Path)
    result.add_argument("--log-file", type=Path)
    result.add_argument("--result-file", type=Path)
    return result


def _arguments(argv):
    args = parser().parse_args(argv)
    importing = args.action == "import"
    audio = args.action == "export-audio"
    verifying = args.action == "verify-requirements"
    proton_pointer = args.action == "prepare-proton-pointer"
    if proton_pointer and (args.store is None or args.proton_prefix is None or args.shc_root is not None):
        raise UsageError("prepare-proton-pointer needs --store and --proton-prefix")
    if not proton_pointer and args.proton_prefix is not None:
        raise UsageError("--proton-prefix applies only to prepare-proton-pointer")
    if args.requirements and not (importing or verifying):
        raise UsageError("Requirements apply only to import or verify-requirements")
    if verifying and not args.requirements:
        raise UsageError("verify-requirements needs --requirements")
    if verifying and sum(value is not None for value in (args.shc_root, args.store, args.library)) > 1:
        raise UsageError("Choose only one of --shc-root, --store or --library")
    if not importing and any((args.profile, args.catalog, args.graphics_only, args.sh1_root)):
        raise UsageError("Source/profile options apply only to import")
    if importing and args.library:
        raise UsageError("Import builds an independent --store; --library only selects an existing revision")
    if importing and args.profile == "required" and not args.requirements:
        raise UsageError("--profile required needs --requirements")
    if not audio and any((args.asset_id, args.all_banks, args.vgmstream_archive, args.out, args.out_dir)):
        raise UsageError("Audio options apply only to export-audio")
    if audio:
        single = bool(args.asset_id and args.out and not (args.all_banks or args.out_dir))
        batch = bool(args.all_banks and args.out_dir and not (args.asset_id or args.out))
        if not args.vgmstream_archive or not (single or batch):
            raise UsageError("export-audio needs --vgmstream-archive and either --asset-id with --out or --all-banks with --out-dir")
    if args.action == "detect" and any((args.shc_root, args.store, args.library)):
        raise UsageError("detect discovers installations; select roots on import or inventory")
    return args


def _locations(argv):
    # Recover only location flags so an invalid command can still get a safe
    # error receipt. This parser cannot dispatch any operation.
    output = Parser(add_help=False, allow_abbrev=False)
    for name in ("sh1-root", "shc-root", "store", "library", "requirements", "catalog", "vgmstream-archive",
                 "proton-prefix", "out", "out-dir", "log-file", "result-file"):
        output.add_argument("--" + name, type=Path)
    return output.parse_known_args(argv)[0]


def _output_roots(locations, action, core):
    from sh1de_output_paths import protected_roots
    found = core.detect_installs()
    roots = [path for path in (locations.sh1_root, locations.shc_root, locations.store, locations.library,
             locations.requirements, locations.catalog, locations.vgmstream_archive, locations.proton_prefix,
             locations.out, locations.out_dir) if path is not None]
    selection = None
    if action in ("inventory", "verify-requirements", "export-audio") or locations.store or locations.library:
        try:
            selection = core.inventory.select_library(shc_root=locations.shc_root, store=locations.store, library=locations.library)
        except (OSError, ValueError):
            pass  # Explicit roots and raw installed pointers remain protected.
    sources = [locations.sh1_root] if locations.sh1_root is not None else found.get("sh1de", [])
    targets = [locations.shc_root] if locations.shc_root is not None else found.get("shcde", [])
    roots.extend(sources)
    for target in targets or [None]:
        roots.extend(protected_roots(sh1_root=locations.sh1_root, shc_root=target, selection=selection))
    # Even malformed commands must not create sidecars inside the default content store.
    roots.append(core.default_store())
    return tuple(roots)


def _operate(args, core):
    if args.action == "detect":
        found = core.detect_installs()
        return {"ready": True, "installations": found, "unique_pair_available": all(len(found[k]) == 1 for k in ("sh1de", "shcde")),
                "ownership_verified": False, "game_launched": False}
    if args.action == "import":
        return core.import_content(sh1_root=args.sh1_root, shc_root=args.shc_root, store=args.store,
            profile=args.profile or "all", requirements=args.requirements, catalog=args.catalog,
            include_sources=not args.graphics_only, report=lambda line: print(line, flush=True))
    if args.action == "inventory":
        return core.inspect_content(shc_root=args.shc_root, store=args.store, library=args.library)
    if args.action == "verify-requirements":
        from sh1de_requirements import verify_requirements
        return verify_requirements(requirements=args.requirements, shc_root=args.shc_root,
                                   store=args.store, library=args.library)
    if args.action == "prepare-proton-pointer":
        from sh1de_proton_pointer import prepare_pointer
        return prepare_pointer(store=args.store, prefix=args.proton_prefix)
    import sh1de_audio_export as audio
    if args.all_banks:
        return audio.export_all_banks(archive=args.vgmstream_archive, out_dir=args.out_dir,
            shc_root=args.shc_root, store=args.store, library=args.library)
    return audio.export_audio(asset_id=args.asset_id, archive=args.vgmstream_archive, out=args.out,
        shc_root=args.shc_root, store=args.store, library=args.library)


def _console(message):
    if sys.stderr is not None:
        print(message, file=sys.stderr)


def headless(argv, dispatch_error=None):
    import sh1de_importer_core as core
    from sh1de_output_paths import checked_output
    try:
        args = None
        argument_error = dispatch_error
        try:
            args = _arguments(argv)
        except UsageError as error:
            argument_error = str(error)
        locations = _locations(argv)
        roots = _output_roots(locations, args.action if args is not None else None, core)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8]
        logs = Path(tempfile.gettempdir()) / "SH1DEContentImporterLogs"
        log_path = checked_output(locations.log_file or logs / (stamp + ".log"), roots)
        result_path = checked_output(locations.result_file or logs / (stamp + ".json"), roots)
        if log_path.is_relative_to(result_path) or result_path.is_relative_to(log_path):
            raise UsageError("Log and result paths must be distinct and cannot contain one another")
        if log_path.exists() or result_path.exists():
            raise UsageError("Choose fresh log and result files; existing evidence is preserved")
    except (OSError, ValueError, TypeError) as error:
        _console("SH1:DE Content Importer: " + str(error))
        return 2
    result = {"schema": 1, "tool": "SH1:DE Content Importer", "dispatch": "headless",
              "frozen": bool(getattr(sys, "frozen", False)), "success": False, "exit_code": 1,
              "action": args.action if args is not None else None, "log_file": str(log_path), "result_file": str(result_path),
              "game_launched": False, "framework_installed": False}
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("x", encoding="utf-8", buffering=1) as log:
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            print("Content-only operation started " + datetime.now(timezone.utc).isoformat(), flush=True)
            try:
                if argument_error:
                    result["exit_code"] = 2
                    raise UsageError(argument_error)
                data = _operate(args, core)
                result["result"] = data
                result.update(success=data.get("ready") is not False, exit_code=0 if data.get("ready") is not False else 1)
            except Exception as error:
                result["error"] = str(error)
                traceback.print_exc()
            result["gui_modules_loaded"] = any(name in ("sh1de_importer_gui", "installer_gui", "tkinter") or name.startswith("tkinter.") for name in sys.modules)
            print(json.dumps(result, indent=2), flush=True)
            core.installer.bridge.write_json(result_path, result)
    _console("SH1:DE Content Importer result: " + str(result_path))
    return result["exit_code"]


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        from sh1de_importer_gui import main as gui_main
        value = gui_main()
        return 0 if value is None else value
    if argv == ["--help"] or argv == ["--headless", "--help"]:
        if sys.stdout is not None:
            print(parser().format_help())
        return 0
    try:
        if argv[:1] == ["--headless"]:
            return headless(argv[1:])
        return headless(argv, "Commands require the --headless prefix; run without arguments for the GUI")
    except Exception as error:
        # Also protects a windowed bootloader from showing an exception dialog.
        # Never invent an unchecked fatal-log destination when path validation failed.
        _console("SH1:DE Content Importer failed: " + str(error))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
