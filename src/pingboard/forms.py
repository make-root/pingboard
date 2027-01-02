"""Input fields shared by both interfaces, and turning them into file lines."""

from dataclasses import dataclass

from pingboard import autostart
from pingboard.config import (
    AWAKE, FONT_SIZES, KINDS, LANGS, NOTIFY, SOUND_WORDS, THEMES, ConfigError, check_line, header_line,
    make_check, parse_line,
)
from pingboard.i18n import TEXTS, printable


@dataclass(frozen=True)
class Field:
    key: str
    hint: str = ""
    choices: tuple = ()
    kinds: tuple = KINDS  # the checks it applies to
    sound: bool = False  # a file name is possible besides the choices

    @property
    def label(self):
        return f"f_{self.key}"

    def choice_text(self, value, tr):
        key = f"ch_sound_{value or 'own'}" if self.sound else f"ch_{self.key}_{value}"
        return tr(key) if key in TEXTS else value


CHECK_FIELDS = (
    Field("name", "h_name"),
    Field("host", "h_host"),
    Field("kind", choices=KINDS),
    Field("port", "h_port", kinds=("http", "https", "port")),
    Field("path", kinds=("http", "https")),
    Field("expect", "h_expect", kinds=("http", "https")),
    Field("verify", choices=("yes", "no"), kinds=("https",)),
    Field("interval", "h_own"),
    Field("timeout", "h_own"),
    Field("enabled", "h_enabled", ("yes", "no")),
    Field("sound_down", "h_sound", ("",) + SOUND_WORDS, sound=True),
    Field("sound_up", "h_sound", ("",) + SOUND_WORDS, sound=True),
)
HEADER_FIELDS = (Field("title"),)
RAW_FIELDS = (Field("raw"),)
AUTOSTART_FIELD = Field("autostart", "h_autostart", autostart.MODES)
SETTINGS_FIELDS = (
    Field("interval"),
    Field("timeout"),
    Field("lang", choices=LANGS),
    Field("theme", choices=THEMES),
    Field("font_size", "h_font", FONT_SIZES),
    Field("notify", choices=NOTIFY),
    Field("sound_down", "h_sound", SOUND_WORDS, sound=True),
    Field("sound_up", "h_sound", SOUND_WORDS, sound=True),
    Field("log", "h_log"),
    Field("awake", "h_awake", AWAKE),
    AUTOSTART_FIELD,
)


def unavailable(field, value):
    """A choice that is in the list but does not work on this system."""
    return field is AUTOSTART_FIELD and value == "window" and not autostart.has_gui()


def shown(fields, values):
    """The fields that make sense for the chosen kind of check."""
    kind = values.get("kind")
    return [field for field in fields if kind is None or kind in field.kinds]


def check_values(check=None):
    if check is None:
        return {"host": "", "kind": "ping", "port": "", "name": "", "path": "/",
                "expect": "", "verify": "yes", "interval": "", "timeout": "",
                "enabled": "yes", "sound_down": "", "sound_up": ""}

    def number(value):
        return "" if value is None else f"{value:g}"

    return {
        "host": check.host,
        "kind": check.kind,
        "port": str(check.port or ""),
        "name": check.name,
        "path": check.path,
        "expect": check.expect,
        "verify": "yes" if check.verify else "no",
        "interval": number(check.interval),
        "timeout": number(check.timeout),
        "enabled": "yes" if check.enabled else "no",
        "sound_down": check.sound_down,
        "sound_up": check.sound_up,
    }


def check_from(values, comment=""):
    """A file line for the check. Raises ConfigError."""
    used = {field.key: values[field.key].strip() for field in shown(CHECK_FIELDS, values)}
    given = {key: value for key, value in used.items() if value}
    if given["enabled"] == "yes":  # the usual state is not written
        del given["enabled"]
    host, kind = given.pop("host", ""), given.pop("kind")
    return check_line(make_check(host, kind, **given), comment)


def header_from(values):
    return header_line(printable(values["title"]))


def raw_from(values):
    line = parse_line(printable(values["raw"]).strip())
    if line.error:
        raise line.error
    if line.kind in ("blank", "comment"):  # the row would silently disappear
        raise ConfigError("err_need_kind")
    return line


def settings_from(values):
    return {key: " ".join(printable(value).split()) for key, value in values.items()}
