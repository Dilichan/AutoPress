from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")
    time: float = Field(ge=0)


class KeyboardEvent(Event):
    type: Literal["keyboard"] = "keyboard"
    vk: int = Field(ge=0, le=255)
    scan: int = Field(ge=0, le=65535)
    extended: bool = False
    pressed: bool


class MouseMoveEvent(Event):
    type: Literal["mouse_move"] = "mouse_move"
    x: int
    y: int


class MouseButtonEvent(Event):
    type: Literal["mouse_button"] = "mouse_button"
    x: int
    y: int
    button: Literal["left", "right", "middle", "x1", "x2"]
    pressed: bool


class MouseWheelEvent(Event):
    type: Literal["mouse_wheel"] = "mouse_wheel"
    x: int
    y: int
    delta: int
    horizontal: bool = False


InputEvent = Annotated[
    KeyboardEvent | MouseMoveEvent | MouseButtonEvent | MouseWheelEvent,
    Field(discriminator="type"),
]


class Macro(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    id: str = Field(default_factory=lambda: uuid4().hex)
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC)
    )
    duration: float = Field(ge=0)
    events: list[InputEvent] = Field(default_factory=list)
