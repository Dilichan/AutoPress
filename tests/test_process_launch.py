import pytest

from src.updates.process_launch import independent_environment


def test_independent_environment(monkeypatch):
    monkeypatch.setenv("_PYI_APPLICATION_HOME_DIR", "old")
    monkeypatch.setenv("_PYI_PARENT_PROCESS_LEVEL", "1")
    monkeypatch.setenv("PYTHONPATH", "old")
    monkeypatch.setenv("PYTHONHOME", "old")
    monkeypatch.setenv("_MEIPASS2", "old")

    environment = independent_environment()

    assert environment["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
    assert "_PYI_APPLICATION_HOME_DIR" not in environment
    assert "_PYI_PARENT_PROCESS_LEVEL" not in environment
    assert "PYTHONPATH" not in environment
    assert "PYTHONHOME" not in environment
    assert "_MEIPASS2" not in environment


@pytest.mark.parametrize("value", ["0", "1", "invalid"])
def test_reset_environment_override(monkeypatch, value):
    monkeypatch.setenv("PYINSTALLER_RESET_ENVIRONMENT", value)

    assert independent_environment()["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
