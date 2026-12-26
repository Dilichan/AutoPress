import sqlite3
from datetime import UTC, datetime, timedelta

from src.backends.desktop_context import Foreground
from src.core import activity
from src.core.activity import (
    ACTIVE,
    CLICK,
    FOCUS,
    HISTORY_WINDOW_MS,
    KEYS,
    MONITORS,
    ActivityCapture,
    ActivityRow,
    epoch_millis,
    local_millis,
)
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
    assert rows[0].recorded_ms == epoch_millis(now) + 100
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


def test_recent_history_crosses_midnight_and_expiry_uses_24_hours(tmp_path):
    first, second = "2026-12-26", "2026-12-27"
    end = epoch_millis(datetime(2026, 12, 27, 12, tzinfo=UTC))
    cutoff = end - HISTORY_WINDOW_MS
    path = tmp_path / "activity.sqlite3"
    store = ActivityStore(path)
    store.append([
        ActivityRow(first, 4, MONITORS, label="[[-1600,0,1600,900]]", recorded_ms=cutoff - 200),
        ActivityRow(first, 6, CLICK, 10, 20, 1, recorded_ms=cutoff - 1),
        ActivityRow(first, 43_200_000, FOCUS, label="editor.exe", recorded_ms=cutoff),
        ActivityRow(first, 43_200_000, CLICK, -500, 200, 1, "left", cutoff),
        ActivityRow(second, 1000, KEYS, amount=3, recorded_ms=end - 43_199_000),
        ActivityRow(second, 43_200_001, CLICK, 80, 80, 1, recorded_ms=end + 1),
    ]).result(5)
    store.close()
    store = ActivityStore(path)
    try:
        clip = store.recent_replay(end).result(5)
        assert len(clip.frames) == 2
        ((click, label),) = clip.frames[0].clicks
        assert click.x == -500 and click.recorded_monitor is not None
        assert label == "left" and clip.frames[0].application == "editor.exe"
        assert clip.frames[1].keys == 3
        later = store.recent_replay(end, start_ms=cutoff + 1).result(5)
        assert len(later.frames) == 1 and later.frames[0].keys == 3
        assert later.frames[0].application == "editor.exe"
        assert store.recent_replay(end, start_ms=end).result(5).frames == ()
        store.prune_before(cutoff).result(5)
        remaining = store.request(lambda db: db.execute(
            "SELECT kind FROM activity_v1 WHERE recorded_ms < ?", (cutoff,),
        ).fetchall()).result(5)
        assert remaining == [(MONITORS,)]
        assert store.recent_replay(end).result(5) == clip
    finally:
        store.close()


def test_history_migrates_old_local_time_and_reads_buffered_rows(tmp_path):
    now = datetime.now().astimezone().replace(microsecond=0)
    path = tmp_path / "history.sqlite3"
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE activity_v1 (day,moment,kind,x,y,amount,label)")
        db.execute("INSERT INTO activity_v1 VALUES (?,?,?,?,?,?,?)", (
            now.date().isoformat(), local_millis(now), CLICK, 20, 30, 1, "",
        ))
        old = now - timedelta(hours=25)
        db.execute("INSERT INTO activity_v1 VALUES (?,?,?,?,?,?,?)", (
            old.date().isoformat(), local_millis(old), CLICK, 1, 2, 1, "",
        ))
    store = ActivityStore(path)
    try:
        recorded = epoch_millis(now)
        pending = (ActivityRow("", 0, KEYS, amount=2, recorded_ms=recorded + 100),)
        clip = store.recent_replay(recorded + 1000, pending).result(5)
        assert len(clip.frames) == 1
        ((click, label),) = clip.frames[0].clicks
        assert (click.x, click.y, label) == (20, 30, "")
        assert clip.frames[0].keys == 2
        assert store.request(lambda db: db.execute(
            "SELECT COUNT(*) FROM activity_v1",
        ).fetchone()[0]).result(5) == 1
    finally:
        store.close()
