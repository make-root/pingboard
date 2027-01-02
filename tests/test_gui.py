"""Graphical interface, driven through its own methods in a hidden window."""

import os
import sys
import subprocess

import pytest

tk = pytest.importorskip("tkinter")

from pingboard import autostart, tray
from pingboard.checks import Result
from pingboard.config import blank_line, make_check
from pingboard.events import Popup
from pingboard.gui import COLORS, App
from pingboard.popups import MOST
from pingboard.session import Session


@pytest.fixture(scope="module")
def display():
    try:
        root = tk.Tk()
    except tk.TclError as error:
        pytest.skip(f"no display: {error}")
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def app(display, tmp_path):
    made = []

    def make(text, lang="en"):
        path = tmp_path / "p.conf"
        path.write_text(text, encoding="utf-8")
        window = tk.Toplevel(display)
        window.withdraw()
        app = App(window, Session(path, lang))
        app.path, app.alerts, app.answer = path, [], True
        app.alert = app.alerts.append
        app.ask = lambda title, text: app.answer
        app.root.update()
        made.append(window)
        return app

    yield make
    for window in made:
        window.destroy()


def fill(app, **values):
    for key, value in values.items():
        app.dialog.vars[key].set(value)
        if key == "kind":
            app.dialog._show_fields()


def cells(app):
    rows = [app.tree.item(i, "values") for i in app.tree.get_children()]
    return [" ".join(row[:2]).strip() for row in rows]


def test_same_scenario_as_in_the_console(app):
    a = app("127.0.0.1 dns\n")
    a.select(0)
    a.add()
    fill(a, host="localhost", kind="dns")
    a.dialog.save()
    assert a.path.read_text() == "127.0.0.1 dns\nlocalhost  dns\n" and a.selected == 1
    a.change()
    fill(a, name="Имя")
    a.dialog.save()
    assert a.path.read_text(encoding="utf-8").endswith("localhost  dns  name=Имя\n")
    a.shift(-1)
    assert a.selected == 0
    a.add_blank()
    a.shift(-1)
    a.shift(1)
    assert a.path.read_text(encoding="utf-8") == "localhost  dns  name=Имя\n\n127.0.0.1 dns\n"
    a.select(2)
    a.answer = False
    a.delete()
    assert len(a.shown) == 3
    a.answer = True
    a.delete()
    assert a.path.read_text(encoding="utf-8") == "localhost  dns  name=Имя\n\n"
    assert cells(a) == ["Имя localhost", ""] and a.selected == 1


def test_fields_follow_the_kind(app):
    a = app("")
    a.add()
    visible = lambda: {k for k, (label, _) in a.dialog.rows.items() if label.grid_info()}
    always = {"enabled", "host", "kind", "name", "interval", "timeout", "sound_down", "sound_up"}
    assert visible() == always
    fill(a, kind="https")
    assert visible() == set(a.dialog.rows)
    fill(a, kind="port")
    assert visible() == always | {"port"}


def test_mistake_keeps_the_window_open(app):
    a = app("")
    a.add()
    fill(a, host="bad host")
    a.dialog.save()
    assert a.dialog and "bad host name" in a.dialog.note.get() and a.path.read_text() == ""
    a.dialog._hint(a.dialog.fields[0])  # the field gets the focus again
    assert "bad host name" in a.dialog.note.get()
    fill(a, host="good")
    assert "bad host name" not in a.dialog.note.get()
    a.dialog.save()
    assert a.dialog is None and a.path.read_text() == "good  ping\n"


def test_header_and_invalid_line(app):
    a = app("oops\n")
    a.add_header()
    fill(a, title="Group")
    a.dialog.save()
    a.select(0)
    a.change()
    fill(a, raw="oops ping\nevil ping")  # pasted text with a line break
    a.dialog.save()
    assert a.dialog
    fill(a, raw="oops ping")
    a.dialog.save()
    assert a.path.read_text() == "oops ping\n[Group]\n"


def test_settings_change_language_at_once(app):
    a = app("a ping\n", lang=None)
    assert a.buttons["g_add"]["text"] == "Add"
    a.settings()
    fill(a, interval="0")
    a.dialog.save()
    assert "interval must be" in a.dialog.note.get()
    fill(a, interval="15", lang="Українська")
    a.dialog.save()
    assert a.path.read_text() == "@interval 15\n@lang uk\na ping\n"
    assert a.buttons["g_add"]["text"] == "Додати"
    assert a.tree.heading("host", "text") == "Вузол"


def test_refresh_keeps_selection_and_scrolling(app):
    a = app("".join(f"h{i} ping\n" for i in range(200)))
    a.select(150)
    a.root.update()
    before = a.tree.yview()
    a.session.engine._finish(make_check("h3", "ping"), Result(True, "reply", ms=1.0))
    a.session.engine._finish(make_check("h4", "ping"), Result(False, "no_reply"))
    a.refresh()
    assert a.selected == 150 and a.tree.yview()[0] == before[0]
    assert a.tree.item("3", "values")[3] == "OK" and a.tree.item("3", "tags") == ("ok",)
    assert a.tree.item("4", "tags") == ("fail",)
    assert a.count["text"] == "OK 1   FAIL 1"


def test_outside_change(app):
    a = app("a ping\nb ping\n")
    a.select(1)
    a.path.write_text("new ping\na ping\nb ping\n")
    a.poll()
    assert cells(a) == ["new", "a", "b"] and a.selected == 2
    assert "read again" in a.note["text"]
    a.change()
    a.path.write_text("c ping\n")
    with pytest.raises(Exception) as caught:
        a.dialog.save()
    a._on_exception(caught.type, caught.value, caught.tb)
    assert a.dialog is None and "Repeat the edit" in a.alerts[0]
    assert a.path.read_text() == "c ping\n" and cells(a) == ["c"]


def test_change_while_the_delete_question_is_open(app):
    a = app("a ping\nb ping\n")
    a.select(0)

    def ask(title, text):
        a.path.write_text("z ping\na ping\n")
        a.poll()
        return True

    a.ask = ask
    a.delete()
    assert a.path.read_text() == "z ping\na ping\n" and a.alerts


def test_write_error(app, monkeypatch):
    a = app("a ping\n")

    def fail(*_):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(os, "replace", fail)
    a.add()
    fill(a, host="b")
    a.dialog.save()
    assert a.dialog and "Cannot write" in a.dialog.note.get()


@pytest.mark.parametrize("native", [True, False])
def test_theme_setting(app, native):
    """native=False: the styles that Windows and Linux use."""
    a = app("a ping\n")
    a._aqua = a._aqua and native
    color = lambda: str(a.tree.tag_configure("ok", "foreground"))
    for text, column in (("dark", 1), ("light", 0), ("dark", 1)):
        a.settings()
        fill(a, theme=text)
        a.dialog.save()
        assert f"@theme {text}\n" in a.path.read_text()
        assert color() == COLORS["ok"][column]
        a.add()  # a window in the new look opens
        a.root.update()
        a.dialog.close()
    a.edit(lambda doc: doc.set_settings({"theme": "light"}))


def test_theme_changed_in_the_file(app):
    a = app("@theme light\na ping\n")
    a.path.write_text("@theme dark\na ping\n")
    a.poll()
    a.refresh()
    assert str(a.tree.tag_configure("ok", "foreground")) == COLORS["ok"][1]


def test_font_size(app):
    a = app("@font_size 13\nlocalhost ping\n")
    a.root.geometry("1200x500")
    a.root.deiconify()
    a.root.update()
    host = a.tree.column("host", "width")
    a.settings()
    fill(a, font_size="32")
    a.dialog.save()
    assert a.path.read_text() == "@font_size 32\nlocalhost ping\n"
    assert a._font.actual("size") == a._bold.actual("size") == 32
    assert a.tree.column("host", "width") > 2 * host - 24
    a.root.update()
    assert a.tree.bbox("0")[3] >= a._font.metrics("linespace")
    a.zoom(1)
    assert a.session.font_size == "36"
    a.zoom(-1)
    a.zoom(-1)
    assert a.session.font_size == "28"
    a.edit(lambda doc: doc.set_settings({"theme": "dark"}))  # the new look keeps the size
    assert a._font.actual("size") == 28
    a.zoom(0)
    assert a.session.font_size == "auto" and a._font.actual("size") == a._usual_size
    a.edit(lambda doc: doc.set_settings({"font_size": "96"}))
    a.zoom(1)
    assert a.session.font_size == "96"


@pytest.mark.parametrize("native", [True, False])
def test_font_fits_the_window(app, native):
    a = app("@font_size fit\n@theme dark\n[Group]\n" + "host.local ping\n" * 4)
    a._aqua = a._aqua and native
    a._dark = None

    def resize(size):
        a.root.geometry(size)
        a.root.deiconify()
        a.root.update()
        a.refresh()
        a.root.update()
        return a._font.actual("size")

    def in_view():
        boxes = [a.tree.bbox(i) for i in a.tree.get_children()]
        end = boxes[-1] and boxes[-1][1] + boxes[-1][3]
        return all(boxes) and end <= a.tree.winfo_height()

    small = resize("900x400")
    assert small > a._usual_size and in_view()
    large = resize("1250x650")
    assert large > small and in_view()
    assert sum(a.tree.column(c, "width") for c in ("host", "kind", "word", "since")) < 1250
    a.edit(lambda doc: doc.set_settings({"theme": "light"}))
    assert a._font.actual("size") == large
    a.zoom(-1)
    a.edit(lambda doc: doc.set_settings({"font_size": "fit"}))
    assert a._font.actual("size") == large
    a.edit(lambda doc: [doc.insert_after(0, blank_line()) for _ in range(9)])
    a.root.update()
    assert a._usual_size < a._font.actual("size") < large and in_view()
    a.edit(lambda doc: [doc.insert_after(0, blank_line()) for _ in range(90)])
    assert a._font.actual("size") == a._usual_size  # the list is scrolled instead


def test_font_keys(app):
    a = app("@font_size 20\na ping\n")
    a.root.deiconify()
    a.root.update()
    a.tree.focus_force()
    a.root.update()
    key = "Command" if a._aqua else "Control"
    for event, size in (("equal", "24"), ("plus", "28"), ("minus", "24"), ("Key-0", "auto")):
        a.tree.event_generate(f"<{key}-{event}>")
        a.root.update()
        assert a.session.font_size == size


def test_buttons_and_menu_work(app):
    a = app("a ping\n")
    a.select(0)
    for name in a.buttons:
        a.buttons[name].invoke()
        if a.dialog:
            a.dialog.close()
    assert a.path.read_text() == "a ping\n"  # blank line added, then deleted
    assert a.menu.index("end") == 13


@pytest.mark.parametrize("lang", ["en", "ru", "uk"])
def test_toolbar_fits_the_window(app, lang):
    a = app("a ping\n", lang=lang)
    assert a.root.minsize()[0] >= a.buttons["g_add"].master.winfo_reqwidth()
    assert a.root.minsize()[0] <= 1000


def test_sound_field(app, tmp_path):
    a = app("a ping\n", lang="ru")
    played = []
    a.session.play = lambda key, value: played.append((key, value))
    a.select(0)
    a.change()
    down, up = (next(f for f in a.dialog.fields if f.key == k) for k in ("sound_down", "sound_up"))
    assert a.dialog.vars["sound_down"].get() == "как в настройках"
    fill(a, sound_down="тревога")
    a.dialog.listen(down)
    a.dialog.choose_file = lambda: "/tmp/my sound.wav"
    a.dialog.browse(up)
    a.dialog.choose_file = lambda: ""  # cancelled
    a.dialog.browse(up)
    a.dialog.save()
    assert played == [("sound_down", "alarm")]
    assert a.path.read_text() == 'a  ping  sound_down=alarm  sound_up="/tmp/my sound.wav"\n'


def test_listening_to_a_missing_file(app):
    a = app("")
    a.settings()
    fill(a, sound_up="none.wav")
    a.dialog.listen(next(f for f in a.dialog.fields if f.key == "sound_up"))
    assert "not found" in a.dialog.note.get()


def test_popups(app):
    a = app("")
    a.root.winfo_screenheight = lambda: 900  # some test machines have a tiny screen
    for i in range(MOST + 2):
        a.popups.show(Popup(i % 2 == 0, "Down", (f"host{i}  ping: no reply",)))
    a.root.update()
    windows = a.popups.windows
    assert len(windows) == MOST
    places = sorted((w.winfo_y(), w.winfo_y() + w.winfo_height()) for w in windows)
    assert all(end <= start for (_, end), (start, _) in zip(places, places[1:]))
    raised = []
    a.popups._on_click = lambda: raised.append(1)
    a.popups._clicked(windows[0])
    a.popups.close(windows[0])
    assert len(a.popups.windows) == MOST - 2 and raised == [1]
    for _ in range(MOST):  # too tall to fit all
        a.popups.show(Popup(False, "Down", ("x" * 3000,)))
    a.root.update()
    assert len(a.popups.windows) < MOST


class FakeTray:
    has_menu = True

    def __init__(self, root, tr, actions):
        self.actions, self.shown, self.closed = actions, None, False

    def update(self, state, text):
        self.shown = state, text

    def poll(self):
        pass

    def close(self):
        self.closed = True


def test_closing_hides_the_window_in_the_tray(app, monkeypatch):
    monkeypatch.setattr(tray, "create", FakeTray)
    a = app("a ping\nb ping\n")
    a.root.deiconify()
    assert a.add_tray() and a.tray.shown == ("wait", "Pingboard: OK 0, FAIL 0")
    a.session.engine._finish(make_check("a", "ping"), Result(True, "reply", ms=1.0))
    a.refresh()
    assert a.tray.shown[0] == "ok"
    a.session.engine._finish(make_check("b", "ping"), Result(False, "no_reply"))
    a.refresh()
    assert a.tray.shown == ("fail", "Pingboard: OK 1, FAIL 1")
    a.close()
    assert a.root.state() == "withdrawn"
    a.tray.actions["tray_open"]()
    assert a.root.state() == "normal"
    a.add()
    a.close()  # not while something is being typed
    assert a.dialog and a.root.state() == "normal"
    a.dialog.close()
    icon = a.tray
    a.tray.actions["tray_quit"]()
    assert icon.closed and a.stopped and not a.root.winfo_exists()


def test_without_a_tray_the_window_does_not_hide(app, monkeypatch):
    monkeypatch.setattr(tray, "create", lambda *_: None)
    a = app("a ping\n")
    monkeypatch.setattr(tray, "missing", lambda: False)
    a.start_tray(hidden=True, tries=1)
    assert a.root.state() == "withdrawn" and not a.message
    a.start_tray(hidden=True, tries=0)
    assert a.root.state() == "normal"
    a.close()
    assert a.stopped and not a.root.winfo_exists()


def test_missing_tray_library_is_named(app, monkeypatch):
    monkeypatch.setattr(tray, "create", lambda *_: None)
    monkeypatch.setattr(tray, "missing", lambda: True)
    a = app("a ping\n")
    a.start_tray(hidden=True)
    a.refresh()
    assert a.root.state() == "normal" and "python-pystray" in a.note.cget("text")
    a._forget("another message")
    assert a.message
    a._forget(a.message)
    assert not a.message


def test_switch_a_row_off(app):
    a = app("[Group]\na ping name=x  # note\n")
    a.toggle()  # nothing is selected
    a.select(0)
    a.toggle()
    a._name_toggle()
    assert a.menu.entrycget(1, "state") == "disabled"
    a.select(1)
    a._name_toggle()
    assert a.menu.entrycget(1, "label") == "Switch off"
    a.menu.invoke(1)
    assert a.path.read_text() == "[Group]\na  ping  name=x  enabled=no  # note\n"
    assert a.tree.item("1")["values"][3] == "off" and a.selected == 1
    a._name_toggle()
    assert a.menu.entrycget(1, "label") == "Switch on"
    a.change()
    assert a.dialog.vars["enabled"].get() == "no"
    fill(a, enabled="yes")
    a.dialog.save()
    assert a.path.read_text() == "[Group]\na  ping  name=x  # note\n"


def test_autostart_question_and_setting(app, monkeypatch):
    state = ["off"]
    monkeypatch.setattr(autostart, "get", lambda: state[0])
    monkeypatch.setattr(autostart, "set", lambda mode, path: state.insert(0, mode))
    a = app("a ping\n")
    a.ask_autostart()
    assert list(a.dialog.vars) == ["autostart"]
    fill(a, autostart="graphical version")
    a.dialog.save()
    assert state[0] == "window" and a.dialog is None
    a.settings()
    assert a.dialog.vars["autostart"].get() == "graphical version"
    fill(a, autostart="off", interval="0")
    a.dialog.save()
    assert a.dialog and state[0] == "window"  # a mistake: nothing is saved
    fill(a, interval="7")
    a.dialog.save()
    assert state[0] == "off" and a.path.read_text() == "@interval 7\na ping\n"


def test_no_tkinter():
    code = ("import sys; sys.modules['tkinter'] = None\n"
            "from pingboard.cli import main; sys.exit(main(['--gui', '--lang', 'en', '--config', 'x']))")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=20)
    assert done.returncode == 2 and "needs tkinter" in done.stderr
    assert "Traceback" not in done.stderr
