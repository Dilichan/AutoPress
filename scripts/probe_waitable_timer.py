import ctypes
from ctypes import wintypes
from threading import Event
from time import perf_counter_ns, process_time

from scripts.benchmark_timing import timing_statistics

kernel = ctypes.WinDLL("kernel32", use_last_error=True)

create_timer = kernel.CreateWaitableTimerExW
create_timer.argtypes = [
    ctypes.c_void_p, wintypes.LPCWSTR,
    wintypes.DWORD, wintypes.DWORD,
]
create_timer.restype = wintypes.HANDLE

set_timer = kernel.SetWaitableTimer
set_timer.argtypes = [
    wintypes.HANDLE,
    ctypes.POINTER(ctypes.c_longlong),
    wintypes.LONG,
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.BOOL,
]
set_timer.restype = wintypes.BOOL

wait = kernel.WaitForSingleObject
wait.argtypes = [wintypes.HANDLE, wintypes.DWORD]
wait.restype = wintypes.DWORD

close = kernel.CloseHandle
close.argtypes = [wintypes.HANDLE]
close.restype = wintypes.BOOL


def main():
    timer = create_timer(None, None, 2, 0x1F0003)

    if not timer:
        raise ctypes.WinError(ctypes.get_last_error())

    event = Event()

    try:
        print("High-resolution timer: AVAILABLE")
        print("Samples per interval: 1000")

        for interval_ms in (0.1, 0.5, 1, 2, 5, 10):
            interval_ns = round(interval_ms * 1_000_000)

            for mode in ("event", "highres"):
                errors = []
                interval_errors = []
                cpu_start = process_time()
                started = perf_counter_ns()
                previous = started

                for index in range(1, 1001):
                    target = started + index * interval_ns
                    remaining = target - perf_counter_ns()

                    if remaining > 0:
                        if mode == "event":
                            event.wait(remaining / 1_000_000_000)
                        else:
                            due = ctypes.c_longlong(
                                -max(1, (remaining + 99) // 100)
                            )

                            if not set_timer(
                                timer, ctypes.byref(due),
                                0, None, None, False
                            ):
                                raise ctypes.WinError(
                                    ctypes.get_last_error()
                                )

                            if wait(timer, 0xFFFFFFFF) != 0:
                                raise RuntimeError("Timer wait failed")

                    actual = perf_counter_ns()
                    errors.append((actual - target) / 1_000_000)
                    interval_errors.append(
                        (actual - previous - interval_ns) / 1_000_000
                    )
                    previous = actual

                elapsed = (perf_counter_ns() - started) / 1e9
                cpu = process_time() - cpu_start
                deadline = timing_statistics(errors)
                intervals = timing_statistics(interval_errors)

                print(
                    f"{mode:8} | interval={interval_ms:5.1f}ms"
                    f" | deadline_p99={deadline['p99_ms']:9.4f}ms"
                    f" | interval_p99={intervals['p99_ms']:9.4f}ms"
                    f" | max={deadline['max_ms']:9.4f}ms"
                    f" | CPU={cpu / elapsed * 100:6.2f}%",
                    flush=True,
                )
    finally:
        close(timer)


if __name__ == "__main__":
    main()
