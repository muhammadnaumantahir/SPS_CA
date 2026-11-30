from __future__ import annotations

import json
from pathlib import Path

from models.base import LLMResponse
from core.assistant_service import SpsAssistantService
from memory.personal_memory import PersonalMemoryStore


class FakeProvider:
    name = "test-provider"

    def __init__(self, payload: dict):
        self.payload = payload

    def is_available(self):
        return True

    def generate(self, request):
        return LLMResponse(text=json.dumps(self.payload), model=request.model or "test-model", provider=self.name)


def test_conversational_turn_uses_brain_and_persists_experience(tmp_path: Path):
    registry = Path("capabilities/registry.json")
    experience = tmp_path / "experience.json"
    provider = FakeProvider({
        "intent_class": "bug_diagnosis",
        "intent": "inspect code for a bug",
        "reasoning": "The task asks for bug diagnosis.",
        "tasks": [{"id": "task_001", "instruction": "Diagnose the arithmetic bug.", "intent_class": "bug_diagnosis", "capability_id": "CAP-004", "depends_on": []}],
    })
    service = SpsAssistantService(registry_path=str(registry), experience_path=str(experience), provider=provider, model="test-model")
    turn = service.run_turn(request="Please find the bug.", code="def add(a,b):\n    return a-b\n", language="python", filename="main.py")
    assert turn.success is True
    assert turn.steps[0]["capability_id"] == "CAP-004"
    assert turn.learning_context["experience_count"] == 0
    assert turn.agent_run["status"] == "completed"
    assert [agent["id"] for agent in turn.agent_run["agents"]] == ["M1", "M2", "M3", "M4", "M5", "M6"]
    assert all(agent["status"] == "completed" for agent in turn.agent_run["agents"])
    assert turn.as_dict()["agent_run"]["run_id"] == turn.agent_run["run_id"]
    saved = json.loads(experience.read_text(encoding="utf-8"))
    assert saved["tasks"][0]["user_request"] == "Please find the bug."



def test_brain_planning_failure_is_recorded_by_agent_team(tmp_path: Path):
    provider = FakeProvider({
        "intent_class": "bug_diagnosis",
        "intent": "unsupported plan",
        "reasoning": "The provider chose a missing capability.",
        "tasks": [{"id": "task_001", "instruction": "Inspect the bug.", "intent_class": "bug_diagnosis", "capability_id": "CAP-999", "depends_on": []}],
    })
    service = SpsAssistantService(
        registry_path="capabilities/registry.json",
        experience_path=str(tmp_path / "experience.json"),
        provider=provider,
        model="test-model",
    )

    turn = service.run_turn(
        request="Please find the bug.",
        code="def add(a, b):\n    return a - b\n",
        language="python",
        filename="main.py",
    )

    assert turn.success is False
    statuses = {agent["id"]: agent["status"] for agent in turn.agent_run["agents"]}
    assert statuses["M3"] == "failed"
    assert statuses["M4"] == "blocked"
    assert statuses["M5"] == "blocked"
    assert statuses["M6"] == "completed"
    assert turn.agent_run["status"] == "completed_with_findings"




def test_user_approved_personal_memory_is_loaded_by_context_agent(tmp_path: Path):
    memories = PersonalMemoryStore(tmp_path / "personal_memories.json")
    memories.add(
        "Prefer free local Ollama models for Mia development.",
        category="preference",
        tags=["local", "ollama", "mia"],
    )
    provider = FakeProvider({
        "intent_class": "bug_diagnosis",
        "intent": "inspect the bug in the local model setup",
        "reasoning": "The request asks for bug diagnosis.",
        "tasks": [{"id": "task_001", "instruction": "Diagnose the local model setup.", "intent_class": "bug_diagnosis", "capability_id": "CAP-004", "depends_on": []}],
    })
    service = SpsAssistantService(
        registry_path="capabilities/registry.json",
        experience_path=str(tmp_path / "experience.json"),
        provider=provider,
        model="test-model",
        personal_memory_store=memories,
    )

    turn = service.run_turn(
        request="Please find the bug in the local Ollama model setup for Mia.",
        code="def connect():\n    return None\n",
        language="python",
        filename="main.py",
    )

    m2 = next(agent for agent in turn.agent_run["agents"] if agent["id"] == "M2")
    assert "1 saved personal memories" in m2["output"]
    assert turn.learning_context["personal_memory_matches"] == 1


def test_follow_up_turn_includes_previous_conversation(tmp_path: Path):
    provider = FakeProvider({"intent_class":"code_modification","intent":"Update the function","reasoning":"The follow-up asks for a source change.","tasks":[{"id":"task_001","instruction":"Add a guard for negative values.","intent_class":"code_modification","capability_id":"CAP-002","depends_on":[]}]})
    service = SpsAssistantService(registry_path="capabilities/registry.json", experience_path=str(tmp_path / "experience.json"), provider=provider, model="test-model")
    conversation = [{"role":"user","content":"Add validation."},{"role":"assistant","content":"Done."}]
    turn = service.run_turn(request="Also handle negative values.", code="def f(x):\n    return x\n", language="python", filename="main.py", conversation=conversation)
    assert turn.success is True
    assert turn.conversation[-2]["content"] == "Also handle negative values."
