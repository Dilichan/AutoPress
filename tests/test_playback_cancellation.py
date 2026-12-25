from threading import Barrier, Thread, active_count
from time import perf_counter_ns

import pytest

from src.core.playback_cancellation import PlaybackCancellation
from src.core.playback_scheduler import PlaybackScheduler


def test_direct_cancellation_no_worker() -> None:
    before = active_count()
    cancel = PlaybackCancellation()
    scheduler = PlaybackScheduler(cancel)

    try:
        assert scheduler.backend == "highres"
        assert active_count() == before

        cancel.set()

        assert scheduler.wait_until(
            perf_counter_ns() + 60_000_000_000
        )
    finally:
        scheduler.close()

    assert active_count() == before


def test_preexisting_cancellation() -> None:
    cancel = PlaybackCancellation()
    cancel.set()
    scheduler = PlaybackScheduler(cancel)

    try:
        assert scheduler.wait_until(
            perf_counter_ns() + 60_000_000_000
        )
    finally:
        scheduler.close()


def test_clear_while_bound() -> None:
    cancel = PlaybackCancellation()
    scheduler = PlaybackScheduler(cancel)

    try:
        assert scheduler.backend == "highres"

        with pytest.raises(RuntimeError):
            cancel.clear()
    finally:
        scheduler.close()

    cancel.set()
    cancel.clear()

    assert not cancel.is_set()


def test_duplicate_binding() -> None:
    cancel = PlaybackCancellation()
    scheduler = PlaybackScheduler(cancel)

    try:
        assert scheduler.backend == "highres"

        with pytest.raises(RuntimeError):
            PlaybackScheduler(cancel)

        cancel.set()

        assert scheduler.wait_until(
            perf_counter_ns() + 1_000_000
        )
    finally:
        scheduler.close()


def test_cancel_after_close() -> None:
    cancel = PlaybackCancellation()
    scheduler = PlaybackScheduler(cancel)
    scheduler.close()

    cancel.set()
    cancel.set()

    assert cancel.is_set()


def test_concurrent_cancel_and_close() -> None:
    for _ in range(1000):
        cancel = PlaybackCancellation()
        scheduler = PlaybackScheduler(cancel)
        barrier = Barrier(2, timeout=5)
        errors: list[Exception] = []

        def trigger(
            barrier: Barrier,
            cancel: PlaybackCancellation,
            errors: list[Exception],
        ) -> None:
            try:
                barrier.wait()
                cancel.set()
            except Exception as error:
                errors.append(error)

        worker = Thread(
            target=trigger,
            args=(barrier, cancel, errors),
            daemon=True,
        )
        worker.start()

        try:
            barrier.wait()
        finally:
            scheduler.close()
            worker.join(5)

        assert not worker.is_alive()
        assert not errors
        assert cancel.is_set()


def test_rebind_after_close() -> None:
    cancel = PlaybackCancellation()

    for _ in range(100):
        scheduler = PlaybackScheduler(cancel)

        try:
            assert not scheduler.wait_until(
                perf_counter_ns()
            )
        finally:
            scheduler.close()

    assert not cancel.is_set()
