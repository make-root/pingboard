"""Sounds of the notifications: built-in ones and the user's own files."""

import queue
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from pingboard.checks import child_env, hidden_window
from pingboard.config import SOUNDS, ConfigError

LIMIT = 30  # seconds; a longer file is cut
# What the usual players of each system can read.
FORMATS = {
    "win32": ("*.wav",),
    "darwin": ("*.wav", "*.aiff", "*.aif", "*.mp3", "*.m4a", "*.caf"),
}.get(sys.platform, ("*.wav", "*.flac", "*.ogg", "*.oga", "*.mp3"))


def sound_path(value, folder):
    """The file to play, or None for "off" and "beep". Raises ConfigError."""
    if value in ("off", "beep"):
        return None
    if value in SOUNDS:
        return Path(__file__).with_name("sounds") / f"{value}.wav"
    try:
        path = Path(folder) / Path(value).expanduser()
        found = path.is_file()
    except (OSError, RuntimeError, ValueError):  # not a possible path here
        path, found = value, False
    if not found:
        raise ConfigError("sound_missing", path=path)
    return path.absolute()


def players(path, platform=sys.platform):
    """Commands that may play the file, the best one first."""
    path = str(path)
    if platform == "darwin":
        return [["afplay", path]]
    return [
        ["pw-play", path],
        ["paplay", path],
        ["aplay", "-q", path],
        ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", path],
    ]


class Player:
    """Plays one sound after another in its own thread."""

    def __init__(self, beep):
        self._beep = beep  # an Event: the interface makes the system sound
        self._queue = queue.SimpleQueue()
        self._waiting = set()
        self._thread = None
        self._process = None
        self._stopped = False
        self.error = None  # a ConfigError, until a sound is played well

    def play(self, value, folder):
        try:
            path = sound_path(value, folder)
        except ConfigError as error:
            self.error = error
            self._beep.set()  # a wrong file name must not hide an outage
            return
        if value == "beep":
            self._beep.set()
        if path is None or path in self._waiting:
            return
        self._waiting.add(path)
        self._queue.put(path)
        if not self._thread:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def stop(self):
        self._stopped = True
        process = self._process
        if process:
            process.kill()

    def _run(self):
        while not self._stopped:
            path = self._queue.get()
            self._waiting.discard(path)
            try:
                self._play_file(path)
                self.error = None
            except ConfigError as error:
                if not self._stopped:
                    self.error = error
                    self._beep.set()

    def _play_file(self, path):
        if sys.platform == "win32":
            import winsound

            try:
                winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_NODEFAULT)
            except RuntimeError as error:
                raise ConfigError("sound_failed", path=path) from error
            return
        found = False
        for command in players(path):
            if not shutil.which(command[0]):
                continue
            found = True
            self._process = subprocess.Popen(
                command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, env=child_env(), **hidden_window())
            try:
                if self._process.wait(LIMIT) == 0:
                    return
            except subprocess.TimeoutExpired:
                self._process.kill()
                self._process.wait()
                return
            finally:
                self._process = None
            if self._stopped:
                return
        raise ConfigError("sound_failed" if found else "sound_no_player", path=path)
