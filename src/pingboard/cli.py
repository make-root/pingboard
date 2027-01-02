"""Command line: chooses an interface or runs the checks once."""

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor

from pingboard import __version__, instance
from pingboard.checks import run_check
from pingboard.config import Store, create_example, default_path
from pingboard.engine import WORKERS
from pingboard.i18n import LANGS, Translator, pad, printable, width
from pingboard.session import Session


def _parser(tr):
    parser = argparse.ArgumentParser(prog="pingboard", description=tr("cli_about"))
    parser.add_argument("--config", metavar="FILE", help=tr("cli_config", path=default_path()))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help=tr("cli_once"))
    mode.add_argument("--gui", action="store_true", help=tr("cli_gui"))
    mode.add_argument("--tray", action="store_true", help=tr("cli_tray"))
    parser.add_argument("--lang", choices=LANGS, help=tr("cli_lang"))
    parser.add_argument(
        "--version", action="version", version=f"Pingboard {__version__}", help=tr("cli_version")
    )
    return parser


def once(store, tr):
    """Print the table in the order of the file. Returns the exit code."""
    doc = store.doc
    lines = [doc.lines[i] for i in doc.visible()]
    if not lines:
        print(tr("list_empty", path=store.path))
        return 0
    default = float(doc.settings["timeout"])
    targets = list(dict.fromkeys(check.target for check in doc.checks() if check.enabled))
    with ThreadPoolExecutor(WORKERS) as pool:
        found = pool.map(lambda t: run_check(t, t.timeout or default), targets)
        results = dict(zip(targets, found))

    head = [tr("col_name"), tr("col_host"), tr("col_type"), tr("col_status"), tr("col_details")]
    rows, code = [head], 0
    for line in lines:
        if line.kind == "check" and not line.check.enabled:
            rows.append([line.check.name, line.check.host, line.check.type_text, tr("st_off"), ""])
        elif line.kind == "check":
            result = results[line.check.target]
            status = tr("st_ok" if result.ok else "st_fail")
            rows.append([line.check.name, line.check.host, line.check.type_text, status, tr.result(result)])
            code = code or (0 if result.ok else 1)
        elif line.kind == "invalid":
            text = printable(" ".join(line.raw.split()))
            rows.append(["", text, "", tr("st_invalid"), tr.error(line.error)])
        else:
            rows.append(line.text)
    if any(line.kind == "invalid" for line in lines):
        code = 2
    table = [row for row in rows if isinstance(row, list)]
    if not any(row[0] for row in table[1:]):  # nothing has a name
        for row in table:
            del row[0]
    sizes = [max(width(cell) for cell in column) for column in zip(*table)][:-1] + [0]
    for row in rows:
        if isinstance(row, list):
            row = "  ".join(pad(cell, size) for cell, size in zip(row, sizes))
        print(row.rstrip())
    return code


def main(argv=None, gui=False):
    for stream in (sys.stdout, sys.stderr):
        if stream and hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # old Windows code pages
    args = _parser(Translator()).parse_args(argv)
    if args.config is None:
        try:
            create_example(default_path())
        except OSError as error:
            tr = Translator(args.lang)
            print(tr.file_error(default_path(), error, "write_error"), file=sys.stderr)
            return 2
    store = Store(args.config or default_path())
    tr = Translator(args.lang or store.doc.settings["lang"])
    if args.once:
        error = store.error
        if not error and not store.path.exists():
            error = FileNotFoundError()
        if error:
            print(tr.file_error(store.path, error), file=sys.stderr)
            return 2
        return once(store, tr)
    if gui or args.gui or args.tray:
        return window(store.path, args.lang, tr, args.tray)
    return console(store.path, args.lang, tr)


def console(path, lang, tr):
    try:
        import curses

        from pingboard import tui
    except ImportError:  # no windows-curses for this version of Python yet
        print(tr("cli_no_curses"), file=sys.stderr)
        return 2
    if not (sys.stdin and sys.stdin.isatty() and sys.stdout and sys.stdout.isatty()):
        print(tr("cli_no_terminal"), file=sys.stderr)
        return 2
    try:
        tui.run(Session(path, lang))
    except curses.error as error:
        print(tr("error", text=error), file=sys.stderr)
        return 2
    return 0


def window(path, lang, tr, hidden=False):
    try:
        import tkinter

        from pingboard import gui
    except ImportError:
        print(tr("cli_no_tk"), file=sys.stderr)
        return 2
    try:
        if instance.find(path, show=not hidden):
            return 0
        gui.run(Session(path, lang), hidden)
    except tkinter.TclError as error:  # no screen, as over ssh
        print(tr("cli_no_display", text=error), file=sys.stderr)
        return 2
    return 0


def main_gui():
    return main(gui=True)
