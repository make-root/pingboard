"""Console interface: on a pretend screen, and once in a real terminal."""

import os
import select
import subprocess
import sys
import time

import pytest

curses = pytest.importorskip("curses")

from pingboard import autostart, forms
from pingboard.checks import Result
from pingboard.config import ConfigError, make_check
from pingboard.events import Popup
from pingboard.i18n import TEXTS, Translator, clip, width
from pingboard.session import EditError, Session
from pingboard.tui import Tui

ATTRS = dict.fromkeys(["header", "title", "wait", "ok", "fail", "invalid"], 0)
NAMED = {"<up>": curses.KEY_UP, "<down>": curses.KEY_DOWN, "<left>": curses.KEY_LEFT,
         "<right>": curses.KEY_RIGHT, "<end>": curses.KEY_END, "<home>": curses.KEY_HOME,
         "<del>": curses.KEY_DC, "<bs>": "\x7f", "<enter>": "\n", "<esc>": "\x1b",
         "<resize>": curses.KEY_RESIZE, "<f2>": curses.KEY_F2}


class Screen:
    def __init__(self, rows, cols):
        self.size, self.keys, self.cells = (rows, cols), [], {}

    def getmaxyx(self):
        return self.size

    def erase(self):
        self.cells = {}

    def refresh(self):
        pass

    def get_wch(self):
        if not self.keys:
            raise curses.error("no input")
        return self.keys.pop(0)

    def addstr(self, y, x, text, attr):
        rows, cols = self.size
        assert 0 <= y < rows and 0 <= x and x + width(text) <= cols, (y, x, text)
        for i, char in enumerate(text):
            self.cells[y, x + i] = char
        if (y, x + len(text)) == (rows - 1, cols):
            raise curses.error("like the real one, after the last cell")

    def text(self):
        rows, cols = self.size
        return "\n".join("".join(self.cells.get((y, x), " ") for x in range(cols)).rstrip()
                         for y in range(rows))


@pytest.fixture
def ui(tmp_path, monkeypatch):
    """The engine is not started, so nothing is checked for real."""
    # Called on Windows only, and it needs a real screen.
    monkeypatch.setattr(curses, "resize_term", lambda rows, cols: None, raising=False)

    def make(text, rows=24, cols=80, lang="en"):
        path = tmp_path / "p.conf"
        path.write_text(text, encoding="utf-8")
        themes = []
        ui = Tui(Screen(rows, cols), Session(path, lang), lambda theme: themes.append(theme) or ATTRS)
        ui.themes = themes
        ui.path = path
        return ui
    return make


def press(ui, *keys):
    going = True
    for key in keys:
        ui.screen.keys += [NAMED[key]] if key in NAMED else list(key)
        while ui.screen.keys:
            going = ui.step()
    ui.draw()
    return going


def test_add_check(ui):
    t = ui("a ping\nb ping\n")
    press(t, "a", "My NAS", "<down>", "nas.local", "<down>", "<right>", "<right>", "<right>",
          "<down>", "22", "<enter>")
    assert t.path.read_text() == 'a ping\nnas.local  port:22  name="My NAS"\nb ping\n'
    assert t.selected == 1 and t.dialog is None


def test_mistake_keeps_the_form_open(ui):
    t = ui("")
    press(t, "a", "<down>", "bad host", "<enter>")
    assert t.dialog and "bad host name" in t.screen.text() and t.path.read_text() == ""
    press(t, *["<bs>"] * 5, "<enter>")
    assert t.dialog is None and t.path.read_text() == "bad  ping\n"


def test_edit_keeps_comment_and_options(ui):
    t = ui("x ping\nh https path=/a verify=no  # note\n")
    press(t, "<down>", "<enter>", "<down>", "<home>", "<del>", "web", "<enter>")
    assert t.path.read_text() == "x ping\nweb  https  path=/a  verify=no  # note\n"


def test_changing_kind_drops_options_that_do_not_fit(ui):
    t = ui("h https:8443 path=/a verify=no\n")
    press(t, "<enter>", "<down>", "<down>", "<left>", "<left>", "<enter>")
    assert t.path.read_text() == "h  ping\n"


def test_blank_header_move_delete(ui):
    t = ui("a ping\nb ping\n")
    press(t, "b", "h", "Group 1", "<enter>")
    assert t.path.read_text() == "a ping\n\n[Group 1]\nb ping\n"
    press(t, "K", "K")
    assert t.path.read_text() == "[Group 1]\na ping\n\nb ping\n" and t.selected == 0
    press(t, "J", "d")
    assert "Delete the row?" in t.screen.text() and "Group 1" in t.screen.text()
    press(t, "<esc>")
    assert t.path.read_text() == "a ping\n[Group 1]\n\nb ping\n"
    press(t, "d", "<enter>", "<end>", "d", "<enter>")
    assert t.path.read_text() == "a ping\n\n" and t.selected == 1


def test_russian_and_ukrainian_layouts(ui):
    t = ui("a ping\nb ping\n")
    press(t, "и", "Л", "О")
    assert t.path.read_text() == "a ping\n\nb ping\n"
    press(t, "ф", "<down>", "хост", "<enter>")  # typed text is not translated
    assert "хост  ping" in t.path.read_text(encoding="utf-8")
    press(t, "і")
    assert t.dialog.title == "Settings"
    press(t, "<esc>", "ы")
    assert t.dialog.title == "Settings"
    assert press(t, "<esc>", "й") is False


def test_fix_invalid_line(ui):
    t = ui("oops\n@intervall 5\nz ping\n")
    press(t, "<enter>", " telnet", "<enter>")
    assert "unknown check" in t.screen.text()
    press(t, *["<bs>"] * 6, "ping", "<enter>")
    press(t, "<down>", "<enter>", "<home>", *["<right>"] * 9, "<del>", "<enter>")
    assert t.path.read_text() == "oops ping\n@interval 5\nz ping\n"
    assert t.session.store.doc.settings["interval"] == "5"


def test_settings(ui):
    t = ui("a ping\n", lang=None)
    press(t, "s", "<bs>", "<bs>", "0", "<enter>")
    assert "interval must be" in t.screen.text()
    press(t, "<bs>", "15", "<down>", "<down>", "<right>", "<right>", "<enter>")
    assert t.path.read_text() == "@interval 15\n@lang ru\na ping\n"
    assert "Узел" in t.screen.text()  # the language changes at once


def test_sound_field(ui):
    t = ui("a ping\n")
    played = []
    t.session.play = lambda key, value: played.append((key, value))
    t.dialog = None
    press(t, "<enter>", "<up>", "<right>", "<right>", "<right>")  # the last field: sound_up
    assert "< alarm >" in t.screen.text() and "F2" in t.screen.text()
    press(t, "<f2>", "<up>", "ping.wav", "<left>", "<left>", "<left>", "<left>", "2", "<enter>")
    assert played == [("sound_up", "alarm")]
    assert t.path.read_text() == "a  ping  sound_down=ping2.wav  sound_up=alarm\n"
    press(t, "<enter>", "<up>", "<up>", *["<bs>"] * 9)  # erased: as in the settings again
    assert "< as in the settings >" in t.screen.text()
    press(t, "<enter>")
    assert t.path.read_text() == "a  ping  sound_up=alarm\n"


def test_popup(ui, monkeypatch):
    t = ui("a ping\n")
    popups = [Popup(False, "Down", ("a  ping: no reply",)), Popup(True, "Up again", ("b  ping: reply",))]
    t.session.reporter.take_popups = lambda: [popups.pop(0)] if popups else []
    press(t, "a")  # the first one waits until the form is closed
    assert "no reply" not in t.screen.text()
    press(t, "<esc>")
    assert "Down" in t.screen.text() and "b  ping: reply" in t.screen.text()
    now = time.monotonic()
    monkeypatch.setattr(time, "monotonic", lambda: now + 60)
    t.draw()
    assert "no reply" not in t.screen.text() and not t.popups
    popups.append(Popup(False, "Down", ("c  ping: no reply",)))
    t.step()
    assert "c  ping: no reply" in t.screen.text()
    press(t, "<esc>")
    assert "no reply" not in t.screen.text()


def test_theme_is_applied_once_when_it_changes(ui):
    t = ui("a ping\n")
    press(t, "s", *["<down>"] * 3, "<right>", "<right>", "<enter>")
    assert t.path.read_text() == "@theme dark\na ping\n"
    assert t.themes == ["auto", "dark"]


def test_font_size_that_is_not_in_the_list(ui):
    t = ui("@font_size 15\na ping\n")
    press(t, "s", *["<down>"] * 4)
    assert "< 15 >" in t.screen.text()
    press(t, "<right>")
    assert "< normal >" in t.screen.text()
    press(t, "<right>", "<enter>")
    assert t.path.read_text() == "@font_size fit\na ping\n"


def test_switch_a_row_off(ui):
    t = ui("[Group]\na ping  # note\n")
    press(t, "o")  # a header
    assert t.path.read_text() == "[Group]\na ping  # note\n"
    press(t, "<down>", "o")
    assert t.path.read_text() == "[Group]\na  ping  enabled=no  # note\n"
    assert " off" in t.screen.text() and "waiting" not in t.screen.text()
    press(t, "щ")  # the same key in a Cyrillic layout
    assert t.path.read_text() == "[Group]\na  ping  # note\n"


def test_awake_in_the_settings(ui):
    t = ui("a ping\n")
    press(t, "s", "<up>", "<up>", "<right>", "<right>")
    assert "< the computer and the screen >" in t.screen.text()
    press(t, "<enter>")
    assert t.path.read_text() == "@awake screen\na ping\n"


@pytest.mark.parametrize("gui", [True, False])
def test_autostart_in_the_settings(ui, monkeypatch, gui):
    state = ["off"]
    monkeypatch.setattr(autostart, "has_gui", lambda: gui)
    monkeypatch.setattr(autostart, "has_screen", lambda: gui)
    monkeypatch.setattr(autostart, "get", lambda: state[0])
    monkeypatch.setattr(autostart, "set", lambda mode, path: state.insert(0, mode))
    t = ui("a ping\n")
    press(t, "s", "<up>", "<right>")  # the last field
    assert ("graphical version: no graphics here" in t.screen.text()) is not gui
    press(t, "<right>")
    assert "< console version >" in t.screen.text()
    press(t, "<enter>")
    assert state[0] == "console" and t.path.read_text() == "a ping\n"
    assert ("tmux -L pingboard attach" in " ".join(t.screen.text().split())) is not gui


def test_mistake_in_the_settings_leaves_autostart_alone(ui, monkeypatch):
    monkeypatch.setattr(autostart, "set", lambda mode, path: pytest.fail("was called"))
    t = ui("a ping\n")
    press(t, "s", "x", "<up>", "<left>", "<enter>")
    assert "interval must be" in " ".join(t.screen.text().split())


@pytest.mark.parametrize("gui, keys, chosen", [
    (True, ["<right>", "<enter>"], ["window"]), (True, ["<esc>"], []),
    (False, ["<enter>"], ["console"]), (False, ["<esc>"], [])])
def test_autostart_question(ui, monkeypatch, gui, keys, chosen):
    calls = []
    monkeypatch.setattr(autostart, "has_gui", lambda: gui)
    monkeypatch.setattr(autostart, "set", lambda mode, path: calls.append(mode))
    t = ui("a ping\n")
    t.ask_autostart()
    t.draw()
    assert "Start with the system?" in t.screen.text()
    assert ("graphical" in t.screen.text()) is False
    press(t, *keys)
    assert calls == chosen and t.dialog is None


def test_outside_change_is_taken_in(ui):
    t = ui("a ping\nb ping\n")
    press(t, "<down>")
    t.path.write_text("new ping\na ping\nb ping\n")
    press(t, "x")  # a key without a meaning
    assert t.selected == 2 and "read again" in t.screen.text()
    press(t, "<enter>")
    t.path.write_text("b ping\n")
    press(t, "X", "<enter>")
    assert t.path.read_text() == "b ping\n"  # nothing was overwritten
    assert "Repeat the edit" in " ".join(t.screen.text().split())
    assert t.dialog is None and t.selected == 0


def test_write_error_is_shown_and_input_kept(ui, monkeypatch):
    t = ui("a ping\n")

    def fail(*_):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(os, "replace", fail)
    press(t, "b")
    assert "Cannot write" in t.screen.text()
    press(t, "a", "<down>", "host", "<enter>")
    assert t.dialog.values["host"] == "host" and "Cannot write" in t.screen.text()


def test_broken_file_is_reported(ui):
    t = ui("a ping\n")
    t.path.write_bytes(b"\xff")
    press(t, "x", "<down>")
    text = t.screen.text()
    assert "not in UTF-8" in " ".join(text.split()) and "\na  " in text


def test_columns_and_status(ui):
    t = ui("[Group]\ngood ping\nbad ping name=Имя\n\noops\n", cols=100)
    engine = t.session.engine
    engine._finish(make_check("good", "ping"), Result(True, "reply", ms=1.0))
    engine._finish(make_check("bad", "ping"), Result(False, "no_reply"))
    t.draw()
    lines = t.screen.text().splitlines()
    assert lines[0].endswith("OK 1  FAIL 1")
    assert lines[1].split() == ["Name", "Host", "Check", "Status", "Since", "Details"]
    assert lines[2] == "Group" and lines[5] == ""
    assert lines[3].split()[0] == "good" and lines[3].endswith("reply, 1.0 ms")
    assert lines[4].split()[:4] == ["Имя", "bad", "ping", "FAIL"]
    assert "file error" in lines[6]


@pytest.mark.parametrize("lang", ["en", "ru", "uk"])
@pytest.mark.parametrize("size", [(24, 80), (10, 40), (5, 20), (2, 5), (1, 1)])
def test_any_window_size(ui, size, lang):
    """Screen.addstr fails the test if anything is drawn outside the window."""
    t = ui("[Group]\n" + "host-with-a-long-name.example.com https path=/x\noops\n\n" * 20,
           *size, lang=lang)
    press(t, "<end>", "<home>", "<down>", "?", "<down>", "q", "<enter>")
    for _ in range(9):
        press(t, "<down>")
    popup = Popup(False, TEXTS["popup_down"][0], ("host-with-a-long-name.example.com: x" * 3,) * 4)
    t.popups = [[popup, None]] * 3
    t.draw()
    press(t, "long" * 30, "<enter>", "<esc>", "s", "<up>", "<esc>", "d", "<esc>", "<resize>")
    assert t.dialog is None
    empty = ui("", *size, lang=lang)
    press(empty, "d", "<enter>", " ", "K", "J", "r", "<end>")


def test_scrolling_keeps_selection_visible(ui):
    t = ui("".join(f"h{i} ping\n" for i in range(50)), rows=10, cols=40)
    for key, name in (("<end>", "h49"), ("<home>", "h0 "), ("<down>", "h1 ")):
        press(t, key)
        assert name in t.screen.text()


def test_cut_details_are_shown_in_full_below(ui):
    t = ui("oops\na ping\n", rows=10, cols=40)
    press(t, "<home>")
    assert "write a host and a check: ping, http, https, port:N or dns" in " ".join(
        t.screen.text().split())
    press(t, "<down>")
    assert "port:N or dns" not in t.screen.text()


def test_clip():
    assert [clip("привет", n) for n in (6, 4, 1, 0)] == ["привет", "при…", "…", ""]
    assert width(clip("日本語", 4)) <= 4


# Shared by both interfaces

def test_form_values_round_trip():
    check = make_check("h", "https", "8443", name="N n", path="/p", expect="2xx",
                       verify="no", interval="5", timeout="1.5")
    assert forms.check_from(forms.check_values(check)).check == check
    with pytest.raises(ConfigError):
        forms.check_from(forms.check_values())


def test_every_field_is_translated():
    tr = Translator("en")
    groups = (forms.CHECK_FIELDS, forms.HEADER_FIELDS, forms.RAW_FIELDS, forms.SETTINGS_FIELDS)
    for field in sum(groups, ()):
        assert field.label in TEXTS and (not field.hint or field.hint in TEXTS)
        assert all(field.choice_text(choice, tr) for choice in field.choices)


def test_edit_error_text(ui):
    t = ui("a ping\n")
    t.path.write_text("b ping\n")
    with pytest.raises(EditError) as caught:
        t.session.edit(lambda doc: doc.delete(0))
    assert caught.value.stale and t.path.read_text() == "b ping\n"


# A real terminal

@pytest.mark.skipif(sys.platform == "win32", reason="needs a pseudo-terminal")
@pytest.mark.parametrize("size", [(24, 80), (10, 40)])
def test_real_terminal(tmp_path, size):
    import fcntl
    import pty
    import struct
    import termios

    path = tmp_path / "p.conf"
    path.write_text("@notify off\n@log off\n127.0.0.1 dns\n")
    master, slave = pty.openpty()
    if not os.isatty(slave):  # new glibc under an old x86 emulator
        pytest.skip("pseudo-terminals do not work on this system")
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", *size, 0, 0))
    env = {**os.environ, "TERM": "xterm-256color", "PYTHONPATH": os.pathsep.join(sys.path)}
    process = subprocess.Popen(
        [sys.executable, "-m", "pingboard", "--lang", "ru", "--config", str(path)],
        stdin=slave, stdout=slave, stderr=slave, env=env, start_new_session=True)
    os.close(slave)
    output = b""

    def read_until(done):
        nonlocal output
        end = time.monotonic() + 10
        while not done():
            assert time.monotonic() < end, output.decode(errors="replace")
            if select.select([master], [], [], 0.05)[0]:
                try:
                    output += os.read(master, 65536)
                except OSError:  # the program has closed the terminal
                    return

    def send(keys, expected):
        os.write(master, keys.encode())
        read_until(lambda: path.read_text(encoding="utf-8").split("off\n")[-1] == expected)

    try:
        read_until(lambda: "Узел".encode() in output)
        send("ф\tlocalhost\t\x1bOC\x1bOC\x1bOC\x1bOC\r", "127.0.0.1 dns\nlocalhost  dns\n")
        send("\rИмя\r", "127.0.0.1 dns\nlocalhost  dns  name=Имя\n")
        send("K", "localhost  dns  name=Имя\n127.0.0.1 dns\n")
        send("b", "localhost  dns  name=Имя\n\n127.0.0.1 dns\n")
        send("\x1bOBd\r", "localhost  dns  name=Имя\n\n")
        output = b""
        os.write(master, b"s\t\t\t\x1bOC\r")  # the light theme
        read_until(lambda: "@theme light" in path.read_text(encoding="utf-8"))
        read_until(lambda: b"48;5;231" in output)  # its background
        os.write(master, b"q")
        read_until(lambda: process.poll() is not None)
        assert process.wait(5) == 0
        assert b"Traceback" not in output
    finally:
        process.kill()
        os.close(master)
