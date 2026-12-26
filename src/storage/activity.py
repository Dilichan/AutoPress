import sqlite3
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import astuple
from pathlib import Path
from queue import Full, Queue
from threading import Thread
from typing import Any, TypeVar

from src.core.activity import ACTIVE, CLICK, FOCUS, KEYS, MONITORS, MOVE, ActivityRow

Result = TypeVar("Result")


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
                    amount INTEGER, label TEXT
                );
                CREATE INDEX IF NOT EXISTS activity_day_time ON activity_v1(day, moment);
            """)
        except sqlite3.Error:
            connection.close()
            raise
        return connection

    def append(self, rows: list[ActivityRow]) -> Future[None]:
        def write(db: sqlite3.Connection) -> None:
            db.executemany("INSERT INTO activity_v1 VALUES (?,?,?,?,?,?,?)", map(astuple, rows))

        return self.request(write)

    def purge(self, day: str | None = None, *, older: bool = False) -> Future[None]:
        def delete(db: sqlite3.Connection) -> None:
            if day is None:
                db.execute("DELETE FROM activity_v1")
            elif older:
                db.execute("DELETE FROM activity_v1 WHERE day < ?", (day,))
            else:
                db.execute("DELETE FROM activity_v1 WHERE day = ?", (day,))
            db.commit()
            db.execute("PRAGMA incremental_vacuum(512)")

        return self.request(delete)

    def days(self) -> Future[tuple[list[str], int]]:
        def dates(db: sqlite3.Connection) -> tuple[list[str], int]:
            days = [
                row[0]
                for row in db.execute(
                    "SELECT DISTINCT day FROM activity_v1 ORDER BY day DESC LIMIT 366",
                )
            ]
            size = sum(p.stat().st_size for p in self.path.parent.glob(self.path.name + "*"))
            return days, size

        return self.request(dates)

    def window(self, day: str, start: int, stop: int) -> Future[list[ActivityRow]]:
        def read(db: sqlite3.Connection) -> list[ActivityRow]:
            return [
                ActivityRow(*row)
                for row in db.execute(
                    "SELECT * FROM activity_v1 WHERE day=? AND moment>=? AND moment<? "
                    "ORDER BY moment,rowid LIMIT 20000",
                    (day, start, stop),
                )
            ]

        return self.request(read)

    def summary(self, day: str) -> Future[dict[str, Any]]:
        def report(db: sqlite3.Connection) -> dict[str, Any]:
            return {
                "applications": db.execute(
                    "SELECT label,SUM(amount) FROM activity_v1 WHERE day=? AND kind=? "
                    "GROUP BY label ORDER BY SUM(amount) DESC",
                    (day, ACTIVE),
                ).fetchall(),
                "counts": dict(
                    db.execute(
                        "SELECT kind,SUM(amount) FROM activity_v1 WHERE day=? AND kind IN (?,?,?) "
                        "GROUP BY kind",
                        (day, KEYS, CLICK, FOCUS),
                    )
                ),
                "heat": db.execute(
                    "SELECT (x - 127*(x<0))/128 AS bx,(y - 127*(y<0))/128 AS by,COUNT(*) "
                    "FROM activity_v1 WHERE day=? AND kind IN (?,?) "
                    "GROUP BY bx,by ORDER BY COUNT(*) DESC LIMIT 4096",
                    (day, MOVE, CLICK),
                ).fetchall(),
                "minutes": [
                    row[0]
                    for row in db.execute(
                        "SELECT DISTINCT moment/60000 FROM activity_v1 "
                        "WHERE day=? AND kind=? ORDER BY 1",
                        (day, ACTIVE),
                    )
                ],
                "monitors": db.execute(
                    "SELECT moment,label FROM activity_v1 WHERE day=? AND kind=? ORDER BY moment",
                    (day, MONITORS),
                ).fetchall(),
            }

        return self.request(report)

    def close(self) -> None:
        if self._worker is not None:
            self._work.put(None, timeout=3)
            self._worker.join(timeout=5)
