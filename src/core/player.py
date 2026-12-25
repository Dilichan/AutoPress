import logging
from collections.abc import Callable
from dataclasses import dataclass
from threading import Event, Lock
from time import perf_counter, sleep

from src.backends.base import InputBackend
from src.core.events import Macro
from src.core.playback_diagnostics import compare_macros
from src.core.playback_mode import PlaybackMode
from src.core.playback_parameters import PlaybackParameters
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
    ) -> None:
        self.backend = backend
        self._seed_source = seed_source
        self._stop = Event()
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

            self._stop = cancel if cancel is not None else Event()
            self._cycle_macro = None
            self._progress = PlaybackProgress(total_events=total)

        try:
            if not macro.events:
                return

            cycle = 0

            while not self._stop.is_set():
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

                started = perf_counter()

                for index, event in enumerate(cycle_macro.events):
                    delay = max(
                        0.0,
                        started + event.time - perf_counter(),
                    )

                    if self._stop.wait(delay):
                        return

                    self.backend.send(event)

                    with self._state_lock:
                        self._progress = PlaybackProgress(cycle, index, total)

                remaining = max(
                    0.0,
                    started + cycle_macro.duration - perf_counter(),
                )

                if self._stop.wait(remaining):
                    return

                if not repeat:
                    break

                self._release_inputs()

        finally:
            try:
                self._release_inputs()
            finally:
                with self._state_lock:
                    self._lock.release()
