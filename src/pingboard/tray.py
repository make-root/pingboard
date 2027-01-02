"""The icon in the system tray (the menu bar on macOS).

Tk 9 has it for macOS and Windows. Elsewhere it is made by pystray, if installed.
"""

import io
import os
import queue
import struct
import sys
import threading
import tkinter as tk
import zlib
from importlib.util import find_spec

COLORS = {"ok": (46, 160, 67), "fail": (218, 54, 51), "wait": (140, 140, 140)}
MENU = ("tray_open", "g_all", "", "tray_quit")


def picture(state, size):
    """A PNG: a disk; a failure has a white bar, so that it is not only the color."""
    fine, center, radius = 4, size / 2, size * 0.46
    rows = []
    for y in range(size):
        row = bytearray(b"\0")
        for x in range(size):
            disk = bar = 0
            for i in range(fine * fine):
                dx = x + (i % fine + 0.5) / fine - center
                dy = y + (i // fine + 0.5) / fine - center
                if dx * dx + dy * dy <= radius * radius:
                    disk += 1
                    bar += abs(dx) <= radius * 0.6 and abs(dy) <= radius * 0.18
            white = bar / disk if disk and state == "fail" else 0
            row += bytes(round(c + (255 - c) * white) for c in COLORS[state])
            row.append(round(255 * disk / fine**2))
        rows.append(bytes(row))

    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"".join(rows))) + chunk(b"IEND", b""))


def create(root, tr, actions):
    """actions: what each item of MENU does. Returns None if there is no tray."""
    if sys.platform in ("darwin", "win32"):
        try:
            return TkTray(root, tr, actions)
        except tk.TclError:  # Tk 8.6
            pass
    for backend in _backends():
        try:
            return LibraryTray(backend, tr, actions)
        except Exception:  # not installed, or a part of it is missing: many kinds of errors
            continue
    return None


def missing():
    """The icon needs a library that is not installed."""
    return sys.platform not in ("darwin", "win32") and not find_spec("pystray")


def _backends():
    """What can show an icon now. A window must not hide in a tray that is not there."""
    if sys.platform == "win32":
        return ["win32"]
    if sys.platform == "darwin":
        return []
    found = []
    try:
        from gi.repository import Gio, GLib

        bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        name = GLib.Variant("(s)", ("org.kde.StatusNotifierWatcher",))
        reply = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus",
                              "org.freedesktop.DBus", "NameHasOwner", name, None, 0, 1000, None)
        if reply.unpack()[0]:
            found.append("appindicator")
    except Exception:  # no library or no bus
        pass
    try:
        from Xlib import display

        screen = display.Display()
        atom = screen.intern_atom(f"_NET_SYSTEM_TRAY_S{screen.get_default_screen()}")
        if screen.get_selection_owner(atom):
            found += ["gtk", "xorg"]
        screen.close()
    except Exception:
        pass
    return found


class TkTray:
    has_menu = True

    def __init__(self, root, tr, actions):
        self.root, self._tr, self._actions = root, tr, actions
        self._aqua = root.tk.call("tk", "windowingsystem") == "aqua"
        size = 18 if self._aqua else 32
        self._images = {
            state: tk.PhotoImage(master=root, data=picture(state, size)) for state in COLORS}
        self._menu = tk.Menu(root, tearoff=False)
        self._shown = None
        # On macOS a click on such an icon opens its menu.
        left = self._popup if self._aqua else actions["tray_open"]
        root.tk.call("tk", "systray", "create", "-image", self._images["wait"], "-text", "Pingboard",
                     "-button1", root.register(left), "-button3", root.register(self._popup))

    def _popup(self):
        self._menu.delete(0, "end")
        for name in MENU:
            if name:
                self._menu.add_command(label=self._tr()(name), command=self._actions[name])
            else:
                self._menu.add_separator()
        self._menu.tk_popup(*self.root.winfo_pointerxy())

    def update(self, state, text):
        if (state, text) != self._shown:
            self._shown = state, text
            self.root.tk.call("tk", "systray", "configure", "-image", self._images[state],
                              "-text", text)

    def poll(self):
        pass

    def close(self):
        self.root.tk.call("tk", "systray", "destroy")


class LibraryTray:
    def __init__(self, backend, tr, actions):
        os.environ["PYSTRAY_BACKEND"] = backend
        # A failed import of another kind of tray must not stay.
        sys.modules.pop("pystray", None)
        import pystray
        from PIL import Image

        self._tr, self._actions = tr, actions
        self._clicks = queue.SimpleQueue()  # they come in another thread
        self._images = {
            state: Image.open(io.BytesIO(picture(state, 64))) for state in COLORS}
        items = [
            pystray.MenuItem(lambda _, name=name: self._tr()(name), self._click(name),
                             default=name == "tray_open")
            if name else pystray.Menu.SEPARATOR for name in MENU]
        self._shown = None
        self.has_menu = pystray.Icon.HAS_MENU  # not with "xorg"
        self._icon = pystray.Icon("pingboard", self._images["wait"], "Pingboard",
                                  pystray.Menu(*items))
        ready = threading.Event()

        def show(icon):
            icon.visible = True
            ready.set()

        def run():
            try:
                self._icon.run(show)
            except Exception:  # with GTK also at the end, if the desktop shows no messages
                pass

        threading.Thread(target=run, daemon=True).start()
        if not ready.wait(5):
            raise RuntimeError("the tray does not answer")

    def _click(self, name):
        return lambda icon, item: self._clicks.put(name)

    def update(self, state, text):
        if (state, text) != self._shown:
            self._shown = state, text
            if not self.has_menu and not text.isascii():
                text = "Pingboard"  # "xorg" fails with Cyrillic
            self._icon.icon, self._icon.title = self._images[state], text
            self._icon.update_menu()  # the language may be another

    def poll(self):
        while not self._clicks.empty():
            self._actions[self._clicks.get()]()

    def close(self):
        self._icon.stop()
