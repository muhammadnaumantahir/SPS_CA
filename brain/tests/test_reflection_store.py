from __future__ import annotations

import pytest

from brain.reflection_store import M6ReflectionStore, ReflectionStoreError


def test_m6_records_task_outcomes_as_bounded_idempotent_reflections(tmp_path):
    path = tmp_path / "m6_reflections.json"
    store = M6ReflectionStore(path)
    run = {
        "run_id": "run-001",
        "goal": "Analyze and fix the parser validation bug",
        "status": "completed_with_findings",
        "created_at": "2026-12-01T09:00:00+00:00",
        "updated_at": "2026-12-01T09:05:00+00:00",
        "tasks": [
            {
                "task_id": "task_001",
                "capability_id": "CAP-003",
                "instruction": "Diagnose the parser bug",
                "status": "completed",
                "summary": "Found a missing boundary check",
                "findings": [{"issue": "missing boundary check"}],
                "depends_on": [],
            },
            {
                "task_id": "task_002",
                "capability_id": "CAP-005",
                "instruction": "Fix the parser bug",
                "status": "failed",
                "summary": "Capability failed",
                "error": "Unsupported syntax",
                "depends_on": ["task_001"],
            },
            {
                "task_id": "task_003",
                "capability_id": "CAP-006",
                "instruction": "Regenerate parser tests",
                "status": "blocked",
                "error": "Blocked by failed prerequisite",
                "depends_on": ["task_002"],
            },
        ],
        "agents": [
            {"id": "M5", "status": "completed", "output": "FINDINGS: parser syntax not verified"},
        ],
    }

    first = store.record(run)
    second = store.record(run)
    reloaded = M6ReflectionStore(path)

    assert first["run_id"] == "run-001"
    assert first["task_counts"] == {"total": 3, "completed": 1, "failed": 1, "blocked": 1}
    assert first["task_outcomes"][0]["summary"] == "Found a missing boundary check"
    assert first["task_outcomes"][1]["error"] == "Unsupported syntax"
    assert "failed tasks" in first["lesson"]
    assert any("M5 verification" in action for action in first["next_actions"])
    assert second["id"] == first["id"]
    assert len(reloaded.list()) == 1
    assert reloaded.list()[0]["failures"][0]["capability_id"] == "CAP-005"


def test_m6_distinguishes_general_conversation_from_pre_capability_failures(tmp_path):
    store = M6ReflectionStore(tmp_path / "m6_reflections.json")
    general = store.record({
        "run_id": "chat-run",
        "goal": "Hello Mia",
        "status": "completed",
        "tasks": [],
        "agents": [{"id": "M1", "status": "completed"}],
    })
    blocked = store.record({
        "run_id": "blocked-run",
        "goal": "Fix the repository",
        "status": "completed_with_findings",
        "tasks": [],
        "agents": [{"id": "M1", "status": "failed", "error": "Software DNA blocked the request"}],
    })

    assert "general assistant conversation" in general["lesson"]
    assert "stopped before M4" in blocked["lesson"]
    assert blocked["agent_failures"][0]["agent_id"] == "M1"


def test_m6_reflection_search_uses_relevant_engineering_context(tmp_path):
    store = M6ReflectionStore(tmp_path / "m6_reflections.json")
    store.record({
        "run_id": "run-1",
        "goal": "Parser validation and boundary checking",
        "status": "completed",
        "tasks": [{
            "task_id": "task-1",
            "capability_id": "CAP-003",
            "status": "completed",
            "depends_on": [],
        }],
        "agents": [],
    })
    store.record({
        "run_id": "run-2",
        "goal": "Reminder timezone conversion",
        "status": "completed",
        "tasks": [{
            "task_id": "task-2",
            "capability_id": "CAP-014",
            "status": "completed",
            "depends_on": [],
        }],
        "agents": [],
    })

    results = store.search("parser boundary validation", limit=3)

    assert results
    assert results[0]["run_id"] == "run-1"


def test_corrupt_m6_reflection_store_is_preserved_and_rejected(tmp_path):
    path = tmp_path / "m6_reflections.json"
    original = "{not valid json"
    path.write_text(original, encoding="utf-8")
    store = M6ReflectionStore(path)

    with pytest.raises(ReflectionStoreError, match="invalid JSON"):
        store.record({"run_id": "run-1", "goal": "Do not overwrite history"})

    assert path.read_text(encoding="utf-8") == original
  
def test_m6_search_matches_task_failure_evidence_not_only_run_title(tmp_path):
    store = M6ReflectionStore(tmp_path / "m6_reflections.json")
    store.record({
        "run_id": "database-run",
        "goal": "Investigate a deployment issue",
        "status": "completed_with_findings",
        "tasks": [{
            "task_id": "task_009",
            "capability_id": "CAP-005",
            "instruction": "Check database connectivity.",
            "status": "failed",
            "summary": "Connection attempt did not complete.",
            "error": "Database connection timed out during authentication.",
            "depends_on": [],
        }],
        "agents": [],
    })

    matches = store.search("database authentication timed out", limit=3)

    assert matches
    assert matches[0]["run_id"] == "database-run"
    assert matches[0]["task_outcomes"][0]["error"].startswith("Database connection timed out")

