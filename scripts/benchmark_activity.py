import json
import tempfile
from pathlib import Path
from time import perf_counter, process_time

import win32api
import win32process

from src.core.activity import ACTIVE, CLICK, KEYS, MOVE, ActivityRow
from src.storage.activity import ActivityStore


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="autopress-activity-") as temp:
        store = ActivityStore(Path(temp) / "activity.sqlite3")
        process = win32api.GetCurrentProcess()
        initial_memory = win32process.GetProcessMemoryInfo(process)["WorkingSetSize"]
        peak_memory = initial_memory
        day = "2026-12-26"
        duration = 8 * 3600
        moves_per_second = 20
        started, cpu = perf_counter(), process_time()
        count = 0
        try:
            for block in range(0, duration, 60):
                records = []
                for second in range(block, block + 60):
                    for index in range(moves_per_second):
                        x = ((second * 43 + index * 7) % 3520) - 1600
                        y = (second * 17 + index * 3) % 1080
                        records.append(ActivityRow(day, second * 1000 + index * 50, MOVE, x, y))
                    records.append(ActivityRow(day, second * 1000, ACTIVE, amount=1000,
                                               label="editor.exe"))
                    if second % 4 == 0:
                        records.extend([
                            ActivityRow(day, second * 1000, KEYS, amount=3),
                            ActivityRow(day, second * 1000, CLICK, -300, 200, 1),
                        ])
                store.append(records).result(10)
                count += len(records)
                memory = win32process.GetProcessMemoryInfo(process)["WorkingSetSize"]
                peak_memory = max(peak_memory, memory)
            ingest = perf_counter() - started
            query = perf_counter()
            report = store.summary(day).result(10)
            assert report["counts"] == {CLICK: duration // 4, KEYS: duration // 4 * 3}
            assert report["applications"] == [("editor.exe", duration * 1000)]
            window = store.window(day, 0, 60_000).result(10)
            assert window and len(window) < 20_000
            query_seconds = perf_counter() - query
            _, disk = store.days().result(10)
            print(json.dumps({
                "virtual_seconds": duration, "rows": count, "ingest_seconds": round(ingest, 3),
                "cpu_seconds": round(process_time() - cpu, 3),
                "summary_and_replay_window_seconds": round(query_seconds, 3),
                "disk_bytes": disk, "working_set_growth_bytes": peak_memory - initial_memory,
            }))
        finally:
            store.close()


if __name__ == "__main__":
    main()
