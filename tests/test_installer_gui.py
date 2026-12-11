"""Inventory GUI routing/status tests without constructing Tk or starting a worker.

Tk is replaced only during the module import. Headless setup tests therefore keep
proving that their own entry point never imports a real GUI or Tcl interpreter.
The inventory scanner and installation effects have separate production fixtures.
"""
from pathlib import Path
import importlib.util
import queue
import sys
import types
import unittest
from unittest.mock import Mock, patch

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))


def load_gui():
    tkinter = types.ModuleType("tkinter")
    tkinter.filedialog = Mock()
    tkinter.ttk = Mock()
    tkinter.messagebox = Mock()
    spec = importlib.util.spec_from_file_location("inventory_gui_fixture", TOOLS / "installer_gui.py")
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


class InventoryGuiTests(unittest.TestCase):
    def setUp(self):
        self.gui = load_gui()
        self.lines = []
        self.tasks = []
        self.control = Mock()
        self.app = types.SimpleNamespace(
            busy=False, ready=True, values={"shc": Value("C:/fixture/Crusader")},
            stage=Value(), status=Value(), tabs=Mock(), setup_tab=object(),
            activity_tab=object(), window=Mock(), messages=queue.Queue(),
            start=self.tasks.append, log=self.lines.append, progress=Mock(),
            controls=[(self.control, "readonly")], install_button=Mock())
        self.app.poll = lambda: self.gui.SetupWindow.poll(self.app)

    def poll(self, result):
        self.app.messages.put(("inventory", result))
        self.app.messages.put(("done", None))
        self.gui.SetupWindow.poll(self.app)

    def test_inventory_captures_destination_and_routes_only_through_worker(self):
        scan = Mock(return_value={"ready": False, "reason": "No connected library."})
        with patch.object(self.gui.sh1de_inventory, "inventory", scan):
            self.gui.SetupWindow.inventory(self.app)
            scan.assert_not_called()
            self.assertEqual(len(self.tasks), 1)
            self.app.values["shc"].set("C:/different/game")
            self.tasks[0]()
        scan.assert_called_once_with(shc_root=Path("C:/fixture/Crusader"))
        kind, result = self.app.messages.get_nowait()
        self.assertEqual(kind, "inventory")
        self.assertFalse(result["ready"])
        self.assertTrue(self.app.ready)

    def test_inventory_summary_preserves_setup_readiness_and_reports_limits(self):
        self.app.busy = True
        self.poll({
            "ready": True, "library": "C:/fixture/content/revision", "profile": None,
            "counts": {"total": 8, "by_category": {"graphics": 5, "audio": 3},
                       "by_format": {"png": 5, "fsb": 3}, "requires_conversion": 3,
                       "conversion_by_category": {"audio": 3}},
            "availability": {
                "unavailable": {"recorded": True, "count": 1, "by_reason": {"No stored pixels": 1}},
                "excluded": {"recorded": False, "count": None, "by_extension": {}},
                "source_pack_recorded": True}})
        text = "\n".join(self.lines)
        for expected in ("audio: 3", "fsb: 3", "Requires conversion: 3", "No stored pixels: 1",
                         "Excluded source files: not recorded", "asset integrity remains unverified",
                         "Import profile: not recorded"):
            self.assertIn(expected, text)
        self.assertTrue(self.app.ready)
        self.assertFalse(self.app.busy)
        self.control.configure.assert_called_once_with(state="readonly")
        self.app.install_button.configure.assert_called_once_with(state="normal")
        self.gui.messagebox.showerror.assert_not_called()

    def test_absent_library_is_a_normal_result_and_keeps_setup_state(self):
        self.poll({"ready": False, "reason": "This game has no connected library."})
        self.assertEqual(self.app.status.get(), "This game has no connected library.")
        self.assertTrue(self.app.ready)
        self.gui.messagebox.showerror.assert_not_called()
        self.assertIn("Content inventory: This game has no connected library.", self.lines)

    def test_busy_or_missing_destination_does_not_start_inventory(self):
        self.app.busy = True
        self.gui.SetupWindow.inventory(self.app)
        self.assertEqual(self.tasks, [])
        self.gui.messagebox.showinfo.assert_not_called()
        self.app.busy = False
        self.app.values["shc"].set("  ")
        self.gui.SetupWindow.inventory(self.app)
        self.assertEqual(self.tasks, [])
        self.app.tabs.select.assert_called_once_with(self.app.setup_tab)
        self.gui.messagebox.showinfo.assert_called_once()
        self.assertTrue(self.app.ready)


if __name__ == "__main__":
    unittest.main()
