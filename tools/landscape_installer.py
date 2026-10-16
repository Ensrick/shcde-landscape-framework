"""Windows graphical entry point; also used by the standalone executable."""
from pathlib import Path
import argparse
import os
import queue
import sys
import threading
import contextlib
import tempfile
import traceback
import tkinter as tk
from tkinter import filedialog, ttk, messagebox

import local_installer as installer


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--framework-package", type=Path)
    args = parser.parse_args()
    bundled = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "framework"
    package = args.framework_package or bundled
    window = tk.Tk()
    window.title("Landscape Framework — local content installer (prototype)")
    window.geometry("850x640")
    window.minsize(720, 600)
    frame = ttk.Frame(window, padding=18)
    frame.pack(fill="both", expand=True)
    frame.columnconfigure(1, weight=1)
    ttk.Label(frame, text="Use your installed SH1:DE graphics in Landscape Framework", font=("Segoe UI", 14)).grid(row=0, column=0, columnspan=3, sticky="w")
    ttk.Label(frame, text="Requires both Steam games. Conversion stays on this computer; mods share resource references.\nThe SHC runtime checks both Steam subscriptions. No Steam login is requested.", wraplength=790).grid(row=1, column=0, columnspan=3, sticky="w", pady=(8, 16))
    values = {}
    def field(row, key, label, default="", file=False):
        values[key] = tk.StringVar(value=default)
        ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=5)
        ttk.Entry(frame, textvariable=values[key]).grid(row=row, column=1, sticky="ew")
        def browse():
            path = filedialog.askopenfilename(filetypes=[("Mod resource requirements", "*.json")]) if file else filedialog.askdirectory()
            if path:
                values[key].set(path)
        ttk.Button(frame, text="Browse…", command=browse).grid(row=row, column=2, padx=(8, 0))
    field(2, "sh1", "SH1:DE folder")
    field(3, "shc", "SHC:DE folder")
    field(4, "store", "Local content storage", str(Path(os.environ.get("LOCALAPPDATA", Path.home())) / "LandscapeFramework/Content"))
    profile = tk.StringVar(value="European starter")
    ttk.Label(frame, text="Resources to convert").grid(row=5, column=0, sticky="w")
    ttk.Combobox(frame, textvariable=profile, state="readonly", values=("European starter", "All graphics and GUI", "Required by a mod")).grid(row=5, column=1, sticky="ew", pady=6)
    field(6, "requirements", "Mod requirements (optional)", file=True)
    field(7, "library", "Generated library folder")
    ttk.Label(frame, text="Prototype: six European terrain/tree tools have a native adapter; in-game acceptance and birch pose mapping are pending.\nLocal conversion avoids bundling SH1 assets; it does not establish publisher permission for cross-game reuse.", wraplength=790).grid(row=8, column=0, columnspan=3, sticky="w", pady=12)
    controls = ttk.Frame(frame)
    controls.grid(row=9, column=0, columnspan=3, sticky="ew")
    progress = ttk.Progressbar(frame, mode="indeterminate")
    progress.grid(row=10, column=0, columnspan=3, sticky="ew", pady=10)
    output = tk.Text(frame, height=10, wrap="word", state="disabled", font=("Consolas", 10))
    output.grid(row=11, column=0, columnspan=3, sticky="nsew")
    frame.rowconfigure(11, weight=1)
    messages = queue.Queue()
    buttons = []
    busy = False
    def log(text):
        output.configure(state="normal")
        output.insert("end", str(text) + "\n")
        output.see("end")
        output.configure(state="disabled")
    def start(action):
        nonlocal busy
        if busy:
            return
        busy = True
        for button in buttons:
            button.configure(state="disabled")
        progress.start()
        def run():
            try:
                messages.put(("result", action()))
            except Exception as error:
                messages.put(("error", f"{type(error).__name__}: {error}"))
            finally:
                messages.put(("done", None))
        threading.Thread(target=run, daemon=True).start()
    def detect():
        def task():
            found = installer.discover_installs()
            for game in ("sh1de", "shcde"):
                if found[game]:
                    messages.put(("field", ("sh1" if game == "sh1de" else "shc", found[game][0])))
            return "Detection complete. Check the folders, then build the local library."
        start(task)
    def build():
        # Snapshot Tk values on its owning thread; the worker never touches Tk.
        fields = {key: value.get() for key, value in values.items()}
        selected = {"European starter": "european", "All graphics and GUI": "all", "Required by a mod": "required"}[profile.get()]
        def task():
            requirements = installer.bridge.read_json(Path(fields["requirements"])) if fields["requirements"] else None
            result = installer.build_library(Path(fields["sh1"]), Path(fields["shc"]), Path(fields["store"]),
                selected, requirements, report=lambda message: messages.put(("result", message)))
            messages.put(("field", ("library", str(result))))
            return "Verified local library built. You can now install the framework with its library reference."
        start(task)
    def install():
        shc, library = Path(values["shc"].get()), Path(values["library"].get())
        def task():
            destination = installer.install_framework(shc, library, package)
            return f"Framework installed: {destination}\nImported resources remain in local storage. The experimental editor preview stays disabled by default."
        start(task)
    for label, action in (("Detect games", detect), ("Build local library", build), ("Install framework", install)):
        button = ttk.Button(controls, text=label, command=action)
        button.pack(side="left", padx=(0, 8))
        buttons.append(button)
    def poll():
        nonlocal busy
        while not messages.empty():
            kind, value = messages.get_nowait()
            if kind == "field":
                values[value[0]].set(value[1])
            elif kind == "done":
                busy = False
                progress.stop()
                for button in buttons:
                    button.configure(state="normal")
            else:
                log(value)
        window.after(100, poll)
    def close():
        if busy:
            messagebox.showinfo("Conversion in progress", "Wait for the current operation to finish before closing.")
        else:
            window.destroy()
    window.protocol("WM_DELETE_WINDOW", close)
    poll()
    detect()
    window.mainloop()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--cli"]:
        sys.argv.pop(1)
        # Windowed executables have no stdout/stderr. Always retain diagnostics
        # for CLI automation rather than turning failures into silent exit codes.
        log_path = Path(tempfile.gettempdir()) / "LandscapeFrameworkInstaller-cli.log"
        if sys.argv[1:2] == ["--log-file"]:
            if len(sys.argv) < 3:
                raise SystemExit(2)
            log_path = Path(sys.argv[2])
            del sys.argv[1:3]
        with log_path.open("a", encoding="utf-8", buffering=1) as log:
            with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                try:
                    result = installer.main()
                except Exception:
                    traceback.print_exc()
                    result = 1
        raise SystemExit(result)
    main()
