import pytest

from vwmcp import doctor, trigger
from vwmcp.client import TriggerError
from vwmcp.trigger import WindowsHotkeyTrigger, configured_hotkey, parse_hotkey

CTRL, ALT, SHIFT = 0x11, 0x12, 0x10
VW, OTHER = 100, 200


class FakeWin32:
    """Stands in for trigger._Win32; records every call, sends no real keys."""

    def __init__(self, window=VW, enabled=True, iconic=False, fg=OTHER, grants_front=True,
                 modifier_down_polls=0):
        self.window, self.enabled, self.iconic = window, enabled, iconic
        self.fg, self.grants_front = fg, grants_front
        self.modifier_polls = modifier_down_polls  # None = held forever
        self.calls: list = []
        self.sent: list = []

    def find_window(self):
        return self.window

    def is_enabled(self, hwnd):
        return self.enabled

    def is_iconic(self, hwnd):
        return self.iconic

    def restore(self, hwnd):
        self.calls.append(("restore", hwnd))
        self.iconic = False

    def foreground(self):
        return self.fg

    def to_front(self, hwnd):
        self.calls.append(("to_front", hwnd))
        if self.grants_front or hwnd == OTHER:
            self.fg = hwnd

    def send_keys(self, vks):
        self.sent.append(list(vks))
        self.calls.append(("send", list(vks)))

    def modifier_down(self):
        if self.modifier_polls is None:
            return True
        if self.modifier_polls > 0:
            self.modifier_polls -= 1
            return True
        return False


def make(win, **kw):
    sleeps = []
    t = WindowsHotkeyTrigger([CTRL, ALT, 0x5A], win32=win, app="Vectorworks 2027",
                             sleep=sleeps.append, **kw)
    t.sleeps = sleeps
    return t


# ---------------------------------------------------------------- parsing

@pytest.mark.parametrize("text,vks", [
    ("ctrl+alt+z", [CTRL, ALT, 0x5A]),
    ("CTRL + Alt + Z", [CTRL, ALT, 0x5A]),
    ("shift+ctrl+1", [SHIFT, CTRL, 0x31]),
    ("alt+f1", [ALT, 0x70]),
    ("ctrl+f24", [CTRL, 0x87]),
    ("z+ctrl", [CTRL, 0x5A]),  # modifiers always first
])
def test_parse_hotkey_valid(text, vks):
    assert parse_hotkey(text) == vks


@pytest.mark.parametrize("text", [
    "", "   ", "z", "ctrl", "ctrl+", "ctrl++z", "ctrl+alt+zz", "ctrl+f25", "ctrl+f0",
    "ctrl+a+b", "ctrl+ctrl+z", "win+z", "ctrl+enter", "ctrl+-",
])
def test_parse_hotkey_invalid(text):
    with pytest.raises(ValueError, match="hotkey"):
        parse_hotkey(text)


# ---------------------------------------------------------------- config

def test_hotkey_config_precedence(tmp_path):
    assert configured_hotkey(tmp_path, {}) is None
    (tmp_path / "hotkey.txt").write_text("\n  \nctrl+alt+y\nignored\n", encoding="utf-8")
    assert configured_hotkey(tmp_path, {}) == "ctrl+alt+y"
    assert configured_hotkey(tmp_path, {"VWMCP_HOTKEY": " shift+f5 "}) == "shift+f5"
    assert configured_hotkey(tmp_path, {"VWMCP_HOTKEY": "  "}) == "ctrl+alt+y"


def test_hotkey_file_with_bom(tmp_path):
    (tmp_path / "hotkey.txt").write_bytes(b"\xef\xbb\xbfctrl+alt+z\r\n")
    assert configured_hotkey(tmp_path, {}) == "ctrl+alt+z"


def test_default_trigger_per_platform(tmp_path, monkeypatch):
    monkeypatch.delenv("VWMCP_HOTKEY", raising=False)
    monkeypatch.setattr("sys.platform", "win32")
    assert trigger.default_trigger(tmp_path) is trigger.manual_trigger
    (tmp_path / "hotkey.txt").write_text("ctrl+alt+z")
    t = trigger.default_trigger(tmp_path)
    assert isinstance(t, WindowsHotkeyTrigger)
    assert t.vks == [CTRL, ALT, 0x5A] and t.hotkey_text == "ctrl+alt+z"
    assert t._win is None  # lazy: no ctypes.windll at construction
    (tmp_path / "hotkey.txt").write_text("banana")
    assert trigger.default_trigger(tmp_path) is trigger.manual_trigger  # invalid: no crash
    monkeypatch.setattr("sys.platform", "darwin")
    assert isinstance(trigger.default_trigger(tmp_path), trigger.MacTrigger)
    monkeypatch.setattr("sys.platform", "linux")
    assert trigger.default_trigger(tmp_path) is trigger.manual_trigger


# ---------------------------------------------------------------- __call__

def test_not_running():
    w = FakeWin32(window=None)
    with pytest.raises(TriggerError, match="Vectorworks 2027 is not running"):
        make(w)()
    assert w.sent == []


def test_disabled_window_does_nothing():
    w = FakeWin32(enabled=False)
    make(w)()
    assert w.calls == []


def test_iconic_is_restored_before_front():
    w = FakeWin32(iconic=True)
    make(w)()
    names = [c[0] for c in w.calls]
    assert names.index("restore") < names.index("to_front") < names.index("send")


def test_front_refused_sends_nothing():
    w = FakeWin32(grants_front=False)
    with pytest.raises(TriggerError, match="refused to bring"):
        make(w)()
    assert w.sent == []


def test_modifier_held_waits_then_errors():
    w = FakeWin32(modifier_down_polls=None)
    t = make(w)
    with pytest.raises(TriggerError, match="held down"):
        t()
    assert w.calls == [] and sum(t.sleeps) >= 1.0


def test_modifier_released_in_time_sends():
    w = FakeWin32(modifier_down_polls=3)
    make(w)()
    assert w.sent == [[CTRL, ALT, 0x5A]]


def test_happy_path_sends_once_and_returns_focus():
    w = FakeWin32()
    make(w)()
    assert w.sent == [[CTRL, ALT, 0x5A]]
    assert [c for c in w.calls if c[0] == "to_front"] == [("to_front", VW), ("to_front", OTHER)]
    assert w.fg == OTHER


def test_already_in_front_no_switch_no_return():
    w = FakeWin32(fg=VW)
    make(w)()
    assert w.sent == [[CTRL, ALT, 0x5A]]
    assert not [c for c in w.calls if c[0] == "to_front"]


def test_focus_not_returned_when_user_moved_on():
    w = FakeWin32()
    t = make(w)
    orig = w.send_keys

    def send_then_user_clicks_elsewhere(vks):
        orig(vks)
        w.fg = 300

    w.send_keys = send_then_user_clicks_elsewhere
    t()
    assert w.fg == 300
    assert [c for c in w.calls if c[0] == "to_front"] == [("to_front", VW)]


def test_focus_return_switched_off():
    w = FakeWin32()
    make(w, return_focus=False)()
    assert w.fg == VW


def test_focus_return_env_switch(monkeypatch):
    monkeypatch.setenv("VWMCP_HOTKEY_RETURN_FOCUS", "0")
    w = FakeWin32()
    make(w)()
    assert w.fg == VW


def test_failed_return_is_no_error():
    w = FakeWin32()
    t = make(w)
    orig = w.to_front

    def to_front(hwnd):
        if hwnd == OTHER:
            raise OSError("boom")
        orig(hwnd)

    w.to_front = to_front
    t()  # must not raise
    assert w.sent == [[CTRL, ALT, 0x5A]]


def test_in_flight_window():
    now = [10.0]
    w = FakeWin32()
    t = make(w, clock=lambda: now[0])
    assert not t.in_flight()
    t()
    assert t.in_flight()
    now[0] += 1.4
    assert t.in_flight()
    now[0] += 0.2
    assert not t.in_flight()


def test_target_alive():
    assert make(FakeWin32()).target_alive() is True
    assert make(FakeWin32(window=None)).target_alive() is False


def test_construction_does_not_touch_windll():
    assert WindowsHotkeyTrigger([CTRL, 0x5A])._win is None


# ---------------------------------------------------------------- doctor / client

def test_doctor_hotkey_check(tmp_path):
    c = doctor.check_hotkey(tmp_path, {})
    assert c.ok is None and "MCP Listen" in c.detail
    c = doctor.check_hotkey(tmp_path, {"VWMCP_HOTKEY": "ctrl+alt+z"})
    assert c.ok is True and "ctrl+alt+z" in c.detail
    c = doctor.check_hotkey(tmp_path, {"VWMCP_HOTKEY": "banana"})
    assert c.ok is False and "banana" in c.detail


def test_doctor_vectorworks_on_windows():
    assert doctor.check_vectorworks(None, "Vectorworks 2027", "win32").ok is False
    assert doctor.check_vectorworks(0.0, "Vectorworks 2027", "win32").ok is True


def test_doctor_run_checks_adds_hotkey_only_on_windows(tmp_path):
    kw = dict(home=tmp_path, root=tmp_path / "r", uptime=lambda: None, environ={})
    assert "hotkey" in [c.name for c in doctor.run_checks(platform="win32", **kw)]
    assert "hotkey" not in [c.name for c in doctor.run_checks(platform="darwin", **kw)]


def test_not_claimed_message_names_the_shortcut(root, fake_vs):
    from vwmcp.client import Bridge

    t = make(FakeWin32())
    t.hotkey_text = "ctrl+alt+z"
    b = Bridge(root, trigger=t, claim_timeout=0.05)
    b.platform = "win32"
    msg = b._not_claimed_message()
    assert "ctrl+alt+z" in msg and "MCP Listen" in msg
