from threading import Event
from time import monotonic

from src.backends import winapi as api

MODIFIER_KEYS = (
    0xA0,
    0xA1,
    0xA2,
    0xA3,
    0xA4,
    0xA5,
    0x5B,
    0x5C,
)


def modifiers_pressed() -> bool:
    return any(api.user32.GetAsyncKeyState(vk) & 0x8000 for vk in MODIFIER_KEYS)


def wait_for_modifier_release(
    cancel: Event,
    timeout: float = 5.0,
) -> bool:
    deadline = monotonic() + timeout

    while not cancel.is_set():
        if not modifiers_pressed():
            return True

        if monotonic() >= deadline:
            raise TimeoutError("Keyboard modifiers are still pressed")

        if cancel.wait(0.005):
            return False

    return False
