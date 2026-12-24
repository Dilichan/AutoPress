from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication

from src.storage.settings import OverlaySettings
from src.ui.overlay import Overlay


class OverlayConfigurator:
    def __init__(
        self,
        overlay: Overlay,
        on_finish: Callable[[bool], None],
    ) -> None:
        self.overlay = overlay
        self.on_finish = on_finish
        self._backup: OverlaySettings | None = None

    @property
    def active(self) -> bool:
        return self._backup is not None

    def start(self) -> None:
        if self.active:
            return

        self._backup = self.overlay.settings.model_copy(deep=True)

        self.overlay.setWindowFlag(
            Qt.WindowType.WindowTransparentForInput, False
        )
        self.overlay.setWindowFlag(
            Qt.WindowType.WindowDoesNotAcceptFocus, False
        )
        self.overlay.setAttribute(
            Qt.WidgetAttribute.WA_ShowWithoutActivating, False
        )

        self.overlay.show()
        self.overlay.raise_()
        self.overlay.activateWindow()
        self.overlay.setFocus()

    def finish(self, save: bool) -> None:
        backup = self._backup

        if backup is None:
            return

        settings = self.overlay.settings

        if save:
            settings.x = self.overlay.x()
            settings.y = self.overlay.y()
            screen = self.overlay.screen()
            settings.monitor = screen.name() if screen else None
        else:
            for field, value in backup.model_dump().items():
                setattr(settings, field, value)

        self._backup = None

        self.overlay.setWindowFlag(
            Qt.WindowType.WindowTransparentForInput, True
        )
        self.overlay.setWindowFlag(
            Qt.WindowType.WindowDoesNotAcceptFocus, True
        )
        self.overlay.setAttribute(
            Qt.WidgetAttribute.WA_ShowWithoutActivating, True
        )

        self.overlay.setWindowOpacity(settings.opacity)
        self.overlay.restore_position()
        self.on_finish(save)
        self.overlay.refresh()

    def handle_key(self, event: QKeyEvent) -> bool:
        if not self.active:
            return False

        key = event.key()
        settings = self.overlay.settings

        step = (
            50
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier
            else 10
        )

        directions = {
            Qt.Key.Key_Left: (-step, 0),
            Qt.Key.Key_Right: (step, 0),
            Qt.Key.Key_Up: (0, -step),
            Qt.Key.Key_Down: (0, step),
        }

        if key in directions:
            dx, dy = directions[Qt.Key(key)]
            settings.x = self.overlay.x() + dx
            settings.y = self.overlay.y() + dy

            screen = self.overlay.screen()
            settings.monitor = screen.name() if screen else None

            self.overlay.restore_position()
            settings.x = self.overlay.x()
            settings.y = self.overlay.y()

        elif key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            settings.opacity = min(
                1.0, round(settings.opacity + 0.05, 2)
            )

        elif key == Qt.Key.Key_Minus:
            settings.opacity = max(
                0.2, round(settings.opacity - 0.05, 2)
            )

        elif key == Qt.Key.Key_Tab:
            screens = QApplication.screens()
            current = self.overlay.screen()

            if screens:
                index = screens.index(current) if current in screens else -1
                target = screens[(index + 1) % len(screens)]

                settings.monitor = target.name()
                settings.x = None
                settings.y = None

                self.overlay.restore_position()

        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.finish(True)
            return True

        elif key == Qt.Key.Key_Escape:
            self.finish(False)
            return True

        else:
            return False

        self.overlay.setWindowOpacity(settings.opacity)
        self.overlay.refresh()
        return True
