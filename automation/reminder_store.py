"""Persistent, user-created reminder queue for Mia.

This scheduler stores reminder records only. It never executes arbitrary code,
shell commands, browser actions or computer-control instructions.
"""
from __future__ import annotations

import json
import re
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


DEFAULT_REMINDER_PATH = "runtime/reminders.json"
_MAX_TITLE_LENGTH = 300


class ReminderError(ValueError):
    """Raised when a reminder request is invalid."""


class ReminderStore:
    """Thread-safe JSON reminder storage with one-time due notification claims."""

    SCHEMA_VERSION = 1

    def __init__(self, path: str | Path = DEFAULT_REMINDER_PATH) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _parse_due(value: str) -> datetime:
        try:
            due = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except (TypeError, ValueError) as exc:
            raise ReminderError("due_at must be an ISO-8601 date/time.") from exc
        if due.tzinfo is None or due.utcoffset() is None:
            raise ReminderError("due_at must include a timezone offset.")
        return due.astimezone(timezone.utc)

    @staticmethod
    def _validate_timezone(value: str) -> str:
        name = str(value or "UTC").strip()
        try:
            ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ReminderError(f"Unknown IANA timezone: {name}") from exc
        return name

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"schema_version": self.SCHEMA_VERSION, "reminders": []}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ReminderError(
                f"Reminder store contains invalid JSON and was left untouched: {self.path}"
            ) from exc
        except OSError as exc:
            raise ReminderError(f"Could not read reminder store: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("reminders"), list):
            raise ReminderError(
                f"Reminder store has an unsupported structure and was left untouched: {self.path}"
            )
        return data

    def _save(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        temporary.replace(self.path)

    def create(self, title: str, due_at: str, *, timezone_name: str = "UTC") -> dict[str, Any]:
        title = str(title or "").strip()
        if not title:
            raise ReminderError("Reminder title must not be empty.")
        if len(title) > _MAX_TITLE_LENGTH:
            raise ReminderError(f"Reminder title must be {_MAX_TITLE_LENGTH} characters or fewer.")
        due = self._parse_due(due_at)
        tz = self._validate_timezone(timezone_name)
        now = self._now()
        record = {
            "id": uuid.uuid4().hex,
            "title": title,
            "due_at": due.isoformat(),
            "timezone": tz,
            "status": "pending",
            "created_at": now,
            "updated_at": now,
            "claimed_at": None,
            "notified_at": None,
            "completed_at": None,
        }
        with self._lock:
            data = self._load()
            data["schema_version"] = self.SCHEMA_VERSION
            data["reminders"].append(record)
            data["reminders"] = data["reminders"][-1000:]
            self._save(data)
        return record

    def create_from_explicit_chat_request(
        self,
        message: str,
        *,
        timezone_name: str = "UTC",
        now: datetime | None = None,
    ) -> dict[str, Any] | None:
        """Parse a narrow, explicit reminder command from chat; never guess dates."""
        text = str(message or "").strip()
        time_pattern = r"(?P<time>\d{1,2}(?::\d{2})?\s*(?:am|pm)?)"
        date_pattern = r"(?P<when>\d{4}-\d{2}-\d{2}|today|tomorrow)"
        patterns = (
            re.compile(
                rf"^(?:please\s+)?remind\s+me\s+(?:(?:on\s+)?{date_pattern}\s+)?at\s+{time_pattern}\s+to\s+(?P<title>.+)$",
                re.IGNORECASE,
            ),
            re.compile(
                rf"^(?:please\s+)?remind\s+me\s+to\s+(?P<title>.+?)\s+(?:(?:on\s+)?{date_pattern}\s+)?at\s+{time_pattern}$",
                re.IGNORECASE,
            ),
        )
        match = next((item.match(text) for item in patterns if item.match(text)), None)
        if match is None:
            return None

        tz_name = self._validate_timezone(timezone_name)
        zone = ZoneInfo(tz_name)
        current = now or datetime.now(zone)
        if current.tzinfo is None or current.utcoffset() is None:
            raise ReminderError("Reminder parser requires a timezone-aware current time.")
        current = current.astimezone(zone)

        when = match.group("when")
        if when and when.lower() == "tomorrow":
            reminder_day = current.date() + timedelta(days=1)
        elif when and when.lower() == "today":
            reminder_day = current.date()
        elif when:
            try:
                reminder_day = datetime.strptime(when, "%Y-%m-%d").date()
            except ValueError as exc:
                raise ReminderError("Use a valid YYYY-MM-DD reminder date.") from exc
        else:
            reminder_day = current.date()

        raw_time = re.sub(r"\s+", "", match.group("time").lower())
        time_match = re.fullmatch(r"(?P<hour>\d{1,2})(?::(?P<minute>\d{2}))?(?P<ampm>am|pm)?", raw_time)
        if time_match is None:
            raise ReminderError("Use a time such as 09:30, 9am or 9:30pm.")
        hour = int(time_match.group("hour"))
        minute = int(time_match.group("minute") or 0)
        ampm = time_match.group("ampm")
        if minute > 59 or (ampm and not 1 <= hour <= 12) or (not ampm and hour > 23):
            raise ReminderError("The reminder time is invalid.")
        if ampm:
            hour = (hour % 12) + (12 if ampm == "pm" else 0)
        wall_time = datetime(
            reminder_day.year,
            reminder_day.month,
            reminder_day.day,
            hour,
            minute,
        )
        due_local = wall_time.replace(tzinfo=zone, fold=0)
        round_trip = due_local.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None)
        if round_trip != wall_time:
            raise ReminderError("That local time does not exist because of a daylight-saving clock change.")
        alternate_fold = wall_time.replace(tzinfo=zone, fold=1)
        if alternate_fold.utcoffset() != due_local.utcoffset():
            raise ReminderError("That local time is ambiguous because of a daylight-saving clock change. Use the Reminders form to select an exact local time.")
        if due_local <= current:
            raise ReminderError("That reminder time is in the past. Choose a future time.")
        title = str(match.group("title") or "").strip().rstrip(".")
        return self.create(title, due_local.isoformat(), timezone_name=tz_name)

    def list(self, *, status: str = "", limit: int = 200) -> list[dict[str, Any]]:
        limit = min(max(int(limit), 0), 500)
        with self._lock:
            items = list(self._load()["reminders"])
        if status:
            items = [item for item in items if item.get("status") == status]
        items.sort(key=lambda item: (str(item.get("due_at", "")), str(item.get("created_at", ""))))
        return items[:limit]

    def claim_due(self, *, now: datetime | None = None, limit: int = 20) -> list[dict[str, Any]]:
        """Claim due reminders once so an open dashboard can notify the user."""
        current = now or datetime.now(timezone.utc)
        if current.tzinfo is None or current.utcoffset() is None:
            raise ReminderError("The due-check time must be timezone-aware.")
        current = current.astimezone(timezone.utc)
        limit = min(max(int(limit), 0), 100)
        if limit == 0:
            return []
        claimed: list[dict[str, Any]] = []
        with self._lock:
            data = self._load()
            for item in sorted(data["reminders"], key=lambda row: str(row.get("due_at", ""))):
                if len(claimed) >= limit:
                    break
                if item.get("status") != "pending" or item.get("notified_at"):
                    continue
                claimed_at = item.get("claimed_at")
                if claimed_at:
                    try:
                        previous_claim = self._parse_due(str(claimed_at))
                    except ReminderError:
                        previous_claim = current - timedelta(minutes=5)
                    if current - previous_claim < timedelta(minutes=5):
                        continue
                try:
                    due = self._parse_due(str(item.get("due_at", "")))
                except ReminderError:
                    continue
                if due > current:
                    continue
                item["claimed_at"] = current.isoformat()
                item["updated_at"] = current.isoformat()
                claimed.append(dict(item))
            if claimed:
                self._save(data)
        return claimed

    def acknowledge_notification(self, reminder_id: str) -> bool:
        """Mark a reminder as notified only after the browser shows its notification."""
        with self._lock:
            data = self._load()
            item = next((row for row in data["reminders"] if row.get("id") == reminder_id), None)
            if item is None or item.get("status") != "pending":
                return False
            if not item.get("notified_at"):
                now = self._now()
                item["notified_at"] = now
                item["claimed_at"] = None
                item["updated_at"] = now
                self._save(data)
            return True

    def release_notification_claim(self, reminder_id: str) -> bool:
        """Release a failed browser notification so a later poll can retry it."""
        with self._lock:
            data = self._load()
            item = next((row for row in data["reminders"] if row.get("id") == reminder_id), None)
            if item is None or item.get("status") != "pending" or item.get("notified_at"):
                return False
            if item.get("claimed_at"):
                item["claimed_at"] = None
                item["updated_at"] = self._now()
                self._save(data)
            return True

    def complete(self, reminder_id: str) -> bool:
        with self._lock:
            data = self._load()
            item = next((row for row in data["reminders"] if row.get("id") == reminder_id), None)
            if item is None:
                return False
            if item.get("status") != "completed":
                now = self._now()
                item["status"] = "completed"
                item["completed_at"] = now
                item["updated_at"] = now
                self._save(data)
            return True

    def delete(self, reminder_id: str) -> bool:
        with self._lock:
            data = self._load()
            original = len(data["reminders"])
            data["reminders"] = [row for row in data["reminders"] if row.get("id") != reminder_id]
            if len(data["reminders"]) == original:
                return False
            self._save(data)
            return True


__all__ = ["DEFAULT_REMINDER_PATH", "ReminderError", "ReminderStore"]
