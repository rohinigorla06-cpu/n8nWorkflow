import pytest

from modules import notifications


def test_send_text_retries_then_succeeds(monkeypatch):
    calls = {"n": 0}

    def flaky(text):
        calls["n"] += 1
        if calls["n"] < 3:
            raise notifications.NotificationError("temporary failure")

    monkeypatch.setattr(notifications, "_send_telegram", flaky)
    monkeypatch.setattr(notifications.time, "sleep", lambda s: None)
    assert notifications.send_text("hello", "telegram") == "telegram"
    assert calls["n"] == 3


def test_send_text_stops_after_two_retries(monkeypatch):
    calls = {"n": 0}

    def always_fails(text):
        calls["n"] += 1
        raise notifications.NotificationError("down")

    monkeypatch.setattr(notifications, "_send_telegram", always_fails)
    monkeypatch.setattr(notifications.time, "sleep", lambda s: None)
    with pytest.raises(notifications.NotificationError):
        notifications.send_text("hello", "telegram")
    # First attempt plus two retries.
    assert calls["n"] == 3
