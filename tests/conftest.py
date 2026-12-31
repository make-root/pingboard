import pytest

from pingboard import autostart


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    """Tests never see the user's own config or language."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "home"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(autostart, "RUN_KEY", r"Software\pingboard-test")
    monkeypatch.setenv("LC_ALL", "en_US.UTF-8")
