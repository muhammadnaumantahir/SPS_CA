from __future__ import annotations

from brain.agent_team import AgentTeamError, MiaAgentTeam


def _finish(team: MiaAgentTeam, run_id: str, agent_id: str) -> None:
    team.start_agent(run_id, agent_id)
    team.complete_agent(run_id, agent_id, f"{agent_id} finished")


def test_agent_team_enforces_order_and_persists_run(tmp_path):
    path = tmp_path / "agent_runs.json"
    team = MiaAgentTeam(path)
    run = team.create_run("Build a voice-enabled assistant")
    run_id = run["run_id"]

    try:
        team.start_agent(run_id, "M3")
        assert False, "M3 must wait for M2"
    except AgentTeamError as exc:
        assert "waiting for M2" in str(exc)

    for agent_id in ("M1", "M2", "M3", "M4", "M5"):
        _finish(team, run_id, agent_id)

    _finish(team, run_id, "M6")
    finished = team.finish_run(run_id)

    assert finished["status"] == "completed"
    assert [agent["status"] for agent in finished["agents"]] == ["completed"] * 6
    reloaded = MiaAgentTeam(path).get_run(run_id)
    assert reloaded is not None
    assert reloaded["agents"][2]["output"] == "M3 finished"


def test_agent_failure_blocks_dependents_but_allows_reflection(tmp_path):
    team = MiaAgentTeam(tmp_path / "agent_runs.json")
    run = team.create_run("Fix a failing feature")
    run_id = run["run_id"]

    _finish(team, run_id, "M1")
    _finish(team, run_id, "M2")
    team.start_agent(run_id, "M3")
    team.fail_agent(run_id, "M3", "The Brain could not produce a valid plan.")

    current = team.get_run(run_id)
    assert current is not None
    statuses = {item["id"]: item["status"] for item in current["agents"]}
    assert statuses["M3"] == "failed"
    assert statuses["M4"] == "blocked"
    assert statuses["M5"] == "blocked"
    assert statuses["M6"] == "pending"

    _finish(team, run_id, "M6")
    finished = team.finish_run(run_id)
    assert finished["status"] == "completed_with_findings"


def test_reflection_waits_until_all_other_agents_are_terminal(tmp_path):
    team = MiaAgentTeam(tmp_path / "agent_runs.json")
    run = team.create_run("Review current code")
    try:
        team.start_agent(run["run_id"], "M6")
        assert False, "M6 must wait while other agents are pending"
    except AgentTeamError as exc:
        assert "terminal state" in str(exc)


def test_agent_tasks_cannot_be_completed_before_start(tmp_path):
    team = MiaAgentTeam(tmp_path / "agent_runs.json")
    run = team.create_run("Inspect code")
    try:
        team.complete_agent(run["run_id"], "M1", "incorrect transition")
        assert False, "an unstarted task cannot be completed"
    except AgentTeamError as exc:
        assert "cannot complete from pending" in str(exc)


def test_negative_review_marks_run_completed_with_findings(tmp_path):
    team = MiaAgentTeam(tmp_path / "agent_runs.json")
    run = team.create_run("Apply and review a code change")
    run_id = run["run_id"]

    for agent_id in ("M1", "M2", "M3", "M4"):
        _finish(team, run_id, agent_id)
    team.start_agent(run_id, "M5")
    team.complete_agent(run_id, "M5", "FINDINGS: A capability reported failure.")
    _finish(team, run_id, "M6")

    assert team.finish_run(run_id)["status"] == "completed_with_findings"

def test_recover_interrupted_run_blocks_unfinished_work_and_records_m6(tmp_path):
    team = MiaAgentTeam(tmp_path / "agent_runs.json")
    run = team.create_run("Resume an interrupted task")
    run_id = run["run_id"]

    _finish(team, run_id, "M1")
    _finish(team, run_id, "M2")
    team.start_agent(run_id, "M3")

    recovery = MiaAgentTeam(tmp_path / "agent_runs.json").recover_interrupted_runs()
    recovered = MiaAgentTeam(tmp_path / "agent_runs.json").get_run(run_id)

    assert recovery["recovered_runs"] == 1
    assert recovery["failed_agents"] == 1
    assert run_id in recovery["recovered_run_ids"]
    assert recovered is not None
    statuses = {item["id"]: item["status"] for item in recovered["agents"]}
    assert statuses["M3"] == "failed"
    assert statuses["M4"] == "blocked"
    assert statuses["M5"] == "blocked"
    assert statuses["M6"] == "completed"
    assert recovered["status"] == "completed_with_findings"
    assert "not resumed automatically" in recovered["agents"][2]["error"]

    again = team.recover_interrupted_runs()
    assert again["recovered_runs"] == 0


def test_recover_marks_unstarted_agents_blocked_after_restart(tmp_path):
    team = MiaAgentTeam(tmp_path / "agent_runs.json")
    run = team.create_run("A task waiting in the queue")
    _finish(team, run["run_id"], "M1")

    result = team.recover_interrupted_runs()
    recovered = team.get_run(run["run_id"])

    assert result["recovered_runs"] == 1
    assert result["failed_agents"] == 0
    assert result["blocked_agents"] >= 1
    assert recovered is not None
    statuses = {item["id"]: item["status"] for item in recovered["agents"]}
    assert statuses["M2"] == "blocked"
    assert statuses["M6"] == "completed"
    assert recovered["status"] == "completed_with_findings"

def test_recover_interrupted_m6_finalization_marks_findings(tmp_path):
    team = MiaAgentTeam(tmp_path / "agent_runs.json")
    run = team.create_run("Finalize an interrupted reflection")
    run_id = run["run_id"]
    for agent_id in ("M1", "M2", "M3", "M4", "M5"):
        _finish(team, run_id, agent_id)
    team.start_agent(run_id, "M6")

    recovered_store = MiaAgentTeam(tmp_path / "agent_runs.json")
    result = recovered_store.recover_interrupted_runs()
    recovered = recovered_store.get_run(run_id)

    assert result["recovered_runs"] == 1
    assert recovered is not None
    assert recovered["agents"][-1]["status"] == "completed"
    assert recovered["agents"][-1]["output"].startswith("FINDINGS:")
    assert recovered["status"] == "completed_with_findings"

def _prepare_m4(team: MiaAgentTeam, run_id: str, tasks: list[dict]) -> None:
    for agent_id in ("M1", "M2", "M3"):
        _finish(team, run_id, agent_id)
    team.record_task_plan(run_id, tasks)
    team.start_agent(run_id, "M4")


def test_m4_subtasks_persist_dependencies_findings_and_results(tmp_path):
    path = tmp_path / "agent_runs.json"
    team = MiaAgentTeam(path)
    run = team.create_run("Analyze then fix a parser defect")
    tasks = [
        {
            "task_id": "task_001",
            "capability_id": "CAP-003",
            "instruction": "Diagnose the parser defect.",
            "depends_on": [],
        },
        {
            "task_id": "task_002",
            "capability_id": "CAP-005",
            "instruction": "Fix the diagnosed defect.",
            "depends_on": ["task_001"],
        },
    ]
    _prepare_m4(team, run["run_id"], tasks)

    try:
        team.start_task(run["run_id"], "task_002")
        assert False, "dependent task must wait for task_001"
    except AgentTeamError as exc:
        assert "waiting for dependencies" in str(exc)

    team.start_task(run["run_id"], "task_001")
    team.complete_task(
        run["run_id"],
        "task_001",
        summary="Found an incorrect comparison.",
        findings=[{"issue": "wrong comparison"}],
    )
    team.start_task(run["run_id"], "task_002")
    team.complete_task(run["run_id"], "task_002", summary="Corrected the comparison.")

    stored = MiaAgentTeam(path).get_run(run["run_id"])
    assert stored is not None
    assert [item["status"] for item in stored["tasks"]] == ["completed", "completed"]
    assert stored["tasks"][0]["findings"][0]["issue"] == "wrong comparison"
    assert stored["tasks"][1]["depends_on"] == ["task_001"]


def test_failed_m4_subtask_blocks_only_its_dependents(tmp_path):
    team = MiaAgentTeam(tmp_path / "agent_runs.json")
    run = team.create_run("Fix a defect and independently inspect another module")
    tasks = [
        {"task_id": "task_001", "capability_id": "CAP-004", "instruction": "Diagnose the defect.", "depends_on": []},
        {"task_id": "task_002", "capability_id": "CAP-005", "instruction": "Fix the defect.", "depends_on": ["task_001"]},
        {"task_id": "task_003", "capability_id": "CAP-003", "instruction": "Inspect a separate module.", "depends_on": []},
    ]
    _prepare_m4(team, run["run_id"], tasks)
    team.start_task(run["run_id"], "task_001")
    team.fail_task(run["run_id"], "task_001", "Diagnosis capability failed.")

    current = team.get_run(run["run_id"])
    assert current is not None
    statuses = {item["task_id"]: item["status"] for item in current["tasks"]}
    assert statuses == {"task_001": "failed", "task_002": "blocked", "task_003": "pending"}

    team.start_task(run["run_id"], "task_003")
    team.complete_task(run["run_id"], "task_003", summary="Independent inspection completed.")
    current = team.get_run(run["run_id"])
    assert {item["task_id"]: item["status"] for item in current["tasks"]} == {
        "task_001": "failed",
        "task_002": "blocked",
        "task_003": "completed",
    }


def test_restart_recovery_closes_running_m4_subtasks(tmp_path):
    path = tmp_path / "agent_runs.json"
    team = MiaAgentTeam(path)
    run = team.create_run("Recover interrupted compound work")
    tasks = [
        {"task_id": "task_001", "capability_id": "CAP-003", "instruction": "Analyze the issue.", "depends_on": []},
        {"task_id": "task_002", "capability_id": "CAP-005", "instruction": "Fix the issue.", "depends_on": ["task_001"]},
    ]
    _prepare_m4(team, run["run_id"], tasks)
    team.start_task(run["run_id"], "task_001")

    recovered_store = MiaAgentTeam(path)
    recovery = recovered_store.recover_interrupted_runs()
    recovered = recovered_store.get_run(run["run_id"])

    assert recovery["recovered_runs"] == 1
    assert recovered is not None
    assert [item["status"] for item in recovered["tasks"]] == ["failed", "blocked"]
    assert "server restart" in recovered["tasks"][0]["error"]
    assert recovered["agents"][3]["status"] == "failed"
    assert recovered["agents"][4]["status"] == "blocked"
    assert recovered["agents"][5]["status"] == "completed"

def test_task_dependent_blocking_is_idempotent(tmp_path):
    team = MiaAgentTeam(tmp_path / "agent_runs.json")
    run = team.create_run("Check idempotent dependency blocking")
    tasks = [
        {"task_id": "task_001", "capability_id": "CAP-004", "instruction": "Diagnose.", "depends_on": []},
        {"task_id": "task_002", "capability_id": "CAP-005", "instruction": "Fix.", "depends_on": ["task_001"]},
    ]
    _prepare_m4(team, run["run_id"], tasks)
    team.start_task(run["run_id"], "task_001")
    team.fail_task(run["run_id"], "task_001", "Diagnosis failed.")
    repeated = team.block_task(run["run_id"], "task_002", "Uncompleted dependencies: task_001")

    assert {item["task_id"]: item["status"] for item in repeated["tasks"]} == {
        "task_001": "failed",
        "task_002": "blocked",
    }

def test_m3_must_finish_before_persisting_task_plan(tmp_path):
    team = MiaAgentTeam(tmp_path / "agent_runs.json")
    run = team.create_run("M3 task-plan ordering")
    tasks = [{
        "task_id": "task_001",
        "capability_id": "CAP-003",
        "instruction": "Analyze the source.",
        "depends_on": [],
    }]
    _finish(team, run["run_id"], "M1")
    _finish(team, run["run_id"], "M2")

    try:
        team.record_task_plan(run["run_id"], tasks)
    except AgentTeamError as exc:
        assert "M3 must complete" in str(exc)
    else:
        raise AssertionError("task plan must not be recorded before M3 completes")

    _finish(team, run["run_id"], "M3")
    stored = team.record_task_plan(run["run_id"], tasks)
    assert stored["tasks"][0]["status"] == "pending"

def test_corrupt_agent_history_is_preserved_and_rejected(tmp_path):
    path = tmp_path / "agent_runs.json"
    original = "{not valid json"
    path.write_text(original, encoding="utf-8")
    team = MiaAgentTeam(path)

    try:
        team.create_run("Do not overwrite previous run history")
    except AgentTeamError as exc:
        assert "invalid JSON" in str(exc)
    else:
        raise AssertionError("corrupt agent history must not be treated as empty")

    assert path.read_text(encoding="utf-8") == original

