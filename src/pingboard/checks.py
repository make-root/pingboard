"""The checks themselves. Each one blocks, so they run in worker threads."""

import errno
import http.client
import ipaddress
import math
import os
import re
import socket
import ssl
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field

from pingboard import __version__


@dataclass(frozen=True)
class Result:
    ok: bool
    key: str  # message key, see i18n
    params: dict = field(default_factory=dict)
    ms: float | None = None


class CheckFailed(Exception):
    def __init__(self, key, **params):
        super().__init__(key)
        self.result = Result(False, key, params)


def run_check(check, timeout):
    """Run one check; every failure becomes a Result."""
    deadline = time.monotonic() + timeout
    try:
        if check.kind == "ping":  # limits itself: it may need two attempts
            return _ping(check, deadline, timeout)
        runner = {"dns": _dns, "port": _port}.get(check.kind, _http)
        return _with_deadline(lambda: runner(check, deadline), deadline)
    except CheckFailed as error:
        return error.result
    except TimeoutError:
        return Result(False, "timeout")
    except ssl.SSLCertVerificationError as error:
        return Result(False, "bad_cert", {"text": error.verify_message or str(error)})
    except ssl.SSLError as error:
        return Result(False, "tls_error", {"text": error.reason or str(error)})
    except http.client.HTTPException as error:
        return Result(False, "bad_reply", {"text": str(error) or type(error).__name__})
    except OSError as error:
        return Result(False, *_describe(error))
    except Exception as error:  # a bug must not leave the row "checking" forever
        return Result(False, "error", {"text": f"{type(error).__name__}: {error}"})


# WinSock codes are listed because Python does not map all of them to errno.
_ERRORS = {
    errno.ECONNREFUSED: "refused", 10061: "refused",
    errno.ECONNRESET: "reset", 10054: "reset", errno.EPIPE: "reset",
    errno.ETIMEDOUT: "timeout", 10060: "timeout",
    errno.EHOSTUNREACH: "unreachable", 10065: "unreachable",
    errno.ENETUNREACH: "unreachable", 10051: "unreachable",
    errno.EHOSTDOWN if hasattr(errno, "EHOSTDOWN") else 10064: "unreachable",
}


def _describe(error):
    key = _ERRORS.get(error.errno)
    return (key, {}) if key else ("error", {"text": error.strerror or str(error)})


def _left(deadline):
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError
    return left


def _with_deadline(function, deadline):
    """Wait for a function no longer than the deadline.

    Name lookups have no timeout at all, and a socket timeout restarts with
    every byte received, so the limit has to be kept from outside.
    """
    box = {}

    def work():
        try:
            box["value"] = function()
        except Exception as error:
            box["error"] = error

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(_left(deadline))
    if thread.is_alive():
        raise TimeoutError
    if "error" in box:
        raise box["error"]
    return box["value"]


def _resolve(host, port=None):
    try:
        return socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as error:
        again = error.errno == socket.EAI_AGAIN
        raise CheckFailed("dns_down" if again else "no_name") from None
    except UnicodeError:
        raise CheckFailed("no_name") from None


def _connect(host, port, deadline):
    """Try every address; an unresponsive one gets only its share of the time."""
    infos = _resolve(host, port)
    last = None
    for i, (family, kind, proto, _, address) in enumerate(infos):
        sock = None
        try:
            sock = socket.socket(family, kind, proto)
            sock.settimeout(_left(deadline) / (len(infos) - i))
            sock.connect(address)
            sock.settimeout(_left(deadline))
            return sock
        except OSError as error:
            last = error
            if sock:
                sock.close()
    raise last


def _is_ip(host):
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True


def _elapsed(start):
    return (time.monotonic() - start) * 1000


def child_env(**extra):
    """Environment for system programs, without what PyInstaller adds on Linux."""
    env = dict(os.environ)
    for name in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        original = env.pop(name + "_ORIG", None)
        if original:
            env[name] = original
        elif getattr(sys, "frozen", False):
            env.pop(name, None)
    env.update(extra)
    return env


def hidden_window():
    """Keep Windows from flashing a console window for each child process."""
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


_TIME = re.compile(r"[=<]\s*(\d+(?:[.,]\d+)?)\s*(?:ms|мс)", re.I)


def ping_command(host, timeout, ipv6=False, platform=sys.platform):
    if platform == "win32":
        return ["ping", "-n", "1", "-w", str(math.ceil(timeout * 1000)), host]
    if platform == "darwin":
        if ipv6:
            return ["ping6", "-c", "1", host]
        return ["ping", "-c", "1", "-W", str(math.ceil(timeout * 1000)), host]
    return ["ping", "-c", "1", "-W", str(math.ceil(timeout)), host]


def parse_ping(code, output, platform=sys.platform):
    """Returns (answered, ms)."""
    match = _TIME.search(output)
    ms = float(match[1].replace(",", ".")) if match else None
    if platform == "win32":
        # The exit code is 0 for "destination unreachable" too; a real answer
        # always has a time or, for IPv4, a TTL.
        return code == 0 and (ms is not None or "TTL=" in output.upper()), ms
    return code == 0, ms


def _ping(check, deadline, timeout):
    infos = _with_deadline(lambda: _resolve(check.host), deadline)
    ipv6 = all(info[0] == socket.AF_INET6 for info in infos)
    # One lost packet is not an outage, so a second attempt is made.
    for _ in range(2):
        try:
            done = subprocess.run(
                ping_command(check.host, timeout, ipv6),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                timeout=timeout + 1,
                env=child_env(LC_ALL="C"),
                **hidden_window(),
            )
        except subprocess.TimeoutExpired:
            continue
        except FileNotFoundError:
            raise CheckFailed("no_ping") from None
        encoding = "oem" if sys.platform == "win32" else "utf-8"
        answered, ms = parse_ping(done.returncode, done.stdout.decode(encoding, "replace"))
        if answered:
            return Result(True, "reply", ms=ms)
    return Result(False, "no_reply")


def _port(check, deadline):
    start = time.monotonic()
    _connect(check.host, check.port, deadline).close()
    return Result(True, "port_open", ms=_elapsed(start))


def _tls_context(verify):
    if verify and sys.platform == "linux":
        return ssl.create_default_context()
    if verify:
        import truststore  # the certificates that macOS or Windows trusts

        return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    return context


def code_expected(code, expect):
    if not expect:
        return 200 <= code < 400
    return any(
        str(code) == item or (item.endswith("xx") and str(code)[0] == item[0])
        for item in expect.split(",")
    )


def _http(check, deadline):
    start = time.monotonic()
    port = check.port or (443 if check.kind == "https" else 80)
    sock = _connect(check.host, port, deadline)
    try:
        if check.kind == "https":
            context = _tls_context(check.verify)
            sock = context.wrap_socket(sock, server_hostname=check.host)
            sock.settimeout(_left(deadline))
            link = http.client.HTTPSConnection(check.host, port, context=context)
        else:
            link = http.client.HTTPConnection(check.host, port)
        link.sock = sock  # already connected, with our own deadline
        path = "".join(c if c.isascii() else _percent(c) for c in check.path)
        link.request("GET", path, headers={
            "User-Agent": f"pingboard/{__version__}",
            "Accept": "*/*",
            "Connection": "close",
        })
        reply = link.getresponse()
        params = {"code": reply.status, "reason": reply.reason}
        return Result(
            code_expected(reply.status, check.expect), "http", params, _elapsed(start)
        )
    finally:
        sock.close()


def _percent(char):
    return "".join(f"%{byte:02X}" for byte in char.encode("utf-8"))


def _dns(check, deadline):
    start = time.monotonic()
    if _is_ip(check.host):
        try:
            name = socket.gethostbyaddr(check.host)[0]
        except (socket.herror, socket.gaierror):
            raise CheckFailed("no_ptr") from None
        found = [name]
    else:
        infos = _resolve(check.host)
        found = list(dict.fromkeys(info[4][0] for info in infos))
    return Result(True, "dns", {"text": ", ".join(found)}, _elapsed(start))
