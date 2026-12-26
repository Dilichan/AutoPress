import ctypes

from src.backends import winapi as api
from src.backends.base import InputBackend
from src.core.events import (
    InputEvent,
    KeyboardEvent,
    MouseButtonEvent,
    MouseMoveEvent,
    MouseWheelEvent,
)
from src.core.screen_bounds import ScreenBounds


def normalize_coordinate(
    value: int,
    origin: int,
    extent: int,
) -> int:
    if extent <= 0:
        raise ValueError("Invalid virtual screen size")

    position = ((2 * (value - origin) + 1) * 65536) // (2 * extent)
    return max(0, min(65535, position))


def virtual_screen() -> tuple[int, int, int, int]:
    left = api.user32.GetSystemMetrics(api.SM_XVIRTUALSCREEN)
    top = api.user32.GetSystemMetrics(api.SM_YVIRTUALSCREEN)
    width = api.user32.GetSystemMetrics(api.SM_CXVIRTUALSCREEN)
    height = api.user32.GetSystemMetrics(api.SM_CYVIRTUALSCREEN)

    if width <= 0 or height <= 0:
        raise OSError("Virtual screen metrics unavailable")

    return left, top, width, height


def send_native(event: api.Input) -> None:
    ctypes.set_last_error(0)

    result = api.user32.SendInput(
        1,
        ctypes.byref(event),
        ctypes.sizeof(api.Input),
    )

    if result != 1:
        error = ctypes.get_last_error()
        raise OSError(error, "Windows SendInput failed")


class SendInputBackend(InputBackend):
    def screen_bounds(self) -> ScreenBounds:
        return ScreenBounds(*virtual_screen())

    def __init__(self) -> None:
        self._keys: dict[tuple[int, int, bool], KeyboardEvent] = {}
        self._buttons: dict[str, MouseButtonEvent] = {}

    def _mouse(
        self,
        flags: int,
        x: int = 0,
        y: int = 0,
        data: int = 0,
    ) -> None:
        native = api.Input()
        native.type = api.INPUT_MOUSE
        native.data.mouse = api.MouseInput(x, y, data & 0xFFFFFFFF, flags, 0, 0)
        send_native(native)

    def _move(self, x: int, y: int) -> None:
        left, top, width, height = virtual_screen()

        self._mouse(
            api.MOUSEEVENTF_MOVE | api.MOUSEEVENTF_ABSOLUTE | api.MOUSEEVENTF_VIRTUALDESK,
            normalize_coordinate(x, left, width),
            normalize_coordinate(y, top, height),
        )

    @staticmethod
    def _native_key(event: KeyboardEvent) -> api.Input:
        flags = 0
        vk = event.vk
        scan = event.scan

        if scan and vk != 0x13:
            flags |= api.KEYEVENTF_SCANCODE
            vk = 0
        else:
            scan = 0

        if event.extended:
            flags |= api.KEYEVENTF_EXTENDEDKEY

        if not event.pressed:
            flags |= api.KEYEVENTF_KEYUP

        native = api.Input()
        native.type = api.INPUT_KEYBOARD
        native.data.keyboard = api.KeyboardInput(vk, scan, flags, 0, 0)

        return native

    def _keyboard(self, event: KeyboardEvent) -> None:
        send_native(self._native_key(event))
        key = (event.vk, event.scan, event.extended)

        if event.pressed:
            self._keys[key] = event
        else:
            self._keys.pop(key, None)

    def tap_key(self, event: KeyboardEvent) -> None:
        """Submit down and up together. Recover a partial send without pressing again."""
        release = event.model_copy(update={"pressed": False})
        inputs = (api.Input * 2)(self._native_key(event), self._native_key(release))
        ctypes.set_last_error(0)
        sent = api.user32.SendInput(2, inputs, ctypes.sizeof(api.Input))
        if sent == 2:
            return
        error = ctypes.get_last_error()
        if sent == 1:
            self._keys[(event.vk, event.scan, event.extended)] = event
            self._keyboard(release)
        raise OSError(error, "Windows did not complete the key press")

    def _button(self, event: MouseButtonEvent) -> None:
        mapping = {
            "left": (
                api.MOUSEEVENTF_LEFTDOWN,
                api.MOUSEEVENTF_LEFTUP,
                0,
            ),
            "right": (
                api.MOUSEEVENTF_RIGHTDOWN,
                api.MOUSEEVENTF_RIGHTUP,
                0,
            ),
            "middle": (
                api.MOUSEEVENTF_MIDDLEDOWN,
                api.MOUSEEVENTF_MIDDLEUP,
                0,
            ),
            "x1": (
                api.MOUSEEVENTF_XDOWN,
                api.MOUSEEVENTF_XUP,
                1,
            ),
            "x2": (
                api.MOUSEEVENTF_XDOWN,
                api.MOUSEEVENTF_XUP,
                2,
            ),
        }

        down, up, data = mapping[event.button]
        self._mouse(down if event.pressed else up, data=data)

        if event.pressed:
            self._buttons[event.button] = event
        else:
            self._buttons.pop(event.button, None)

    def send(self, event: InputEvent) -> None:
        if isinstance(event, KeyboardEvent):
            self._keyboard(event)

        elif isinstance(event, MouseMoveEvent):
            self._move(event.x, event.y)

        elif isinstance(event, MouseButtonEvent):
            self._move(event.x, event.y)
            self._button(event)

        elif isinstance(event, MouseWheelEvent):
            self._move(event.x, event.y)

            flags = api.MOUSEEVENTF_HWHEEL if event.horizontal else api.MOUSEEVENTF_WHEEL

            self._mouse(flags, data=event.delta)

        else:
            raise TypeError("Unsupported input event")

    def release_all(self) -> None:
        errors: list[Exception] = []

        for event in reversed(list(self._keys.values())):
            try:
                self._keyboard(event.model_copy(update={"pressed": False}))
            except Exception as error:
                errors.append(error)

        for button_event in reversed(list(self._buttons.values())):
            try:
                self._button(button_event.model_copy(update={"pressed": False}))
            except Exception as error:
                errors.append(error)

        if errors:
            raise ExceptionGroup("Failed to release input", errors)
