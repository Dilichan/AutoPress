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


def test_keyboard_release(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.backends import sendinput as backend
    from src.backends import winapi as api
    from src.core.events import KeyboardEvent

    sent: list[api.Input] = []
    monkeypatch.setattr(backend, "send_native", sent.append)

    device = backend.SendInputBackend()

    device.send(KeyboardEvent(
        time=0,
        vk=65,
        scan=30,
        pressed=True,
    ))

    device.release_all()

    assert len(sent) == 2
    assert sent[0].type == api.INPUT_KEYBOARD
    assert sent[0].data.keyboard.wScan == 30
    assert sent[0].data.keyboard.dwFlags == api.KEYEVENTF_SCANCODE
    assert sent[1].data.keyboard.dwFlags & api.KEYEVENTF_KEYUP

    device.release_all()
    assert len(sent) == 2


def test_mouse_release(monkeypatch: pytest.MonkeyPatch) -> None:
    from src.backends import sendinput as backend
    from src.backends import winapi as api
    from src.core.events import MouseButtonEvent

    sent: list[api.Input] = []
    monkeypatch.setattr(backend, "send_native", sent.append)
    monkeypatch.setattr(
        backend, "virtual_screen", lambda: (0, 0, 1920, 1080)
    )

    device = backend.SendInputBackend()

    device.send(MouseButtonEvent(
        time=0,
        x=100,
        y=200,
        button="left",
        pressed=True,
    ))

    device.release_all()

    assert len(sent) == 3
    assert sent[1].data.mouse.dwFlags == api.MOUSEEVENTF_LEFTDOWN
    assert sent[2].data.mouse.dwFlags == api.MOUSEEVENTF_LEFTUP


def test_release_continues_after_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.backends import sendinput as backend
    from src.backends import winapi as api
    from src.core.events import KeyboardEvent, MouseButtonEvent

    sent: list[api.Input] = []
    monkeypatch.setattr(backend, "send_native", sent.append)
    monkeypatch.setattr(
        backend, "virtual_screen", lambda: (0, 0, 1920, 1080)
    )

    device = backend.SendInputBackend()

    device.send(KeyboardEvent(
        time=0, vk=65, scan=30, pressed=True
    ))

    device.send(KeyboardEvent(
        time=0, vk=66, scan=48, pressed=True
    ))

    device.send(MouseButtonEvent(
        time=0, x=100, y=200,
        button="left", pressed=True
    ))

    sent.clear()

    def fail_one_key(event: api.Input) -> None:
        if (
            event.type == api.INPUT_KEYBOARD
            and event.data.keyboard.wScan == 48
        ):
            raise OSError("Simulated release failure")

        sent.append(event)

    monkeypatch.setattr(backend, "send_native", fail_one_key)

    with pytest.raises(ExceptionGroup):
        device.release_all()

    assert len(sent) == 2
    assert sent[0].data.keyboard.dwFlags & api.KEYEVENTF_KEYUP
    assert sent[1].data.mouse.dwFlags == api.MOUSEEVENTF_LEFTUP

    sent.clear()
    monkeypatch.setattr(backend, "send_native", sent.append)

    device.release_all()

    assert len(sent) == 1
    assert sent[0].data.keyboard.wScan == 48
    assert sent[0].data.keyboard.dwFlags & api.KEYEVENTF_KEYUP

    device.release_all()
    assert len(sent) == 1
