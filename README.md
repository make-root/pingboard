# Pingboard

Watches network hosts with ping, HTTP/HTTPS, TCP port and DNS checks. It has a console interface
and a graphical one, in English, Russian and Ukrainian. Runs on Linux, macOS and Windows.

```
pingboard            # console interface
pingboard --gui      # window (or: pingboard-gui)
pingboard --tray     # window hidden in the tray
pingboard --once     # print a table and exit: 0 all OK, 1 failures, 2 config error
```

## Install

From a package repository:

- macOS, [Homebrew](https://github.com/make-root/homebrew-pingboard):
  `brew install --cask make-root/pingboard/pingboard`
  Up to 1.2 it was a formula. To change over, first run
  `brew uninstall --formula pingboard; rm -rf /Applications/pingboard.app`
- Arch Linux, [AUR](https://aur.archlinux.org/packages/pingboard):
  `git clone https://aur.archlinux.org/pingboard.git && cd pingboard && makepkg -si`

Or download a file from the [releases page](https://github.com/make-root/pingboard/releases):

| System | Install |
|---|---|
| Debian 13+, Ubuntu 24.04+ | `sudo apt install ./pingboard_*_all.deb` |
| Fedora | `sudo dnf install ./pingboard-*.noarch.rpm` |
| Arch Linux | `sudo pacman -U pingboard-*-any.pkg.tar.zst` |
| macOS | open the `.pkg`: `arm64` for Apple silicon, `x86_64` for Intel |
| Windows | unpack `pingboard-windows.zip`; `pingboard.exe` is the console program, `pingboard-gui.exe` the window |

From source, with Python 3.12 or newer:

```
python3 -m venv venv
venv/bin/pip install git+https://github.com/make-root/pingboard
venv/bin/pingboard
```

On Windows the programs are in `venv\Scripts`. The window needs tkinter, which some systems package
separately (`python3-tk`, `python3-tkinter`, `python-tk`).

The macOS and Windows files are not signed, so the system warns at the first start. On macOS, allow
the file in System Settings, Privacy & Security.

## Config

`~/.config/pingboard/pingboard.conf` (on Windows `%APPDATA%\pingboard\pingboard.conf`), or
`--config FILE`. One line is one row on the screen, and a blank line stays blank. Both interfaces
edit the same file.

```
@interval 30
[Local network]
192.168.1.1   ping
nas.local     port:22   name="NAS SSH" interval=60

[Internet]
example.com   https     path=/health expect=200
example.com   dns
```

- Checks: `ping`, `http[:PORT]`, `https[:PORT]`, `port:PORT`, `dns`.
- Options: `name`, `interval`, `timeout`, `sound_down`, `sound_up`, `enabled=no` (stays in the list, but is
  not checked); for HTTP `path` and `expect` (`200,204` or `2xx`);
  for HTTPS `verify=no`.
- Settings: `@interval`, `@timeout`, `@lang auto|en|ru|uk`, `@theme auto|light|dark`,
  `@font_size auto|fit|6…96`,
  `@notify`, `@sound_down`, `@sound_up`, `@log on|off|FILE`, `@awake off|system|screen`.

An outside change of the file is picked up by itself. A line with a mistake stays in the list and is
marked. Status changes go to `pingboard.log` next to the config.

## Start with the system

At the first start Pingboard asks whether to start with the system, and which version. Later this is
"Start with the system" in the settings. It is set for the current user and is not in the config file.

| System | Graphical version | Console version |
|---|---|---|
| Linux with a desktop | opens hidden in the tray | opens in a terminal window |
| Linux without a desktop | not available | runs in `tmux` from the start of the system |
| macOS | hidden in the menu bar | opens in Terminal |
| Windows | hidden in the tray | opens in a console window |

Without a desktop this needs `tmux` and systemd, and on some servers once
`sudo loginctl enable-linger USER`; Pingboard tells so. `tmux -L pingboard attach` shows the list, and
`Ctrl`+`B`, then `D` leaves it running.

## Tray

The icon is green when all is well and red with a white bar after a failure. Its menu opens the window,
checks everything now or quits. The close button of the window hides it in the tray, and the checks go
on; without a tray it quits. Starting Pingboard again shows the window that is already running.

On Linux the icon needs `pystray` (`python3-pystray`, `python-pystray`); without it Pingboard says so at
the start. GNOME shows such icons only with the AppIndicator extension, which Ubuntu has and Fedora and
Debian do not. In the old trays without a menu the close button quits.

## Reading from a distance

`@font_size` sets the font of the list in the window:

| Value | Meaning |
|---|---|
| `auto` | the usual size (the default) |
| `fit` | the largest size with which all rows are in view; follows the window and the list |
| `6` to `96` | this size |

For a screen on the wall choose "fit the window" in the settings and maximize the window. The menu
of the right mouse button and the keys below change the size step by step. In the console interface
the size of the font is a setting of the terminal.

## Keeping awake

`@awake`, or "Keep awake" in the settings, works while Pingboard is running, also hidden in the tray:

| Value | Meaning |
|---|---|
| `off` | the computer sleeps as usual (the default) |
| `system` | the computer does not fall asleep; the screen may turn off |
| `screen` | the screen stays on too, without a screen saver or an automatic lock |

You can still put the computer to sleep yourself, and closing the lid of a laptop does it as before.
On Linux this works with GNOME, KDE, Xfce, MATE and others through their own services, on any X11 desktop,
and through systemd; if nothing answers, Pingboard says so.

## Notifications

`@notify` chooses what happens when a host goes down or comes back:

| Value | Meaning |
|---|---|
| `off` | nothing |
| `sound` | a sound |
| `popup` | a pop-up: a small window in the corner of the screen, or a box in the console |
| `system` | a message of the system |
| `sound,popup` or `sound,system` | both |
| `all` | all three |

`@sound_down` and `@sound_up` choose the sounds, and `sound_down=` and `sound_up=` in a row replace
them for that row. The value is one of:

- `off`, or `beep` for the system sound (the default);
- a built-in sound: `alarm`, `drop`, `buzz`, `chime`, `rise`, `ping`;
- a file. A relative name is looked up next to the config. WAV works everywhere, and it is the only
  format on Windows; macOS also plays AIFF, MP3 and M4A. On Linux a player is needed: `pw-play`,
  `paplay`, `aplay` or `ffplay`.

```
@notify sound,popup
@sound_down alarm
@sound_up chime
nas.local  port:22  sound_down="/home/me/sounds/red alert.wav"
```

In the edit form and in the settings a sound can be listened to: the `▶` button, or `F2` in the console.

## Keys

| Console | Window | Action |
|---|---|---|
| `a` | `Insert` | add a check below |
| `b`, `h` | buttons | add a blank line, a group header |
| `Enter` or `e` | `Enter`, double click | edit the row |
| `d` or `Delete` | `Delete`, `Backspace` | delete the row |
| `K`, `J` | `Alt`+`Up`, `Alt`+`Down` | move the row up, down |
| `o` | `F4`, right click | switch the row off or on: it stays in the list, but is not checked |
| `r` | `F5` | check everything now |
| `Space` | `Space` | check this row now |
| `s` | button | settings: interval, language, theme, font size, notifications, log, keep awake, start with the system |
| | `Ctrl` or `Command` with `+`, `-`, `0` | larger, smaller, usual font |
| `Esc` | click | close a pop-up |
| `?`, `q` | | help, quit |

## Good to know

- An HTTP check does not follow redirects: 2xx and 3xx are OK unless `expect` says otherwise. A bad
  certificate is a failure unless `verify=no`.
- `ping` is the system command, so no administrator rights are needed. Some hosts do not answer it;
  use `port` or `https` for them.
- DNS checks use the system resolver: a name gives its addresses, an address gives its name.
- The console interface on Windows does not work with Python 3.15 until `windows-curses` supports it.

## Building packages

See [packaging/README.md](packaging/README.md).

## License

GPL-3.0-or-later
