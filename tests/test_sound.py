"""Sounds of notifications. Nothing is played for real."""

import subprocess
import sys
import threading
import time
import wave
from datetime import datetime

import pytest

from pingboard import sound
from pingboard.checks import Result
from pingboard.config import SETTING_DEFAULTS, SOUNDS, ConfigError, Document, make_check
from pingboard.engine import Engine, Event
from pingboard.events import Reporter
from pingboard.i18n import Translator
from pingboard.session import Session


def wait(condition):
    end = time.monotonic() + 3
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.01)


@pytest.fixture
def played(monkeypatch):
    names = []
    monkeypatch.setattr(sound.Player, "_play_file", lambda self, path: names.append(path.name))
    return names


@pytest.mark.parametrize("name", SOUNDS)
def test_built_in_sounds(name, tmp_path):
    with wave.open(str(sound.sound_path(name, tmp_path))) as file:
        assert 0.2 < file.getnframes() / file.getframerate() < 1.5
        assert (file.getnchannels(), file.getsampwidth()) == (1, 2)


def test_paths(tmp_path):
    (tmp_path / "my sound.wav").write_bytes(b"")
    assert sound.sound_path("my sound.wav", tmp_path) == tmp_path / "my sound.wav"
    assert sound.sound_path(str(tmp_path / "my sound.wav"), "/") == tmp_path / "my sound.wav"
    assert sound.sound_path("off", tmp_path) is sound.sound_path("beep", tmp_path) is None
    for bad in ("none.wav", "~nobody-here/x.wav", str(tmp_path)):
        with pytest.raises(ConfigError):
            sound.sound_path(bad, tmp_path)


def event(host, after, **options):
    return Event(datetime(2026, 1, 2), make_check(host, "ping", **options), not after, after,
                 Result(after, "reply" if after else "no_reply"))


def test_own_sound_of_a_row_and_common_ones(tmp_path, played):
    reporter = Reporter(tmp_path / "p.conf", gather=0.2)
    reporter.configure({**SETTING_DEFAULTS, "log": "off", "notify": "sound",
                        "sound_down": "alarm", "sound_up": "chime"}, Translator("en"))
    reporter.start()
    for item in (event("a", False), event("b", False), event("c", False, sound_down="buzz"),
                 event("d", False, sound_down="off"), event("e", True)):
        reporter(item)
    wait(lambda: len(played) == 3)
    time.sleep(0.1)
    assert played == ["alarm.wav", "buzz.wav", "chime.wav"] and not reporter.beep.is_set()


def test_missing_file_is_reported_and_replaced_by_the_system_sound(tmp_path, played):
    path = tmp_path / "p.conf"
    path.write_text("a ping sound_down=none.wav\n")
    session = Session(path, "en")
    assert "none.wav" in session.problem and "not found" in session.problem
    session.reporter.player.play("none.wav", tmp_path)
    assert session.reporter.beep.is_set() and not played
    with pytest.raises(ConfigError):
        session.play("sound_down", "none.wav")
    session.play("sound_down", "alarm")
    wait(lambda: played == ["alarm.wav"] and not session.problem)


def test_equal_rows_share_the_sound():
    engine = Engine()
    engine.load(Document.parse("a ping name=First\na ping sound_down=buzz\n"))
    (check,) = engine._checks.values()
    assert (check.title, check.sound_down) == ("First (a)", "buzz")


class Process:
    """Stands for a player program."""

    def __init__(self, codes, started, command, **_):
        started.append(command[0])
        self.code = codes[command[0]]

    def wait(self, timeout=None):
        return self.code

    def kill(self):
        pass


@pytest.mark.skipif(sys.platform == "win32", reason="Windows plays by itself")
@pytest.mark.parametrize("codes,started,error", [
    ({"pw-play": 0, "aplay": 0}, ["pw-play"], None),
    ({"pw-play": 1, "aplay": 0}, ["pw-play", "aplay"], None),  # no sound server is running
    ({"aplay": 1}, ["aplay"], "sound_failed"),
    ({}, [], "sound_no_player"),
])
def test_players_are_tried_in_turn(monkeypatch, tmp_path, codes, started, error):
    tried = []
    commands = sound.players("x.wav", "linux")
    monkeypatch.setattr(sound, "players", lambda path: commands)
    monkeypatch.setattr(sound.shutil, "which", lambda name: name in codes)
    monkeypatch.setattr(subprocess, "Popen", lambda command, **k: Process(codes, tried, command, **k))
    player = sound.Player(threading.Event())
    player.play("alarm", tmp_path)
    wait(lambda: tried == started and (player.error.key if player.error else None) == error)
    if error:
        wait(player._beep.is_set)
