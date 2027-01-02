import os

import pytest

from pingboard.config import (
    EXAMPLE, Check, ConfigError, Document, FileChanged, Store, blank_line,
    check_line, header_line, make_check, parse_line,
)

SAMPLE = """\
# comment

@interval 10   # seconds
@timeout 2
[Local network]
192.168.1.1     ping

nas.local   port:22   name="NAS \\"SSH\\"" interval=60  # disk
   # indented comment
bad line here
example.com https:8443 path=/health expect=200,3xx verify=no timeout=1.5
::1 ping

8.8.8.8 dns
"""


def shown(doc):
    return [doc.lines[i].raw.split("  ")[0].strip() for i in doc.visible()]


def test_round_trip_keeps_every_line():
    assert Document.parse(SAMPLE).to_text() == SAMPLE
    odd = "a ping\n\n\x0cb ping\u2028\n  \t\n@nope 1\n"
    assert Document.parse(odd).to_text() == odd


def test_parse_all_fields():
    checks = Document.parse(SAMPLE).checks()
    assert checks == [
        Check("192.168.1.1", "ping"),
        Check("nas.local", "port", 22, name='NAS "SSH"', interval=60),
        Check("example.com", "https", 8443, path="/health", expect="200,3xx",
              verify=False, timeout=1.5),
        Check("::1", "ping"),
        Check("8.8.8.8", "dns"),
    ]
    for check in checks:
        assert parse_line(check.to_text()).check == check


def test_settings():
    settings = Document.parse(SAMPLE).settings
    assert (settings["interval"], settings["timeout"], settings["lang"]) == ("10", "2", "auto")


def test_sounds():
    doc = Document.parse('@sound_down my sounds/a b.wav  # c\n@sound_up  # c\n'
                         'a ping sound_down="C:\\\\new\\\\x y.wav" sound_up=chime\n')
    assert doc.settings["sound_down"] == "my sounds/a b.wav"
    assert doc.lines[1].error.key == "err_sound"
    check = doc.lines[2].check
    assert (check.sound_down, check.sound_up) == ("C:\\new\\x y.wav", "chime")
    assert parse_line(check.to_text()).check == check
    assert check.target == make_check("a", "ping")
    with pytest.raises(ConfigError):
        doc.set_settings({"sound_up": "bad #name.wav"})


def test_blank_lines_above_settings_are_hidden_and_others_shown():
    kinds = lambda text: [d.lines[i].kind for d in [Document.parse(text)] for i in d.visible()]
    assert kinds(SAMPLE) == ["header", "check", "blank", "check", "invalid", "check",
                             "check", "blank", "check"]
    assert kinds("\n@interval 5\n\na ping\n") == ["blank", "check"]
    assert kinds("\na ping\n\n@interval 5\n\n") == ["blank", "check", "blank", "blank"]


@pytest.mark.parametrize("text,key", [
    ("host", "err_need_kind"),
    ("host telnet", "err_kind"),
    ("host port", "err_need_port"),
    ("host port:", "err_port"),
    ("host port:0", "err_port"),
    ("host port:65536", "err_port"),
    ("host port:٣", "err_port"),
    ("host ping:5", "err_no_port"),
    ("host:80 http", "err_host_port"),
    ("https://host https", "err_url"),
    ("-rf ping", "err_host"),
    ("host ping path=/", "err_option"),
    ("host http verify=no", "err_option"),
    ("host ping kind=dns", "err_option"),
    ("host ping extra", "err_option"),
    ("host https verify=maybe", "err_yes_no"),
    ("host ping enabled=off", "err_yes_no"),
    ("host http expect=20", "err_expect"),
    ("host http path=x", "err_path"),
    ("host ping interval=0", "err_interval"),
    ("host ping interval=nan", "err_interval"),
    ("host ping timeout=abc", "err_timeout"),
    ('host ping name="abc', "err_quote"),
    ("@intervall 5", "err_setting"),
    ("@interval", "err_interval"),
    ("@lang de", "err_choice"),
    ("@notify loud", "err_choice"),
    ("@theme blue", "err_choice"),
    ("@font_size 5", "err_font"),
    ("@font_size big", "err_font"),
])
def test_mistakes_are_kept_and_explained(text, key):
    line = parse_line(text)
    assert (line.kind, line.raw, line.error.key) == ("invalid", text, key)


def test_name_cannot_break_the_file():
    check = make_check("h", "ping", name='a\nb "c" \\ #d\x1b')
    line = parse_line(check.to_text())
    assert line.check == check and check.name == 'a b "c" \\ #d'


def test_edits():
    doc = Document.parse("# top\n@interval 5\na ping\n# note\n\nb ping\n")
    assert doc.insert_after(0, check_line(make_check("c", "dns"))) == 1
    assert doc.insert_after(-1, header_line(" My   hosts ")) == 0
    assert shown(doc) == ["[My hosts]", "a ping", "c", "", "b ping"]
    assert doc.move(4, -1) == 3
    assert doc.move(4, 1) == 4 and doc.move(0, -1) == 0
    doc.replace(1, check_line(make_check("z", "ping"), "# why"))
    doc.delete(2)
    assert doc.to_text() == "# top\n@interval 5\n[My hosts]\nz  ping  # why\n# note\nb ping\n\n"


def test_blank_can_be_added_anywhere():
    doc = Document.parse("@interval 5\na ping\n")
    assert doc.insert_after(-1, blank_line()) == 0
    assert doc.insert_after(1, blank_line()) == 2
    assert shown(doc) == ["", "a ping", ""]
    empty = Document()
    assert empty.insert_after(-1, blank_line()) == 0


def test_set_settings():
    doc = Document.parse("# c\n@interval 5  # s\na ping\n")
    doc.set_settings({"interval": "7", "lang": "uk", "notify": "all"})
    assert doc.to_text() == "# c\n@interval 7  # s\n@lang uk\na ping\n"
    with pytest.raises(ConfigError):
        doc.set_settings({"lang": "ru", "timeout": "-1"})
    assert doc.settings["lang"] == "uk"


def add(host):
    return lambda doc: doc.insert_after(99, check_line(make_check(host, "ping")))


def test_store_keeps_line_endings_and_bom(tmp_path):
    path = tmp_path / "a.conf"
    path.write_bytes(b"\xef\xbb\xbfa ping\r\n\r\n")
    Store(path).edit(add("b"))
    assert path.read_bytes() == b"\xef\xbb\xbfa ping\r\n\r\nb  ping\r\n"


def test_store_does_not_overwrite_outside_change(tmp_path):
    path = tmp_path / "a.conf"
    path.write_text("a ping\n")
    store = Store(path)
    assert not store.poll()
    path.write_text("a ping\nother ping\n")
    with pytest.raises(FileChanged):
        store.edit(add("b"))
    assert path.read_text() == "a ping\nother ping\n"
    assert len(store.doc.checks()) == 2  # already reloaded
    store.edit(add("b"))
    assert path.read_text() == "a ping\nother ping\nb  ping\n"
    assert not store.poll()  # own change is not an outside one


def test_change_with_the_same_time_and_size_is_noticed(tmp_path):
    path = tmp_path / "a.conf"
    path.write_text("a ping\n")
    store, info = Store(path), path.stat()
    path.write_text("b ping\n")
    os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
    with pytest.raises(FileChanged):
        store.edit(add("c"))
    assert path.read_text() == "b ping\n"


def test_store_missing_file_is_created_on_first_edit(tmp_path):
    store = Store(tmp_path / "new" / "a.conf")
    assert store.error is None and store.doc.lines == []
    store.edit(add("b"))
    assert store.path.read_text() == "b  ping\n"


def test_store_unreadable_file_is_left_alone(tmp_path):
    path = tmp_path / "a.conf"
    path.write_text("a ping\n")
    store = Store(path)
    path.write_bytes(b"\xff\xfe\x00")
    assert store.poll() and isinstance(store.error, UnicodeDecodeError)
    assert len(store.doc.checks()) == 1  # the last good list stays
    with pytest.raises(UnicodeDecodeError):
        store.edit(add("b"))
    assert path.read_bytes() == b"\xff\xfe\x00"
    path.unlink()
    assert store.poll() and isinstance(store.error, FileNotFoundError)
    assert len(store.doc.checks()) == 1


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions and links")
def test_store_keeps_link_and_mode(tmp_path):
    real = tmp_path / "real.conf"
    real.write_text("a ping\n")
    real.chmod(0o600)
    link = tmp_path / "link.conf"
    link.symlink_to(real)
    Store(link).edit(add("b"))
    assert link.is_symlink() and real.stat().st_mode & 0o777 == 0o600
    assert "b  ping" in real.read_text()


def test_failed_write_changes_nothing(tmp_path, monkeypatch):
    path = tmp_path / "a.conf"
    path.write_text("a ping\n")
    store = Store(path)

    def fail(*_):
        raise PermissionError(13, "denied")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(PermissionError):
        store.edit(add("b"))
    assert len(store.doc.checks()) == 1
    assert [p.name for p in tmp_path.iterdir()] == ["a.conf"]


def test_example_is_valid():
    doc = Document.parse(EXAMPLE)
    assert [doc.lines[i].kind for i in doc.visible()] == ["header", "check", "check"]
