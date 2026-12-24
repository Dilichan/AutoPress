from src.backends import winapi as api
from src.backends.hooks import decode_keyboard, decode_mouse
from src.core.events import MouseButtonEvent, MouseMoveEvent, MouseWheelEvent


def test_keyboard_decode() -> None:
    data = api.KeyboardHookData()
    data.vkCode = 65
    data.scanCode = 30

    event = decode_keyboard(api.WM_KEYDOWN, data)

    assert event is not None
    assert event.vk == 65
    assert event.scan == 30
    assert event.pressed


def test_keyboard_release_decode() -> None:
    data = api.KeyboardHookData()
    data.vkCode = 65
    data.scanCode = 30

    event = decode_keyboard(api.WM_KEYUP, data)

    assert event is not None
    assert not event.pressed


def test_injected_keyboard_ignored() -> None:
    data = api.KeyboardHookData()
    data.flags = api.LLKHF_INJECTED

    assert decode_keyboard(api.WM_KEYDOWN, data) is None


def test_mouse_move_decode() -> None:
    data = api.MouseHookData()
    data.pt.x = -100
    data.pt.y = 200

    event = decode_mouse(api.WM_MOUSEMOVE, data)

    assert isinstance(event, MouseMoveEvent)
    assert event.x == -100
    assert event.y == 200


def test_mouse_button_decode() -> None:
    data = api.MouseHookData()

    event = decode_mouse(api.WM_LBUTTONDOWN, data)

    assert isinstance(event, MouseButtonEvent)
    assert event.button == "left"
    assert event.pressed


def test_mouse_wheel_decode() -> None:
    data = api.MouseHookData()
    data.mouseData = (-120 & 0xFFFF) << 16

    event = decode_mouse(api.WM_MOUSEWHEEL, data)

    assert isinstance(event, MouseWheelEvent)
    assert event.delta == -120


def test_injected_mouse_ignored() -> None:
    data = api.MouseHookData()
    data.flags = api.LLMHF_INJECTED

    assert decode_mouse(api.WM_MOUSEMOVE, data) is None
