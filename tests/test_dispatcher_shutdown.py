from threading import Event
from time import monotonic

import pytest

from src.rendering.cpu_renderer import CpuRenderer
from src.rendering.dispatcher import RenderDispatcher
from src.rendering.manager import RenderManager, RenderMode
from src.rendering.multi_dispatcher import MultiRenderDispatcher
from src.rendering.protocol import RenderRequest
from tests.test_render_manager_shutdown import (
    ControlledCpu,
    ControlledGpu,
)


def request() -> RenderRequest:
    return RenderRequest(
        request_id=1,
        width=800,
        height=600,
        pixel_ratio=1.0,
        points=((0.0, 0.0), (700.0, 500.0)),
    )


def start_dispatcher(
    manager: RenderManager,
    multi: bool,
) -> RenderDispatcher | MultiRenderDispatcher:
    if multi:
        dispatcher = MultiRenderDispatcher(manager)
        channel = dispatcher.register()
        dispatcher.submit(channel, request())
        return dispatcher

    single = RenderDispatcher(manager)
    single.submit(request())
    return single


@pytest.mark.parametrize("multi", [False, True])
@pytest.mark.parametrize("mode", [RenderMode.CPU, RenderMode.GPU])
@pytest.mark.parametrize("iteration", range(5))
def test_active_shutdown(
    multi: bool,
    mode: RenderMode,
    iteration: int,
) -> None:
    gpu = ControlledGpu()
    cpu = ControlledCpu()
    manager = RenderManager(mode, gpu, cpu)
    dispatcher = start_dispatcher(manager, multi)

    try:
        active = gpu if mode == RenderMode.GPU else cpu
        assert active.started.wait(5)

        started = monotonic()

        assert dispatcher.close(5)
        assert monotonic() - started < 2
        assert dispatcher.shutdown_error is None

        assert gpu.close_calls == 1
        assert cpu.cancel_calls == 1

        if mode == RenderMode.GPU:
            assert gpu.calls == 1
            assert cpu.calls == 0
        else:
            assert gpu.calls == 0
            assert cpu.calls == 1

        assert dispatcher.close(5)
        assert gpu.close_calls == 1

    finally:
        dispatcher.close(5)


class FailingManager(RenderManager):
    def __init__(self) -> None:
        super().__init__(mode=RenderMode.CPU)
        self.close_calls = 0

    def close(self) -> None:
        self.close_calls += 1
        super().close()
        raise RuntimeError("Controlled shutdown failure")


@pytest.mark.parametrize("multi", [False, True])
def test_shutdown_failure(multi: bool) -> None:
    manager = FailingManager()
    dispatcher = start_dispatcher(manager, multi)

    assert not dispatcher.close(5)
    assert dispatcher.shutdown_error == ("RuntimeError: Controlled shutdown failure")
    assert manager.close_calls == 1

    assert not dispatcher.close(5)
    assert manager.close_calls == 1


class SlowShutdownManager(RenderManager):
    def __init__(self) -> None:
        super().__init__(mode=RenderMode.CPU)
        self.started = Event()
        self.release = Event()
        self.close_calls = 0

    def close(self) -> None:
        self.close_calls += 1
        self.started.set()

        if not self.release.wait(5):
            raise TimeoutError("Shutdown synchronization timeout")

        super().close()


@pytest.mark.parametrize("multi", [False, True])
def test_shutdown_timeout(multi: bool) -> None:
    manager = SlowShutdownManager()
    dispatcher = start_dispatcher(manager, multi)

    try:
        started = monotonic()
        assert not dispatcher.close(0)
        assert monotonic() - started < 0.5

        assert manager.started.wait(5)

        started = monotonic()
        assert not dispatcher.close(0.05)
        assert monotonic() - started < 0.5

        assert dispatcher.shutdown_error is None

        manager.release.set()

        assert dispatcher.close(5)
        assert manager.close_calls == 1

    finally:
        manager.release.set()
        dispatcher.close(5)


@pytest.mark.parametrize("multi", [False, True])
def test_idle_shutdown(multi: bool) -> None:
    manager = RenderManager(
        mode=RenderMode.CPU,
        cpu=CpuRenderer(),
    )

    dispatcher: RenderDispatcher | MultiRenderDispatcher

    if multi:
        dispatcher = MultiRenderDispatcher(manager)
    else:
        dispatcher = RenderDispatcher(manager)

    assert dispatcher.close(5)
    assert dispatcher.shutdown_error is None
    assert dispatcher.close(5)
