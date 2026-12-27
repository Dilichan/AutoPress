import logging
from threading import Event
from time import monotonic

from src.backends import winapi as api

logger = logging.getLogger("autopress")

MODIFIER_KEYS = {
    0xA0: "Left Shift",
    0xA1: "Right Shift",
    0xA2: "Left Ctrl",
    0xA3: "Right Ctrl",
    0xA4: "Left Alt",
    0xA5: "Right Alt",
    0x5B: "Left Win",
    0x5C: "Right Win",
}


def pressed_modifiers() -> list[str]:
    return [name for vk, name in MODIFIER_KEYS.items() if api.user32.GetAsyncKeyState(vk) & 0x8000]


def modifiers_pressed() -> bool:
    return bool(pressed_modifiers())


def wait_for_modifier_release(
    cancel: Event,
    timeout: float = 5.0,
) -> bool:
    started = monotonic()
    deadline = started + timeout
    waiting = False

    while not cancel.is_set():
        if not modifiers_pressed():
            if waiting:
                logger.info(
                    "Modifiers released after %.3f seconds",
                    monotonic() - started,
                )
            return True

        if not waiting:
            logger.info(
                "Waiting for modifiers: %s",
                pressed_modifiers(),
            )
            waiting = True

        if monotonic() >= deadline:
            logger.info(
                "Playback start cancelled: modifiers are still pressed: %s",
                pressed_modifiers(),
            )
            return False

        if cancel.wait(0.005):
            return False

    return False
