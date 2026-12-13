"""Guided Windows setup; also the standalone executable's entry point."""
from pathlib import Path
import argparse
import contextlib
from datetime import datetime
import os
import queue
import sys
import tempfile
import threading
import traceback
import webbrowser
import tkinter as tk
from tkinter import filedialog, ttk, messagebox

import local_installer as installer
import setup_workflow as workflow
import sh1de_inventory


class SetupWindow:
    def __init__(self, window, package):
        self.window, self.package = window, package
        self.messages = queue.Queue()
        self.busy = False
        self.ready = False
        self.detected = {}
        self.controls = []
        self.log_lines = []
        self.log_file = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "LandscapeFramework/Logs" / ("setup-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".log")
        self.values = {key: tk.StringVar() for key in ("sh1", "shc", "requirements")}
        self.default_store = str(Path(os.environ.get("LOCALAPPDATA", Path.home())) / "LandscapeFramework/Content")
        self.auto_store = None
        self.values["store"] = tk.StringVar(value=self.default_store)
        self.profile = tk.StringVar(value="All SH1 graphics and GUI")
        self.sources = tk.BooleanVar(value=True)
        self.editor_mode = tk.StringVar(value="Keep current settings (off on first install)")
        self.status = tk.StringVar(value="Finding your games and checking setup…")
        self.stage = tk.StringVar(value="Ready to check your installation")
        self.installed = tk.StringVar(value="")
        self.dependency_detail = tk.StringVar(value="Select a check below to see details. Links open the official dependency project pages.")
        window.title("Landscape Framework — SH1 content setup")
        window.geometry("1000x820")
        window.minsize(900, 760)
        style = ttk.Style()
        if "vista" in style.theme_names():
            style.theme_use("vista")
        style.configure("Title.TLabel", font=("Segoe UI", 19, "bold"))
        style.configure("Heading.TLabel", font=("Segoe UI", 11, "bold"))
        style.configure("TButton", padding=(10, 5))
        shell = ttk.Frame(window, padding=20)
        shell.pack(fill="both", expand=True)
        ttk.Label(shell, text="Bring your SH1 content into Crusader", style="Title.TLabel").pack(anchor="w")
        ttk.Label(shell, text="Landscape Framework 0.3 • Uses your installed copies of both games • No Steam login required").pack(anchor="w", pady=(5, 16))
        self.tabs = ttk.Notebook(shell)
        self.tabs.pack(fill="both", expand=True)
        self.setup_tab = ttk.Frame(self.tabs, padding=16)
        self.content_tab = ttk.Frame(self.tabs, padding=16)
        self.activity_tab = ttk.Frame(self.tabs, padding=12)
        for tab, title in ((self.setup_tab, "1  Games & requirements"), (self.content_tab, "2  Content & editor"), (self.activity_tab, "Activity")):
            self.tabs.add(tab, text=title)
        self.build_setup()
        self.build_content()
        self.build_activity()
        ttk.Separator(shell).pack(fill="x", pady=(14, 10))
        ttk.Label(shell, textvariable=self.stage, style="Heading.TLabel").pack(anchor="w")
        self.progress = ttk.Progressbar(shell, mode="indeterminate")
        self.progress.pack(fill="x", pady=(7, 8))
        status_label = ttk.Label(shell, textvariable=self.status, wraplength=840)
        status_label.pack(anchor="w")
        shell.bind("<Configure>", lambda event: status_label.configure(wraplength=max(300, event.width - 40)))
        actions = ttk.Frame(shell)
        actions.pack(fill="x", pady=(12, 0))
        self.remove_button = self.button(actions, "Remove framework…", self.remove)
        self.remove_button.pack(side="left")
        self.check_button = self.button(actions, "Recheck setup", self.detect)
        self.check_button.pack(side="right", padx=(8, 0))
        self.install_button = self.button(actions, "Convert content & install", self.install)
        self.install_button.pack(side="right")
        self.install_button.configure(state="disabled")
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.after(100, self.poll)

    def button(self, parent, label, action):
        button = ttk.Button(parent, text=label, command=action)
        self.controls.append((button, "normal"))
        return button

    def field(self, parent, row, key, label, file=False):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=(8, 4))
        entry = ttk.Entry(parent, textvariable=self.values[key])
        entry.grid(row=row + 1, column=0, sticky="ew", padx=(0, 8))
        self.controls.append((entry, "normal"))
        def browse():
            path = (filedialog.askopenfilename(parent=self.window, title=label, filetypes=[("Mod requirements", "*.json")]) if file
                    else filedialog.askdirectory(parent=self.window, title=label, mustexist=key != "store"))
            if path:
                self.values[key].set(path)
                if key in ("sh1", "shc"):
                    self.detect()
        self.button(parent, "Choose folder…" if not file else "Choose file…", browse).grid(row=row + 1, column=1)
        if key in ("sh1", "shc"):
            entry.bind("<Return>", lambda event: self.detect())
            self.values[key].trace_add("write", lambda *_: self.invalidate())

    def build_setup(self):
        tab = self.setup_tab
        tab.columnconfigure(0, weight=1)
        self.field(tab, 0, "sh1", "Stronghold: Definitive Edition — source")
        self.field(tab, 2, "shc", "Stronghold Crusader: Definitive Edition — destination")
        ttk.Label(tab, text="Setup checks", style="Heading.TLabel").grid(row=4, column=0, columnspan=2, sticky="w", pady=(16, 7))
        self.checks = ttk.Treeview(tab, columns=("component", "status"), show="headings", height=8, selectmode="browse")
        self.checks.heading("component", text="Component")
        self.checks.heading("status", text="Status")
        self.checks.column("component", width=460, stretch=True)
        self.checks.column("status", width=150, stretch=False)
        self.checks.grid(row=5, column=0, columnspan=2, sticky="nsew")
        tab.rowconfigure(5, weight=1)
        self.checks.bind("<<TreeviewSelect>>", self.show_detail)
        ttk.Label(tab, textvariable=self.dependency_detail, wraplength=855).grid(row=6, column=0, columnspan=2, sticky="w", pady=(8, 6))
        links = ttk.Frame(tab)
        links.grid(row=7, column=0, columnspan=2, sticky="w")
        for label, key in (("BepInEx instructions", "bepinex"), ("Get Script Extender", "extender"), ("Get APIShared", "apishared")):
            ttk.Button(links, text=label, command=lambda key=key: webbrowser.open(workflow.LINKS[key])).pack(side="left", padx=(0, 8))
        ttk.Label(tab, textvariable=self.installed, wraplength=855).grid(row=8, column=0, columnspan=2, sticky="w", pady=(8, 0))

    def build_content(self):
        canvas = tk.Canvas(self.content_tab, highlightthickness=0)
        scroll = ttk.Scrollbar(self.content_tab, command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        tab = ttk.Frame(canvas)
        embedded = canvas.create_window((0, 0), window=tab, anchor="nw")
        tab.bind("<Configure>", lambda event: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(embedded, width=event.width))
        tab.columnconfigure(0, weight=1)
        ttk.Label(tab, text="What would you like to import?", style="Heading.TLabel").grid(row=0, column=0, columnspan=2, sticky="w")
        profiles = ("All SH1 graphics and GUI", "European editor resources", "A mod's resource list")
        profile = ttk.Combobox(tab, textvariable=self.profile, values=profiles, state="readonly")
        profile.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 6))
        self.controls.append((profile, "readonly"))
        source = ttk.Checkbutton(tab, text="Also import maps, music, videos, fonts, text and audio source files", variable=self.sources)
        source.grid(row=2, column=0, columnspan=2, sticky="w")
        self.controls.append((source, "normal"))
        ttk.Label(tab, text="All graphics includes buildings, units and animation frames. Full conversion can take a while and use several GB.\nSH1 files are copied or converted locally; the originals stay intact.", wraplength=780).grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 10))
        self.field(tab, 4, "store", "Content storage (outside both games)")
        self.field(tab, 6, "requirements", "Mod resource list (only for “A mod's resource list”)", file=True)
        ttk.Label(tab, text="European editor prototype", style="Heading.TLabel").grid(row=8, column=0, columnspan=2, sticky="w", pady=(16, 6))
        modes = ("Keep current settings (off on first install)", "Enable experimental mixed editor", "Disable experimental mixed editor")
        mode = ttk.Combobox(tab, textvariable=self.editor_mode, values=modes, state="readonly")
        mode.grid(row=9, column=0, columnspan=2, sticky="ew")
        self.controls.append((mode, "readonly"))
        ttk.Label(tab, text="The European dropdown selects future terrain/tree placement. Previously placed content keeps its appearance.\nThis adapter still needs in-game acceptance; keep backups of maps used for testing.", wraplength=780).grid(row=10, column=0, columnspan=2, sticky="w", pady=(7, 12))
        notice = ttk.LabelFrame(tab, text="Content availability", padding=10)
        notice.grid(row=11, column=0, columnspan=2, sticky="ew")
        ttk.Label(notice, text="Available import: graphics, original maps, music, media and embedded audio data.\nStill in development: playable map/campaign conversion, audio playback selection,\nand separate European/Crusader appearances for the Lord, Swordsman and Knight.\nImporting source files does not make SH1 missions playable in Crusader.", wraplength=760).pack(anchor="w")
        self.button(notice, "View installed content", self.inventory).pack(anchor="w", pady=(8, 0))
        ttk.Label(notice, text="Reads the connected library metadata without importing content or checking asset files.", wraplength=760).pack(anchor="w", pady=(4, 0))

    def build_activity(self):
        self.output = tk.Text(self.activity_tab, wrap="word", state="disabled", font=("Consolas", 10))
        scroll = ttk.Scrollbar(self.activity_tab, command=self.output.yview)
        self.output.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        ttk.Button(self.activity_tab, text="Save activity log…", command=self.save_log).pack(side="bottom", anchor="w", pady=(8, 0))
        self.output.pack(fill="both", expand=True)

    def invalidate(self):
        self.ready = False
        if hasattr(self, "install_button"):
            self.install_button.configure(state="disabled")

    def show_detail(self, event=None):
        selected = self.checks.selection()
        if selected and selected[0] in self.detected:
            self.dependency_detail.set(self.detected[selected[0]]["detail"])

    def log(self, text):
        self.log_lines.append(str(text))
        try:
            self.log_file.parent.mkdir(parents=True, exist_ok=True)
            with self.log_file.open("a", encoding="utf-8") as stream:
                stream.write(str(text) + "\n")
        except OSError:
            pass  # An unwritable log must not invalidate a verified installation.
        self.output.configure(state="normal")
        self.output.insert("end", str(text) + "\n")
        self.output.see("end")
        self.output.configure(state="disabled")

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
        threading.Thread(target=run, daemon=True).start()

    def detect(self):
        sh1, shc = self.values["sh1"].get().strip(), self.values["shc"].get().strip()
        self.stage.set("Checking your games and requirements")
        def task():
            self.messages.put(("inspection", workflow.inspect(self.package, sh1 or None, shc or None)))
        self.start(task)

    def inventory(self):
        if self.busy:
            return
        shc = self.values["shc"].get().strip()
        if not shc:
            self.tabs.select(self.setup_tab)
            messagebox.showinfo("Choose Crusader", "Choose your Stronghold Crusader: Definitive Edition folder to view its connected content library.", parent=self.window)
            return
        self.tabs.select(self.activity_tab)
        self.stage.set("Reading imported content metadata")
        def task():
            self.messages.put(("inventory", sh1de_inventory.inventory(shc_root=Path(shc))))
        self.start(task)

    def install(self):
        fields = {key: value.get().strip() for key, value in self.values.items()}
        profile = {"All SH1 graphics and GUI": "all", "European editor resources": "european", "A mod's resource list": "required"}[self.profile.get()]
        mode = {"Keep current settings (off on first install)": "keep", "Enable experimental mixed editor": "enable", "Disable experimental mixed editor": "disable"}[self.editor_mode.get()]
        sources = self.sources.get()
        if profile == "required" and not fields["requirements"]:
            self.tabs.select(self.content_tab)
            messagebox.showinfo("Choose a mod resource list", "Choose the requirements JSON supplied by the mod, or select All SH1 graphics and GUI.", parent=self.window)
            return
        if not fields["store"]:
            self.tabs.select(self.content_tab)
            messagebox.showinfo("Choose content storage", "Choose a folder outside both game installations for the converted content.", parent=self.window)
            return
        self.tabs.select(self.activity_tab)
        def task():
            requirements = installer.bridge.read_json(Path(fields["requirements"])) if profile == "required" else None
            result = workflow.run(self.package, Path(fields["sh1"]), Path(fields["shc"]), Path(fields["store"]),
                profile, requirements, sources, mode,
                report=lambda text: self.messages.put(("log", text)),
                stage=lambda number, title: self.messages.put(("stage", f"{number}/4  {title}")))
            self.messages.put(("installed", result))
        self.start(task)

    def remove(self):
        shc = self.values["shc"].get().strip()
        if not shc or not messagebox.askyesno("Remove Landscape Framework?", "Remove the framework plugin from Crusader?\n\nYour imported content library, map files, settings and other mods will be kept.", parent=self.window):
            return
        def task():
            installer.remove_framework(Path(shc))
            self.messages.put(("removed", None))
        self.start(task)

    def save_log(self):
        path = filedialog.asksaveasfilename(parent=self.window, title="Save setup activity", defaultextension=".log", filetypes=[("Activity log", "*.log")])
        if path:
            try:
                Path(path).write_text("\n".join(self.log_lines) + "\n", encoding="utf-8")
            except OSError as error:
                messagebox.showerror("Could not save log", str(error), parent=self.window)

    def poll(self):
        while not self.messages.empty():
            kind, value = self.messages.get_nowait()
            if kind == "inspection":
                detected_store = value.get("content_store")
                if detected_store and self.values["store"].get() in ("", self.default_store, self.auto_store):
                    self.values["store"].set(detected_store)
                    self.auto_store = detected_store
                for key, game in (("sh1", "sh1de"), ("shc", "shcde")):
                    self.values[key].set(value["paths"][game])
                self.ready = value["ready"]
                self.installed.set(value["installed"])
                self.checks.delete(*self.checks.get_children())
                self.detected = {row["key"]: row for row in value["checks"]}
                labels = {"ready": "Ready", "missing": "Missing", "incompatible": "Needs attention", "unknown": "Not checked"}
                for row in value["checks"]:
                    self.checks.insert("", "end", iid=row["key"], values=(row["label"], labels[row["state"]]))
                    self.log(f"{row['label']} — {labels[row['state']]}: {row['detail']}")
                self.stage.set("Ready to install" if self.ready else "Setup needs attention")
                self.status.set("Review Content & editor, then choose Convert content & install." if self.ready else "Select a check for details. Install missing requirements using the links, then Recheck setup.")
                failed = next((row["key"] for row in value["checks"] if row["state"] != "ready"), None)
                if failed:
                    self.checks.selection_set(failed)
                    self.checks.see(failed)
                    self.show_detail()
            elif kind == "stage":
                self.stage.set(value)
                self.log(value)
            elif kind == "log":
                self.log(value)
                self.status.set(value.strip().splitlines()[-1][:180] if value.strip() else "")
            elif kind == "error":
                self.ready = False
                self.stage.set("Setup stopped — your activity log has details")
                self.status.set(value[:280])
                self.log("Setup stopped: " + value)
                self.tabs.select(self.activity_tab)
                messagebox.showerror("Setup needs attention", value[:1800], parent=self.window)
            elif kind == "inventory":
                if not value["ready"]:
                    self.stage.set("No imported library connected")
                    self.status.set(value["reason"])
                    self.log("Content inventory: " + value["reason"])
                    continue
                counts = value["counts"]
                self.log("Imported library: " + value["library"])
                self.log(f"Import profile: {value['profile'] or 'not recorded'}")
                self.log(f"Imported records: {counts['total']:,}")
                for category, count in sorted(counts["by_category"].items()):
                    self.log(f"  {category}: {count:,}")
                self.log("Formats: " + "; ".join(f"{name}: {count:,}" for name, count in sorted(counts["by_format"].items())))
                self.log(f"Requires conversion: {counts['requires_conversion']:,}")
                for category, count in sorted(counts["conversion_by_category"].items()):
                    self.log(f"  {category}: {count:,}")
                availability = value["availability"]
                for key, label, details in (("unavailable", "Unavailable graphics", "by_reason"), ("excluded", "Excluded source files", "by_extension")):
                    entry = availability[key]
                    self.log(label + ": " + (f"{entry['count']:,}" if entry["recorded"] else "not recorded in this library"))
                    if entry["recorded"]:
                        for name, count in sorted(entry[details].items()):
                            self.log(f"  {name}: {count:,}")
                if not availability["source_pack_recorded"]:
                    self.log("Source media: no source pack is recorded in this library.")
                self.log("Metadata-only inventory; asset integrity remains unverified. Original maps and some audio require conversion and runtime adapters.")
                self.stage.set("Imported content inventory complete")
                self.status.set("View the content summary in Activity. Your library, settings and game files are unchanged.")
            elif kind == "installed":
                self.log("Framework installed: " + value["target"])
                self.log("Imported content: " + value["library"])
                summary = value.get("source_summary")
                if summary:
                    self.log(f"Source media: {summary['assets']:,} entries. Original maps and some audio still need conversion.")
                for warning in value["warnings"]:
                    self.log(warning)
                self.installed.set("Installed — restart Crusader through Steam to load the framework")
                self.stage.set("Setup complete" if not value["warnings"] else "Installed — editor setting needs attention")
                self.status.set("Launch Crusader through Steam. The library is connected; SH1 campaigns and appearance/audio selectors still need their gameplay adapters.")
            elif kind == "removed":
                self.stage.set("Framework removed")
                self.status.set("Imported content, settings, backups and other mods have been kept.")
                self.installed.set("Not installed")
                self.log("Removed receipt-verified framework plugin. Local content preserved.")
            elif kind == "done":
                self.busy = False
                self.progress.stop()
                for control, state in self.controls:
                    control.configure(state=state)
                self.install_button.configure(state="normal" if self.ready else "disabled")
        self.window.after(100, self.poll)

    def close(self):
        if self.busy:
            messagebox.showinfo("Setup in progress", "Wait for the current operation to finish before closing. You can view progress in Activity.", parent=self.window)
        else:
            self.window.destroy()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--framework-package", type=Path)
    args = parser.parse_args()
    bundled = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "framework"
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (OSError, AttributeError):
            pass
    window = tk.Tk()
    app = SetupWindow(window, args.framework_package or bundled)
    app.detect()
    window.mainloop()


if __name__ == "__main__":
    main()
