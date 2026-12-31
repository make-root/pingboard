"""Starting with the system: the entries that each system has for it.

The state is read from the system itself, so nothing about it is in the config.
"""

import getpass
import os
import plistlib
import re
import shlex
import shutil
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

from pingboard.config import ConfigError, default_path

MODES = ("off", "window", "console")
TMUX = ("tmux", "-L", "pingboard")  # a server of its own, apart from the user's sessions
ATTACH = " ".join(TMUX + ("attach",))
LINGER = Path("/var/lib/systemd/linger")  # a file for each user who has it
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
# After the program is removed, the entry removes itself at the next login.
_MAC_START = 'program=$1; shift; if [ -x "$program" ]; then exec "$@"; else rm -f "$0"; fi'


def has_screen():
    return sys.platform in ("win32", "darwin") or bool(
        os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def has_gui():
    """Can the graphical interface work here?"""
    return has_screen() and bool(find_spec("tkinter") and find_spec("_tkinter"))


def get():
    """The mode that is set in the system now."""
    if sys.platform == "win32":
        text = _windows_value() or ""
    elif sys.platform == "darwin":
        text = _read(_agent())
    else:
        text = _read(_desktop_entry())
        if re.search(r"^(Hidden=true|X-GNOME-Autostart-enabled=false)", text, re.M):
            text = ""  # switched off in the settings of the desktop
        if not text and _unit_link().is_symlink():
            return "console"
    if not text:
        return "off"
    return "window" if "--tray" in text else "console"


def set(mode, config):
    """Raises ConfigError if the system cannot do it."""
    if mode == "window" and not has_gui():
        raise ConfigError("err_autostart_gui")
    try:
        if sys.platform == "win32":
            _set_windows(mode, config)
        elif sys.platform == "darwin":
            _set_mac(mode, config)
        else:
            _set_linux(mode, config)
    except (OSError, subprocess.SubprocessError) as error:
        raise ConfigError("err_autostart", text=error) from None


def should_ask(config):
    """Once for a user, and not for a list opened with --config."""
    return config == default_path() and not _asked().exists() and get() == "off"


def mark_asked():
    try:
        _asked().parent.mkdir(parents=True, exist_ok=True)
        _asked().touch()
    except OSError:
        pass  # will ask again


def _asked():
    return default_path().with_name("autostart-asked")


def command(mode, config):
    """How to start this very installation of the program."""
    name = "pingboard-gui" if mode == "window" else "pingboard"
    python = Path(sys.executable)
    if getattr(sys, "frozen", False):  # started through a link, as Homebrew makes it
        python = python.resolve()
    program = python.with_name(name + (".exe" if sys.platform == "win32" else ""))
    if program.exists():
        words = [str(program)]
    elif found := shutil.which(name):
        words = [found]
    else:
        words = [sys.executable, "-m", "pingboard"]
    if mode == "window":
        words.append("--tray")
    if config != default_path():
        words += ["--config", str(config)]
    return words


def _read(path):
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""


def _write(path, text, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)


# Linux: an entry of the desktop, or tmux started by systemd where there is no desktop.


def _config_home():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def _desktop_entry():
    return _config_home() / "autostart" / "pingboard.desktop"


def _unit():
    return _config_home() / "systemd" / "user" / "pingboard.service"


def _unit_link():
    return _unit().parent / "default.target.wants" / _unit().name


def _set_linux(mode, config):
    in_tmux = mode == "console" and not has_screen()
    if in_tmux:
        tmux = shutil.which("tmux")
        if not tmux:
            raise ConfigError("err_autostart_tmux")
        if not Path("/run/systemd/system").exists():
            raise ConfigError("err_autostart_systemd")
        # Without it the user's programs start at the login, not with the system.
        user = getpass.getuser()
        if not (LINGER / user).exists() and subprocess.run(
                ["loginctl", "enable-linger"], stdin=subprocess.DEVNULL,
                capture_output=True, timeout=20).returncode:
            raise ConfigError("err_autostart_linger", command=f"sudo loginctl enable-linger {user}")
    for path in (_desktop_entry(), _unit_link(), _unit()):
        path.unlink(missing_ok=True)
    if mode == "off":
        return
    words = command(mode, config)
    if not in_tmux:
        _write(_desktop_entry(), "\n".join((
            "[Desktop Entry]", "Type=Application", "Name=pingboard", "Icon=pingboard",
            f"Exec={' '.join(map(_desktop_quote, words))}",
            f"Terminal={'true' if mode == 'console' else 'false'}", "")))
        return
    lang = os.environ.get("LC_ALL") or os.environ.get("LANG")
    start = [tmux, *TMUX[1:], "new-session", "-d", "-s", "pingboard", shlex.join(words)]
    stop = [tmux, *TMUX[1:], "kill-server"]
    _write(_unit(), "\n".join((
        "[Unit]", "Description=pingboard in tmux", "", "[Service]", "Type=forking",
        *([f"Environment={_unit_quote('LANG=' + lang)}"] if lang else []),
        f"ExecStart={' '.join(map(_unit_quote, start))}",
        f"ExecStop={' '.join(map(_unit_quote, stop))}",
        "", "[Install]", "WantedBy=default.target", "")))
    _unit_link().parent.mkdir(parents=True, exist_ok=True)
    _unit_link().symlink_to(_unit())


def _desktop_quote(word):
    quoted = re.sub(r'(["`$\\])', r"\\\1", word).replace("\\", "\\\\").replace("%", "%%")
    return f'"{quoted}"'


def _unit_quote(word):
    quoted = re.sub(r'(["\\])', r"\\\1", word).replace("%", "%%").replace("$", "$$")
    return f'"{quoted}"'


# macOS: a launch agent; the console interface opens in Terminal.


def _agent():
    return Path.home() / "Library" / "LaunchAgents" / "local.pingboard.plist"


def _mac_script():
    return default_path().with_name("autostart.command")


def _set_mac(mode, config):
    for path in (_agent(), _mac_script()):
        path.unlink(missing_ok=True)
    if mode == "off":
        return
    words = command(mode, config)
    program = words[0]
    if mode == "console":
        _write(_mac_script(), f"#!/bin/sh\nexec {shlex.join(words)}\n", 0o755)
        words = ["/usr/bin/open", "-a", "Terminal", str(_mac_script())]
    _write(_agent(), plistlib.dumps({
        "Label": "local.pingboard",
        "ProgramArguments": ["/bin/sh", "-c", _MAC_START, str(_agent()), program, *words],
        "RunAtLoad": True,
        "AssociatedBundleIdentifiers": ["local.pingboard"],
        "ProcessType": "Interactive",
    }).decode())


# Windows: a value in the registry.


def _windows_value():
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return winreg.QueryValueEx(key, "pingboard")[0]
    except OSError:
        return None


def _set_windows(mode, config):
    import winreg

    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if mode == "off":
            try:
                winreg.DeleteValue(key, "pingboard")
            except FileNotFoundError:
                pass
        else:
            line = subprocess.list2cmdline(command(mode, config))
            winreg.SetValueEx(key, "pingboard", 0, winreg.REG_SZ, line)
