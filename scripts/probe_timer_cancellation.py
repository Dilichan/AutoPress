import ctypes
from ctypes import wintypes
from threading import Thread
from time import perf_counter_ns, sleep

from scripts.benchmark_timing import timing_statistics
from scripts.probe_waitable_timer import (
    close,
    create_timer,
    kernel,
    set_timer,
)

create_event = kernel.CreateEventW
create_event.argtypes = [
    ctypes.c_void_p,
    wintypes.BOOL,
    wintypes.BOOL,
    wintypes.LPCWSTR,
]
create_event.restype = wintypes.HANDLE

set_event = kernel.SetEvent
set_event.argtypes = [wintypes.HANDLE]
set_event.restype = wintypes.BOOL

wait_multiple = kernel.WaitForMultipleObjects
wait_multiple.argtypes = [
    wintypes.DWORD,
    ctypes.POINTER(wintypes.HANDLE),
    wintypes.BOOL,
    wintypes.DWORD,
]
wait_multiple.restype = wintypes.DWORD


def main() -> None:
    samples: list[float] = []

    for index in range(100):
        timer = create_timer(None, None, 2, 0x1F0003)

        if not timer:
            raise ctypes.WinError(ctypes.get_last_error())

        cancel = create_event(None, True, False, None)

        if not cancel:
            error = ctypes.get_last_error()
            close(timer)
            raise ctypes.WinError(error)

        worker: Thread | None = None
        signal_time: list[int] = []
        signal_errors: list[int] = []

        try:
            handles = (wintypes.HANDLE * 2)(cancel, timer)
            due = ctypes.c_longlong(-50_000_000)

            if not set_timer(
                timer, ctypes.byref(due),
                0, None, None, False
            ):
                raise ctypes.WinError(ctypes.get_last_error())

            def trigger(
                event_handle: int,
                timestamps: list[int],
                errors: list[int],
            ) -> None:
                sleep(0.01)
                timestamps.append(perf_counter_ns())

                if not set_event(event_handle):
                    errors.append(ctypes.get_last_error())

            worker = Thread(
                target=trigger,
                args=(cancel, signal_time, signal_errors),
            )
            worker.start()

            result = wait_multiple(
                2, handles, False, 6000
            )

            finished = perf_counter_ns()
            worker.join()

            if signal_errors:
                raise ctypes.WinError(signal_errors[0])

            if result != 0:
                raise RuntimeError(
                    f"Cancellation failed: {result}"
                )

            latency = (
                finished - signal_time[0]
            ) / 1_000_000

            samples.append(latency)

        finally:
            if worker is not None:
                worker.join()

            close(cancel)
            close(timer)

        if (index + 1) % 20 == 0:
            print(f"Completed: {index + 1}/100")

    print("Cancellation: PASS")
    print(timing_statistics(samples))


if __name__ == "__main__":
    main()
