"""Shared conversational coding-assistant service for SPS-CA.

The web UI and CLI use this service so Brain planning, Knowledge context,
Experience recording, Meta-learning, Adaptation and capability execution
follow one backend path.
"""

from __future__ import annotations

import ast

from dataclasses import dataclass, field
from time import perf_counter
from typing import Any, Optional
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

from brain import Brain, BrainError
from brain.task_planner import BrainTaskPlanner
from brain.reflection_store import M6ReflectionStore
from brain.agent_team import AgentTeamError, MiaAgentTeam
from layers.layer_04_knowledge.code_graph import CodeKnowledgeGraph
from capabilities.base import CapabilityContext
from capabilities.seed_registry import load_entry_point
from experience.evolution_trace import EvolutionTraceStore
from layers.architecture import architecture_manifest
from layers.layer_04_knowledge import KnowledgeCore
from layers.layer_05_experience import ExperienceLog, Task
from layers.layer_05_experience.long_term_learning import LongTermLearningStore, LongTermLearningStoreError
from layers.layer_06_meta_learning import MetaLearner
from layers.layer_07_adaptation import Adaptation
from layers.layer_01_software_dna import SoftwareDNA
from memory.personal_memory import PersonalMemoryStore
from layers.capability_registry import CapabilityRegistryManager
from core.optimization_cycle_service import OptimizationCycleService


@dataclass
class AssistantTurn:
    intent: str = ""
    reasoning: str = ""
    assistant_message: str = ""
    steps: list[dict[str, Any]] = field(default_factory=list)
    capability_results: list[dict[str, Any]] = field(default_factory=list)
    output_code: str = ""
    original_code: str = ""
    layers: list[dict[str, Any]] = field(default_factory=list)
    brain: dict[str, str] = field(default_factory=dict)
    conversation: list[dict[str, Any]] = field(default_factory=list)
    learning_context: dict[str, Any] = field(default_factory=dict)
    trace: dict[str, Any] = field(default_factory=dict)
    agent_run: dict[str, Any] = field(default_factory=dict)
    success: bool = False
    error: Optional[str] = None
    elapsed_ms: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return {
            "intent": self.intent,
            "reasoning": self.reasoning,
            "assistant_message": self.assistant_message,
            "steps": self.steps,
            "capability_results": self.capability_results,
            "output_code": self.output_code,
            "original_code": self.original_code,
            "layers": self.layers,
            "brain": self.brain,
            "conversation": self.conversation,
            "learning_context": self.learning_context,
            "trace": self.trace,
            "agent_run": self.agent_run,
            "success": self.success,
            "error": self.error,
            "elapsed_ms": round(self.elapsed_ms, 2),
        }


class SpsAssistantService:
    """Orchestrate one conversational coding turn across SPS boundaries."""

    def __init__(
        self,
        *,
        registry_path: str = "capabilities/registry.json",
        experience_path: str = "experience/logs/experience_log.json",
        provider: Optional[Any] = None,
        model: str = "",
        timeout_seconds: float = 120.0,
        agent_team: Optional[MiaAgentTeam] = None,
        code_graph: Optional[CodeKnowledgeGraph] = None,
        personal_memory_store: Optional[Any] = None,
        reminder_store: Optional[Any] = None,
        reflection_store: Optional[M6ReflectionStore] = None,
    ) -> None:
        self.registry = CapabilityRegistryManager(registry_path)
        self.experience = ExperienceLog.load_from_json(experience_path)
        self.experience_path = experience_path
        self.long_term = LongTermLearningStore(
            str(__import__("pathlib").Path(experience_path).with_name("long_term_learning.json"))
        )
        self.knowledge = KnowledgeCore()
        self.meta_learning = MetaLearner()
        self.adaptation = Adaptation()
        self.brain = Brain(provider=provider, model=model, timeout_seconds=timeout_seconds)
        self.task_planner = BrainTaskPlanner(provider=self.brain.llm.provider, model=model, timeout_seconds=timeout_seconds)
        self.timeout_seconds = timeout_seconds
        self.agent_team = agent_team or MiaAgentTeam(Path(experience_path).parent / "agent_runs.json")
        self.code_graph = code_graph
        self.personal_memory_store = personal_memory_store
        self.reminder_store = reminder_store
        self.reflection_store = reflection_store or M6ReflectionStore(Path(experience_path).parent / "m6_reflections.json")
        self.dna = SoftwareDNA()
        self.trace_store = EvolutionTraceStore()
        self.optimization_cycles = OptimizationCycleService(experience=self.experience)

    def capability_catalog(self) -> list[dict[str, Any]]:
        return [
            {
                "id": cap.id,
                "name": cap.name,
                "description": cap.description,
                "version": cap.version,
                "generated": bool(cap.generated),
                "status": cap.status,
                "tags": list(getattr(cap, "tags", []) or []),
                "allowed_intents": list(getattr(cap, "allowed_intents", []) or []),
                "forbidden_intents": list(getattr(cap, "forbidden_intents", []) or []),
                "supported_languages": list(getattr(cap, "supported_languages", []) or []),
            }
            for cap in self.registry.list_all_capabilities()
            if cap.status == "active"
        ]

    def capability_directory(self) -> list[dict[str, Any]]:
        return [
            {
                "id": cap.id,
                "name": cap.name,
                "description": cap.description,
                "version": cap.version,
                "generated": bool(cap.generated),
                "origin": getattr(cap, "origin", "generated" if cap.generated else "seed"),
                "status": cap.status,
                "usable": cap.status == "active",
                "tags": list(getattr(cap, "tags", []) or []),
                "supported_languages": list(getattr(cap, "supported_languages", []) or []),
                "reuse_count": int(getattr(cap, "reuse_count", 0) or 0),
                "test_coverage": float(getattr(cap, "test_coverage", 0.0) or 0.0),
                "failure_pattern": getattr(cap, "failure_pattern", None),
            }
            for cap in self.registry.list_all_capabilities()
        ]

    def run_turn(
        self,
        *,
        request: str,
        code: str,
        language: str,
        filename: str,
        conversation: Optional[list[dict[str, Any]]] = None,
        memory_context: Optional[list[dict[str, Any]]] = None,
        local_timezone: str = "UTC",
    ) -> AssistantTurn:
        start = perf_counter()
        # Service instances are request-scoped in the web server; refresh the
        # authoritative append-only log before computing reuse and M2 context.
        with ExperienceLog.path_lock(self.experience_path):
            self.experience = ExperienceLog.load_from_json(self.experience_path)
            self.optimization_cycles = OptimizationCycleService(experience=self.experience)
        original = code
        history = list(conversation or [])[-12:]
        base = self._base_layers()
        trace_events: list[dict[str, Any]] = []

        def trace(stage: str, what: str, why: str, how: str, **details: Any) -> None:
            trace_events.append({"stage": stage, "what": what, "why": why, "how": how, "details": details})

        agent_run = self.agent_team.create_run(request)
        agent_run_id = agent_run["run_id"]
        active_agent = "M1"

        m6_reflection: dict[str, Any] = {}
        m6_reflection_error: Optional[str] = None

        def finish_agent_run(summary: str) -> dict[str, Any]:
            nonlocal m6_reflection, m6_reflection_error
            current_run = self.agent_team.get_run(agent_run_id) or agent_run
            finalizer = next(item for item in current_run["agents"] if item["id"] == "M6")
            if finalizer["status"] == "pending":
                self.agent_team.start_agent(agent_run_id, "M6")
            current_run = self.agent_team.get_run(agent_run_id) or current_run
            finalizer = next(item for item in current_run["agents"] if item["id"] == "M6")
            if finalizer["status"] == "running":
                self.agent_team.complete_agent(agent_run_id, "M6", summary)
            self.agent_team.finish_run(agent_run_id)
            final_run = self.agent_team.get_run(agent_run_id) or current_run
            try:
                m6_reflection = self.reflection_store.record(final_run)
            except Exception as reflection_error:  # noqa: BLE001
                m6_reflection_error = str(reflection_error)
            return final_run

        def fail_active_agent(error: str) -> None:
            current_run = self.agent_team.get_run(agent_run_id)
            if current_run is None:
                return
            task = next((item for item in current_run["agents"] if item["id"] == active_agent), None)
            if task and task["status"] in {"pending", "running"}:
                self.agent_team.fail_agent(agent_run_id, active_agent, error)

        self.agent_team.start_agent(agent_run_id, "M1")
        try:
            trace("Layer 1 · Software DNA", "Load immutable constraints", "Every controlled change needs a safety boundary.", "SoftwareDNA checks action and scope independently of caller-provided rule IDs.")
            dna_result = self.dna.check_action(request, affected_files=[filename] if filename else [], explicit_user_request=True)
            trace("Layer 1 · Software DNA", "Check request against hard/soft rules", "The DNA result must be visible before work proceeds.", "Mechanical Layer 1 rules inspect the request and target path.", allowed=dna_result.allowed, checked_rule_ids=dna_result.checked_rule_ids, hard_violations=[r.id for r in dna_result.violated_hard_rules], warnings=dna_result.warnings)
            if not dna_result.allowed:
                message = "I blocked this request because it violates a Software DNA rule: " + "; ".join(r.id for r in dna_result.violated_hard_rules)
                self.agent_team.fail_agent(agent_run_id, "M1", message)
                self._record_experience(request=request, language=language, selected_capability="", success=False, outcome=message, elapsed=perf_counter() - start, failure_category="GovernanceBlocked")
                agent_run = finish_agent_run("Recorded the governance-blocked request in Layer 5 Experience; no capability was executed.")
                trace("M1–M6 Agent Team", "Stop safely and record the blocked run", "A hard Software DNA rule prevents downstream work.", "M1 failed, dependent agents were blocked, and M6 recorded the outcome.", agent_run_id=agent_run_id)
                return AssistantTurn(original_code=original, output_code=original, layers=self._failed_layers(base, blocked_layer=1), brain={"provider": self.brain.provider_name, "model": self.brain.model}, conversation=[*history, {"role": "user", "content": request}, {"role": "assistant", "content": message}], trace={"status": "blocked", "events": trace_events}, agent_run=agent_run, success=False, error=message, assistant_message=message, elapsed_ms=(perf_counter() - start) * 1000.0)

            self.agent_team.complete_agent(agent_run_id, "M1", "Objective accepted and scoped under the existing Software DNA boundary.")
            self.agent_team.start_agent(agent_run_id, "M2")
            active_agent = "M2"

            catalog = self.capability_catalog()
            code_graph_context: dict[str, Any] = {"summary": {}, "matches": []}
            if self.code_graph is not None:
                try:
                    code_graph_context = self.code_graph.refresh_and_search(request, current_file=filename, limit=8)
                except (OSError, ValueError, RuntimeError) as graph_error:
                    code_graph_context = {"summary": {"error": str(graph_error)}, "matches": []}
            knowledge = self.knowledge.build_snapshot(
                language=language,
                file_path=filename,
                capabilities=catalog,
                facts={
                    "conversation_turns": len(history),
                    "working_source_chars": len(code),
                    "code_knowledge_graph": code_graph_context,
                },
            )
            if not self.knowledge.validate(knowledge):
                raise BrainError("Knowledge Layer rejected the current knowledge snapshot.")
            trace("Layer 4 · Knowledge", "Build validated context and project graph", "Brain should reason over the current source, repository symbols and their relationships.", "KnowledgeCore snapshot plus incremental, local source indexing without executing indexed files.", symbols=list(knowledge.symbols), capabilities=list(knowledge.capabilities), code_graph_summary=code_graph_context.get("summary", {}), code_graph_matches=len(code_graph_context.get("matches", [])))

            recent_tasks = self.experience.tasks[-8:]
            current_task = Task(id="current-turn", user_request=request, target_project="chat", target_language=language, status="partial")
            reusable = []
            for past_task in reversed(recent_tasks):
                if self.adaptation.can_reuse_capability(current_task, past_task):
                    reusable.append(past_task.selected_capability)
            reusable = list(dict.fromkeys(reusable))

            failure_patterns = self.meta_learning.analyze_failure_patterns(self.experience)
            recent_failure_capabilities = [task.selected_capability for task in recent_tasks if task.is_failure and task.selected_capability]
            long_term_rebuilt_from_experience = False
            long_term_backup_path = ""
            try:
                long_term_context = self.long_term.context()
            except LongTermLearningStoreError:
                if self.long_term.path.exists():
                    backup_path = self.long_term.path.with_suffix(self.long_term.path.suffix + ".corrupt")
                    if not backup_path.exists():
                        backup_path.write_bytes(self.long_term.path.read_bytes())
                    long_term_backup_path = str(backup_path)
                long_term_context = self.long_term.rebuild(self.experience)
                long_term_rebuilt_from_experience = True
            try:
                recent_reflections = self.reflection_store.search(request, limit=4)
            except Exception as reflection_search_error:
                recent_reflections = []
                m6_reflection_error = str(reflection_search_error)
            learning_context = {
                "failure_patterns": failure_patterns,
                "reusable_capabilities": reusable,
                "recent_failed_capabilities": recent_failure_capabilities,
                "experience_count": len(self.experience.tasks),
                "long_term_learning": long_term_context,
                "long_term_rebuilt_from_experience": long_term_rebuilt_from_experience,
                "long_term_corrupt_backup": long_term_backup_path,
                "recent_m6_reflections": recent_reflections,
                "code_knowledge_graph": code_graph_context,
            }
            recent_experience = [task.to_dict() for task in recent_tasks]
            recent_experience.extend({"type": "m6_reflection", **item} for item in recent_reflections)
            trace("Layer 5–6 · Experience + Meta-Learning", "Review prior outcomes", "Past outcomes and persistent summaries guide future routing.", "Experience log plus failure-pattern and long-term evidence summaries.", experience_count=len(recent_tasks), reusable_capabilities=reusable, long_term_tasks=long_term_context.get("total_tasks", 0))

            personal_memory_context = self.personal_memory_store.search(request, limit=6) if self.personal_memory_store is not None else []
            explicit_memory_requested = PersonalMemoryStore.is_explicit_chat_request(request)
            explicitly_saved_memory: Optional[dict[str, Any]] = None
            memory_save_error: Optional[str] = None
            if self.personal_memory_store is not None:
                try:
                    explicitly_saved_memory = self.personal_memory_store.save_explicit_chat_request(request)
                except ValueError as memory_error:
                    memory_save_error = str(memory_error)
            elif explicit_memory_requested:
                memory_save_error = "Persistent personal-memory storage is not available in this runtime. Use the Saved Memory view in the Mia web app.";
            if explicitly_saved_memory is not None:
                personal_memory_context = [explicitly_saved_memory, *personal_memory_context]
                personal_memory_context = list({item["id"]: item for item in personal_memory_context}.values())[:7]
                learning_context["explicit_memory_saved"] = {
                    "id": explicitly_saved_memory["id"],
                    "category": explicitly_saved_memory["category"],
                }
            if memory_save_error:
                learning_context["explicit_memory_save_error"] = memory_save_error

            explicitly_created_reminder: Optional[dict[str, Any]] = None
            reminder_save_error: Optional[str] = None
            if self.reminder_store is not None:
                try:
                    explicitly_created_reminder = self.reminder_store.create_from_explicit_chat_request(
                        request,
                        timezone_name=local_timezone,
                    )
                except ValueError as reminder_error:
                    reminder_save_error = str(reminder_error)
            if explicitly_created_reminder is not None:
                learning_context["explicit_reminder_created"] = {
                    "id": explicitly_created_reminder["id"],
                    "title": explicitly_created_reminder["title"],
                    "due_at": explicitly_created_reminder["due_at"],
                    "timezone": explicitly_created_reminder["timezone"],
                }
            if reminder_save_error:
                learning_context["explicit_reminder_error"] = reminder_save_error

            learning_context["personal_memory_matches"] = len(personal_memory_context)
            combined_memory_context = [*(memory_context or []), *personal_memory_context]
            trace(
                "Cross-session memory",
                "Retrieve prior conversations and explicitly saved memories",
                "Earlier user decisions and user-approved facts can inform a new chat without merging old messages into the active transcript.",
                "Bounded local lexical retrieval plus explicit save commands; ordinary messages are never auto-promoted.",
                recalled_conversation_count=len(memory_context or []),
                personal_memory_count=len(personal_memory_context),
                explicitly_saved=bool(explicitly_saved_memory),
                save_rejected=bool(memory_save_error),
            )
            self.agent_team.complete_agent(agent_run_id, "M2", f"Prepared validated knowledge, {len(history)} active-history messages, {len(memory_context or [])} recalled conversation excerpts, {len(personal_memory_context)} saved personal memories, {len(recent_tasks)} recent experience records and {len(code_graph_context.get('matches', []))} code-graph matches.")
            self.agent_team.start_agent(agent_run_id, "M3")
            active_agent = "M3"

            knowledge_context = {
                "language": knowledge.language,
                "file_path": knowledge.file_path,
                "symbols": list(knowledge.symbols),
                "capabilities": list(knowledge.capabilities),
                "facts": knowledge.facts,
            }

            if explicitly_saved_memory is not None or memory_save_error is not None or explicitly_created_reminder is not None or reminder_save_error is not None or self.brain.is_general_conversation_request(request, code, filename):
                if explicitly_saved_memory is not None:
                    category = str(explicitly_saved_memory.get("category", "fact"))
                    content = str(explicitly_saved_memory.get("content", ""))
                    response_text = (
                        f"I've saved your preference to Mia's personal memory: {content}"
                        if category == "preference"
                        else f"I've saved this as a {category} memory for future conversations: {content}"
                    )
                elif memory_save_error is not None:
                    response_text = "I did not save that as a personal memory. " + memory_save_error
                elif explicitly_created_reminder is not None:
                    due_local = datetime.fromisoformat(explicitly_created_reminder["due_at"]).astimezone(
                        ZoneInfo(explicitly_created_reminder["timezone"])
                    )
                    due_label = due_local.strftime("%b %d, %Y at %I:%M %p")
                    response_text = (
                        f"I've scheduled your reminder: {explicitly_created_reminder['title']} — "
                        f"{due_label} ({explicitly_created_reminder['timezone']})."
                    )
                elif reminder_save_error is not None:
                    response_text = "I couldn't schedule that reminder. " + reminder_save_error
                else:
                    response_text = self.brain.respond(
                        request=request,
                        conversation=history,
                        knowledge_context=knowledge_context,
                        experience_context=recent_experience + [{"type": "learning_context", **learning_context}],
                        memory_context=combined_memory_context,
                    )
                if not response_text.strip():
                    raise BrainError("Mia produced an empty conversational response.")
                self.agent_team.complete_agent(
                    agent_run_id,
                    "M3",
                    "Brain prepared a direct conversational response; no code capability was required.",
                )
                self.agent_team.start_agent(agent_run_id, "M4")
                active_agent = "M4"
                self.agent_team.complete_agent(
                    agent_run_id,
                    "M4",
                    "Delivered the Brain's conversational response without executing or modifying source code.",
                )
                self.agent_team.start_agent(agent_run_id, "M5")
                active_agent = "M5"
                learning_context["conversation_mode"] = "general_assistant"
                learning_context["m5_review"] = {
                    "status": "non_empty_response_reviewed",
                    "python_ast_syntax": "not_applicable",
                    "python_syntax_error": None,
                    "external_project_tests_run": False,
                }
                self.agent_team.complete_agent(
                    agent_run_id,
                    "M5",
                    "PASS: Mia returned a non-empty conversational answer; no code or external action was executed.",
                )
                updated_conversation = [
                    *history,
                    {"role": "user", "content": request},
                    {"role": "assistant", "content": response_text},
                ]
                self._record_experience(
                    request=request,
                    language=language,
                    selected_capability="",
                    success=True,
                    outcome=response_text,
                    elapsed=perf_counter() - start,
                )
                self.agent_team.start_agent(agent_run_id, "M6")
                agent_run = finish_agent_run(
                    "Recorded the conversational interaction in Layer 5 Experience; no source capability was executed."
                )
                if m6_reflection:
                    learning_context["m6_reflection"] = m6_reflection
                if m6_reflection_error:
                    learning_context["m6_reflection_error"] = m6_reflection_error
                trace(
                    "Layer 3 · Cognitive",
                    "Respond to a general assistant message",
                    "Ordinary conversation should not be forced through a code-generation capability.",
                    "The replaceable Brain generated a direct response using bounded conversation, knowledge, experience and memory context.",
                    mode="general_conversation",
                )
                trace(
                    "M1–M6 Agent Team",
                    "Complete conversational agent lifecycle",
                    "The same auditable specialist lifecycle applies to ordinary conversation.",
                    "M1 scoped, M2 assembled context, M3 responded, M4 delivered, M5 reviewed non-empty output and M6 recorded the interaction.",
                    agent_run_id=agent_run_id,
                    status=agent_run["status"],
                )
                trace(
                    "Layer 9 · Verification & Validation",
                    "Review conversational response",
                    "No source was changed, so code syntax and project tests are not applicable.",
                    "M5 confirmed a non-empty response and records that external project tests were not run.",
                    review=learning_context["m5_review"],
                )
                trace_payload = {
                    "status": "completed",
                    "scenario": {"request": request, "language": language, "filename": filename},
                    "brain": {
                        "provider": self.brain.provider_name,
                        "model": self.brain.model,
                        "intent": "general_conversation",
                        "reasoning": "Direct conversational response; no code capability was selected.",
                    },
                    "events": trace_events,
                }
                return AssistantTurn(
                    intent="general_conversation",
                    reasoning="Mia answered directly through the conversational Brain path; no code capability was needed.",
                    assistant_message=response_text,
                    steps=[],
                    capability_results=[],
                    output_code=original,
                    original_code=original,
                    layers=self._completed_layers(base, [], False),
                    brain={"provider": self.brain.provider_name, "model": self.brain.model},
                    conversation=updated_conversation,
                    learning_context=learning_context,
                    trace=trace_payload,
                    agent_run=agent_run,
                    success=True,
                    elapsed_ms=(perf_counter() - start) * 1000.0,
                )

            task_plan = self.task_planner.plan(
                request=request,
                code=code,
                language=language,
                file_path=filename,
                capability_catalog=catalog,
                intent_class=Brain.infer_intent_class(request, code, filename),
                conversation=history,
                knowledge_context=knowledge_context,
                experience_context=recent_experience + [{"type": "learning_context", **learning_context}],
                memory_context=combined_memory_context,
            )
            planned_tasks = [
                {
                    "task_id": task.id,
                    "capability_id": task.capability_id,
                    "reason": task.instruction,
                    "instruction": task.instruction,
                    "intent_class": task.intent_class,
                    "depends_on": list(task.depends_on),
                }
                for task in task_plan.tasks
            ]
            learning_context["agent_task_plan"] = task_plan.as_dict()
            self.agent_team.complete_agent(agent_run_id, "M3", f"M3 decomposed the request into {len(planned_tasks)} validated task(s): {task_plan.intent}")
            self.agent_team.record_task_plan(agent_run_id, planned_tasks)
            trace(
                "Layer 3 · Cognitive",
                "Decompose the objective into dependency-aware tasks",
                "M3 must turn compound requests into ordered, independently trackable work.",
                "BrainTaskPlanner validates task IDs, capability eligibility and earlier-task dependencies before M4 receives the plan.",
                intent=task_plan.intent,
                reasoning=task_plan.reasoning,
                tasks=planned_tasks,
            )
            self.agent_team.start_agent(agent_run_id, "M4")
            active_agent = "M4"

            current = code
            results: list[dict[str, Any]] = []
            result_by_task: dict[str, dict[str, Any]] = {}
            for task in task_plan.tasks:
                dependencies = [result_by_task.get(dep) for dep in task.depends_on]
                missing_dependencies = [
                    dep for dep, result_item in zip(task.depends_on, dependencies)
                    if result_item is None or result_item.get("status") != "completed"
                ]
                if missing_dependencies:
                    blocked_reason = "Uncompleted dependencies: " + ", ".join(missing_dependencies)
                    self.agent_team.block_task(agent_run_id, task.id, blocked_reason)
                    blocked_result = {
                        "id": task.capability_id,
                        "task_id": task.id,
                        "instruction": task.instruction,
                        "depends_on": list(task.depends_on),
                        "capability_id": task.capability_id,
                        "name": task.capability_id,
                        "status": "blocked",
                        "summary": "Task was not run because a prerequisite task did not complete.",
                        "error": blocked_reason,
                        "reason": task.instruction,
                    }
                    results.append(blocked_result)
                    result_by_task[task.id] = blocked_result
                    trace("Agent delegation", task.id, "A prerequisite did not complete.", "M4 marked this task blocked and did not execute its capability.", dependencies=missing_dependencies)
                    continue

                self.agent_team.start_task(agent_run_id, task.id)
                template = next((cap for cap in self.registry.list_all_capabilities() if cap.id == task.capability_id), None)
                if template is None or template.status != "active":
                    error_message = f"Brain selected unavailable capability: {task.capability_id}"
                    self.agent_team.fail_task(agent_run_id, task.id, error_message)
                    unavailable_result = {
                        "id": task.capability_id,
                        "task_id": task.id,
                        "instruction": task.instruction,
                        "depends_on": list(task.depends_on),
                        "capability_id": task.capability_id,
                        "name": task.capability_id,
                        "status": "failed",
                        "summary": "The planned capability was unavailable at execution time.",
                        "findings": [],
                        "error": error_message,
                        "reason": task.instruction,
                    }
                    results.append(unavailable_result)
                    result_by_task[task.id] = unavailable_result
                    continue
                dependency_text = ""
                if dependencies:
                    dependency_text = "\n\nCOMPLETED DEPENDENCY RESULTS (use as evidence; do not invent findings):\n" + json.dumps(dependencies, ensure_ascii=False, default=str)
                task_request = task.instruction + dependency_text
                capability_params: dict[str, Any] = {
                    "llm_provider": self.brain.llm.provider,
                    "llm_model": self.brain.model,
                    "llm_timeout_seconds": self.timeout_seconds,
                    "language": language,
                    "timeout_seconds": self.timeout_seconds,
                }
                adaptation_record = None
                try:
                    adapted_params, adaptation_record = self.adaptation.adapt_and_record(
                        record_id=f"adapt_{len(self.experience.tasks) + len(results) + 1:05d}",
                        base_capability_id=template.id,
                        capability_params=capability_params,
                        task_context={"target_language": language, "complex": len(code) > 4000, "task_id": task.id},
                        target_code=current,
                    )
                    capability_params.update(adapted_params)
                    trace(
                        "Layer 7 · Adaptation",
                        "Adapt capability parameters",
                        "The same capability may need different context for this request.",
                        "Adaptation record derived from task and current code.",
                        capability_id=template.id,
                        task_id=task.id,
                        adaptation=adaptation_record.to_dict(),
                    )
                    result = load_entry_point(template)(
                        CapabilityContext(
                            code=current,
                            language=language,
                            file_path=filename,
                            project_path="",
                            parameters=capability_params,
                            metadata={
                                "request": task_request,
                                "task_instruction": task.instruction,
                                "task_id": task.id,
                                "depends_on": list(task.depends_on),
                                "dependency_results": dependencies,
                                "brain_reason": task.instruction,
                                "conversation": history,
                                "adaptation": adaptation_record.to_dict(),
                            },
                        )
                    )

                except Exception as capability_error:  # noqa: BLE001
                    error_message = f"{type(capability_error).__name__}: {capability_error}"
                    self.agent_team.fail_task(agent_run_id, task.id, error_message)
                    failed_result = {
                        "id": template.id,
                        "task_id": task.id,
                        "instruction": task.instruction,
                        "depends_on": list(task.depends_on),
                        "capability_id": template.id,
                        "name": template.name,
                        "status": "failed",
                        "summary": "The capability raised an execution error.",
                        "findings": [],
                        "error": error_message,
                        "reason": task.instruction,
                        "adaptation": adaptation_record.to_dict() if adaptation_record is not None else None,
                    }
                    results.append(failed_result)
                    result_by_task[task.id] = failed_result
                    trace("Capability execution", template.name, "Capability raised an exception.", "M4 recorded the failed task and will block its dependents.", capability_id=template.id, task_id=task.id, error=error_message)
                    continue
                task_result = {
                    "id": template.id,
                    "task_id": task.id,
                    "instruction": task.instruction,
                    "depends_on": list(task.depends_on),
                    "capability_id": template.id,
                    "name": template.name,
                    "status": "completed" if result.success else "failed",
                    "summary": result.summary,
                    "findings": list(result.findings or []),
                    "error": result.error,
                    "reason": task.instruction,
                    "adaptation": adaptation_record.to_dict(),
                }
                results.append(task_result)
                result_by_task[task.id] = task_result
                if result.success:
                    self.agent_team.complete_task(
                        agent_run_id,
                        task.id,
                        summary=result.summary,
                        findings=list(result.findings or []),
                    )
                else:
                    self.agent_team.fail_task(
                        agent_run_id,
                        task.id,
                        result.error or result.summary or "Capability reported failure.",
                    )
                trace(
                    "Capability execution",
                    template.name,
                    "Apply only the capability selected by the validated M3 plan.",
                    "M4 invoked the registered capability with current source, task metadata and completed dependency outputs.",
                    capability_id=template.id,
                    task_id=task.id,
                    success=result.success,
                    summary=result.summary,
                )
                if result.success and result.modified_code is not None:
                    current = result.modified_code

            execution_failed = not results or any(item["status"] != "completed" for item in results)
            if execution_failed:
                # A compound edit is transactional at the conversational boundary:
                # do not expose a partially applied working source as a successful result.
                current = original
            changed = current != original
            success = not execution_failed
            selected = next((item["id"] for item in reversed(results) if item["status"] == "completed"), "")
            self.agent_team.complete_agent(agent_run_id, "M4", f"Execution attempt finished: {len(results)} task(s), {sum(item['status'] == 'completed' for item in results)} completed, {sum(item['status'] == 'failed' for item in results)} failed and {sum(item['status'] == 'blocked' for item in results)} blocked.")
            self.agent_team.start_agent(agent_run_id, "M5")
            active_agent = "M5"
            review_summary = "NO EXECUTION FINDINGS: All reported capability tasks completed; external project tests were not run in this chat turn." if success else "FINDINGS: Review found a failed or blocked task; the response must remain explicitly unsuccessful."
            rejected_empty_output = changed and not current.strip()
            python_syntax_error: str | None = None
            if rejected_empty_output:
                success = False
                review_summary = "FINDINGS: Review rejected an empty modified source result."
            elif changed and language.lower() == "python":
                try:
                    ast.parse(current, filename=filename or "<mia-output>")
                except SyntaxError as syntax_error:
                    python_syntax_error = f"Line {syntax_error.lineno or '?'}: {syntax_error.msg}"
                    success = False
                    review_summary = "FINDINGS: The proposed Python source did not pass AST syntax parsing: " + python_syntax_error
            learning_context["m5_review"] = {
                "status": "findings" if not success else ("syntax_checked" if changed and language.lower() == "python" else "capability_outcomes_reviewed"),
                "python_ast_syntax": "failed" if python_syntax_error else ("passed" if changed and language.lower() == "python" else "not_applicable"),
                "python_syntax_error": python_syntax_error,
                "external_project_tests_run": False,
            }
            if rejected_empty_output or python_syntax_error:
                current = original
                changed = False
            self.agent_team.complete_agent(agent_run_id, "M5", review_summary)
            assistant_message = (
                "I rejected the proposed change because it produced an empty source result. No successful modification is being reported."
                if rejected_empty_output
                else (
                    "I rejected the proposed Python change because it contains a syntax error: " + python_syntax_error
                    if python_syntax_error
                    else self._assistant_message(task_plan.intent, task_plan.reasoning, results, changed, current, language)
                )
            )
            updated_conversation = [*history, {"role": "user", "content": request}, {"role": "assistant", "content": assistant_message}]
            self._record_experience(request=request, language=language, selected_capability=selected, success=success, outcome=assistant_message, elapsed=perf_counter() - start)
            self.agent_team.start_agent(agent_run_id, "M6")
            agent_run = finish_agent_run(f"Recorded this turn as {'success' if success else 'failure'} in Layer 5 Experience; selected capability: {selected or 'none'}.")
            if m6_reflection:
                learning_context["m6_reflection"] = m6_reflection
            if m6_reflection_error:
                learning_context["m6_reflection_error"] = m6_reflection_error
            trace("M1–M6 Agent Team", "Complete coordinated agent run", "Specialist work, review and learning are recorded in one shared task board.", "M1 coordinated, M2 assembled context, M3 planned, M4 executed, M5 reviewed and M6 recorded the outcome.", agent_run_id=agent_run_id, status=agent_run["status"], agents=[{"id": item["id"], "status": item["status"]} for item in agent_run["agents"]])
            optimization_plan = self.optimization_cycles.assess_after_task([cap.id for cap in self.registry.list_all_capabilities() if cap.status == "active"])
            learning_context["optimization_cycle"] = optimization_plan.to_dict()
            trace("Layer 6 · Meta-Learning", "Assess threshold-triggered optimization", "New Experience evidence can qualify the next controlled optimization cycle.", "OptimizationCycleService evaluates thresholds and cooldown, then records only triggered plans.", triggered=optimization_plan.triggered, cycle_id=optimization_plan.cycle_id, reasons=optimization_plan.reasons)
            trace("Layer 8 · Evolution", "Evaluate reuse/growth opportunity", "Successful or failed use becomes evidence for controlled self-programming.", "Record the selected capability outcome for future evolution.", selected_capability=selected, changed=changed)
            trace("Layer 9 · Verification & Validation", "Review proposed output without silently running the project test suite", "M5 performs a lightweight Python AST syntax check when Python source changes; other language checks and external project tests are explicitly reported as not run.", "M5 records capability outcomes, empty-output checks and the Python parser result while preserving the user's manual test boundary.", changed=changed, review=learning_context["m5_review"])
            trace("Layer 10 · Execution", "Prepare output", "Execution remains downstream from this conversational reasoning path.", "Expose the proposed source without silently executing it in the user's project.", success=success)
            trace_payload = {"status": "completed" if success else "failed", "scenario": {"request": request, "language": language, "filename": filename}, "brain": {"provider": task_plan.provider, "model": task_plan.model, "intent": task_plan.intent, "reasoning": task_plan.reasoning}, "events": trace_events}
            return AssistantTurn(intent=task_plan.intent, reasoning=task_plan.reasoning, assistant_message=assistant_message, steps=planned_tasks, capability_results=results, output_code=current, original_code=original, layers=self._completed_layers(base, results, changed), brain={"provider": task_plan.provider, "model": task_plan.model}, conversation=updated_conversation, learning_context=learning_context, trace=trace_payload, agent_run=agent_run, success=success, error=(next((item.get("error") for item in results if item.get("status") in {"failed", "blocked"} and item.get("error")), None) or python_syntax_error or ("M5 rejected an empty source result." if rejected_empty_output else None)), elapsed_ms=(perf_counter() - start) * 1000.0)
        except BrainError as exc:
            message = f"I could not safely plan this turn: {exc}"
            try:
                fail_active_agent(str(exc))
            except AgentTeamError:
                pass
            self._record_experience(request=request, language=language, selected_capability="", success=False, outcome=message, elapsed=perf_counter() - start, failure_category="BrainPlanningError")
            try:
                agent_run = finish_agent_run(f"Recorded a failed run for reflection: {exc}")
            except AgentTeamError:
                agent_run = self.agent_team.get_run(agent_run_id) or {}
            blocked_layer = {"M1": 1, "M2": 4, "M3": 3, "M4": 10, "M5": 9}.get(active_agent, 3)
            trace("Brain", "Planning or delegation stopped safely", "The team records failures rather than presenting an incomplete run as successful.", "The active agent failed, dependent agents were blocked, and M6 recorded the outcome.", error=str(exc), active_agent=active_agent)
            return AssistantTurn(original_code=original, output_code=original, layers=self._failed_layers(base, blocked_layer=blocked_layer), brain={"provider": self.brain.provider_name, "model": self.brain.model}, conversation=[*history, {"role": "user", "content": request}, {"role": "assistant", "content": message}], trace={"status": "failed", "events": trace_events}, agent_run=agent_run, success=False, error=str(exc), assistant_message=message, elapsed_ms=(perf_counter() - start) * 1000.0)
        except Exception as exc:
            message = f"I could not complete this turn safely: {exc}"
            try:
                fail_active_agent(str(exc))
            except AgentTeamError:
                pass
            self._record_experience(request=request, language=language, selected_capability="", success=False, outcome=message, elapsed=perf_counter() - start, failure_category=type(exc).__name__)
            try:
                agent_run = finish_agent_run(f"Recorded an execution exception for reflection: {type(exc).__name__}: {exc}")
            except AgentTeamError:
                agent_run = self.agent_team.get_run(agent_run_id) or {}
            blocked_layer = {"M1": 1, "M2": 4, "M3": 3, "M4": 10, "M5": 9}.get(active_agent, 3)
            trace("M1–M6 Agent Team", "Recover from an unhandled stage error", "An unexpected error must be visible in the shared task board.", "The active agent failed, downstream work was blocked and M6 stored the failure outcome.", active_agent=active_agent, error=str(exc))
            return AssistantTurn(original_code=original, output_code=original, layers=self._failed_layers(base, blocked_layer=blocked_layer), brain={"provider": self.brain.provider_name, "model": self.brain.model}, conversation=[*history, {"role": "user", "content": request}, {"role": "assistant", "content": message}], trace={"status": "failed", "events": trace_events}, agent_run=agent_run, success=False, error=str(exc), assistant_message=message, elapsed_ms=(perf_counter() - start) * 1000.0)

    def _record_experience(self, *, request: str, language: str, selected_capability: str, success: bool, outcome: str, elapsed: float, failure_category: Optional[str] = None) -> None:
        # Each HTTP request gets its own service instance. Reload and append
        # under a shared path lock so concurrent turns cannot reuse an ID or
        # overwrite another request's Experience record.
        with ExperienceLog.path_lock(self.experience_path):
            self.experience = ExperienceLog.load_from_json(self.experience_path)
            next_id = f"chat_{len(self.experience.tasks) + 1:05d}"
            self.experience.add_task(Task(id=next_id, user_request=request, target_project="chat", target_language=language, status="success" if success else "failure", selected_capability=selected_capability, outcome=outcome, failure_category=failure_category, time_taken_seconds=elapsed))
            self.experience.save_to_json(self.experience_path)
            self.long_term.rebuild(self.experience)
            self.optimization_cycles = OptimizationCycleService(experience=self.experience)

    @staticmethod
    def _assistant_message(intent: str, reasoning: str, results: list[dict[str, Any]], changed: bool, code: str = "", language: str = "python") -> str:
        failed = next((r for r in results if r["status"] == "failed"), None)
        if failed:
            return f"I analyzed the request but {failed['name']} could not complete it. {failed.get('error') or ''}".strip()
        names = ", ".join(r["name"] for r in results if r.get("name"))
        header = f"Done. I applied {names.lower()}." if changed and names else (f"I analyzed the request with {names.lower()}." if names else "I analyzed the request.")
        explanation = reasoning or intent or "No additional explanation was provided."
        if code.strip():
            return f"{header} {explanation} The resulting source is available in the working-code panel."
        return f"{header} {explanation}".strip()

    @staticmethod
    def _base_layers() -> list[dict[str, Any]]:
        return [dict(layer, status="ready") for layer in architecture_manifest()["layers"]]

    @staticmethod
    def _completed_layers(base: list[dict[str, Any]], results: list[dict[str, Any]], changed: bool) -> list[dict[str, Any]]:
        status = {1: "constraints loaded", 2: "policy context checked", 3: "reasoned by Brain", 4: "knowledge context used", 5: "experience recorded", 6: "learning evidence evaluated", 7: "adaptation evaluated", 8: "evolution opportunity evaluated", 9: "validation boundary exposed", 10: "execution boundary ready"}
        for layer in base:
            layer["status"] = status[layer["number"]]
        if results and any(item["status"] == "failed" for item in results):
            base[8]["status"] = "verification blocked by capability failure"
        return base

    @staticmethod
    def _failed_layers(base: list[dict[str, Any]], blocked_layer: int = 3) -> list[dict[str, Any]]:
        for layer in base:
            number = layer["number"]
            if number < blocked_layer:
                layer["status"] = "completed"
            elif number == blocked_layer:
                layer["status"] = "blocked"
            else:
                layer["status"] = "waiting"
        return base
