"""One window for one list: a second start shows the window that is open already.

Without this a window hidden in the tray would get a twin, with every sound twice.
"""

import os
import secrets
import socket
import threading


def _file(config):
    return config.with_name(f".{config.name}.window")


def find(config, show=True):
    """Is a window with this list open? With show=True it comes to the front."""
    try:
        port, token = _file(config).read_text(encoding="ascii").split()
        with socket.create_connection(("127.0.0.1", int(port)), timeout=1) as link:
            link.sendall(f"{token} {'show' if show else 'stay'}\n".encode())
            return link.recv(16) == b"pingboard"
    except (OSError, ValueError, OverflowError):
        return False


class Instance:
    def __init__(self, config):
        self.show = threading.Event()
        self._file, self._token, self._server = _file(config), secrets.token_hex(16), None
        try:
            self._server = socket.create_server(("127.0.0.1", 0))
            self._file.unlink(missing_ok=True)
            handle = os.open(self._file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(handle, "w", encoding="ascii") as file:
                file.write(f"{self._server.getsockname()[1]} {self._token}\n")
        except OSError:  # a folder without the right to write: works, only without this
            self.close()
            return
        threading.Thread(target=self._serve, args=(self._server,), daemon=True).start()

    def _serve(self, server):
        while True:
            try:
                link, _ = server.accept()
            except OSError:  # closed
                return
            with link:
                try:
                    link.settimeout(1)
                    token, _, word = link.recv(64).decode("ascii", "replace").strip().partition(" ")
                    if secrets.compare_digest(token.encode(), self._token.encode()):
                        if word == "show":
                            self.show.set()
                        link.sendall(b"pingboard")
                except OSError:
                    pass

    def close(self):
        if self._server:
            self._server.close()
            self._server = None
            try:
                if self._token in self._file.read_text(encoding="ascii"):
                    self._file.unlink()
            except OSError:
                pass
