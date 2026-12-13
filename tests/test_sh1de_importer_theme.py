"""System-theme contracts with Win32/Tk leaves doubled; no window or OS change."""
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import MagicMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import sh1de_importer_theme as theme


COLORS = {"window": "#000000", "text": "#ffffff", "gray": "#c0c0c0",
          "highlight": "#ffff00", "highlight_text": "#000000"}


class Style:
    def __init__(self):
        self.name = "vista"
        self.configurations = {}
        self.maps = {}
        self.changes = []

    def theme_names(self):
        return ("vista", "clam")

    def theme_use(self, name=None):
        if name is not None:
            self.name = name
            self.changes.append(name)
        return self.name

    def configure(self, name, **kwargs):
        self.configurations[name] = kwargs

    def map(self, name, **kwargs):
        self.maps[name] = kwargs


class Window:
    def __init__(self):
        self.configure = Mock()
        self.option_add = Mock()
        self.bind = Mock()
        self.after_cancel = Mock(side_effect=lambda key: self.jobs.pop(key, None))
        self.jobs = {}
        self.sequence = 0
        self.list_calls = []
        self.tk = types.SimpleNamespace(call=self.call, splitlist=lambda value: tuple(value))

    def __str__(self):
        return "."

    def after(self, delay, callback):
        self.sequence += 1
        key = str(self.sequence)
        self.jobs[key] = callback
        return key

    def run(self):
        key = next(iter(self.jobs))
        self.jobs.pop(key)()

    def call(self, *args):
        if args[:2] == ("winfo", "children"):
            return {".": (".combo",), ".combo": (".combo.list",), ".combo.list": ()}[args[2]]
        if args[:2] == ("winfo", "class"):
            return "Listbox" if args[2] == ".combo.list" else "Frame"
        self.list_calls.append(args)


def contrast(a, b):
    def luminance(color):
        rgb = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        rgb = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in rgb]
        return sum(v * weight for v, weight in zip(rgb, (.2126, .7152, .0722)))
    a, b = sorted((luminance(a), luminance(b)))
    return (b + .05) / (a + .05)


class ThemeTests(unittest.TestCase):
    def test_preference_and_high_contrast_priority(self):
        self.assertEqual(theme.choose_theme(True), theme.LIGHT)
        self.assertEqual(theme.choose_theme(False), theme.DARK)
        high = theme.choose_theme(False, True, COLORS)
        self.assertEqual((high.background, high.field, high.foreground), (COLORS["window"], COLORS["window"], COLORS["text"]))
        self.assertEqual((high.accent, high.accent_text, high.disabled), (COLORS["highlight"], COLORS["highlight_text"], COLORS["gray"]))
        self.assertEqual(theme.choose_theme(False, None), theme.NATIVE)

    def test_fixed_registry_preference_is_read_only_and_rejects_wrong_type(self):
        registry = types.ModuleType("winreg")
        registry.HKEY_CURRENT_USER, registry.KEY_READ, registry.REG_DWORD = object(), 1, 4
        registry.OpenKey = MagicMock()
        registry.QueryValueEx = Mock()
        with patch.dict(sys.modules, {"winreg": registry}):
            for value, kind, expected in ((0, 4, False), (1, 4, True), ("0", 1, True)):
                registry.QueryValueEx.return_value = value, kind
                self.assertEqual(theme._app_light_preference(), expected)
            registry.QueryValueEx.side_effect = OSError("Unavailable preference")
            self.assertTrue(theme._app_light_preference())
        self.assertEqual(registry.OpenKey.call_args.args, (registry.HKEY_CURRENT_USER,
                         r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize", 0, registry.KEY_READ))
        self.assertEqual(registry.QueryValueEx.call_args.args[1], "AppsUseLightTheme")

    def test_accessibility_get_releases_scheme_on_success_and_failed_query(self):
        api, release = Mock(), Mock(return_value=None)
        def query(action, size, pointer, flags):
            self.assertEqual(action, 0x0042)  # Documented SPI_GETHIGHCONTRAST binding.
            self.assertEqual(size, pointer._obj.cbSize)
            self.assertEqual(flags, 0)
            pointer._obj.dwFlags = 1
            pointer._obj.lpszDefaultScheme = 0x1234
            return 1
        def library(name, **kwargs):
            return types.SimpleNamespace(LocalFree=release) if name == "kernel32" else types.SimpleNamespace(SystemParametersInfoW=api)
        api.side_effect = query
        with patch.object(theme.ctypes, "WinDLL", side_effect=library, create=True):
            self.assertTrue(theme._high_contrast())
            release.assert_called_once_with(0x1234)
            def failed_query(action, size, pointer, flags):
                pointer._obj.lpszDefaultScheme = 0x5678
                return 0
            api.side_effect = failed_query
            self.assertIsNone(theme._high_contrast())
            self.assertEqual(release.call_args.args, (0x5678,))
            self.assertEqual(release.call_count, 2)

    def test_system_colorref_byte_order(self):
        api = Mock(return_value=0x332211)
        with patch.object(theme.ctypes, "WinDLL", return_value=types.SimpleNamespace(GetSysColor=api), create=True):
            self.assertEqual(set(theme._system_colors().values()), {"#112233"})
        self.assertEqual([call.args[0] for call in api.call_args_list], [5, 8, 17, 13, 14])

    def test_system_reader_prioritizes_accessibility_and_safe_fallback(self):
        with patch.object(theme.sys, "platform", "win32"), patch.object(theme, "_high_contrast", return_value=True), \
             patch.object(theme, "_system_colors", return_value=COLORS), patch.object(theme, "_app_light_preference", return_value=False):
            self.assertEqual(theme.read_system_theme(), theme.choose_theme(False, True, COLORS))
        with patch.object(theme.sys, "platform", "win32"), patch.object(theme, "_high_contrast", return_value=None), \
             patch.object(theme, "_app_light_preference", return_value=False):
            self.assertEqual(theme.read_system_theme(), theme.NATIVE)
        with patch.object(theme.sys, "platform", "other"), patch.object(theme, "_high_contrast") as read:
            self.assertEqual(theme.read_system_theme(), theme.LIGHT)
            read.assert_not_called()

    def test_documented_title_bar_only_targets_win11_top_level(self):
        ancestor = Mock(return_value=456)
        dwm = Mock(return_value=0)
        def library(name, **kwargs):
            return types.SimpleNamespace(GetAncestor=ancestor) if name == "user32" else types.SimpleNamespace(DwmSetWindowAttribute=dwm)
        window = types.SimpleNamespace(winfo_id=lambda: 123)
        with patch.object(theme.sys, "platform", "win32"), \
             patch.object(theme.sys, "getwindowsversion", return_value=types.SimpleNamespace(build=22000), create=True), \
             patch.object(theme.ctypes, "WinDLL", side_effect=library, create=True):
            self.assertTrue(theme.set_title_bar(window, True))
            ancestor.assert_called_once_with(123, 2)
            self.assertEqual(dwm.call_args.args[:2], (456, 20))
            self.assertTrue(dwm.call_args.args[2]._obj.value)
            self.assertTrue(theme.set_title_bar(window, False))
            self.assertFalse(dwm.call_args.args[2]._obj.value)
            dwm.return_value = -1
            self.assertFalse(theme.set_title_bar(window, True))
        with patch.object(theme.sys, "platform", "win32"), \
             patch.object(theme.sys, "getwindowsversion", return_value=types.SimpleNamespace(build=19045), create=True), \
             patch.object(theme.ctypes, "WinDLL", create=True) as load:
            self.assertFalse(theme.set_title_bar(window, True))
            load.assert_not_called()

    def test_controls_lists_focus_selection_and_progress_receive_same_palette(self):
        for palette in (theme.LIGHT, theme.DARK, theme.choose_theme(False, True, COLORS)):
            with self.subTest(mode=palette.mode):
                window, activity, style = Window(), Mock(), Style()
                theme.apply_theme(window, activity, style, palette)
                self.assertEqual(style.configurations["."]["focuscolor"], palette.accent)
                self.assertEqual(style.configurations["."]["focusthickness"], 1)
                self.assertEqual(style.configurations["TEntry"]["fieldbackground"], palette.field)
                self.assertEqual(style.maps["TEntry"]["foreground"][0], ("disabled", palette.disabled))
                self.assertEqual(style.maps["TButton"]["bordercolor"], [("focus", palette.accent)])
                self.assertEqual(style.configurations["TProgressbar"]["background"], palette.accent)
                self.assertEqual(style.maps["Treeview"]["foreground"][-1], ("selected", palette.accent_text))
                self.assertEqual(activity.configure.call_args.kwargs["foreground"], palette.foreground)
                self.assertIn(("*TCombobox*Listbox.selectBackground", palette.accent), [call.args for call in window.option_add.call_args_list])
                self.assertEqual(window.list_calls[0][:4], (".combo.list", "configure", "-background", palette.field))

    def test_standard_text_disabled_and_selection_contrast(self):
        for palette in (theme.LIGHT, theme.DARK):
            with self.subTest(mode=palette.mode):
                self.assertGreaterEqual(contrast(palette.foreground, palette.field), 4.5)
                self.assertGreaterEqual(contrast(palette.disabled, palette.background), 3)
                self.assertGreaterEqual(contrast(palette.accent_text, palette.accent), 4.5)
                self.assertGreaterEqual(contrast(palette.accent, palette.background), 3)

    def test_focus_refresh_coalesces_and_observes_later_system_changes(self):
        window, activity, style, title = Window(), Mock(), Style(), Mock()
        read = Mock(side_effect=[theme.LIGHT, theme.DARK, theme.DARK, theme.choose_theme(False, True, COLORS)])
        manager = theme.ThemeManager(window, activity, style, read=read, title=title)
        for _ in range(4):
            manager.request_refresh()
        self.assertEqual(len(window.jobs), 1)
        read.assert_not_called()
        window.run()
        self.assertEqual(manager.applied, theme.LIGHT)
        bindings = {call.args[0]: call.args[1] for call in window.bind.call_args_list}
        bindings["<FocusIn>"](None)
        window.run()
        self.assertEqual(manager.applied, theme.DARK)
        changes = len(style.changes)
        bindings["<<ThemeChanged>>"](None)
        window.run()
        self.assertEqual(len(style.changes), changes)
        bindings["<FocusIn>"](None)
        window.run()
        self.assertEqual(manager.applied.mode, "high_contrast")
        self.assertFalse(title.call_args.args[1])

    def test_close_cancels_owned_refresh_and_stale_callback_is_inert(self):
        window, read = Window(), Mock(return_value=theme.DARK)
        manager = theme.ThemeManager(window, Mock(), Style(), read=read, title=Mock())
        stale = next(iter(window.jobs.values()))
        manager.close()
        self.assertEqual(window.jobs, {})
        stale()
        manager.request_refresh()
        self.assertEqual(window.jobs, {})
        read.assert_not_called()

    def test_optional_theme_failure_does_not_schedule_retry_or_close_app(self):
        window = Window()
        manager = theme.ThemeManager(window, Mock(), Style(), read=Mock(side_effect=OSError("Unavailable")), title=Mock())
        window.run()
        self.assertIsNone(manager.applied)
        self.assertEqual(window.jobs, {})
        self.assertFalse(manager.closed)


if __name__ == "__main__":
    unittest.main()
