from __future__ import annotations

import json
from pathlib import Path

from layers.layer_05_experience.experience_log import ExperienceLog
from layers.layer_05_experience.models import Task
from layers.layer_08_evolution.evolution_engine import EvolutionEngine
from layers.layer_08_evolution.models import EvolutionTrigger


def _log(count: int = 3) -> ExperienceLog:
    log = ExperienceLog()
    for i in range(count):
        log.add_task(Task(id=f"task_{i}", user_request="parse", status="failure", failure_category="Parse error", selected_capability="CAP-004"))
    return log


def test_repeated_failure_triggers_evolution(tmp_path: Path):
    engine = EvolutionEngine(generated_dir=str(tmp_path / "generated"), seeds_dir=str(tmp_path / "seeds"))
    assert engine.should_evolve(_log(3)) is True
    assert engine.should_evolve(_log(2)) is False


def test_next_id_stays_outside_canonical_range(tmp_path: Path):
    seeds = tmp_path / "seeds"
    for number in range(1, 11):
        folder = seeds / f"cap_{number:03d}"
        folder.mkdir(parents=True)
        (folder / "metadata.json").write_text(json.dumps({"id": f"CAP-{number:03d}"}), encoding="utf-8")
    engine = EvolutionEngine(generated_dir=str(tmp_path / "generated"), seeds_dir=str(seeds))
    assert int(engine.next_capability_id().split("-")[1]) > 10


def test_plan_can_create_first_generated_capability_above_baseline(tmp_path: Path):
    engine = EvolutionEngine(generated_dir=str(tmp_path / "generated"), seeds_dir=str(tmp_path / "seeds"))
    trigger = EvolutionTrigger(pattern="Parse error", occurrence_count=3, trigger_task_ids=["task_0", "task_1", "task_2"])
    plan = engine.plan_new_capability(trigger, capability_id="CAP-011")
    assert plan.capability_id == "CAP-011"
    assert plan.entry_point.endswith("cap_011.capability.run")

def test_gap_generated_capability_metadata_declares_narrow_intent_permissions(tmp_path: Path):
    engine = EvolutionEngine(
        generated_dir=str(tmp_path / "generated"),
        seeds_dir=str(tmp_path / "seeds"),
    )
    plan = engine.plan_capability_for_gap(
        task_description="Fix the bug in the input validation function.",
        language="python",
        reason="No current capability handles this fix.",
        task_id="chat_001",
    )

    files = engine.generate_capability_code(plan)

    assert plan.provenance["allowed_intents"] == ["bug_fixing"]
    assert files.metadata["allowed_intents"] == ["bug_fixing"]
    assert files.metadata["forbidden_intents"] == ["test_generation"]
    assert files.metadata["generated"] is True


def test_test_generation_capability_metadata_does_not_allow_code_modification(tmp_path: Path):
    engine = EvolutionEngine(
        generated_dir=str(tmp_path / "generated"),
        seeds_dir=str(tmp_path / "seeds"),
    )
    plan = engine.plan_capability_for_gap(
        task_description="Generate unit tests for the parser.",
        language="python",
        reason="A reusable test-generation capability is needed.",
    )

    files = engine.generate_capability_code(plan)

    assert files.metadata["allowed_intents"] == ["test_generation"]
    assert files.metadata["forbidden_intents"] == []

def test_gap_planner_records_intent_permissions_for_bug_fixing_and_test_generation(tmp_path: Path):
    engine = EvolutionEngine(
        generated_dir=str(tmp_path / "generated"),
        seeds_dir=str(tmp_path / "seeds"),
    )
    fix_plan = engine.plan_capability_for_gap(
        task_description="Fix the bug in the input validation function.",
        language="python",
        reason="No existing capability covers this specialized repair.",
    )
    tests_plan = engine.plan_capability_for_gap(
        task_description="Generate unit tests for the CSV parser.",
        language="python",
        reason="No existing capability covers this test generation task.",
    )

    assert fix_plan.provenance["allowed_intents"] == ["bug_fixing"]
    assert fix_plan.provenance["forbidden_intents"] == ["test_generation"]
    assert tests_plan.provenance["allowed_intents"] == ["test_generation"]
    assert tests_plan.provenance["forbidden_intents"] == []


def test_gap_planner_uses_conservative_fallback_for_unknown_request(tmp_path: Path):
    engine = EvolutionEngine(
        generated_dir=str(tmp_path / "generated"),
        seeds_dir=str(tmp_path / "seeds"),
    )
    plan = engine.plan_capability_for_gap(
        task_description="Handle this specialized parsing transformation.",
        language="python",
        reason="No matching capability is registered.",
    )

    assert plan.provenance["allowed_intents"] == ["code_modification"]
    assert plan.provenance["forbidden_intents"] == ["test_generation"]

