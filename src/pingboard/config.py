"""The config file: one line of the file is one row on the screen.

Lines keep their original text, so saving changes only what was edited.
"""

import codecs
import ipaddress
import os
import re
import sys
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path

KINDS = ("ping", "http", "https", "port", "dns")
DEFAULT_PORTS = {"http": 80, "https": 443}
SETTING_DEFAULTS = {
    "interval": "30",
    "timeout": "5",
    "lang": "auto",
    "theme": "auto",
    "font_size": "auto",
    "notify": "all",
    "sound_down": "beep",
    "sound_up": "beep",
    "log": "on",
    "awake": "off",
}
LANGS = ("auto", "en", "ru", "uk")
THEMES = ("auto", "light", "dark")
NOTIFY = ("off", "sound", "popup", "system", "sound,popup", "sound,system", "all")
SOUNDS = ("alarm", "drop", "buzz", "chime", "rise", "ping")  # files in the folder "sounds"
SOUND_WORDS = ("off", "beep") + SOUNDS  # anything else is a file name
AWAKE = ("off", "system", "screen")  # what is kept from sleeping
MIN_FONT, MAX_FONT = 6, 96
# Sizes to choose from; the file may have any other between the limits.
FONT_SIZES = ("auto", "fit") + tuple(
    "8 9 10 11 12 13 14 16 18 20 24 28 32 36 42 48 56 64 72 84 96".split())
MAX_INTERVAL = 86400
MAX_TIMEOUT = 300

_HOST = re.compile(r"[\w.:%][\w.:%-]*")
_EXPECT = re.compile(r"[1-5](\d\d|xx)(,[1-5](\d\d|xx))*")
_OPTION = re.compile(r"([a-z_]+)=(.*)", re.S)


class ConfigError(Exception):
    """A problem to show to the user: a message key and its parameters."""

    def __init__(self, key, **params):
        super().__init__(key, params)
        self.key = key
        self.params = params


class FileChanged(Exception):
    """The file was changed by something else since it was loaded."""


@dataclass(frozen=True)
class Check:
    host: str
    kind: str
    port: int | None = None
    name: str = ""
    path: str = "/"
    expect: str = ""
    verify: bool = True
    interval: float | None = None
    timeout: float | None = None
    sound_down: str = ""  # empty: as in the settings
    sound_up: str = ""
    enabled: bool = True  # False: stays in the list, but is not checked

    @property
    def target(self):
        """What is checked, without what only the display needs."""
        return replace(self, name="", sound_down="", sound_up="", enabled=True)

    @property
    def title(self):
        return f"{self.name} ({self.host})" if self.name else self.host

    @property
    def type_text(self):
        return f"{self.kind}:{self.port}" if self.port else self.kind

    def to_text(self):
        parts = [self.host, self.type_text]
        if self.name:
            parts.append(f"name={_quote(self.name)}")
        if self.kind in ("http", "https"):
            if self.path != "/":
                parts.append(f"path={_quote(self.path)}")
            if self.expect:
                parts.append(f"expect={self.expect}")
        if self.kind == "https" and not self.verify:
            parts.append("verify=no")
        if self.interval is not None:
            parts.append(f"interval={self.interval:g}")
        if self.timeout is not None:
            parts.append(f"timeout={self.timeout:g}")
        for key in ("sound_down", "sound_up"):
            if getattr(self, key):
                parts.append(f"{key}={_quote(getattr(self, key))}")
        if not self.enabled:
            parts.append("enabled=no")
        return "  ".join(parts)


@dataclass
class Line:
    kind: str  # blank | comment | setting | header | check | invalid
    raw: str
    text: str = ""  # header title or trailing comment of a check
    key: str = ""
    value: str = ""
    check: Check | None = None
    error: ConfigError | None = None

    @property
    def visible(self):
        return self.kind in ("header", "check", "invalid", "blank")


def _quote(value):
    if value and not re.search(r'[\s"#\\]', value):
        return value
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _tokenize(text):
    """Split into words; "..." may hold spaces. Returns (words, comment)."""
    words, i = [], 0
    while i < len(text):
        if text[i].isspace():
            i += 1
            continue
        if text[i] == "#":
            return words, text[i:].rstrip()
        word, quoted = "", False
        while i < len(text) and (quoted or not text[i].isspace()):
            ch = text[i]
            if ch == '"':
                quoted = not quoted
            elif quoted and ch == "\\" and text[i + 1 : i + 2] in ('"', "\\"):
                i += 1
                word += text[i]
            else:
                word += ch
            i += 1
        if quoted:
            raise ConfigError("err_quote")
        words.append(word)
    return words, ""


def parse_number(value, low, high, key):
    try:
        number = float(value)
    except ValueError:
        number = -1.0
    if not low <= number <= high:
        raise ConfigError(key, value=value, low=f"{low:g}", high=f"{high:g}")
    return number


def parse_port(value):
    if not (value.isascii() and value.isdigit() and 1 <= int(value) <= 65535):
        raise ConfigError("err_port", value=value)
    return int(value)


def make_check(host, kind, port="", **options):
    """Build a validated Check from strings, as typed in a file or a form."""
    if "://" in host or "/" in host:
        raise ConfigError("err_url", value=host)
    if not _HOST.fullmatch(host):
        raise ConfigError("err_host", value=host)
    if ":" in host:
        try:
            ipaddress.IPv6Address(host)
        except ValueError:
            raise ConfigError("err_host_port", value=host) from None
    if kind not in KINDS:
        raise ConfigError("err_kind", value=kind)
    if port and kind in ("ping", "dns"):
        raise ConfigError("err_no_port", kind=kind)
    if kind == "port" and not port:
        raise ConfigError("err_need_port")
    fields = {"host": host, "kind": kind, "port": parse_port(port) if port else None}
    allowed = {"name", "interval", "timeout", "sound_down", "sound_up", "enabled"}
    if kind in ("http", "https"):
        allowed |= {"path", "expect"}
    if kind == "https":
        allowed.add("verify")
    for key, value in options.items():
        if key not in allowed:
            raise ConfigError("err_option", value=key)
        if key == "interval":
            fields[key] = parse_number(value, 1, MAX_INTERVAL, "err_interval")
        elif key == "timeout":
            fields[key] = parse_number(value, 0.1, MAX_TIMEOUT, "err_timeout")
        elif key in ("verify", "enabled"):
            if value not in ("yes", "no"):
                raise ConfigError("err_yes_no", option=key, value=value)
            fields[key] = value == "yes"
        elif key == "expect":
            if value and not _EXPECT.fullmatch(value):
                raise ConfigError("err_expect", value=value)
            fields[key] = value
        elif key == "path":
            if not value.startswith("/") or re.search(r"[\s\x00-\x1f\x7f]", value):
                raise ConfigError("err_path", value=value)
            fields[key] = value
        else:
            # A line break or an escape character here would damage the file.
            text = "".join(c if c.isprintable() else " " for c in value)
            fields[key] = " ".join(text.split())
    return Check(**fields)


def check_setting(key, value):
    if key not in SETTING_DEFAULTS:
        raise ConfigError("err_setting", value=key)
    if key == "interval":
        parse_number(value, 1, MAX_INTERVAL, "err_interval")
    elif key == "timeout":
        parse_number(value, 0.1, MAX_TIMEOUT, "err_timeout")
    elif key == "lang" and value not in LANGS:
        raise ConfigError("err_choice", value=value, choices=", ".join(LANGS))
    elif key == "theme" and value not in THEMES:
        raise ConfigError("err_choice", value=value, choices=", ".join(THEMES))
    elif key == "font_size" and value not in FONT_SIZES:
        if not (value.isascii() and value.isdigit() and MIN_FONT <= int(value) <= MAX_FONT):
            raise ConfigError("err_font", value=value, low=MIN_FONT, high=MAX_FONT)
    elif key == "notify" and value not in NOTIFY:
        raise ConfigError("err_choice", value=value, choices=", ".join(NOTIFY))
    elif key == "awake" and value not in AWAKE:
        raise ConfigError("err_choice", value=value, choices=", ".join(AWAKE))
    elif key == "log" and not value:
        raise ConfigError("err_choice", value=value, choices="on, off")
    elif key.startswith("sound_") and re.search(r"^$|\s#|^#", value):  # # begins a comment
        raise ConfigError("err_sound", value=value)


def parse_line(raw):
    text = raw.strip()
    if not text:
        return Line("blank", raw)
    if text.startswith("#"):
        return Line("comment", raw)
    if text.startswith("[") and text.endswith("]"):
        return Line("header", raw, text=text[1:-1].strip())
    try:
        if text.startswith("@"):
            body, comment = re.fullmatch(r"@(.*?)(?:\s+(#.*))?", text).groups("")
            key, value = (body.split(None, 1) + ["", ""])[:2]
            check_setting(key, value)
            return Line("setting", raw, text=comment, key=key, value=value)
        words, comment = _tokenize(text)
        if len(words) < 2:
            raise ConfigError("err_need_kind")
        host, (kind, colon, port) = words[0], words[1].partition(":")
        if colon and not port:
            raise ConfigError("err_port", value=port)
        options = {}
        for word in words[2:]:
            match = _OPTION.fullmatch(word)
            if not match or match[1] in ("host", "kind", "port"):
                raise ConfigError("err_option", value=word)
            options[match[1]] = match[2]
        check = make_check(host, kind, port, **options)
        return Line("check", raw, text=comment, check=check)
    except ConfigError as error:
        return Line("invalid", raw, error=error)


def blank_line():
    return Line("blank", "")


def header_line(title):
    title = " ".join(title.split())
    if not title:
        raise ConfigError("err_empty_header")
    return Line("header", f"[{title}]", text=title)


def check_line(check, comment=""):
    raw = check.to_text() + (f"  {comment}" if comment else "")
    return Line("check", raw, text=comment, check=check)


@dataclass
class Document:
    lines: list[Line] = field(default_factory=list)

    @classmethod
    def parse(cls, text):
        rows = text.replace("\r\n", "\n").split("\n")
        if not rows[-1]:
            rows.pop()  # what follows the final line break is not a line
        return cls([parse_line(raw) for raw in rows])

    def to_text(self):
        return "".join(line.raw + "\n" for line in self.lines)

    @property
    def settings(self):
        values = dict(SETTING_DEFAULTS)
        values.update((x.key, x.value) for x in self.lines if x.kind == "setting")
        return values

    def _preamble(self):
        """Number of lines up to the last setting that stands above the list."""
        end = 0
        for i, line in enumerate(self.lines):
            if line.kind == "setting":
                end = i + 1
            elif line.visible and line.kind != "blank":
                break
        return end

    def visible(self):
        """Indexes of the lines shown on the screen, top to bottom."""
        start = self._preamble()
        return [
            i for i, line in enumerate(self.lines)
            if line.visible and (i >= start or line.kind != "blank")
        ]

    def checks(self):
        return [line.check for line in self.lines if line.kind == "check"]

    # Edits. `row` is a position on the screen, not in the file.

    def insert_after(self, row, line):
        """Insert below the given row (-1: at the top). Returns the new row."""
        rows = self.visible()
        if not rows:
            self.lines.append(line)
        elif row < 0:
            self.lines.insert(rows[0], line)
        else:
            self.lines.insert(rows[min(row, len(rows) - 1)] + 1, line)
        return next(r for r, i in enumerate(self.visible()) if self.lines[i] is line)

    def replace(self, row, line):
        self.lines[self.visible()[row]] = line

    def delete(self, row):
        del self.lines[self.visible()[row]]

    def move(self, row, step):
        """Swap a row with its neighbour. Returns the row's new position."""
        rows = self.visible()
        other = row + step
        if not 0 <= other < len(rows):
            return row
        a, b = rows[row], rows[other]
        self.lines[a], self.lines[b] = self.lines[b], self.lines[a]
        return other

    def set_settings(self, values):
        for key, value in values.items():
            check_setting(key, value)
        current = self.settings
        for key, value in values.items():
            if value == current[key]:
                continue
            found = [i for i, x in enumerate(self.lines) if x.key == key]
            comment = self.lines[found[-1]].text if found else ""
            raw = f"@{key} {value}" + (f"  {comment}" if comment else "")
            line = Line("setting", raw, text=comment, key=key, value=value)
            if found:
                self.lines[found[-1]] = line
            else:
                self.lines.insert(self._preamble(), line)


def default_path():
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "pingboard" / "pingboard.conf"


class Store:
    """The document together with its file on disk."""

    def __init__(self, path):
        self.path = Path(path).expanduser().absolute()
        self.doc = Document()
        self.version = 0
        self.error = None  # OSError or UnicodeDecodeError of the last reading
        self._seen = None  # what the last reading gave: bytes or OSError
        self._newline = "\n"
        self._bom = b""
        self.reload()

    def _read(self):
        try:
            return self.path.read_bytes()
        except OSError as error:
            return error

    def reload(self):
        self._load(self._read())

    def _load(self, raw):
        self._seen = raw
        try:
            if isinstance(raw, OSError):
                raise raw
            data = raw.decode("utf-8-sig")
            self.error = None
        except (OSError, UnicodeDecodeError) as error:
            # Keep showing the last good list; edit() refuses until the file is
            # readable. A file that never existed is just an empty list.
            missing = isinstance(error, FileNotFoundError) and self.version == 0
            self.error = None if missing else error
            self.version += 1
            return
        self._bom = codecs.BOM_UTF8 if raw.startswith(codecs.BOM_UTF8) else b""
        self._newline = "\r\n" if "\r\n" in data else "\n"
        self.doc = Document.parse(data)
        self.version += 1

    def poll(self):
        """Reload if the file has changed on disk. Returns True if it has."""
        # The content is compared, not the time: on Linux two changes within a
        # few milliseconds have the same time, and one of them would be lost.
        raw, seen = self._read(), self._seen
        if isinstance(raw, OSError) and isinstance(seen, OSError):
            same = raw.errno == seen.errno
        else:
            same = raw == seen
        if not same:
            self._load(raw)
        return not same

    def edit(self, change):
        """Apply change(doc) and save. Nothing changes if any step fails."""
        if self.poll():
            raise FileChanged
        if self.error:
            raise self.error
        doc = Document(list(self.doc.lines))
        result = change(doc)
        self._write(doc.to_text())
        self.doc = doc
        self.version += 1
        return result

    def _write(self, text):
        target = Path(os.path.realpath(self.path))
        target.parent.mkdir(parents=True, exist_ok=True)
        data = self._bom + text.replace("\n", self._newline).encode("utf-8")
        handle, temp = tempfile.mkstemp(dir=target.parent, prefix=".pingboard-")
        try:
            with os.fdopen(handle, "wb") as file:
                file.write(data)
            mode = target.stat().st_mode & 0o777 if target.exists() else 0o644
            os.chmod(temp, mode)
            os.replace(temp, target)
        except BaseException:
            os.unlink(temp)
            raise
        self._seen = data


EXAMPLE = """\
# Pingboard: one line here is one row on the screen, a blank line stays blank.
#   HOST  ping | http[:PORT] | https[:PORT] | port:PORT | dns  [option=value ...]
#   options: name= interval= timeout= sound_down= sound_up=
#            http/https: path= expect=   https: verify=no
#   [Text] is a group header.
@interval 30
@timeout 5
@lang auto
@theme auto
@notify all
@log on
[Pingboard]
localhost  ping
localhost  dns
"""


def create_example(path):
    path = Path(path)
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(EXAMPLE, encoding="utf-8")
