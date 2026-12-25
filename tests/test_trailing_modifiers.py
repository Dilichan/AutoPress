from src.core.event_filter import remove_trailing_modifiers
from src.core.events import KeyboardEvent, Macro, MouseMoveEvent


def test_remove_trailing_control() -> None:
    event = KeyboardEvent(time=0.1, vk=0xA2, scan=29, pressed=True)
    macro = Macro(duration=1, events=[event])

    assert not remove_trailing_modifiers(macro).events


def test_preserve_completed_modifier() -> None:
    down = KeyboardEvent(time=0, vk=0xA2, scan=29, pressed=True)
    up = down.model_copy(update={"time": 0.1, "pressed": False})
    macro = Macro(duration=1, events=[down, up])

    assert remove_trailing_modifiers(macro).events == macro.events


def test_preserve_modifier_before_action() -> None:
    down = KeyboardEvent(time=0, vk=0xA2, scan=29, pressed=True)
    move = MouseMoveEvent(time=0.1, x=100, y=200)
    macro = Macro(duration=1, events=[down, move])

    assert remove_trailing_modifiers(macro).events == macro.events
