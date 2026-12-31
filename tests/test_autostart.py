"""Starting with the system, the tray picture and the second start of the window."""

import os
import plistlib
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from pingboard import autostart, cli, instance, tray
from pingboard.config import ConfigError, default_path

posix = pytest.mark.skipif(sys.platform == "win32", reason="links and rights of another kind")


@pytest.fixture
def linux(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(autostart, "find_spec", lambda name: True)
    monkeypatch.setenv("DISPLAY", ":0")
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)
    monkeypatch.setattr(autostart, "command", lambda mode, config: [
        "/opt/my $programs/ping\"board%", *(["--tray"] if mode == "window" else [])])


@posix
def test_linux_desktop(linux):
    entry = autostart._desktop_entry()
    assert autostart.get() == "off"
    for mode, terminal in (("window", "false"), ("console", "true")):
        autostart.set(mode, default_path())
        text = entry.read_text()
        assert autostart.get() == mode and f"Terminal={terminal}\n" in text
        # Escaped twice: for the command line and for the value of a key.
        assert 'Exec="/opt/my \\\\$programs/ping\\\\"board%%"' in text
    entry.write_text(entry.read_text() + "X-GNOME-Autostart-enabled=false\n")
    assert autostart.get() == "off"
    autostart.set("off", default_path())
    assert not entry.exists()


@posix
def test_linux_without_a_desktop(linux, monkeypatch, tmp_path):
    monkeypatch.delenv("DISPLAY")
    monkeypatch.setenv("LC_ALL", "uk_UA.UTF-8")
    calls, found, codes = [], {}, [1, 0]
    monkeypatch.setattr(autostart, "LINGER", tmp_path / "linger")
    monkeypatch.setattr(shutil, "which", found.get)
    monkeypatch.setattr(subprocess, "run", lambda words, **_: calls.append(words) or
                        SimpleNamespace(returncode=codes.pop(0)))
    with pytest.raises(ConfigError) as error:
        autostart.set("window", default_path())
    assert error.value.key == "err_autostart_gui"
    with pytest.raises(ConfigError) as error:
        autostart.set("console", default_path())
    assert error.value.key == "err_autostart_tmux"
    found["tmux"] = "/usr/bin/tmux"
    exists = Path.exists
    monkeypatch.setattr(Path, "exists", lambda p: p == Path("/run/systemd/system") or exists(p))
    with pytest.raises(ConfigError) as error:  # not allowed
        autostart.set("console", default_path())
    assert "sudo loginctl enable-linger" in error.value.params["command"]
    assert autostart.get() == "off"
    autostart.set("console", default_path())
    unit = autostart._unit().read_text()
    assert autostart.get() == "console" and calls == [["loginctl", "enable-linger"]] * 2
    assert autostart._unit_link().resolve() == autostart._unit().resolve()
    assert 'Environment="LANG=uk_UA.UTF-8"' in unit
    assert ('ExecStart="/usr/bin/tmux" "-L" "pingboard" "new-session" "-d" "-s" "pingboard" '
            '"\'/opt/my $$programs/ping\\"board%%\'"') in unit
    autostart.set("off", default_path())
    assert autostart.get() == "off" and not autostart._unit().exists()


@posix
def test_mac(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(autostart, "has_gui", lambda: True)
    program = tmp_path / "ping board"
    program.write_text(f'#!/bin/sh\necho "$@" > "{tmp_path}/started"\n')
    program.chmod(0o755)
    monkeypatch.setattr(autostart, "command", lambda mode, config: [str(program), "--tray"])
    autostart.set("window", default_path())
    agent = autostart._agent()
    words = plistlib.loads(agent.read_bytes())["ProgramArguments"]
    assert autostart.get() == "window"
    subprocess.run(words, check=True, timeout=10)
    assert (tmp_path / "started").read_text() == "--tray\n" and agent.exists()
    program.unlink()  # the program is removed: so is the entry, at the next login
    subprocess.run(words, check=True, timeout=10)
    assert not agent.exists() and autostart.get() == "off"
    monkeypatch.setattr(autostart, "command", lambda mode, config: [str(program)])
    autostart.set("console", default_path())
    assert autostart.get() == "console"
    script = autostart._mac_script()
    assert os.access(script, os.X_OK) and f"exec '{program}'" in script.read_text()
    autostart.set("off", default_path())
    assert not script.exists() and not agent.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="the registry")
def test_windows(monkeypatch):
    monkeypatch.setattr(autostart, "has_gui", lambda: True)
    for mode in ("window", "console", "off"):
        autostart.set(mode, default_path())
        assert autostart.get() == mode
    autostart.set("off", default_path())


def test_command(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "executable", str(tmp_path / "python"))
    monkeypatch.setattr(shutil, "which", lambda name: None)
    python = [str(tmp_path / "python"), "-m", "pingboard"]
    assert autostart.command("console", default_path()) == python
    assert autostart.command("window", tmp_path / "my.conf") == python + [
        "--tray", "--config", str(tmp_path / "my.conf")]
    end = ".exe" if sys.platform == "win32" else ""
    for name in ("pingboard", "pingboard-gui"):
        (tmp_path / (name + end)).touch()
    assert autostart.command("window", default_path()) == [
        str(tmp_path / f"pingboard-gui{end}"), "--tray"]


def test_asked_once(tmp_path):
    assert not autostart.should_ask(tmp_path / "other.conf")
    assert autostart.should_ask(default_path())
    autostart.mark_asked()
    assert not autostart.should_ask(default_path())


def test_second_start_shows_the_first_window(tmp_path, monkeypatch):
    config = tmp_path / "p.conf"
    assert not instance.find(config)
    first = instance.Instance(config)
    try:
        assert instance.find(config, show=False) and not first.show.is_set()
        assert cli.main(["--gui", "--config", str(config)]) == 0  # no second window
        assert first.show.wait(5)
        assert not instance.find(tmp_path / "other.conf")
        file = instance._file(config)
        port = file.read_text().split()[0]
        file.write_text(f"{port} wrong")
        first.show.clear()
        assert not instance.find(config) and not first.show.is_set()
        file.write_text(f"{port} {first._token}")
    finally:
        first.close()
    assert not instance.find(config) and not instance._file(config).exists()


@pytest.mark.parametrize("state", tray.COLORS)
def test_picture(state):
    data = tray.picture(state, 18)
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", data[16:24]) == (18, 18)
    size = struct.unpack(">I", data[33:37])[0]
    pixels = zlib.decompress(data[41 : 41 + size])
    middle = pixels[9 * (1 + 18 * 4) + 1 + 9 * 4 :][:4]
    assert middle == bytes((255, 255, 255) if state == "fail" else tray.COLORS[state]) + b"\xff"
    assert pixels[4] == 0  # the corner is transparent
