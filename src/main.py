import sys
from pathlib import Path
from time import monotonic, sleep

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QDialog

from src.backends.emergency import EmergencyMonitor
from src.backends.hotkey_manager import HotkeyManager
from src.core.controller import ApplicationController
from src.core.hotkeys import HotkeyAction
from src.core.state import AppState
from src.storage.settings import AppSettings, SettingsStorage
from src.ui.macro_library import MacroLibrary
from src.ui.overlay import Overlay
from src.ui.overlay_configurator import OverlayConfigurator
from src.ui.tray import ApplicationTray


def main() -> int:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    root = Path(__file__).resolve().parents[1]
    controller = ApplicationController(root / "recordings")

    settings_storage = SettingsStorage(root / "settings.json")

    try:
        settings = settings_storage.load()
    except Exception as error:
        print(f"Settings error: {error}", flush=True)
        settings = AppSettings()

    overlay = Overlay(settings.overlay)

    library: MacroLibrary | None = None

    def restore_selection() -> None:
        controller.selected_macro = (
            controller.storage.find_by_id(settings.selected_macro)
            if settings.selected_macro
            else None
        )

    restore_selection()

    def finish_library(result: int) -> None:
        nonlocal library

        if library is None:
            return

        if result == QDialog.DialogCode.Accepted:
            settings.selected_macro = library.selected_id

        restore_selection()

        if controller.selected_macro is None:
            settings.selected_macro = None

        controller.machine.transition(AppState.IDLE)
        overlay.set_state(AppState.IDLE)

        library.deleteLater()
        library = None

        try:
            settings_storage.save(settings)
        except OSError as error:
            print(f"Settings error: {error}", flush=True)

    def open_library() -> None:
        nonlocal library

        if controller.state != AppState.IDLE:
            return

        library = MacroLibrary(
            controller.storage,
            settings.selected_macro,
        )

        controller.machine.transition(AppState.SELECTING_MACRO)
        overlay.set_state(AppState.SELECTING_MACRO)

        library.finished.connect(finish_library)
        library.open()
        library.raise_()
        library.activateWindow()

    def finish_configuration(save: bool) -> None:
        controller.machine.transition(AppState.IDLE)
        overlay.set_state(AppState.IDLE)

        if save:
            settings_storage.save(settings)

    configurator = OverlayConfigurator(
        overlay, finish_configuration
    )
    overlay.key_handler = configurator.handle_key

    previous_state = controller.state

    def emergency_stop() -> None:
        try:
            if library is not None:
                library.reject()

            if configurator.active:
                configurator.finish(False)
            controller.emergency_stop()
            print("Emergency stop requested", flush=True)
        except Exception as error:
            print(f"Emergency error: {error}", flush=True)

    emergency = EmergencyMonitor(emergency_stop)

    def handle_hotkey(action: HotkeyAction) -> None:
        try:
            if action == HotkeyAction.EXIT:
                app.quit()
                return

            if controller.state == AppState.ERROR:
                controller.reset_error()

            if action == HotkeyAction.EMERGENCY_STOP:
                emergency_stop()
                return

            if library is not None:
                if action == HotkeyAction.MACROS:
                    library.reject()
                return

            if action == HotkeyAction.MACROS:
                open_library()
                return

            if action == HotkeyAction.OVERLAY_SETTINGS:
                if controller.state == AppState.IDLE:
                    controller.machine.transition(AppState.CONFIGURING)
                    overlay.set_state(AppState.CONFIGURING)
                    configurator.start()
                elif configurator.active:
                    configurator.finish(True)
                return

            if library is not None:
                library.reject()

            if configurator.active:
                return

            if action == HotkeyAction.RECORD:
                if controller.state == AppState.IDLE:
                    controller.start_recording()
                    emergency.start()
                elif controller.state == AppState.RECORDING:
                    path = controller.stop_recording()
                    emergency.stop()
                    if path is not None:
                        settings.selected_macro = (
                            controller.storage.load(path).id
                        )
                        settings_storage.save(settings)

                    print(f"Saved: {path}", flush=True)

            elif action == HotkeyAction.PLAY:
                if controller.state == AppState.IDLE:
                    restore_selection()
                    controller.start_playback(repeat=settings.repeat_playback)
                    emergency.start()
                elif controller.state == AppState.PLAYING:
                    controller.stop_playback()

            elif action == HotkeyAction.OVERLAY_VISIBILITY:
                overlay.toggle_visibility()
                settings_storage.save(settings)

            elif action == HotkeyAction.HELP:
                overlay.toggle_hints()
                settings_storage.save(settings)
                print(
                    "Ctrl+X: Record | Ctrl+B: Play | "
                    "F12 / Ctrl+Alt+Esc: Stop",
                    flush=True,
                )

        except Exception as error:
            print(f"Error: {error}", flush=True)

    tray = ApplicationTray(
        handle_hotkey,
        root / "recordings",
    )

    def poll() -> None:
        nonlocal previous_state

        controller.poll()
        current = controller.state
        selected = controller.selected_macro
        overlay.set_selected_macro(
            selected.stem if selected is not None and selected.is_file() else None
        )
        overlay.set_state(current)

        if current != previous_state:
            tray.set_state(current)
            print(f"State: {current.value}", flush=True)
            previous_state = current

        if current not in (AppState.RECORDING, AppState.PLAYING):
            emergency.stop()

    manager = HotkeyManager(handle_hotkey)
    app.installNativeEventFilter(manager)

    conflicts = manager.register()

    if conflicts:
        print(f"Hotkey conflicts: {conflicts}", flush=True)
        manager.unregister()
        return 1

    tray.show()

    timer = QTimer()
    timer.setInterval(30)
    timer.timeout.connect(poll)
    timer.start()

    def shutdown() -> None:
        timer.stop()
        tray.close()
        if library is not None:
            library.reject()
        if configurator.active:
            configurator.finish(False)
        overlay.close()
        emergency.stop()
        manager.unregister()
        controller.emergency_stop()

        deadline = monotonic() + 5

        while controller.state == AppState.STOPPING:
            controller.poll()

            if monotonic() >= deadline:
                print("Shutdown timeout", flush=True)
                break

            sleep(0.01)

    app.aboutToQuit.connect(shutdown)

    print("Macro recorder started", flush=True)
    print("Ctrl+H: Show help", flush=True)

    try:
        return app.exec()
    finally:
        shutdown()


if __name__ == "__main__":
    sys.exit(main())






