from threading import Event

import pytest

from src.backends import keyboard_state


def test_modifiers_released(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(keyboard_state, "modifiers_pressed", lambda: False)

    assert keyboard_state.wait_for_modifier_release(Event())


def test_wait_for_release(monkeypatch: pytest.MonkeyPatch) -> None:
    states = iter([True, True, False])

    monkeypatch.setattr(keyboard_state, "modifiers_pressed", lambda: next(states))

    assert keyboard_state.wait_for_modifier_release(Event())


def test_modifier_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(keyboard_state, "modifiers_pressed", lambda: True)

    with pytest.raises(TimeoutError):
        keyboard_state.wait_for_modifier_release(Event(), timeout=0.01)


def test_cancel_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(keyboard_state, "modifiers_pressed", lambda: True)

    cancel = Event()
    cancel.set()

    assert not keyboard_state.wait_for_modifier_release(cancel)


def test_cancel_during_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    cancel = Event()

    def pressed() -> bool:
        cancel.set()
        return True

    monkeypatch.setattr(keyboard_state, "modifiers_pressed", pressed)

    assert not keyboard_state.wait_for_modifier_release(cancel)
