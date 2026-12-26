import ctypes
from ctypes import wintypes
from threading import Event, Thread

from src.backends import winapi as api
from src.backends.hooks import decode_keyboard, decode_mouse
from src.backends.monitors import enumerate_monitors
from src.core.coordinate_normalizer import CoordinateNormalizer
from src.core.recorder import MacroRecorder
from src.core.screen_bounds import ScreenBounds


class HookWorker:
    def __init__(self, recorder: MacroRecorder) -> None:
        self.recorder = recorder
        self._thread: Thread | None = None
        self._thread_id = 0
        self._ready = Event()
        self._stop = Event()
        self._error: Exception | None = None
        self._normalizer: CoordinateNormalizer | None = None

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def error(self) -> Exception | None:
        return self._error

    def start(self) -> None:
        if self.is_running:
            raise RuntimeError("Hook worker is already running")

        if not self.recorder.is_recording:
            raise RuntimeError("Recording must be started first")

        self._normalizer = CoordinateNormalizer(
            ScreenBounds(m.x, m.y, m.width, m.height)
            for m in enumerate_monitors()
        )

        self._ready.clear()
        self._stop.clear()
        self._error = None

        self._thread = Thread(
            target=self._run,
            name="WindowsInputHooks",
            daemon=True,
        )
        self._thread.start()

        if not self._ready.wait(5):
            self.stop()
            raise TimeoutError("Hook initialization timed out")

        if self._error is not None:
            raise RuntimeError("Hook initialization failed") from self._error

    def stop(self) -> None:
        self._stop.set()

        if self.is_running and self._thread_id:
            api.user32.PostThreadMessageW(
                self._thread_id,
                api.WM_QUIT,
                0,
                0,
            )

        if self._thread is not None:
            self._thread.join(timeout=5)

            if self._thread.is_alive():
                raise TimeoutError("Hook worker did not stop")

        self._thread = None

    def _keyboard_callback(
        self,
        code: int,
        message: int,
        address: int,
    ) -> int:
        try:
            if code == api.HC_ACTION and not self._stop.is_set():
                data = ctypes.cast(
                    address,
                    ctypes.POINTER(api.KeyboardHookData),
                ).contents

                event = decode_keyboard(message, data)

                if event is not None:
                    self.recorder.record(event)

        except Exception as error:
            self._error = error
            self._stop.set()

            if self._thread_id:
                api.user32.PostThreadMessageW(
                    self._thread_id,
                    api.WM_QUIT,
                    0,
                    0,
                )

        return api.user32.CallNextHookEx(None, code, message, address)

    def _mouse_callback(
        self,
        code: int,
        message: int,
        address: int,
    ) -> int:
        try:
            if code == api.HC_ACTION and not self._stop.is_set():
                data = ctypes.cast(
                    address,
                    ctypes.POINTER(api.MouseHookData),
                ).contents

                event = decode_mouse(message, data)

                if event is not None:
                    if self._normalizer is not None:
                        x, y = self._normalizer.normalize(
                            data.pt.x, data.pt.y
                        )

                        if (x, y) != (data.pt.x, data.pt.y):
                            event = event.model_copy(
                                update={"x": x, "y": y}
                            )

                    self.recorder.record(event)

        except Exception as error:
            self._error = error
            self._stop.set()

            if self._thread_id:
                api.user32.PostThreadMessageW(
                    self._thread_id,
                    api.WM_QUIT,
                    0,
                    0,
                )

        return api.user32.CallNextHookEx(None, code, message, address)

    def _run(self) -> None:
        keyboard_hook = None
        mouse_hook = None

        try:
            self._thread_id = api.kernel32.GetCurrentThreadId()
            message = wintypes.MSG()

            api.user32.PeekMessageW(
                ctypes.byref(message),
                None,
                0,
                0,
                api.PM_NOREMOVE,
            )

            keyboard_proc = api.HOOKPROC(self._keyboard_callback)
            mouse_proc = api.HOOKPROC(self._mouse_callback)

            module = api.kernel32.GetModuleHandleW(None)

            keyboard_hook = api.user32.SetWindowsHookExW(
                api.WH_KEYBOARD_LL,
                keyboard_proc,
                module,
                0,
            )

            if not keyboard_hook:
                raise ctypes.WinError(ctypes.get_last_error())

            mouse_hook = api.user32.SetWindowsHookExW(
                api.WH_MOUSE_LL,
                mouse_proc,
                module,
                0,
            )

            if not mouse_hook:
                raise ctypes.WinError(ctypes.get_last_error())

            self._ready.set()

            while not self._stop.is_set():
                result = api.user32.GetMessageW(
                    ctypes.byref(message),
                    None,
                    0,
                    0,
                )

                if result == -1:
                    raise ctypes.WinError(ctypes.get_last_error())

                if result == 0:
                    break

        except Exception as error:
            self._error = error

        finally:
            if mouse_hook:
                api.user32.UnhookWindowsHookEx(mouse_hook)

            if keyboard_hook:
                api.user32.UnhookWindowsHookEx(keyboard_hook)

            self._thread_id = 0
            self._ready.set()
