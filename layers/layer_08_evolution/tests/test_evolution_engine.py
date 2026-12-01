from __future__ import annotations

import json
import subprocess
import pytest
from pathlib import Path

from layers.layer_05_experience.experience_log import ExperienceLog
from layers.layer_05_experience.models import Task
from layers.layer_08_evolution.evolution_engine import EvolutionEngine, EvolutionError
from layers.layer_08_evolution.models import EvolutionTrigger, GeneratedCapabilityFiles, TestRunResult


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

def test_generated_capability_tests_run_from_disposable_project_copy(tmp_path: Path, monkeypatch):
    project = tmp_path / "project"
    generated = project / "capabilities" / "generated" / "cap_011"
    generated.mkdir(parents=True)
    (project / ".env").write_text("TOKEN=do-not-copy", encoding="utf-8")
    (project / "private.key").write_text("PRIVATE KEY", encoding="utf-8")
    linked_private = tmp_path / "linked-private"
    linked_private.mkdir()
    (linked_private / "secret.txt").write_text("outside project", encoding="utf-8")
    try:
        (project / "linked_private").symlink_to(linked_private, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("directory symlinks are unavailable in this environment")
    (project / "capabilities" / "__init__.py").write_text("", encoding="utf-8")
    (project / "capabilities" / "base.py").write_text("# test fixture\n", encoding="utf-8")
    (generated / "__init__.py").write_text("", encoding="utf-8")
    (generated / "capability.py").write_text("VALUE = 1\n", encoding="utf-8")
    (generated / "tests.py").write_text("def test_candidate():\n    assert True\n", encoding="utf-8")

    observed = {}

    def fake_run(command, *, cwd, capture_output, text, timeout, env, check):
        cwd_path = Path(cwd)
        candidate_tests = Path(command[3])
        observed["cwd"] = cwd_path
        observed["tests"] = candidate_tests
        observed["timeout"] = timeout
        observed["command"] = command
        observed["repo_root"] = Path(env["SPS_CA_REPO_ROOT"])
        observed["env_keys"] = set(env)
        observed["secret_files_absent"] = not (cwd_path / ".env").exists() and not (cwd_path / "private.key").exists()
        observed["symlink_absent"] = not (cwd_path / "linked_private").exists() and not (cwd_path / "linked_private").is_symlink()
        assert cwd_path != project
        assert cwd_path.is_relative_to(tmp_path)
        assert candidate_tests.is_relative_to(cwd_path)
        assert candidate_tests.is_file()
        assert (cwd_path / "capabilities" / "generated" / "cap_011" / "capability.py").is_file()
        return subprocess.CompletedProcess(command, 0, stdout="test_candidate PASSED\nTOTAL 90.0%", stderr="")

    monkeypatch.setattr("layers.layer_08_evolution.evolution_engine.subprocess.run", fake_run)
    engine = EvolutionEngine(
        generated_dir=str(project / "capabilities" / "generated"),
        seeds_dir=str(project / "capabilities" / "seeds"),
        registry_path=str(project / "capabilities" / "registry.json"),
    )

    result = engine.test_capability("CAP-011", project_root=str(project))

    assert result.passed is True
    assert result.tests_run == 1
    assert observed["timeout"] == 120
    assert observed["command"][3:5] == ["-p", "pytest_cov.plugin"]
    assert observed["repo_root"] == observed["cwd"]
    assert observed["secret_files_absent"] is True
    assert observed["symlink_absent"] is True
    assert observed["env_keys"] <= {"PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATHEXT", "COMSPEC", "SPS_CA_REPO_ROOT", "PYTHONPATH", "PYTHONIOENCODING"}
    assert "PYTEST_DISABLE_PLUGIN_AUTOLOAD" in observed["env_keys"]
    assert (generated / "capability.py").read_text(encoding="utf-8") == "VALUE = 1\n"
    assert "not an OS-level network/filesystem sandbox" in result.output


def test_generated_capability_tests_reject_module_outside_project_root(tmp_path: Path):
    project = tmp_path / "project"
    project.mkdir()
    external_generated = tmp_path / "external" / "cap_011"
    external_generated.mkdir(parents=True)
    (external_generated / "tests.py").write_text("def test_candidate():\n    assert True\n", encoding="utf-8")
    engine = EvolutionEngine(
        generated_dir=str(external_generated.parent),
        seeds_dir=str(tmp_path / "seeds"),
        registry_path=str(tmp_path / "registry.json"),
    )

    try:
        engine.test_capability("CAP-011", project_root=str(project))
    except Exception as exc:
        assert "inside the project root" in str(exc)
    else:
        raise AssertionError("candidate outside project root should not be tested as isolated")

def test_deterministic_generated_tests_use_direct_package_imports(tmp_path: Path):
    engine = EvolutionEngine(
        generated_dir=str(tmp_path / "generated"),
        seeds_dir=str(tmp_path / "seeds"),
    )
    plan = engine.plan_capability_for_gap(
        task_description="Create a reusable input validator.",
        language="python",
        reason="No existing capability handles this validation requirement.",
    )
    files = engine.generate_capability_code(plan)

    assert f"from capabilities.generated.{plan.capability_id.lower().replace('-', '_')}.capability import run" in files.tests_code
    assert "importlib" not in files.tests_code
    assert "subprocess" not in files.tests_code
    assert "pathlib" not in files.tests_code

def test_base_evolution_engine_cannot_register_or_develop_without_controlled_gate(tmp_path: Path):
    engine = EvolutionEngine(
        generated_dir=str(tmp_path / "generated"),
        seeds_dir=str(tmp_path / "seeds"),
        registry_path=str(tmp_path / "registry.json"),
    )
    plan = engine.plan_capability_for_gap(
        task_description="Fix the parser bug.",
        language="python",
        reason="No current skill handles this fix.",
    )
    files = GeneratedCapabilityFiles(
        capability_code="",
        tests_code="",
        metadata={"id": plan.capability_id, "generated": True},
        readme="",
    )
    result = TestRunResult(passed=True, tests_run=1, tests_failed=0, coverage_percent=99.0)

    with pytest.raises(EvolutionError, match="Direct capability registration is disabled"):
        engine.register_capability(plan, files, result)
    with pytest.raises(EvolutionError, match="Direct capability development is disabled"):
        engine.develop_capability_for_gap(plan, project_root=str(tmp_path))
    with pytest.raises(EvolutionError, match="Direct evolution cycles are disabled"):
        engine.run_evolution_cycle(_log(3), project_root=str(tmp_path))

    assert (tmp_path / "registry.json").exists() is False
    assert (tmp_path / "generated").exists() is False

