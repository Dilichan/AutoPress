import ctypes

from src.backends.winapi import Input, KeyboardInput, MouseInput


def test_input_structure_size() -> None:
    assert ctypes.sizeof(Input) == 40


def test_mouse_structure_size() -> None:
    assert ctypes.sizeof(MouseInput) == 32


def test_keyboard_structure_size() -> None:
    assert ctypes.sizeof(KeyboardInput) == 24


def test_keyboard_hook_structure_size() -> None:
    from src.backends.winapi import KeyboardHookData

    assert ctypes.sizeof(KeyboardHookData) == 24


def test_mouse_hook_structure_size() -> None:
    from src.backends.winapi import MouseHookData

    assert ctypes.sizeof(MouseHookData) == 32
