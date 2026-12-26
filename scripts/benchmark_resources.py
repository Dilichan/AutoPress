import ctypes
from collections import defaultdict
from ctypes import wintypes
from os import getpid
from typing import cast

import pywintypes
import win32api
import win32con
import win32process

from src.backends.winapi import kernel32

SNAPSHOT_PROCESSES = 0x00000002
ERROR_NO_MORE_FILES = 18
INVALID_HANDLE = ctypes.c_void_p(-1).value


class ProcessEntry(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD),
        ("usage", wintypes.DWORD),
        ("pid", wintypes.DWORD),
        ("heap_id", ctypes.c_size_t),
        ("module_id", wintypes.DWORD),
        ("threads", wintypes.DWORD),
        ("parent_pid", wintypes.DWORD),
        ("base_priority", wintypes.LONG),
        ("flags", wintypes.DWORD),
        ("executable", wintypes.WCHAR * wintypes.MAX_PATH),
    ]


create_snapshot = kernel32.CreateToolhelp32Snapshot
create_snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
create_snapshot.restype = wintypes.HANDLE

process_first = kernel32.Process32FirstW
process_first.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessEntry)]
process_first.restype = wintypes.BOOL

process_next = kernel32.Process32NextW
process_next.argtypes = process_first.argtypes
process_next.restype = wintypes.BOOL

handle_count = kernel32.GetProcessHandleCount
handle_count.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
handle_count.restype = wintypes.BOOL


def process_snapshot() -> dict[int, tuple[int, int]]:
    snapshot = create_snapshot(SNAPSHOT_PROCESSES, 0)
    if snapshot == INVALID_HANDLE:
        raise ctypes.WinError(ctypes.get_last_error())

    processes = {}
    entry = ProcessEntry()
    entry.size = ctypes.sizeof(entry)
    try:
        found = process_first(snapshot, ctypes.byref(entry))
        while found:
            processes[entry.pid] = (entry.parent_pid, entry.threads)
            found = process_next(snapshot, ctypes.byref(entry))
        error = ctypes.get_last_error()
        if error != ERROR_NO_MORE_FILES:
            raise ctypes.WinError(error)
        return processes
    finally:
        win32api.CloseHandle(snapshot)


def memory_mb(handle: int | None = None) -> dict[str, float]:
    info = win32process.GetProcessMemoryInfo(
        win32api.GetCurrentProcess() if handle is None else handle
    )
    return {
        "working_set_mb": round(info["WorkingSetSize"] / 1048576, 2),
        "peak_working_set_mb": round(info["PeakWorkingSetSize"] / 1048576, 2),
        "commit_mb": round(info["PagefileUsage"] / 1048576, 2),
        "peak_commit_mb": round(info["PeakPagefileUsage"] / 1048576, 2),
        "page_fault_count": float(info["PageFaultCount"]),
    }


def process_resources(handle: int, threads: int | None) -> dict[str, int | float | None]:
    handles = wintypes.DWORD()
    if not handle_count(handle, ctypes.byref(handles)):
        raise ctypes.WinError(ctypes.get_last_error())
    return {**memory_mb(handle), "threads": threads, "handles": handles.value}


def open_process_sample(pid: int, threads: int | None) -> dict[str, int | float | str | None]:
    try:
        handle = cast(
            "pywintypes.HANDLEType",
            win32api.OpenProcess(
                win32con.PROCESS_QUERY_INFORMATION | win32con.PROCESS_VM_READ, False, pid
            ),
        )
        try:
            return {"pid": pid, **process_resources(int(handle), threads)}
        finally:
            handle.Close()
    except (OSError, pywintypes.error) as error:
        return {"pid": pid, "error": str(error)}


def gpu_process_tree(
    root_pid: int, processes: dict[int, tuple[int, int]],
) -> dict[str, object]:
    children: dict[int, list[int]] = defaultdict(list)
    for pid, (parent, _) in processes.items():
        children[parent].append(pid)

    pending = [root_pid]
    visited: set[int] = set()
    samples = []
    while pending:
        pid = pending.pop()
        if pid in visited:
            continue
        visited.add(pid)
        entry = processes.get(pid)
        samples.append(open_process_sample(pid, entry[1] if entry else None))
        pending.extend(children[pid])

    totals = {}
    for metric in ("working_set_mb", "commit_mb", "threads", "handles"):
        values = [
            value for process in samples if isinstance(value := process.get(metric), (int, float))
        ]
        totals[metric] = round(sum(values), 2) if len(values) == len(samples) else None

    return {**samples[0], "processes": samples, "tree_totals": totals}


def sample_resources(gpu_pid: int | None = None) -> dict[str, object]:
    processes = process_snapshot()
    entry = processes.get(getpid())
    parent = process_resources(int(win32api.GetCurrentProcess()), entry[1] if entry else None)
    worker = gpu_process_tree(gpu_pid, processes) if gpu_pid is not None else None

    return {"benchmark_process": parent, "gpu_worker": worker}
