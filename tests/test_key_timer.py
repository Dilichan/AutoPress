from src.core.key_timer import KeyTimer, format_countdown


def test_timer_uses_absolute_deadline_and_fires_once():
    timer = KeyTimer()
    timer.start(2, 13, "editor", 10)
    assert timer.tick(11, None, own_window=True, safe=True) == (1, "running")
    assert timer.tick(12, "editor", own_window=False, safe=True) == (0, "ready")
    assert timer.tick(12.1, "editor", own_window=False, safe=True) == (0, "idle")
    assert format_countdown(360_002) == "100:00:02"


def test_timer_cancels_after_sleep_wrong_window_and_lock():
    for now, window, own, safe in [
        (7, "editor", False, True), (2, "browser", False, True),
        (2, "editor", False, False), (2, None, True, True),
    ]:
        timer = KeyTimer()
        timer.start(1, 13, "editor", 1)
        assert timer.tick(now, window, own_window=own, safe=safe) == (0, "cancelled")
