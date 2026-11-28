"""Ways to make Vectorworks run the "MCP Run Job" menu command.

macOS: AppleScript `run VectorScript` calling DoMenuTextByName. The menu
command gives the job a real document/undo context. Sending Python
directly (`run Python script`) is NOT used: in Vectorworks 2026 any
document write from that context, or any script sent while the app is
launching, crashes Vectorworks.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

from vwmcp.client import TriggerError

from vwmcp.config import DEFAULT_APP  # noqa: F401  (re-exported for tools)

MENU_COMMAND = "MCP Run Job"
MIN_UPTIME = float(os.environ.get("VWMCP_MIN_UPTIME", "30"))


def _titles_visible() -> bool | None:
    """Screen Recording permission (window titles readable); None if unknown."""
    try:
        from vwmcp import screenshot
        return screenshot.screen_capture_allowed()
    except Exception:  # noqa: BLE001
        return None


def _mac_windows(app: str) -> list:
    """Vectorworks' on-screen windows (CoreGraphics, no Apple Event); [] when
    that fails, which only disables the start-screen preflight."""
    try:
        from vwmcp import screenshot

        return screenshot.mac_windows(app)
    except Exception:  # noqa: BLE001 - the preflight never blocks on its own failure
        return []


def parse_etime(text: str) -> int:
    """Parse ps etime ([[dd-]hh:]mm:ss) into seconds."""
    days, _, rest = text.strip().rpartition("-")
    parts = [int(p) for p in rest.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0)
    h, m, s = parts
    return (int(days) if days else 0) * 86400 + h * 3600 + m * 60 + s


def mac_app_uptime(app: str) -> float | None:
    """Seconds since the Vectorworks process started, or None if not running."""
    pattern = f"/{app}.app/Contents/MacOS/Vectorworks$"
    found = subprocess.run(["pgrep", "-f", pattern], capture_output=True, text=True)
    pids = found.stdout.split()
    if not pids:
        return None
    ps = subprocess.run(["ps", "-o", "etime=", "-p", pids[0]], capture_output=True, text=True)
    return parse_etime(ps.stdout) if ps.stdout.strip() else None


class MacTrigger:
    def __init__(
        self,
        root: Path,
        app: str = DEFAULT_APP,
        min_uptime: float = MIN_UPTIME,
        uptime: Callable[[], float | None] | None = None,
        spawn: Callable[[list[str]], subprocess.Popen] | None = None,
        busy_grace: float = 10.0,
        poll_interval: float = 0.05,
        windows: Callable[[], list] | None = None,
    ):
        self.root = Path(root)
        self.app = app
        self.min_uptime = min_uptime
        self.uptime = uptime or (lambda: mac_app_uptime(app))
        self.windows = windows or (lambda: _mac_windows(app))
        self.titles_visible = _titles_visible
        self.spawn = spawn or (
            lambda args: subprocess.Popen(
                args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )
        )
        self.busy_grace = busy_grace
        self.poll_interval = poll_interval
        self._pending: subprocess.Popen | None = None

    def in_flight(self) -> bool:
        """An osascript we started has not returned yet (the client then
        does not re-fire the trigger while a job waits to be claimed)."""
        return self._pending is not None and self._pending.poll() is None

    def target_alive(self) -> bool:
        """Vectorworks is still running (asked while a claimed job runs)."""
        return self.uptime() is not None

    def _previous_still_running(self) -> bool:
        # osascript can return a moment after the result file lands (e.g. while
        # Vectorworks redraws), so allow a grace period before calling it stuck.
        if self._pending is None:
            return False
        deadline = time.monotonic() + self.busy_grace
        while self._pending.poll() is None:
            if time.monotonic() >= deadline:
                return True
            time.sleep(self.poll_interval)
        return False

    def __call__(self) -> None:
        up = self.uptime()
        if up is None:
            raise TriggerError(f"{self.app} is not running. Open it with a document first.")
        if up < self.min_uptime:
            raise TriggerError(
                f"{self.app} is still starting ({up:.0f}s). Try again in a few seconds."
            )
        from vwmcp.screenshot import has_document_window, is_script_error_alert, error_output

        windows = self.windows()
        if any(is_script_error_alert(w) for w in windows):
            # Live 2026-11-25: the alert blocks every job until OK is clicked;
            # refusing here beats a 15 s claim timeout, and the Error Output
            # file says what went wrong.
            err = error_output(self.app, 300)
            raise TriggerError(
                f"{self.app} is showing the Script Errors alert; jobs cannot run until someone "
                "clicks OK in Vectorworks." + (f" Error Output says: {err}" if err else "")
            )
        if has_document_window(windows, self.app, self.titles_visible()) is False:
            raise TriggerError(
                f"No document is open in {self.app} (only the start screen). A job sent now "
                "would crash Vectorworks. Open a document first."
            )
        if self._previous_still_running():
            raise TriggerError(
                f"{self.app} has not answered the previous request; a dialog is "
                "probably open. Close it in Vectorworks and retry."
            )
        vss = self.root / "trigger.vss"
        self.root.mkdir(parents=True, exist_ok=True)
        vss.write_text(
            f"PROCEDURE T; BEGIN DoMenuTextByName('{MENU_COMMAND}', 0); END; RUN(T);",
            encoding="utf-8",
        )
        script = f'tell application "{self.app}" to run VectorScript (read POSIX file "{vss}")'
        self._pending = self.spawn(["osascript", "-e", script])


def manual_trigger() -> None:
    """No automation available: the user runs MCP Run Job (or Listen) themselves."""


def default_trigger(root: Path) -> Callable[[], None]:
    if sys.platform == "darwin":
        return MacTrigger(root)
    if sys.platform == "win32":
        text = configured_hotkey(root)
        if text:
            try:
                return WindowsHotkeyTrigger(parse_hotkey(text), hotkey_text=text)
            except ValueError:
                pass  # `vwmcp doctor` reports the invalid hotkey
    return manual_trigger


# ---------------------------------------------------------------- Windows
#
# Vectorworks' Windows menu bar is a BCGControlBar: no HMENU, nothing in UI
# Automation, and a posted WM_KEYDOWN does not reach the accelerator table.
# What works (live 2026-11-28, VW 2027 German, 0.26-0.31 s per job): the user
# assigns a keyboard shortcut to "MCP Run Job" in the workspace editor, and the
# server brings the Vectorworks main window to the front and sends that
# combination with SendInput.

VK_SHIFT, VK_CONTROL, VK_MENU = 0x10, 0x11, 0x12
_MODIFIERS = {"ctrl": VK_CONTROL, "alt": VK_MENU, "shift": VK_SHIFT}
_WATCHED_MODIFIERS = (0x10, 0x11, 0x12, 0x5B, 0x5C)  # shift, ctrl, alt, left/right Win


def parse_hotkey(text: str) -> list[int]:
    """'ctrl+alt+z' -> virtual-key codes, modifiers first. ValueError if invalid."""
    parts = [p.strip().lower() for p in str(text).split("+")]
    if not str(text).strip() or any(not p for p in parts):
        raise ValueError(f"invalid hotkey {text!r}: expected e.g. 'ctrl+alt+z'")
    mods: list[int] = []
    key: int | None = None
    for p in parts:
        if p in _MODIFIERS:
            if _MODIFIERS[p] in mods:
                raise ValueError(f"invalid hotkey {text!r}: modifier {p!r} given twice")
            mods.append(_MODIFIERS[p])
        elif key is not None:
            raise ValueError(f"invalid hotkey {text!r}: only one key besides ctrl/alt/shift is allowed")
        elif len(p) == 1 and (("a" <= p <= "z") or ("0" <= p <= "9")):
            key = ord(p.upper())
        elif re.fullmatch(r"f([1-9]|1\d|2[0-4])", p):
            key = 0x70 + int(p[1:]) - 1
        else:
            raise ValueError(
                f"invalid hotkey {text!r}: {p!r} is not ctrl, alt, shift, a letter, a digit or f1..f24")
    if key is None:
        raise ValueError(f"invalid hotkey {text!r}: no key given (e.g. 'ctrl+alt+z')")
    if not mods:
        raise ValueError(f"invalid hotkey {text!r}: needs at least one of ctrl, alt, shift")
    return mods + [key]


def configured_hotkey(root: Path, environ=os.environ) -> str | None:
    """The configured hotkey text: VWMCP_HOTKEY, else the first non-empty line
    of <root>/hotkey.txt, else None. Not validated."""
    env = (environ.get("VWMCP_HOTKEY") or "").strip()
    if env:
        return env
    try:
        for line in (Path(root) / "hotkey.txt").read_text(encoding="utf-8-sig").splitlines():
            if line.strip():
                return line.strip()
    except OSError:
        pass
    return None


def win_exe_name(vw_version: str | None = None) -> str:
    from vwmcp import config

    return f"Vectorworks{vw_version or config.VW_VERSION}.exe"


class _Win32:
    """The only place that touches ctypes.windll. Created lazily, never on
    macOS/Linux. Tests replace it with a fake."""

    def __init__(self, exe_name: str):
        import ctypes
        import ctypes.wintypes as wt

        self.exe_name = exe_name.lower()
        self._ct, self._wt = ctypes, wt
        self.u = ctypes.windll.user32
        self.k = ctypes.windll.kernel32
        self.u.GetForegroundWindow.restype = ctypes.c_void_p
        self.u.SetForegroundWindow.argtypes = [ctypes.c_void_p]
        self.u.BringWindowToTop.argtypes = [ctypes.c_void_p]
        self.u.IsWindowEnabled.argtypes = [ctypes.c_void_p]
        self.u.IsIconic.argtypes = [ctypes.c_void_p]
        self.u.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        self.u.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        self.k.OpenProcess.restype = ctypes.c_void_p
        self.k.CloseHandle.argtypes = [ctypes.c_void_p]
        self.k.QueryFullProcessImageNameW.argtypes = [
            ctypes.c_void_p, wt.DWORD, ctypes.c_wchar_p, ctypes.c_void_p]

        class KI(ctypes.Structure):
            _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD),
                        ("time", wt.DWORD), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]

        class MI(ctypes.Structure):
            _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD),
                        ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]

        class U(ctypes.Union):
            _fields_ = [("ki", KI), ("mi", MI)]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", wt.DWORD), ("u", U)]

        self._KI, self._INPUT = KI, INPUT

    def _exe(self, pid: int) -> str:
        ct = self._ct
        h = self.k.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
        if not h:
            return ""
        buf = ct.create_unicode_buffer(520)
        n = self._wt.DWORD(520)
        self.k.QueryFullProcessImageNameW(h, 0, buf, ct.byref(n))
        self.k.CloseHandle(h)
        return buf.value

    def find_window(self):
        """Visible top-level window of the Vectorworks process whose class
        starts with 'Afx:' (the main frame); None if there is none."""
        ct, wt = self._ct, self._wt
        found: list[int] = []

        @ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
        def cb(hwnd, _):
            pid = wt.DWORD()
            self.u.GetWindowThreadProcessId(hwnd, ct.byref(pid))
            if self.u.IsWindowVisible(hwnd) and self._exe(pid.value).lower().endswith(self.exe_name):
                cls = ct.create_unicode_buffer(200)
                self.u.GetClassNameW(hwnd, cls, 200)
                if cls.value.startswith("Afx:"):
                    found.append(hwnd)
            return True

        self.u.EnumWindows(cb, 0)
        return found[0] if found else None

    def is_enabled(self, hwnd) -> bool:
        return bool(self.u.IsWindowEnabled(hwnd))

    def is_iconic(self, hwnd) -> bool:
        return bool(self.u.IsIconic(hwnd))

    def restore(self, hwnd) -> None:
        self.u.ShowWindow(hwnd, 9)  # SW_RESTORE

    def foreground(self):
        return self.u.GetForegroundWindow() or None

    def _send(self, events: list[tuple[int, bool]]) -> None:
        ct = self._ct
        arr = (self._INPUT * len(events))()
        for i, (vk, up) in enumerate(events):
            arr[i].type = 1
            arr[i].u.ki = self._KI(vk, 0, 2 if up else 0, 0, None)
        self.u.SendInput(len(events), arr, ct.sizeof(self._INPUT))

    def send_keys(self, vks: list[int]) -> None:
        self._send([(v, False) for v in vks] + [(v, True) for v in reversed(vks)])

    def to_front(self, hwnd) -> None:
        """Ask Windows to make hwnd the foreground window (caller verifies).
        An Alt tap lifts the foreground lock; the input queues are attached
        for the switch."""
        fg = self.u.GetForegroundWindow()
        if fg == hwnd:
            return
        self._send([(VK_MENU, False), (VK_MENU, True)])
        t_fg = self.u.GetWindowThreadProcessId(fg, None) if fg else 0
        t_me = self.k.GetCurrentThreadId()
        t_to = self.u.GetWindowThreadProcessId(hwnd, None)
        if t_fg:
            self.u.AttachThreadInput(t_me, t_fg, True)
        self.u.AttachThreadInput(t_me, t_to, True)
        self.u.SetForegroundWindow(hwnd)
        self.u.BringWindowToTop(hwnd)
        self.u.AttachThreadInput(t_me, t_to, False)
        if t_fg:
            self.u.AttachThreadInput(t_me, t_fg, False)

    def modifier_down(self) -> bool:
        return any(self.u.GetAsyncKeyState(vk) & 0x8000 for vk in _WATCHED_MODIFIERS)


class WindowsHotkeyTrigger:
    """Brings Vectorworks to the front and sends the shortcut the user assigned
    to 'MCP Run Job'. Silent while a modal dialog is open (MCP Listen picks the
    job up itself)."""

    def __init__(
        self,
        vks: list[int],
        win32=None,
        hotkey_text: str | None = None,
        app: str = DEFAULT_APP,
        exe_name: str | None = None,
        return_focus: bool | None = None,
        return_delay: float = 0.4,
        settle: float = 0.15,
        front_wait: float = 1.0,
        modifier_wait: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        poll_interval: float = 0.05,
        in_flight_for: float = 1.5,
    ):
        self.vks = list(vks)
        self.hotkey_text = hotkey_text
        self.app = app
        self.exe_name = exe_name or win_exe_name()
        self._win = win32
        if return_focus is None:
            return_focus = os.environ.get("VWMCP_HOTKEY_RETURN_FOCUS", "1").strip() != "0"
        self.return_focus = return_focus
        self.return_delay, self.settle = return_delay, settle
        self.front_wait, self.modifier_wait = front_wait, modifier_wait
        self.sleep, self.clock = sleep, clock
        self.poll_interval = poll_interval
        self.in_flight_for = in_flight_for
        self._sent_at: float | None = None

    @property
    def win(self):
        if self._win is None:
            self._win = _Win32(self.exe_name)
        return self._win

    def in_flight(self) -> bool:
        return self._sent_at is not None and self.clock() - self._sent_at < self.in_flight_for

    def target_alive(self) -> bool:
        return self.win.find_window() is not None

    def _switch(self, hwnd) -> bool:
        """Bring hwnd to the front; True once it is the foreground window."""
        if self.win.foreground() == hwnd:
            return True
        self.win.to_front(hwnd)
        waited = 0.0
        while self.win.foreground() != hwnd:
            if waited >= self.front_wait:
                return False
            self.sleep(self.poll_interval)
            waited += self.poll_interval
        return True

    def __call__(self) -> None:
        w = self.win
        hwnd = w.find_window()
        if hwnd is None:
            raise TriggerError(f"{self.app} is not running. Open it with a document first.")
        if not w.is_enabled(hwnd):
            return  # a modal dialog (MCP Listen itself, or another) is open
        waited = 0.0
        while w.modifier_down():
            if waited >= self.modifier_wait:
                raise TriggerError(
                    "A Ctrl, Alt, Shift or Windows key is held down; not sending the shortcut "
                    "into Vectorworks. Release the keys and retry.")
            self.sleep(self.poll_interval)
            waited += self.poll_interval
        if w.is_iconic(hwnd):
            w.restore(hwnd)
        prev = w.foreground()
        if not self._switch(hwnd):
            raise TriggerError(
                f"Windows refused to bring {self.app} to the front, so the shortcut was not sent. "
                "Click into Vectorworks once and retry.")
        self.sleep(self.settle)
        w.send_keys(self.vks)
        self._sent_at = self.clock()
        if self.return_focus and prev is not None and prev != hwnd:
            self.sleep(self.return_delay)
            try:
                if w.foreground() == hwnd:  # the user may have clicked elsewhere meanwhile
                    self._switch(prev)
            except Exception:  # noqa: BLE001 - giving the focus back is best effort
                pass


def win_vectorworks_present(exe_name: str | None = None, win32=None) -> bool:
    """A Vectorworks main window exists (doctor; never raises)."""
    try:
        w = win32 or _Win32(exe_name or win_exe_name())
        return w.find_window() is not None
    except Exception:  # noqa: BLE001
        return False
