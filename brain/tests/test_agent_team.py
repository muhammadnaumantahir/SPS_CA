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

