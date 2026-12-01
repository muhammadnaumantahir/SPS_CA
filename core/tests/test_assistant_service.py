from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from models.base import LLMResponse
from core.assistant_service import SpsAssistantService
from capabilities.base import CapabilityResult
import core.assistant_service as assistant_service_module
from memory.personal_memory import PersonalMemoryStore
from automation.reminder_store import ReminderStore
from layers.layer_05_experience import ExperienceLog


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





def test_general_conversation_uses_brain_without_selecting_a_code_capability(tmp_path: Path):
    provider = FakeProvider({
        "response": "Hello! I'm Mia, your local-first personal AI assistant. How can I help?",
    })
    service = SpsAssistantService(
        registry_path="capabilities/registry.json",
        experience_path=str(tmp_path / "experience.json"),
        provider=provider,
        model="test-model",
    )
    original_code = ""

    turn = service.run_turn(
        request="Hello Mia, who are you?",
        code=original_code,
        language="unknown",
        filename="main.py",
    )

    assert turn.success is True
    assert turn.intent == "general_conversation"
    assert "I'm Mia" in turn.assistant_message
    assert turn.output_code == original_code
    assert turn.capability_results == []
    assert turn.steps == []
    assert turn.learning_context["conversation_mode"] == "general_assistant"
    assert turn.agent_run["status"] == "completed"
    assert [agent["status"] for agent in turn.agent_run["agents"]] == ["completed"] * 6
    assert turn.conversation[-1]["role"] == "assistant"
    assert turn.learning_context["m6_reflection"]["run_id"] == turn.agent_run["run_id"]
    assert "general assistant conversation" in turn.learning_context["m6_reflection"]["lesson"]
    assert len(service.reflection_store.list()) == 1


def test_general_conversation_router_does_not_capture_coding_requests():
    from brain import Brain

    assert Brain.is_general_conversation_request("Hello Mia")
    assert Brain.is_general_conversation_request("What can you help me with?")
    assert Brain.is_general_conversation_request("Build me a daily routine")
    assert Brain.is_general_conversation_request("What is a website?")
    assert not Brain.is_general_conversation_request("Create a Python script")
    assert not Brain.is_general_conversation_request("Build a website")
    assert not Brain.is_general_conversation_request("Please fix this bug")
    assert not Brain.is_general_conversation_request("What is wrong with this code?")



def test_explicit_chat_reminder_is_saved_and_confirmed_by_mia(tmp_path: Path):
    reminders = ReminderStore(tmp_path / "reminders.json")
    provider = FakeProvider({"response": "This provider response should not be used for reminder confirmation."})
    service = SpsAssistantService(
        registry_path="capabilities/registry.json",
        experience_path=str(tmp_path / "experience.json"),
        provider=provider,
        model="test-model",
        reminder_store=reminders,
    )

    turn = service.run_turn(
        request="Remind me tomorrow at 9:30 AM to review the Mia development status.",
        code="",
        language="unknown",
        filename="main.py",
        local_timezone="Asia/Karachi",
    )

    saved = reminders.list()
    assert turn.success is True
    assert turn.intent == "general_conversation"
    assert len(saved) == 1
    assert saved[0]["timezone"] == "Asia/Karachi"
    assert saved[0]["title"] == "review the Mia development status"
    assert "I've scheduled your reminder" in turn.assistant_message
    assert turn.learning_context["explicit_reminder_created"]["id"] == saved[0]["id"]
    assert [agent["status"] for agent in turn.agent_run["agents"]] == ["completed"] * 6



def test_explicit_memory_request_is_not_claimed_saved_without_memory_store(tmp_path: Path):
    provider = FakeProvider({"response": "I will remember that forever."})
    service = SpsAssistantService(
        registry_path="capabilities/registry.json",
        experience_path=str(tmp_path / "experience.json"),
        provider=provider,
        model="test-model",
        personal_memory_store=None,
    )

    turn = service.run_turn(
        request="Please remember that I prefer local models.",
        code="",
        language="unknown",
        filename="main.py",
    )

    assert turn.success is True
    assert "did not save" in turn.assistant_message.lower()
    assert "storage is not available" in turn.assistant_message.lower()
    assert turn.learning_context["explicit_memory_save_error"]
    assert turn.learning_context.get("explicit_memory_saved") is None


def test_explicit_remember_message_is_saved_and_answered_in_general_chat(tmp_path: Path):
    memories = PersonalMemoryStore(tmp_path / "personal_memories.json")
    provider = FakeProvider({
        "response": "I've saved your preference for free local Ollama models.",
    })
    service = SpsAssistantService(
        registry_path="capabilities/registry.json",
        experience_path=str(tmp_path / "experience.json"),
        provider=provider,
        model="test-model",
        personal_memory_store=memories,
    )

    turn = service.run_turn(
        request="Please remember that I prefer free local Ollama models for Mia.",
        code="",
        language="unknown",
        filename="main.py",
    )

    saved = memories.list()
    assert turn.success is True
    assert turn.intent == "general_conversation"
    assert len(saved) == 1
    assert saved[0]["category"] == "preference"
    assert turn.learning_context["explicit_memory_saved"]["id"] == saved[0]["id"]
    assert turn.learning_context["personal_memory_matches"] >= 1
    assert "saved your preference" in turn.assistant_message.lower()


def test_m3_decomposes_compound_request_and_m4_passes_dependency_outputs(tmp_path: Path, monkeypatch):
    provider = FakeProvider({
        "intent_class": "mixed",
        "intent": "Analyze the function and then fix the arithmetic bug.",
        "reasoning": "Diagnosis must inform the fix.",
        "tasks": [
            {
                "id": "task_001",
                "instruction": "Analyze the add function and identify the arithmetic defect.",
                "intent_class": "analysis",
                "capability_id": "CAP-003",
                "depends_on": [],
            },
            {
                "id": "task_002",
                "instruction": "Fix the arithmetic defect identified by task_001.",
                "intent_class": "bug_fixing",
                "capability_id": "CAP-005",
                "depends_on": ["task_001"],
            },
        ],
    })
    seen_contexts = []

    def fake_load_entry_point(template):
        def run(context):
            seen_contexts.append((template.id, context))
            if template.id == "CAP-003":
                return CapabilityResult.ok(
                    "Found that add subtracts instead of adding.",
                    findings=[{"issue": "wrong arithmetic operator"}],
                )
            return CapabilityResult.ok(
                "Changed subtraction to addition.",
                modified_code="def add(a, b):\n    return a + b\n",
            )
        return run

    monkeypatch.setattr(assistant_service_module, "load_entry_point", fake_load_entry_point)
    service = SpsAssistantService(
        registry_path="capabilities/registry.json",
        experience_path=str(tmp_path / "experience.json"),
        provider=provider,
        model="test-model",
    )

    turn = service.run_turn(
        request="Analyze this function and then fix the bug.",
        code="def add(a, b):\n    return a - b\n",
        language="python",
        filename="main.py",
    )

    assert turn.success is True
    assert [item["task_id"] for item in turn.steps] == ["task_001", "task_002"]
    assert [item["status"] for item in turn.capability_results] == ["completed", "completed"]
    assert turn.output_code == "def add(a, b):\n    return a + b\n"
    assert seen_contexts[1][0] == "CAP-005"
    assert seen_contexts[1][1].metadata["depends_on"] == ["task_001"]
    assert "Found that add subtracts instead of adding" in seen_contexts[1][1].metadata["request"]
    assert seen_contexts[1][1].metadata["dependency_results"][0]["task_id"] == "task_001"
    assert seen_contexts[1][1].metadata["dependency_results"][0]["findings"][0]["issue"] == "wrong arithmetic operator"
    assert [item["status"] for item in turn.agent_run["tasks"]] == ["completed", "completed"]
    assert turn.agent_run["tasks"][0]["findings"][0]["issue"] == "wrong arithmetic operator"



def test_m5_rejects_invalid_python_syntax_without_running_project_tests(tmp_path: Path, monkeypatch):
    provider = FakeProvider({
        "intent_class": "code_modification",
        "intent": "Update the function",
        "reasoning": "A small source change was requested.",
        "tasks": [{
            "id": "task_001",
            "instruction": "Add a guard to the function.",
            "intent_class": "code_modification",
            "capability_id": "CAP-002",
            "depends_on": [],
        }],
    })

    def fake_load_entry_point(template):
        return lambda context: CapabilityResult.ok(
            "Generated a proposed source update.",
            modified_code="def broken(:\n    return None\n",
        )

    monkeypatch.setattr(assistant_service_module, "load_entry_point", fake_load_entry_point)
    service = SpsAssistantService(
        registry_path="capabilities/registry.json",
        experience_path=str(tmp_path / "experience.json"),
        provider=provider,
        model="test-model",
    )

    turn = service.run_turn(
        request="Add a guard to this function.",
        code="def value(x):\n    return x\n",
        language="python",
        filename="main.py",
    )

    assert turn.success is False
    assert "syntax error" in turn.assistant_message.lower()
    assert turn.learning_context["m5_review"]["python_ast_syntax"] == "failed"
    assert turn.learning_context["m5_review"]["external_project_tests_run"] is False
    assert turn.output_code == "def value(x):\n    return x\n"
    assert turn.error and "invalid syntax" in turn.error.lower()
    assert turn.agent_run["status"] == "completed_with_findings"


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
    assert turn.conversation[-1]["role"] == "assistant"
    assert "could not complete" in turn.conversation[-1]["content"].lower()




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

def test_m2_retrieves_relevant_prior_m6_reflection_on_later_turn(tmp_path: Path):
    provider = FakeProvider({
        "response": "A useful parser validation lesson is to check boundary conditions before applying a transformation.",
    })
    service = SpsAssistantService(
        registry_path="capabilities/registry.json",
        experience_path=str(tmp_path / "experience.json"),
        provider=provider,
        model="test-model",
    )
    prior = service.reflection_store.record({
        "run_id": "prior-parser-run",
        "goal": "Parser validation should check boundary conditions",
        "status": "completed_with_findings",
        "tasks": [{
            "task_id": "task_001",
            "capability_id": "CAP-003",
            "instruction": "Review parser validation.",
            "status": "completed",
            "depends_on": [],
        }],
        "agents": [],
    })

    turn = service.run_turn(
        request="Tell me about parser boundary conditions.",
        code="",
        language="unknown",
        filename="main.py",
    )

    recalled = turn.learning_context["recent_m6_reflections"]
    assert any(item["run_id"] == prior["run_id"] for item in recalled)
    assert any(item["run_id"] == "prior-parser-run" for item in service.reflection_store.list())
    assert turn.learning_context["m6_reflection"]["run_id"] == turn.agent_run["run_id"]

def test_service_rebuilds_corrupt_long_term_summary_from_experience(tmp_path: Path):
    experience_path = tmp_path / "experience.json"
    experience_path.write_text(json.dumps({"tasks": [], "metrics": {}}), encoding="utf-8")
    summary_path = tmp_path / "long_term_learning.json"
    corrupt_content = "{not valid long-term json"
    summary_path.write_text(corrupt_content, encoding="utf-8")
    provider = FakeProvider({
        "response": "I can continue using the preserved Experience history.",
    })
    service = SpsAssistantService(
        registry_path="capabilities/registry.json",
        experience_path=str(experience_path),
        provider=provider,
        model="test-model",
    )

    turn = service.run_turn(
        request="What did Mia learn about parser boundaries?",
        code="",
        language="unknown",
        filename="main.py",
    )

    backup_path = summary_path.with_suffix(summary_path.suffix + ".corrupt")
    assert turn.success is True
    assert turn.learning_context["long_term_rebuilt_from_experience"] is True
    assert turn.learning_context["long_term_corrupt_backup"] == str(backup_path)
    assert backup_path.read_text(encoding="utf-8") == corrupt_content
    assert service.long_term.context()["total_tasks"] == 0

def test_corrupt_m6_reflection_store_does_not_block_chat_or_get_overwritten(tmp_path: Path):
    experience_path = tmp_path / "experience.json"
    experience_path.write_text(json.dumps({"tasks": [], "metrics": {}}), encoding="utf-8")
    reflection_path = tmp_path / "m6_reflections.json"
    corrupt_content = "{not valid reflection json"
    reflection_path.write_text(corrupt_content, encoding="utf-8")
    provider = FakeProvider({"response": "I can still answer without prior reflection context."})
    service = SpsAssistantService(
        registry_path="capabilities/registry.json",
        experience_path=str(experience_path),
        provider=provider,
        model="test-model",
    )

    turn = service.run_turn(
        request="Hello Mia, can you still help me?",
        code="",
        language="unknown",
        filename="main.py",
    )

    assert turn.success is True
    assert "I can still answer" in turn.assistant_message
    assert turn.learning_context["recent_m6_reflections"] == []
    assert "invalid JSON" in turn.learning_context["m6_reflection_error"]
    assert reflection_path.read_text(encoding="utf-8") == corrupt_content

def test_concurrent_service_instances_append_experience_without_lost_updates(tmp_path: Path):
    experience_path = tmp_path / "experience_log.json"
    services = [
        SpsAssistantService(
            registry_path="capabilities/registry.json",
            experience_path=str(experience_path),
            provider=FakeProvider({"response": "ok"}),
            model="test-model",
        )
        for _ in range(2)
    ]

    def append(index: int) -> None:
        service = services[index % len(services)]
        service._record_experience(
            request=f"Concurrent request {index}",
            language="python",
            selected_capability="CAP-003",
            success=True,
            outcome=f"Recorded result {index}",
            elapsed=0.01,
        )

    total = 48
    with ThreadPoolExecutor(max_workers=12) as executor:
        list(executor.map(append, range(total)))

    log = ExperienceLog.load_from_json(experience_path)
    identifiers = [task.id for task in log.tasks]
    requests = [task.user_request for task in log.tasks]

    assert len(log.tasks) == total
    assert len(set(identifiers)) == total
    assert set(requests) == {f"Concurrent request {index}" for index in range(total)}
    assert services[0].long_term.context()["total_tasks"] == total

