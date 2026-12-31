import pytest


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    """Tests never see the user's own config or language."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "home"))
    monkeypatch.setenv("LC_ALL", "en_US.UTF-8")
