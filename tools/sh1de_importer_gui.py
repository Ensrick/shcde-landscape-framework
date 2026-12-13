"""Tk frontend for local content import and metadata inspection only."""
from pathlib import Path
import queue
import threading
import traceback
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import sh1de_importer_core as core
import sh1de_importer_theme as theme


PROFILES = {"All graphics and GUI": "all", "European editor resources": "european",
            "Mod requirements": "required"}


class ImporterWindow:
    def __init__(self, window):
        self.window = window
        self.messages = queue.Queue()
        self.controls = []
        self.busy = False
        self.values = {key: tk.StringVar() for key in ("sh1", "shc", "requirements")}
        self.values["store"] = tk.StringVar(value=str(core.default_store()))
        self.profile = tk.StringVar(value="All graphics and GUI")
        self.sources = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value="Ready")
        window.title("SH1:DE Content Importer")
        window.geometry("940x680")
        window.minsize(760, 560)
        shell = ttk.Frame(window, padding=16)
        shell.pack(fill="both", expand=True)
        shell.columnconfigure(1, weight=1)
        shell.rowconfigure(10, weight=1)
        first_input = self.field(shell, 0, "sh1", "SH1:DE installation")
        self.field(shell, 1, "shc", "Crusader:DE installation")
        self.field(shell, 2, "store", "Content store")
        ttk.Label(shell, text="Import profile").grid(row=3, column=0, sticky="w", pady=5, padx=(0, 10))
        profile = ttk.Combobox(shell, textvariable=self.profile, values=tuple(PROFILES), state="readonly")
        profile.grid(row=3, column=1, columnspan=2, sticky="ew", pady=5)
        self.controls.append((profile, "readonly"))
        self.field(shell, 4, "requirements", "Requirements JSON", file=True)
        sources = ttk.Checkbutton(shell, text="Include maps, music, videos, fonts, text and audio source files", variable=self.sources)
        sources.grid(row=5, column=1, columnspan=2, sticky="w", pady=7)
        self.controls.append((sources, "normal"))
        actions = ttk.Frame(shell)
        actions.grid(row=6, column=0, columnspan=3, sticky="ew", pady=7)
        self.button(actions, "Detect games", self.detect).pack(side="left")
        self.button(actions, "Import content", self.import_content).pack(side="right")
        inspection = ttk.Frame(shell)
        inspection.grid(row=7, column=0, columnspan=3, sticky="w", pady=(0, 8))
        self.button(inspection, "Inspect selected store", lambda: self.inspect_content("store")).pack(side="left")
        self.button(inspection, "Inspect connected library", lambda: self.inspect_content("connected")).pack(side="left", padx=6)
        self.button(inspection, "Inspect revision folder…", self.inspect_revision).pack(side="left")
        self.progress = ttk.Progressbar(shell, mode="indeterminate")
        self.progress.grid(row=8, column=0, columnspan=3, sticky="ew", pady=5)
        status_label = ttk.Label(shell, textvariable=self.status, wraplength=850)
        status_label.grid(row=9, column=0, columnspan=3, sticky="w", pady=5)
        shell.bind("<Configure>", lambda event: status_label.configure(wraplength=max(200, event.width - 32)))
        activity = ttk.Frame(shell)
        activity.grid(row=10, column=0, columnspan=3, sticky="nsew")
        self.output = tk.Text(activity, wrap="word", state="disabled", font=("Consolas", 10))
        scroll = ttk.Scrollbar(activity, command=self.output.yview)
        self.output.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.output.pack(fill="both", expand=True)
        self.theme = theme.ThemeManager(window, self.output, ttk.Style(window))
        window.bind("<Alt-i>", lambda event: self.import_content())
        window.bind("<Alt-d>", lambda event: self.detect())
        first_input.focus_set()
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.after(100, self.poll)

    def button(self, parent, label, action):
        button = ttk.Button(parent, text=label, command=action)
        self.controls.append((button, "normal"))
        return button

    def field(self, parent, row, key, label, file=False):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=5, padx=(0, 10))
        entry = ttk.Entry(parent, textvariable=self.values[key])
        entry.grid(row=row, column=1, sticky="ew", pady=5)
        self.controls.append((entry, "normal"))
        def browse():
            selected = (filedialog.askopenfilename(parent=self.window, title=label, filetypes=[("JSON", "*.json")]) if file
                        else filedialog.askdirectory(parent=self.window, title=label, mustexist=key != "store"))
            if selected:
                self.values[key].set(selected)
        self.button(parent, "Choose…", browse).grid(row=row, column=2, padx=(8, 0), pady=5)
        return entry

    def start(self, action):
        if self.busy:
            return
        self.busy = True
        for control, _ in self.controls:
            control.configure(state="disabled")
        self.progress.start(15)
        def run():
            try:
                action()
            except Exception as error:
                self.messages.put(("log", traceback.format_exc()))
                self.messages.put(("error", str(error)))
            finally:
                self.messages.put(("done", None))
        try:
            threading.Thread(target=run, daemon=True).start()
        except Exception as error:
            self.messages.put(("log", traceback.format_exc()))
            self.messages.put(("error", str(error)))
            self.messages.put(("done", None))

    def detect(self):
        if self.busy:
            return
        self.status.set("Detecting Steam installations")
        self.start(lambda: self.messages.put(("detected", core.detect_installs())))

    def import_content(self):
        if self.busy:
            return
        fields = {key: value.get().strip() for key, value in self.values.items()}
        profile = PROFILES[self.profile.get()]
        sources = self.sources.get()
        missing = next((label for key, label in (("sh1", "SH1:DE installation"), ("shc", "Crusader:DE installation"), ("store", "content store")) if not fields[key]), None)
        if missing or (profile == "required" and not fields["requirements"]):
            messagebox.showinfo("Choose import inputs", "Choose the " + (missing or "requirements JSON for this profile") + ".", parent=self.window)
            return
        self.status.set("Importing content")
        def task():
            result = core.import_content(sh1_root=Path(fields["sh1"]), shc_root=Path(fields["shc"]),
                store=Path(fields["store"]), profile=profile,
                requirements=Path(fields["requirements"]) if profile == "required" else None,
                include_sources=sources, report=lambda text: self.messages.put(("log", str(text))))
            self.messages.put(("result", result))
        self.start(task)

    def inspect_content(self, selection):
        if self.busy:
            return
        key, argument, label = {"store": ("store", "store", "content store"),
                                "connected": ("shc", "shc_root", "Crusader:DE installation")}[selection]
        selected = self.values[key].get().strip()
        if not selected:
            messagebox.showinfo("Choose inspection input", "Choose the " + label + ".", parent=self.window)
            return
        self.inspect({argument: Path(selected)})

    def inspect_revision(self):
        if self.busy:
            return
        selected = filedialog.askdirectory(parent=self.window, title="Choose library revision folder", mustexist=True)
        if selected:
            self.inspect({"library": Path(selected)})

    def inspect(self, arguments):
        self.status.set("Reading library metadata")
        self.start(lambda: self.messages.put(("result", core.inspect_content(**arguments))))

    def log(self, text):
        text = str(text)
        self.output.configure(state="normal")
        self.output.insert("end", text + "\n")
        self.output.see("end")
        self.output.configure(state="disabled")

    def show_result(self, result):
        if not result["ready"]:
            self.log(result["reason"])
            self.status.set(result["reason"])
            return
        self.log("Library: " + result["library"])
        self.log(f"Profile: {result.get('profile') or 'not recorded'}")
        counts = result["counts"]
        self.log(f"Records: {counts['total']:,}")
        for category, count in sorted(counts["by_category"].items()):
            self.log(f"  {category}: {count:,}")
        self.log("Formats: " + "; ".join(f"{name}: {count:,}" for name, count in sorted(counts["by_format"].items())))
        self.log(f"Requires conversion: {counts['requires_conversion']:,}")
        for category, count in sorted(counts["conversion_by_category"].items()):
            self.log(f"  {category}: {count:,}")
        for key, label, details in (("unavailable", "Unavailable graphics", "by_reason"), ("excluded", "Excluded source files", "by_extension")):
            entry = result["availability"][key]
            self.log(label + ": " + (f"{entry['count']:,}" if entry["recorded"] else "not recorded"))
            if entry["recorded"]:
                for name, count in sorted(entry[details].items()):
                    self.log(f"  {name}: {count:,}")
        if not result["availability"]["source_pack_recorded"]:
            self.log("No source pack is recorded in this library.")
        self.log("Asset files verified." if result.get("asset_payloads_verified") else "Metadata-only inspection; asset files remain unverified.")
        self.log("Runtime playback and playable map support are not checked.")
        self.status.set("Import complete" if result.get("imported") else "Inventory complete")

    def poll(self):
        while not self.messages.empty():
            kind, value = self.messages.get_nowait()
            if kind == "log":
                self.log(value)
                self.status.set(value.strip().splitlines()[-1][:180] if value.strip() else "")
            elif kind == "detected":
                for key, game, label in (("sh1", "sh1de", "SH1:DE"), ("shc", "shcde", "Crusader:DE")):
                    paths = value[game]
                    if not self.values[key].get().strip() and len(paths) == 1:
                        self.values[key].set(paths[0])
                    self.log(label + ": " + ("; ".join(paths) if paths else "no installation detected"))
                self.status.set("Choose any missing or ambiguous installation paths, then import or inspect content")
            elif kind == "result":
                self.show_result(value)
            elif kind == "error":
                self.status.set("Stopped: " + value[:280])
                self.log("Stopped: " + value)
                messagebox.showerror("Content operation stopped", value[:1800], parent=self.window)
            elif kind == "done":
                self.busy = False
                self.progress.stop()
                for control, state in self.controls:
                    control.configure(state=state)
        self.window.after(100, self.poll)

    def close(self):
        if self.busy:
            messagebox.showinfo("Operation in progress", "Wait for the current operation to finish before closing.", parent=self.window)
        else:
            self.theme.close()
            self.window.destroy()


def main():
    window = tk.Tk()
    app = ImporterWindow(window)
    app.detect()
    window.mainloop()


if __name__ == "__main__":
    main()
