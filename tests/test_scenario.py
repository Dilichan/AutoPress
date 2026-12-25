from src.core.events import (
    KeyboardEvent,
    Macro,
    MouseButtonEvent,
    MouseMoveEvent,
    MouseWheelEvent,
)
from src.core.scenario import build_scenario, key_name


def test_empty_scenario() -> None:
    scenario = build_scenario(Macro(duration=0))

    assert scenario.start is None
    assert scenario.end is None
    assert not scenario.actions


def test_trajectory() -> None:
    macro = Macro(
        duration=1,
        events=[
            MouseMoveEvent(time=0, x=100, y=200),
            MouseMoveEvent(time=0.1, x=100, y=200),
            MouseMoveEvent(time=0.2, x=300, y=400),
        ],
    )

    scenario = build_scenario(macro)

    assert scenario.start == (100, 200)
    assert scenario.end == (300, 400)
    assert len(scenario.trajectory) == 2


def test_keyboard_combination() -> None:
    macro = Macro(
        duration=1,
        events=[
            MouseMoveEvent(time=0, x=100, y=200),
            KeyboardEvent(time=0.1, vk=0xA2, scan=29, pressed=True),
            KeyboardEvent(time=0.2, vk=65, scan=30, pressed=True),
            KeyboardEvent(time=0.3, vk=65, scan=30, pressed=False),
            KeyboardEvent(time=0.4, vk=0xA2, scan=29, pressed=False),
        ],
    )

    scenario = build_scenario(macro)

    assert len(scenario.actions) == 1
    assert scenario.actions[0].label == "Ctrl + A"
    assert scenario.actions[0].position == (100, 200)
    assert scenario.actions[0].event_index == 2


def test_mouse_click() -> None:
    macro = Macro(
        duration=1,
        events=[
            MouseButtonEvent(time=0, x=50, y=70, button="left", pressed=True),
            MouseButtonEvent(time=0.1, x=50, y=70, button="left", pressed=False),
        ],
    )

    scenario = build_scenario(macro)

    assert len(scenario.actions) == 1
    assert scenario.actions[0].label == "ЛКМ"
    assert scenario.actions[0].position == (50, 70)


def test_keyboard_without_mouse() -> None:
    macro = Macro(
        duration=1,
        events=[
            KeyboardEvent(time=0, vk=65, scan=30, pressed=True),
        ],
    )

    scenario = build_scenario(macro)

    assert scenario.actions[0].label == "A"
    assert scenario.actions[0].position is None


def test_negative_coordinates() -> None:
    macro = Macro(
        duration=1,
        events=[
            MouseMoveEvent(time=0, x=-1920, y=-100),
        ],
    )

    assert build_scenario(macro).start == (-1920, -100)


def test_mouse_wheel() -> None:
    macro = Macro(
        duration=1,
        events=[
            MouseWheelEvent(time=0, x=100, y=200, delta=-120),
        ],
    )

    assert build_scenario(macro).actions[0].label == "Scroll Down (120)"


def test_key_names() -> None:
    assert key_name(0x70) == "F1"
    assert key_name(0x0D) == "Enter"
    assert key_name(0x41) == "A"
    assert key_name(0x60) == "Num 0"
