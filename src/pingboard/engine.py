"""Schedules the checks in background threads and keeps their latest results."""

import queue
import sys
import threading
import traceback
import time
from dataclasses import dataclass, replace
from datetime import datetime

from pingboard.checks import Result, run_check

WORKERS = 64
TICK = 0.1


@dataclass(frozen=True)
class State:
    result: Result | None = None
    checking: bool = False
    since: datetime | None = None  # when the present status began


@dataclass(frozen=True)
class Event:
    when: datetime
    check: object
    before: bool | None  # None: not checked yet
    after: bool
    result: Result


class Engine:
    """Rows with the same target share one state, so nothing is checked twice."""

    def __init__(self, on_event=None, runner=run_check):
        self._on_event = on_event
        self._runner = runner
        self._lock = threading.Lock()
        self._states = {}
        self._checks = {}  # target -> a check with its display name
        self._due = {}  # target -> monotonic time of the next check
        self._interval = 30.0
        self._timeout = 5.0
        self._queue = queue.SimpleQueue()
        self._stop = threading.Event()

    def start(self):
        # Daemon threads: quitting must not wait for a slow network call.
        threading.Thread(target=self._schedule, daemon=True).start()
        for _ in range(WORKERS):
            threading.Thread(target=self._work, daemon=True).start()

    def stop(self):
        self._stop.set()

    def load(self, doc):
        """Take the list from the config; unchanged rows keep their results."""
        settings = doc.settings
        with self._lock:
            interval = float(settings["interval"])
            now = time.monotonic()
            checks = {}
            for check in filter(lambda c: c.enabled, doc.checks()):
                first = checks.setdefault(check.target, check)
                checks[check.target] = replace(  # a sound may stand in any of equal rows
                    first, sound_down=first.sound_down or check.sound_down,
                    sound_up=first.sound_up or check.sound_up)
            self._checks = checks
            self._states = {t: self._states.get(t, State()) for t in checks}
            self._due = {
                t: min(self._due.get(t, now), now + (t.interval or interval))
                for t in checks
            }
            self._interval = interval
            self._timeout = float(settings["timeout"])

    def state(self, check):
        with self._lock:
            return self._states.get(check.target, State())

    def check_now(self, check=None):
        """Check one row, or all of them, without waiting for the interval."""
        now = time.monotonic()
        with self._lock:
            for target in [check.target] if check else list(self._due):
                if target in self._due:
                    self._due[target] = now

    def _schedule(self):
        while not self._stop.wait(TICK):
            now = time.monotonic()
            with self._lock:
                for target, due in self._due.items():
                    state = self._states[target]
                    if due > now or state.checking:
                        continue
                    self._states[target] = replace(state, checking=True)
                    self._due[target] = now + (target.interval or self._interval)
                    self._queue.put((target, target.timeout or self._timeout))

    def _work(self):
        while not self._stop.is_set():
            target, timeout = self._queue.get()
            self._finish(target, self._runner(target, timeout))

    def _finish(self, target, result):
        now = datetime.now()
        with self._lock:
            state = self._states.get(target)
            if state is None:  # the row was deleted meanwhile
                return
            before = state.result.ok if state.result else None
            changed = before != result.ok
            self._states[target] = State(
                result, False, now if changed else state.since
            )
            check = self._checks[target]
        if changed and self._on_event:
            try:
                self._on_event(Event(now, check, before, result.ok, result))
            except Exception:  # must not end the worker thread
                if sys.stderr:
                    traceback.print_exc()
