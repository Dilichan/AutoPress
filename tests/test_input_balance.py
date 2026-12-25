from src.core.event_filter import remove_unmatched_releases
from src.core.events import KeyboardEvent, Macro, MouseButtonEvent


def test_orphan_modifier_release() -> None:
    event = KeyboardEvent(time=0, vk=0xA2, scan=29, pressed=False)
    macro = Macro(duration=1, events=[event])

    assert not remove_unmatched_releases(macro).events


def test_preserve_keyboard_pair() -> None:
    down = KeyboardEvent(time=0, vk=65, scan=30, pressed=True)
    up = down.model_copy(update={"time": 0.1, "pressed": False})
    macro = Macro(duration=1, events=[down, up])

    assert remove_unmatched_releases(macro).events == macro.events


def test_orphan_mouse_release() -> None:
    event = MouseButtonEvent(time=0, x=100, y=200, button="left", pressed=False)
    macro = Macro(duration=1, events=[event])

    assert not remove_unmatched_releases(macro).events


def test_preserve_mouse_pair() -> None:
    down = MouseButtonEvent(time=0, x=100, y=200, button="left", pressed=True)
    up = down.model_copy(update={"time": 0.1, "pressed": False})
    macro = Macro(duration=1, events=[down, up])

    assert remove_unmatched_releases(macro).events == macro.events


def test_preserve_key_repeat() -> None:
    down = KeyboardEvent(time=0, vk=65, scan=30, pressed=True)
    repeat = down.model_copy(update={"time": 0.1})
    up = down.model_copy(update={"time": 0.2, "pressed": False})
    macro = Macro(duration=1, events=[down, repeat, up])

    assert remove_unmatched_releases(macro).events == macro.events
