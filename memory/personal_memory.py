"""Explicitly saved, local personal memory for Mia.

Only records deliberately added through the memory interface are persisted.
Conversation recall remains a separate source and is never auto-promoted here.
"""
from __future__ import annotations

import json
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


DEFAULT_PERSONAL_MEMORY_PATH = "runtime/personal_memories.json"
CATEGORIES = ("preference", "project", "goal", "workflow", "environment", "fact")
_STOP_WORDS = {
    "about", "after", "again", "also", "and", "are", "because", "been", "before",
    "being", "could", "does", "doing", "from", "have", "here", "into", "just",
    "like", "make", "more", "most", "need", "only", "other", "please", "should",
    "some", "than", "that", "them", "then", "there", "these", "they", "this",
    "those", "want", "what", "when", "where", "which", "with", "would", "your",
    "you", "and", "the", "for", "use", "using",
}


class PersonalMemoryStore:
    """Thread-safe JSON store for user-approved memory records."""

    SCHEMA_VERSION = 1

    def __init__(self, path: str | Path = DEFAULT_PERSONAL_MEMORY_PATH) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _tokens(value: str) -> set[str]:
        return {
            token.lower()
            for token in re.findall(r"[A-Za-z0-9_]{3,}", value or "")
            if token.lower() not in _STOP_WORDS
        }

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"schema_version": self.SCHEMA_VERSION, "memories": []}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Personal-memory store contains invalid JSON and was left untouched: {self.path}"
            ) from exc
        except OSError as exc:
            raise ValueError(f"Could not read personal-memory store: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("memories"), list):
            raise ValueError(
                f"Personal-memory store has an unsupported structure and was left untouched: {self.path}"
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

    def add(
        self,
        content: str,
        *,
        category: str = "fact",
        tags: list[str] | None = None,
        source: str = "user",
    ) -> dict[str, Any]:
        text = str(content or "").strip()
        category = str(category or "fact").strip().lower()
        if not text:
            raise ValueError("Memory content must not be empty.")
        if len(text) > 1200:
            raise ValueError("Memory content must be 1200 characters or fewer.")
        if category not in CATEGORIES:
            raise ValueError(f"Unsupported memory category: {category}")
        normalized_tags = list(dict.fromkeys(
            str(tag).strip().lower()[:40]
            for tag in (tags or [])
            if str(tag).strip()
        ))[:12]
        now = self._now()
        with self._lock:
            data = self._load()
            for item in data["memories"]:
                if item.get("category") == category and str(item.get("content", "")).casefold() == text.casefold():
                    item["tags"] = list(dict.fromkeys([*(item.get("tags") or []), *normalized_tags]))[:12]
                    item["updated_at"] = now
                    self._save(data)
                    return item
            record = {
                "id": uuid.uuid4().hex,
                "content": text,
                "category": category,
                "tags": normalized_tags,
                "source": str(source or "user")[:80],
                "created_at": now,
                "updated_at": now,
            }
            data["schema_version"] = self.SCHEMA_VERSION
            data["memories"].append(record)
            self._save(data)
            return record

    @staticmethod
    def is_explicit_chat_request(message: str) -> bool:
        """Return whether a message uses a clear remember/save command."""
        text = str(message or "").strip()
        patterns = (
            r"^(?:please\s+)?remember\s+(?:that|my|i|we|our|this)\s+.+$",
            r"^(?:please\s+)?keep\s+in\s+mind\s+that\s+.+$",
            r"^(?:please\s+)?save\s+(?:this\s+)?memory\s*:\s*.+$",
        )
        return any(re.match(pattern, text, re.IGNORECASE | re.DOTALL) for pattern in patterns)

    def save_explicit_chat_request(self, message: str) -> dict[str, Any] | None:
        """Save only clearly phrased user instructions to remember a fact.

        Deliberately does not interpret "remind me to ..." or ordinary
        statements as durable memory; scheduling is a separate feature.
        """
        text = str(message or "").strip()
        patterns = (
            r"^(?:please\s+)?remember\s+(?:that|my|i|we|our|this)\s+(?P<content>.+)$",
            r"^(?:please\s+)?keep\s+in\s+mind\s+that\s+(?P<content>.+)$",
            r"^(?:please\s+)?save\s+(?:this\s+)?memory\s*:\s*(?P<content>.+)$",
        )
        content = ""
        for pattern in patterns:
            match = re.match(pattern, text, re.IGNORECASE | re.DOTALL)
            if match:
                content = match.group("content").strip()
                break
        if not content:
            return None
        if len(content) > 1200:
            raise ValueError("The memory request exceeds 1200 characters.")
        lowered = content.lower()
        if any(token in lowered for token in ("password", "passcode", "api key", "access token", "private key", "recovery code")):
            raise ValueError("Mia does not save passwords, access tokens or recovery codes as personal memory.")

        category = "fact"
        if any(token in lowered for token in ("prefer", "preference", "always use", "avoid", "default to", "i like")):
            category = "preference"
        elif any(token in lowered for token in ("project", "repository", "repo", "application", "app ", "website")):
            category = "project"
        elif any(token in lowered for token in ("my goal", "i want to", "aim to", "long-term goal")):
            category = "goal"
        elif any(token in lowered for token in ("workflow", "branch", "commit", "development process", "coding process")):
            category = "workflow"
        elif any(token in lowered for token in ("windows", "ollama", "laptop", "desktop", "environment", "operating system")):
            category = "environment"

        tags = [
            token.lower()
            for token in re.findall(r"[A-Za-z0-9_]{3,}", content)
            if token.lower() not in _STOP_WORDS
        ][:12]
        return self.add(content, category=category, tags=tags, source="explicit_chat_request")

    def list(self, *, category: str = "", limit: int = 200) -> list[dict[str, Any]]:
        limit = min(max(int(limit), 0), 500)
        with self._lock:
            items = list(self._load()["memories"])
        if category:
            items = [item for item in items if item.get("category") == category]
        items.sort(key=lambda item: str(item.get("updated_at", "")), reverse=True)
        return items[:limit]

    def get(self, memory_id: str) -> dict[str, Any] | None:
        with self._lock:
            return next(
                (item for item in self._load()["memories"] if item.get("id") == memory_id),
                None,
            )

    def search(self, query: str, *, limit: int = 6) -> list[dict[str, Any]]:
        terms = self._tokens(query)
        if not terms:
            return []
        limit = min(max(int(limit), 0), 20)
        if limit == 0:
            return []
        ranked: list[tuple[float, str, dict[str, Any]]] = []
        with self._lock:
            items = list(self._load()["memories"])
        for item in items:
            content = str(item.get("content", ""))
            tags = " ".join(str(tag) for tag in item.get("tags", []))
            matched = terms.intersection(self._tokens(content + " " + tags))
            if not matched:
                continue
            score = len(matched) / len(terms)
            ranked.append((score, str(item.get("updated_at", "")), {
                "id": item.get("id"),
                "content": content[:1200],
                "category": item.get("category", "fact"),
                "tags": list(item.get("tags", [])),
                "source": item.get("source", "user"),
                "score": round(score, 4),
                "created_at": item.get("created_at", ""),
            }))
        ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
        return [item for _, _, item in ranked[:limit]]

    def delete(self, memory_id: str) -> bool:
        with self._lock:
            data = self._load()
            original = len(data["memories"])
            data["memories"] = [
                item for item in data["memories"]
                if item.get("id") != memory_id
            ]
            if len(data["memories"]) == original:
                return False
            self._save(data)
            return True

    def count(self) -> int:
        with self._lock:
            return len(self._load()["memories"])


__all__ = ["CATEGORIES", "DEFAULT_PERSONAL_MEMORY_PATH", "PersonalMemoryStore"]
