"""Keeping the computer and its screen on while the program is running.

Everything here ends by itself with the program, even if it is killed.
"""

import ctypes
import os
import socket
import struct
import subprocess
import sys
import threading

from pingboard.autostart import has_screen

WHY = "watching network hosts"
TIMEOUT = 3  # seconds for an answer of the desktop


class Awake:
    def __init__(self):
        self.mode = "off"
        self._hold = None

    def set(self, mode):
        """Always from the same thread: Windows ties the request to it."""
        if mode == self.mode:
            return
        if self._hold:
            self._hold.close()
        self.mode, self._hold = mode, None
        if mode != "off":
            kind = {"win32": _Windows, "darwin": _Mac}.get(sys.platform, _Linux)
            self._hold = kind(mode == "screen")

    @property
    def failed(self):
        return bool(self._hold and self._hold.failed)


class _Windows:
    CONTINUOUS, SYSTEM, DISPLAY = 0x80000000, 1, 2

    def __init__(self, screen):
        self.failed = not self._request(self.SYSTEM | (self.DISPLAY if screen else 0))

    def _request(self, flags):
        call = ctypes.windll.kernel32.SetThreadExecutionState
        call.argtypes, call.restype = [ctypes.c_uint32], ctypes.c_uint32
        return call(self.CONTINUOUS | flags)

    def close(self):
        self._request(0)


class _Mac:
    def __init__(self, screen):
        words = ["/usr/bin/caffeinate", "-di" if screen else "-i", "-w", str(os.getpid())]
        try:
            self._process = _start(words)
        except OSError:
            self._process = None

    @property
    def failed(self):
        return self._process is None or self._process.poll() is not None

    def close(self):
        if self._process:
            _end(self._process)


class _Linux:
    """Each desktop has its own service for this, so all of them are asked."""

    def __init__(self, screen):
        self.failed = False
        self._lock = threading.Lock()
        self._closed = False
        self._releases = []
        x11 = screen and self._add(_suspend_x11())
        # The desktop may be slow to answer, and the interface must not wait for it.
        threading.Thread(target=self._ask, args=(screen, x11), daemon=True).start()

    def _ask(self, screen, x11):
        bus, answered = _ask_desktop(screen)
        self._add(bus)
        logind = self._add(_ask_logind())
        if screen and has_screen():
            self.failed = not (x11 or answered & {"org.gnome.SessionManager",
                                                  "org.freedesktop.ScreenSaver"})
        else:
            self.failed = not (answered or logind)

    def _add(self, release):
        with self._lock:
            if release and not self._closed:
                self._releases.append(release)
                return True
        if release:
            release()  # switched off in the meantime
        return False

    def close(self):
        with self._lock:
            self._closed, releases = True, self._releases
        for release in releases:
            release()


def _start(words, stdin=subprocess.DEVNULL):
    # In a session of its own: Ctrl+C is not for it, and it cannot ask for a password.
    return subprocess.Popen(words, stdin=stdin, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)


def _end(process):
    if process.stdin:
        process.stdin.close()
    process.terminate()
    try:
        process.wait(TIMEOUT)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def _ask_logind():
    """Only against idleness: the user can still put the computer to sleep."""
    words = ["systemd-inhibit", "--what=idle", "--who=pingboard", f"--why={WHY}", "cat"]
    try:
        process = _start(words, subprocess.PIPE)  # cat ends when this program does
    except OSError:
        return None
    try:
        process.wait(0.5)
    except subprocess.TimeoutExpired:
        return lambda: _end(process)
    process.stdin.close()
    return None  # refused


def _suspend_x11():
    """The screen saver and the power saving of a plain X server."""
    if not os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        return None
    try:
        x11, saver = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXss.so.1")
    except OSError:
        return None
    x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    number = ctypes.POINTER(ctypes.c_int)
    saver.XScreenSaverQueryExtension.argtypes = [ctypes.c_void_p, number, number]
    saver.XScreenSaverSuspend.argtypes = [ctypes.c_void_p, ctypes.c_int]
    display = x11.XOpenDisplay(None)
    if not display:
        return None
    if not saver.XScreenSaverQueryExtension(display, ctypes.c_int(), ctypes.c_int()):
        x11.XCloseDisplay(display)
        return None
    saver.XScreenSaverSuspend(display, 1)
    x11.XSync(display, 0)
    return lambda: x11.XCloseDisplay(display)


# The desktop is asked over D-Bus. It drops the request when the connection closes, so a command
# like gdbus, which ends at once, is of no use here.


def _ask_desktop(screen):
    """How to release the request (or None) and the names of the services that took it."""
    calls = [
        ("org.gnome.SessionManager", "/org/gnome/SessionManager", "org.gnome.SessionManager",
         ("pingboard", 0, WHY, 4 | 8 if screen else 4)),  # 4: sleep, 8: an idle screen
        ("org.freedesktop.PowerManagement", "/org/freedesktop/PowerManagement/Inhibit",
         "org.freedesktop.PowerManagement.Inhibit", ("pingboard", WHY)),
    ]
    if screen:
        calls.append(("org.freedesktop.ScreenSaver", "/org/freedesktop/ScreenSaver",
                      "org.freedesktop.ScreenSaver", ("pingboard", WHY)))
    try:
        bus = _Bus()
    except (OSError, ValueError):
        return None, set()
    answered = set()
    try:
        for name, path, interface, values in calls:
            if bus.call(name, path, interface, "Inhibit", values):
                answered.add(name)
    except (OSError, ValueError, struct.error):
        pass
    if not answered:
        bus.close()
        return None, answered
    return bus.close, answered


class _Bus:
    """As much of D-Bus as is needed to call a method with texts and numbers."""

    def __init__(self):
        self._serial = 0
        self._socket = socket.socket(socket.AF_UNIX)
        try:
            self._socket.settimeout(TIMEOUT)
            self._socket.connect(_bus_address())
            user = str(os.getuid()).encode().hex()
            self._socket.sendall(f"\0AUTH EXTERNAL {user}\r\n".encode())
            answer = b""
            while not answer.endswith(b"\r\n"):
                answer += self._read(1)
            if not answer.startswith(b"OK "):
                raise ValueError(answer)
            self._socket.sendall(b"BEGIN\r\n")
            name = "org.freedesktop.DBus"
            if not self.call(name, "/org/freedesktop/DBus", name, "Hello"):
                raise ValueError("no Hello")
        except BaseException:
            self._socket.close()
            raise

    def close(self):
        self._socket.close()

    def call(self, name, path, interface, method, values=()):
        """True if the method has worked."""
        self._serial += 1
        self._socket.sendall(_message(self._serial, name, path, interface, method, values))
        while True:
            head = self._read(16)
            order = "<" if head[:1] == b"l" else ">"
            body, _, fields = struct.unpack(order + "III", head[4:])
            self._read(fields + -fields % 8 + body)
            if head[1] in (2, 3):  # an answer or an error; there is one call at a time
                return head[1] == 2

    def _read(self, size):
        data = b""
        while len(data) < size:
            part = self._socket.recv(size - len(data))
            if not part:
                raise OSError("the bus has closed the connection")
            data += part
        return data


def _bus_address():
    for address in os.environ.get("DBUS_SESSION_BUS_ADDRESS", "").split(";"):
        kind, _, rest = address.partition(":")
        values = dict(pair.partition("=")[::2] for pair in rest.split(","))
        if kind == "unix" and "path" in values:
            return values["path"]
        if kind == "unix" and "abstract" in values:
            return "\0" + values["abstract"]
    return f"/run/user/{os.getuid()}/bus"


def _message(serial, name, path, interface, method, values):
    def text(value):
        data = value.encode()
        return struct.pack("<I", len(data)) + data + b"\0"

    def aligned(data, size):
        return data + b"\0" * (-len(data) % size)

    body, signature = b"", ""
    for value in values:
        number = isinstance(value, int)
        body = aligned(body, 4) + (struct.pack("<I", value) if number else text(value))
        signature += "u" if number else "s"
    fields = b""
    for code, kind, value in ((1, "o", path), (2, "s", interface), (3, "s", method), (6, "s", name)):
        fields = aligned(fields, 8) + bytes((code, 1)) + kind.encode() + b"\0" + text(value)
    if signature:
        fields = aligned(fields, 8) + b"\x08\x01g\0" + bytes((len(signature),))
        fields += signature.encode() + b"\0"
    no_start = 2  # a service that is not running has nothing to switch off
    head = struct.pack("<cBBBIII", b"l", 1, no_start, 1, len(body), serial, len(fields))
    return aligned(head + fields, 8) + body
