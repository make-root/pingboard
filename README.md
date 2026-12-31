# pingboard

Watches network hosts with ping, HTTP/HTTPS, TCP port and DNS checks. It has a console interface
and a graphical one, in English, Russian and Ukrainian. Runs on Linux, macOS and Windows.

```
pingboard            # console interface
pingboard --gui      # window (or: pingboard-gui)
pingboard --once     # print a table and exit: 0 all OK, 1 failures, 2 config error
```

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
- Options: `name`, `interval`, `timeout`; for HTTP `path` and `expect` (`200,204` or `2xx`);
  for HTTPS `verify=no`.
- Settings: `@interval`, `@timeout`, `@lang auto|en|ru|uk`, `@theme auto|light|dark`,
  `@notify off|sound|system|all`, `@log on|off|FILE`.

## Building packages

See [packaging/README.md](packaging/README.md).

## License

GPL-3.0-or-later
