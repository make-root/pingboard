"""What both interfaces share: the file, the engine and the rows to show."""

from dataclasses import dataclass, replace
from datetime import date

from pingboard import autostart
from pingboard.awake import Awake
from pingboard.config import ConfigError, FileChanged, Line, Store, check_line, check_setting
from pingboard.engine import Engine
from pingboard.events import Reporter, log_path
from pingboard.i18n import Translator, printable
from pingboard.sound import sound_path


class EditError(Exception):
    """The edit was not saved. The text is ready to be shown."""

    def __init__(self, text, stale=False):
        super().__init__(text)
        self.stale = stale  # the list has changed, row numbers are no longer valid


@dataclass(frozen=True)
class Row:
    line: Line
    status: str  # ok | fail | wait | off | invalid | header | blank
    name: str = ""
    host: str = ""
    kind: str = ""
    word: str = ""
    since: str = ""
    details: str = ""

    @property
    def title(self):
        text = self.line.check.title if self.line.check else self.name or self.host
        return f"{text}  {self.kind}".strip()


class Session:
    def __init__(self, path, lang=None):
        self._lang = lang  # from the command line, stronger than the file
        self.store = Store(path)
        self.reporter = Reporter(self.store.path)
        self.engine = Engine(on_event=self.reporter)
        self.awake = Awake()
        self._running = False
        self.tr = None
        self._language = None
        self._apply()

    def _apply(self):
        settings = self.store.doc.settings
        language = self._lang or settings["lang"]
        if language != self._language:
            self._language, self.tr = language, Translator(language)
        self.reporter.configure(settings, self.tr)
        self.engine.load(self.store.doc)
        self.reporter.player.error = self._bad_sound(settings)
        if self._running:
            self.awake.set(settings["awake"])

    def _bad_sound(self, settings):
        """Find a wrong file name now, not when a host goes down."""
        if settings["notify"] not in ("all", "sound", "sound,popup", "sound,system"):
            return None
        values = [settings["sound_down"], settings["sound_up"]]
        for check in self.store.doc.checks():
            values += [check.sound_down, check.sound_up]
        for value in dict.fromkeys(filter(None, values)):
            try:
                sound_path(value, self.store.path.parent)
            except ConfigError as error:
                return error
        return None

    def play(self, key, value):
        """Let the user hear a sound. Raises ConfigError if there is no such file."""
        value = value.strip() or self.store.doc.settings[key]
        sound_path(value, self.store.path.parent)
        self.reporter.player.play(value, self.store.path.parent)

    def start(self):
        self.reporter.start()
        self.engine.start()
        self._running = True
        self.awake.set(self.store.doc.settings["awake"])

    def stop(self):
        self._running = False
        self.awake.set("off")
        self.engine.stop()
        self.reporter.player.stop()

    def poll(self):
        """Take in changes made to the file by other programs."""
        changed = self.store.poll()
        if changed:
            self._apply()
        return changed

    def edit(self, change):
        """Apply change(doc) and save. Raises EditError or ConfigError."""
        try:
            result = self.store.edit(change)
        except FileChanged:
            self._apply()
            raise EditError(self.tr("file_changed"), stale=True) from None
        except (OSError, UnicodeError) as error:
            key = "file_error" if self.store.error else "write_error"
            raise EditError(self.tr.file_error(self.store.path, error, key)) from None
        self._apply()
        return result

    def toggle(self, line):
        """Switch a check off or on again."""
        new = check_line(replace(line.check, enabled=not line.check.enabled), line.text)

        def change(doc):
            doc.lines[next(i for i, x in enumerate(doc.lines) if x is line)] = new

        self.edit(change)

    @property
    def settings(self):
        """Those of the file and the start with the system, which is not in the file."""
        return {**self.store.doc.settings, "autostart": autostart.get()}

    def save_settings(self, values):
        values = dict(values)
        mode = values.pop("autostart")
        for key, value in values.items():  # all or nothing
            check_setting(key, value)
        if mode != autostart.get():
            autostart.set(mode, self.store.path)
        self.edit(lambda doc: doc.set_settings(values))

    @property
    def theme(self):
        return self.store.doc.settings["theme"]

    @property
    def font_size(self):
        return self.store.doc.settings["font_size"]

    @property
    def problem(self):
        """A lasting trouble with the config, the log or a sound, or an empty string."""
        if self.store.error:
            return self.tr.file_error(self.store.path, self.store.error)
        if self.reporter.error:
            path = log_path(self.store.doc.settings["log"], self.store.path)
            return self.tr.file_error(path, self.reporter.error, "write_error")
        if self.reporter.player.error:
            return self.tr.error(self.reporter.player.error)
        if self.awake.failed:
            return self.tr("err_awake")
        return ""

    def rows(self):
        doc = self.store.doc
        return [self._row(doc.lines[i]) for i in doc.visible()]

    def _row(self, line):
        tr = self.tr
        if line.kind == "blank":
            return Row(line, "blank")
        if line.kind == "header":
            return Row(line, "header", printable(line.text))
        if line.kind == "invalid":
            text = printable(" ".join(line.raw.split()))
            return Row(line, "invalid", "", text, "", tr("st_invalid"), "", tr.error(line.error))
        check = line.check
        if not check.enabled:
            return Row(line, "off", check.name, check.host, check.type_text, tr("st_off"))
        state = self.engine.state(check)
        if state.result is None:
            return Row(line, "wait", check.name, check.host, check.type_text, tr("st_wait"))
        status = "ok" if state.result.ok else "fail"
        today = state.since.date() == date.today()
        since = state.since.strftime("%H:%M:%S" if today else "%d.%m %H:%M")
        return Row(line, status, check.name, check.host, check.type_text, tr(f"st_{status}"),
                   since, tr.result(state.result))


def follow(rows, line, index):
    """Where the selected line went after the file was read again."""
    same = [i for i, row in enumerate(rows) if line and row.line.raw == line.raw]
    if same:
        return min(same, key=lambda i: abs(i - index))
    return max(0, min(index, len(rows) - 1))
