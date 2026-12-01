"""Persistent, bounded M6 task reflections.

Reflections are derived only from recorded agent-run outcomes. They are
engineering/workflow lessons, not personal memories and not executable actions.
"""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4


DEFAULT_REFLECTION_PATH = "runtime/m6_reflections.json"
_STOP_WORDS = {
    "about", "after", "again", "also", "and", "are", "because", "before",
    "could", "from", "have", "into", "just", "more", "need", "only",
    "please", "should", "that", "their", "there", "this", "those", "with",
    "would", "your", "you", "the", "then", "than",
}
_MAX_REFLECTIONS = 500


class ReflectionStoreError(ValueError):
    """Raised when M6 reflection data cannot be safely read or written."""


class M6ReflectionStore:
    """Store idempotent, bounded reflections from persistent M1-M6 run records."""

    SCHEMA_VERSION = 1

    def __init__(self, path: str | Path = DEFAULT_REFLECTION_PATH) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"schema_version": self.SCHEMA_VERSION, "reflections": []}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ReflectionStoreError(
                f"M6 reflection store contains invalid JSON and was left untouched: {self.path}"
            ) from exc
        except OSError as exc:
            raise ReflectionStoreError(f"Could not read M6 reflection store: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("reflections"), list):
            raise ReflectionStoreError(
                f"M6 reflection store has an unsupported structure and was left untouched: {self.path}"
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

    @staticmethod
    def _build_reflection(run: dict[str, Any]) -> dict[str, Any]:
        run_id = str(run.get("run_id") or "").strip()
        if not run_id:
            raise ReflectionStoreError("M6 cannot reflect on a run without a run_id.")
        goal = str(run.get("goal") or "Unspecified task").strip()[:500]
        tasks = [item for item in run.get("tasks", []) if isinstance(item, dict)]
        completed = [item for item in tasks if item.get("status") == "completed"]
        failed = [item for item in tasks if item.get("status") == "failed"]
        blocked = [item for item in tasks if item.get("status") == "blocked"]
        agents = [item for item in run.get("agents", []) if isinstance(item, dict)]
        m5 = next((item for item in agents if item.get("id") == "M5"), {})
        run_status = str(run.get("status") or "unknown")

        capabilities = list(dict.fromkeys(
            str(item.get("capability_id") or "")
            for item in tasks
            if item.get("capability_id")
        ))
        failure_items = [
            {
                "task_id": str(item.get("task_id") or ""),
                "capability_id": str(item.get("capability_id") or ""),
                "error": str(item.get("error") or item.get("summary") or "Task failed")[:600],
                "depends_on": list(item.get("depends_on") or []),
            }
            for item in failed
        ]
        blocked_items = [
            {
                "task_id": str(item.get("task_id") or ""),
                "depends_on": list(item.get("depends_on") or []),
                "reason": str(item.get("error") or "Prerequisite did not complete")[:600],
            }
            for item in blocked
        ]

        failed_agents = [
            {
                "agent_id": str(item.get("id") or ""),
                "error": str(item.get("error") or item.get("output") or "Agent did not complete")[:600],
            }
            for item in agents
            if item.get("status") in {"failed", "blocked"}
        ]

        if not tasks and failed_agents:
            agent_names = ", ".join(item["agent_id"] for item in failed_agents)
            lesson = (
                f"The run stopped before M4 created capability tasks; affected agent(s): {agent_names}. "
                "Resolve the earlier planning, memory or governance failure before retrying."
            )
            next_actions = ["Review the failed agent output and correct the prerequisite before starting a new run."]
        elif not tasks:
            lesson = (
                "This was a general assistant conversation; no capability execution evidence "
                "was produced. Do not infer a reusable coding capability from this run."
            )
            next_actions = []
        elif failed or blocked:
            failed_ids = ", ".join(str(item.get("task_id") or "?") for item in failed) or "none"
            blocked_ids = ", ".join(str(item.get("task_id") or "?") for item in blocked) or "none"
            lesson = (
                f"The run did not fully complete: failed tasks [{failed_ids}], blocked tasks "
                f"[{blocked_ids}]. Retry only after reviewing the recorded failure and its "
                "prerequisites; do not treat blocked tasks as executed."
            )
            next_actions = [
                "Review each failed task's error and the capability's intent/language policy.",
                "Resolve the failed prerequisite before retrying dependent tasks.",
            ]
        else:
            lesson = (
                f"All {len(completed)} planned capability task(s) completed. Reusable capability "
                "evidence was recorded, but external project tests were not run by this chat turn."
            )
            next_actions = ["Use the recorded capability outcomes as historical evidence, not as a substitute for project tests."]

        m5_output = str(m5.get("output") or "")
        if m5_output.startswith("FINDINGS:"):
            next_actions.insert(0, "Address M5 verification findings before relying on the modified source.")

        task_outcomes = [
            {
                "task_id": str(item.get("task_id") or "")[:64],
                "capability_id": str(item.get("capability_id") or "")[:80],
                "instruction": str(item.get("instruction") or "")[:400],
                "status": str(item.get("status") or "unknown"),
                "summary": str(item.get("summary") or "")[:500],
                "findings": [json.dumps(value, ensure_ascii=False, default=str)[:500] for value in list(item.get("findings") or [])[:5]],
                "error": str(item.get("error") or "")[:500],
                "depends_on": list(item.get("depends_on") or [])[:12],
            }
            for item in tasks[:12]
        ]
        tags = set(re.findall(r"[a-zA-Z0-9_]{3,}", goal.lower()))
        for capability in capabilities:
            tags.update(re.findall(r"[a-zA-Z0-9_]{3,}", capability.lower()))
        for task in task_outcomes:
            tags.update(re.findall(
                r"[a-zA-Z0-9_]{3,}",
                " ".join((task["instruction"], task["summary"], task["error"])).lower(),
            ))
        tags = sorted(tag for tag in tags if tag not in _STOP_WORDS)[:24]

        return {
            "id": uuid4().hex,
            "run_id": run_id,
            "created_at": str(run.get("updated_at") or run.get("created_at") or M6ReflectionStore._now()),
            "goal": goal,
            "run_status": run_status,
            "task_counts": {
                "total": len(tasks),
                "completed": len(completed),
                "failed": len(failed),
                "blocked": len(blocked),
            },
            "capabilities": capabilities,
            "task_outcomes": task_outcomes,
            "failures": failure_items,
            "blocked_tasks": blocked_items,
            "agent_failures": failed_agents,
            "m5_review": m5_output[:1200],
            "lesson": lesson,
            "next_actions": next_actions[:4],
            "tags": tags,
        }

    def record(self, run: dict[str, Any]) -> dict[str, Any]:
        """Persist one reflection per run; repeated M6 finalization is idempotent."""
        reflection = self._build_reflection(run)
        with self._lock:
            data = self._load()
            previous = next(
                (item for item in data["reflections"] if item.get("run_id") == reflection["run_id"]),
                None,
            )
            if previous is not None:
                return previous
            data["schema_version"] = self.SCHEMA_VERSION
            data["reflections"].append(reflection)
            data["reflections"] = data["reflections"][-_MAX_REFLECTIONS:]
            self._save(data)
        return reflection

    def list(self, *, limit: int = 20) -> list[dict[str, Any]]:
        limit = min(max(int(limit), 0), 100)
        with self._lock:
            items = list(self._load()["reflections"])
        items.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
        return items[:limit]

    def search(self, query: str, *, limit: int = 5) -> list[dict[str, Any]]:
        limit = min(max(int(limit), 0), 10)
        terms = {
            term for term in re.findall(r"[a-zA-Z0-9_]{3,}", str(query or "").lower())
            if term not in _STOP_WORDS
        }
        with self._lock:
            items = list(self._load()["reflections"])
        if not terms:
            return []
        ranked: list[tuple[float, str, dict[str, Any]]] = []
        for item in items:
            searchable = " ".join([
                str(item.get("goal") or ""),
                str(item.get("lesson") or ""),
                " ".join(str(tag) for tag in item.get("tags", [])),
                " ".join(str(cap) for cap in item.get("capabilities", [])),
                " ".join(
                    " ".join(str(task.get(key) or "") for key in ("instruction", "summary", "error"))
                    for task in item.get("task_outcomes", [])
                    if isinstance(task, dict)
                ),
            ]).lower()
            found = terms.intersection(re.findall(r"[a-zA-Z0-9_]{3,}", searchable))
            if not found:
                continue
            score = len(found) / len(terms)
            ranked.append((score, str(item.get("created_at") or ""), item))
        ranked.sort(key=lambda row: (row[0], row[1]), reverse=True)
        return [item for _, _, item in ranked[:limit]]


__all__ = ["DEFAULT_REFLECTION_PATH", "M6ReflectionStore", "ReflectionStoreError"]
