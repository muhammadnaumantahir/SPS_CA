"""Six-role agent-team orchestration for Mia.

The team is a governed task workflow, not six unconstrained model loops. Each
specialist has an explicit owner, dependency, lifecycle state and auditable
result. Model reasoning and capability execution remain behind the existing
Brain and SPS layer boundaries.
"""
from __future__ import annotations

import json
import re
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


AGENT_SPECS: tuple[dict[str, Any], ...] = (
    {
        "id": "M1",
        "name": "Coordinator",
        "mission": "Own the user objective, create the shared run and keep task ownership explicit.",
        "depends_on": [],
    },
    {
        "id": "M2",
        "name": "Memory & Context",
        "mission": "Assemble current conversation, relevant memories, code knowledge and prior experience.",
        "depends_on": ["M1"],
    },
    {
        "id": "M3",
        "name": "Planner",
        "mission": "Use the Brain to decompose the objective into ordered, dependency-aware work.",
        "depends_on": ["M2"],
    },
    {
        "id": "M4",
        "name": "Builder & Executor",
        "mission": "Delegate work to registered capabilities through existing SPS execution boundaries.",
        "depends_on": ["M3"],
    },
    {
        "id": "M5",
        "name": "Reviewer & Verifier",
        "mission": "Review reported capability outcomes, expose failed or empty results and never claim unrun tests passed.",
        "depends_on": ["M4"],
    },
    {
        "id": "M6",
        "name": "Learning & Reflection",
        "mission": "Record outcomes and lessons for future runs without self-approving risky changes.",
        "depends_on": [],
        "finalizer": True,
    },
)

_TERMINAL = {"completed", "failed", "blocked"}


class AgentTeamError(RuntimeError):
    """Raised when an agent lifecycle transition violates ownership or order."""


class MiaAgentTeam:
    """Persistent task board and lifecycle coordinator for the M1–M6 team."""

    SCHEMA_VERSION = 1

    def __init__(self, path: str | Path = "runtime/agent_runs.json", *, max_runs: int = 50) -> None:
        self.path = Path(path)
        self.max_runs = max(1, int(max_runs))
        self._lock = threading.RLock()

    @staticmethod
    def definitions() -> list[dict[str, Any]]:
        return [dict(spec) for spec in AGENT_SPECS]

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return {"schema_version": self.SCHEMA_VERSION, "runs": []}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise AgentTeamError(
                f"Agent-run history contains invalid JSON and was left untouched: {self.path}"
            ) from exc
        except OSError as exc:
            raise AgentTeamError(f"Could not read agent-run history: {exc}") from exc
        if not isinstance(data, dict) or not isinstance(data.get("runs"), list):
            raise AgentTeamError(
                f"Agent-run history has an unsupported structure and was left untouched: {self.path}"
            )
        return data

    def _save(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(data, indent=2, ensure_ascii=False, default=str) + "\n",
            encoding="utf-8",
        )
        temporary.replace(self.path)

    def create_run(self, goal: str) -> dict[str, Any]:
        goal = str(goal or "").strip()
        if not goal:
            raise ValueError("Agent-team goal must not be empty.")
        now = self._now()
        run = {
            "run_id": uuid.uuid4().hex,
            "goal": goal[:500],
            "status": "running",
            "created_at": now,
            "updated_at": now,
            "version": 1,
            "tasks": [],
            "agents": [
                {
                    **spec,
                    "status": "pending",
                    "assigned_to": spec["id"],
                    "started_at": None,
                    "completed_at": None,
                    "output": None,
                    "error": None,
                }
                for spec in AGENT_SPECS
            ],
        }
        with self._lock:
            data = self._load()
            data["schema_version"] = self.SCHEMA_VERSION
            data["runs"].append(run)
            data["runs"] = data["runs"][-self.max_runs :]
            self._save(data)
        return run

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            for run in reversed(self._load()["runs"]):
                if run.get("run_id") == run_id:
                    return run
        return None

    def list_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        limit = min(max(int(limit), 0), 100)
        with self._lock:
            runs = self._load()["runs"]
            return list(reversed(runs[-limit:])) if limit else []

    @staticmethod
    def _agent(run: dict[str, Any], agent_id: str) -> dict[str, Any]:
        for task in run.get("agents", []):
            if task.get("id") == agent_id:
                return task
        raise AgentTeamError(f"Unknown agent: {agent_id}")

    def _mutate(self, run_id: str, agent_id: str, transition: str, value: Any = None) -> dict[str, Any]:
        with self._lock:
            data = self._load()
            run = next((item for item in reversed(data["runs"]) if item.get("run_id") == run_id), None)
            if run is None:
                raise AgentTeamError(f"Unknown agent run: {run_id}")
            task = self._agent(run, agent_id)
            now = self._now()

            if task.get("assigned_to") != agent_id:
                raise AgentTeamError(f"{agent_id} does not own its assigned task.")

            if transition == "start":
                if task["status"] == "running":
                    return run
                if task["status"] != "pending":
                    raise AgentTeamError(f"{agent_id} cannot start from {task['status']}.")
                if task.get("finalizer"):
                    unfinished = [
                        item["id"] for item in run["agents"]
                        if item["id"] != agent_id and item["status"] not in _TERMINAL
                    ]
                    if unfinished:
                        raise AgentTeamError("M6 can start only after all other agents reach a terminal state.")
                else:
                    for dependency in task.get("depends_on", []):
                        dependency_task = self._agent(run, dependency)
                        if dependency_task["status"] != "completed":
                            raise AgentTeamError(
                                f"{agent_id} is waiting for {dependency} (status: {dependency_task['status']})."
                            )
                task["status"] = "running"
                task["started_at"] = now

            elif transition == "complete":
                if task["status"] != "running":
                    raise AgentTeamError(f"{agent_id} cannot complete from {task['status']}.")
                task["status"] = "completed"
                task["completed_at"] = now
                task["output"] = str(value or "")[:1200]

            elif transition == "fail":
                if task["status"] not in {"running", "pending"}:
                    raise AgentTeamError(f"{agent_id} cannot fail from {task['status']}.")
                task["status"] = "failed"
                task["completed_at"] = now
                task["error"] = str(value or "Agent failed.")[:1200]
                self._block_dependents(run, agent_id, str(value or "Upstream agent failed."))

            else:
                raise AgentTeamError(f"Unsupported transition: {transition}")

            run["updated_at"] = now
            run["version"] = int(run.get("version", 0)) + 1
            self._refresh_status(run)
            self._save(data)
            return run

    @staticmethod
    def _block_dependents(run: dict[str, Any], failed_agent_id: str, reason: str) -> None:
        blocked = {failed_agent_id}
        changed = True
        while changed:
            changed = False
            for task in run["agents"]:
                if task.get("finalizer") or task["status"] != "pending":
                    continue
                if any(dependency in blocked for dependency in task.get("depends_on", [])):
                    task["status"] = "blocked"
                    task["completed_at"] = MiaAgentTeam._now()
                    task["error"] = reason[:1200]
                    blocked.add(task["id"])
                    changed = True

    @staticmethod
    def _refresh_status(run: dict[str, Any]) -> None:
        statuses = [task["status"] for task in run["agents"]]
        if all(status in _TERMINAL for status in statuses):
            failed_or_blocked = any(status != "completed" for status in statuses)
            negative_review = any(
                task.get("id") in {"M5", "M6"} and str(task.get("output") or "").startswith("FINDINGS:")
                for task in run["agents"]
            )
            run["status"] = "completed_with_findings" if failed_or_blocked or negative_review else "completed"

    def start_agent(self, run_id: str, agent_id: str) -> dict[str, Any]:
        return self._mutate(run_id, agent_id, "start")

    def complete_agent(self, run_id: str, agent_id: str, output: str = "") -> dict[str, Any]:
        return self._mutate(run_id, agent_id, "complete", output)

    def fail_agent(self, run_id: str, agent_id: str, error: str) -> dict[str, Any]:
        return self._mutate(run_id, agent_id, "fail", error)

    def record_task_plan(self, run_id: str, tasks: list[dict[str, Any]]) -> dict[str, Any]:
        """Persist M3's validated task breakdown as individually owned M4 work."""
        if not isinstance(tasks, list) or len(tasks) > 12:
            raise AgentTeamError("M3 task plan must contain at most 12 tasks.")
        prepared: list[dict[str, Any]] = []
        seen: set[str] = set()
        for raw in tasks:
            if not isinstance(raw, dict):
                raise AgentTeamError("M3 task plan contains a malformed task.")
            task_id = str(raw.get("task_id") or raw.get("id") or "").strip()
            instruction = str(raw.get("instruction") or raw.get("reason") or "").strip()
            capability_id = str(raw.get("capability_id") or "").strip()
            dependencies = raw.get("depends_on", [])
            if not task_id or len(task_id) > 64 or not re.fullmatch(r"[A-Za-z0-9_-]+", task_id):
                raise AgentTeamError("M3 task IDs must be short and use letters, numbers, underscores or hyphens.")
            if task_id in seen or not instruction or len(instruction) > 2000 or not capability_id:
                raise AgentTeamError(f"M3 task {task_id} has duplicate identity or invalid task details.")
            if not isinstance(dependencies, list) or any(not isinstance(dep, str) for dep in dependencies):
                raise AgentTeamError(f"M3 task {task_id} has an invalid dependency list.")
            if any(dep not in seen for dep in dependencies):
                raise AgentTeamError(f"M3 task {task_id} depends on a missing or later task.")
            seen.add(task_id)
            prepared.append({
                "task_id": task_id,
                "capability_id": capability_id[:80],
                "instruction": instruction,
                "depends_on": list(dict.fromkeys(dependencies)),
                "assigned_to": "M4",
                "status": "pending",
                "started_at": None,
                "completed_at": None,
                "summary": None,
                "findings": [],
                "error": None,
            })
        with self._lock:
            data = self._load()
            run = next((item for item in reversed(data["runs"]) if item.get("run_id") == run_id), None)
            if run is None:
                raise AgentTeamError(f"Unknown agent run: {run_id}")
            m3 = self._agent(run, "M3")
            m4 = self._agent(run, "M4")
            if m3.get("status") != "completed" or m4.get("status") != "pending":
                raise AgentTeamError("M3 must complete before its task plan is recorded and M4 starts.")
            if run.get("tasks"):
                raise AgentTeamError("An M3 task plan has already been recorded for this run.")
            run["tasks"] = prepared
            run["updated_at"] = self._now()
            run["version"] = int(run.get("version", 0)) + 1
            self._save(data)
            return run

    def _mutate_task(
        self,
        run_id: str,
        task_id: str,
        transition: str,
        *,
        summary: str = "",
        error: str = "",
        findings: list[Any] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            data = self._load()
            run = next((item for item in reversed(data["runs"]) if item.get("run_id") == run_id), None)
            if run is None:
                raise AgentTeamError(f"Unknown agent run: {run_id}")
            task = next((item for item in run.get("tasks", []) if item.get("task_id") == task_id), None)
            if task is None:
                raise AgentTeamError(f"Unknown M4 task: {task_id}")
            now = self._now()
            if task.get("assigned_to") != "M4":
                raise AgentTeamError(f"M4 does not own task {task_id}.")
            if self._agent(run, "M4").get("status") != "running":
                raise AgentTeamError("M4 must be running to transition its subtasks.")
            if transition == "block" and task.get("status") == "blocked":
                return run
            if transition == "fail" and task.get("status") == "failed":
                return run

            if transition == "start":
                if task["status"] != "pending":
                    raise AgentTeamError(f"Task {task_id} cannot start from {task['status']}.")
                dependencies = {
                    item["task_id"]: item["status"]
                    for item in run.get("tasks", [])
                }
                incomplete = [dep for dep in task.get("depends_on", []) if dependencies.get(dep) != "completed"]
                if incomplete:
                    raise AgentTeamError(f"Task {task_id} is waiting for dependencies: {', '.join(incomplete)}.")
                task["status"] = "running"
                task["started_at"] = now
            elif transition == "complete":
                if task["status"] != "running":
                    raise AgentTeamError(f"Task {task_id} cannot complete from {task['status']}.")
                task["status"] = "completed"
                task["completed_at"] = now
                task["summary"] = str(summary or "")[:1200]
                task["findings"] = list(findings or [])[:20]
            elif transition in {"fail", "block"}:
                allowed_states = {"pending", "running"} if transition == "fail" else {"pending"}
                if task["status"] not in allowed_states:
                    raise AgentTeamError(f"Task {task_id} cannot {transition} from {task['status']}.")
                task["status"] = "failed" if transition == "fail" else "blocked"
                task["completed_at"] = now
                task["error"] = str(error or ("Task failed." if transition == "fail" else "Task was blocked."))[:1200]
                self._block_task_dependents(run, task_id, task["error"])
            else:
                raise AgentTeamError(f"Unsupported M4 task transition: {transition}")

            run["updated_at"] = now
            run["version"] = int(run.get("version", 0)) + 1
            self._save(data)
            return run

    @staticmethod
    def _block_task_dependents(run: dict[str, Any], failed_task_id: str, reason: str) -> None:
        blocked = {failed_task_id}
        changed = True
        while changed:
            changed = False
            for task in run.get("tasks", []):
                if task.get("status") != "pending":
                    continue
                if any(dep in blocked for dep in task.get("depends_on", [])):
                    task["status"] = "blocked"
                    task["completed_at"] = MiaAgentTeam._now()
                    task["error"] = f"Blocked by failed prerequisite: {reason}"[:1200]
                    blocked.add(task["task_id"])
                    changed = True

    def start_task(self, run_id: str, task_id: str) -> dict[str, Any]:
        return self._mutate_task(run_id, task_id, "start")

    def complete_task(
        self,
        run_id: str,
        task_id: str,
        *,
        summary: str = "",
        findings: list[Any] | None = None,
    ) -> dict[str, Any]:
        return self._mutate_task(run_id, task_id, "complete", summary=summary, findings=findings)

    def fail_task(self, run_id: str, task_id: str, error: str) -> dict[str, Any]:
        return self._mutate_task(run_id, task_id, "fail", error=error)

    def block_task(self, run_id: str, task_id: str, error: str) -> dict[str, Any]:
        return self._mutate_task(run_id, task_id, "block", error=error)

    def recover_interrupted_runs(self) -> dict[str, int]:
        """Close runs left active by a process restart and preserve an M6 audit result.

        This is startup recovery, not an attempt to resume an LLM call whose
        in-memory provider request was lost. Any nonterminal specialist work
        is marked failed/blocked; M6 records that the run was interrupted.
        """
        recovered = 0
        failed = 0
        blocked = 0
        recovered_run_ids: list[str] = []
        with self._lock:
            data = self._load()
            now = self._now()
            for run in data["runs"]:
                if run.get("status") != "running":
                    continue
                run_changed = False
                for item in run.get("tasks", []):
                    if item.get("status") not in {"running", "pending"}:
                        continue
                    interrupted_task = item.get("status") == "running"
                    item["status"] = "failed" if interrupted_task else "blocked"
                    item["completed_at"] = now
                    item["error"] = (
                        "Task execution was interrupted by a server restart; submit the objective again to retry."
                        if interrupted_task
                        else "Task was not started before the server restart."
                    )
                    self._block_task_dependents(run, item["task_id"], item["error"])
                    run_changed = True

                for task in run.get("agents", []):
                    if task.get("finalizer") or task.get("status") not in {"running", "pending"}:
                        continue
                    interrupted = task.get("status") == "running"
                    task["status"] = "failed" if interrupted else "blocked"
                    task["completed_at"] = now
                    task["error"] = (
                        "Agent process stopped before this task completed; work was not resumed automatically."
                        if interrupted
                        else "Task was not started because its agent run was interrupted by a process restart."
                    )
                    if interrupted:
                        failed += 1
                    else:
                        blocked += 1
                    self._block_dependents(run, task["id"], task["error"])
                    run_changed = True

                finalizer = next((item for item in run.get("agents", []) if item.get("finalizer")), None)
                if finalizer and finalizer.get("status") in {"pending", "running"}:
                    finalizer["status"] = "completed"
                    finalizer["started_at"] = finalizer.get("started_at") or now
                    finalizer["completed_at"] = now
                    finalizer["output"] = "FINDINGS: M6 recovered the interrupted run at startup. Incomplete agent work was not resumed; submit the objective again to retry."
                    run_changed = True

                if run_changed:
                    run["updated_at"] = now
                    run["version"] = int(run.get("version", 0)) + 1
                    self._refresh_status(run)
                    recovered += 1
                    recovered_run_ids.append(str(run.get("run_id") or ""))
            if recovered:
                self._save(data)
        return {
            "recovered_runs": recovered,
            "failed_agents": failed,
            "blocked_agents": blocked,
            "recovered_run_ids": [run_id for run_id in recovered_run_ids if run_id],
        }

    def finish_run(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            data = self._load()
            run = next((item for item in reversed(data["runs"]) if item.get("run_id") == run_id), None)
            if run is None:
                raise AgentTeamError(f"Unknown agent run: {run_id}")
            self._refresh_status(run)
            run["updated_at"] = self._now()
            self._save(data)
            return run


__all__ = ["AGENT_SPECS", "AgentTeamError", "MiaAgentTeam"]
