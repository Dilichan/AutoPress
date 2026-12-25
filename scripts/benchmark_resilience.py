from hashlib import sha256
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from time import perf_counter

from scripts.benchmark_input import MeasuredInputBackend
from scripts.benchmark_resources import sample_resources
from scripts.benchmark_scenario import HEIGHT, SEED, WIDTH, create_scenario, require
from scripts.benchmark_workload import create_macro, validate_variation
from src.core.events import InputEvent, KeyboardEvent, Macro, MouseButtonEvent
from src.core.playback_cancellation import PlaybackCancellation
from src.core.playback_mode import PlaybackMode
from src.core.playback_parameters import PlaybackParameters
from src.core.player import MacroPlayer
from src.core.screen_bounds import ScreenBounds
from src.core.variation_scenario import generate_variation_seed
from src.storage.macros import MacroStorage


class CycleBackend(MeasuredInputBackend):
    def __init__(
        self, bounds: ScreenBounds, cancel: PlaybackCancellation, event_limit: int
    ) -> None:
        super().__init__(bounds)
        self.cancel = cancel
        self.event_limit = event_limit

    def release_all(self) -> None:
        super().release_all()
        if len(self.events) >= self.event_limit:
            self.cancel.set()


def check_continuous_playback(cycles: int, seed: int) -> dict[str, object]:
    bounds = ScreenBounds(0, 0, WIDTH, HEIGHT)
    parameters = PlaybackParameters()
    original = create_macro(create_scenario(150, 25, "mixed_input", SEED), 150)
    snapshot = original.model_dump_json()
    event_count = len(original.events)
    cancel = PlaybackCancellation()
    backend = CycleBackend(bounds, cancel, event_count * cycles)
    rng = Random(seed)
    actual_macros: list[Macro] = []
    seeds: list[str] = []

    def next_seed() -> int:
        value = rng.getrandbits(128)
        seeds.append(str(value))
        return value

    def observe_cycle(_preparation_started: int, _timeline_started: int) -> None:
        actual, progress = player.cycle_snapshot()
        require(actual is not None and progress.cycle == len(actual_macros) + 1,
                "Continuous playback cycle was not published")
        if actual is not None:
            actual_macros.append(actual)

    player = MacroPlayer(backend, seed_source=next_seed, on_cycle_timing=observe_cycle)
    before = sample_resources()
    started = perf_counter()
    player.play(original, repeat=True, cancel=cancel, mode=PlaybackMode.VARIATION)
    duration = perf_counter() - started
    after = sample_resources()

    offsets = list(range(event_count, (cycles + 1) * event_count, event_count))
    require(backend.release_offsets == offsets + [offsets[-1]], "Unexpected release boundaries")
    require(len(actual_macros) == cycles and len(set(seeds)) == cycles, "Unexpected cycle count")
    require(not backend.held_keys and not backend.held_buttons, "Inputs were left pressed")
    require(not player.is_playing, "Continuous playback did not stop")
    require(original.model_dump_json() == snapshot, "Continuous playback changed the source macro")

    fingerprints = set()
    for index, actual in enumerate(actual_macros):
        validate_variation(original, actual, parameters, bounds)
        sent = backend.events[index * event_count:(index + 1) * event_count]
        require(sent == actual.events, "Incorrect continuous playback event sequence")
        payload = actual.model_dump_json(exclude={"id", "created_at"})
        fingerprints.add(sha256(payload.encode()).hexdigest())
    require(len(fingerprints) == cycles, "Continuous playback repeated a variation")

    return {
        "cycles": cycles,
        "events_per_cycle": event_count,
        "seed": str(seed),
        "cycle_seeds": seeds,
        "unique_scenarios": len(fingerprints),
        "scheduler": player.scheduler_final,
        "elapsed_seconds": duration,
        "resources_before": before,
        "resources_after": after,
    }


def check_restart_after_cancellation(repeats: int) -> dict[str, object]:
    bounds = ScreenBounds(0, 0, WIDTH, HEIGHT)
    original = Macro(duration=60, events=[
        KeyboardEvent(time=0, vk=65, scan=30, pressed=True),
        MouseButtonEvent(time=0, x=50, y=50, button="left", pressed=True),
        MouseButtonEvent(time=30, x=50, y=50, button="left", pressed=False),
        KeyboardEvent(time=30, vk=65, scan=30, pressed=False),
    ])

    class CancelOnHeldInput(MeasuredInputBackend):
        started: float

        def send(self, event: InputEvent) -> None:
            super().send(event)
            if self.held_keys and self.held_buttons:
                self.started = perf_counter()
                player.stop()

    backend = CancelOnHeldInput(bounds)
    player = MacroPlayer(backend)
    samples = []
    for iteration in range(1, repeats + 1):
        player.play(original)
        samples.append((perf_counter() - backend.started) * 1000)
        require(backend.released_keys == backend.released_buttons == iteration,
                "Cancellation did not release both simulated inputs")
        require(not player.is_playing, "Player is active after cancellation")
    require(backend.release_offsets == [index * 2 for index in range(1, repeats + 1)],
            "An event was sent after cancellation")
    return {"iterations": repeats, "cancel_to_return_ms": samples}


def check_storage(points: int, macro_count: int) -> dict[str, object]:
    original = create_macro(create_scenario(points, 0, "linear", SEED), points)
    root = Path("build/benchmarks")
    root.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(prefix="storage-benchmark-", dir=root) as directory:
        storage = MacroStorage(Path(directory))
        index_macro = Macro(duration=0)
        saved = perf_counter()
        path = storage.save(original)
        save_seconds = perf_counter() - saved
        loaded = perf_counter()
        restored = storage.load(path)
        load_seconds = perf_counter() - loaded
        require(restored == original, "Loaded macro differs from the source")
        size = path.stat().st_size

        for number in range(1, macro_count):
            storage.save(index_macro.model_copy(update={"id": f"{number:08x}"}))

        listed = perf_counter()
        entries = storage.list_macros()
        list_seconds = perf_counter() - listed
        require(len(entries) == macro_count, "Storage did not return every macro")
        found = perf_counter()
        require(storage.find_by_id(original.id) == path, "Storage did not find the large macro")
        find_seconds = perf_counter() - found

    return {
        "events": len(original.events), "macros": macro_count, "json_bytes": size,
        "save_seconds": save_seconds, "load_seconds": load_seconds,
        "list_seconds": list_seconds, "find_seconds": find_seconds,
    }


def benchmark_resilience(
    points: int, macro_count: int, cycles: int, entropy_seed: int | None,
) -> dict[str, object]:
    seed = generate_variation_seed() if entropy_seed is None else entropy_seed
    continuous = check_continuous_playback(cycles, seed)
    print(f"Continuous playback: {cycles} cycles passed", flush=True)
    restart = check_restart_after_cancellation(cycles)
    print(f"Cancellation and restart: {cycles} iterations passed", flush=True)
    storage = check_storage(points, macro_count)
    print(f"Storage: {macro_count} macros and {points} events passed", flush=True)
    return {
        "benchmark_schema": 3,
        "entropy_seed": str(seed),
        "entropy_seed_policy": "random" if entropy_seed is None else "fixed",
        "pattern": "mixed_input",
        "continuous": continuous,
        "restart": restart,
        "storage": storage,
        "correctness": "PASS",
    }
