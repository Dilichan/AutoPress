import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter, process_time

import win32api
import win32process

from src.core.activity import ACTIVE, CLICK, KEYS, MOVE, ActivityRow, epoch_millis
from src.storage.activity import ActivityStore


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="autopress-activity-") as temp:
        store = ActivityStore(Path(temp) / "activity.sqlite3")
        process = win32api.GetCurrentProcess()
        initial_memory = win32process.GetProcessMemoryInfo(process)["WorkingSetSize"]
        peak_memory = initial_memory
        day = "2026-12-26"
        start_ms = epoch_millis(datetime(2026, 12, 26, tzinfo=UTC))
        duration = 8 * 3600
        moves_per_second = 20
        started, cpu = perf_counter(), process_time()
        count = 0
        try:
            for block in range(0, duration, 60):
                records = []
                for second in range(block, block + 60):
                    moment = second * 1000
                    for index in range(moves_per_second):
                        x = ((second * 43 + index * 7) % 3520) - 1600
                        y = (second * 17 + index * 3) % 1080
                        offset = moment + index * 50
                        records.append(ActivityRow(
                            day, offset, MOVE, x, y, recorded_ms=start_ms + offset,
                        ))
                    records.append(ActivityRow(
                        day, moment, ACTIVE, amount=1000, label="editor.exe",
                        recorded_ms=start_ms + moment,
                    ))
                    if second % 4 == 0:
                        records.extend([
                            ActivityRow(day, moment, KEYS, amount=3, recorded_ms=start_ms + moment),
                            ActivityRow(day, moment, CLICK, -300, 200, 1,
                                        recorded_ms=start_ms + moment),
                        ])
                store.append(records).result(10)
                count += len(records)
                memory = win32process.GetProcessMemoryInfo(process)["WorkingSetSize"]
                peak_memory = max(peak_memory, memory)
            ingest = perf_counter() - started
            query = perf_counter()
            replay = store.recent_replay(start_ms + duration * 1000).result(30)
            assert sum(frame.keys for frame in replay.frames) == duration // 4 * 3
            assert sum(len(frame.clicks) for frame in replay.frames) == duration // 4
            assert len(replay.frames) == duration and replay.seconds < duration
            query_seconds = perf_counter() - query
            memory = win32process.GetProcessMemoryInfo(process)["WorkingSetSize"]
            peak_memory = max(peak_memory, memory)
            disk = sum(file.stat().st_size for file in Path(temp).glob("activity.sqlite3*"))
            print(json.dumps({
                "virtual_seconds": duration, "rows": count, "ingest_seconds": round(ingest, 3),
                "cpu_seconds": round(process_time() - cpu, 3),
                "replay_preparation_seconds": round(query_seconds, 3),
                "disk_bytes": disk, "working_set_growth_bytes": peak_memory - initial_memory,
            }))
        finally:
            store.close()


if __name__ == "__main__":
    main()
