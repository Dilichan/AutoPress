from dataclasses import dataclass, field

from src.core.events import (
    KeyboardEvent,
    Macro,
    MouseButtonEvent,
    MouseMoveEvent,
    MouseWheelEvent,
)

Point = tuple[int, int]

MODIFIERS = {
    0x10: "Shift",
    0xA0: "Shift",
    0xA1: "Shift",
    0x11: "Ctrl",
    0xA2: "Ctrl",
    0xA3: "Ctrl",
    0x12: "Alt",
    0xA4: "Alt",
    0xA5: "Alt",
    0x5B: "Win",
    0x5C: "Win",
}

KEY_NAMES = {
    0x08: "Backspace",
    0x09: "Tab",
    0x0D: "Enter",
    0x1B: "Esc",
    0x20: "Space",
    0x21: "Page Up",
    0x22: "Page Down",
    0x23: "End",
    0x24: "Home",
    0x25: "Left",
    0x26: "Up",
    0x27: "Right",
    0x28: "Down",
    0x2D: "Insert",
    0x2E: "Delete",
}

MOUSE_NAMES = {
    "left": "ЛКМ",
    "right": "ПКМ",
    "middle": "СКМ",
    "x1": "Mouse 4",
    "x2": "Mouse 5",
}


@dataclass(frozen=True, slots=True)
class ScenarioAction:
    number: int
    event_index: int
    time: float
    label: str
    position: Point | None


@dataclass(slots=True)
class Scenario:
    duration: float
    trajectory: list[Point] = field(default_factory=list)
    actions: list[ScenarioAction] = field(default_factory=list)

    @property
    def start(self) -> Point | None:
        return self.trajectory[0] if self.trajectory else None

    @property
    def end(self) -> Point | None:
        return self.trajectory[-1] if self.trajectory else None


def key_name(vk: int) -> str:
    if vk in MODIFIERS:
        return MODIFIERS[vk]

    if vk in KEY_NAMES:
        return KEY_NAMES[vk]

    if 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
        return chr(vk)

    if 0x70 <= vk <= 0x87:
        return f"F{vk - 0x6F}"

    if 0x60 <= vk <= 0x69:
        return f"Num {vk - 0x60}"

    return f"VK_{vk:02X}"


def build_scenario(macro: Macro) -> Scenario:
    scenario = Scenario(duration=macro.duration)
    position: Point | None = None
    held: set[int] = set()

    for index, event in enumerate(macro.events):
        label: str | None = None

        if isinstance(
            event,
            (MouseMoveEvent, MouseButtonEvent, MouseWheelEvent),
        ):
            position = (event.x, event.y)

            if not scenario.trajectory or scenario.trajectory[-1] != position:
                scenario.trajectory.append(position)

        if isinstance(event, KeyboardEvent):
            if not event.pressed:
                held.discard(event.vk)
                continue

            held.add(event.vk)

            if event.vk in MODIFIERS:
                continue

            active = {MODIFIERS[vk] for vk in held if vk in MODIFIERS}

            parts: list[str] = [name for name in ("Ctrl", "Alt", "Shift", "Win") if name in active]

            parts.append(key_name(event.vk))
            label = " + ".join(parts)

        elif isinstance(event, MouseButtonEvent):
            if event.pressed:
                label = MOUSE_NAMES[event.button]

        elif isinstance(event, MouseWheelEvent):
            if event.horizontal:
                direction = "Right" if event.delta > 0 else "Left"
            else:
                direction = "Up" if event.delta > 0 else "Down"

            label = f"Scroll {direction} ({abs(event.delta)})"

        if label is not None:
            scenario.actions.append(
                ScenarioAction(
                    number=len(scenario.actions) + 1,
                    event_index=index,
                    time=event.time,
                    label=label,
                    position=position,
                )
            )

    return scenario

