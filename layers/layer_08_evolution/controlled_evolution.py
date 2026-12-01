"""Controlled Layer-8 self-programming.

Generated capabilities are untrusted candidates. They are generated, statically
validated, tested, checked by Software DNA, governed, and only then promoted
into the active registry. Failed candidates are rolled back.
"""

from __future__ import annotations

import ast
import re
import shutil
from pathlib import Path
from typing import Optional

from layers.layer_03_cognitive.llm_interface import LLMInterface, LLMQueryError
from layers.layer_01_software_dna import SoftwareDNA
from layers.layer_02_governance import GovernanceGate, ChangeType
from layers.layer_02_governance.models import DecisionStatus
from layers.capability_registry import CapabilityRegistryManager

from .evolution_engine import EvolutionEngine as BaseEvolutionEngine
from .models import CapabilityPlan, EvolutionRecord, GeneratedCapabilityFiles, TestRunResult

FIRST_GENERATED_NUMBER = 11


class ControlledEvolutionEngine(BaseEvolutionEngine):
    """Layer-8 engine with candidate generation, DNA, validation and rollback."""

    def __init__(self, *args, llm: Optional[LLMInterface] = None, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.llm = llm or LLMInterface(timeout_seconds=120.0)
        self.dna = SoftwareDNA()
        self.governance_gate = self.governance_gate or GovernanceGate()

    def next_capability_id(self) -> str:
        """Allocate only CAP-011+; CAP-001..CAP-010 are permanently canonical."""
        used_numbers = set()
        for directory in (self.seeds_dir, self.generated_dir):
            if not directory.exists():
                continue
            for metadata_path in directory.glob("*/metadata.json"):
                try:
                    import json
                    data = json.loads(metadata_path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                match = re.fullmatch(r"CAP-(\d+)", str(data.get("id", "")))
                if match:
                    used_numbers.add(int(match.group(1)))
        try:
            for capability in CapabilityRegistryManager(str(self.registry_path)).list_all_capabilities():
                match = re.fullmatch(r"CAP-(\d+)", str(capability.id))
                if match:
                    used_numbers.add(int(match.group(1)))
        except (OSError, ValueError, TypeError):
            # Promotion still performs a hard duplicate-ID check before writing.
            pass
        candidate = FIRST_GENERATED_NUMBER
        while candidate in used_numbers:
            candidate += 1
        return f"CAP-{candidate:03d}"

    def generate_capability_code(self, plan: CapabilityPlan) -> GeneratedCapabilityFiles:
        """Generate a real candidate with the Brain/LLM when available."""
        if not plan.supported_languages or plan.supported_languages[0].lower() != "python":
            return super().generate_capability_code(plan)

        prompt = f"""Create one reusable Python SPS-CA capability for this approved Layer-8 plan.

CAPABILITY ID: {plan.capability_id}
NAME: {plan.name}
DESCRIPTION: {plan.description}
TRIGGER: {plan.trigger_pattern}
TASKS: {plan.trigger_task_ids}

Contract:
- Return ONLY Python source, no Markdown fences or prose.
- Define SUPPORTED_LANGUAGES = ['python'] and TRIGGER_PATTERN.
- Define run(context) accepting capabilities.base.CapabilityContext.
- Return capabilities.base.CapabilityResult.
- Implement the described behavior rather than a marker/no-op.
- Never execute subprocesses, shell commands, network requests, or filesystem writes.
- Never import eval/exec or dynamically import untrusted modules.
- On unsupported language, return CapabilityResult.ok without modifying code.
- On invalid/empty input, return CapabilityResult.fail with a useful error.
"""
        try:
            raw = self.llm.query(code="", instruction=prompt, model="", temperature=0.0)
            source = self._clean_candidate_source(raw)
            self._validate_candidate_source(source)
            base = super().generate_capability_code(plan)
            metadata = dict(base.metadata)
            metadata["generation_method"] = "brain_candidate"
            metadata["candidate_validation"] = "ast_static_contract"
            return GeneratedCapabilityFiles(capability_code=source, tests_code=base.tests_code, metadata=metadata, readme=base.readme)
        except (LLMQueryError, ValueError, SyntaxError):
            return super().generate_capability_code(plan)

    @staticmethod
    def _clean_candidate_source(raw: str) -> str:
        text = str(raw or "").strip()
        fences = re.findall(r"```(?:python)?\s*\n?(.*?)\n?```", text, re.DOTALL | re.IGNORECASE)
        if fences:
            text = max(fences, key=len).strip()
        if not text:
            raise ValueError("empty candidate source")
        return text

    @staticmethod
    def _validate_candidate_source(source: str) -> None:
        tree = ast.parse(source)
        names = {node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
        if "run" not in names:
            raise ValueError("candidate must define run(context)")
        assignments = {
            node.targets[0].id
            for node in tree.body
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
        }
        if not {"SUPPORTED_LANGUAGES", "TRIGGER_PATTERN"}.issubset(assignments):
            raise ValueError("candidate missing required capability constants")
        blocked_modules = {"subprocess", "socket", "requests", "urllib", "shutil", "ctypes", "builtins", "io", "tempfile", "fileinput", "importlib", "runpy", "multiprocessing", "threading", "asyncio", "concurrent", "http", "ssl", "ftplib", "smtplib", "telnetlib", "webbrowser", "httpx", "aiohttp", "websockets", "pickle", "marshal", "pkgutil", "zipimport", "os", "sys", "pathlib"}
        blocked_calls = {"eval", "exec", "compile", "__import__", "open", "getattr", "setattr", "delattr", "globals", "locals", "vars", "system", "popen", "remove", "unlink", "rmdir"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id == "__builtins__":
                raise ValueError("candidate accesses blocked built-in namespace")
            if isinstance(node, ast.Attribute) and node.attr in {
                "__globals__", "__builtins__", "__subclasses__", "__mro__", "__class__",
                "__dict__", "__getattribute__", "__reduce__", "__reduce_ex__", "__code__",
                "__closure__", "__func__",
            }:
                raise ValueError("candidate uses blocked reflective runtime access")
            if isinstance(node, ast.Import) and any(alias.name.split(".", 1)[0] in blocked_modules for alias in node.names):
                raise ValueError("candidate imports a blocked module")
            if isinstance(node, ast.ImportFrom) and (node.module or "").split(".", 1)[0] in blocked_modules:
                raise ValueError("candidate imports a blocked module")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in blocked_calls:
                raise ValueError("candidate calls a blocked primitive")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in blocked_calls:
                raise ValueError("candidate calls a blocked primitive")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in {"write_text", "write_bytes", "touch", "mkdir"}:
                raise ValueError("candidate performs a blocked file write")
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in {"os", "shutil"}:
                if node.attr in blocked_calls:
                    raise ValueError("candidate uses a blocked system primitive")
    @staticmethod
    def _validate_candidate_tests(source: str) -> None:
        if not str(source or "").strip():
            raise ValueError("candidate tests must not be empty")
        tree = ast.parse(source)
        blocked_modules = {"subprocess", "socket", "requests", "urllib", "shutil", "ctypes", "builtins", "io", "tempfile", "fileinput", "importlib", "runpy", "multiprocessing", "threading", "asyncio", "concurrent", "http", "ssl", "ftplib", "smtplib", "telnetlib", "webbrowser", "httpx", "aiohttp", "websockets", "pickle", "marshal", "pkgutil", "zipimport", "os", "sys", "pathlib"}
        blocked_calls = {"eval", "exec", "compile", "__import__", "open", "getattr", "setattr", "delattr", "globals", "locals", "vars", "system", "popen", "remove", "unlink", "rmdir"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Name) and node.id == "__builtins__":
                raise ValueError("candidate accesses blocked built-in namespace")
            if isinstance(node, ast.Attribute) and node.attr in {
                "__globals__", "__builtins__", "__subclasses__", "__mro__", "__class__",
                "__dict__", "__getattribute__", "__reduce__", "__reduce_ex__", "__code__",
                "__closure__", "__func__",
            }:
                raise ValueError("candidate uses blocked reflective runtime access")
            if isinstance(node, ast.Import) and any(alias.name.split(".", 1)[0] in blocked_modules for alias in node.names):
                raise ValueError("candidate tests import a blocked module")
            if isinstance(node, ast.ImportFrom) and (node.module or "").split(".", 1)[0] in blocked_modules:
                raise ValueError("candidate tests import a blocked module")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in blocked_calls:
                raise ValueError("candidate tests call a blocked primitive")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in blocked_calls:
                raise ValueError("candidate tests call a blocked primitive")
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in {"write_text", "write_bytes", "touch", "mkdir"}:
                raise ValueError("candidate tests perform a blocked file write")
    def promote_candidate(
        self,
        plan: CapabilityPlan,
        files: GeneratedCapabilityFiles,
        *,
        project_root: str = ".",
        governance_decision_status: Optional[DecisionStatus] = None,
    ) -> dict:
        """Validate, test, govern and promote pre-designed candidate artifacts.

        AI-designed candidates use this path before they become visible in the
        canonical Layer-9 capability registry.
        """
        metadata = dict(files.metadata)
        capability_match = re.fullmatch(r"CAP-(\d+)", str(plan.capability_id))
        if capability_match is None or int(capability_match.group(1)) < FIRST_GENERATED_NUMBER:
            raise ValueError("Generated capability IDs must use the CAP-010+ namespace.")
        if metadata.get("id") != plan.capability_id or metadata.get("entry_point") != plan.entry_point:
            raise ValueError("Candidate metadata identity and entry point must match its Layer-8 plan.")
        if not metadata.get("generated"):
            raise ValueError("Candidate metadata must identify the capability as generated.")
        allowed_intents = metadata.get("allowed_intents")
        forbidden_intents = metadata.get("forbidden_intents", [])
        supported_intents = {
            "code_generation", "code_modification", "analysis", "bug_diagnosis",
            "bug_fixing", "refactoring", "test_generation", "documentation",
            "validation", "project_operations", "mixed",
        }
        if (
            not isinstance(allowed_intents, list)
            or not allowed_intents
            or any(item not in supported_intents for item in allowed_intents)
        ):
            raise ValueError("Generated candidates require a non-empty, valid allowed_intents policy.")
        if not isinstance(forbidden_intents, list) or any(item not in supported_intents for item in forbidden_intents):
            raise ValueError("Generated candidates contain an invalid forbidden_intents policy.")
        if set(allowed_intents) & set(forbidden_intents):
            raise ValueError("A candidate intent cannot be both allowed and forbidden.")
        if metadata.get("intent_class") not in allowed_intents:
            raise ValueError("Candidate intent_class must be included in allowed_intents.")
        planned_languages = {str(item).lower() for item in plan.supported_languages}
        metadata_languages = {str(item).lower() for item in (metadata.get("supported_languages") or [])}
        if not planned_languages or planned_languages != metadata_languages:
            raise ValueError("Candidate supported_languages must match the Layer-8 plan.")
        source_tree = ast.parse(files.capability_code)
        source_constants = {
            node.targets[0].id: node.value
            for node in source_tree.body
            if isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
        }
        try:
            source_languages = {
                str(item).lower()
                for item in ast.literal_eval(source_constants["SUPPORTED_LANGUAGES"])
            }
        except (KeyError, TypeError, ValueError, SyntaxError) as exc:
            raise ValueError("Candidate SUPPORTED_LANGUAGES must be a literal language list.") from exc
        if source_languages != planned_languages:
            raise ValueError("Capability module SUPPORTED_LANGUAGES must match its plan and registry metadata.")

        registry = CapabilityRegistryManager(str(self.registry_path))
        if registry.get_capability(plan.capability_id) is not None:
            raise ValueError(f"Capability ID is already registered: {plan.capability_id}")
        module_dir = (self.generated_dir / plan.capability_id.lower().replace("-", "_")).resolve()
        if module_dir.exists():
            raise ValueError(f"Generated candidate directory already exists: {module_dir}")

        self._validate_candidate_source(files.capability_code)
        self._validate_candidate_tests(files.tests_code)
        module_dir = self.implement_capability(plan, files)
        decision = None
        try:
            validation_root = Path(project_root).resolve()
            generated_root = self.generated_dir.resolve()
            if not generated_root.is_relative_to(validation_root):
                repository_root = Path(__file__).resolve().parents[2]
                if generated_root.is_relative_to(repository_root):
                    validation_root = repository_root
            result = self.test_capability(
                plan.capability_id,
                project_root=str(validation_root),
            )
            if governance_decision_status is None:
                decision = self.governance_gate.make_decision(
                    change_id=f"evolution_{plan.capability_id}",
                    change_type=ChangeType.EVOLUTION,
                    change_description=plan.description,
                    affected_files=[
                        str(module_dir / "capability.py"),
                        str(module_dir / "tests.py"),
                        str(module_dir / "metadata.json"),
                    ],
                    related_capabilities=[plan.capability_id],
                )
                governance_decision_status = decision.decision

            governed = governance_decision_status in {DecisionStatus.AUTO_APPROVED, DecisionStatus.APPROVED}
            dna_result = self.dna.check_action(
                f"promote generated capability {plan.capability_id}",
                affected_files=[
                    str(module_dir / "capability.py"),
                    str(module_dir / "tests.py"),
                    str(module_dir / "metadata.json"),
                ],
                require_rollback=True,
                validated=bool(result.passed and result.meets_coverage_gate),
                governed=governed,
                sandboxed=False,
                controlled_execution=True,
                explicit_user_request=True,
            )
            if not result.passed or not result.meets_coverage_gate or not governed or not dna_result.allowed:
                shutil.rmtree(module_dir, ignore_errors=True)
                return {
                    "capability_id": plan.capability_id,
                    "module_dir": str(module_dir),
                    "implemented": False,
                    "candidate_created": True,
                    "promoted": False,
                    "registered": False,
                    "rolled_back": True,
                    "dna_blocked": not dna_result.allowed,
                    "governance_decision": governance_decision_status.value if isinstance(governance_decision_status, DecisionStatus) else str(governance_decision_status),
                    "dna": {
                        "checked_rule_ids": dna_result.checked_rule_ids,
                        "hard_violations": [rule.id for rule in dna_result.violated_hard_rules],
                        "warnings": dna_result.warnings,
                    },
                    "test_result": {
                        "passed": result.passed,
                        "tests_run": result.tests_run,
                        "tests_failed": result.tests_failed,
                        "coverage_percent": result.coverage_percent,
                    },
                    "generation_method": files.metadata.get("generation_method", "brain_candidate"),
                    "validation_boundary": "disposable_project_copy_with_timeout; not OS-level network/filesystem isolation",
                    "governance_decision_id": getattr(decision, "id", None) if decision is not None else None,
                }

            metadata = dict(files.metadata)
            metadata["test_coverage"] = result.coverage_percent
            metadata["status"] = "active"
            metadata["generated"] = True
            metadata["entry_point"] = plan.entry_point
            registry = CapabilityRegistryManager(str(self.registry_path))
            registered = registry.register_from_dict(metadata)
            if not registered:
                shutil.rmtree(module_dir, ignore_errors=True)
            return {
                "capability_id": plan.capability_id,
                "module_dir": str(module_dir),
                "implemented": bool(registered),
                "candidate_created": True,
                "promoted": bool(registered),
                "registered": bool(registered),
                "rolled_back": not bool(registered),
                "dna_blocked": False,
                "governance_decision": governance_decision_status.value if isinstance(governance_decision_status, DecisionStatus) else str(governance_decision_status),
                "dna": {"checked_rule_ids": dna_result.checked_rule_ids, "warnings": dna_result.warnings},
                "test_result": {
                    "passed": result.passed,
                    "tests_run": result.tests_run,
                    "tests_failed": result.tests_failed,
                    "coverage_percent": result.coverage_percent,
                },
                "generation_method": files.metadata.get("generation_method", "brain_candidate"),
                "validation_boundary": "disposable_project_copy_with_timeout; not OS-level network/filesystem isolation",
                "governance_decision_id": getattr(decision, "id", None) if decision is not None else None,
            }
        except Exception:
            shutil.rmtree(module_dir, ignore_errors=True)
            raise

    def run_evolution_cycle(
        self,
        experience_log,
        min_occurrences: int = 3,
        project_root: str = ".",
    ) -> Optional[EvolutionRecord]:
        """Run a repeated-failure growth cycle through controlled promotion."""
        triggers = self.get_trigger_patterns(experience_log, min_occurrences)
        if not triggers:
            return None

        trigger = triggers[0]
        plan = self.plan_new_capability(trigger)
        outcome = self.develop_capability_for_gap(plan, project_root=project_root)
        test_data = outcome.get("test_result", {})
        test_result = TestRunResult(
            passed=bool(test_data.get("passed")),
            tests_run=int(test_data.get("tests_run", 0) or 0),
            tests_failed=int(test_data.get("tests_failed", 0) or 0),
            coverage_percent=test_data.get("coverage_percent"),
        )
        governance_decision_id = outcome.get("governance_decision_id")
        record = EvolutionRecord(
            capability_id=plan.capability_id,
            trigger_pattern=trigger.pattern,
            trigger_task_ids=list(trigger.trigger_task_ids),
            test_result=test_result,
            governance_decision_id=governance_decision_id,
            registered=bool(outcome.get("registered")),
            commit_message=self.build_commit_message(plan, test_result, governance_decision_id),
        )
        self._save_record(record)
        return record
    def develop_capability_for_gap(
        self,
        plan: CapabilityPlan,
        *,
        project_root: str = ".",
        governance_decision_status: Optional[DecisionStatus] = None,
    ) -> dict:
        """Generate a candidate and send it through the shared promotion gate."""
        files = self.generate_capability_code(plan)
        return self.promote_candidate(
            plan,
            files,
            project_root=project_root,
            governance_decision_status=governance_decision_status,
        )

