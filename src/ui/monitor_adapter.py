from PySide6.QtGui import QScreen

from src.backends.monitors import NativeMonitor
from src.core.monitor_geometry import MonitorGeometry


def match_monitor(
    screen: QScreen,
    monitors: list[NativeMonitor],
) -> MonitorGeometry:
    geometry = screen.geometry()
    scale = screen.devicePixelRatio()

    candidates = [
        monitor
        for monitor in monitors
        if monitor.x == geometry.x()
        and monitor.y == geometry.y()
        and abs(monitor.width - geometry.width() * scale) <= 2
        and abs(monitor.height - geometry.height() * scale) <= 2
    ]

    if len(candidates) != 1:
        raise RuntimeError(f"Cannot uniquely identify monitor: {screen.name()}")

    native = candidates[0]

    return MonitorGeometry(
        name=native.name,
        x=native.x,
        y=native.y,
        width=native.width,
        height=native.height,
        scale=scale,
        primary=native.primary,
    )
