from src.backends.fps_monitor import fps_label


def test_fps_label_never_substitutes_for_missing_measurements():
    assert fps_label(float("nan")) == fps_label(-1) == fps_label(0) == "— FPS"
    assert fps_label(143.8) == "144 FPS"
