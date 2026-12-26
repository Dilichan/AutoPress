from dataclasses import dataclass
from enum import StrEnum

from src.backends import winapi as api


class HotkeyAction(StrEnum):
    RECORD = "record"
    PLAY = "play"
    PLAY_EXACT = "play_exact"
    HELP = "help"
    SCENARIO_VISIBILITY = "scenario_visibility"
    MACROS = "macros"
    KEY_TIMER = "key_timer"
    CANCEL_KEY_TIMER = "cancel_key_timer"
    ACTIVITY_HISTORY = "activity_history"
    OVERLAY_SETTINGS = "overlay_settings"
    OVERLAY_VISIBILITY = "overlay_visibility"
    OVERLAY_MENU = "overlay_menu"
    EMERGENCY_STOP = "emergency_stop"
    CHECK_UPDATES = "check_updates"
    TOGGLE_AUTO_UPDATE = "toggle_auto_update"
    INSTALL_APPLICATION = "install_application"
    UNINSTALL_APPLICATION = "uninstall_application"
    EXIT = "exit"


@dataclass(frozen=True, slots=True)
class Hotkey:
    action: HotkeyAction
    modifiers: int
    vk: int
    label: str


DEFAULT_HOTKEYS = (
    Hotkey(
        HotkeyAction.SCENARIO_VISIBILITY,
        api.MOD_CONTROL | api.MOD_ALT,
        0x56,
        "Ctrl+Alt+V",
    ),
    Hotkey(HotkeyAction.EXIT, api.MOD_CONTROL | api.MOD_ALT, 0x51, "Ctrl+Alt+Q"),
    Hotkey(HotkeyAction.RECORD, api.MOD_CONTROL, 0x58, "Ctrl+X"),
    Hotkey(HotkeyAction.PLAY, api.MOD_CONTROL, 0x42, "Ctrl+B"),
    Hotkey(HotkeyAction.PLAY_EXACT, api.MOD_CONTROL, 0x4E, "Ctrl+N"),
    Hotkey(HotkeyAction.HELP, api.MOD_CONTROL, 0x48, "Ctrl+H"),
    Hotkey(HotkeyAction.MACROS, api.MOD_CONTROL, 0x4D, "Ctrl+M"),
    Hotkey(HotkeyAction.KEY_TIMER, api.MOD_CONTROL | api.MOD_ALT, 0x54, "Ctrl+Alt+T"),
    Hotkey(HotkeyAction.ACTIVITY_HISTORY, api.MOD_CONTROL | api.MOD_ALT, 0x41, "Ctrl+Alt+A"),
    Hotkey(HotkeyAction.OVERLAY_MENU, api.MOD_CONTROL | api.MOD_ALT, 0x20, "Ctrl+Alt+Space"),
    Hotkey(
        HotkeyAction.OVERLAY_SETTINGS,
        api.MOD_CONTROL | api.MOD_ALT,
        0x4F,
        "Ctrl+Alt+O",
    ),
    Hotkey(
        HotkeyAction.OVERLAY_VISIBILITY,
        api.MOD_CONTROL | api.MOD_ALT,
        0x48,
        "Ctrl+Alt+H",
    ),
    Hotkey(HotkeyAction.EMERGENCY_STOP, 0, 0x7B, "F12"),
    Hotkey(HotkeyAction.EMERGENCY_STOP, api.MOD_CONTROL | api.MOD_ALT, 0x1B, "Ctrl+Alt+Esc"),
)
