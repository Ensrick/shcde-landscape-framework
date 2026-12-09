"""Exercise the importer frontend without constructing Tk or a real worker.

Only the GUI boundary is doubled: the actual frontend methods route to the core
API, whose filesystem/import invariants have separate integration coverage.
"""
from pathlib import Path
import importlib.util
import queue
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))


def load_gui():
    tkinter = types.ModuleType("tkinter")
    tkinter.ttk = Mock()
    tkinter.filedialog = Mock()
    tkinter.messagebox = Mock()
    tkinter.Tk = Mock()
    tkinter.StringVar = Value
    tkinter.BooleanVar = Value
    tkinter.Text = Mock()
    spec = importlib.util.spec_from_file_location("content_importer_gui_fixture", TOOLS / "sh1de_importer_gui.py")
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"tkinter": tkinter}):
        spec.loader.exec_module(module)
    return module


class Value:
    def __init__(self, value=""):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


def inventory():
    return {"ready": True, "library": "C:/fixture/content/revision", "profile": None,
            "counts": {"total": 4, "by_category": {"graphics": 3, "audio": 1},
                       "by_format": {"png": 3, "fsb": 1}, "requires_conversion": 1,
                       "conversion_by_category": {"audio": 1}},
            "availability": {
                "unavailable": {"recorded": True, "count": 1, "by_reason": {"No stored pixels": 1}},
                "excluded": {"recorded": False, "count": None, "by_extension": {}},
                "source_pack_recorded": True}, "asset_payloads_verified": False}


class ImporterGuiTests(unittest.TestCase):
    def setUp(self):
        self.gui = load_gui()
        self.lines = []
        self.tasks = []
        self.control = Mock()
        self.app = types.SimpleNamespace(
            busy=False, values={"sh1": Value("C:/fixture/SH1"), "shc": Value("C:/fixture/Crusader"),
                                "store": Value("C:/fixture/content"), "requirements": Value("C:/fixture/mod.json")},
            profile=Value("All graphics and GUI"), sources=Value(True), status=Value(),
            window=Mock(), theme=Mock(), messages=queue.Queue(), start=self.tasks.append,
            log=self.lines.append, progress=Mock(), controls=[(self.control, "readonly")])
        self.app.poll = lambda: self.gui.ImporterWindow.poll(self.app)
        self.app.inspect = lambda args: self.gui.ImporterWindow.inspect(self.app, args)
        self.app.show_result = lambda result: self.gui.ImporterWindow.show_result(self.app, result)

    def test_import_captures_inputs_and_queues_progress_and_result(self):
        self.app.profile.set("Mod requirements")
        self.app.sources.set(False)
        result = {**inventory(), "imported": True, "asset_payloads_verified": True}
        def import_content(**kwargs):
            kwargs["report"]("Checked source metadata")
            return result
        with patch.object(self.gui.core, "import_content", side_effect=import_content) as run:
            self.gui.ImporterWindow.import_content(self.app)
            run.assert_not_called()
            self.app.values["store"].set("C:/different/store")
            self.app.values["requirements"].set("C:/different/mod.json")
            self.app.sources.set(True)
            self.tasks.pop()()
        kwargs = run.call_args.kwargs
        self.assertEqual({key: value for key, value in kwargs.items() if key != "report"}, {
            "sh1_root": Path("C:/fixture/SH1"), "shc_root": Path("C:/fixture/Crusader"),
            "store": Path("C:/fixture/content"), "profile": "required",
            "requirements": Path("C:/fixture/mod.json"), "include_sources": False})
        self.assertEqual(self.app.messages.get_nowait(), ("log", "Checked source metadata"))
        self.assertEqual(self.app.messages.get_nowait(), ("result", result))

    def test_missing_inputs_or_required_json_refuse_before_core(self):
        self.app.values["sh1"].set("")
        self.gui.ImporterWindow.import_content(self.app)
        self.app.values["sh1"].set("C:/fixture/SH1")
        self.app.profile.set("Mod requirements")
        self.app.values["requirements"].set(" ")
        self.gui.ImporterWindow.import_content(self.app)
        self.assertEqual(self.tasks, [])
        self.assertEqual(self.gui.messagebox.showinfo.call_count, 2)
        self.app.busy = True
        self.gui.ImporterWindow.import_content(self.app)
        self.assertEqual(self.gui.messagebox.showinfo.call_count, 2)

    def test_inspection_uses_one_explicit_selection(self):
        result = {"ready": False, "reason": "No connected library."}
        with patch.object(self.gui.core, "inspect_content", return_value=result) as inspect:
            self.gui.ImporterWindow.inspect_content(self.app, "store")
            self.gui.ImporterWindow.inspect_content(self.app, "connected")
            self.gui.filedialog.askdirectory.return_value = "C:/fixture/revision"
            self.gui.ImporterWindow.inspect_revision(self.app)
            inspect.assert_not_called()
            for task in self.tasks:
                task()
        self.assertEqual([call.kwargs for call in inspect.call_args_list], [
            {"store": Path("C:/fixture/content")}, {"shc_root": Path("C:/fixture/Crusader")},
            {"library": Path("C:/fixture/revision")}])
        self.tasks.clear()
        self.gui.filedialog.askdirectory.return_value = ""
        self.gui.ImporterWindow.inspect_revision(self.app)
        self.assertEqual(self.tasks, [])

    def test_detection_preserves_chosen_paths_and_never_picks_ambiguous_install(self):
        self.app.values["shc"].set("")
        detected = {"sh1de": ["C:/detected/SH1"], "shcde": ["C:/game1", "C:/game2"]}
        with patch.object(self.gui.core, "detect_installs", return_value=detected) as detect:
            self.gui.ImporterWindow.detect(self.app)
            detect.assert_not_called()
            self.tasks.pop()()
        self.app.poll()
        self.assertEqual(self.app.values["sh1"].get(), "C:/fixture/SH1")
        self.assertEqual(self.app.values["shc"].get(), "")
        self.app.messages.put(("detected", {"sh1de": [], "shcde": ["C:/only/Crusader"]}))
        self.app.poll()
        self.assertEqual(self.app.values["shc"].get(), "C:/only/Crusader")

    def test_summary_distinguishes_import_verification_from_metadata_inspection(self):
        self.app.messages.put(("result", inventory()))
        self.app.poll()
        text = "\n".join(self.lines)
        for expected in ("Profile: not recorded", "audio: 1", "fsb: 1", "Requires conversion: 1",
                         "No stored pixels: 1", "Excluded source files: not recorded", "Metadata-only inspection"):
            self.assertIn(expected, text)
        self.assertEqual(self.app.status.get(), "Inventory complete")
        self.app.show_result({**inventory(), "imported": True, "asset_payloads_verified": True})
        self.assertIn("Asset files verified.", self.lines)
        self.assertEqual(self.app.status.get(), "Import complete")
        self.app.show_result({"ready": False, "reason": "No connected library."})
        self.assertEqual(self.app.status.get(), "No connected library.")
        self.gui.messagebox.showerror.assert_not_called()

    def test_worker_error_restores_controls_and_close_waits_for_completion(self):
        def thread(**kwargs):
            return types.SimpleNamespace(start=kwargs["target"])
        def fail():
            raise ValueError("Invalid library metadata")
        with patch.object(self.gui.threading, "Thread", side_effect=thread):
            self.gui.ImporterWindow.start(self.app, fail)
        self.assertTrue(self.app.busy)
        self.gui.ImporterWindow.close(self.app)
        self.app.window.destroy.assert_not_called()
        self.app.poll()
        self.assertFalse(self.app.busy)
        self.assertEqual(self.control.configure.call_args.kwargs, {"state": "readonly"})
        self.gui.messagebox.showerror.assert_called_once_with("Content operation stopped", "Invalid library metadata", parent=self.app.window)
        self.assertIn("Invalid library metadata", "\n".join(self.lines))
        self.gui.ImporterWindow.close(self.app)
        self.app.window.destroy.assert_called_once()

    def test_worker_start_failure_reports_error_and_releases_busy_state(self):
        with patch.object(self.gui.threading, "Thread") as thread:
            thread.return_value.start.side_effect = RuntimeError("Cannot start worker")
            self.gui.ImporterWindow.start(self.app, Mock())
        self.assertTrue(self.app.busy)
        self.app.poll()
        self.assertFalse(self.app.busy)
        self.assertEqual(self.control.configure.call_args.kwargs, {"state": "readonly"})
        self.gui.messagebox.showerror.assert_called_once_with("Content operation stopped", "Cannot start worker", parent=self.app.window)

    def test_window_construction_and_activity_create_no_files(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            with patch.object(self.gui.core, "default_store", return_value=root / "uncreated-content"):
                window = Mock()
                app = self.gui.ImporterWindow(window)
                app.log("Read source metadata")
                bindings = {call.args[0]: call.args[1] for call in window.bind.call_args_list}
                with patch.object(app, "detect") as detect, patch.object(app, "import_content") as import_content:
                    bindings["<Alt-d>"](None)
                    bindings["<Alt-i>"](None)
                detect.assert_called_once_with()
                import_content.assert_called_once_with()
                self.gui.ttk.Entry.return_value.focus_set.assert_called_once_with()
                resize = self.gui.ttk.Frame.return_value.bind.call_args.args[1]
                resize(types.SimpleNamespace(width=900))
                self.gui.ttk.Label.return_value.configure.assert_called_with(wraplength=868)
                app.close()
                window.after_cancel.assert_called_once()
            self.assertEqual(list(root.iterdir()), [])
        self.gui.tk.Text.return_value.insert.assert_called_once_with("end", "Read source metadata\n")

    def test_main_requires_no_arguments(self):
        with patch.object(self.gui, "ImporterWindow") as application:
            self.gui.main()
        application.assert_called_once_with(self.gui.tk.Tk.return_value)
        application.return_value.detect.assert_called_once_with()
        self.gui.tk.Tk.return_value.mainloop.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
