"""What happens when a status changes: the log file and notifications."""

import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from pingboard.checks import child_env, hidden_window
from pingboard.sound import Player

LOG_LIMIT = 1_000_000
GATHER = 2.0  # seconds to wait for more changes before notifying
MAX_NAMES = 4


def log_path(setting, config_path):
    """Where to write the log, or None if it is off."""
    folder = Path(config_path).parent
    if setting == "off":
        return None
    if setting == "on":
        return folder / "pingboard.log"
    return folder / Path(setting).expanduser()


def log_line(event, tr):
    def word(ok):
        return "-" if ok is None else tr("st_ok" if ok else "st_fail")

    return "  ".join([
        event.when.strftime("%Y-%m-%d %H:%M:%S"),
        event.check.title,
        event.check.type_text,
        f"{word(event.before)} -> {word(event.after)}",
        tr.result(event.result),
    ])


def write_log(path, line):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.stat().st_size >= LOG_LIMIT:
        try:
            os.replace(path, path.with_name(path.name + ".1"))
        except OSError:
            pass  # held open by another program on Windows: go on with this file
    with path.open("a", encoding="utf-8") as file:
        file.write(line + "\n")


def changes(events):
    """[(False, events), (True, events)]: only the last state of a row matters."""
    last = {}
    for event in events:
        first = last[event.check.target][0] if event.check.target in last else event
        last[event.check.target] = (first, event)
    found = [
        (ok, [e for first, e in last.values() if e.after is ok and first.before is not ok])
        for ok in (False, True)
    ]
    return [(ok, group) for ok, group in found if group]


def summary(events, tr):
    """One text for several changes."""
    lines = []
    for ok, group in changes(events):
        names = [f"{e.check.title} {e.check.type_text}" for e in group]
        text = ", ".join(names[:MAX_NAMES])
        if len(names) > MAX_NAMES:
            text = tr("note_more", names=text, count=len(names) - MAX_NAMES)
        lines.append(tr("note_up" if ok else "note_down", names=text))
    return "\n".join(lines)


@dataclass(frozen=True)
class Popup:
    """A message that the interface shows for a few seconds."""

    ok: bool
    title: str
    lines: tuple


def popups(events, tr):
    found = []
    for ok, group in changes(events):
        lines = [f"{e.check.title}  {e.check.type_text}: {tr.result(e.result)}"
                 for e in group[:MAX_NAMES]]
        if len(group) > MAX_NAMES:
            lines.append(tr("popup_more", count=len(group) - MAX_NAMES))
        found.append(Popup(ok, tr("popup_up" if ok else "popup_down"), tuple(lines)))
    return found


_APPLE = """on run argv
display notification (item 1 of argv) with title "Pingboard"
end run"""

_WINDOWS = """
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$icon = New-Object System.Windows.Forms.NotifyIcon
$icon.Icon = [System.Drawing.SystemIcons]::Information
$icon.Visible = $true
$icon.ShowBalloonTip(10000, 'Pingboard', $env:PINGBOARD_TEXT, 'Info')
Start-Sleep -Seconds 10
$icon.Dispose()
"""


def notify_command(text, platform=sys.platform):
    """Returns (command, extra environment). The text is never part of a script."""
    if platform == "darwin":
        return ["osascript", "-e", _APPLE, text], {}
    if platform == "win32":
        command = ["powershell", "-NoProfile", "-NonInteractive", "-Command", _WINDOWS]
        return command, {"PINGBOARD_TEXT": text}
    return ["notify-send", "--app-name=Pingboard", "--", "Pingboard", text], {}


def show_notification(text):
    command, extra = notify_command(text)
    if not shutil.which(command[0]):
        return
    subprocess.run(
        command,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=30,
        env=child_env(**extra),
        **hidden_window(),
    )


class Reporter:
    """Receives events from the engine; does slow work in its own thread."""

    def __init__(self, config_path, show=show_notification, gather=GATHER):
        self._config_path = Path(config_path)
        self._show = show
        self._gather = gather
        self._queue = queue.SimpleQueue()
        self._settings = None
        self._tr = None
        self.beep = threading.Event()  # the interface makes the sound and clears it
        self.player = Player(self.beep)
        self._popups = queue.SimpleQueue()
        self.error = None  # the last failure to write the log

    def configure(self, settings, tr):
        self._settings, self._tr = settings, tr

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()

    def __call__(self, event):
        self._queue.put(event)

    def take_popups(self):
        """New messages for the interface to show."""
        found = []
        while not self._popups.empty():
            found.append(self._popups.get())
        return found

    def _run(self):
        while True:
            event = self._queue.get()
            batch, end = [], time.monotonic() + self._gather
            while event:
                self._log(event)
                if event.before is not None:  # the first result is not a change
                    batch.append(event)
                try:
                    event = self._queue.get(timeout=max(0, end - time.monotonic()))
                except queue.Empty:
                    event = None
            self._notify(batch)

    def _log(self, event):
        path = log_path(self._settings["log"], self._config_path)
        if not path:
            return
        try:
            write_log(path, log_line(event, self._tr))
            self.error = None
        except OSError as error:
            self.error = error

    def _notify(self, batch):
        settings, tr = self._settings, self._tr
        text, modes = summary(batch, tr), settings["notify"].split(",")
        if not text:
            return
        if "popup" in modes or "all" in modes:
            for popup in popups(batch, tr):
                self._popups.put(popup)
        if "sound" in modes or "all" in modes:
            values = []
            for ok, group in changes(batch):
                key = "sound_up" if ok else "sound_down"
                values += [getattr(e.check, key) or settings[key] for e in group]
            for value in dict.fromkeys(values):  # the same sound is played once
                self.player.play(value, self._config_path.parent)
        if "system" in modes or "all" in modes:
            try:
                self._show(text)
            except (OSError, subprocess.SubprocessError):
                pass  # no notification service here
