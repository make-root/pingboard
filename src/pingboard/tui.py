"""Console interface (curses)."""

import curses
import locale
import os
import sys
import textwrap
import time

from pingboard import autostart, forms
from pingboard.config import ConfigError, blank_line
from pingboard.i18n import clip, pad, width
from pingboard.session import EditError, follow

TICK_MS = 200
POLL = 1.0  # seconds between looks at the file
POPUP_SECONDS = 10
MOST_POPUPS = 5

_KEYS = {
    curses.KEY_UP: "up", curses.KEY_DOWN: "down",
    curses.KEY_LEFT: "left", curses.KEY_RIGHT: "right",
    curses.KEY_HOME: "home", curses.KEY_END: "end",
    curses.KEY_PPAGE: "pgup", curses.KEY_NPAGE: "pgdn",
    curses.KEY_BACKSPACE: "backspace", "\x7f": "backspace", "\b": "backspace",
    curses.KEY_DC: "delete", curses.KEY_BTAB: "up", "\t": "down",
    curses.KEY_ENTER: "enter", "\n": "enter", "\r": "enter",
    "\x1b": "esc", curses.KEY_RESIZE: "resize",
    459: "enter",  # the keypad Enter of windows-curses
    curses.KEY_F2: "f2",
}

# The same physical keys in the Russian and Ukrainian layouts.
_LAYOUT = str.maketrans(
    "йцукенгшщзфывапролдячсмить" "ЙЦУКЕНГШЩЗФЫВАПРОЛДЯЧСМИТЬ" "іІ",
    "qwertyuiopasdfghjklzxcvbnm" "QWERTYUIOPASDFGHJKLZXCVBNM" "sS",
)


class Form:
    """A dialog with fields; without fields it is a question."""

    def __init__(self, tr, title, submit, fields=(), values=None, note="", play=None):
        self.tr, self.title, self.submit, self.play = tr, title, submit, play
        self.fields, self.values, self.note = fields, dict(values or {}), note
        self.error = ""
        self.active = 0
        self.pos = 0
        self.typing = False  # a file name in a field that also has choices
        self._go(0)

    def shown(self):
        return forms.shown(self.fields, self.values)

    def _go(self, index):
        fields = self.shown()
        if fields:
            self.active = index % len(fields)
            value = self.values[fields[self.active].key]
            self.pos = len(value)
            self.typing = value not in fields[self.active].choices

    def handle(self, key):
        """Returns True when the dialog is finished."""
        if key == "esc":
            return True
        if key == "enter":
            try:
                self.submit(self.values)
                return True
            except ConfigError as error:
                self.error = self.tr.error(error)
            except EditError as error:
                if error.stale:
                    raise
                self.error = str(error)
            return False
        if not self.fields:
            return False
        if key in ("up", "down"):
            self._go(self.active + (1 if key == "down" else -1))
            return False
        field = self.shown()[self.active]
        if field.sound and key == "f2":
            try:
                self.play(field.key, self.values[field.key])
            except ConfigError as error:
                self.error = self.tr.error(error)
        elif field.sound and (self.typing or len(key) == 1 and key != " "):
            if not self.typing:
                self.values[field.key], self.pos, self.typing = "", 0, True
            self._type(field.key, key)
            if not self.values[field.key]:  # all erased: back to the choices
                self.typing = False
                self.values[field.key] = "" if "" in field.choices else "beep"
        elif field.choices:
            if key in ("left", "right", " "):
                step = -1 if key == "left" else 1
                value = self.values[field.key]  # may be a number that is not in the list
                at = field.choices.index(value) if value in field.choices else min(0, -step)
                self.values[field.key] = field.choices[(at + step) % len(field.choices)]
                self.error = ""
        else:
            self._type(field.key, key)
        return False

    def _type(self, name, key):
        text, pos = self.values[name], self.pos
        if key == "left":
            pos = max(0, pos - 1)
        elif key == "right":
            pos = min(len(text), pos + 1)
        elif key == "home":
            pos = 0
        elif key == "end":
            pos = len(text)
        elif key == "backspace":
            if pos:
                text, pos = text[: pos - 1] + text[pos:], pos - 1
        elif key == "delete":
            text = text[:pos] + text[pos + 1 :]
        elif len(key) == 1 and key.isprintable():
            text, pos = text[:pos] + key + text[pos:], pos + 1
        else:
            return
        if text != self.values[name]:
            self.error = ""
        self.values[name], self.pos = text, pos

    def draw(self, ui, rows, cols):
        fields, tr = self.shown(), self.tr
        box = min(cols, 66)
        inner = box - 4
        x = (cols - box) // 2
        field = fields[self.active] if fields else None
        hint = "h_listen" if field and field.sound else field.hint if field else ""
        note = self.error or self.note or (tr(hint) if hint else "")
        notes = textwrap.wrap(note, max(1, inner))[:2]
        notes += [""] * (2 - len(notes))
        # The frame, two lines of notes and a line of keys take five rows.
        count = max(1, min(len(fields), rows - 5)) if fields else 0
        top = max(0, min(self.active - count // 2, len(fields) - count))
        y = max(0, (rows - count - 5) // 2)

        def line(text="", attr=0):
            nonlocal y
            ui.put(y, x, "│ " + pad(clip(text, inner), inner) + " │")
            if attr:
                ui.put(y, x + 2, clip(text, inner), attr)
            y += 1

        title = clip(f" {self.title} ", box - 2)
        ui.put(y, x, "┌" + title + "─" * (box - 2 - width(title)) + "┐")
        y += 1
        label = max([width(tr(f.label)) for f in fields] or [0])
        label = min(label, inner // 2)
        for i, field in list(enumerate(fields))[top : top + count]:
            current = i == self.active
            line(clip(tr(field.label), label))
            space = inner - label - 2
            self._draw_value(ui, y - 1, x + label + 4, space, field, current)
        for text in notes:
            line(text, ui.attrs["fail"] if self.error else ui.attrs["wait"])
        line(tr("form_keys") if fields else tr("confirm_keys"), ui.attrs["wait"])
        ui.put(y, x, "└" + "─" * (box - 2) + "┘")

    def _draw_value(self, ui, y, x, space, field, current):
        value = self.values[field.key]
        if field.choices and not (field.sound and current and self.typing):
            text, attr = field.choice_text(value, self.tr), curses.A_REVERSE if current else 0
            if forms.unavailable(field, value):
                text, attr = f"{text}: {self.tr('no_gui')}", attr | curses.A_DIM
            ui.put(y, x, clip(f"< {text} >", space), attr)
            return
        if not current:
            ui.put(y, x, clip(value, space))
            return
        start = 0
        while width(value[start : self.pos]) >= space and start < self.pos:
            start += 1
        text = value[start:]
        while text and width(text) > space:
            text = text[:-1]
        ui.put(y, x, pad(text, space), curses.A_UNDERLINE)
        cursor = value[self.pos : self.pos + 1] or " "
        ui.put(y, x + width(value[start : self.pos]), cursor, curses.A_REVERSE)


class Help:
    def __init__(self, tr):
        keys = [
            ("a", "k_add"), ("b", "k_blank"), ("h", "k_header"), ("Enter, e", "k_edit"),
            ("o", "k_toggle"), ("d, Del", "k_delete"), ("K / J", "k_move"), ("r", "k_all"),
            (tr("k_space"), "k_one"), ("s", "k_settings"), ("q", "k_quit"),
        ]
        size = max(width(name) for name, _ in keys)
        self.lines = [tr("t_help"), ""] + [f"  {pad(n, size)}  {tr(k)}" for n, k in keys]
        self.top = 0

    def handle(self, key):
        if key in ("up", "down"):
            self.top = max(0, min(self.top + (1 if key == "down" else -1), len(self.lines) - 1))
            return False
        return key != "resize"

    def draw(self, ui, rows, cols):
        for y in range(rows):
            line = self.lines[self.top + y] if self.top + y < len(self.lines) else ""
            ui.put(y, 0, pad(clip(line, cols), cols), ui.attrs["header"] if line and y + self.top == 0 else 0)


class Tui:
    def __init__(self, screen, session, style):
        self.screen, self.session = screen, session
        self._style = style  # theme name -> attributes
        self._theme, self.attrs = None, {}
        self.selected = 0
        self.top = 0
        self.page = 1
        self.message = ""
        self.dialog = None
        self.popups = []  # [message, when it goes away]
        self._polled = time.monotonic()

    # Input

    def read_key(self):
        try:
            key = self.screen.get_wch()
        except curses.error:  # no key within the tick
            return None
        key = _KEYS.get(key, key)
        return key if isinstance(key, str) else ""

    def step(self):
        """One turn of the loop. Returns False to quit."""
        new = [[popup, None] for popup in self.session.reporter.take_popups()]
        self.popups = (self.popups + new)[-MOST_POPUPS:]
        self.draw()
        key = self.read_key()
        if key == "resize" and sys.platform == "win32":
            curses.resize_term(0, 0)
        if self.dialog:
            # The file is not re-read now: the row being edited must not shift.
            if key:
                self._to_dialog(key)
            return True
        # Look at the file first, so that the key acts on the list as it is now.
        if key:
            self.message = ""
        if key or time.monotonic() - self._polled >= POLL:
            self._polled = time.monotonic()
            line = self._line()
            if self.session.poll():
                self.selected = follow(self.session.rows(), line, self.selected)
                self.message = self.session.tr("reloaded")
        return self.handle(key) if key else True

    def _to_dialog(self, key):
        try:
            if self.dialog.handle(key):
                self.dialog = None
        except EditError as error:
            self.dialog, self.message = None, str(error)
            self._keep_in_range()

    def handle(self, key):
        if len(key) == 1:
            key = key.translate(_LAYOUT)
        if key == "q":
            return False
        if key == "esc":
            self.popups = []
        moves = {"up": -1, "down": 1, "pgup": -self.page, "pgdn": self.page,
                 "home": -(10**9), "end": 10**9}
        if key in moves:
            self.selected += moves[key]
            self._keep_in_range()
            return True
        action = {
            "a": self.add, "b": self.add_blank, "h": self.add_header, "enter": self.change,
            "e": self.change, "d": self.delete, "delete": self.delete,
            "K": lambda: self.shift(-1), "J": lambda: self.shift(1),
            "r": self.session.engine.check_now, " ": self.check_row,
            "o": self.toggle, "s": self.settings, "?": self.help,
        }.get(key)
        if action:
            try:
                action()
            except EditError as error:
                self.message = str(error)
            self._keep_in_range()
        return True

    def _line(self):
        rows = self.session.rows()
        return rows[self.selected].line if self.selected < len(rows) else None

    def _keep_in_range(self):
        count = len(self.session.store.doc.visible())
        self.selected = max(0, min(self.selected, count - 1))

    # Actions

    def _insert(self, line):
        row = self.selected
        self.selected = self.session.edit(lambda doc: doc.insert_after(row, line))

    def _replace(self, line):
        row = self.selected
        self.session.edit(lambda doc: doc.replace(row, line))
        self._keep_in_range()

    def _open(self, title, submit, fields=(), values=None, note=""):
        tr = self.session.tr
        self.dialog = Form(tr, tr(title), submit, fields, values, note, self.session.play)

    def add(self):
        self._open("t_add", lambda v: self._insert(forms.check_from(v)),
                   forms.CHECK_FIELDS, forms.check_values())

    def add_blank(self):
        self._insert(blank_line())

    def add_header(self):
        self._open("t_header", lambda v: self._insert(forms.header_from(v)),
                   forms.HEADER_FIELDS, {"title": ""})

    def change(self):
        line = self._line()
        if line is None or line.kind == "blank":
            return
        if line.kind == "check":
            self._open("t_edit", lambda v: self._replace(forms.check_from(v, line.text)),
                       forms.CHECK_FIELDS, forms.check_values(line.check))
        elif line.kind == "header":
            self._open("t_header", lambda v: self._replace(forms.header_from(v)),
                       forms.HEADER_FIELDS, {"title": line.text})
        else:
            self._open("t_raw", lambda v: self._replace(forms.raw_from(v)),
                       forms.RAW_FIELDS, {"raw": line.raw.strip()})

    def delete(self):
        rows, row = self.session.rows(), self.selected
        if not rows:
            return

        def submit(_):
            self.session.edit(lambda doc: doc.delete(row))
            self._keep_in_range()

        self._open("t_delete", submit, note=rows[row].title or self.session.tr("blank_row"))

    def shift(self, step):
        row = self.selected
        if self.session.rows():
            self.selected = self.session.edit(lambda doc: doc.move(row, step))

    def check_row(self):
        line = self._line()
        if line and line.check:
            self.session.engine.check_now(line.check)

    def toggle(self):
        line = self._line()
        if line and line.check:
            self.session.toggle(line)

    def settings(self):
        def submit(values):
            before = self.session.settings["autostart"]
            self.session.save_settings(forms.settings_from(values))
            self._keep_in_range()
            if before != values["autostart"] == "console" and not autostart.has_screen():
                self.message = self.session.tr("ask_console", command=autostart.ATTACH)

        self._open("t_settings", submit, forms.SETTINGS_FIELDS, self.session.settings)

    def ask_autostart(self):
        """The question at the first start."""
        autostart.mark_asked()
        path = self.session.store.path
        if autostart.has_gui():
            self._open("t_autostart", lambda v: autostart.set(v["autostart"], path),
                       (forms.AUTOSTART_FIELD,), {"autostart": "off"})
        else:
            self._open("t_autostart", lambda _: autostart.set("console", path),
                       note=self.session.tr("ask_console", command=autostart.ATTACH))

    def help(self):
        self.dialog = Help(self.session.tr)

    # Output

    def put(self, y, x, text, attr=0):
        rows, cols = self.screen.getmaxyx()
        if not 0 <= y < rows or x >= cols:
            return
        while text and width(text) > cols - x:
            text = text[:-1]
        try:
            self.screen.addstr(y, x, text, attr)
        except curses.error:
            pass  # curses reports an error after filling the last cell

    def draw(self):
        if self.session.theme != self._theme:
            self._theme = self.session.theme
            self.attrs = self._style(self._theme)
        rows, cols = self.screen.getmaxyx()
        self.screen.erase()
        self._draw_list(rows, cols)
        if self.dialog:
            self.dialog.draw(self, rows, cols)
        else:
            self._draw_popups(rows, cols)
        self.screen.refresh()

    def _draw_popups(self, rows, cols):
        """Over the list, the newest on top. Their time starts when they are first seen."""
        now = time.monotonic()
        self.popups = [p for p in self.popups if p[1] is None or p[1] > now]
        y = 2
        for item in reversed(self.popups):
            popup = item[0]
            if y + len(popup.lines) + 2 > rows - 1:
                break
            item[1] = item[1] or now + POPUP_SECONDS
            inner = min(cols - 4, max(map(width, (popup.title + "  Esc ✕", *popup.lines))))
            attr = self.attrs["ok" if popup.ok else "fail"] | curses.A_REVERSE
            x = max(0, cols - inner - 4)
            title = pad(clip(popup.title, inner - 5), inner - 5) + "Esc ✕"
            for text in (title, *popup.lines):
                self.put(y, x, f"  {pad(clip(text, inner), inner)}  ", attr)
                y += 1
            y += 1

    def _draw_list(self, rows, cols):
        tr, table = self.session.tr, self.session.rows()
        failed = sum(row.status == "fail" for row in table)
        good = sum(row.status == "ok" for row in table)
        count = f"{tr('st_ok')} {good}  {tr('st_fail')} {failed}"
        self.put(0, 0, clip(f"Pingboard  {self.session.store.path}", cols - width(count) - 2),
                 self.attrs["header"])
        self.put(0, max(0, cols - width(count)), count, self.attrs["fail" if failed else "ok"])

        columns = self._columns(table, cols)
        self.put(1, 0, pad(self._cells(
            [tr("col_name"), tr("col_host"), tr("col_type"), tr("col_status"), tr("col_since"), tr("col_details")],
            columns), cols), self.attrs["title"])

        note, note_attr = self.message or self.session.problem, self.attrs["invalid"]
        if not note and self.selected < len(table):
            details = table[self.selected].details
            if width(details) > columns[-1]:  # cut in the table, so shown in full here
                note, note_attr = details, 0
        notes = textwrap.wrap(note, max(1, cols))[:3] or [""]
        self.page = max(1, rows - 3 - len(notes))
        self.top = max(0, min(self.top, len(table) - self.page))
        if self.selected < self.top:
            self.top = self.selected
        elif self.selected >= self.top + self.page:
            self.top = self.selected - self.page + 1
        for i, row in enumerate(table[self.top : self.top + self.page], self.top):
            y = 2 + i - self.top
            if row.status == "header":
                text = clip(row.name, cols)
            else:
                text = self._cells(
                    [row.name, row.host, row.kind, row.word, row.since, row.details], columns)
            attr = self.attrs.get(row.status, 0)
            if i == self.selected:
                self.put(y, 0, pad(clip(text, cols), cols), attr | curses.A_REVERSE)
            elif row.status in ("header", "off"):
                self.put(y, 0, text, attr)
            else:
                self.put(y, 0, text)
                start = sum(n + 2 for n in columns[:3] if n)
                self.put(y, start, clip(row.word, columns[3]), attr)
        if not table:
            self.put(2, 0, clip(tr("empty_hint"), cols))
        for y, text in enumerate(notes, rows - 1 - len(notes)):
            self.put(y, 0, text, note_attr)
        self.put(rows - 1, 0, clip(tr("footer"), cols), self.attrs["wait"])

    def _columns(self, table, cols):
        """Widths of name, host, check, status, time and details; 0 hides a column."""
        tr = self.session.tr
        table = [row for row in table if row.status not in ("header", "blank")]

        def widest(title, name):
            return max([width(tr(title))] + [width(getattr(row, name)) for row in table])

        kind, word = widest("col_type", "kind"), widest("col_status", "word")
        since = widest("col_since", "since")
        name = 0
        if any(row.name for row in table):
            name = min(widest("col_name", "name"), max(8, cols // 4))
        host = min(widest("col_host", "host"), max(8, cols // 4 if name else cols * 2 // 5))
        left = cols - (name + 2 if name else 0) - host - kind - word - 6
        if left < since + 2 + 10:
            since = 0
        else:
            left -= since + 2
        return [name, host, kind, word, since, max(0, left)]

    @staticmethod
    def _cells(cells, columns):
        return "  ".join(pad(clip(c, n), n) for c, n in zip(cells, columns) if n).rstrip()


# (text, background, ok, fail, invalid): for 256 colors, then for 8.
_PALETTES = {
    "light": ((16, 231, 28, 160, 94), (0, 7, 2, 1, 4)),
    "dark": ((252, 234, 78, 203, 179), (7, 0, 2, 1, 3)),
}


def _styler(screen):
    """Returns a function that applies a theme and gives its attributes."""
    colors = curses.has_colors()
    if colors:
        curses.start_color()

    def apply(theme):
        attrs = {
            "header": curses.A_BOLD, "title": curses.A_REVERSE, "wait": curses.A_DIM,
            "off": curses.A_DIM,
            "ok": 0, "fail": curses.A_BOLD, "invalid": curses.A_BOLD,
        }
        if not colors:
            return attrs
        if theme == "auto":  # the terminal's own colors
            text, back, good, bad, wrong = -1, -1, 2, 1, 3
            try:
                curses.use_default_colors()
            except curses.error:
                text, back = 7, 0
        else:
            text, back, good, bad, wrong = _PALETTES[theme][curses.COLORS < 256]
        for number, color in enumerate((text, good, bad, wrong), 1):
            curses.init_pair(number, color, back)
        # Everything without a color of its own takes the window's background.
        screen.bkgd(" ", 0 if theme == "auto" else curses.color_pair(1))
        for number, name in enumerate(("ok", "fail", "invalid"), 2):
            attrs[name] |= curses.color_pair(number)
        screen.clearok(True)  # repaint all, also where the text stays the same
        return attrs

    return apply


def _loop(screen, session):
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    screen.timeout(TICK_MS)
    ui = Tui(screen, session, _styler(screen))
    session.start()
    if autostart.should_ask(session.store.path):
        ui.ask_autostart()
    while ui.step():
        if session.reporter.beep.is_set():
            session.reporter.beep.clear()
            curses.beep()


def _use_utf8():
    """curses writes in the locale's encoding; Cyrillic needs UTF-8."""
    for name in ("", "C.UTF-8", "en_US.UTF-8"):
        try:
            locale.setlocale(locale.LC_CTYPE, name)
        except locale.Error:
            continue
        if sys.platform == "win32" or locale.nl_langinfo(locale.CODESET).upper() == "UTF-8":
            return


def run(session):
    _use_utf8()
    if getattr(sys, "frozen", False) and sys.platform == "darwin":
        # The curses library in the package looks where Homebrew keeps terminals.
        os.environ.setdefault("TERMINFO_DIRS", "/usr/share/terminfo")
    if hasattr(curses, "set_escdelay"):
        curses.set_escdelay(25)  # otherwise Esc is noticed a second late
    try:
        curses.wrapper(_loop, session)
    except KeyboardInterrupt:
        pass
    finally:
        session.stop()
