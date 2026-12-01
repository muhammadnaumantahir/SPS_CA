"""Lightweight persistent chat session storage for SPS-CA."""
from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class SessionStore:
    def __init__(self, path: str | Path = "runtime/sessions.json") -> None:
        self.path = Path(path)
        self._lock = threading.RLock()

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"sessions": {}}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Chat-session store contains invalid JSON and was left untouched: {self.path}"
            ) from exc
        except OSError as exc:
            raise ValueError(f"Could not read chat-session store: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("sessions"), dict):
            raise ValueError(
                f"Chat-session store has an unsupported structure and was left untouched: {self.path}"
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

    def create(self, title: str = "New chat") -> dict[str, Any]:
        session = {
            "id": uuid.uuid4().hex[:12],
            "title": title.strip() or "New chat",
            "created_at": self._now(),
            "updated_at": self._now(),
            "conversation": [],
            "code": "",
            "filename": "main.py",
            "detected_language": "unknown",
            "language_confidence": 0.0,
            "model": "",
        }
        with self._lock:
            data = self._load()
            data["sessions"][session["id"]] = session
            self._save(data)
        return session
    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            sessions = list(self._load()["sessions"].values())
        sessions.sort(key=lambda item: item.get("updated_at", ""), reverse=True)
        return [self._summary(item) for item in sessions]
    def get(self, session_id: str) -> dict[str, Any] | None:
        with self._lock:
            session = self._load()["sessions"].get(session_id)
            return dict(session) if session is not None else None
    def save(
        self,
        session_id: str,
        conversation: list[dict[str, Any]],
        code: str,
        filename: str,
        language: str,
        language_confidence: float,
        model: str,
        title: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            data = self._load()
            session = data["sessions"].get(session_id)
            if session is None:
                session = self.create(title or "New chat")
                data = self._load()
            session.update({
                "updated_at": self._now(),
                "conversation": conversation,
                "code": code,
                "filename": filename or "main.py",
                "detected_language": language,
                "language_confidence": float(language_confidence),
                "model": model or "",
            })
            if title:
                session["title"] = title.strip()[:80] or session["title"]
            elif session.get("title") == "New chat":
                user_turns = [m.get("content", "") for m in conversation if m.get("role") == "user"]
                if user_turns:
                    session["title"] = user_turns[0].strip().replace("\n", " ")[:60] or "New chat"
            data["sessions"][session_id] = session
            self._save(data)
            return dict(session)
    def search_memory(self, query: str, *, exclude_session_id: str = "", limit: int = 5, max_chars: int = 900) -> list[dict[str, Any]]:
        """Retrieve relevant excerpts from older chats using local lexical matching."""
        import re
        stop = {"about", "after", "again", "also", "and", "are", "been", "before", "because", "could", "does", "from", "have", "into", "just", "make", "more", "need", "only", "please", "should", "some", "than", "that", "them", "then", "there", "these", "they", "this", "those", "want", "what", "when", "where", "which", "with", "would", "your", "you", "hai", "hain", "kar", "kro", "krna", "ka", "ki", "ko"}
        terms = {t for t in re.findall(r"[a-zA-Z0-9_]{3,}", (query or "").lower()) if t not in stop}
        limit = min(max(int(limit), 0), 10)
        max_chars = min(max(int(max_chars), 100), 3000)
        if not terms or limit <= 0:
            return []
        ranked = []
        for sid, session in self._load().get("sessions", {}).items():
            if sid == exclude_session_id:
                continue
            title = str(session.get("title", ""))
            for index, message in enumerate(session.get("conversation", [])):
                if not isinstance(message, dict):
                    continue
                content = str(message.get("content", "")).strip()
                if not content:
                    continue
                title_terms = set(re.findall(r"[a-zA-Z0-9_]{3,}", title.lower()))
                content_terms = set(re.findall(r"[a-zA-Z0-9_]{3,}", content.lower()))
                found = terms.intersection(title_terms | content_terms)
                if not found:
                    continue
                score = len(found) / len(terms) + (0.15 if message.get("role") == "user" else 0.0)
                if terms.intersection(title_terms):
                    score += 0.1
                ranked.append((score, str(session.get("updated_at", "")), {"session_id": sid, "title": title or "Previous conversation", "role": str(message.get("role", "unknown")), "content": content[:max_chars], "message_index": index, "updated_at": session.get("updated_at", ""), "score": round(score, 4)}))
        ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
        results = []
        seen = set()
        for _, _, item in ranked:
            if item["session_id"] in seen:
                continue
            seen.add(item["session_id"])
            results.append(item)
            if len(results) >= limit:
                break
        return results
    def delete(self, session_id: str) -> bool:
        with self._lock:
            data = self._load()
            if session_id not in data["sessions"]:
                return False
            del data["sessions"][session_id]
            self._save(data)
            return True
    def _summary(session: dict[str, Any]) -> dict[str, Any]:
        messages = session.get("conversation", [])
        last = next((m for m in reversed(messages) if m.get("role") == "user"), None)
        return {
            "id": session.get("id"),
            "title": session.get("title", "New chat"),
            "created_at": session.get("created_at", ""),
            "updated_at": session.get("updated_at", ""),
            "message_count": len(messages),
            "preview": (last or {}).get("content", "")[:100],
            "detected_language": session.get("detected_language", "unknown"),
        }
