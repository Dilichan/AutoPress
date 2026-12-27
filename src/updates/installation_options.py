import logging
from enum import IntFlag
from pathlib import Path

from src.backends.autostart import AutostartManager
from src.backends.installation_shortcuts import desktop_user, shortcut_paths, write_shortcut

logger = logging.getLogger("autopress.updates")


class InstallationOptions(IntFlag):
    NONE = 0
    START_MENU = 1
    DESKTOP = 2
    AUTOSTART = 4

    @classmethod
    def parse(cls, value: str) -> "InstallationOptions":
        if len(value) != 1 or value not in "01234567":
            raise ValueError("Invalid installation options")
        return cls(int(value))


def apply_installation_options(target: Path, options: InstallationOptions) -> list[str]:
    failed = []
    shortcut_options = options & (InstallationOptions.START_MENU | InstallationOptions.DESKTOP)
    if shortcut_options:
        try:
            with desktop_user():
                for flag, path in zip(
                    (InstallationOptions.START_MENU, InstallationOptions.DESKTOP),
                    shortcut_paths(), strict=True,
                ):
                    if shortcut_options & flag:
                        write_shortcut(path, target)
        except Exception:
            logger.exception("Unable to create requested shortcuts")
            failed.append("ярлыки")

    if options & InstallationOptions.AUTOSTART:
        try:
            AutostartManager(target).enable()
        except Exception:
            logger.exception("Unable to enable requested autostart")
            failed.append("автозапуск")
    return failed
