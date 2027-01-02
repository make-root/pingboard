"""Scheduler, translations, log, notifications and the command line."""

import os
import re
import string
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

import pytest

from pingboard import cli, events, i18n
from pingboard.checks import Result
from pingboard.config import SETTING_DEFAULTS, Document, make_check
from pingboard.engine import Engine, Event
from pingboard.i18n import TEXTS, Translator

SRC = Path(cli.__file__).parent
UP, DOWN = Result(True, "reply", ms=1.0), Result(False, "no_reply")


def wait(condition, seconds=3):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


@pytest.fixture
def engine():
    made = []

    def make(text, runner, **kwargs):
        engine = Engine(runner=runner, **kwargs)
        engine.load(Document.parse(text))
        engine.start()
        made.append(engine)
        return engine

    yield make
    for engine in made:
        engine.stop()


# Scheduler

def test_interval_and_manual_check(engine):
    calls = []
    e = engine("@interval 1\nfast ping\nslow ping interval=60\n",
               lambda check, timeout: calls.append(check.host) or UP)
    wait(lambda: calls.count("fast") >= 2)
    assert calls.count("slow") == 1
    e.check_now(make_check("slow", "ping", interval="60"))
    wait(lambda: calls.count("slow") == 2)


def test_timeout_is_passed(engine):
    seen = {}
    engine("@timeout 7\na ping\nb ping timeout=2\n",
           lambda check, timeout: seen.update({check.host: timeout}) or UP)
    wait(lambda: seen == {"a": 7, "b": 2})


def test_same_target_is_checked_once(engine):
    calls = []
    e = engine("a ping\na ping name=again\n", lambda c, t: calls.append(c) or UP)
    wait(lambda: e.state(make_check("a", "ping", name="again")).result)
    time.sleep(0.3)
    assert len(calls) == 1


def test_switched_off_row_is_not_checked(engine):
    calls = []
    e = engine("a ping enabled=no\nb ping\nc ping enabled=no\nc ping\n",
               lambda c, t: calls.append(c.host) or UP)
    wait(lambda: sorted(calls) == ["b", "c"])
    e.check_now(make_check("a", "ping", enabled="no"))
    e.check_now()
    wait(lambda: len(calls) == 4)
    time.sleep(0.3)
    assert sorted(calls) == ["b", "b", "c", "c"]


def test_reload_keeps_results_and_drops_deleted_rows(engine):
    gate, calls = threading.Event(), []

    def runner(check, timeout):
        calls.append(check.host)
        if check.host == "gone":
            gate.wait(3)
        return UP

    e = engine("a ping\ngone ping\n", runner)
    a, gone = make_check("a", "ping"), make_check("gone", "ping")
    wait(lambda: e.state(a).result and "gone" in calls)
    e.load(Document.parse("new ping\na ping name=Named\n"))
    gate.set()  # the check of a deleted row ends now
    wait(lambda: e.state(make_check("new", "ping")).result)
    assert e.state(a).result == UP and calls.count("a") == 1
    assert e.state(gone).result is None


def test_events_only_on_change(engine):
    results, seen = [UP, UP, DOWN, UP], []
    e = engine("a ping interval=60\n", lambda c, t: results.pop(0), on_event=seen.append)
    check = make_check("a", "ping", interval="60")
    for left in (3, 2, 1, 0):
        wait(lambda: len(results) == left and not e.state(check).checking)
        if left:
            e.check_now(check)
    assert [(x.before, x.after) for x in seen] == [(None, True), (True, False), (False, True)]


def test_broken_listener_does_not_stop_checks(engine, monkeypatch):
    results, reports = [UP, DOWN, UP], []
    monkeypatch.setattr("traceback.print_exc", lambda: reports.append(1))

    def listener(event):
        raise RuntimeError("bug")

    e = engine("a ping interval=60\n", lambda c, t: results.pop(0), on_event=listener)
    for count in (1, 2, 3):
        wait(lambda: len(reports) == count)
        if results:
            e.check_now()


def test_hundred_rows_run_in_parallel(engine):
    text = "".join(f"h{i} ping\n" for i in range(100))
    done = []
    start = time.monotonic()
    engine(text, lambda c, t: time.sleep(0.5) or done.append(c) or UP)
    wait(lambda: len(done) == 100)
    assert time.monotonic() - start < 2


def test_exit_does_not_wait_for_checks():
    code = (
        "import time\nfrom pingboard.engine import Engine\n"
        "from pingboard.config import Document\n"
        "e = Engine(runner=lambda c, t: time.sleep(30))\n"
        "e.load(Document.parse('a ping'))\ne.start()\ntime.sleep(0.5)\n"
    )
    start = time.monotonic()
    subprocess.run([sys.executable, "-c", code], check=True, timeout=10,
                   env={**os.environ, "PYTHONPATH": os.pathsep.join(sys.path)})
    assert time.monotonic() - start < 5


# Translations

def test_translations_match():
    fields = lambda text: {name for _, name, _, _ in string.Formatter().parse(text) if name}
    for key, texts in TEXTS.items():
        assert len(texts) == 3 and all(texts), key
        assert fields(texts[0]) == fields(texts[1]) == fields(texts[2]), key


def test_every_used_key_is_translated():
    used = set()
    for path in SRC.glob("*.py"):
        if path.name != "i18n.py":
            text = path.read_text(encoding="utf-8")
            used |= set(re.findall(r'"((?:err|[fghkt])_\w+)"', text))
            used |= set(re.findall(r'\btr\(\s*"(\w+)"', text))
            used |= set(re.findall(r'(?:CheckFailed|Result)\((?:True, |False, )?"(\w+)"', text))
            if path.name == "checks.py":
                table = text.split("_ERRORS = {")[1].split("}")[0]
                used |= set(re.findall(r'"(\w+)"', table)) - {"EHOSTDOWN"}
    assert len(used) > 40
    assert used <= set(TEXTS)


@pytest.mark.parametrize("value,lang", [
    ("ru_RU.UTF-8", "ru"), ("uk_UA.UTF-8", "uk"), ("en_US.UTF-8", "en"), ("de_DE", "en"),
])
@pytest.mark.skipif(sys.platform == "win32", reason="Windows does not use LC_ALL")
def test_system_language(monkeypatch, value, lang):
    monkeypatch.setenv("LC_ALL", value)
    assert Translator().lang == lang


def test_escape_codes_are_removed():
    text = Translator("en").result(Result(True, "http", {"code": 200, "reason": "\x1b[2JOK"}, 12.3))
    assert text == "200  [2JOK, 12 ms"


# Log and notifications

def event(host, before, after, **options):
    return Event(datetime(2026, 1, 2, 3, 4, 5), make_check(host, "ping", **options), before,
                 after, UP if after else DOWN)


def test_log(tmp_path, monkeypatch):
    assert events.log_path("off", tmp_path / "p.conf") is None
    path = events.log_path("on", tmp_path / "p.conf")
    line = events.log_line(event("a", True, False, name="Router"), Translator("en"))
    assert line == "2026-01-02 03:04:05  Router (a)  ping  OK -> FAIL  no reply"
    monkeypatch.setattr(events, "LOG_LIMIT", 100)
    for _ in range(4):
        events.write_log(path, line)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["pingboard.log", "pingboard.log.1"]
    assert len(path.read_text().splitlines() + (tmp_path / "pingboard.log.1").read_text().splitlines()) == 4


def test_summary():
    tr = Translator("en")
    changes = [event("a", True, False), event("b", False, True), event("c", True, False),
               event("c", False, True)]  # c went down and came back: no news
    assert events.summary(changes, tr) == "Down: a ping\nUp again: b ping"
    many = [event(f"h{i}", True, False) for i in range(6)]
    assert events.summary(many, tr) == "Down: h0 ping, h1 ping, h2 ping, h3 ping and 2 more"


@pytest.mark.parametrize("mode,shown,beep,popups", [
    ("off", 0, False, 0), ("sound", 0, True, 0), ("system", 1, False, 0), ("popup", 0, False, 1),
    ("sound,popup", 0, True, 1), ("sound,system", 1, True, 0), ("all", 1, True, 1),
])
def test_reporter_groups_changes(tmp_path, mode, shown, beep, popups):
    texts = []
    reporter = events.Reporter(tmp_path / "p.conf", show=texts.append, gather=0.2)
    reporter.configure({**SETTING_DEFAULTS, "log": "on", "notify": mode}, Translator("en"))
    reporter.start()
    for item in (event("new", None, False), event("a", True, False), event("b", True, False)):
        reporter(item)
    time.sleep(0.6)
    assert texts == ["Down: a ping, b ping"][:shown]
    assert reporter.beep.is_set() == beep
    popup = events.Popup(False, "Down", ("a  ping: no reply", "b  ping: no reply"))
    assert reporter.take_popups() == [popup][:popups] and not reporter.take_popups()
    assert len((tmp_path / "pingboard.log").read_text().splitlines()) == 3


def test_log_failure_is_not_fatal(tmp_path):
    (tmp_path / "file").write_text("")
    reporter = events.Reporter(tmp_path / "p.conf", show=None, gather=0)
    reporter.configure({"log": "file/x.log", "notify": "off"}, Translator("en"))
    reporter.start()
    reporter(event("a", None, True))
    wait(lambda: reporter.error)
    reporter.configure({"log": "good.log", "notify": "off"}, Translator("en"))
    reporter(event("a", True, False))
    wait(lambda: (tmp_path / "good.log").exists() and not reporter.error)


@pytest.mark.parametrize("platform", ["darwin", "win32", "linux"])
def test_notification_text_is_data(platform):
    text = '"; rm -rf / $(x)'
    command, extra = events.notify_command(text, platform)
    assert (text in command) != (text in extra.values())
    assert not any(text in part and text != part for part in command)


# Command line

def run(capsys, *args):
    code = cli.main(["--lang", "en", *args])
    out = capsys.readouterr()
    return code, out.out, out.err


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(cli, "run_check", lambda c, t: DOWN if c.host == "down" else UP)


def test_once(tmp_path, capsys, fake):
    path = tmp_path / "p.conf"
    path.write_text("[Group]\nup ping\n\nother ping name=Имя\n", encoding="utf-8")
    code, out, _ = run(capsys, "--once", "--config", str(path))
    assert code == 0
    assert out.splitlines() == [
        "Name  Host   Check  Status  Details",
        "Group",
        "      up     ping   OK      reply, 1.0 ms",
        "",
        "Имя   other  ping   OK      reply, 1.0 ms",
    ]
    path.write_text("up ping\ndown ping\n")
    code, out, _ = run(capsys, "--once", "--config", str(path))
    assert code == 1 and out.startswith("Host  Check")  # no names, no column for them
    path.write_text("up ping\ndown ping enabled=no\n")
    code, out, _ = run(capsys, "--once", "--config", str(path))
    assert code == 0 and out.splitlines()[2].split() == ["down", "ping", "off"]
    path.write_text("down ping\noops\n")
    code, out, _ = run(capsys, "--once", "--config", str(path))
    assert code == 2 and "file error" in out


def test_once_without_file(tmp_path, capsys):
    code, out, err = run(capsys, "--once", "--config", str(tmp_path / "none.conf"))
    assert code == 2 and not out and "file not found" in err
    assert not (tmp_path / "none.conf").exists()


def test_first_run_creates_example(tmp_path, capsys, fake):
    code, out, _ = run(capsys, "--once")
    assert code == 0 and "localhost" in out
    assert (tmp_path / "home" / "pingboard" / "pingboard.conf").exists()
