from contextlib import contextmanager
from unittest.mock import Mock

from src.updates import session


def prepare_session(monkeypatch, acquired=True, recovery_error=False):
    monkeypatch.setattr("src.updates.session.cleanup_completed_installations", lambda: 0)
    monkeypatch.setattr("src.updates.session.recover_prepared_installations", lambda: 0)
    monkeypatch.setattr("src.updates.session.ensure_no_pending_installations", lambda: None)
    events = []

    @contextmanager
    def mutex():
        events.append("acquire")
        try:
            yield acquired
        finally:
            events.append("release")

    recovery = Mock(side_effect=RuntimeError("Recovery failed") if recovery_error else None)

    monkeypatch.setattr(session, "update_mutex", mutex)
    monkeypatch.setattr(session, "recover_updates", recovery)

    return session.UpdateSession(), events, recovery


def test_session_holds_mutex(monkeypatch):
    instance, events, recovery = prepare_session(monkeypatch)

    assert instance.start()
    assert instance.active
    assert events == ["acquire"]
    recovery.assert_called_once()

    instance.close()

    assert not instance.active
    assert events == ["acquire", "release"]


def test_session_rejects_busy_mutex(monkeypatch):
    instance, events, recovery = prepare_session(monkeypatch, acquired=False)

    assert not instance.start()
    assert not instance.active
    assert events == ["acquire", "release"]
    recovery.assert_not_called()


def test_session_releases_mutex_on_error(monkeypatch):
    instance, events, recovery = prepare_session(monkeypatch, recovery_error=True)

    assert not instance.start()
    assert not instance.active
    assert events == ["acquire", "release"]
    recovery.assert_called_once()


def test_session_start_is_idempotent(monkeypatch):
    instance, events, recovery = prepare_session(monkeypatch)

    assert instance.start()
    assert instance.start()
    assert events == ["acquire"]
    recovery.assert_called_once()

    instance.close()
    instance.close()

    assert events == ["acquire", "release"]


def test_session_rejects_pending_installation(monkeypatch):
    instance, events, recovery = prepare_session(monkeypatch)

    def reject_pending():
        raise RuntimeError("Unfinished update transaction")

    monkeypatch.setattr(
        "src.updates.session.ensure_no_pending_installations",
        reject_pending,
    )

    assert not instance.start()
    assert not instance.active
