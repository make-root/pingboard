"""Graphical interface, driven through its own methods in a hidden window."""

import os
import sys
import subprocess

import pytest

tk = pytest.importorskip("tkinter")

from pingboard.checks import Result
from pingboard.config import make_check
from pingboard.gui import COLORS, App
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
    return [app.tree.item(i, "values")[0] for i in app.tree.get_children()]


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
    assert cells(a) == ["Имя (localhost)", ""] and a.selected == 1


def test_fields_follow_the_kind(app):
    a = app("")
    a.add()
    visible = lambda: {k for k, (label, _) in a.dialog.rows.items() if label.grid_info()}
    assert visible() == {"host", "kind", "name", "interval", "timeout"}
    fill(a, kind="https")
    assert visible() == set(a.dialog.rows)
    fill(a, kind="port")
    assert visible() == {"host", "kind", "port", "name", "interval", "timeout"}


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
    assert a.tree.item("3", "values")[2] == "OK" and a.tree.item("3", "tags") == ("ok",)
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


def test_buttons_and_menu_work(app):
    a = app("a ping\n")
    a.select(0)
    for name in a.buttons:
        a.buttons[name].invoke()
        if a.dialog:
            a.dialog.close()
    assert a.path.read_text() == "a ping\n"  # blank line added, then deleted
    assert a.menu.index("end") == 9


@pytest.mark.parametrize("lang", ["en", "ru", "uk"])
def test_toolbar_fits_the_window(app, lang):
    a = app("a ping\n", lang=lang)
    assert a.root.minsize()[0] >= a.buttons["g_add"].master.winfo_reqwidth()
    assert a.root.minsize()[0] <= 1000


def test_no_tkinter():
    code = ("import sys; sys.modules['tkinter'] = None\n"
            "from pingboard.cli import main; sys.exit(main(['--gui', '--lang', 'en', '--config', 'x']))")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)}
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=20)
    assert done.returncode == 2 and "needs tkinter" in done.stderr
    assert "Traceback" not in done.stderr
