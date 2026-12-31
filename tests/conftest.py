import os

import pytest


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    """Tests never see the user's own config or language."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("APPDATA", str(tmp_path / "home"))
    monkeypatch.setenv("LC_ALL", "en_US.UTF-8")


def pytest_terminal_summary(terminalreporter):
    """On GitHub, show the failures on the page of the run, not only in the log."""
    if not os.environ.get("GITHUB_ACTIONS"):
        return
    reports = terminalreporter.stats.get("failed", []) + terminalreporter.stats.get("error", [])
    if not reports:
        return
    # GitHub keeps ten notes per step, so the first one names every failure.
    notes = ["\n".join(report.nodeid for report in reports)]
    notes += [f"{report.nodeid}\n{report.longreprtext[-3000:]}" for report in reports[:9]]
    for note in notes:
        note = note.replace("%", "%25").replace("\r", "").replace("\n", "%0A")
        terminalreporter.write_line(f"::error::{note}")
