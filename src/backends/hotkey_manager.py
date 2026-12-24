from collections.abc import Callable
from ctypes import wintypes
from typing import Any

from PySide6.QtCore import QAbstractNativeEventFilter

from src.backends import winapi as api
from src.core.hotkeys import DEFAULT_HOTKEYS, Hotkey, HotkeyAction


class HotkeyManager(QAbstractNativeEventFilter):
    def __init__(
        self,
        callback: Callable[[HotkeyAction], None],
    ) -> None:
        super().__init__()
        self._callback = callback
        self._registered: dict[int, Hotkey] = {}

    def register(
        self,
        hotkeys: tuple[Hotkey, ...] = DEFAULT_HOTKEYS,
    ) -> list[str]:
        self.unregister()
        errors: list[str] = []

        for identifier, hotkey in enumerate(hotkeys, start=1):
            if hotkey.vk == 0x7B:
                continue

            success = api.user32.RegisterHotKey(
                None,
                identifier,
                hotkey.modifiers | api.MOD_NOREPEAT,
                hotkey.vk,
            )

            if success:
                self._registered[identifier] = hotkey
            else:
                errors.append(hotkey.label)

        return errors

    def unregister(self) -> None:
        for identifier in self._registered:
            api.user32.UnregisterHotKey(None, identifier)

        self._registered.clear()

    def nativeEventFilter(
        self,
        eventType: Any,
        message: Any,
    ) -> tuple[bool, int]:
        if bytes(eventType) not in (b"windows_dispatcher_MSG", b"windows_generic_MSG"):
            return False, 0

        msg = wintypes.MSG.from_address(int(message))

        if msg.message != api.WM_HOTKEY:
            return False, 0

        hotkey = self._registered.get(int(msg.wParam))

        if hotkey is None:
            return False, 0

        self._callback(hotkey.action)
        return True, 0



