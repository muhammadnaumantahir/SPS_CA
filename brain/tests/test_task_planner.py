import json

from brain.task_planner import BrainTaskPlanner


def test_validate_compound_analysis_then_fix_plan():
    data = {
        "tasks": [
            {
                "id": "task_001",
                "instruction": "Analyze this function for the root cause of the bug.",
                "intent_class": "analysis",
                "capability_id": "CAP-003",
                "depends_on": [],
            },
            {
                "id": "task_002",
                "instruction": "Fix the bug identified by the analysis.",
                "intent_class": "bug_fixing",
                "capability_id": "CAP-005",
                "depends_on": ["task_001"],
            },
        ]
    }
    tasks = BrainTaskPlanner._validate(data, allowed_ids={f"CAP-{i:03d}" for i in range(1, 11)})
    assert [task.capability_id for task in tasks] == ["CAP-003", "CAP-005"]
    assert tasks[0].depends_on == []
    assert tasks[1].depends_on == ["task_001"]


def test_validate_rejects_capability_intent_mismatch():
    data = {
        "tasks": [
            {
                "id": "task_001",
                "instruction": "Analyze this function.",
                "intent_class": "analysis",
                "capability_id": "CAP-007",
                "depends_on": [],
            }
        ]
    }
    try:
        BrainTaskPlanner._validate(data, allowed_ids={f"CAP-{i:03d}" for i in range(1, 11)})
    except ValueError as exc:
        assert "not eligible" in str(exc)
    else:
        raise AssertionError("expected capability/intent mismatch to be rejected")

def test_validate_rejects_unbounded_task_plans_and_oversized_instructions():
    valid = {
        "id": "task_001",
        "instruction": "Inspect the function.",
        "intent_class": "analysis",
        "capability_id": "CAP-003",
        "depends_on": [],
    }
    allowed = {f"CAP-{i:03d}" for i in range(1, 11)}

    try:
        BrainTaskPlanner._validate({"tasks": [dict(valid, id=f"task_{i:03d}") for i in range(13)]}, allowed_ids=allowed)
    except ValueError as exc:
        assert "12-task safety limit" in str(exc)
    else:
        raise AssertionError("expected oversized plan to be rejected")

    try:
        BrainTaskPlanner._validate({"tasks": [dict(valid, instruction="x" * 2001)]}, allowed_ids=allowed)
    except ValueError as exc:
        assert "exceeds 2000 characters" in str(exc)
    else:
        raise AssertionError("expected oversized task instruction to be rejected")

    try:
        BrainTaskPlanner._validate({"tasks": [dict(valid, id="../escape")]}, allowed_ids=allowed)
    except ValueError as exc:
        assert "task IDs" in str(exc)
    else:
        raise AssertionError("expected malformed task ID to be rejected")

def test_generated_capability_requires_explicit_allowed_intent_metadata():
    data = {
        "tasks": [{
            "id": "task_001",
            "instruction": "Fix the parser error.",
            "intent_class": "bug_fixing",
            "capability_id": "CAP-011",
            "depends_on": [],
        }]
    }
    metadata = {
        "CAP-011": {
            "id": "CAP-011",
            "generated": True,
            "allowed_intents": ["bug_fixing"],
            "forbidden_intents": [],
        }
    }
    tasks = BrainTaskPlanner._validate(
        data,
        allowed_ids={"CAP-011"},
        capability_metadata=metadata,
    )
    assert tasks[0].capability_id == "CAP-011"


def test_generated_capability_is_rejected_when_intent_is_forbidden():
    data = {
        "tasks": [{
            "id": "task_001",
            "instruction": "Generate test cases.",
            "intent_class": "test_generation",
            "capability_id": "CAP-011",
            "depends_on": [],
        }]
    }
    metadata = {
        "CAP-011": {
            "id": "CAP-011",
            "generated": True,
            "allowed_intents": ["test_generation"],
            "forbidden_intents": ["test_generation"],
        }
    }
    try:
        BrainTaskPlanner._validate(
            data,
            allowed_ids={"CAP-011"},
            capability_metadata=metadata,
        )
    except ValueError as exc:
        assert "not eligible" in str(exc)
    else:
        raise AssertionError("expected forbidden generated capability intent to be rejected")

def test_parse_json_inside_markdown_code_fence():
    payload = {"intent": "Analyze code", "tasks": []}
    raw = "```json" + chr(10) + __import__("json").dumps(payload) + chr(10) + "```"

    assert BrainTaskPlanner._parse(raw) == payload

def test_canonical_capability_respects_explicit_forbidden_intent_metadata():
    data = {
        "tasks": [{
            "id": "task_001",
            "instruction": "Generate a Python program.",
            "intent_class": "code_generation",
            "capability_id": "CAP-001",
            "depends_on": [],
        }]
    }
    metadata = {
        "CAP-001": {
            "generated": False,
            "allowed_intents": ["code_generation"],
            "forbidden_intents": ["code_generation"],
        }
    }
    try:
        BrainTaskPlanner._validate(
            data,
            allowed_ids={"CAP-001"},
            capability_metadata=metadata,
        )
    except ValueError as exc:
        assert "explicitly forbids" in str(exc)
    else:
        raise AssertionError("expected canonical capability's forbidden intent to be enforced")


def test_canonical_capability_respects_explicit_allowed_intent_metadata():
    data = {
        "tasks": [{
            "id": "task_001",
            "instruction": "Generate a Python program.",
            "intent_class": "code_generation",
            "capability_id": "CAP-001",
            "depends_on": [],
        }]
    }
    metadata = {
        "CAP-001": {
            "generated": False,
            "allowed_intents": ["code_modification"],
            "forbidden_intents": [],
        }
    }
    try:
        BrainTaskPlanner._validate(
            data,
            allowed_ids={"CAP-001"},
            capability_metadata=metadata,
        )
    except ValueError as exc:
        assert "does not allow" in str(exc)
    else:
        raise AssertionError("expected canonical capability's allowed intent policy to be enforced")

def test_generated_capability_with_explicit_empty_allow_list_is_denied():
    data = {
        "tasks": [{
            "id": "task_001",
            "instruction": "Fix the parser defect.",
            "intent_class": "bug_fixing",
            "capability_id": "CAP-014",
            "depends_on": [],
        }]
    }
    metadata = {
        "CAP-014": {
            "generated": True,
            "allowed_intents": [],
            "forbidden_intents": [],
        }
    }
    try:
        BrainTaskPlanner._validate(
            data,
            allowed_ids={"CAP-014"},
            capability_metadata=metadata,
        )
    except ValueError as exc:
        assert "does not allow intent" in str(exc)
    else:
        raise AssertionError("explicit empty allow-list must deny every intent")


def test_capability_is_rejected_when_target_language_is_unsupported():
    data = {
        "tasks": [{
            "id": "task_001",
            "instruction": "Generate source code.",
            "intent_class": "code_generation",
            "capability_id": "CAP-001",
            "depends_on": [],
        }]
    }
    metadata = {
        "CAP-001": {
            "generated": False,
            "allowed_intents": ["code_generation"],
            "forbidden_intents": [],
            "supported_languages": ["python"],
            "status": "active",
        }
    }
    try:
        BrainTaskPlanner._validate(
            data,
            allowed_ids={"CAP-001"},
            capability_metadata=metadata,
            language="java",
        )
    except ValueError as exc:
        assert "does not support language java" in str(exc)
    else:
        raise AssertionError("unsupported target language must be rejected")

def test_canonical_empty_allow_list_uses_canonical_intent_mapping():
    data = {
        "tasks": [{
            "id": "task_001",
            "instruction": "Analyze the input parser.",
            "intent_class": "analysis",
            "capability_id": "CAP-003",
            "depends_on": [],
        }]
    }
    metadata = {
        "CAP-003": {
            "generated": False,
            "allowed_intents": [],
            "forbidden_intents": [],
            "supported_languages": ["python"],
            "status": "active",
        }
    }
    tasks = BrainTaskPlanner._validate(
        data,
        allowed_ids={"CAP-003"},
        capability_metadata=metadata,
        language="python",
    )
    assert tasks[0].capability_id == "CAP-003"

def test_planner_retries_once_with_validation_feedback():
    class FakeProvider:
        pass

    planner = BrainTaskPlanner(provider=FakeProvider(), model="test-model")
    responses = [
        json.dumps({
            "intent": "Inspect the parser",
            "reasoning": "The first draft selects an unknown capability.",
            "intent_class": "analysis",
            "tasks": [{
                "id": "task_001",
                "instruction": "Analyze the parser for defects.",
                "intent_class": "analysis",
                "capability_id": "CAP-999",
                "depends_on": [],
            }],
        }),
        json.dumps({
            "intent": "Inspect the parser",
            "reasoning": "The corrected draft uses an eligible capability.",
            "intent_class": "analysis",
            "tasks": [{
                "id": "task_001",
                "instruction": "Analyze the parser for defects.",
                "intent_class": "analysis",
                "capability_id": "CAP-003",
                "depends_on": [],
            }],
        }),
    ]
    calls = []

    def fake_query(**kwargs):
        calls.append(kwargs)
        return responses.pop(0)

    planner.llm.query = fake_query
    result = planner.plan(
        request="Analyze the parser.",
        code="def parse(value): return value",
        language="python",
        file_path="parser.py",
        intent_class="analysis",
        capability_catalog=[{
            "id": "CAP-003",
            "generated": False,
            "status": "active",
            "supported_languages": ["python"],
        }],
    )

    assert len(calls) == 2
    assert result.tasks[0].capability_id == "CAP-003"
    assert "VALIDATION ERROR" in calls[1]["instruction"]
    assert "CAP-999" in calls[1]["instruction"]


def test_planner_stops_after_one_invalid_correction_attempt():
    class FakeProvider:
        pass

    planner = BrainTaskPlanner(provider=FakeProvider(), model="test-model")
    calls = []

    def fake_query(**kwargs):
        calls.append(kwargs)
        return "not valid JSON"

    planner.llm.query = fake_query

    try:
        planner.plan(
            request="Analyze the parser.",
            code="",
            language="python",
            file_path="parser.py",
            intent_class="analysis",
            capability_catalog=[{
                "id": "CAP-003",
                "generated": False,
                "status": "active",
                "supported_languages": ["python"],
            }],
        )
    except RuntimeError as exc:
        assert "after one correction attempt" in str(exc)
    else:
        raise AssertionError("planner must stop after the bounded correction attempt")

    assert len(calls) == 2

