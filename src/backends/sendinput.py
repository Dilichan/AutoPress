from src.backends import winapi as api


def normalize_coordinate(
    value: int,
    origin: int,
    extent: int,
) -> int:
    if extent <= 0:
        raise ValueError("Invalid virtual screen size")

    position = ((2 * (value - origin) + 1) * 65536) // (2 * extent)
    return max(0, min(65535, position))


def virtual_screen() -> tuple[int, int, int, int]:
    left = api.user32.GetSystemMetrics(api.SM_XVIRTUALSCREEN)
    top = api.user32.GetSystemMetrics(api.SM_YVIRTUALSCREEN)
    width = api.user32.GetSystemMetrics(api.SM_CXVIRTUALSCREEN)
    height = api.user32.GetSystemMetrics(api.SM_CYVIRTUALSCREEN)

    if width <= 0 or height <= 0:
        raise OSError("Virtual screen metrics unavailable")

    return left, top, width, height


def send_native(event: api.Input) -> None:
    import ctypes

    ctypes.set_last_error(0)

    result = api.user32.SendInput(
        1,
        ctypes.byref(event),
        ctypes.sizeof(api.Input),
    )

    if result != 1:
        error = ctypes.get_last_error()
        raise OSError(error, "Windows SendInput failed")
