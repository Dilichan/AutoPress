from pathlib import Path
from time import monotonic, sleep

import pytest

from src.backends import keyboard_state
from src.core.controller import ApplicationController
from src.core.events import Macro, MouseMoveEvent
from src.core.player import MacroPlayer
from src.core.state import AppState
from tests.mock_backend import MockBackend


def test_initial_state(tmp_path: Path) -> None:
    controller = ApplicationController(tmp_path)

    assert controller.state == AppState.IDLE
    assert controller.selected_macro is None


def test_playback_without_selection(tmp_path: Path) -> None:
    controller = ApplicationController(tmp_path)

    with pytest.raises(RuntimeError):
        controller.start_playback()

    assert controller.state == AppState.IDLE


def test_select_macro(tmp_path: Path) -> None:
    controller = ApplicationController(tmp_path)
    path = controller.storage.save(Macro(duration=0))

    controller.select_macro(path)

    assert controller.selected_macro == path


def test_controller_playback(tmp_path: Path) -> None:
    controller = ApplicationController(tmp_path)
    backend = MockBackend()
    controller.player = MacroPlayer(backend)

    macro = Macro(
        duration=0.01,
        events=[MouseMoveEvent(time=0, x=100, y=200)],
    )

    controller.select_macro(controller.storage.save(macro))
    controller.start_playback(repeat=False)

    deadline = monotonic() + 2

    while controller.state != AppState.IDLE and monotonic() < deadline:
        controller.poll()
        sleep(0.001)

    assert controller.state == AppState.IDLE
    assert backend.events == macro.events
    assert backend.release_count >= 1


def test_controller_emergency_stop_before_playback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "src.core.controller.wait_for_modifier_release",
        lambda cancel: not cancel.wait(2),
    )

    controller = ApplicationController(tmp_path)
    backend = MockBackend()
    controller.player = MacroPlayer(backend)

    macro = Macro(
        duration=60,
        events=[MouseMoveEvent(time=30, x=100, y=200)],
    )

    controller.select_macro(controller.storage.save(macro))
    controller.start_playback()
    controller.emergency_stop()

    deadline = monotonic() + 2

    while controller.state != AppState.IDLE and monotonic() < deadline:
        controller.poll()
        sleep(0.001)

    assert controller.state == AppState.IDLE
    assert controller.last_error is None
    assert not controller.player.is_playing
    assert not backend.events
    assert backend.release_count == 0


def test_held_modifier_cancels_start_without_playback_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(keyboard_state, "pressed_modifiers", lambda: ["Left Ctrl"])
    monkeypatch.setattr(
        "src.core.controller.wait_for_modifier_release",
        lambda cancel: keyboard_state.wait_for_modifier_release(cancel, timeout=0.01),
    )
    controller = ApplicationController(tmp_path)
    backend = MockBackend()
    controller.player = MacroPlayer(backend)
    macro = Macro(duration=0.01, events=[MouseMoveEvent(time=0, x=100, y=200)])
    controller.select_macro(controller.storage.save(macro))
    controller.start_playback(repeat=False)

    deadline = monotonic() + 2
    while controller.state != AppState.IDLE and monotonic() < deadline:
        controller.poll()
        sleep(0.001)

    assert controller.state == AppState.IDLE
    assert controller.last_error is None
    assert not backend.events


def test_controller_emergency_stop_during_playback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "src.core.controller.wait_for_modifier_release",
        lambda cancel: True,
    )

    controller = ApplicationController(tmp_path)
    backend = MockBackend()
    controller.player = MacroPlayer(backend)

    macro = Macro(
        duration=60,
        events=[MouseMoveEvent(time=0, x=100, y=200)],
    )

    controller.select_macro(controller.storage.save(macro))
    controller.start_playback()

    try:
        deadline = monotonic() + 2

        while controller.player.progress.event_index < 0 and monotonic() < deadline:
            sleep(0.001)

        assert controller.player.is_playing
        assert backend.events == macro.events

    finally:
        controller.emergency_stop()

        deadline = monotonic() + 2

        while controller.state != AppState.IDLE and monotonic() < deadline:
            controller.poll()
            sleep(0.001)

    assert controller.state == AppState.IDLE
    assert controller.last_error is None
    assert not controller.player.is_playing
    assert backend.release_count >= 1
