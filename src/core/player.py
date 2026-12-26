import logging
from collections.abc import Callable
from dataclasses import dataclass
from threading import Event, Lock
from time import perf_counter_ns, sleep

from src.backends.base import InputBackend
from src.core.events import Macro
from src.core.playback_cancellation import PlaybackCancellation
from src.core.playback_diagnostics import compare_macros
from src.core.playback_mode import PlaybackMode
from src.core.playback_parameters import PlaybackParameters
from src.core.playback_scheduler import PlaybackScheduler
from src.core.variation_scenario import (
    build_variation_scenario,
    generate_variation_seed,
)

logger = logging.getLogger("autopress.playback")


@dataclass(frozen=True, slots=True)
class PlaybackProgress:
    cycle: int = 0
    event_index: int = -1
    total_events: int = 0


class MacroPlayer:
    def __init__(
        self,
        backend: InputBackend,
        *,
        seed_source: Callable[[], int] | None = None,
        high_resolution: bool = True,
        on_cycle_timing: Callable[[int, int], None] | None = None,
    ) -> None:
        self.backend = backend
        self._seed_source = seed_source
        self._high_resolution = high_resolution
        self._on_cycle_timing = on_cycle_timing
        self.scheduler_initial: str | None = None
        self.scheduler_final: str | None = None
        self._stop: Event = PlaybackCancellation()
        self._lock = Lock()
        self._state_lock = Lock()
        self._progress = PlaybackProgress()
        self._cycle_macro: Macro | None = None

    @property
    def cycle_macro(self) -> Macro | None:
        with self._state_lock:
            return self._cycle_macro

    def cycle_snapshot(self) -> tuple[Macro | None, PlaybackProgress]:
        with self._state_lock:
            return self._cycle_macro, self._progress

    @property
    def progress(self) -> PlaybackProgress:
        with self._state_lock:
            return self._progress

    @property
    def is_playing(self) -> bool:
        with self._state_lock:
            return self._lock.locked()

    def reset_progress(self) -> None:
        with self._state_lock:
            if self._lock.locked():
                raise RuntimeError("Playback is already running")

            self._cycle_macro = None
            self._progress = PlaybackProgress()

    def stop(self) -> None:
        with self._state_lock:
            self._stop.set()

    def _release_inputs(self) -> None:
        for attempt in range(3):
            try:
                self.backend.release_all()
                return
            except Exception:
                if attempt == 2:
                    raise
                sleep(0.02)

    def play(
        self,
        macro: Macro,
        repeat: bool = False,
        cancel: Event | None = None,
        mode: PlaybackMode = PlaybackMode.EXACT,
        parameters: PlaybackParameters | None = None,
    ) -> None:
        total = len(macro.events)

        with self._state_lock:
            if not self._lock.acquire(blocking=False):
                raise RuntimeError("Playback is already running")

            self._stop = cancel if cancel is not None else PlaybackCancellation()
            self._cycle_macro = None
            self._progress = PlaybackProgress(total_events=total)

        self.scheduler_initial = None
        self.scheduler_final = None
        scheduler: PlaybackScheduler | None = None

        try:
            if not macro.events:
                return

            scheduler = PlaybackScheduler(
                self._stop,
                high_resolution=self._high_resolution,
            )
            self.scheduler_initial = scheduler.backend
            logger.info("Playback scheduler=%s", scheduler.backend)

            cycle = 0
            on_cycle_timing = self._on_cycle_timing

            while not self._stop.is_set():
                preparation_started = perf_counter_ns() if on_cycle_timing is not None else 0
                cycle += 1
                cycle_macro = macro
                bounds = None

                if mode is PlaybackMode.VARIATION:
                    bounds = self.backend.screen_bounds()

                    if bounds is not None:
                        cycle_macro = build_variation_scenario(
                            macro,
                            parameters or PlaybackParameters(),
                            bounds,
                            seed=(
                                self._seed_source()
                                if self._seed_source is not None
                                else generate_variation_seed()
                            ),
                        )

                with self._state_lock:
                    self._cycle_macro = cycle_macro
                    self._progress = PlaybackProgress(cycle, -1, total)

                diagnostics = compare_macros(macro, cycle_macro, bounds=bounds)

                logger.info(
                    "Playback cycle=%d mode=%s changed=%d/%d "
                    "adapted_points=%d adaptation_delta=%dpx "
                    "position_delta=%dpx time_delta=%.6fms "
                    "interval_delta=%.6fms duration_delta=%+.6fms",
                    cycle,
                    mode.value,
                    diagnostics.changed_events,
                    diagnostics.total_events,
                    diagnostics.adapted_points,
                    diagnostics.max_adaptation_delta_px,
                    diagnostics.max_position_delta_px,
                    diagnostics.max_time_delta_ms,
                    diagnostics.max_interval_delta_ms,
                    diagnostics.duration_delta_ms,
                )

                started = perf_counter_ns()
                if on_cycle_timing is not None:
                    on_cycle_timing(preparation_started, started)

                for index, event in enumerate(cycle_macro.events):
                    deadline = started + round(event.time * 1e9)

                    if scheduler.wait_until(deadline):
                        return

                    self.backend.send(event)

                    with self._state_lock:
                        self._progress = PlaybackProgress(cycle, index, total)

                deadline = started + round(cycle_macro.duration * 1e9)

                if scheduler.wait_until(deadline):
                    return

                if not repeat:
                    break

                self._release_inputs()

        finally:
            try:
                self._release_inputs()
            finally:
                try:
                    if scheduler is not None:
                        self.scheduler_final = scheduler.backend
                        scheduler.close()
                finally:
                    with self._state_lock:
                        self._lock.release()
