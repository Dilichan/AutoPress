from threading import Lock
from typing import Any

import win32api
import win32con
import win32job


class ProcessJob:
    def __init__(self) -> None:
        self._lock = Lock()
        self._closed = False
        create_job: Any = win32job.CreateJobObject
        self._handle: Any = create_job(None, "")

        try:
            limits = win32job.QueryInformationJobObject(
                self._handle,
                win32job.JobObjectExtendedLimitInformation,
            )

            limits["BasicLimitInformation"]["LimitFlags"] |= (
                win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            )

            win32job.SetInformationJobObject(
                self._handle,
                win32job.JobObjectExtendedLimitInformation,
                limits,
            )
        except Exception:
            self._handle.Close()
            raise

    def assign_handle(self, process: Any) -> None:
        with self._lock:
            if self._closed:
                raise RuntimeError("Process job closed")

            win32job.AssignProcessToJobObject(
                self._handle,
                process,
            )

    def assign(self, pid: int) -> None:
        if pid <= 0:
            raise ValueError("Invalid process ID")

        with self._lock:
            if self._closed:
                raise RuntimeError("Process job closed")

            process: Any = win32api.OpenProcess(
                win32con.PROCESS_SET_QUOTA
                | win32con.PROCESS_TERMINATE,
                False,
                pid,
            )

            try:
                win32job.AssignProcessToJobObject(
                    self._handle,
                    process,
                )
            finally:
                process.Close()

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return

            self._handle.Close()
            self._closed = True
