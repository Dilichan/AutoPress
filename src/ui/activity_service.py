import json
from concurrent.futures import Future
from datetime import datetime
from pathlib import Path
from time import monotonic

from src.backends.desktop_context import DesktopContext
from src.backends.hook_worker import HookWorker
from src.backends.monitors import enumerate_monitors
from src.core.activity import (
    HISTORY_WINDOW_MS,
    MONITORS,
    ActivityCapture,
    ActivityRow,
    epoch_millis,
    local_millis,
)
from src.core.activity_replay import ActivityClip
from src.storage.activity import ActivityStore
from src.storage.settings import ActivitySettings


class ActivityService:
    def __init__(self, path: Path, hooks: HookWorker, desktop: DesktopContext) -> None:
        self.store = ActivityStore(path)
        self.capture = ActivityCapture()
        self.settings = ActivitySettings()
        self.hooks, self.desktop = hooks, desktop
        self.status = "Выключена"
        self._rows: list[ActivityRow] = []
        self._write: Future[None] | None = None
        self._day = ""
        self._geometry = ""
        self._flush_at = 0.0
        self._prune_at = 0.0
        self._check_geometry_at = 0.0
        self._exclusions: frozenset[str] = frozenset()
        self._error_status: str | None = None

    def configure(self, settings: ActivitySettings) -> None:
        if self.settings == settings:
            return
        self.suspend()
        self.settings = settings.model_copy(deep=True)
        self._exclusions = frozenset(name.casefold() for name in settings.exclusions)
        self._error_status = None

    def tick(self, allowed: bool) -> None:
        now = monotonic()
        if now >= self._prune_at:
            self._prune_at = now + 60
            if self.settings.enabled or self.store.path.exists():
                self.store.prune_before(epoch_millis(datetime.now()) - HISTORY_WINDOW_MS)
        if self._write is not None and self._write.done():
            if self._write.exception() is not None:
                self._error_status = "Запись остановлена: хранилище недоступно"
            self._write = None
        if self.hooks.activity is self.capture and self.hooks.activity_error is not None:
            self._error_status = "Перехват истории недоступен"
        if not self.settings.enabled or self.settings.paused or not allowed or self._error_status:
            self.suspend()
            if self._error_status:
                self.status = self._error_status
            elif self.settings.enabled:
                self.status = "Приостановлена"
            else:
                self.status = "Выключена"
            return
        if self.hooks.activity is not self.capture or not self.hooks.is_running:
            if self.hooks.activity is self.capture and self.hooks.error is not None:
                self._error_status = self.status = "Перехват Windows недоступен"
                return
            try:
                self.hooks.set_activity(self.capture)
            except (OSError, RuntimeError, TimeoutError):
                self._error_status = self.status = "Перехват Windows недоступен"
                return
        wall = datetime.now().astimezone()
        focus = self.desktop.current
        if focus is not None and focus.executable.casefold() in self._exclusions:
            focus = None
        self.status = "Идёт запись" if focus is not None else "Ожидание внешнего окна"
        self._rows.extend(self.capture.sample(focus, wall, now))
        day = wall.date().isoformat()
        if day != self._day:
            self._day, self._geometry = day, ""
        if focus is not None and now >= self._check_geometry_at:
            self._check_geometry_at = now + 1
            try:
                geometry = json.dumps(
                    [[m.x, m.y, m.width, m.height] for m in enumerate_monitors()],
                    separators=(",", ":"),
                )
            except OSError:
                geometry = ""
            if geometry and geometry != self._geometry:
                self._geometry = geometry
                self._rows.append(ActivityRow(
                    day, local_millis(wall), MONITORS,
                    label=geometry, recorded_ms=epoch_millis(wall),
                ))
        if now >= self._flush_at or len(self._rows) >= 1000:
            self.flush()
            self._flush_at = now + 1

    def flush(self) -> None:
        if self._rows and self._write is None:
            self._write = self.store.append(self._rows)
            self._rows = []
        elif len(self._rows) > 4000:
            self._rows.clear()
            self._error_status = "Запись остановлена: хранилище недоступно"

    def suspend(self) -> None:
        self.capture.pause()
        if self.hooks.activity is self.capture:
            try:
                self.hooks.set_activity(None)
            except (OSError, RuntimeError, TimeoutError):
                self._error_status = "Перехват Windows недоступен"
        self.flush()

    def recent_replay(self, start_ms: int | None = None) -> Future[ActivityClip]:
        self.flush()
        return self.store.recent_replay(
            epoch_millis(datetime.now()), tuple(self._rows), start_ms=start_ms,
        )

    def close(self) -> None:
        self.suspend()
        if self._rows:
            self.store.append(self._rows)
            self._rows = []
        self.store.close()
