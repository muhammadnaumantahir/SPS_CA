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

