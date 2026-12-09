"""App-local Windows theme matching; no settings writes or window hooks.

High contrast uses SPI_GETHIGHCONTRAST/GetSysColor and outranks personalization:
https://learn.microsoft.com/windows/win32/winauto/high-contrast-parameter
The documented immersive title-bar attribute is used on Windows 11 only:
https://learn.microsoft.com/windows/win32/api/dwmapi/ne-dwmapi-dwmwindowattribute
All reads, styles and callbacks run on Tk's owning thread, on startup/focus/map.
"""
from dataclasses import dataclass
import ctypes
from ctypes import wintypes
import sys


@dataclass(frozen=True)
class Theme:
    mode: str
    background: str
    foreground: str
    field: str
    border: str
    hover: str
    pressed: str
    disabled: str
    accent: str
    accent_text: str


LIGHT = Theme("light", "#f5f5f5", "#1a1a1a", "#ffffff", "#8a8a8a", "#e5e5e5", "#d6d6d6", "#666666", "#005fb8", "#ffffff")
DARK = Theme("dark", "#202020", "#f5f5f5", "#2c2c2c", "#808080", "#383838", "#454545", "#b0b0b0", "#8cc8ff", "#111111")
NATIVE = Theme("native", "SystemButtonFace", "SystemButtonText", "SystemWindow", "SystemWindowText",
               "SystemButtonFace", "SystemButtonFace", "SystemGrayText", "SystemHighlight", "SystemHighlightText")


def choose_theme(apps_use_light=True, high_contrast=False, colors=None):
    if high_contrast is None:
        return NATIVE  # Unknown accessibility state: retain native system colors.
    if high_contrast:
        colors = colors or {"window": "SystemWindow", "text": "SystemWindowText", "gray": "SystemGrayText",
                            "highlight": "SystemHighlight", "highlight_text": "SystemHighlightText"}
        return Theme("high_contrast", colors["window"], colors["text"], colors["window"], colors["text"],
                     colors["window"], colors["window"], colors["gray"], colors["highlight"], colors["highlight_text"])
    return DARK if apps_use_light is False else LIGHT


def _app_light_preference():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
                            0, winreg.KEY_READ) as key:
            value, kind = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return not (kind == winreg.REG_DWORD and value == 0)
    except (ImportError, OSError):
        return True


def _high_contrast():
    class HighContrast(ctypes.Structure):
        # Keep the allocated LPWSTR as an address, not an auto-converted string.
        _fields_ = [("cbSize", wintypes.UINT), ("dwFlags", wintypes.DWORD), ("lpszDefaultScheme", ctypes.c_void_p)]
    state = HighContrast()
    release = None
    try:
        release = ctypes.WinDLL("kernel32", use_last_error=True).LocalFree
        release.argtypes = (ctypes.c_void_p,)
        release.restype = ctypes.c_void_p
        api = ctypes.WinDLL("user32", use_last_error=True).SystemParametersInfoW
        api.argtypes = (wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT)
        api.restype = wintypes.BOOL
        state.cbSize = ctypes.sizeof(state)
        if not api(0x0042, state.cbSize, ctypes.byref(state), 0):  # SPI_GETHIGHCONTRAST
            return None
        return bool(state.dwFlags & 0x00000001)  # HCF_HIGHCONTRASTON
    except (AttributeError, OSError):
        return None
    finally:
        # HIGHCONTRASTW transfers this buffer to the caller, including a buffer
        # returned before a failed query. Never dereference it after release.
        if state.lpszDefaultScheme and release is not None:
            release(state.lpszDefaultScheme)


def _system_colors():
    api = ctypes.WinDLL("user32", use_last_error=True).GetSysColor
    api.argtypes = (ctypes.c_int,)
    api.restype = wintypes.DWORD
    def color(index):
        value = api(index)
        return f"#{value & 255:02x}{(value >> 8) & 255:02x}{(value >> 16) & 255:02x}"
    return {name: color(index) for name, index in (("window", 5), ("text", 8), ("gray", 17),
                                                  ("highlight", 13), ("highlight_text", 14))}


def read_system_theme():
    if sys.platform != "win32":
        return LIGHT
    high_contrast = _high_contrast()
    colors = None
    if high_contrast:
        try:
            colors = _system_colors()
        except (AttributeError, OSError):
            pass  # Tk's system color names preserve the user's contrast scheme.
    return choose_theme(_app_light_preference(), high_contrast, colors)


def set_title_bar(window, dark):
    # Attribute 20 is documented from build 22000. No undocumented Win10
    # attribute/ordinal fallback, caption override, or global theme setting.
    if sys.platform != "win32" or sys.getwindowsversion().build < 22000:
        return False
    try:
        ancestor = ctypes.WinDLL("user32", use_last_error=True).GetAncestor
        ancestor.argtypes = (wintypes.HWND, wintypes.UINT)
        ancestor.restype = wintypes.HWND
        hwnd = ancestor(window.winfo_id(), 2)  # GA_ROOT: Tk's native top-level frame.
        if not hwnd:
            return False
        api = ctypes.WinDLL("dwmapi", use_last_error=True).DwmSetWindowAttribute
        api.argtypes = (wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD)
        api.restype = wintypes.LONG
        value = wintypes.BOOL(bool(dark))
        return api(hwnd, 20, ctypes.byref(value), ctypes.sizeof(value)) == 0
    except (AttributeError, OSError, RuntimeError):
        return False


def apply_theme(window, activity, style, theme):
    names = style.theme_names()
    target = "vista" if theme.mode == "native" and "vista" in names else "clam"
    if target in names and style.theme_use() != target:
        style.theme_use(target)
    p = theme
    style.configure(".", background=p.background, foreground=p.foreground, font=("Segoe UI", 10),
                    focuscolor=p.accent, focusthickness=1)
    for name in ("TFrame", "TLabel", "TCheckbutton"):
        style.configure(name, background=p.background, foreground=p.foreground)
    style.configure("TButton", padding=(10, 6), background=p.background, foreground=p.foreground,
                    bordercolor=p.border, lightcolor=p.border, darkcolor=p.border, focuscolor=p.accent, focusthickness=1)
    style.map("TButton", background=[("disabled", p.background), ("pressed", p.pressed), ("active", p.hover)],
              foreground=[("disabled", p.disabled)], bordercolor=[("focus", p.accent)],
              lightcolor=[("focus", p.accent)], darkcolor=[("focus", p.accent)])
    for name in ("TEntry", "TCombobox"):
        style.configure(name, padding=(6, 5), fieldbackground=p.field, foreground=p.foreground,
                        insertcolor=p.foreground, bordercolor=p.border, lightcolor=p.border, darkcolor=p.border,
                        arrowcolor=p.foreground, selectbackground=p.accent, selectforeground=p.accent_text)
        style.map(name, fieldbackground=[("disabled", p.background), ("readonly", p.field)],
                  foreground=[("disabled", p.disabled), ("readonly", p.foreground)],
                  bordercolor=[("focus", p.accent)], lightcolor=[("focus", p.accent)], darkcolor=[("focus", p.accent)],
                  arrowcolor=[("disabled", p.disabled)])
    style.map("TCheckbutton", foreground=[("disabled", p.disabled)],
              indicatorbackground=[("disabled", p.background), ("selected", p.accent), ("!selected", p.field)],
              indicatorforeground=[("disabled", p.disabled), ("selected", p.accent_text), ("!selected", p.foreground)])
    style.configure("TScrollbar", background=p.background, troughcolor=p.field, arrowcolor=p.foreground,
                    bordercolor=p.border, lightcolor=p.border, darkcolor=p.border)
    style.map("TScrollbar", background=[("active", p.hover)], arrowcolor=[("disabled", p.disabled)])
    style.configure("TProgressbar", background=p.accent, troughcolor=p.field, bordercolor=p.border,
                    lightcolor=p.accent, darkcolor=p.accent)
    style.configure("Treeview", background=p.field, fieldbackground=p.field, foreground=p.foreground)
    style.map("Treeview", background=[("selected", p.accent)], foreground=[("disabled", p.disabled), ("selected", p.accent_text)])
    window.configure(background=p.background)
    activity.configure(background=p.field, foreground=p.foreground, insertbackground=p.foreground,
                       selectbackground=p.accent, selectforeground=p.accent_text, highlightthickness=1,
                       highlightbackground=p.border, highlightcolor=p.accent, relief="flat")
    list_options = {"background": p.field, "foreground": p.foreground, "selectBackground": p.accent,
                    "selectForeground": p.accent_text, "highlightBackground": p.border, "highlightColor": p.accent}
    for option, value in list_options.items():
        window.option_add("*TCombobox*Listbox." + option, value)
    # Public Tcl widget traversal updates already-created combo lists as well as
    # the option database for future lists; no private popdown path is assumed.
    pending = [str(window)]
    while pending:
        path = pending.pop()
        children = window.tk.splitlist(window.tk.call("winfo", "children", path))
        pending.extend(children)
        if window.tk.call("winfo", "class", path) == "Listbox":
            options = ("-background", p.field, "-foreground", p.foreground, "-selectbackground", p.accent,
                       "-selectforeground", p.accent_text, "-highlightbackground", p.border, "-highlightcolor", p.accent)
            window.tk.call(path, "configure", *options)


class ThemeManager:
    """Debounced focus/map refresh; no polling, worker, hook, or backend calls."""
    def __init__(self, window, activity, style, read=read_system_theme, title=set_title_bar):
        self.window, self.activity, self.style = window, activity, style
        self.read, self.title = read, title
        self.applied = None
        self.pending = None
        self.closed = False
        window.bind("<FocusIn>", self.request_refresh, add="+")
        window.bind("<Map>", self.request_refresh, add="+")
        window.bind("<<ThemeChanged>>", self.request_refresh, add="+")
        self.request_refresh()

    def request_refresh(self, event=None):
        if not self.closed and self.pending is None:
            self.pending = self.window.after(100, self.refresh)

    def refresh(self):
        self.pending = None
        if self.closed:
            return
        try:
            current = self.read()
            if current != self.applied:
                apply_theme(self.window, self.activity, self.style, current)
                self.applied = current
            self.title(self.window, current.mode == "dark")
        except Exception:
            # Unsupported optional theming must not interrupt import completion
            # or attempt to repair Windows/global preferences.
            return

    def close(self):
        self.closed = True
        if self.pending is not None:
            try:
                self.window.after_cancel(self.pending)
            except Exception:
                pass  # The Tk window may already be going away.
            self.pending = None
