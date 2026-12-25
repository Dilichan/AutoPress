from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic

import pytest

from src.rendering.client import GpuClient
from src.rendering.cpu_renderer import CpuRenderer, RenderCancelled
from src.rendering.manager import RenderManager, RenderMode
from src.rendering.protocol import RenderRequest, RenderResponse


def request() -> RenderRequest:
    return RenderRequest(
        request_id=1,
        width=32,
        height=32,
        pixel_ratio=1.0,
        points=((0.0, 0.0), (20.0, 20.0)),
    )


class ControlledGpu(GpuClient):
    def __init__(self) -> None:
        super().__init__()
        self.started = Event()
        self.stopped = Event()
        self.calls = 0
        self.close_calls = 0

    def render(self, request: RenderRequest) -> RenderResponse:
        self.calls += 1
        self.started.set()

        if not self.stopped.wait(5):
            raise TimeoutError("GPU synchronization timeout")

        raise RuntimeError("GPU stopped")

    def close(self) -> None:
        self.close_calls += 1
        self.stopped.set()
        super().close()


class ControlledCpu(CpuRenderer):
    def __init__(self) -> None:
        super().__init__()
        self.started = Event()
        self.stopped = Event()
        self.calls = 0
        self.cancel_calls = 0

    def render(self, request: RenderRequest) -> RenderResponse:
        self.calls += 1
        self.started.set()

        if not self.stopped.wait(5):
            raise TimeoutError("CPU synchronization timeout")

        return super().render(request)

    def cancel(self) -> None:
        self.cancel_calls += 1
        super().cancel()
        self.stopped.set()


@pytest.mark.parametrize("iteration", range(10))
def test_gpu_shutdown_without_fallback(iteration: int) -> None:
    gpu = ControlledGpu()
    cpu = ControlledCpu()
    manager = RenderManager(RenderMode.GPU, gpu, cpu)

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(manager.render, request())

        try:
            assert gpu.started.wait(5)

            started = monotonic()
            manager.close()

            with pytest.raises(RuntimeError, match="closed"):
                future.result(timeout=5)

            assert monotonic() - started < 2
            assert gpu.calls == 1
            assert cpu.calls == 0
            assert gpu.close_calls == 1
            assert cpu.cancel_calls == 1
            assert not manager.gpu_available

        finally:
            manager.close()


@pytest.mark.parametrize("iteration", range(10))
def test_active_cpu_shutdown(iteration: int) -> None:
    gpu = ControlledGpu()
    cpu = ControlledCpu()
    manager = RenderManager(RenderMode.CPU, gpu, cpu)

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(manager.render, request())

        try:
            assert cpu.started.wait(5)

            started = monotonic()
            manager.close()

            with pytest.raises(RenderCancelled):
                future.result(timeout=5)

            assert monotonic() - started < 2
            assert gpu.calls == 0
            assert cpu.calls == 1

        finally:
            manager.close()


def test_queued_request_rejected() -> None:
    gpu = ControlledGpu()
    cpu = ControlledCpu()
    manager = RenderManager(RenderMode.GPU, gpu, cpu)

    with ThreadPoolExecutor(max_workers=2) as executor:
        first = executor.submit(manager.render, request())

        try:
            assert gpu.started.wait(5)

            second = executor.submit(manager.render, request())
            manager.close()

            for future in (first, second):
                with pytest.raises(RuntimeError, match="closed"):
                    future.result(timeout=5)

            assert gpu.calls == 1
            assert cpu.calls == 0

        finally:
            manager.close()


def test_concurrent_manager_close() -> None:
    gpu = ControlledGpu()
    cpu = ControlledCpu()
    manager = RenderManager(RenderMode.GPU, gpu, cpu)

    with ThreadPoolExecutor(max_workers=5) as executor:
        render = executor.submit(manager.render, request())

        try:
            assert gpu.started.wait(5)

            closures = [executor.submit(manager.close) for _ in range(4)]

            for future in closures:
                future.result(timeout=5)

            with pytest.raises(RuntimeError, match="closed"):
                render.result(timeout=5)

            assert gpu.close_calls == 1
            assert cpu.cancel_calls == 1
            assert cpu.calls == 0

        finally:
            manager.close()


def test_closed_manager_rejects_mode_change() -> None:
    manager = RenderManager()
    manager.close()

    with pytest.raises(RuntimeError, match="closed"):
        manager.set_mode(RenderMode.CPU)


def test_closed_manager_rejects_render() -> None:
    manager = RenderManager()
    manager.close()

    with pytest.raises(RuntimeError, match="closed"):
        manager.render(request())
