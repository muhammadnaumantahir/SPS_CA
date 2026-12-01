import json
from types import SimpleNamespace

import pytest

from layers.layer_08_evolution.controlled_evolution import ControlledEvolutionEngine
from layers.layer_08_evolution.models import CapabilityPlan, EvolutionRecord, EvolutionTrigger, GeneratedCapabilityFiles, TestRunResult
from layers.layer_02_governance.models import DecisionStatus
from layers.capability_registry import CapabilityRegistryManager


class FakeLLM:
    def query(self, **kwargs):
        return (
            "from capabilities.base import CapabilityContext, CapabilityResult\n\n"
            "SUPPORTED_LANGUAGES = ['python']\n"
            "TRIGGER_PATTERN = 'example_gap'\n\n"
            "def run(context: CapabilityContext) -> CapabilityResult:\n"
            "    if context.language not in SUPPORTED_LANGUAGES:\n"
            "        return CapabilityResult.ok(summary='unsupported')\n"
            "    if not context.code.strip():\n"
            "        return CapabilityResult.fail(error='empty input')\n"
            "    return CapabilityResult.ok(summary='candidate', modified_code=context.code + '\\n# improved')\n"
        )


def test_generated_ids_start_at_cap011(tmp_path):
    seeds = tmp_path / 'seeds'
    generated = tmp_path / 'generated'
    (seeds / 'cap_010_project_operations').mkdir(parents=True)
    (seeds / 'cap_010_project_operations' / 'metadata.json').write_text(
        json.dumps({'id': 'CAP-010'}), encoding='utf-8'
    )
    engine = ControlledEvolutionEngine(
        seeds_dir=str(seeds), generated_dir=str(generated), registry_path=str(tmp_path / 'registry.json'), llm=FakeLLM()
    )
    assert engine.next_capability_id() == 'CAP-011'


def test_candidate_contract_rejects_execution_primitives():
    with pytest.raises(ValueError):
        ControlledEvolutionEngine._validate_candidate_source(
            "import subprocess\n"
            "SUPPORTED_LANGUAGES=['python']\nTRIGGER_PATTERN='x'\n"
            "def run(context):\n    return None\n"
        )


def test_candidate_contract_requires_run():
    with pytest.raises(ValueError):
        ControlledEvolutionEngine._validate_candidate_source(
            "SUPPORTED_LANGUAGES=['python']\nTRIGGER_PATTERN='x'\n"
        )

def _candidate(plan):
    source = (
        "from capabilities.base import CapabilityContext, CapabilityResult\n"
        "SUPPORTED_LANGUAGES = ['python']\n"
        "TRIGGER_PATTERN = 'example_gap'\n"
        "def run(context: CapabilityContext) -> CapabilityResult:\n"
        "    if not context.code.strip():\n"
        "        return CapabilityResult.fail(error='empty input')\n"
        "    return CapabilityResult.ok(summary='candidate')\n"
    )
    return GeneratedCapabilityFiles(
        capability_code=source,
        tests_code="def test_candidate_contract():\n    assert True\n",
        metadata={
            "id": plan.capability_id,
            "name": plan.name,
            "version": "1.0.0",
            "description": plan.description,
            "entry_point": plan.entry_point,
            "origin": "generated",
            "status": "active",
            "supported_languages": ["python"],
            "target_languages": ["python"],
            "generated": True,
            "allowed_intents": ["bug_fixing"],
            "forbidden_intents": ["test_generation"],
            "intent_class": "bug_fixing",
            "tags": ["generated", "example"],
        },
        readme="Generated candidate test.",
    )


def _promotion_engine(tmp_path):
    engine = ControlledEvolutionEngine(
        seeds_dir=str(tmp_path / "seeds"),
        generated_dir=str(tmp_path / "generated"),
        registry_path=str(tmp_path / "capabilities_registry.json"),
        evaluation_dir=str(tmp_path / "evaluation"),
        llm=FakeLLM(),
    )
    engine.test_capability = lambda *args, **kwargs: TestRunResult(
        passed=True,
        tests_run=3,
        tests_failed=0,
        coverage_percent=90.0,
    )
    engine.governance_gate.make_decision = lambda **kwargs: SimpleNamespace(decision=DecisionStatus.AUTO_APPROVED)
    engine.dna_evidence = {}
    def fake_dna_check(*args, **kwargs):
        engine.dna_evidence.update(kwargs)
        return SimpleNamespace(
            allowed=True,
            checked_rule_ids=["DNA-001"],
            violated_hard_rules=[],
            warnings=[],
        )
    engine.dna.check_action = fake_dna_check
    return engine


def test_promote_candidate_registers_in_canonical_capability_registry(tmp_path):
    engine = _promotion_engine(tmp_path)
    plan = CapabilityPlan(
        capability_id="CAP-011",
        name="Example Handler",
        description="A reusable test candidate.",
        entry_point="capabilities.generated.cap_011.capability.run",
        supported_languages=["python"],
        trigger_pattern="example_gap",
        provenance={"allowed_intents": ["bug_fixing"], "forbidden_intents": ["test_generation"]},
    )

    result = engine.promote_candidate(plan, _candidate(plan), project_root=str(tmp_path))

    registry = CapabilityRegistryManager(str(tmp_path / "capabilities_registry.json"))
    promoted = registry.get_capability("CAP-011")
    raw = json.loads((tmp_path / "capabilities_registry.json").read_text(encoding="utf-8"))

    assert result["promoted"] is True
    assert result["registered"] is True
    assert engine.dna_evidence["sandboxed"] is False
    assert engine.dna_evidence["controlled_execution"] is True
    assert "disposable_project_copy_with_timeout" in result["validation_boundary"]
    assert "not OS-level" in result["validation_boundary"]
    assert promoted is not None
    assert promoted.allowed_intents == ["bug_fixing"]
    assert promoted.forbidden_intents == ["test_generation"]
    assert len(raw["capabilities"]) == 1
    assert "CAP-011" not in raw


def test_promote_candidate_rolls_back_when_governance_is_pending(tmp_path):
    engine = _promotion_engine(tmp_path)
    engine.governance_gate.make_decision = lambda **kwargs: SimpleNamespace(decision=DecisionStatus.PENDING_HUMAN_REVIEW)
    plan = CapabilityPlan(
        capability_id="CAP-011",
        name="Example Handler",
        description="Requires human governance approval.",
        entry_point="capabilities.generated.cap_011.capability.run",
        supported_languages=["python"],
        trigger_pattern="example_gap",
        provenance={"allowed_intents": ["bug_fixing"]},
    )

    result = engine.promote_candidate(plan, _candidate(plan), project_root=str(tmp_path))

    registry = CapabilityRegistryManager(str(tmp_path / "capabilities_registry.json"))
    module_dir = tmp_path / "generated" / "cap_011"
    assert result["promoted"] is False
    assert result["registered"] is False
    assert result["rolled_back"] is True
    assert module_dir.exists() is False
    assert registry.get_capability("CAP-011") is None

def test_promote_candidate_rejects_existing_registry_id_without_overwriting_files(tmp_path):
    engine = _promotion_engine(tmp_path)
    registry_path = tmp_path / "capabilities_registry.json"
    manager = CapabilityRegistryManager(str(registry_path))
    assert manager.register_from_dict({
        "id": "CAP-011",
        "name": "Existing capability",
        "description": "Already registered.",
        "type": "transformation",
        "entry_point": "capabilities.generated.cap_011.capability.run",
        "supported_languages": ["python"],
        "generated": True,
        "status": "active",
        "allowed_intents": ["bug_fixing"],
        "forbidden_intents": ["test_generation"],
        "intent_class": "bug_fixing",
    })
    candidate_dir = tmp_path / "generated" / "cap_011"
    candidate_dir.mkdir(parents=True)
    marker = candidate_dir / "keep.txt"
    marker.write_text("do not overwrite", encoding="utf-8")
    plan = CapabilityPlan(
        capability_id="CAP-011",
        name="Duplicate Handler",
        description="This ID is already active.",
        entry_point="capabilities.generated.cap_011.capability.run",
        supported_languages=["python"],
        trigger_pattern="example_gap",
    )

    with pytest.raises(ValueError, match="already registered"):
        engine.promote_candidate(plan, _candidate(plan), project_root=str(tmp_path))

    assert marker.read_text(encoding="utf-8") == "do not overwrite"


def test_promote_candidate_rejects_empty_or_conflicting_intent_policy_before_writing(tmp_path):
    engine = _promotion_engine(tmp_path)
    plan = CapabilityPlan(
        capability_id="CAP-011",
        name="Invalid Policy Handler",
        description="Invalid allow list must not be promoted.",
        entry_point="capabilities.generated.cap_011.capability.run",
        supported_languages=["python"],
        trigger_pattern="example_gap",
    )
    files = _candidate(plan)
    files.metadata["allowed_intents"] = []
    with pytest.raises(ValueError, match="non-empty"):
        engine.promote_candidate(plan, files, project_root=str(tmp_path))
    assert (tmp_path / "generated" / "cap_011").exists() is False

    files = _candidate(plan)
    files.metadata["forbidden_intents"] = ["bug_fixing"]
    with pytest.raises(ValueError, match="both allowed and forbidden"):
        engine.promote_candidate(plan, files, project_root=str(tmp_path))
    assert (tmp_path / "generated" / "cap_011").exists() is False

def test_promote_candidate_rejects_source_language_metadata_mismatch(tmp_path):
    engine = _promotion_engine(tmp_path)
    plan = CapabilityPlan(
        capability_id="CAP-011",
        name="Java-labelled Python Handler",
        description="The module only supports Python.",
        entry_point="capabilities.generated.cap_011.capability.run",
        supported_languages=["python"],
        trigger_pattern="example_gap",
    )
    files = _candidate(plan)
    files.capability_code = files.capability_code.replace(
        "SUPPORTED_LANGUAGES = ['python']",
        "SUPPORTED_LANGUAGES = ['java']",
    )

    with pytest.raises(ValueError, match="SUPPORTED_LANGUAGES must match"):
        engine.promote_candidate(plan, files, project_root=str(tmp_path))

    assert (tmp_path / "generated" / "cap_011").exists() is False

def test_repeated_failure_cycle_uses_controlled_development_and_saves_record(tmp_path):
    engine = _promotion_engine(tmp_path)
    trigger = EvolutionTrigger(pattern="input_validation", occurrence_count=3, trigger_task_ids=["task_1", "task_2", "task_3"])
    engine.get_trigger_patterns = lambda experience, minimum: [trigger]
    plan = CapabilityPlan(
        capability_id="CAP-011",
        name="Input Validation Handler",
        description="Handles repeated input validation failures.",
        entry_point="capabilities.generated.cap_011.capability.run",
        supported_languages=["python"],
        trigger_pattern="input_validation",
    )
    engine.plan_new_capability = lambda observed: plan
    calls = []
    engine.develop_capability_for_gap = lambda requested, **kwargs: (
        calls.append(requested.capability_id)
        or {
            "registered": True,
            "governance_decision_id": "decision-1",
            "test_result": {"passed": True, "tests_run": 3, "tests_failed": 0, "coverage_percent": 90.0},
        }
    )

    record = engine.run_evolution_cycle(object(), project_root=str(tmp_path))

    assert calls == ["CAP-011"]
    assert isinstance(record, EvolutionRecord)
    assert record.registered is True
    assert record.governance_decision_id == "decision-1"
    saved = json.loads((tmp_path / "evaluation" / "CAP-011.json").read_text(encoding="utf-8"))
    assert saved["registered"] is True

def test_generated_id_allocator_includes_canonical_registry_ids(tmp_path):
    registry_path = tmp_path / "capabilities_registry.json"
    registry = CapabilityRegistryManager(str(registry_path))
    assert registry.register_from_dict({
        "id": "CAP-011",
        "name": "Previously registered capability",
        "description": "Stored in registry without a generated metadata folder.",
        "type": "transformation",
        "entry_point": "capabilities.generated.cap_011.capability.run",
        "supported_languages": ["python"],
        "generated": True,
        "status": "active",
        "allowed_intents": ["code_modification"],
        "forbidden_intents": ["test_generation"],
        "intent_class": "code_modification",
    })
    engine = ControlledEvolutionEngine(
        seeds_dir=str(tmp_path / "seeds"),
        generated_dir=str(tmp_path / "generated"),
        registry_path=str(registry_path),
        llm=FakeLLM(),
    )

    assert engine.next_capability_id() == "CAP-012"

def test_first_generated_capability_id_cap_010_can_be_promoted(tmp_path):
    engine = _promotion_engine(tmp_path)
    plan = CapabilityPlan(
        capability_id="CAP-010",
        name="First Generated Handler",
        description="The first ID after the nine seed capabilities.",
        entry_point="capabilities.generated.cap_010.capability.run",
        supported_languages=["python"],
        trigger_pattern="example_gap",
    )

    result = engine.promote_candidate(plan, _candidate(plan), project_root=str(tmp_path))

    assert result["promoted"] is True
    assert result["registered"] is True
    assert CapabilityRegistryManager(str(tmp_path / "capabilities_registry.json")).get_capability("CAP-010") is not None

def test_promote_candidate_rejects_canonical_seed_id_as_generated(tmp_path):
    engine = _promotion_engine(tmp_path)
    plan = CapabilityPlan(
        capability_id="CAP-010",
        name="Duplicate Canonical Project Handler",
        description="This identifier belongs to a canonical seed capability.",
        entry_point="capabilities.generated.cap_010.capability.run",
        supported_languages=["python"],
        trigger_pattern="example_gap",
    )
    files = _candidate(plan)

    with pytest.raises(ValueError, match="CAP-011"):
        engine.promote_candidate(plan, files, project_root=str(tmp_path))

    assert (tmp_path / "generated" / "cap_010").exists() is False

