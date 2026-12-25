import ctypes

from src.backends import winapi as api
from src.core.events import (
    InputEvent,
    KeyboardEvent,
    MouseButtonEvent,
    MouseMoveEvent,
    MouseWheelEvent,
)


def decode_keyboard(
    message: int,
    data: api.KeyboardHookData,
) -> KeyboardEvent | None:
    if data.flags & api.LLKHF_INJECTED:
        return None

    if message not in (
        api.WM_KEYDOWN,
        api.WM_KEYUP,
        api.WM_SYSKEYDOWN,
        api.WM_SYSKEYUP,
    ):
        return None

    return KeyboardEvent(
        time=0,
        vk=data.vkCode,
        scan=data.scanCode,
        extended=bool(data.flags & api.LLKHF_EXTENDED),
        pressed=message
        in (
            api.WM_KEYDOWN,
            api.WM_SYSKEYDOWN,
        ),
    )


def decode_mouse(
    message: int,
    data: api.MouseHookData,
) -> InputEvent | None:
    if data.flags & api.LLMHF_INJECTED:
        return None

    x = data.pt.x
    y = data.pt.y

    if message == api.WM_MOUSEMOVE:
        return MouseMoveEvent(time=0, x=x, y=y)

    if message in (api.WM_MOUSEWHEEL, api.WM_MOUSEHWHEEL):
        delta = ctypes.c_short((data.mouseData >> 16) & 0xFFFF).value

        return MouseWheelEvent(
            time=0,
            x=x,
            y=y,
            delta=delta,
            horizontal=message == api.WM_MOUSEHWHEEL,
        )

    buttons = {
        api.WM_LBUTTONDOWN: ("left", True),
        api.WM_LBUTTONUP: ("left", False),
        api.WM_RBUTTONDOWN: ("right", True),
        api.WM_RBUTTONUP: ("right", False),
        api.WM_MBUTTONDOWN: ("middle", True),
        api.WM_MBUTTONUP: ("middle", False),
    }

    if message in (api.WM_XBUTTONDOWN, api.WM_XBUTTONUP):
        button_id = (data.mouseData >> 16) & 0xFFFF

        if button_id not in (1, 2):
            return None

        return MouseButtonEvent(
            time=0,
            x=x,
            y=y,
            button="x1" if button_id == 1 else "x2",
            pressed=message == api.WM_XBUTTONDOWN,
        )

    if message in buttons:
        button, pressed = buttons[message]

        return MouseButtonEvent.model_validate(
            {
                "time": 0,
                "x": x,
                "y": y,
                "button": button,
                "pressed": pressed,
            }
        )

    return None
