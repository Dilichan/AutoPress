from src.core.event_filter import remove_service_hotkeys
from src.core.events import KeyboardEvent, Macro


def key(vk: int, pressed: bool, time: float) -> KeyboardEvent:
    return KeyboardEvent(
        time=time,
        vk=vk,
        scan=0,
        pressed=pressed,
    )


def test_remove_record_hotkey() -> None:
    macro = Macro(
        duration=1,
        events=[
            key(0x11, True, 0),
            key(0x58, True, 0.1),
            key(0x58, False, 0.2),
            key(0x11, False, 0.3),
        ],
    )

    filtered = remove_service_hotkeys(macro)

    assert all(
        not isinstance(event, KeyboardEvent) or event.vk != 0x58
        for event in filtered.events
    )


def test_preserve_regular_shortcut() -> None:
    macro = Macro(
        duration=1,
        events=[
            key(0x11, True, 0),
            key(0x43, True, 0.1),
            key(0x43, False, 0.2),
            key(0x11, False, 0.3),
        ],
    )

    assert remove_service_hotkeys(macro).events == macro.events


def test_remove_emergency_key() -> None:
    macro = Macro(
        duration=1,
        events=[
            key(0x7B, True, 0),
            key(0x7B, False, 0.1),
        ],
    )

    assert not remove_service_hotkeys(macro).events


def test_preserve_normal_x_key() -> None:
    macro = Macro(
        duration=1,
        events=[
            key(0x58, True, 0),
            key(0x58, False, 0.1),
        ],
    )

    assert remove_service_hotkeys(macro).events == macro.events


def test_remove_emergency_key_with_modifier() -> None:
    macro = Macro(
        duration=1,
        events=[
            key(0x11, True, 0),
            key(0x7B, True, 0.1),
            key(0x7B, False, 0.2),
            key(0x11, False, 0.3),
        ],
    )

    filtered = remove_service_hotkeys(macro)

    assert filtered.events == [
        macro.events[0],
        macro.events[3],
    ]


def test_preserve_legacy_ctrl_n() -> None:
    macro = Macro(
        duration=1,
        events=[
            key(0x11, True, 0),
            key(0x4E, True, 0.1),
            key(0x4E, False, 0.2),
            key(0x11, False, 0.3),
        ],
    )

    filtered = remove_service_hotkeys(
        macro,
        preserve_exact_shortcut=True,
    )

    assert filtered.events == macro.events


def test_remove_exact_playback_shortcut() -> None:
    macro = Macro(
        duration=1,
        events=[
            key(0x11, True, 0),
            key(0x4E, True, 0.1),
            key(0x4E, False, 0.2),
            key(0x11, False, 0.3),
        ],
    )

    filtered = remove_service_hotkeys(macro)

    assert filtered.events == [
        macro.events[0],
        macro.events[3],
    ]
