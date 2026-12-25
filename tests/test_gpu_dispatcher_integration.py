import os
from threading import Event
from time import monotonic, perf_counter_ns, sleep

import pytest

from src.rendering.client import GpuClient
from src.rendering.dispatcher import RenderDispatcher
from src.rendering.manager import RenderBackend, RenderManager, RenderMode
from src.rendering.multi_dispatcher import MultiRenderDispatcher
from src.rendering.protocol import RenderRequest, RenderResponse

pytestmark = pytest.mark.skipif(
    os.environ.get("AUTOPRESS_TEST_GPU") != "1",
    reason="Hardware GPU integration tests require explicit opt-in",
)


@pytest.mark.parametrize("multi", [False, True])
@pytest.mark.parametrize("iteration", range(5))
def test_real_gpu_dispatcher_shutdown(
    multi: bool,
    iteration: int,
) -> None:
    gpu = GpuClient(timeout=10)
    manager = RenderManager(mode=RenderMode.GPU, gpu=gpu)

    request = RenderRequest(
        request_id=iteration + 1,
        width=1280,
        height=720,
        pixel_ratio=1.0,
        points=tuple((float(i % 1280), float(i % 720)) for i in range(10000)),
    )

    dispatcher: RenderDispatcher | MultiRenderDispatcher

    if multi:
        dispatcher = MultiRenderDispatcher(manager)
    else:
        dispatcher = RenderDispatcher(manager)

    try:
        if isinstance(dispatcher, MultiRenderDispatcher):
            channel = dispatcher.register()
            dispatcher.submit(channel, request)
        else:
            channel = 0
            dispatcher.submit(request)

        deadline = monotonic() + 15

        while True:
            if isinstance(dispatcher, MultiRenderDispatcher):
                completion = dispatcher.poll(channel)
            else:
                completion = dispatcher.poll()

            if completion is not None:
                break

            if monotonic() >= deadline:
                pytest.fail("GPU rendering timeout")

            sleep(0.01)

        assert completion.error is None
        assert completion.result is not None
        assert completion.result.backend == RenderBackend.GPU
        assert completion.result.response.success

        process = gpu._process
        assert process is not None
        assert process.poll() is None

        started = perf_counter_ns()

        assert dispatcher.close(5)

        elapsed = (perf_counter_ns() - started) / 1_000_000_000

        assert elapsed < 5
        assert dispatcher.shutdown_error is None
        assert process.poll() is not None
        assert gpu._process is None
        assert gpu._job is None

        assert process.stdin is not None
        assert process.stdout is not None
        assert process.stdin.closed
        assert process.stdout.closed

        assert dispatcher.close(5)

        print(f"GPU PID {process.pid} stopped in {elapsed * 1000:.6f} ms")

    finally:
        dispatcher.close(5)


class ObservedGpu(GpuClient):
    def __init__(self) -> None:
        super().__init__(timeout=15)
        self.exchange_started = Event()

    def _exchange(self, process, request: RenderRequest) -> RenderResponse:
        self.exchange_started.set()
        return super()._exchange(process, request)


@pytest.mark.parametrize("multi", [False, True])
@pytest.mark.parametrize("iteration", range(5))
def test_real_gpu_active_shutdown(
    multi: bool,
    iteration: int,
) -> None:
    gpu = ObservedGpu()
    manager = RenderManager(mode=RenderMode.GPU, gpu=gpu)

    request = RenderRequest(
        request_id=iteration + 1,
        width=2560,
        height=1440,
        pixel_ratio=1.0,
        points=tuple((float(i % 2560), float(i % 1440)) for i in range(1000000)),
    )

    dispatcher: RenderDispatcher | MultiRenderDispatcher

    if multi:
        dispatcher = MultiRenderDispatcher(manager)
    else:
        dispatcher = RenderDispatcher(manager)

    try:
        if isinstance(dispatcher, MultiRenderDispatcher):
            channel = dispatcher.register()
            dispatcher.submit(channel, request)
        else:
            dispatcher.submit(request)

        assert gpu.exchange_started.wait(15)

        process = gpu._process
        assert process is not None

        started = perf_counter_ns()

        assert dispatcher.close(5)

        elapsed = (perf_counter_ns() - started) / 1_000_000

        assert dispatcher.shutdown_error is None
        assert process.poll() is not None
        assert gpu._process is None
        assert gpu._job is None

        assert process.stdin is not None
        assert process.stdout is not None
        assert process.stdin.closed
        assert process.stdout.closed

        assert not manager.gpu_available

        print(f"Active GPU PID {process.pid} stopped in {elapsed:.3f} ms")

    finally:
        dispatcher.close(5)
