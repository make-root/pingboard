"""Keeping the computer awake. On macOS and Windows the system itself is asked if it works."""

import os
import socket
import struct
import subprocess
import sys
import threading
import time

import pytest

from pingboard import awake
from pingboard.awake import Awake
from pingboard.config import parse_line
from pingboard.session import Session

linux = pytest.mark.skipif(sys.platform in ("win32", "darwin"), reason="only for Linux")


def wait_for(condition):
    end = time.monotonic() + 10
    while not condition():
        assert time.monotonic() < end
        time.sleep(0.02)


def test_setting():
    assert parse_line("@awake screen").value == "screen"
    assert parse_line("@awake on").error.key == "err_choice"


def test_follows_the_config(tmp_path, monkeypatch):
    calls = []

    class Hold:
        failed = True

        def __init__(self, screen):
            calls.append(screen)

        def close(self):
            calls.append("closed")

    for name in ("_Mac", "_Windows", "_Linux"):
        monkeypatch.setattr(awake, name, Hold)
    path = tmp_path / "p.conf"
    path.write_text("@awake system\n")
    session = Session(path, "en")
    assert calls == []  # not started yet
    session.start()
    assert calls == [False] and "awake" in session.problem
    session.edit(lambda doc: doc.set_settings({"interval": "60"}))
    assert calls == [False]
    session.edit(lambda doc: doc.set_settings({"awake": "screen"}))
    assert calls == [False, "closed", True]
    session.stop()
    assert calls[3:] == ["closed"] and session.problem == ""


@pytest.mark.skipif(sys.platform != "darwin", reason="only for macOS")
def test_mac():
    def asked():
        text = subprocess.run(["pmset", "-g", "assertions"], capture_output=True, text=True).stdout
        mine = [line for line in text.splitlines() if f"pid {pid}(caffeinate)" in line]
        return {word for word in ("SystemSleep", "DisplaySleep") if word in " ".join(mine)}

    a = Awake()
    try:
        for mode, expected in (("system", {"SystemSleep"}), ("screen", {"SystemSleep", "DisplaySleep"})):
            a.set(mode)
            pid = a._hold._process.pid
            wait_for(lambda: asked() == expected)
            assert not a.failed
    finally:
        a.set("off")
    wait_for(lambda: not asked())


@pytest.mark.skipif(sys.platform != "win32", reason="only for Windows")
def test_windows():
    import ctypes

    def state():  # each call returns the state before it
        before = ctypes.windll.kernel32.SetThreadExecutionState(0x80000000) & 0xFFFFFFFF
        ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint32(before))
        return before & 3

    a = Awake()
    for mode, expected in (("system", 1), ("screen", 3), ("off", 0)):
        a.set(mode)
        assert state() == expected and not a.failed


class FakeBus:
    """Takes calls on a socket, as the bus of a desktop does."""

    def __init__(self, path, services):
        self.services, self.calls, self.closed = services, [], False
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(str(path))
        self.server.listen()
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        client, _ = self.server.accept()
        stream = client.makefile("rb")
        assert stream.readline().startswith(b"\0AUTH EXTERNAL ")
        client.sendall(b"OK 0123\r\n")
        assert stream.readline() == b"BEGIN\r\n"
        while head := stream.read(16):
            body, serial, fields = struct.unpack("<III", head[4:])
            rest = stream.read(fields + -fields % 8 + body)
            name = next((s for s in self.services if s.encode() + b"\0" in rest), None)
            self.calls.append(name)
            signal = struct.pack("<cBBBIII", b"l", 4, 0, 1, 4, 1, 0) + b"abcd"
            client.sendall(signal)  # must be passed over
            client.sendall(struct.pack("<cBBBIII", b"l", 2 if name else 3, 0, 1, 0, serial, 0))
        self.closed = True


@linux
@pytest.mark.parametrize("mode, services, screen, failed", [
    ("screen", ["org.gnome.SessionManager"], True, False),
    ("screen", ["org.freedesktop.ScreenSaver"], True, False),
    ("screen", ["org.freedesktop.PowerManagement"], True, True),  # the screen may still go off
    ("system", ["org.freedesktop.PowerManagement"], True, False),
    ("system", [], False, True),
])
def test_linux_desktop(tmp_path, monkeypatch, mode, services, screen, failed):
    bus = FakeBus(tmp_path / "bus", ["org.freedesktop.DBus"] + services)
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", f"unix:path={tmp_path / 'bus'},guid=1")
    monkeypatch.setenv("PATH", str(tmp_path))  # no systemd-inhibit
    monkeypatch.setattr(awake, "_suspend_x11", lambda: None)
    monkeypatch.setattr(awake, "has_screen", lambda: screen)
    a = Awake()
    a.set(mode)
    wait_for(lambda: len(bus.calls) == (4 if mode == "screen" else 3))
    wait_for(lambda: a.failed == failed)
    time.sleep(0.1)
    assert a.failed == failed and bus.closed is (not services)
    a.set("off")
    wait_for(lambda: bus.closed)


@linux
def test_linux_without_a_desktop(tmp_path, monkeypatch):
    tool = tmp_path / "systemd-inhibit"
    tool.write_text(f'#!/bin/sh\necho "$@" > "{tmp_path}/args"\nexec /bin/cat\n')
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", f"unix:path={tmp_path}/none")
    monkeypatch.setattr(awake, "_suspend_x11", lambda: None)
    monkeypatch.setattr(awake, "has_screen", lambda: False)
    a = Awake()
    a.set("screen")
    wait_for(lambda: a._hold._releases)
    assert "--what=idle" in (tmp_path / "args").read_text() and not a.failed
    a.set("off")
    assert not a.failed

    tool.write_text("#!/bin/sh\nexit 1\n")
    a.set("system")
    wait_for(lambda: a.failed)
    a.set("off")
