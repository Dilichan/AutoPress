from pathlib import Path
from threading import Thread

from src.backends.hook_worker import HookWorker
from src.backends.keyboard_state import wait_for_modifier_release
from src.backends.sendinput import SendInputBackend
from src.core.event_filter import (
    remove_service_hotkeys,
    remove_trailing_modifiers,
    remove_unmatched_releases,
)
from src.core.events import Macro
from src.core.playback_cancellation import PlaybackCancellation
from src.core.playback_mode import PlaybackMode
from src.core.playback_parameters import PlaybackParameters
from src.core.player import MacroPlayer
from src.core.recorder import MacroRecorder
from src.core.state import AppState, StateMachine
from src.storage.macros import MacroStorage


class ApplicationController:
    def __init__(self, recordings: Path) -> None:
        self.machine = StateMachine()
        self.storage = MacroStorage(recordings)
        self.recorder = MacroRecorder()
        self.hooks = HookWorker(self.recorder)
        self.player = MacroPlayer(SendInputBackend())

        self.selected_macro: Path | None = None
        self.last_error: Exception | None = None
        self.playback_macro: Macro | None = None
        self.playback_mode = PlaybackMode.EXACT

        self._worker: Thread | None = None
        self._cancel = PlaybackCancellation()

    @property
    def state(self) -> AppState:
        return self.machine.state

    def start_recording(self) -> None:
        self.machine.transition(AppState.RECORDING)
        self.last_error = None

        try:
            self.recorder.start()
            self.hooks.start()
        except Exception as error:
            self.recorder.cancel()
            self.last_error = error
            self.machine.transition(AppState.ERROR)
            raise

    def stop_recording(self) -> Path | None:
        if self.state != AppState.RECORDING:
            return None

        self.machine.transition(AppState.STOPPING)

        try:
            self.hooks.stop_recording()

            if self.hooks.error is not None:
                raise RuntimeError("Recording failed") from self.hooks.error

            macro = remove_unmatched_releases(remove_service_hotkeys(self.recorder.stop()))

            macro = remove_trailing_modifiers(macro)

            if macro.events:
                self.selected_macro = self.storage.save(macro)

            self.machine.transition(AppState.IDLE)
            return self.selected_macro if macro.events else None

        except Exception as error:
            self.recorder.cancel()
            self.last_error = error
            self.machine.transition(AppState.ERROR)
            raise

    def select_macro(self, path: Path) -> None:
        if self.state != AppState.IDLE:
            raise RuntimeError("Application is busy")

        self.storage.load(path)
        self.selected_macro = path

    def load_selected_macro(self) -> Macro:
        if self.selected_macro is None:
            raise RuntimeError("No macro selected")

        return remove_unmatched_releases(
            remove_service_hotkeys(
                self.storage.load(self.selected_macro),
                preserve_exact_shortcut=True,
            )
        )

    def start_playback(
        self,
        repeat: bool = True,
        mode: PlaybackMode = PlaybackMode.EXACT,
        parameters: PlaybackParameters | None = None,
    ) -> None:
        if self.selected_macro is None:
            raise RuntimeError("No macro selected")

        if self.state != AppState.IDLE:
            raise RuntimeError("Application is busy")

        macro = self.load_selected_macro()

        if not macro.events:
            raise RuntimeError("Macro is empty")

        self.last_error = None
        self._cancel = PlaybackCancellation()
        self.player.reset_progress()
        self.playback_macro = macro
        self.playback_mode = mode
        self.machine.transition(AppState.PLAYING)

        def run() -> None:
            try:
                if not wait_for_modifier_release(self._cancel):
                    return

                self.player.play(
                    macro,
                    repeat=repeat,
                    cancel=self._cancel,
                    mode=mode,
                    parameters=parameters,
                )
            except Exception as error:
                self.last_error = error

        self._worker = Thread(
            target=run,
            name="MacroPlayback",
            daemon=True,
        )
        self._worker.start()

    def request_playback_cancel(self) -> None:
        self._cancel.set()

    def stop_playback(self) -> None:
        if self.state != AppState.PLAYING:
            return

        self.machine.transition(AppState.STOPPING)
        self._cancel.set()

    def poll(self) -> None:
        if self.state == AppState.RECORDING:
            if not self.hooks.is_running:
                self.recorder.cancel()
                self.last_error = self.hooks.error or RuntimeError(
                    "Recording worker stopped unexpectedly"
                )
                self.machine.transition(AppState.ERROR)

        if self._worker is None or self._worker.is_alive():
            return

        self._worker.join()
        self._worker = None

        if self.state == AppState.PLAYING:
            self.machine.transition(AppState.STOPPING)

        if self.state == AppState.STOPPING:
            self.machine.transition(AppState.ERROR if self.last_error else AppState.IDLE)

    def emergency_stop(self) -> None:
        if self.state == AppState.RECORDING:
            self.machine.transition(AppState.STOPPING)

            try:
                self.hooks.stop_recording()
                self.recorder.cancel()
                self.machine.transition(AppState.IDLE)
            except Exception as error:
                self.recorder.cancel()
                self.last_error = error
                self.machine.transition(AppState.ERROR)
                raise

        elif self.state == AppState.PLAYING:
            self.stop_playback()

    def reset_error(self) -> None:
        if self.state == AppState.ERROR:
            if self.recorder.is_recording or self.player.is_playing:
                raise RuntimeError("Workers are still running")

            self.last_error = None
            self.machine.transition(AppState.IDLE)
