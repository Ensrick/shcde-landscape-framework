"""Standalone setup dispatcher. Scripted operations never import the GUI."""
from pathlib import Path
import contextlib
import sys
import tempfile
import traceback


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["--headless"]:
        try:
            import installer_headless
            return installer_headless.main(argv[1:])
        except Exception:
            # Never let the windowed bootloader show an exception dialog during
            # unattended work, even if a requested output location is unwritable.
            try:
                with (Path(tempfile.gettempdir()) / "LandscapeFrameworkInstaller-fatal.log").open("a", encoding="utf-8") as log:
                    traceback.print_exc(file=log)
            except OSError:
                pass
            return 1
    if argv[:1] == ["--cli"]:
        # Preserve the original developer CLI, including its windowed EXE log.
        import local_installer
        argv.pop(0)
        log_path = Path(tempfile.gettempdir()) / "LandscapeFrameworkInstaller-cli.log"
        if argv[:1] == ["--log-file"]:
            if len(argv) < 2:
                return 2
            log_path = Path(argv[1])
            del argv[:2]
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("a", encoding="utf-8", buffering=1) as log:
            with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                sys.argv[1:] = argv
                try:
                    return local_installer.main()
                except Exception:
                    traceback.print_exc()
                    return 1
    import installer_gui
    sys.argv[1:] = argv
    installer_gui.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
