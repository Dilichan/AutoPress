from collections.abc import Iterator
from threading import Event, get_ident
from time import monotonic, sleep

import pytest

from src.rendering.dispatcher import RenderCompletion
from src.rendering.manager import (
    RenderBackend,
    RenderManager,
    RenderResult,
)
from src.rendering.multi_dispatcher import MultiRenderDispatcher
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
    dispatcher: MultiRenderDispatcher,
    channel: int,
) -> RenderCompletion:
    deadline = monotonic() + 5

    while monotonic() < deadline:
        completion = dispatcher.poll(channel)

        if completion is not None:
            return completion

        sleep(0.001)

    raise AssertionError("Completion timeout")


@pytest.fixture
def controlled() -> Iterator[tuple[ControlledManager, MultiRenderDispatcher]]:
    manager = ControlledManager()
    dispatcher = MultiRenderDispatcher(manager)

    try:
        yield manager, dispatcher
    finally:
        manager.release.set()
        assert dispatcher.close(5)


def test_independent_channels(controlled: tuple[ControlledManager, MultiRenderDispatcher]) -> None:
    manager, dispatcher = controlled
    first = dispatcher.register()
    second = dispatcher.register()

    first_generation = dispatcher.submit(first, request(1))
    assert manager.started.wait(5)

    second_generation = dispatcher.submit(second, request(2))
    manager.release.set()

    a = wait_completion(dispatcher, first)
    b = wait_completion(dispatcher, second)

    assert a.generation == first_generation
    assert b.generation == second_generation
    assert a.result is not None
    assert b.result is not None
    assert a.result.response.request_id == 1
    assert b.result.response.request_id == 2
    assert manager.calls == [1, 2]


def test_latest_request_per_channel(
    controlled: tuple[ControlledManager, MultiRenderDispatcher],
) -> None:
    manager, dispatcher = controlled
    first = dispatcher.register()
    second = dispatcher.register()

    dispatcher.submit(first, request(1))
    assert manager.started.wait(5)

    for index in range(2, 10002):
        dispatcher.submit(first, request(index))
        dispatcher.submit(second, request(index + 10000))

    manager.release.set()

    a = wait_completion(dispatcher, first)
    b = wait_completion(dispatcher, second)

    assert a.result is not None
    assert b.result is not None
    assert a.result.response.request_id == 10001
    assert b.result.response.request_id == 20001
    assert manager.calls == [1, 10001, 20001]


def test_fifo_between_channels(controlled: tuple[ControlledManager, MultiRenderDispatcher]) -> None:
    manager, dispatcher = controlled

    first = dispatcher.register()
    second = dispatcher.register()
    third = dispatcher.register()

    dispatcher.submit(first, request(1))
    assert manager.started.wait(5)

    dispatcher.submit(second, request(2))
    dispatcher.submit(third, request(3))
    dispatcher.submit(second, request(4))
    dispatcher.submit(first, request(5))

    manager.release.set()

    for channel in (first, second, third):
        assert wait_completion(dispatcher, channel).result is not None

    assert manager.calls == [1, 4, 3, 5]


def test_unregister_active_channel(
    controlled: tuple[ControlledManager, MultiRenderDispatcher],
) -> None:
    manager, dispatcher = controlled
    first = dispatcher.register()
    second = dispatcher.register()

    dispatcher.submit(first, request(1))
    assert manager.started.wait(5)

    dispatcher.unregister(first)
    dispatcher.submit(second, request(2))

    manager.release.set()

    assert wait_completion(dispatcher, second).result is not None
    assert dispatcher.poll(first) is None
    assert not dispatcher.busy(first)
    assert manager.calls == [1, 2]


def test_unregister_pending_channel(
    controlled: tuple[ControlledManager, MultiRenderDispatcher],
) -> None:
    manager, dispatcher = controlled
    first = dispatcher.register()
    second = dispatcher.register()

    dispatcher.submit(first, request(1))
    assert manager.started.wait(5)

    dispatcher.submit(second, request(2))
    dispatcher.unregister(second)

    manager.release.set()

    assert wait_completion(dispatcher, first).result is not None
    assert dispatcher.poll(second) is None
    assert manager.calls == [1]


def test_invalidate_only_one_channel(
    controlled: tuple[ControlledManager, MultiRenderDispatcher],
) -> None:
    manager, dispatcher = controlled
    first = dispatcher.register()
    second = dispatcher.register()

    dispatcher.submit(first, request(1))
    assert manager.started.wait(5)

    dispatcher.submit(first, request(2))
    dispatcher.submit(second, request(3))
    dispatcher.invalidate(first)

    manager.release.set()

    assert wait_completion(dispatcher, second).result is not None
    assert dispatcher.poll(first) is None
    assert manager.calls == [1, 3]


def test_channel_ids_not_reused(
    controlled: tuple[ControlledManager, MultiRenderDispatcher],
) -> None:
    manager, dispatcher = controlled
    first = dispatcher.register()

    dispatcher.submit(first, request(1))
    assert manager.started.wait(5)

    dispatcher.unregister(first)
    second = dispatcher.register()

    assert second != first

    dispatcher.submit(second, request(2))
    manager.release.set()

    completion = wait_completion(dispatcher, second)

    assert completion.result is not None
    assert completion.result.response.request_id == 2
    assert dispatcher.poll(first) is None


def test_channel_limit() -> None:
    dispatcher = MultiRenderDispatcher(
        ControlledManager(),
        max_channels=2,
    )

    try:
        first = dispatcher.register()
        dispatcher.register()

        with pytest.raises(RuntimeError, match="limit"):
            dispatcher.register()

        dispatcher.unregister(first)
        assert dispatcher.register() != first
    finally:
        assert dispatcher.close(5)


@pytest.mark.parametrize("limit", [0, -1])
def test_invalid_channel_limit(limit: int) -> None:
    with pytest.raises(ValueError, match="limit"):
        MultiRenderDispatcher(max_channels=limit)


def test_unknown_channel(controlled: tuple[ControlledManager, MultiRenderDispatcher]) -> None:
    _, dispatcher = controlled

    with pytest.raises(KeyError):
        dispatcher.submit(999, request(1))

    assert dispatcher.poll(999) is None
    assert not dispatcher.busy(999)


def test_error_isolation(controlled: tuple[ControlledManager, MultiRenderDispatcher]) -> None:
    manager, dispatcher = controlled
    first = dispatcher.register()
    second = dispatcher.register()

    manager.fail = True
    manager.release.set()

    dispatcher.submit(first, request(1))
    failed = wait_completion(dispatcher, first)

    assert failed.error is not None
    assert failed.result is None

    manager.fail = False
    dispatcher.submit(second, request(2))

    recovered = wait_completion(dispatcher, second)

    assert recovered.result is not None
    assert recovered.error is None


def test_close_during_render(controlled: tuple[ControlledManager, MultiRenderDispatcher]) -> None:
    manager, dispatcher = controlled
    first = dispatcher.register()
    second = dispatcher.register()

    dispatcher.submit(first, request(1))
    assert manager.started.wait(5)

    dispatcher.submit(second, request(2))

    assert not dispatcher.close(0)

    with pytest.raises(RuntimeError, match="closed"):
        dispatcher.register()

    with pytest.raises(RuntimeError, match="closed"):
        dispatcher.submit(first, request(3))

    manager.release.set()

    assert dispatcher.close(5)
    assert manager.closed.is_set()
    assert manager.calls == [1]
    assert dispatcher.poll(first) is None
    assert dispatcher.poll(second) is None


def test_invalid_shutdown_timeout(
    controlled: tuple[ControlledManager, MultiRenderDispatcher],
) -> None:
    _, dispatcher = controlled

    with pytest.raises(ValueError, match="timeout"):
        dispatcher.close(-1)
