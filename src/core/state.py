from enum import StrEnum


class AppState(StrEnum):
    IDLE = "idle"
    RECORDING = "recording"
    PLAYING = "playing"
    SELECTING_MACRO = "selecting_macro"
    CONFIGURING = "configuring"
    STOPPING = "stopping"
    ERROR = "error"


ALLOWED_TRANSITIONS: dict[AppState, frozenset[AppState]] = {
    AppState.IDLE: frozenset(
        {
            AppState.RECORDING,
            AppState.PLAYING,
            AppState.SELECTING_MACRO,
            AppState.CONFIGURING,
            AppState.ERROR,
        }
    ),
    AppState.RECORDING: frozenset(
        {
            AppState.STOPPING,
            AppState.ERROR,
        }
    ),
    AppState.PLAYING: frozenset(
        {
            AppState.STOPPING,
            AppState.ERROR,
        }
    ),
    AppState.SELECTING_MACRO: frozenset(
        {
            AppState.IDLE,
            AppState.ERROR,
        }
    ),
    AppState.CONFIGURING: frozenset(
        {
            AppState.IDLE,
            AppState.ERROR,
        }
    ),
    AppState.STOPPING: frozenset(
        {
            AppState.IDLE,
            AppState.ERROR,
        }
    ),
    AppState.ERROR: frozenset(
        {
            AppState.IDLE,
            AppState.STOPPING,
        }
    ),
}


class StateMachine:
    def __init__(self) -> None:
        self._state = AppState.IDLE

    @property
    def state(self) -> AppState:
        return self._state

    def can_transition(self, target: AppState) -> bool:
        return target in ALLOWED_TRANSITIONS[self._state]

    def transition(self, target: AppState) -> None:
        if target == self._state:
            return

        if not self.can_transition(target):
            raise RuntimeError(f"Invalid state transition: {self._state} -> {target}")

        self._state = target
