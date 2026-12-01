from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from automation.reminder_store import ReminderError, ReminderStore


def test_reminder_persists_and_can_be_completed(tmp_path):
    path = tmp_path / "reminders.json"
    store = ReminderStore(path)
    saved = store.create(
        "Review Mia development",
        "2026-12-01T09:30:00+05:00",
        timezone_name="Asia/Karachi",
    )

    reloaded = ReminderStore(path)
    items = reloaded.list(status="pending")

    assert len(items) == 1
    assert items[0]["id"] == saved["id"]
    assert items[0]["timezone"] == "Asia/Karachi"
    assert reloaded.complete(saved["id"]) is True
    assert reloaded.list(status="completed")[0]["id"] == saved["id"]
    assert reloaded.complete("missing") is False


def test_due_reminders_are_claimed_only_once(tmp_path):
    store = ReminderStore(tmp_path / "reminders.json")
    due = store.create("Check the build", "2026-11-30T10:00:00+00:00")
    store.create("Tomorrow's review", "2026-12-01T10:00:00+00:00")

    now = datetime(2026, 11, 30, 11, 0, tzinfo=timezone.utc)
    first = store.claim_due(now=now)

    assert [item["id"] for item in first] == [due["id"]]
    assert store.claim_due(now=now) == []
    assert store.list(status="pending")[0]["claimed_at"] is not None
    assert store.list(status="pending")[0]["notified_at"] is None


def test_reminder_validates_timezone_and_requires_offset_aware_datetime(tmp_path):
    store = ReminderStore(tmp_path / "reminders.json")

    with pytest.raises(ReminderError, match="include a timezone"):
        store.create("No timezone", "2026-12-01T09:00:00")
    with pytest.raises(ReminderError, match="Unknown IANA timezone"):
        store.create("Bad timezone", "2026-12-01T09:00:00+00:00", timezone_name="Mars/Olympus")
    with pytest.raises(ReminderError, match="must not be empty"):
        store.create(" ", "2026-12-01T09:00:00+00:00")


def test_reminder_delete_is_idempotent(tmp_path):
    store = ReminderStore(tmp_path / "reminders.json")
    reminder = store.create("Delete me", "2026-12-01T09:00:00+00:00")

    assert store.delete(reminder["id"]) is True
    assert store.delete(reminder["id"]) is False
    assert store.list() == []

def test_explicit_chat_reminder_uses_user_timezone_and_relative_day(tmp_path):
    store = ReminderStore(tmp_path / "reminders.json")
    now = datetime(2026, 11, 30, 20, 0, tzinfo=ZoneInfo("Asia/Karachi"))

    reminder = store.create_from_explicit_chat_request(
        "Remind me tomorrow at 9:30 AM to review the Mia development status.",
        timezone_name="Asia/Karachi",
        now=now,
    )

    assert reminder is not None
    assert reminder["title"] == "review the Mia development status"
    assert reminder["timezone"] == "Asia/Karachi"
    due_local = datetime.fromisoformat(reminder["due_at"]).astimezone(ZoneInfo("Asia/Karachi"))
    assert due_local == datetime(2026, 12, 1, 9, 30, tzinfo=ZoneInfo("Asia/Karachi"))


def test_explicit_chat_reminder_accepts_dated_24_hour_time(tmp_path):
    store = ReminderStore(tmp_path / "reminders.json")
    now = datetime(2026, 11, 30, 10, 0, tzinfo=timezone.utc)

    reminder = store.create_from_explicit_chat_request(
        "Please remind me on 2026-12-02 at 14:15 to check the project build.",
        timezone_name="UTC",
        now=now,
    )

    assert reminder is not None
    assert reminder["title"] == "check the project build"
    assert reminder["due_at"] == "2026-12-02T14:15:00+00:00"


def test_explicit_chat_reminder_does_not_guess_ambiguous_or_past_times(tmp_path):
    store = ReminderStore(tmp_path / "reminders.json")
    now = datetime(2026, 11, 30, 20, 0, tzinfo=ZoneInfo("Asia/Karachi"))

    assert store.create_from_explicit_chat_request(
        "Remind me to review the build tomorrow morning.",
        timezone_name="Asia/Karachi",
        now=now,
    ) is None

    with pytest.raises(ReminderError, match="in the past"):
        store.create_from_explicit_chat_request(
            "Remind me today at 9:00 AM to review the build.",
            timezone_name="Asia/Karachi",
            now=now,
        )

def test_explicit_chat_reminder_accepts_action_before_day_phrase(tmp_path):
    store = ReminderStore(tmp_path / "reminders.json")
    now = datetime(2026, 11, 30, 20, 0, tzinfo=ZoneInfo("Asia/Karachi"))

    reminder = store.create_from_explicit_chat_request(
        "Remind me to review the build tomorrow at 9:30 AM.",
        timezone_name="Asia/Karachi",
        now=now,
    )

    assert reminder is not None
    assert reminder["title"] == "review the build"
    due_local = datetime.fromisoformat(reminder["due_at"]).astimezone(ZoneInfo("Asia/Karachi"))
    assert due_local == datetime(2026, 12, 1, 9, 30, tzinfo=ZoneInfo("Asia/Karachi"))

def test_notification_acknowledgment_prevents_future_claims(tmp_path):
    store = ReminderStore(tmp_path / "reminders.json")
    reminder = store.create("Send the report", "2026-11-30T10:00:00+00:00")
    now = datetime(2026, 11, 30, 11, 0, tzinfo=timezone.utc)

    claimed = store.claim_due(now=now)
    assert claimed[0]["id"] == reminder["id"]
    assert store.acknowledge_notification(reminder["id"]) is True
    assert store.list()[0]["notified_at"] is not None
    assert store.list()[0]["claimed_at"] is None
    assert store.claim_due(now=now) == []


def test_failed_notification_claim_can_be_released_and_retried(tmp_path):
    store = ReminderStore(tmp_path / "reminders.json")
    reminder = store.create("Retry this notification", "2026-11-30T10:00:00+00:00")
    now = datetime(2026, 11, 30, 11, 0, tzinfo=timezone.utc)

    assert len(store.claim_due(now=now)) == 1
    assert store.release_notification_claim(reminder["id"]) is True
    retried = store.claim_due(now=now)
    assert len(retried) == 1
    assert retried[0]["id"] == reminder["id"]


def test_stale_notification_claim_expires_after_five_minutes(tmp_path):
    store = ReminderStore(tmp_path / "reminders.json")
    reminder = store.create("Recover an expired claim", "2026-11-30T10:00:00+00:00")
    first_time = datetime(2026, 11, 30, 11, 0, tzinfo=timezone.utc)
    later_time = datetime(2026, 11, 30, 11, 6, tzinfo=timezone.utc)

    assert len(store.claim_due(now=first_time)) == 1
    retried = store.claim_due(now=later_time)
    assert len(retried) == 1
    assert retried[0]["id"] == reminder["id"]


def test_notification_acknowledgment_rejects_completed_or_missing_reminder(tmp_path):
    store = ReminderStore(tmp_path / "reminders.json")
    reminder = store.create("Complete me", "2026-11-30T10:00:00+00:00")
    assert store.complete(reminder["id"]) is True
    assert store.acknowledge_notification(reminder["id"]) is False
    assert store.release_notification_claim("missing") is False

def test_explicit_chat_reminder_rejects_nonexistent_daylight_saving_time(tmp_path):
    store = ReminderStore(tmp_path / "reminders.json")
    now = datetime(2026, 3, 7, 22, 0, tzinfo=ZoneInfo("America/New_York"))

    with pytest.raises(ReminderError, match="does not exist"):
        store.create_from_explicit_chat_request(
            "Remind me tomorrow at 2:30 AM to check the release.",
            timezone_name="America/New_York",
            now=now,
        )


def test_explicit_chat_reminder_rejects_ambiguous_daylight_saving_time(tmp_path):
    store = ReminderStore(tmp_path / "reminders.json")
    now = datetime(2026, 10, 31, 22, 0, tzinfo=ZoneInfo("America/New_York"))

    with pytest.raises(ReminderError, match="ambiguous"):
        store.create_from_explicit_chat_request(
            "Remind me tomorrow at 1:30 AM to check the release.",
            timezone_name="America/New_York",
            now=now,
        )

def test_corrupt_reminder_store_is_preserved_and_rejected(tmp_path):
    path = tmp_path / "reminders.json"
    original = "{not valid json"
    path.write_text(original, encoding="utf-8")
    store = ReminderStore(path)

    with pytest.raises(ReminderError, match="invalid JSON"):
        store.create("Do not overwrite history", "2026-12-02T09:00:00+00:00")

    assert path.read_text(encoding="utf-8") == original

