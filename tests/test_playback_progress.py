from threading import Event

import pytest

from src.core.events import Macro, MouseMoveEvent
from src.core.player import MacroPlayer, PlaybackProgress
from tests.mock_backend import MockBackend


def create_macro() -> Macro:
    return Macro(
        duration=0,
        events=[
            MouseMoveEvent(time=0, x=100, y=100),
            MouseMoveEvent(time=0, x=200, y=200),
            MouseMoveEvent(time=0, x=300, y=300),
        ],
    )


def test_initial_progress() -> None:
    player = MacroPlayer(MockBackend())

    assert player.progress == PlaybackProgress()


def test_completed_progress() -> None:
    player = MacroPlayer(MockBackend())
    player.play(create_macro())

    assert player.progress == PlaybackProgress(1, 2, 3)


def test_cancel_preserves_progress() -> None:
    cancel = Event()

    class CancelBackend(MockBackend):
        def send(self, event):
            super().send(event)
            cancel.set()

    player = MacroPlayer(CancelBackend())
    player.play(create_macro(), cancel=cancel)

    assert player.progress == PlaybackProgress(1, 0, 3)


def test_failed_event_not_completed() -> None:
    class FailingBackend(MockBackend):
        def send(self, event):
            if self.events:
                raise OSError("Input failed")

            super().send(event)

    player = MacroPlayer(FailingBackend())

    with pytest.raises(OSError):
        player.play(create_macro())

    assert player.progress == PlaybackProgress(1, 0, 3)


def test_repeat_resets_progress() -> None:
    cancel = Event()
    snapshots: list[PlaybackProgress] = []

    class RepeatBackend(MockBackend):
        def send(self, event):
            snapshots.append(player.progress)
            super().send(event)

            if len(self.events) == 4:
                cancel.set()

    player = MacroPlayer(RepeatBackend())
    player.play(create_macro(), repeat=True, cancel=cancel)

    assert snapshots == [
        PlaybackProgress(1, -1, 3),
        PlaybackProgress(1, 0, 3),
        PlaybackProgress(1, 1, 3),
        PlaybackProgress(2, -1, 3),
    ]

    assert player.progress == PlaybackProgress(2, 0, 3)


def test_new_playback_resets_progress() -> None:
    player = MacroPlayer(MockBackend())
    player.play(create_macro())

    cancel = Event()
    cancel.set()

    player.play(create_macro(), cancel=cancel)

    assert player.progress == PlaybackProgress(0, -1, 3)


def test_empty_macro_progress() -> None:
    player = MacroPlayer(MockBackend())
    player.play(Macro(duration=0))

    assert player.progress == PlaybackProgress()


def test_cycle_snapshot_initial() -> None:
    player = MacroPlayer(MockBackend())

    assert player.cycle_snapshot() == (None, PlaybackProgress())


def test_cycle_snapshot_completed() -> None:
    player = MacroPlayer(MockBackend())
    macro = create_macro()

    player.play(macro)

    current_macro, progress = player.cycle_snapshot()

    assert current_macro is macro
    assert progress == PlaybackProgress(1, 2, 3)


def test_cycle_snapshot_reset() -> None:
    player = MacroPlayer(MockBackend())
    player.play(create_macro())

    player.reset_progress()

    assert player.cycle_snapshot() == (None, PlaybackProgress())
