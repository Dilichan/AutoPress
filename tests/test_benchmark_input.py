from functools import partial
from random import Random

from scripts.benchmark_input import MeasuredInputBackend
from src.core.events import (
    InputEvent,
    KeyboardEvent,
    Macro,
    MouseButtonEvent,
    MouseMoveEvent,
)
from src.core.playback_mode import PlaybackMode
from src.core.player import MacroPlayer
from src.core.screen_bounds import ScreenBounds


def test_measured_backend_exact_playback() -> None:
    backend = MeasuredInputBackend(
        ScreenBounds(0, 0, 2560, 1440)
    )
    player = MacroPlayer(backend)

    macro = Macro(
        duration=0.02,
        events=[
            MouseMoveEvent(time=0, x=100, y=200),
            KeyboardEvent(
                time=0.005, vk=65, scan=30, pressed=True
            ),
            MouseButtonEvent(
                time=0.01, x=100, y=200,
                button="left", pressed=True,
            ),
        ],
    )

    player.play(macro)

    assert backend.events == macro.events
    assert len(backend.timestamps_ns) == 3
    assert list(backend.timestamps_ns) == sorted(
        backend.timestamps_ns
    )
    assert backend.release_offsets == [3]
    assert backend.released_keys == 1
    assert backend.released_buttons == 1
    assert not backend.held_keys
    assert not backend.held_buttons
    assert not player.is_playing


def test_measured_backend_deterministic_variation() -> None:
    macro = Macro(
        duration=0.02,
        events=[
            MouseMoveEvent(
                time=i * 0.001,
                x=100 + i,
                y=200 + i,
            )
            for i in range(20)
        ],
    )

    original = macro.model_dump_json()
    results = []

    for seed in (42, 42, 43):
        rng = Random(seed)
        backend = MeasuredInputBackend(
            ScreenBounds(0, 0, 2560, 1440)
        )

        player = MacroPlayer(
            backend,
            seed_source=partial(rng.getrandbits, 128),
        )

        player.play(macro, mode=PlaybackMode.VARIATION)

        actual, progress = player.cycle_snapshot()

        assert actual is not None
        assert backend.events == actual.events
        assert progress.event_index == len(macro.events) - 1
        assert not player.is_playing

        results.append(
            actual.model_dump_json(
                exclude={"id", "created_at"}
            )
        )

    assert results[0] == results[1]
    assert results[0] != results[2]
    assert macro.model_dump_json() == original


def test_repeated_variation_cycles() -> None:
    from threading import Event

    from src.core.playback_parameters import PlaybackParameters
    from src.core.variation_scenario import build_variation_scenario

    bounds = ScreenBounds(0, 0, 2560, 1440)
    cancel = Event()
    cycle_count = 5
    seeds = list(range(42, 42 + cycle_count))
    seed_iterator = iter(seeds)

    class RepeatingBackend(MeasuredInputBackend):
        def release_all(self) -> None:
            super().release_all()

            if len(self.release_offsets) >= cycle_count:
                cancel.set()

    backend = RepeatingBackend(bounds)

    macro = Macro(
        duration=0.02,
        events=[
            MouseMoveEvent(
                time=i * 0.001,
                x=100 + i,
                y=200 + i,
            )
            for i in range(20)
        ],
    )

    snapshot = macro.model_dump_json()
    parameters = PlaybackParameters()

    player = MacroPlayer(
        backend,
        seed_source=seed_iterator.__next__,
    )

    player.play(
        macro,
        repeat=True,
        cancel=cancel,
        mode=PlaybackMode.VARIATION,
        parameters=parameters,
    )

    size = len(macro.events)

    assert len(backend.events) == size * cycle_count

    fingerprints = set()

    for index, seed in enumerate(seeds):
        expected = build_variation_scenario(
            macro, parameters, bounds, seed
        )

        actual = backend.events[
            index * size:(index + 1) * size
        ]

        assert actual == expected.events

        fingerprints.add(
            expected.model_dump_json(
                exclude={"id", "created_at"}
            )
        )

    assert len(fingerprints) == cycle_count
    assert backend.release_offsets == [
        size, size * 2, size * 3,
        size * 4, size * 5, size * 5,
    ]
    assert player.progress.cycle == cycle_count
    assert macro.model_dump_json() == snapshot
    assert not player.is_playing


def test_measured_backend_cancellation() -> None:
    from threading import Event, Thread
    from time import perf_counter

    sent = Event()

    class CancellationBackend(MeasuredInputBackend):
        def send(self, event: InputEvent) -> None:
            super().send(event)
            sent.set()

    backend = CancellationBackend(
        ScreenBounds(0, 0, 2560, 1440)
    )

    player = MacroPlayer(backend)

    macro = Macro(
        duration=60,
        events=[
            KeyboardEvent(
                time=0, vk=65, scan=30, pressed=True
            ),
            KeyboardEvent(
                time=30, vk=65, scan=30, pressed=False
            ),
        ],
    )

    worker = Thread(
        target=player.play,
        args=(macro,),
        daemon=True,
    )

    worker.start()

    try:
        assert sent.wait(2)

        started = perf_counter()
        player.stop()
        worker.join(timeout=2)

        elapsed_ms = (perf_counter() - started) * 1000

        assert not worker.is_alive()
        assert not player.is_playing
        assert len(backend.events) == 1
        assert backend.released_keys == 1
        assert not backend.held_keys

        print(f"Cancellation latency: {elapsed_ms:.3f} ms")
    finally:
        player.stop()
        worker.join(timeout=2)
