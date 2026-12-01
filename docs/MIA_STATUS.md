# Mia Development Status

**Repository:** `muhammadnaumantahir/SPS_CA`  
**Required branch:** `main`  
**Updated:** 2026-12-01

Mia is the personal-assistant product built on the existing ten-layer Self-Programming Software (SPS) architecture. This status tracks implementation separately from runtime verification. A feature is not considered runtime-verified merely because its source and tests have been committed.

## Implemented foundations

| Area | Implementation | Verification |
|---|---|---|
| Ten-layer SPS architecture | Existing canonical architecture and layer manifest retained | Existing repository tests; this work did not execute the full suite |
| Replaceable Brain / Ollama | Provider-neutral Brain and local Ollama default retained | Runtime model availability not checked in this session |
| General assistant conversation | Non-code messages use a dedicated Brain response path with conversation, knowledge, experience and memory context; still recorded by M1–M6 | General conversation routing tests added; runtime model availability pending |
| Explicit remember from chat | Clear remember/save phrasing creates user-approved memories; ordinary messages and reminders are not auto-saved; obvious credentials are rejected | Memory-store and assistant integration tests added; execution pending |
| Persistent chat sessions | JSON-backed atomic session writes, thread-safe read-modify-write operations and fail-closed corruption handling | Session persistence, corruption-preservation and concurrent-create tests added; execution pending |
| Layer 5 Experience and long-term learning | Append-only Experience history uses atomic writes, validates task/metric records and shares a per-file lock across request-scoped service instances; derived summary validates nested schema and can be backed up/rebuilt | Corruption, schema, atomic-write, cross-service concurrency, summary recovery and assistant-service tests added; execution pending |
| Cross-session recall | Bounded local lexical search of previous saved conversations | Focused tests added; execution pending |
| Explicit personal memory | Save, list, search, deduplicate and delete user-approved records; malformed JSON is preserved and reported rather than overwritten | Focused persistence and corruption-preservation tests added; execution pending |
| M1–M6 orchestration | Persistent role lifecycle, dependency gates, per-task ledger, failure/block states, M6 finalization/restart recovery with reflection backfill for interrupted runs, structured M6 reflections with bounded task evidence, M2 retrieval of relevant prior lessons, and non-blocking fallback when reflection storage is corrupt by goal or failure detail | Lifecycle, recovery, reflection-store, task-evidence search, service retrieval and startup-recovery backfill, corrupt-store fallback and preservation tests added; execution pending |
| M3 task planning | Dependency-aware plans (max 12 tasks) validate IDs, instructions, dependencies, capability intent/language policy and allow one correction retry after an invalid model plan | Planner retry, policy and registry-migration tests added; execution pending |
| M4 task execution | Ordered capability delegation with persistent per-task owner/status/dependency/timestamps/summaries/findings; dependent work is blocked on failure and failed compound edits roll back to the original source | Agent-team ledger, service integration and restart-recovery tests added; execution pending |
| M5 result review | Reviews task outcomes, checks changed Python with `ast.parse`, rejects empty/invalid output, and reports external project tests as not run | Syntax-review and rollback tests added; execution pending |
| Layer 4 code graph | Incremental local index for Python, JavaScript, TypeScript, Java, Go and C#; file/symbol/import/call edges | Graph tests added; execution pending |
| Layer 8 AI capability promotion | Generated IDs begin at CAP-011 after the ten canonical seed IDs; candidate identity and ID collision, intent policy, language metadata and AST contracts are checked before writes; tests run in a disposable copy with secret-file and symlink exclusions, minimal environment, plugin autoload disabled and timeout; DNA/Governance gate canonical Layer-9 admission; base direct registration fails closed | Promotion, rollback, safety, policy, and copy-boundary tests added; execution pending; temporary-copy runner is not OS-level isolation |
| Browser voice | Browser speech recognition and synthesis with English/Urdu locale selection | Browser support and microphone permission required; manual check pending |
| Offline local voice input | Optional local faster-whisper CPU/int8 transcription, local model directory only, one-time model setup script, MediaRecorder UI and bounded audio API; browser recognition is a fallback | Transcriber/unit and API/UI contract tests added; package/model installation, microphone and browser runtime checks pending |
| Offline local speech output | Native Windows System.Speech through PowerShell (no Python TTS package required); optional pyttsx3 adapter on macOS/Linux; WAV API and Chat output selector; selects installed English/Urdu voices only | System TTS unit tests, native Windows script tests and API/UI contract tests added; actual OS voice installation and playback checks pending; macOS/Linux Python 3.14 compatibility unverified |
| Local reminders | Timezone-aware atomic reminder store, explicit chat scheduling, complete/delete controls and acknowledged/retryable browser notifications; malformed JSON is preserved | Reminder storage/parser, retry, DST and corruption-preservation tests added; execution/browser check pending |
| Failed-turn chat persistence | Failed/rejected responses are stored with assistant explanation and review metadata; HTTP 422 is rendered as a chat result | API and UI contract tests added; execution pending |
| Agent dashboard | Recent M1–M6 runs, persistent M4 task breakdown and M6 lesson/next-action reflections; interrupted runs are recovered at server startup | Browser/API contract tests added; browser check pending |
| Code knowledge dashboard | Query indexed files/symbols and refresh graph | Browser/API check pending |
| Saved Memory dashboard | Save, search, inspect and delete personal memories | Browser/API check pending |

## M1–M6 responsibilities

| Agent | Responsibility | Current boundary |
|---|---|---|
| M1 Coordinator | Accepts the objective and checks Software DNA | In-process lifecycle role |
| M2 Memory & Context | Combines chat recall, saved memories, Layer 4 graph results, Experience and relevant M6 reflections | Local bounded retrieval |
| M3 Planner | Produces a validated ordered task/dependency graph | Uses the replaceable local/remote provider configured for Brain |
| M4 Builder & Executor | Invokes registered capabilities and forwards dependency outputs | Sequential capability execution through SPS |
| M5 Reviewer & Verifier | Reviews task status and checks changed Python source syntax | No project-wide test suite is run by chat |
| M6 Learning & Reflection | Stores idempotent structured lessons, task counts, failure evidence and suggested next actions after run finalization | Local JSON persistence; reflections remain separate from personal memory and never trigger automatic actions |

This is a coordinated in-process agent team. It is not yet six independently hosted model processes or a parallel distributed worker cluster.

## Remaining development

These areas must remain open until their implementation and evidence are available:

1. Rich semantic memory (embeddings/vector retrieval, user identity model, memory consolidation and confidence/expiry controls).
2. Independent and parallel M1–M6 workers, queued task leases, durable task checkpoints for true resume, and controlled retries. Task states are persisted and interrupted tasks are marked failed/blocked at startup; LLM/capability work is not automatically replayed.
3. Stronger repository graph support (more language parsers, symbol resolution, call-site accuracy, cross-project indexing and incremental watch mode).
4. Autonomous exploration, curiosity, scheduled research and proactive suggestions with user-configurable permissions and quiet hours.
5. Neural/local bundled speech voices with high-quality multilingual output, wake-word detection and interruption handling. Offline speech-to-text is optional faster-whisper; speech output uses Windows-native System.Speech or optional pyttsx3 on macOS/Linux. Actual OS voice/device playback checks remain pending; Python 3.14 compatibility is unverified only for the non-Windows pyttsx3 path.
6. Safe computer control with an explicit allowlist, preview/approval gates, audit trail and rollback.
7. Advanced visual/3D assistant interface.
8. Runtime packaging, installation/startup checks and end-to-end browser verification.
9. Broader general-assistant skills (calendar integrations, web research, document handling and external services) with explicit permission boundaries. Current reminders are local and browser-delivered only while the dashboard is open; no arbitrary task execution or background notification daemon exists.

## Safety and data boundaries

- Preserve all ten SPS layers and keep the Brain separate from capabilities.
- Local Ollama remains the default model route; paid APIs are not required for the core path.
- Runtime sessions, agent runs, personal memories, reminders and the source graph are stored under `runtime/` and excluded from Git. JSON stores use atomic replacement and fail closed on malformed records rather than silently replacing user data with an empty store. Layer 5 Experience is the authoritative append-only task history; the long-term summary can be rebuilt from it after backing up a corrupt derived file.
- Personal facts are only persisted through explicit memory-save operations; old conversation excerpts are a separate recall source.
- Code-graph indexing reads source metadata and does not execute indexed files.
- Layer 8 candidate tests run in a disposable copy of the project with secret-file/symlink exclusions, pytest plugin autoload disabled and a 120-second timeout; this protects the active checkout from ordinary test writes but is not an OS-level network/filesystem sandbox. True isolation remains an open requirement before broad autonomous self-modification.
- M5's Python AST check is a syntax preflight only. It is not a substitute for project tests, security review or runtime verification.
- Browser speech support depends on the selected browser and may use browser-managed services; it is not described as fully offline.

## Local verification after development

Run these focused checks first:

```bash
pytest -q brain/tests/test_agent_team.py brain/tests/test_task_planner.py brain/tests/test_reflection_store.py
pytest -q automation/tests/test_reminder_store.py
pytest -q layers/layer_08_evolution/tests/test_evolution_engine.py layers/layer_08_evolution/tests/test_controlled_evolution.py layers/capability_registry/tests/test_registry_manager.py brain/tests/test_ai_evolution.py
pytest -q layers/layer_04_knowledge/tests/test_code_graph.py layers/layer_05_experience/tests/test_experience_log.py layers/layer_05_experience/tests/test_long_term_learning.py memory/tests/test_personal_memory.py
pytest -q core/tests/test_assistant_service.py ui/tests/test_web_api_contract.py
pytest -q voice/tests/test_local_transcriber.py voice/tests/test_local_system_tts.py
pytest -q ui/tests/test_session_store.py
```

Then run the full repository suite when ready:

```bash
pytest -q
```

Start the web app with:

```bash
python -m ui.web_app
```

Open the local Mia dashboard and manually verify Chat (including a compound analyze-then-fix request), Voice (install optional Whisper base model; test English/Urdu input; test Local system voice with installed English/Urdu OS voices and browser speech fallback), Agents (confirm the task board, M6 task evidence and reflections match the latest run), Code Knowledge, Saved Memory, Reminders (including a browser notification and retry), Architecture, Capabilities and Evolution. Confirm microphone permissions and test both English and Urdu recognition with the browser being used.

**Current evidence:** source and test changes have been pushed to `main`; the focused tests and full suite have not been executed in this development session.
