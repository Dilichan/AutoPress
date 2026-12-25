from functools import partial
from random import Random
from threading import Event, Thread

from PySide6.QtCore import QTimer
from pytestqt.qtbot import QtBot

from scripts.benchmark_input import MeasuredInputBackend
from scripts.benchmark_overlay import MeasuredScenarioOverlay
from scripts.benchmark_rendering import MeasuredRenderManager
from scripts.benchmark_timing import analyze_timing
from src.core.events import KeyboardEvent, Macro, MouseMoveEvent
from src.core.monitor_geometry import MonitorGeometry
from src.core.playback_mode import PlaybackMode
from src.core.player import MacroPlayer
from src.core.screen_bounds import ScreenBounds
from src.rendering.manager import RenderMode
from src.rendering.multi_dispatcher import MultiRenderDispatcher
from src.ui.playback_visualization_sync import (
    PLAYBACK_POLL_INTERVAL_MS,
    PlaybackVisualizationSync,
)


def test_playback_with_live_visualization(qtbot: QtBot) -> None:
    bounds = ScreenBounds(0, 0, 800, 600)
    backend = MeasuredInputBackend(bounds)
    rng = Random(42)

    player = MacroPlayer(
        backend,
        seed_source=partial(rng.getrandbits, 128),
    )

    macro = Macro(
        duration=1.0,
        events=[
            MouseMoveEvent(time=i * 0.002, x=100 + i, y=200)
            for i in range(400)
        ] + [
            KeyboardEvent(
                time=0.85, vk=65, scan=30, pressed=True
            ),
            KeyboardEvent(
                time=0.90, vk=65, scan=30, pressed=False
            ),
        ],
    )

    original = macro.model_dump_json()
    manager = MeasuredRenderManager(mode=RenderMode.CPU)
    dispatcher = MultiRenderDispatcher(manager)
    overlay = MeasuredScenarioOverlay()

    qtbot.addWidget(overlay)
    overlay.resize(800, 600)
    overlay.set_monitor(
        MonitorGeometry(
            "Benchmark", 0, 0, 800, 600, primary=True
        )
    )
    overlay.attach_dispatcher(dispatcher)

    sync = PlaybackVisualizationSync(overlay)
    cancel = Event()
    errors: list[Exception] = []

    def play() -> None:
        try:
            player.play(
                macro,
                cancel=cancel,
                mode=PlaybackMode.VARIATION,
            )
        except Exception as error:
            errors.append(error)

    def poll() -> None:
        actual, progress = player.cycle_snapshot()
        sync.update(macro, actual, progress)

    timer = QTimer()
    timer.setInterval(PLAYBACK_POLL_INTERVAL_MS)
    timer.timeout.connect(poll)

    worker = Thread(target=play, daemon=True)

    try:
        sync.refresh(macro)
        overlay.show()
        timer.start()
        worker.start()

        qtbot.waitUntil(
            lambda: not worker.is_alive(),
            timeout=10000,
        )

        poll()

        qtbot.waitUntil(
            lambda: overlay._trajectory_background is not None,
            timeout=10000,
        )

        assert not errors

        actual, progress = player.cycle_snapshot()

        assert actual is not None
        assert backend.events == actual.events
        assert progress.event_index == len(macro.events) - 1
        assert overlay._completed_index == progress.event_index
        assert macro.model_dump_json() == original
        assert not backend.held_keys
        assert not backend.held_buttons
        assert manager.samples()
        assert overlay.paint_samples

        timing = analyze_timing(
            backend.events,
            backend.timestamps_ns,
        )

        print("Playback timing:", timing)
        print("Render requests:", len(manager.samples()))
        print("Paint events:", len(overlay.paint_samples))

    finally:
        timer.stop()
        cancel.set()

        if worker.ident is not None:
            worker.join(timeout=2)

        overlay.detach_dispatcher()
        overlay.close()

        assert dispatcher.close(10)
        assert not worker.is_alive()
