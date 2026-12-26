import platform
import signal
import sys
from pathlib import Path
from time import monotonic, sleep

from PySide6.QtCore import QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from src.backends.autostart import AutostartManager
from src.backends.desktop_context import DesktopContext
from src.backends.emergency import EmergencyMonitor
from src.backends.fps_monitor import FpsMonitor
from src.backends.hardware_monitor import HardwareMonitor
from src.backends.hotkey_manager import HotkeyManager
from src.core.controller import ApplicationController
from src.core.hotkeys import HotkeyAction
from src.core.playback_mode import PlaybackMode
from src.core.playback_parameters import PlaybackParameters
from src.core.runtime import (
    SingleInstance,
    application_root,
    configure_logging,
    configure_process_priority,
    install_exception_handlers,
    install_native_diagnostics,
)
from src.core.state import AppState
from src.storage.settings import AppSettings, KeyTimerSettings, SettingsStorage
from src.ui.activity_replay import ActivityReplay
from src.ui.activity_service import ActivityService
from src.ui.desktop_events import DesktopEvents
from src.ui.installation_controller import InstallationController
from src.ui.key_timer import KeyTimerController
from src.ui.macro_library import MacroLibrary
from src.ui.overlay import Overlay
from src.ui.overlay_configurator import OverlayConfigurator
from src.ui.playback_visualization_sync import (
    PLAYBACK_POLL_INTERVAL_MS,
    PlaybackVisualizationSync,
)
from src.ui.scenario_overlay_manager import ScenarioOverlayManager
from src.ui.settings_dialog import SettingsDialog
from src.ui.tray import ApplicationTray
from src.ui.update_controller import UpdateController
from src.updates.first_install import INSTALLED_LAUNCH, managed_executable
from src.updates.helper_ready import signal_ready
from src.updates.install_target import supports_self_update
from src.updates.manager import UpdateManager
from src.updates.removal import REMOVAL_HELPER, RemovalFailed, run_removal_helper
from src.updates.session import UpdateSession
from src.version import APP_NAME, APP_VERSION


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setQuitOnLastWindowClosed(False)

    arguments = sys.argv[1:]
    handoff = bool(arguments and arguments[0] == INSTALLED_LAUNCH)
    if handoff:
        try:
            if (
                len(arguments) != 2
                or Path(sys.executable) != managed_executable()
                or not supports_self_update()
            ):
                return 2
            signal_ready(arguments[1])
        except Exception:
            return 2

    root = application_root()

    instance = SingleInstance(root)

    if not instance.acquire(30_000 if handoff else 0):
        if instance.occupied() and not handoff:
            return 1
        QMessageBox.information(
            None,
            "AutoPress",
            "Приложение уже запущено или папка недоступна для записи.",
        )
        return 1

    logger = configure_logging(root)
    install_exception_handlers(logger)
    install_native_diagnostics(root, logger)
    logger.info("Application root: %s", root)

    try:
        configure_process_priority()
        logger.info("Process priority: ABOVE_NORMAL")
    except Exception:
        logger.exception("Failed to set process priority")
    protected_installation = supports_self_update()
    if protected_installation and "--confirm-update" not in sys.argv[1:]:
        from src.updates.startup_recovery import recover_on_startup

        try:
            if recover_on_startup():
                instance.release()
                return 0
        except Exception:
            logger.exception("Automatic startup recovery failed")
            QMessageBox.warning(
                None,
                "AutoPress",
                "Не удалось проверить или восстановить обновление. Подробности в журнале.",
            )
            instance.release()
            return 2

    controller = ApplicationController(root / "recordings")

    settings_storage = SettingsStorage(root / "settings.json")

    try:
        settings = settings_storage.load()
    except Exception as error:
        logger.exception("Settings error: %s", error)
        settings = AppSettings()

    packaged = bool(getattr(sys, "frozen", False))

    from src.updates.startup_confirmation import (
        confirm_running_update,
        confirmation_transaction,
    )

    pending_confirmation = confirmation_transaction(sys.argv[1:])
    update_session = UpdateSession()
    update_available = packaged and pending_confirmation is None
    can_update_in_place = update_available and protected_installation and update_session.start()
    managed_installation = False
    if protected_installation:
        try:
            managed_installation = Path(sys.executable) == managed_executable()
        except Exception:
            logger.exception("Unable to identify the managed installation path")

    installation = InstallationController(
        root,
        can_install=update_available and not protected_installation,
        can_remove=update_available and managed_installation,
    )

    update_manager = UpdateManager(
        current_version=APP_VERSION,
        enabled=settings.auto_check_updates and update_available,
    )

    notified_version: str | None = None

    update_controller = UpdateController(
        APP_VERSION,
        root / "updates",
        allow_download=can_update_in_place,
        portable=not protected_installation,
        install_application=installation.offer if installation.can_install else None,
    )

    overlay = Overlay(settings.overlay)
    scenario_overlay = ScenarioOverlayManager()

    library: MacroLibrary | None = None

    def restore_selection() -> None:
        controller.selected_macro = (
            controller.storage.find_by_id(settings.selected_macro)
            if settings.selected_macro
            else None
        )

    restore_selection()

    visualization_sync = PlaybackVisualizationSync(scenario_overlay)

    def refresh_scenario() -> None:
        if not settings.scenario_visible:
            scenario_overlay.hide()
            return

        if controller.selected_macro is None:
            scenario_overlay.hide()
            return

        if controller.state == AppState.RECORDING:
            scenario_overlay.hide()
            return

        try:
            if (
                controller.state in (AppState.PLAYING, AppState.STOPPING)
                and controller.playback_macro is not None
            ):
                cycle_macro, snapshot = controller.player.cycle_snapshot()
                macro = cycle_macro or controller.playback_macro
                progress = snapshot.event_index
            else:
                macro = controller.load_selected_macro()
                progress = -1

            visualization_sync.refresh(macro, progress)
            scenario_overlay.show()

        except Exception:
            scenario_overlay.hide()
            logger.exception("Scenario visualization error")

    refresh_scenario()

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

        refresh_scenario()

        library.deleteLater()
        library = None

        try:
            settings_storage.save(settings)
        except OSError as error:
            logger.exception("Settings error: %s", error)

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

    return_to_settings = False

    def reopen_settings() -> None:
        nonlocal return_to_settings

        if return_to_settings and not shutting_down:
            return_to_settings = False
            open_settings()

    def finish_configuration(save: bool) -> None:
        controller.machine.transition(AppState.IDLE)
        overlay.set_state(AppState.IDLE)

        if save:
            settings_storage.save(settings)

        if return_to_settings and not shutting_down:
            QTimer.singleShot(0, reopen_settings)

    configurator = OverlayConfigurator(overlay, finish_configuration)
    overlay.key_handler = configurator.handle_key

    previous_state = controller.state

    def emergency_stop(source: str = "Hotkey or tray") -> None:
        nonlocal return_to_settings
        return_to_settings = False
        key_timer.cancel()

        try:
            if settings_dialog is not None:
                settings_dialog.reject()

            if library is not None:
                library.reject()

            if configurator.active:
                configurator.finish(False)
            controller.emergency_stop()
            logger.info("Emergency stop requested: %s", source)
        except Exception as error:
            logger.exception("Emergency error: %s", error)

    emergency = EmergencyMonitor(
        lambda: emergency_stop("F12"),
        controller.request_playback_cancel,
    )

    settings_dialog: SettingsDialog | None = None
    activity_dialog: ActivityReplay | None = None

    def open_activity() -> None:
        nonlocal activity_dialog
        if activity_dialog is None:
            dialog = ActivityReplay(history, settings_dialog)

            def finish() -> None:
                nonlocal activity_dialog
                activity_dialog = None
                dialog.deleteLater()

            dialog.finished.connect(finish)
            activity_dialog = dialog
        activity_dialog.show()
        activity_dialog.raise_()
        activity_dialog.activateWindow()

    def open_settings() -> None:
        nonlocal settings_dialog, return_to_settings

        if controller.state != AppState.IDLE:
            return

        if settings_dialog is not None:
            return

        dialog = SettingsDialog(settings)
        dialog.activity_requested.connect(open_activity)
        if packaged:
            dialog.set_installation_state(
                installed=protected_installation,
                can_install=installation.can_install,
                can_remove=installation.can_remove,
                offer_on_startup=installation.preferences.offer_installation,
            )

            def change_installation_offer(enabled: bool) -> None:
                if not installation.set_offer_on_startup(enabled):
                    dialog.set_installation_preference(installation.preferences.offer_installation)

            dialog.offer_installation_changed.connect(change_installation_offer)

        try:
            autostart = AutostartManager()

            def refresh_autostart() -> None:
                available = autostart.available()
                enabled = autostart.enabled()

                dialog.set_autostart_state(
                    enabled,
                    available or enabled,
                    "" if available or enabled else "Требуется защищённая установка AutoPress.",
                )

            def change_autostart(enabled: bool) -> None:
                try:
                    autostart.set_enabled(enabled)
                    refresh_autostart()
                    logger.info("Windows autostart: %s", enabled)
                except Exception:
                    logger.exception("Autostart configuration failed")
                    try:
                        refresh_autostart()
                    except Exception:
                        dialog.set_autostart_state(False, False, "Не удалось проверить автозапуск.")

                    QMessageBox.warning(
                        dialog,
                        "AutoPress",
                        "Не удалось изменить автозапуск. Подробности в журнале.",
                    )

            refresh_autostart()
            dialog.autostart_changed.connect(change_autostart)

        except Exception:
            logger.exception("Autostart initialization failed")
            dialog.set_autostart_state(False, False, "Планировщик заданий недоступен.")

        settings_dialog = dialog
        overlay.settings_open = True

        controller.machine.transition(AppState.CONFIGURING)
        tray.set_state(AppState.CONFIGURING)

        accepted = False

        save_timer = QTimer(dialog)
        save_timer.setSingleShot(True)
        save_timer.setInterval(300)

        def save_settings() -> None:
            try:
                settings_storage.save(settings)
            except OSError as error:
                logger.exception("Settings save error: %s", error)

        def apply_settings() -> None:
            updated = dialog.values(settings)
            scenario_changed = settings.scenario_visible != updated.scenario_visible

            for field, value in updated.overlay.model_dump().items():
                setattr(settings.overlay, field, value)

            settings.position_variation_px = updated.position_variation_px
            settings.time_variation_percent = updated.time_variation_percent
            settings.repeat_playback = updated.repeat_playback
            settings.scenario_visible = updated.scenario_visible
            settings.auto_check_updates = updated.auto_check_updates
            settings.fps_monitor_enabled = updated.fps_monitor_enabled
            settings.hardware_metrics = updated.hardware_metrics
            settings.activity = updated.activity
            history.configure(settings.activity)
            refresh_desktop()

            overlay.setWindowOpacity(settings.overlay.opacity)
            overlay.refresh()

            tray.set_scenario_visible(settings.scenario_visible)
            tray.set_auto_update(settings.auto_check_updates)

            if scenario_changed:
                refresh_scenario()

            save_timer.start()

        save_timer.timeout.connect(save_settings)

        def reset_overlay_position() -> None:
            settings.overlay.x = None
            settings.overlay.y = None
            settings.overlay.monitor = None
            overlay.restore_position()
            save_timer.start()

        dialog.position_reset.connect(reset_overlay_position)
        dialog.changed.connect(apply_settings)

        try:
            accepted = dialog.exec() == QDialog.DialogCode.Accepted
        finally:
            save_timer.stop()
            save_settings()

            settings_dialog = None
            overlay.settings_open = False

            if controller.state == AppState.CONFIGURING:
                controller.machine.transition(AppState.IDLE)

            overlay.set_state(controller.state)
            tray.set_state(controller.state)

        if accepted and dialog.installation_action is not None:
            handle_hotkey(dialog.installation_action)
        elif accepted and dialog.edit_position:
            return_to_settings = True
            controller.machine.transition(AppState.CONFIGURING)
            overlay.set_state(AppState.CONFIGURING)
            configurator.start()

    def handle_hotkey(action: HotkeyAction) -> None:
        try:
            if action == HotkeyAction.CANCEL_KEY_TIMER:
                key_timer.cancel()
                return
            if settings_dialog is not None:
                if action == HotkeyAction.OVERLAY_SETTINGS:
                    settings_dialog.reject()
                elif action == HotkeyAction.EMERGENCY_STOP:
                    settings_dialog.reject()
                    emergency_stop()
                elif action == HotkeyAction.EXIT:
                    settings_dialog.reject()
                    app.quit()
                return

            if installation.active:
                if action in (HotkeyAction.EMERGENCY_STOP, HotkeyAction.EXIT):
                    installation.cancel()
                return

            if action == HotkeyAction.EXIT:
                app.quit()
                return

            if update_controller.active:
                if action == HotkeyAction.EMERGENCY_STOP:
                    update_controller.cancel()
                return

            if action == HotkeyAction.CHECK_UPDATES:
                if not update_available:
                    tray.notify(
                        "AutoPress",
                        "Система обновлений недоступна.",
                    )
                    return
                if controller.state == AppState.IDLE:
                    if update_manager.request_check(idle=True, manual=True):
                        tray.set_update_busy(True)
                        logger.info("Manual update check requested")
                return

            if action == HotkeyAction.TOGGLE_AUTO_UPDATE:
                if controller.state == AppState.IDLE:
                    settings.auto_check_updates = not settings.auto_check_updates
                    tray.set_auto_update(settings.auto_check_updates)
                    settings_storage.save(settings)
                    logger.info(
                        "Automatic update checks: %s",
                        settings.auto_check_updates,
                    )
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

            if action in (HotkeyAction.INSTALL_APPLICATION, HotkeyAction.UNINSTALL_APPLICATION):
                if controller.state == AppState.IDLE:
                    if action == HotkeyAction.INSTALL_APPLICATION:
                        installation.offer()
                    else:
                        installation.uninstall()
                return

            if action == HotkeyAction.MACROS:
                open_library()
                return

            if action == HotkeyAction.KEY_TIMER and controller.state == AppState.IDLE:
                key_timer.open()
                return

            if action == HotkeyAction.OVERLAY_MENU and controller.state == AppState.IDLE:
                if tray.menu.isVisible():
                    tray.menu.hide()
                else:
                    position = (
                        overlay.mapToGlobal(overlay.rect().bottomLeft())
                        if overlay.isVisible() else QCursor.pos()
                    )
                    tray.menu.popup(position)
                return

            if action == HotkeyAction.ACTIVITY_HISTORY and controller.state == AppState.IDLE:
                open_activity()
                return

            if action == HotkeyAction.SCENARIO_VISIBILITY:
                if controller.state not in (
                    AppState.IDLE,
                    AppState.PLAYING,
                    AppState.STOPPING,
                ):
                    return

                settings.scenario_visible = not settings.scenario_visible
                tray.set_scenario_visible(settings.scenario_visible)
                refresh_scenario()
                settings_storage.save(settings)
                return

            if action == HotkeyAction.OVERLAY_SETTINGS:
                if controller.state == AppState.IDLE:
                    open_settings()
                elif configurator.active:
                    configurator.finish(True)
                return

            if library is not None:
                library.reject()

            if configurator.active:
                return

            if action == HotkeyAction.RECORD:
                if controller.state == AppState.IDLE:
                    key_timer.cancel()
                    scenario_overlay.hide()
                    controller.start_recording()
                    emergency.start()
                elif controller.state == AppState.RECORDING:
                    path = controller.stop_recording()
                    emergency.stop()
                    if path is not None:
                        settings.selected_macro = controller.storage.load(path).id
                        settings_storage.save(settings)

                    refresh_scenario()
                    logger.info("Saved: %s", path)

            elif action in (HotkeyAction.PLAY, HotkeyAction.PLAY_EXACT):
                if controller.state == AppState.IDLE:
                    key_timer.cancel()
                    restore_selection()
                    mode = (
                        PlaybackMode.EXACT
                        if action == HotkeyAction.PLAY_EXACT
                        else PlaybackMode.VARIATION
                    )
                    controller.start_playback(
                        repeat=settings.repeat_playback,
                        mode=mode,
                        parameters=PlaybackParameters(
                            position_px=settings.position_variation_px,
                            time_percent=settings.time_variation_percent,
                        ),
                    )
                    emergency.start()
                    refresh_scenario()
                elif controller.state == AppState.PLAYING:
                    controller.stop_playback()

            elif action == HotkeyAction.OVERLAY_VISIBILITY:
                overlay.toggle_visibility()
                settings_storage.save(settings)

            elif action == HotkeyAction.HELP:
                overlay.toggle_hints()
                settings_storage.save(settings)
                logger.info(
                    "Ctrl+X: Record | Ctrl+B: Play | Ctrl+N: Exact | F12 / Ctrl+Alt+Esc: Stop"
                )

        except Exception as error:
            logger.exception("Application error: %s", error)

    tray = ApplicationTray(
        handle_hotkey,
        root / "recordings",
    )
    desktop = DesktopContext()
    fps = FpsMonitor()
    hardware = HardwareMonitor()
    history = ActivityService(root / "activity" / "history.sqlite3", controller.hooks, desktop)
    history.configure(settings.activity)
    desktop.refresh()
    locked = False

    def save_key_timer(values: KeyTimerSettings) -> None:
        settings.key_timer = values
        settings_storage.save(settings)

    key_timer = KeyTimerController(
        settings.key_timer, desktop,
        lambda: (controller.state == AppState.IDLE and not locked
                 and not installation.active and not update_controller.active),
        save_key_timer, tray.notify,
    )

    def show_countdown(value: str) -> None:
        if bool(value) != bool(overlay.timer_label.text()):
            if value:
                emergency.start()
            elif controller.state == AppState.IDLE:
                emergency.stop()
        overlay.timer_label.setText(f"Таймер  {value} · F12 / Ctrl+Alt+Esc" if value else "")
        overlay.timer_label.setVisible(bool(value))
        tray.cancel_timer.setVisible(bool(value))

    key_timer.changed.connect(show_countdown)

    def desktop_changed(blocked: bool) -> None:
        nonlocal locked
        locked = blocked
        key_timer.cancel()
        desktop.reset()
        history.suspend()

    desktop_events = DesktopEvents(int(overlay.winId()), desktop_changed)
    app.installNativeEventFilter(desktop_events)

    def refresh_desktop() -> None:
        desktop.refresh()
        target = desktop.last_external if desktop.own_window else desktop.current
        fps.configure(settings.fps_monitor_enabled and not locked, target)
        overlay.set_fps(fps.label)
        metrics = settings.hardware_metrics if not locked and overlay.isVisible() else []
        hardware.configure(metrics)
        overlay.set_hardware_metrics(metrics, hardware.snapshot())
        history.tick(not locked and (not settings.activity.enabled or desktop.interactive()))
        if settings.activity.enabled:
            overlay.activity_label.setText(f"История · {history.status}")
            tray.history_action.setText(f"История активности · {history.status}")
        else:
            tray.history_action.setText("История активности (Ctrl+Alt+A)")
        overlay.activity_label.setVisible(settings.activity.enabled)

    desktop_timer = QTimer()
    desktop_timer.setInterval(200)
    desktop_timer.timeout.connect(refresh_desktop)
    desktop_timer.start()
    tray.set_installation_actions(
        can_install=installation.can_install, can_remove=installation.can_remove,
    )

    def poll() -> None:
        nonlocal previous_state

        controller.poll()
        current = controller.state

        cycle_macro, snapshot = controller.player.cycle_snapshot()
        playback_states = (AppState.PLAYING, AppState.STOPPING)

        if (
            scenario_overlay.isVisible()
            and current in playback_states
            and controller.playback_macro is not None
        ):
            visualization_sync.update(
                controller.playback_macro,
                cycle_macro,
                snapshot,
            )

        elif previous_state in playback_states and current not in playback_states:
            refresh_scenario()

        if previous_state == AppState.RECORDING and current != AppState.RECORDING:
            refresh_scenario()
        selected = controller.selected_macro
        overlay.set_selected_macro(
            selected.stem if selected is not None and selected.is_file() else None
        )
        overlay.playback_mode = controller.playback_mode
        overlay.playback_cycle = snapshot.cycle
        overlay.set_state(current)

        if current != previous_state:
            tray.set_state(current)
            logger.info("State: %s", current.value)

            if current == AppState.ERROR:
                error = controller.last_error

                if error is not None:
                    logger.error(
                        "Worker failure: %s",
                        error,
                        exc_info=(
                            type(error),
                            error,
                            error.__traceback__,
                        ),
                    )
            previous_state = current

        if current not in (AppState.RECORDING, AppState.PLAYING):
            emergency.stop()

    def poll_updates() -> None:
        nonlocal notified_version

        idle = (
            controller.state == AppState.IDLE
            and not update_controller.active
            and not installation.active
        )

        result = update_manager.poll(idle=idle)
        tray.set_update_busy(update_manager.busy)

        if result is not None:
            if result.error is not None:
                if result.manual:
                    tray.notify(
                        "AutoPress",
                        "Не удалось проверить обновления. Подробности в журнале.",
                    )
            elif result.release is not None:
                version = result.release.version

                if result.manual or notified_version != version:
                    notified_version = version
                    tray.notify(
                        "Доступно обновление AutoPress",
                        f"Новая версия: {version}. Текущая версия: {APP_VERSION}.",
                    )
                    logger.info("Update available: %s", version)
                    update_controller.offer(result.release)
            else:
                logger.info("Update check completed: no updates available")

                if result.manual:
                    tray.notify(
                        "AutoPress",
                        "Доступных обновлений не найдено.",
                    )

        if update_manager.request_check(idle=idle):
            tray.set_update_busy(True)
            logger.info("Automatic update check started")

    manager = HotkeyManager(handle_hotkey)
    app.installNativeEventFilter(manager)

    conflicts = manager.register()

    if conflicts:
        logger.error("Hotkey conflicts: %s", conflicts)
        try:
            scenario_overlay.close()
        finally:
            manager.unregister()
            instance.release()
        return 1

    tray.set_scenario_visible(settings.scenario_visible)
    tray.set_auto_update(settings.auto_check_updates)
    tray.show()

    timer = QTimer()
    timer.setInterval(PLAYBACK_POLL_INTERVAL_MS)
    timer.timeout.connect(poll)
    timer.start()

    update_timer = QTimer()
    update_timer.setInterval(1000)
    update_timer.timeout.connect(poll_updates)
    update_timer.start()

    shutting_down = False

    def shutdown() -> None:
        nonlocal shutting_down, return_to_settings

        if shutting_down:
            return

        shutting_down = True
        return_to_settings = False
        logger.info("Application shutdown")
        controller.request_playback_cancel()
        key_timer.close()
        desktop_timer.stop()
        fps.close()
        hardware.close()
        if activity_dialog is not None:
            activity_dialog.close()
        try:
            history.close()
        except Exception:
            logger.error("Activity history did not finish shutting down")
        app.removeNativeEventFilter(desktop_events)
        desktop_events.close()
        timer.stop()
        update_timer.stop()

        try:
            controller.emergency_stop()
        except Exception:
            logger.exception("Emergency stop during shutdown failed")

        deadline = monotonic() + 5

        while controller.state == AppState.STOPPING:
            controller.poll()

            if monotonic() >= deadline:
                logger.error("Input shutdown timeout")
                break

            sleep(0.01)

        update_manager.close()
        update_controller.close()
        installation.close()

        if not update_controller.manager.busy:
            update_session.close()
        else:
            logger.warning("Update lifecycle retained until process exit")
        tray.close()
        if library is not None:
            library.reject()
        if configurator.active:
            configurator.finish(False)
        scenario_overlay.close()
        overlay.close()
        emergency.stop()
        manager.unregister()

    app.aboutToQuit.connect(shutdown)

    def handle_interrupt(signum, frame) -> None:
        controller.request_playback_cancel()
        app.quit()

    previous_sigint = signal.signal(signal.SIGINT, handle_interrupt)

    logger.info("%s %s started", APP_NAME, APP_VERSION)
    logger.info("OS: %s", platform.platform())
    logger.info("Python: %s", platform.python_version())
    logger.info("Architecture: %s", platform.machine())
    logger.info("Packaged: %s", getattr(sys, "frozen", False))
    logger.info("Ctrl+H: Show help | Ctrl+Alt+V: Scenario visualization")

    try:
        if pending_confirmation is not None:

            def confirm_startup() -> None:
                try:
                    confirm_running_update(pending_confirmation)
                    logger.info("Update startup confirmed")
                except Exception:
                    logger.exception("Update startup confirmation failed")
                    app.exit(2)

            QTimer.singleShot(0, confirm_startup)
        else:
            QTimer.singleShot(0, lambda: installation.offer_at_startup(arguments))

        return app.exec()
    finally:
        try:
            shutdown()
        finally:
            signal.signal(signal.SIGINT, previous_sigint)
            instance.release()


def uninstall_service(arguments: list[str]) -> int:
    if len(arguments) != 3 or arguments[0] != REMOVAL_HELPER:
        return 2

    logger = configure_logging(application_root())
    try:
        run_removal_helper(arguments[1], int(arguments[2]))
    except RemovalFailed:
        logger.exception("Uninstallation could not finish")
        app = QApplication(sys.argv)
        app.setApplicationName(APP_NAME)
        QMessageBox.warning(None, APP_NAME, "Не удалось удалить AutoPress. Подробности в журнале.")
        return 2
    except Exception:
        logger.exception("Uninstallation helper failed")
        return 2

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    QMessageBox.information(None, APP_NAME, "AutoPress удалён. Пользовательские данные сохранены.")
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--gpu-worker"]:
        from src.rendering.worker import main as gpu_worker_main

        sys.exit(gpu_worker_main())

    if REMOVAL_HELPER in sys.argv[1:]:
        sys.exit(uninstall_service(sys.argv[1:]))

    from src.updates.helper_entry import dispatch_update_helper

    helper_result = dispatch_update_helper(sys.argv[1:])
    sys.exit(main() if helper_result is None else helper_result)
