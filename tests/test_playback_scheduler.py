from threading import Event, Thread
from threading import enumerate as threads
from time import perf_counter_ns

import pytest

from src.core import playback_scheduler
from src.core.playback_scheduler import PlaybackScheduler


@pytest.mark.parametrize("highres", [False, True])
def test_expired_deadline(highres: bool) -> None:
    scheduler = PlaybackScheduler(
        Event(), high_resolution=highres
    )

    try:
        assert not scheduler.wait_until(perf_counter_ns() - 1)
    finally:
        scheduler.close()


@pytest.mark.parametrize("highres", [False, True])
def test_cancel_before_wait(highres: bool) -> None:
    cancel = Event()
    cancel.set()
    scheduler = PlaybackScheduler(
        cancel, high_resolution=highres
    )

    try:
        assert scheduler.wait_until(
            perf_counter_ns() + 60_000_000_000
        )
    finally:
        scheduler.close()


@pytest.mark.parametrize("highres", [False, True])
def test_external_cancellation(highres: bool) -> None:
    cancel = Event()
    scheduler = PlaybackScheduler(
        cancel, high_resolution=highres
    )
    entered = Event()
    results: list[bool] = []

    def run() -> None:
        entered.set()
        results.append(
            scheduler.wait_until(
                perf_counter_ns() + 60_000_000_000
            )
        )

    worker = Thread(target=run, daemon=True)
    worker.start()

    try:
        assert entered.wait(2)
        cancel.set()
        worker.join(2)

        assert not worker.is_alive()
        assert results == [True]
    finally:
        cancel.set()
        worker.join()
        scheduler.close()


def test_creation_failure_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail() -> None:
        raise OSError("Timer unavailable")

    monkeypatch.setattr(
        playback_scheduler, "InterruptibleTimer", fail
    )

    scheduler = PlaybackScheduler(Event())

    try:
        assert scheduler.backend == "event"
        assert not scheduler.wait_until(
            perf_counter_ns() + 1_000_000
        )
    finally:
        scheduler.close()


def test_runtime_failure_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FailingTimer:
        def wait_interruptible(self, duration_ns: int) -> bool:
            raise OSError("Timer failed")

        def cancel(self) -> None:
            pass

        def close(self) -> None:
            pass

    monkeypatch.setattr(
        playback_scheduler, "InterruptibleTimer", FailingTimer
    )

    scheduler = PlaybackScheduler(Event())

    try:
        assert scheduler.backend == "highres"
        assert not scheduler.wait_until(
            perf_counter_ns() + 10_000_000
        )
        assert scheduler.backend == "event"
    finally:
        scheduler.close()


def test_close_preserves_external_event() -> None:
    cancel = Event()
    scheduler = PlaybackScheduler(cancel)

    scheduler.close()
    scheduler.close()

    assert not cancel.is_set()


def test_closed_scheduler_rejects_wait() -> None:
    scheduler = PlaybackScheduler(Event())
    scheduler.close()

    with pytest.raises(RuntimeError):
        scheduler.wait_until(perf_counter_ns())


def test_repeated_scheduler_lifecycle() -> None:
    before = {
        t for t in threads()
        if t.name == "PlaybackCancellation"
    }

    for _ in range(100):
        cancel = Event()
        scheduler = PlaybackScheduler(cancel)

        try:
            assert not scheduler.wait_until(
                perf_counter_ns() + 100_000
            )
        finally:
            scheduler.close()

        assert not cancel.is_set()

    after = {
        t for t in threads()
        if t.name == "PlaybackCancellation"
    }

    assert after == before
