from threading import Event, get_ident
from time import monotonic, sleep

import pytest

from src.rendering.dispatcher import (
    RenderCompletion,
    RenderDispatcher,
)
from src.rendering.manager import (
    RenderBackend,
    RenderManager,
    RenderResult,
)
from src.rendering.protocol import RenderRequest, RenderResponse


class ControlledManager(RenderManager):
    def __init__(self, fail: bool = False) -> None:
        super().__init__()
        self.started = Event()
        self.release = Event()
        self.closed = Event()
        self.calls: list[int] = []
        self.thread_ids: list[int] = []
        self.fail = fail

    def render(self, request: RenderRequest) -> RenderResult:
        self.calls.append(request.request_id)
        self.thread_ids.append(get_ident())
        self.started.set()

        if not self.release.wait(timeout=5):
            raise TimeoutError("Test synchronization timeout")

        if self.fail:
            raise RuntimeError("Controlled failure")

        return RenderResult(
            response=RenderResponse(
                request_id=request.request_id,
                width=32,
                height=32,
                pixels=bytes(32 * 32 * 4),
            ),
            backend=RenderBackend.CPU,
        )

    def close(self) -> None:
        super().close()
        self.closed.set()


def request(request_id: int) -> RenderRequest:
    return RenderRequest(
        request_id=request_id,
        width=32,
        height=32,
        pixel_ratio=1.0,
        points=((0.0, 0.0), (20.0, 20.0)),
    )


def wait_completion(
    dispatcher: RenderDispatcher,
) -> RenderCompletion:
    deadline = monotonic() + 5

    while monotonic() < deadline:
        completion = dispatcher.poll()

        if completion is not None:
            return completion

        sleep(0.001)

    raise AssertionError("Completion timeout")


def wait_idle(dispatcher: RenderDispatcher) -> None:
    deadline = monotonic() + 5

    while dispatcher.busy and monotonic() < deadline:
        sleep(0.001)

    assert not dispatcher.busy


@pytest.fixture
def controlled() -> tuple[ControlledManager, RenderDispatcher]:
    manager = ControlledManager()
    return manager, RenderDispatcher(manager)


def test_background_execution(
    controlled: tuple[ControlledManager, RenderDispatcher],
) -> None:
    manager, dispatcher = controlled

    try:
        generation = dispatcher.submit(request(1))
        assert manager.started.wait(5)
        assert dispatcher.busy
        assert dispatcher.poll() is None

        manager.release.set()
        completion = wait_completion(dispatcher)

        assert completion.generation == generation
        assert completion.result is not None
        assert completion.error is None
        assert manager.thread_ids == [manager.thread_ids[0]]
        assert manager.thread_ids[0] != get_ident()
        assert dispatcher.poll() is None
    finally:
        manager.release.set()
        assert dispatcher.close(5)


def test_latest_request_wins(
    controlled: tuple[ControlledManager, RenderDispatcher],
) -> None:
    manager, dispatcher = controlled

    try:
        dispatcher.submit(request(1))
        assert manager.started.wait(5)

        generation = 0

        for index in range(2, 10002):
            generation = dispatcher.submit(request(index))

        assert manager.calls == [1]

        manager.release.set()
        completion = wait_completion(dispatcher)

        assert completion.generation == generation
        assert completion.result is not None
        assert completion.result.response.request_id == 10001
        assert manager.calls == [1, 10001]
        assert dispatcher.poll() is None
    finally:
        manager.release.set()
        assert dispatcher.close(5)


def test_invalidate_active_request(
    controlled: tuple[ControlledManager, RenderDispatcher],
) -> None:
    manager, dispatcher = controlled

    try:
        dispatcher.submit(request(1))
        assert manager.started.wait(5)

        dispatcher.invalidate()
        manager.release.set()
        wait_idle(dispatcher)

        assert dispatcher.poll() is None
        assert manager.calls == [1]
    finally:
        manager.release.set()
        assert dispatcher.close(5)


def test_invalidate_pending_request(
    controlled: tuple[ControlledManager, RenderDispatcher],
) -> None:
    manager, dispatcher = controlled

    try:
        dispatcher.submit(request(1))
        assert manager.started.wait(5)

        dispatcher.submit(request(2))
        dispatcher.invalidate()

        manager.release.set()
        wait_idle(dispatcher)

        assert manager.calls == [1]
        assert dispatcher.poll() is None
    finally:
        manager.release.set()
        assert dispatcher.close(5)


def test_invalidate_completed_request(
    controlled: tuple[ControlledManager, RenderDispatcher],
) -> None:
    manager, dispatcher = controlled

    try:
        manager.release.set()
        dispatcher.submit(request(1))
        wait_idle(dispatcher)

        dispatcher.invalidate()

        assert dispatcher.poll() is None
    finally:
        manager.release.set()
        assert dispatcher.close(5)


def test_error_delivery() -> None:
    manager = ControlledManager(fail=True)
    dispatcher = RenderDispatcher(manager)

    try:
        manager.release.set()
        generation = dispatcher.submit(request(1))
        completion = wait_completion(dispatcher)

        assert completion.generation == generation
        assert completion.result is None
        assert completion.error == "RuntimeError: Controlled failure"
    finally:
        manager.release.set()
        assert dispatcher.close(5)


def test_recovery_after_error() -> None:
    manager = ControlledManager(fail=True)
    dispatcher = RenderDispatcher(manager)

    try:
        manager.release.set()
        dispatcher.submit(request(1))

        assert wait_completion(dispatcher).error is not None

        manager.fail = False
        dispatcher.submit(request(2))

        completion = wait_completion(dispatcher)

        assert completion.error is None
        assert completion.result is not None
        assert completion.result.response.request_id == 2
    finally:
        manager.release.set()
        assert dispatcher.close(5)


def test_close_during_active_render(
    controlled: tuple[ControlledManager, RenderDispatcher],
) -> None:
    manager, dispatcher = controlled

    try:
        dispatcher.submit(request(1))
        assert manager.started.wait(5)

        dispatcher.submit(request(2))

        assert not dispatcher.close(0)
        assert manager.closed.wait(5)

        with pytest.raises(RuntimeError, match="closed"):
            dispatcher.submit(request(3))

        manager.release.set()

        assert dispatcher.close(5)
        assert manager.closed.is_set()
        assert manager.calls == [1]
        assert dispatcher.poll() is None
    finally:
        manager.release.set()
        assert dispatcher.close(5)


def test_close_idle_dispatcher(
    controlled: tuple[ControlledManager, RenderDispatcher],
) -> None:
    manager, dispatcher = controlled

    assert dispatcher.close(5)
    assert dispatcher.close(5)
    assert manager.closed.is_set()
    assert not dispatcher.busy
    assert dispatcher.poll() is None


def test_invalid_shutdown_timeout(
    controlled: tuple[ControlledManager, RenderDispatcher],
) -> None:
    manager, dispatcher = controlled

    try:
        with pytest.raises(ValueError, match="timeout"):
            dispatcher.close(-1)
    finally:
        manager.release.set()
        assert dispatcher.close(5)
