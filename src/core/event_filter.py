from src.core.events import InputEvent, KeyboardEvent, Macro, MouseButtonEvent
from src.core.hotkeys import DEFAULT_HOTKEYS, HotkeyAction

MODIFIER_KEYS = {
    0x10: 0x0004,
    0xA0: 0x0004,
    0xA1: 0x0004,
    0x11: 0x0002,
    0xA2: 0x0002,
    0xA3: 0x0002,
    0x12: 0x0001,
    0xA4: 0x0001,
    0xA5: 0x0001,
    0x5B: 0x0008,
    0x5C: 0x0008,
}


def remove_service_hotkeys(
    macro: Macro,
    *,
    preserve_exact_shortcut: bool = False,
) -> Macro:
    hotkeys = tuple(
        hotkey for hotkey in DEFAULT_HOTKEYS
        if not preserve_exact_shortcut
        or hotkey.action != HotkeyAction.PLAY_EXACT
    )
    held: set[int] = set()
    suppressed: set[int] = set()
    result: list[InputEvent] = []

    for event in macro.events:
        if not isinstance(event, KeyboardEvent):
            result.append(event)
            continue

        vk = event.vk

        if vk == 0x7B:
            continue

        if vk in MODIFIER_KEYS:
            if event.pressed:
                held.add(vk)
            else:
                held.discard(vk)

            result.append(event)
            continue

        if vk in suppressed:
            if not event.pressed:
                suppressed.discard(vk)
            continue

        modifiers = 0

        for key in held:
            modifiers |= MODIFIER_KEYS[key]

        if event.pressed and any(
            hotkey.vk == vk and hotkey.modifiers == modifiers for hotkey in hotkeys
        ):
            suppressed.add(vk)
            continue

        result.append(event)

    return macro.model_copy(update={"events": result})


def remove_unmatched_releases(macro: Macro) -> Macro:
    keys: set[tuple[int, int, bool]] = set()
    buttons: set[str] = set()
    result: list[InputEvent] = []

    for event in macro.events:
        if isinstance(event, KeyboardEvent):
            identity = (event.vk, event.scan, event.extended)

            if event.pressed:
                keys.add(identity)
            elif identity in keys:
                keys.remove(identity)
            else:
                continue

        elif isinstance(event, MouseButtonEvent):
            if event.pressed:
                buttons.add(event.button)
            elif event.button in buttons:
                buttons.remove(event.button)
            else:
                continue

        result.append(event)

    return macro.model_copy(update={"events": result})


def remove_trailing_modifiers(macro: Macro) -> Macro:
    events = macro.events.copy()

    while events:
        event = events[-1]

        if isinstance(event, KeyboardEvent) and event.vk in MODIFIER_KEYS and event.pressed:
            events.pop()
        else:
            break

    return macro.model_copy(update={"events": events})
