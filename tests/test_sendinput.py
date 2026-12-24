import pytest

from src.backends.sendinput import normalize_coordinate


def test_coordinate_center() -> None:
    assert normalize_coordinate(960, 0, 1920) == 32785


def test_negative_monitor_origin() -> None:
    assert normalize_coordinate(-960, -1920, 1920) == 32785


def test_coordinate_clamping() -> None:
    assert normalize_coordinate(-100, 0, 1920) == 0
    assert normalize_coordinate(3000, 0, 1920) == 65535


def test_invalid_screen_extent() -> None:
    with pytest.raises(ValueError):
        normalize_coordinate(100, 0, 0)


def test_sendinput_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.backends import winapi as api
    from src.backends.sendinput import send_native

    monkeypatch.setattr(api.user32, "SendInput", lambda *args: 0)

    with pytest.raises(OSError):
        send_native(api.Input())


def test_sendinput_success(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.backends import winapi as api
    from src.backends.sendinput import send_native

    monkeypatch.setattr(api.user32, "SendInput", lambda *args: 1)

    send_native(api.Input())
