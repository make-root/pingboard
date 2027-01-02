"""Graphical interface (tkinter)."""

import bisect
import sys
import time
import tkinter as tk
from tkinter import filedialog, font, messagebox, ttk

from pingboard import autostart, forms, tray
from pingboard.config import FONT_SIZES, MAX_FONT, ConfigError, blank_line
from pingboard.instance import Instance
from pingboard.popups import Popups
from pingboard.session import EditError, follow
from pingboard.sound import FORMATS

TICK_MS = 250
POLL = 1.0  # seconds between looks at the file
NOTE_MS = 20000
TRAY_TRIES = 15  # at a login the tray may appear later than the program, seconds
COLUMNS = ("name", "host", "kind", "word", "since", "details")
HEADINGS = ("col_name", "col_host", "col_type", "col_status", "col_since", "col_details")
COLORS = {  # status: (on a light background, on a dark one)
    "ok": ("#1a7f37", "#4cc46a"),
    "fail": ("#c62828", "#ff7b72"),
    "invalid": ("#8a5a00", "#e3b341"),
    "wait": ("#6b6b6b", "#a0a0a0"),
    "off": ("#9a9a9a", "#707070"),
}
# Tk has no dark look of its own on Windows and Linux.
DARK = {"back": "#1f1f1f", "field": "#2b2b2b", "text": "#e6e6e6", "line": "#4d4d4d",
        "button": "#3a3a3a", "active": "#4a4a4a", "chosen": "#264059"}
ARROWS = {"g_up": "▲", "g_down": "▼"}  # words would make the toolbar too wide
END = 10**9  # "below the last row"


class Dialog:
    """A window with fields made from forms.Field."""

    def __init__(self, parent, tr, title, submit, fields, values, colors, on_close, play=None):
        self.tr, self.fields, self._submit, self._on_close = tr, fields, submit, on_close
        self._play = play
        # Replaced in the tests, because this window waits for a click.
        self.choose_file = lambda: filedialog.askopenfilename(
            parent=self.top, filetypes=[(tr("g_sounds"), FORMATS)])
        self.values = dict(values)
        self.top = tk.Toplevel(parent)
        self.top.title(tr(title))
        self.top.transient(parent)
        self.top.resizable(True, False)
        frame = ttk.Frame(self.top, padding=14)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)
        self.vars, self.rows = {}, {}
        self.note = tk.StringVar(self.top)
        self._colors, self._current, self._failed = colors, fields[0], False
        for i, field in enumerate(fields):
            self._add_field(frame, i, field)
        self._note = ttk.Label(frame, textvariable=self.note, wraplength=400, justify="left")
        self._note.grid(row=len(fields), column=0, columnspan=2, sticky="w", pady=(8, 0))
        buttons = ttk.Frame(frame)
        buttons.grid(row=len(fields) + 1, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text=tr("g_cancel"), command=self.close).pack(side="left", padx=6)
        ttk.Button(buttons, text=tr("g_save"), command=self.save, default="active").pack(side="left")
        self.top.bind("<Return>", lambda _: self.save())
        self.top.bind("<KP_Enter>", lambda _: self.save())
        self.top.bind("<Escape>", lambda _: self.close())
        self.top.protocol("WM_DELETE_WINDOW", self.close)
        self._show_fields()
        self._place(parent)
        self.rows[fields[0].key][1].focus_set()
        self.top.after_idle(self._grab)

    def _add_field(self, frame, row, field):
        label = ttk.Label(frame, text=self.tr(field.label))
        label.grid(row=row, column=0, sticky="w", padx=(0, 12), pady=3)
        value = self.values[field.key]
        var = self.vars[field.key] = tk.StringVar(self.top)
        if field.sound:
            box, place = self._sound_box(frame, field, var)
        elif field.choices:
            texts = [field.choice_text(choice, self.tr) for choice in field.choices]
            box = ttk.Combobox(frame, textvariable=var, values=texts, state="readonly")
            var.set(field.choice_text(value, self.tr))
            box.bind("<<ComboboxSelected>>", lambda _: self._show_fields())
        else:
            box = ttk.Entry(frame, textvariable=var, width=44)
            var.set(value)
            box.icursor("end")
        var.trace_add("write", lambda *_: self._on_input())
        if not field.sound:
            place = box
        place.grid(row=row, column=1, sticky="ew", pady=3)
        box.bind("<FocusIn>", lambda _: self._hint(field), add=True)
        self.rows[field.key] = (label, place)

    def _sound_box(self, frame, field, var):
        """A list that also takes a file name, and buttons to browse and to listen."""
        place = ttk.Frame(frame)
        texts = [field.choice_text(choice, self.tr) for choice in field.choices]
        box = ttk.Combobox(place, textvariable=var, values=texts)
        var.set(field.choice_text(self.values[field.key], self.tr))
        ttk.Button(place, text="▶", width=2, command=lambda: self.listen(field)).pack(side="right")
        ttk.Button(place, text="…", width=2, command=lambda: self.browse(field)).pack(
            side="right", padx=4)
        box.pack(side="left", fill="x", expand=True)
        return box, place

    def browse(self, field):
        path = self.choose_file()
        if path:
            self.vars[field.key].set(path)

    def listen(self, field):
        try:
            self._play(field.key, self.read()[field.key])
        except ConfigError as error:
            self._fail(self.tr.error(error))

    def _place(self, parent):
        self.top.update_idletasks()
        x = parent.winfo_rootx() + max(0, (parent.winfo_width() - self.top.winfo_reqwidth()) // 2)
        self.top.geometry(f"+{x}+{parent.winfo_rooty() + 40}")

    def _grab(self):
        try:
            self.top.grab_set()
        except tk.TclError:
            pass  # not on the screen yet or already closed

    def _hint(self, field):
        self._current = field
        if not self._failed:  # a mistake stays in view until something is changed
            self.note.set(self.tr(field.hint) if field.hint else "")
            self._note.configure(foreground=self._colors["wait"])

    def _on_input(self):
        self._failed = False
        self._hint(self._current)

    def _fail(self, text):
        self._failed = True
        self.note.set(text)
        self._note.configure(foreground=self._colors["fail"])

    def read(self):
        """Field values in the form that the config uses."""
        for field in self.fields:
            text = self.vars[field.key].get()
            if field.choices:
                texts = [field.choice_text(choice, self.tr) for choice in field.choices]
                if text in texts:
                    text = field.choices[texts.index(text)]
            self.values[field.key] = text
        return self.values

    def _show_fields(self):
        shown = forms.shown(self.fields, self.read())
        for field in self.fields:
            for widget in self.rows[field.key]:
                if field in shown:
                    widget.grid()
                else:
                    widget.grid_remove()

    def save(self):
        try:
            self._submit(self.read())
        except ConfigError as error:
            self._fail(self.tr.error(error))
        except EditError as error:
            if error.stale:  # the edited row may be gone, start again
                self.close()
                raise
            self._fail(str(error))
        else:
            self.close()

    def close(self):
        self._on_close()
        self.top.destroy()


class App:
    def __init__(self, root, session):
        self.root, self.session = root, session
        self.dialog = None
        self.message = ""
        self.stopped = False
        self.shown = []  # the rows as they are in the table now
        # Replaced in the tests, because these windows wait for a click.
        self.alert = lambda text: messagebox.showwarning("Pingboard", text, parent=root)
        self.ask = lambda title, text: messagebox.askyesno(title, text, parent=root)
        self.popups = Popups(root, self.raise_window)
        self.tray = None
        self._polled = time.monotonic()
        self._language = None
        self._theme = None
        self._dark = None
        self._size = None
        self._fitted = None  # what the size was found for
        self._aqua = root.tk.call("tk", "windowingsystem") == "aqua"
        self._light_style = ttk.Style(root).theme_use()
        self.colors = {}
        self._build()
        self.refresh()

    # Window

    def _build(self):
        root = self.root
        root.title(f"Pingboard: {self.session.store.path}")
        root.geometry("920x520")
        # Errors from buttons and keys end up here; show ours, not a traceback.
        root.report_callback_exception = self._on_exception
        root.protocol("WM_DELETE_WINDOW", self.close)

        bar = ttk.Frame(root, padding=(8, 8, 8, 4))
        bar.pack(fill="x")
        self.actions = {
            "g_add": self.add, "g_blank": self.add_blank, "g_header": self.add_header,
            "g_edit": self.change, "g_delete": self.delete,
            "g_up": lambda: self.shift(-1), "g_down": lambda: self.shift(1),
            "g_one": self.check_row, "g_off": self.toggle, "g_all": self.session.engine.check_now,
            "g_smaller": lambda: self.zoom(-1), "g_larger": lambda: self.zoom(1),
            "g_settings": self.settings,
        }
        self.buttons = {}
        for name in ("g_add", "g_blank", "g_header", "", "g_edit", "g_delete", "g_up", "g_down",
                     "", "g_all", "g_settings"):
            if name:
                self.buttons[name] = ttk.Button(bar, command=self.actions[name])
                if name in ARROWS:
                    self.buttons[name].configure(width=2)
                self.buttons[name].pack(side="left", padx=(0, 4))
            else:
                ttk.Separator(bar, orient="vertical").pack(side="left", fill="y", padx=(4, 8))

        foot = ttk.Frame(root, padding=(8, 4, 8, 8))
        foot.pack(fill="x", side="bottom")
        self.count = ttk.Label(foot)
        self.count.pack(side="right", anchor="n", padx=(12, 0))
        self.note = ttk.Label(foot, justify="left")
        self.note.pack(side="left", fill="x", expand=True)
        self.note.bind("<Configure>", lambda e: self.note.configure(wraplength=max(1, e.width)))

        body = ttk.Frame(root, padding=(8, 0))
        body.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(body, columns=COLUMNS, show="headings", selectmode="browse")
        scroll = ttk.Scrollbar(body, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        for column in COLUMNS:
            self.tree.column(column, stretch=column == "details", minwidth=40)
        usual = font.nametofont("TkDefaultFont")
        self._usual_size = usual.actual("size")
        # Tk forgets a font without a reference.
        self._font, self._bold, self._probe = usual.copy(), usual.copy(), usual.copy()
        self._bold.configure(weight="bold")
        self.tree.tag_configure("header", font=self._bold)
        self.menu = tk.Menu(root, tearoff=False)
        self._bind_keys()

    def _bind_keys(self):
        tree = self.tree
        tree.bind("<Double-1>", self._on_double_click)
        tree.bind("<Return>", lambda _: self.change())
        tree.bind("<Delete>", lambda _: self.delete())
        tree.bind("<BackSpace>", lambda _: self.delete())
        tree.bind("<space>", lambda _: self.check_row())
        tree.bind("<Insert>", lambda _: self.add())
        for key, step in (("<Alt-Up>", -1), ("<Alt-Down>", 1)):
            tree.bind(key, lambda _, step=step: (self.shift(step), "break")[1])
        tree.bind("<F4>", lambda _: self.toggle())
        self.root.bind("<F5>", lambda _: self.session.engine.check_now())
        for key, step in (("plus", 1), ("equal", 1), ("KP_Add", 1), ("minus", -1),
                          ("KP_Subtract", -1), ("Key-0", 0), ("KP_0", 0)):
            self.root.bind(f"<{'Command' if self._aqua else 'Control'}-{key}>",
                           lambda _, step=step: self.zoom(step))
        tree.bind("<<TreeviewSelect>>", lambda _: self._draw_note())
        tree.bind("<Button-3>", self._on_menu)
        if self._aqua:
            tree.bind("<Button-2>", self._on_menu)
            tree.bind("<Control-Button-1>", self._on_menu)
            create = self.root.tk.createcommand
            create("tk::mac::ShowPreferences", self.settings)
            create("tk::mac::ReopenApplication", self.raise_window)
            create("tk::mac::Quit", self.quit)
        else:
            for kind in ("TEntry", "TCombobox"):
                self.root.bind_class(kind, "<Control-KeyPress>", _cyrillic_shortcut, add=True)

    def _on_exception(self, kind, error, trace):
        if isinstance(error, EditError):
            self.refresh()
            self.alert(str(error))
        else:
            sys.excepthook(kind, error, trace)

    def _on_double_click(self, event):
        if self.tree.identify_region(event.x, event.y) == "cell":
            self.change()

    def _on_menu(self, event):
        row = self.tree.identify_row(event.y)
        if row:
            self.select(int(row))
        self._name_toggle()
        self.menu.tk_popup(event.x_root, event.y_root)
        return "break"

    def _name_toggle(self):
        row = self.selected
        check = self.shown[row].line.check if row is not None else None
        self.menu.entryconfigure(
            1, label=self.session.tr("g_on" if check and not check.enabled else "g_off"),
            state="normal" if check else "disabled")

    # Showing the list

    def tick(self):
        """Called again and again while the window is open."""
        # While a dialog is open the file is not re-read: rows must not shift.
        if not self.dialog and time.monotonic() - self._polled >= POLL:
            self.poll()
        self.refresh()
        if self.session.reporter.beep.is_set():
            self.session.reporter.beep.clear()
            self.root.bell()
        for popup in self.session.reporter.take_popups():
            self.popups.show(popup)
        if self.tray:
            self.tray.poll()  # may quit
        if not self.stopped:
            self.root.after(TICK_MS, self.tick)

    def add_tray(self):
        self.tray = tray.create(self.root, lambda: self.session.tr, {
            "tray_open": self.raise_window, "g_all": self.session.engine.check_now,
            "tray_quit": self.quit})
        self._draw_note()
        return bool(self.tray)

    def start_tray(self, hidden=False, tries=TRAY_TRIES):
        """Waits for a tray. A hidden window comes up if there is none."""
        if self.tray or self.stopped or self.add_tray():
            return
        if tray.missing():
            self.message = text = self.session.tr("no_tray")
            self.root.after(NOTE_MS, lambda: self._forget(text))
        elif tries:
            self.root.after(1000, lambda: self.start_tray(hidden, tries - 1))
            return
        if hidden:
            self.raise_window()

    def _forget(self, text):
        if self.message == text:
            self.message = ""

    def close(self):
        """The close button: the checks go on if there is a tray to come back from."""
        if self.dialog:
            self.dialog.top.lift()
        elif self.tray and self.tray.has_menu:  # otherwise there would be no way to quit
            self.root.withdraw()
        else:
            self.quit()

    def quit(self):
        self.stopped = True
        if self.tray:
            self.tray.close()
            self.tray = None
        self.root.destroy()

    def raise_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def poll(self):
        self._polled = time.monotonic()
        index = self.selected
        line = self.shown[index].line if index is not None else None
        if self.session.poll():
            self.message = self.session.tr("reloaded")
            self.refresh()
            if index is not None and self.shown:
                self.select(follow(self.shown, line, index))

    def refresh(self):
        """Change only what differs, so selection and scrolling stay."""
        self._apply_language()
        self._apply_theme()
        rows = self.session.rows()
        for i, row in enumerate(rows):
            if i >= len(self.shown):
                self.tree.insert("", "end", iid=str(i))
            elif self.shown[i] == row:
                continue
            values = [getattr(row, column) for column in COLUMNS]
            self.tree.item(str(i), values=values, tags=(row.status,))
        for i in range(len(rows), len(self.shown)):
            self.tree.delete(str(i))
        self.shown = rows
        self._apply_font()
        self._draw_note()

    def _draw_note(self):
        tr = self.session.tr
        good = sum(row.status == "ok" for row in self.shown)
        failed = sum(row.status == "fail" for row in self.shown)
        if self.tray:
            self.tray.update("fail" if failed else "ok" if good else "wait",
                             f"Pingboard: {tr('st_ok')} {good}, {tr('st_fail')} {failed}")
        self.count.configure(text=f"{tr('st_ok')} {good}   {tr('st_fail')} {failed}",
                             foreground=self.colors["fail" if failed else "ok"])
        note, color = self.session.problem or self.message, self.colors["invalid"]
        if not note:
            index = self.selected
            color = self.colors["wait"]
            if not self.shown:
                note = tr("g_empty")
            elif index is not None and index < len(self.shown):
                note = self.shown[index].details
        self.note.configure(text=note, foreground=color)

    def _apply_language(self):
        tr = self.session.tr
        if tr.lang == self._language:
            return
        self._language = tr.lang
        for name, button in self.buttons.items():
            button.configure(text=ARROWS.get(name) or tr(name))
        self.root.update_idletasks()
        self.root.minsize(self.buttons["g_add"].master.winfo_reqwidth(), 240)
        for column, key in zip(COLUMNS, HEADINGS):
            self.tree.heading(column, text=tr(key), anchor="w")
        self.menu.delete(0, "end")
        for name in ("g_one", "g_off", "", "g_edit", "g_delete", "g_up", "g_down", "",
                     "g_add", "g_blank", "g_header", "", "g_larger", "g_smaller"):
            if name:
                self.menu.add_command(label=tr(name), command=self.actions[name])
            else:
                self.menu.add_separator()

    def _apply_theme(self):
        """Follow the setting and, if it is "auto", the look of the system."""
        theme = self.session.theme
        if self._aqua and theme != self._theme:
            set_mac_appearance(self.root, theme)
        if theme != "auto":
            dark = theme == "dark"
        elif self._aqua:
            back = self.root.winfo_rgb("systemTextBackgroundColor")
            dark = sum(back) < 3 * 0x8000
        else:
            dark = windows_is_dark()
        self._theme = theme
        if dark == self._dark:
            return
        self._dark = dark
        if not self._aqua:
            self._restyle(dark)
        # The font belongs to the ttk theme, so it is set again.
        self._size = self._fitted = None
        self.colors = {name: pair[dark] for name, pair in COLORS.items()}
        for name, color in self.colors.items():
            self.tree.tag_configure(name, foreground=color)

    def _restyle(self, dark):
        style = ttk.Style(self.root)
        if not dark:
            style.theme_use(self._light_style)
            back, text = style.lookup("TFrame", "background"), "black"
            field, chosen = "white", "#3875d7"
        else:
            if "pingboard-dark" not in style.theme_names():
                style.theme_create("pingboard-dark", parent="clam")
            style.theme_use("pingboard-dark")
            back, text, field, chosen = DARK["back"], DARK["text"], DARK["field"], DARK["chosen"]
            style.configure(
                ".", background=back, foreground=text, fieldbackground=field,
                insertcolor=text, arrowcolor=text, troughcolor=back, bordercolor=DARK["line"],
                lightcolor=DARK["line"], darkcolor=DARK["line"],
                selectbackground=chosen, selectforeground="white",
            )
            for name in ("TButton", "Treeview.Heading", "TScrollbar", "TCombobox"):
                style.configure(name, background=DARK["button"])
                style.map(name, background=[("active", DARK["active"])])
            style.configure("TButton", padding=(8, 3), anchor="center")
            style.configure("Treeview", background=field)
            style.map("Treeview", background=[("selected", chosen)])
            style.map("TCombobox", fieldbackground=[("readonly", field)],
                      foreground=[("readonly", text)])
        self.root.configure(background=back)
        self.menu.configure(background=back, foreground=text,
                            activebackground=chosen, activeforeground="white")
        # The drop-down list of a combobox is not a ttk widget.
        for option, color in (("background", field), ("foreground", text),
                              ("selectBackground", chosen), ("selectForeground", "white")):
            self.root.option_add(f"*TCombobox*Listbox.{option}", color)

    def _apply_font(self):
        """Follow the setting and, if it is "fit", the size of the window."""
        value, refit = self.session.font_size, False
        if value != "fit":
            self._fitted = None
        if value == "auto":
            size = self._usual_size
        elif value != "fit":
            size = int(value)
        else:
            space = self.tree.winfo_width(), self.tree.winfo_height()
            state = space, self._language, [(row.name, row.host, row.kind, row.status == "off") for row in self.shown]
            size, refit = self._size or self._usual_size, state != self._fitted
            if refit and min(space) > 1:  # otherwise not on the screen yet
                self._fitted = state
                size = self._largest_size(*space)
        if size == self._size and not refit:
            return
        self._size = size
        for each in (self._font, self._bold):
            each.configure(size=size)
        style = ttk.Style(self.root)
        style.configure("Treeview", font=self._font, rowheight=_row_height(self._font))
        style.configure("Treeview.Heading", font=self._font)
        widths = self._widths(self._font)
        for column, width in widths.items():
            self.tree.column(column, width=width)
        rest = self.tree.winfo_width() - sum(widths.values())
        if rest > 40:
            self.tree.column("details", width=rest)

    def _largest_size(self, width, height):
        """The largest font with which all rows are in view."""
        def too_large(size):
            self._probe.configure(size=size)
            row = _row_height(self._probe)
            details = self._probe.measure("0" * 12)
            return ((len(self.shown) + 1) * row + 12 > height  # 1 for the headings
                    or sum(self._widths(self._probe).values()) + details > width)

        # Never smaller than usual: a long list is better scrolled than unreadable.
        sizes = range(self._usual_size + 1, MAX_FONT + 1)
        return self._usual_size + bisect.bisect(sizes, False, key=too_large)

    def _widths(self, used):
        """Widths of all columns but the last one, which takes the rest."""
        tr, widths = self.session.tr, {}
        size = used.actual("size")
        for column, key in list(zip(COLUMNS, HEADINGS))[:-1]:
            texts = [tr(key)] + [getattr(r, column) for r in self.shown if r.status != "header"]
            if column == "name":  # the bold titles of groups are here too
                texts += [r.name + "  " for r in self.shown if r.status == "header"]
            elif column == "word":
                texts = [tr(key)] + [tr(f"st_{x}") for x in ("ok", "fail", "wait")]
                texts += {r.word for r in self.shown if r.status == "off"}
                # A long text; when the font fits the window, only a real one takes space.
                if self.session.font_size != "fit" or any(r.status == "invalid" for r in self.shown):
                    texts.append(tr("st_invalid"))
            elif column == "since":
                texts = [tr(key), "00.00 00:00"]
            width = max(map(used.measure, set(texts))) + 24
            widths[column] = min(300 * size // self._usual_size, width)
        return widths

    # Selection

    @property
    def selected(self):
        chosen = self.tree.selection()
        return int(chosen[0]) if chosen else None

    def select(self, index):
        index = min(index, len(self.shown) - 1)
        if index >= 0:
            self.tree.selection_set(str(index))
            self.tree.focus(str(index))
            self.tree.see(str(index))

    # Actions

    def edit(self, change):
        """Change the file and show the result at once."""
        self.message = ""
        result = self.session.edit(change)
        self.refresh()
        return result

    def _insert(self, line):
        row = END if self.selected is None else self.selected
        self.select(self.edit(lambda doc: doc.insert_after(row, line)))

    def _open(self, title, submit, fields, values):
        if self.dialog:
            self.dialog.top.lift()
            return

        def closed():
            self.dialog = None

        self.dialog = Dialog(self.root, self.session.tr, title, submit, fields, values,
                             self.colors, closed, self.session.play)
        if self._aqua:
            set_mac_appearance(self.dialog.top, self._theme)

    def add(self):
        self._open("t_add", lambda v: self._insert(forms.check_from(v)),
                   forms.CHECK_FIELDS, forms.check_values())

    def add_blank(self):
        self._insert(blank_line())

    def add_header(self):
        self._open("t_header", lambda v: self._insert(forms.header_from(v)),
                   forms.HEADER_FIELDS, {"title": ""})

    def change(self):
        row = self.selected
        if row is None or self.shown[row].status == "blank":
            return
        line = self.shown[row].line

        def replace(new):
            self.edit(lambda doc: doc.replace(row, new))
            self.select(row)

        if line.kind == "check":
            self._open("t_edit", lambda v: replace(forms.check_from(v, line.text)),
                       forms.CHECK_FIELDS, forms.check_values(line.check))
        elif line.kind == "header":
            self._open("t_header", lambda v: replace(forms.header_from(v)),
                       forms.HEADER_FIELDS, {"title": line.text})
        else:
            self._open("t_raw", lambda v: replace(forms.raw_from(v)),
                       forms.RAW_FIELDS, {"raw": line.raw.strip()})

    def delete(self):
        row, tr = self.selected, self.session.tr
        if row is None or self.dialog:
            return
        name = self.shown[row].title or tr("blank_row")
        line = self.shown[row].line
        if self.ask(tr("t_delete"), f"{tr('t_delete')}\n\n{name}"):
            # The list goes on updating while the question is on the screen.
            if row < len(self.shown) and self.shown[row].line is line:
                self.edit(lambda doc: doc.delete(row))
                self.select(row)
            else:
                self.alert(tr("file_changed"))

    def shift(self, step):
        row = self.selected
        if row is not None and not self.dialog:
            self.select(self.edit(lambda doc: doc.move(row, step)))

    def zoom(self, step):
        """Next larger or smaller font, or the usual one if step is 0."""
        if self.dialog:
            return
        sizes = [int(size) for size in FONT_SIZES if size.isdigit()]
        if step > 0:
            size = next((s for s in sizes if s > self._size), self._size)
        elif step < 0:
            size = next((s for s in reversed(sizes) if s < self._size), self._size)
        else:
            size = "auto"
        self.edit(lambda doc: doc.set_settings({"font_size": str(size)}))

    def check_row(self):
        row = self.selected
        if row is not None and self.shown[row].line.check:
            self.session.engine.check_now(self.shown[row].line.check)

    def toggle(self):
        row = self.selected
        if row is not None and self.shown[row].line.check and not self.dialog:
            self.message = ""
            self.session.toggle(self.shown[row].line)
            self.refresh()

    def settings(self):
        self._open("t_settings",
                   self._save_settings, forms.SETTINGS_FIELDS, self.session.settings)

    def _save_settings(self, values):
        self.message = ""
        self.session.save_settings(forms.settings_from(values))
        self.refresh()

    def ask_autostart(self):
        """The question at the first start."""
        autostart.mark_asked()
        self._open("t_autostart", lambda v: autostart.set(v["autostart"], self.session.store.path),
                   (forms.AUTOSTART_FIELD,), {"autostart": "off"})


def _row_height(used):
    return used.metrics("linespace") + 8


def set_mac_appearance(window, theme):
    """theme: auto, light or dark."""
    call = window.tk.call
    try:
        call("wm", "attributes", window, "-appearance", theme)
    except tk.TclError:  # Tk 8.6
        name = {"light": "aqua", "dark": "darkaqua"}.get(theme, "auto")
        try:
            call("::tk::unsupported::MacWindowStyle", "appearance", window, name)
        except tk.TclError:
            pass  # too old to have themes


def windows_is_dark():
    if sys.platform != "win32":
        return False
    import winreg

    path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


def _cyrillic_shortcut(event):
    """Ctrl+C, V, X and A in a Cyrillic layout, which Tk does not know."""
    names = {"Cyrillic_es": "c", "Cyrillic_em": "v", "Cyrillic_che": "x", "Cyrillic_ef": "a"}
    key = names.get(event.keysym)
    if sys.platform == "win32" and not event.keysym.isascii() or event.keysym == "??":
        key = {67: "c", 86: "v", 88: "x", 65: "a"}.get(event.keycode)
    action = {"c": "<<Copy>>", "v": "<<Paste>>", "x": "<<Cut>>", "a": "<<SelectAll>>"}.get(key)
    if action:
        event.widget.event_generate(action)
        return "break"
    return None


def run(session, hidden=False):
    if sys.platform == "win32":  # otherwise Windows blurs the window on dense screens
        import ctypes

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk(className="pingboard")
    style = ttk.Style(root)
    if style.theme_use() == "default":  # plain X11 look on Linux
        style.theme_use("clam")
    app = App(root, session)
    here = Instance(session.store.path)
    session.start()
    if hidden:
        root.withdraw()
        app.start_tray(hidden=True)
    else:
        app.start_tray()
        if autostart.should_ask(session.store.path):
            root.after_idle(app.ask_autostart)

    def watch():
        """A second start of the program asks to show this window."""
        if here.show.is_set():
            here.show.clear()
            app.raise_window()
        root.after(TICK_MS, watch)

    watch()
    app.tick()
    if app.shown:
        app.select(0)
    app.tree.focus_set()
    try:
        root.mainloop()
    finally:
        here.close()
        session.stop()
