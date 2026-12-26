import ctypes
from ctypes import wintypes
from threading import Event, Thread

import win32gui

from src.backends import winapi as api
from src.backends.hooks import decode_keyboard, decode_mouse
from src.backends.monitors import enumerate_monitors
from src.core.activity import CLICK, KEYS, MOVE, SCROLL, ActivityCapture
from src.core.coordinate_normalizer import CoordinateNormalizer
from src.core.recorder import MacroRecorder
from src.core.screen_bounds import ScreenBounds

ACTIVITY_BUTTONS = {
    api.WM_LBUTTONDOWN: "left",
    api.WM_RBUTTONDOWN: "right",
    api.WM_MBUTTONDOWN: "middle",
}


class HookWorker:
    def __init__(self, recorder: MacroRecorder) -> None:
        self.recorder = recorder
        self._thread: Thread | None = None
        self._thread_id = 0
        self._ready = Event()
        self._stop = Event()
        self._error: Exception | None = None
        self._normalizer: CoordinateNormalizer | None = None
        self._macro_enabled = True
        self.activity: ActivityCapture | None = None
        self.activity_error: Exception | None = None

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def error(self) -> Exception | None:
        return self._error

    def start(self) -> None:
        if self.is_running and self._macro_enabled:
            raise RuntimeError("Hook worker is already running")

        if not self.recorder.is_recording:
            raise RuntimeError("Recording must be started first")

        if self.is_running and self._stop.is_set():
            self.stop()

        self._normalizer = CoordinateNormalizer(
            ScreenBounds(m.x, m.y, m.width, m.height)
            for m in enumerate_monitors()
        )
        self._macro_enabled = True
        if self.is_running:
            self._wait_until_ready()
        else:
            self._start_worker()

    def set_activity(self, activity: ActivityCapture | None) -> None:
        self.activity_error = None
        self.activity = activity
        if activity is not None and not self.is_running:
            self._macro_enabled = False
            self._start_worker(wait=False)
        elif activity is None and not self._macro_enabled:
            self.stop(wait=False)

    def stop_recording(self) -> None:
        self._macro_enabled = False
        if self.activity is None:
            self.stop()

    def _start_worker(self, *, wait: bool = True) -> None:

        self._ready.clear()
        self._stop.clear()
        self._error = None

        self._thread = Thread(
            target=self._run,
            name="WindowsInputHooks",
            daemon=True,
        )
        self._thread.start()
        if wait:
            self._wait_until_ready()

    def _wait_until_ready(self) -> None:
        if not self._ready.wait(5):
            self.stop()
            raise TimeoutError("Hook initialization timed out")

        if self._error is not None:
            raise RuntimeError("Hook initialization failed") from self._error

    def stop(self, *, wait: bool = True) -> None:
        self._stop.set()

        if self.is_running and self._thread_id:
            api.user32.PostThreadMessageW(
                self._thread_id,
                api.WM_QUIT,
                0,
                0,
            )

        if not wait:
            return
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

                event = decode_keyboard(message, data) if self._macro_enabled else None

                if event is not None:
                    self.recorder.record(event)
                key_down = message in (api.WM_KEYDOWN, api.WM_SYSKEYDOWN)
                if key_down and not data.flags & api.LLKHF_INJECTED:
                    self._record_activity(KEYS)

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

                event = decode_mouse(message, data) if self._macro_enabled else None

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
                if self.activity is not None and not data.flags & api.LLMHF_INJECTED:
                    self._activity_mouse(message, data)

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

    def _record_activity(
        self, kind: int, x: int = 0, y: int = 0, amount: int = 0, label: str = "",
    ) -> None:
        activity = self.activity
        if activity is None or self.activity_error is not None:
            return
        try:
            activity.input(win32gui.GetForegroundWindow(), kind, x, y, amount, label)
        except Exception as error:
            if self.activity is activity:
                self.activity_error = error

    def _activity_mouse(self, message: int, data: api.MouseHookData) -> None:
        label = ""
        if message == api.WM_MOUSEMOVE:
            kind, delta = MOVE, 0
        elif message in ACTIVITY_BUTTONS:
            kind, delta = CLICK, 1
            label = ACTIVITY_BUTTONS[message]
        elif message == api.WM_XBUTTONDOWN:
            kind, delta = CLICK, 1
            label = {1: "x1", 2: "x2"}.get((data.mouseData >> 16) & 0xFFFF, "")
        elif message in (api.WM_MOUSEWHEEL, api.WM_MOUSEHWHEEL):
            kind, delta = SCROLL, ctypes.c_short(data.mouseData >> 16).value
            label = "horizontal" if message == api.WM_MOUSEHWHEEL else "vertical"
        else:
            return
        self._record_activity(kind, data.pt.x, data.pt.y, delta, label)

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
