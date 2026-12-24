import pytest

from src.core.events import MouseMoveEvent
from src.core.recorder import MacroRecorder


def test_recording() -> None:
    recorder = MacroRecorder()
    recorder.start()

    assert recorder.is_recording

    recorder.record(MouseMoveEvent(time=0, x=100, y=200))
    recorder.record(MouseMoveEvent(time=0, x=300, y=400))

    macro = recorder.stop()

    assert not recorder.is_recording
    assert len(macro.events) == 2
    assert 0 <= macro.events[0].time <= macro.events[1].time
    assert macro.events[1].time <= macro.duration


def test_recording_cancel() -> None:
    recorder = MacroRecorder()
    recorder.start()
    recorder.record(MouseMoveEvent(time=0, x=100, y=200))
    recorder.cancel()

    assert not recorder.is_recording

    recorder.start()
    assert not recorder.stop().events


def test_duplicate_start() -> None:
    recorder = MacroRecorder()
    recorder.start()

    with pytest.raises(RuntimeError):
        recorder.start()

    recorder.cancel()


def test_stop_without_recording() -> None:
    recorder = MacroRecorder()

    with pytest.raises(RuntimeError):
        recorder.stop()


def test_inactive_recording() -> None:
    recorder = MacroRecorder()
    recorder.record(MouseMoveEvent(time=0, x=100, y=200))
    recorder.start()

    assert not recorder.stop().events
