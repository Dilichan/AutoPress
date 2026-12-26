from datetime import UTC, datetime, timedelta

from src.backends.desktop_context import Foreground
from src.core import activity
from src.core.activity import ACTIVE, CLICK, FOCUS, KEYS, MONITORS, ActivityCapture, ActivityRow
from src.storage.activity import ActivityStore
from src.storage.settings import AppSettings


def test_capture_aggregates_keys_and_ignores_stale_focus_and_clock_jumps(monkeypatch):
    now = datetime(2026, 12, 26, 12, tzinfo=UTC)
    source = Foreground(42, 99, 100, "editor.exe")
    capture = ActivityCapture()
    monkeypatch.setattr(activity, "monotonic", lambda: 1.1)
    assert [row.kind for row in capture.sample(source, now, 1)] == [FOCUS]
    capture.input(44, KEYS)
    capture.input(42, KEYS)
    capture.input(42, KEYS)
    capture.input(42, CLICK, -200, 100, 1)
    rows = capture.sample(source, now + timedelta(seconds=.2), 1.2)
    assert [(row.kind, row.amount) for row in rows] == [(CLICK, 1), (KEYS, 2), (ACTIVE, 200)]
    assert (rows[0].x, rows[0].y) == (-200, 100)
    assert rows[1].label == ""
    capture.pause()
    capture.input(42, KEYS)
    assert [row.kind for row in capture.sample(source, now + timedelta(hours=2), 1.3)] == [FOCUS]
    assert not capture.sample(source, now + timedelta(hours=3), 1.4)
    assert not AppSettings().activity.enabled


def test_midnight_separates_app_duration(monkeypatch):
    now = datetime(2026, 12, 26, 23, 59, 59, 900_000, tzinfo=UTC)
    focus = Foreground(42, 99, 100, "editor.exe")
    capture = ActivityCapture()
    monkeypatch.setattr(activity, "monotonic", lambda: 5.0)
    capture.sample(focus, now, 5.0)
    capture.input(42, KEYS)
    rows = capture.sample(focus, now + timedelta(milliseconds=200), 5.2)
    active = [(row.day, row.amount) for row in rows if row.kind == ACTIVE]
    assert active == [("2026-12-26", 100), ("2026-12-27", 100)]


def test_history_survives_restart_and_retention_removes_only_older_days(tmp_path):
    first, second = "2026-12-26", "2026-12-27"
    path = tmp_path / "activity.sqlite3"
    store = ActivityStore(path)
    store.append([
        ActivityRow(first, 4, MONITORS, label="[[-1600,0,1600,900],[0,0,1920,1080]]"),
        ActivityRow(first, 6, KEYS, amount=3), ActivityRow(second, 0, ACTIVE, amount=200),
    ]).result(5)
    store.close()
    store = ActivityStore(path)
    try:
        assert store.days().result(5)[0] == [second, first]
        assert store.summary(first).result(5)["counts"] == {KEYS: 3}
        assert len(store.window(first, 0, 100).result(5)) == 2
        store.purge(second, older=True).result(5)
        assert store.days().result(5)[0] == [second]
        store.purge().result(5)
        assert not store.days().result(5)[0]
    finally:
        store.close()
