import pytest

from src.core.state import AppState, StateMachine


def test_initial_state() -> None:
    assert StateMachine().state == AppState.IDLE


def test_recording_lifecycle() -> None:
    machine = StateMachine()
    machine.transition(AppState.RECORDING)
    machine.transition(AppState.STOPPING)
    machine.transition(AppState.IDLE)
    assert machine.state == AppState.IDLE


def test_playback_lifecycle() -> None:
    machine = StateMachine()
    machine.transition(AppState.PLAYING)
    machine.transition(AppState.STOPPING)
    machine.transition(AppState.IDLE)
    assert machine.state == AppState.IDLE


def test_recording_blocks_playback() -> None:
    machine = StateMachine()
    machine.transition(AppState.RECORDING)

    with pytest.raises(RuntimeError):
        machine.transition(AppState.PLAYING)


def test_playback_blocks_recording() -> None:
    machine = StateMachine()
    machine.transition(AppState.PLAYING)

    with pytest.raises(RuntimeError):
        machine.transition(AppState.RECORDING)


def test_configuration_lifecycle() -> None:
    machine = StateMachine()
    machine.transition(AppState.CONFIGURING)
    machine.transition(AppState.IDLE)
    assert machine.state == AppState.IDLE


def test_macro_selection_lifecycle() -> None:
    machine = StateMachine()
    machine.transition(AppState.SELECTING_MACRO)
    machine.transition(AppState.IDLE)
    assert machine.state == AppState.IDLE


def test_error_recovery() -> None:
    machine = StateMachine()
    machine.transition(AppState.ERROR)
    machine.transition(AppState.IDLE)
    assert machine.state == AppState.IDLE
