import sqlite3
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import astuple
from datetime import datetime
from heapq import merge
from pathlib import Path
from queue import Full, Queue
from threading import Thread
from typing import TypeVar

from src.core.activity import (
    ACTIVE,
    CLICK,
    FOCUS,
    HISTORY_WINDOW_MS,
    KEYS,
    MONITORS,
    MOVE,
    SCROLL,
    ActivityRow,
    epoch_millis,
)
from src.core.activity_replay import ActivityClip, HistoryEvent, prepare_activity_clip

Result = TypeVar("Result")
LEGACY_TIMESTAMP = """
    CAST(strftime('%s', day || ' ' ||
        printf('%02d:%02d:%02d', moment/3600000, (moment/60000)%60,
               (moment/1000)%60), 'utc') AS INTEGER)*1000 + moment%1000
"""


class ActivityStore:
    """One SQLite writer with bounded admission and no filesystem work on the GUI thread."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._work: Queue[Callable[[sqlite3.Connection], None] | None] = Queue(64)
        self._worker: Thread | None = None

    def request(self, action: Callable[[sqlite3.Connection], Result]) -> Future[Result]:
        future: Future[Result] = Future()

        def run(connection: sqlite3.Connection) -> None:
            if future.set_running_or_notify_cancel():
                try:
                    with connection:
                        result = action(connection)
                except Exception as error:
                    future.set_exception(error)
                else:
                    future.set_result(result)

        try:
            self._work.put_nowait(run)
        except Full:
            future.set_exception(RuntimeError("Activity storage queue is full"))
        if self._worker is None:
            self._worker = Thread(target=self._run, name="AutoPressHistory", daemon=True)
            self._worker.start()
        return future

    def _run(self) -> None:
        connection = None
        try:
            while (operation := self._work.get()) is not None:
                if connection is None:
                    try:
                        connection = self._open()
                    except (OSError, sqlite3.Error):
                        with sqlite3.connect(":memory:") as unavailable:
                            operation(unavailable)
                        continue
                operation(connection)
        finally:
            if connection is not None:
                connection.close()

    def _open(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path)
        try:
            connection.executescript("""
                PRAGMA auto_vacuum=INCREMENTAL;
                PRAGMA journal_mode=WAL;
                PRAGMA journal_size_limit=4194304;
                PRAGMA max_page_count=49152;
                CREATE TABLE IF NOT EXISTS activity_v1 (
                    day TEXT, moment INTEGER, kind INTEGER, x INTEGER, y INTEGER,
                    amount INTEGER, label TEXT, recorded_ms INTEGER
                );
            """)
            with connection:
                connection.execute("BEGIN IMMEDIATE")
                columns = {row[1] for row in connection.execute("PRAGMA table_info(activity_v1)")}
                if "recorded_ms" not in columns:
                    self._migrate_legacy_rows(connection)
                connection.execute(
                    "CREATE INDEX IF NOT EXISTS activity_recorded ON activity_v1(recorded_ms)"
                )
        except sqlite3.Error:
            connection.close()
            raise
        return connection

    @staticmethod
    def _migrate_legacy_rows(db: sqlite3.Connection) -> None:
        # Trim expired observations before updating rows or building a second index.
        cutoff = epoch_millis(datetime.now()) - HISTORY_WINDOW_MS
        day = datetime.fromtimestamp(cutoff / 1000).date().isoformat()
        expired = f"day <= ? AND ({LEGACY_TIMESTAMP}) < ?"
        baseline = db.execute(
            f"SELECT rowid FROM activity_v1 WHERE kind=? AND {expired} "
            "ORDER BY day DESC, moment DESC, rowid DESC LIMIT 1", (MONITORS, day, cutoff),
        ).fetchone()
        db.execute(
            f"DELETE FROM activity_v1 WHERE {expired} AND rowid != ?",
            (day, cutoff, baseline[0] if baseline else 0),
        )
        db.execute("DROP INDEX IF EXISTS activity_day_time")
        db.execute("ALTER TABLE activity_v1 ADD COLUMN recorded_ms INTEGER")
        db.execute(f"UPDATE activity_v1 SET recorded_ms = {LEGACY_TIMESTAMP}")

    def append(self, rows: list[ActivityRow]) -> Future[None]:
        def write(db: sqlite3.Connection) -> None:
            db.executemany("INSERT INTO activity_v1 VALUES (?,?,?,?,?,?,?,?)", map(astuple, rows))

        return self.request(write)

    def prune_before(self, cutoff: int) -> Future[None]:
        def delete(db: sqlite3.Connection) -> None:
            # Keep the last display layout as context, even if it predates the window.
            result = db.execute(
                "DELETE FROM activity_v1 WHERE recorded_ms < ? AND rowid != COALESCE(("
                "SELECT rowid FROM activity_v1 WHERE kind=? AND recorded_ms < ? "
                "ORDER BY recorded_ms DESC, rowid DESC LIMIT 1), 0)",
                (cutoff, MONITORS, cutoff),
            )
            if result.rowcount:
                db.execute("PRAGMA incremental_vacuum(512)")

        return self.request(delete)

    def recent_replay(
        self, end: int, pending: tuple[ActivityRow, ...] = (), *, start_ms: int | None = None,
    ) -> Future[ActivityClip]:
        oldest = end - HISTORY_WINDOW_MS
        cutoff = oldest if start_ms is None else max(oldest, start_ms)
        context_kinds = (MONITORS, ACTIVE, FOCUS)
        kinds = (MOVE, CLICK, SCROLL, KEYS, *context_kinds)

        def event_order(event: HistoryEvent) -> tuple[int, bool]:
            return event.recorded_ms, event.kind not in context_kinds

        def read(db: sqlite3.Connection) -> ActivityClip:
            baseline = db.execute(
                "SELECT recorded_ms, label FROM activity_v1 WHERE kind=? AND recorded_ms < ? "
                "ORDER BY recorded_ms DESC, rowid DESC LIMIT 1", (MONITORS, cutoff),
            ).fetchone()
            cursor = db.execute(
                "SELECT recorded_ms, kind, x, y, amount, label FROM activity_v1 "
                "WHERE recorded_ms >= ? AND recorded_ms <= ? AND kind IN (?,?,?,?,?,?,?) "
                "ORDER BY recorded_ms, CASE WHEN kind IN (?,?,?) THEN 0 ELSE 1 END, rowid",
                (cutoff, end, *kinds, *context_kinds),
            )
            queued = [
                HistoryEvent(row.recorded_ms, row.kind, row.x, row.y, row.amount, row.label)
                for row in pending if row.kind in kinds and row.recorded_ms is not None
                and oldest <= row.recorded_ms <= end
                and (row.recorded_ms >= cutoff or row.kind in context_kinds)
            ]
            if baseline:
                queued.append(HistoryEvent(baseline[0], MONITORS, label=baseline[1]))
            if cutoff > oldest:
                app = db.execute(
                    "SELECT recorded_ms, kind, label FROM activity_v1 "
                    "WHERE kind IN (?,?) AND recorded_ms >= ? AND recorded_ms < ? "
                    "ORDER BY recorded_ms DESC, rowid DESC LIMIT 1",
                    (ACTIVE, FOCUS, oldest, cutoff),
                ).fetchone()
                if app:
                    queued.append(HistoryEvent(app[0], app[1], label=app[2]))
            queued.sort(key=event_order)
            return prepare_activity_clip(merge(
                (HistoryEvent(*row) for row in cursor), queued, key=event_order,
            ))

        return self.request(read)

    def close(self) -> None:
        if self._worker is not None:
            self._work.put(None, timeout=3)
            self._worker.join(timeout=5)
