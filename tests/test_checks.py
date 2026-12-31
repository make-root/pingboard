import socket
import ssl
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from socketserver import TCPServer

import pytest

from pingboard import checks
from pingboard.checks import parse_ping, ping_command, run_check
from pingboard.config import make_check

CERT = Path(__file__).with_name("selfsigned.pem")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        code = int(self.path.strip("/") or 200)
        self.send_response(code)
        if code == 301:
            self.send_header("Location", "/500")
        self.end_headers()

    def log_message(self, *_):
        pass


class QuietServer(HTTPServer):
    def server_bind(self):
        # HTTPServer also looks up the name of the address, which can take very long.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address

    def handle_error(self, *_):
        pass


def serve(tls=False):
    server = QuietServer(("127.0.0.1", 0), Handler)
    if tls:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(CERT)
        server.socket = context.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    return server


@pytest.fixture
def web():
    server = serve()
    yield str(server.server_port)
    server.shutdown()
    server.server_close()


@pytest.fixture
def listener():
    """Accepts connections in the backlog and never answers."""
    with socket.create_server(("127.0.0.1", 0)) as sock:
        yield sock


def free_port():
    with socket.create_server(("127.0.0.1", 0)) as sock:
        return str(sock.getsockname()[1])


def test_port(listener):
    port = str(listener.getsockname()[1])
    result = run_check(make_check("127.0.0.1", "port", port), 2)
    assert result.ok and result.key == "port_open" and result.ms >= 0
    result = run_check(make_check("127.0.0.1", "port", free_port()), 5)
    assert (result.ok, result.key) == (False, "refused")


def test_every_address_is_tried(listener, monkeypatch):
    port = listener.getsockname()[1]
    dead = int(free_port())
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", p)) for p in (dead, port)
    ])
    assert run_check(make_check("two", "port", "1"), 5).ok


@pytest.mark.parametrize("path,expect,ok", [
    ("/200", "", True), ("/301", "", True), ("/404", "", False), ("/500", "", False),
    ("/404", "404", True), ("/404", "200,4xx", True), ("/200", "3xx", False),
])
def test_http_codes(web, path, expect, ok):
    result = run_check(make_check("127.0.0.1", "http", web, path=path, expect=expect), 5)
    assert (result.ok, result.key, result.params["code"]) == (ok, "http", int(path[1:]))


def test_http_to_something_else():
    with socket.create_server(("127.0.0.1", 0)) as sock:
        def talk():
            link, _ = sock.accept()
            link.recv(1000)
            link.sendall(b"SSH-2.0-test\r\n")
            link.close()
        threading.Thread(target=talk, daemon=True).start()
        result = run_check(make_check("127.0.0.1", "http", str(sock.getsockname()[1])), 5)
    assert (result.ok, result.key) == (False, "bad_reply")


@pytest.mark.parametrize("kind", ["http", "https"])
def test_silent_server_times_out(listener, kind):
    start = time.monotonic()
    port = str(listener.getsockname()[1])
    result = run_check(make_check("127.0.0.1", kind, port), 0.5)
    assert (result.ok, result.key) == (False, "timeout")
    assert time.monotonic() - start < 1


def test_slow_trickle_cannot_outlast_the_timeout():
    with socket.create_server(("127.0.0.1", 0)) as sock:
        def talk():
            link, _ = sock.accept()
            try:
                for _ in range(40):
                    link.sendall(b"H")
                    time.sleep(0.1)
            except OSError:
                pass
        threading.Thread(target=talk, daemon=True).start()
        start = time.monotonic()
        result = run_check(make_check("127.0.0.1", "http", str(sock.getsockname()[1])), 0.5)
    assert result.key == "timeout" and time.monotonic() - start < 1


def test_https_certificate():
    server = serve(tls=True)
    port = str(server.server_port)
    try:
        bad = run_check(make_check("localhost", "https", port), 10)
        good = run_check(make_check("localhost", "https", port, verify="no"), 10)
        plain = run_check(make_check("127.0.0.1", "http", port), 5)
    finally:
        server.shutdown()
        server.server_close()
    assert (bad.ok, bad.key) == (False, "bad_cert") and bad.params["text"]
    assert good.ok and good.params["code"] == 200
    assert not plain.ok


def test_https_to_plain_http(web):
    result = run_check(make_check("127.0.0.1", "https", web), 5)
    assert (result.ok, result.key) == (False, "tls_error")


# The macOS sample is captured; the Linux and Windows ones are typical outputs.
MAC = """PING 127.0.0.1 (127.0.0.1): 56 data bytes
64 bytes from 127.0.0.1: icmp_seq=0 ttl=64 time=0.053 ms

1 packets transmitted, 1 packets received, 0.0% packet loss
round-trip min/avg/max/stddev = 0.053/0.053/0.053/0.000 ms"""
LINUX = "64 bytes from 10.0.0.1: icmp_seq=1 ttl=64 time=12.4 ms"
LINUX_NO = "From 10.0.0.5 icmp_seq=1 Destination Host Unreachable"
WIN = """Reply from 10.0.0.1: bytes=32 time<1ms TTL=64
    Minimum = 0ms, Maximum = 0ms, Average = 0ms"""
WIN6 = "Reply from ::1: time=3ms"
WIN_RU = """Ответ от 10.0.0.1: число байт=32 время=14мс TTL=64
    Минимальное = 14мсек, Максимальное = 14 мсек, Среднее = 14 мсек"""
WIN_NO = """Reply from 10.0.0.5: Destination host unreachable.
    Packets: Sent = 1, Received = 1, Lost = 0 (0% loss),"""
WIN_NO_RU = """Ответ от 10.0.0.5: Заданный узел недоступен.
    Пакетов: отправлено = 1, получено = 1, потеряно = 0"""


@pytest.mark.parametrize("platform,code,text,expected", [
    ("darwin", 0, MAC, (True, 0.053)),
    ("darwin", 2, "1 packets transmitted, 0 packets received", (False, None)),
    ("linux", 0, LINUX, (True, 12.4)),
    ("linux", 1, LINUX_NO, (False, None)),
    ("win32", 0, WIN, (True, 1)),
    ("win32", 0, WIN6, (True, 3)),
    ("win32", 0, WIN_RU, (True, 14)),
    ("win32", 0, WIN_NO, (False, None)),
    ("win32", 0, WIN_NO_RU, (False, None)),
    ("win32", 1, "Request timed out.", (False, None)),
])
def test_ping_output(platform, code, text, expected):
    assert parse_ping(code, text, platform) == expected


def test_ping_commands():
    assert ping_command("h", 1.5, False, "win32") == ["ping", "-n", "1", "-w", "1500", "h"]
    assert ping_command("h", 1.5, False, "darwin") == ["ping", "-c", "1", "-W", "1500", "h"]
    assert ping_command("::1", 1.5, True, "darwin")[0] == "ping6"
    assert ping_command("h", 1.5, False, "linux") == ["ping", "-c", "1", "-W", "2", "h"]


@pytest.mark.parametrize("failures,ok,calls", [(0, True, 1), (1, True, 2), (2, False, 2)])
def test_ping_retries_once(monkeypatch, failures, ok, calls):
    done = []

    def run(command, **_):
        done.append(command)
        if len(done) <= failures:
            raise subprocess.TimeoutExpired(command, 1)
        return subprocess.CompletedProcess(command, 0, b"time=1 ms TTL=64")

    monkeypatch.setattr(subprocess, "run", run)
    result = run_check(make_check("127.0.0.1", "ping"), 1)
    assert (result.ok, len(done)) == (ok, calls)


def test_ping_is_missing(monkeypatch):
    def run(*_, **__):
        raise FileNotFoundError
    monkeypatch.setattr(subprocess, "run", run)
    assert run_check(make_check("127.0.0.1", "ping"), 1).key == "no_ping"


def test_dns(monkeypatch):
    def lookup(host, *_, **__):
        if host != "known":
            raise socket.gaierror(getattr(socket, host, 0), "x")
        return [(2, 1, 6, "", (ip, 0)) for ip in ("10.0.0.1", "10.0.0.2", "10.0.0.1")]

    def reverse(ip):
        if ip != "10.0.0.1":
            raise socket.herror(1, "x")
        return "known", [], [ip]

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    monkeypatch.setattr(socket, "gethostbyaddr", reverse)
    ask = lambda host: run_check(make_check(host, "dns"), 2)
    assert ask("known").params["text"] == "10.0.0.1, 10.0.0.2"
    assert ask("10.0.0.1").params["text"] == "known"
    assert ask("10.0.0.9").key == "no_ptr"
    assert ask("EAI_NONAME").key == "no_name"
    assert ask("EAI_AGAIN").key == "dns_down"


@pytest.mark.parametrize("kind,port", [("dns", ""), ("ping", ""), ("port", "1"), ("http", "")])
def test_hung_resolver(monkeypatch, kind, port):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: time.sleep(3))
    start = time.monotonic()
    result = run_check(make_check("slow", kind, port), 0.3)
    assert (result.ok, result.key) == (False, "timeout")
    assert time.monotonic() - start < 1


def test_unexpected_exception_becomes_a_result(monkeypatch):
    def broken(*_):
        raise RuntimeError("bug")
    monkeypatch.setattr(checks, "_dns", broken)
    result = run_check(make_check("h", "dns"), 1)
    assert (result.ok, result.key) == (False, "error")
