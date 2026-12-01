# SPS-CA

SPS-CA (Self-Programming System) is the canonical ten-layer architecture and runtime foundation for **Mia**, a local-first personal AI assistant. The current implementation combines a replaceable Brain, conversational coding capabilities, persistent experience, controlled self-programming, agent-role orchestration and user-managed memory. Broader independent autonomy, fully offline speech and computer control remain under development.

## What makes SPS-CA different

A normal coding assistant can map a prompt directly to a tool or capability. SPS-CA records evidence, reasons about the task, evaluates existing capability fitness, and makes an explicit growth decision before evolution.

A disagreement is evidence, not an automatic capability-creation command.

## Canonical architecture

```text
                         USER
                          │
                 Prompt + Code/File
                          │
                          ▼
               CanonicalSPSPipeline
                          │
             ┌────────────┴────────────┐
             │                         │
             ▼                         ▼
      SPS Architecture          Brain boundary
             │                         │
             ├─ L1 Software DNA       │
             ├─ L2 Governance         │
             ├─ L3 Cognitive ◄──────── Brain
             ├─ L4 Knowledge          │
             ├─ L5 Experience         │
             ├─ L6 Meta-Learning      │
             ├─ L7 Adaptation         │
             ├─ L8 Evolution ──► Capability
             │                 reuse/create
             ├─ L9 Verification
             └─ L10 Execution
                          │
                          ▼
                Result + Modified Code
                          │
                          ▼
                Experience / Trace / Evidence
                          │
                          ▼
                     Future Evolution
```

The authoritative layer manifest is `layers/architecture.py`. The Brain is deliberately outside the ten-layer count and is not a capability.

## SPS Growth Decision

```text
                 SPS Growth Decision
                         │
          ┌──────────────┼──────────────┐
          ▼              ▼              ▼
        Reuse          Adapt          Evolve
          │              │              │
          │              │       ┌──────┼──────┐
          │              │       ▼      ▼      ▼
          │              │    Improve Compose Create
```

The full reasoning path is:

```text
Disagreement / execution evidence
        ↓
Experience
        ↓
Meta-Learning
        ↓
Brain / Cognitive reasoning
        ↓
SPS Growth Decision
        ↓
reuse | adapt | improve | compose | create | defer
```

Creation happens only when evidence and governance justify a genuine capability gap.

## The ten layers

| Layer | Responsibility |
|---|---|
| L1 Software DNA | Contracts, invariants, capability shape, system identity |
| L2 Governance | Risk, authorization, policy, approval and rollback gates |
| L3 Cognitive | Reasoning, intent interpretation, planning and Brain integration |
| L4 Knowledge | Project facts, code context, snapshots and validation knowledge |
| L5 Experience | Execution outcomes, disagreements, traces and feedback evidence |
| L6 Meta-Learning | Capability evaluation, strategy selection and learning from evidence |
| L7 Adaptation | Environment-specific adaptation and controlled behavioral adjustment |
| L8 Evolution | Growth decision, capability evolution and governed self-programming |
| L9 Verification | Validation, testing, sandbox checks and evidence quality |
| L10 Execution | Authorized file changes, execution adapters and final delivery |

## Capability model

The repository has one canonical registry at `capabilities/registry.json`. Canonical capabilities are intent-oriented and are executed through `capabilities/canonical_runtime.py`.

The ten canonical capability IDs are:

`CAP-001` Code Generation, `CAP-002` Code Modification, `CAP-003` Code Explanation & Analysis, `CAP-004` Bug Detection & Diagnosis, `CAP-005` Bug Fixing, `CAP-006` Refactoring & Optimization, `CAP-007` Test Generation, `CAP-008` Documentation Generation, `CAP-009` Code Validation & Review, and `CAP-010` Project/File Operations.

Retired legacy implementations that remain useful for historical compatibility use semantic folder names rather than colliding numeric capability prefixes. Retired metadata is ignored by seed discovery.

Generated capabilities belong under `capabilities/generated/` and are registered only through the capability registry after verification and governance checks. Layer 8 stores an explicit `allowed_intents` list and `forbidden_intents` list in each generated capability's metadata. M3 may reuse a generated capability only when the current task intent is explicitly allowed and not forbidden. Older generated metadata without an intent policy is migrated conservatively to `code_modification` only (and not `test_generation`); an explicitly empty allow-list continues to deny every intent.

## Runtime lifecycle

```text
1. Receive prompt + optional code/file
2. Detect language and classify intent
3. Load Software DNA and governance constraints
4. Reason over request, project context and available capabilities
5. Select the safest viable capability strategy
6. Execute through the authorized execution path
7. Verify the result
8. Record outcome, trace and evidence
9. Reuse successful capability knowledge later
10. Escalate persistent gaps to SPS Growth Decision when justified
```

## Repository structure

```text
SPS_CA/
├── brain/                     # Separate reasoning/model boundary
├── capabilities/              # Canonical registry, runtime, seeds and generated capabilities
├── core/                      # Canonical pipeline and shared orchestration
├── layers/                    # The ten SPS layers
├── memory/                    # Persistent memory interfaces
├── models/                    # Model/provider configuration
├── governance/                # Governance support
├── experience/                # Experience and evidence handling
├── evaluation/                # Scenario data and evaluation assets
├── sandbox/                   # Controlled validation/execution boundary
├── runtime/                   # Runtime integration
├── ui/                        # Web/interaction layer
├── testing/                   # End-to-end and scenario tests
├── scripts/                   # Descriptive maintenance/evaluation utilities
├── notebooks/                 # Optional Colab/Jupyter entry points
└── docs/                      # Canonical project documentation
```

## Running SPS-CA

Install the Python dependencies:

```bash
pip install -r requirements.txt
```

Run the test suite:

```bash
pytest -q
```

Run the web UI using the repository's configured launcher:

```bash
python -m ui.web_app
```

The Brain provider is configured under `models/`. Ollama is the default provider; model selection is replaceable without changing the ten-layer architecture.

## Conversation and voice interaction

The web chat includes optional browser speech input (English and Urdu locale selection) and spoken assistant replies. Voice input uses the browser Speech Recognition implementation and requires microphone permission; availability and audio processing behavior depend on the browser. Spoken replies use the browser Speech Synthesis engine. This is a browser-native first milestone, not yet a fully offline/local speech pipeline or wake-word listener.

The web chat can retrieve a small number of relevant excerpts from earlier saved sessions and provide them to the Brain as historical context. Retrieval is local and dependency-free, using bounded lexical matching over saved conversation text; it does not merge old messages into the active transcript or claim semantic recall. The latest user request remains authoritative. Session data stays in the runtime data store and must not be committed to Git.

## General assistant conversation

The web chat routes ordinary non-code messages through a dedicated Brain conversation method. This preserves the user's current conversation, relevant Layer 4 project context, Layer 5 experience, prior-chat excerpts and explicitly saved personal memories, but does not invent or invoke a coding capability. M1–M6 still record the turn; M4 records that no source capability was needed, and M5 checks that the response is non-empty. Coding and project requests continue through M3's dependency-aware task planner and M4's registered capability executor. The conversational Brain path does not claim to browse, operate the computer or perform external actions.

## Mia M1–M6 agent team

The conversational SPS service now coordinates six specialist roles through one persistent run/task board:

| Agent | Ownership |
|---|---|
| M1 Coordinator | Accepts the objective and scopes it against Software DNA |
| M2 Memory & Context | Gathers active history, recalled conversations, Knowledge, Experience and relevant prior M6 reflections |
| M3 Planner | Uses the replaceable Brain task planner to decompose requests into ordered, dependency-aware tasks |
| M4 Builder & Executor | Executes validated tasks sequentially through registered capabilities, persists each subtask's lifecycle and passes completed dependency results forward |
| M5 Reviewer & Verifier | Reviews task outcomes, rejects empty results and runs a Python AST syntax preflight on changed Python source |
| M6 Learning & Reflection | Stores a structured, idempotent lesson from the finalized agent run |

The board persists task owner, dependencies, lifecycle status, timestamps, output/error summaries and a run status. An upstream failure blocks dependent work; M6 remains available for post-run reflection. M6 writes a bounded reflection record with task counts, failure evidence and suggested next actions to `runtime/m6_reflections.json`; M2 retrieves relevant older lessons in later planning. Reflections are engineering outcomes, not personal memories, and do not trigger automatic actions. The web UI exposes the latest/recent runs and reflections under **Agents**, backed by `GET /api/agents`. Runtime task/reflection data is local and excluded from Git.

M1–M6 are coordinated in-process around the existing Brain and SPS capability pipeline. M3 creates a dependency-validated multi-task plan and permits one correction retry when the model returns malformed or policy-invalid JSON; the validator is rerun unchanged and a second invalid response fails safely. M4 passes completed dependency outputs to later tasks and blocks tasks whose prerequisites failed. Failed compound edits return the original working source. M5 performs a Python AST syntax preflight when changed Python source is returned, but does not run external project tests. M4 task records are stored inside the persistent agent run and exposed in the Agents dashboard; startup recovery marks interrupted subtasks failed/blocked rather than replaying an uncertain capability call. The roles are not yet six independently hosted model processes; parallel delegation, safe checkpoint-based resume and broader independent agent reasoning remain future work.

## Layer 5 Experience durability

The append-only Experience log is the source of truth for task outcomes. It is saved using atomic replacement and refuses to load malformed JSON, invalid task records or invalid metrics rather than treating corruption as an empty history. The long-term learning summary is derived from Experience; it validates nested summary structure and, if corrupt, Mia preserves a `.corrupt` copy and rebuilds the summary from the intact Experience log. This recovery does not invent missing Experience records.

## M6 learning reflections

M6 creates one reflection per finalized agent run. The reflection captures the goal, run status, completed/failed/blocked task counts, involved capabilities, a bounded digest of each task's instruction/summary/findings/error, M5 review findings, a short evidence-based lesson and bounded next-step suggestions. Records are idempotent by run ID and capped locally. M2 searches relevant reflections by run goal, capability and task failure details, then adds matches as historical planning context on future turns. They are separate from explicitly saved personal memories and never launch code changes, reminders or external actions. The **Agents** dashboard displays these reflections for review.

## Layer 4 code knowledge graph

The web runtime maintains an incremental source index at `runtime/code_graph.json`. It indexes supported Python, JavaScript, TypeScript, Java, Go and C# files; records file and declaration nodes; and builds lightweight `defines`, `imports` and name-based `calls` relationships. It skips generated/runtime, dependency, hidden and private folders, bounds file and graph size, and stores only source metadata/symbols rather than source contents. Indexed files are never executed.

The conversational M2 context agent refreshes the graph and supplies a small ranked set of relevant file/symbol matches to the Brain as Layer 4 Knowledge context. The **Code knowledge** view allows searching indexed paths and symbols. The API is `GET /api/knowledge?q=...`. This is a lightweight static index, not yet a full semantic/vector database, language-server-grade call graph or live IDE index.

## Controlled Layer-8 capability evolution

AI-designed capabilities are passed through the controlled Layer-8 promotion path. The Brain designer must produce a Python capability module with `run`, `SUPPORTED_LANGUAGES` and `TRIGGER_PATTERN`, plus a test module. Layer 8 reserves `CAP-001` through `CAP-010` for canonical seed capabilities; generated IDs begin at `CAP-011`. It validates candidate identity, explicit intent policy, target languages, module constants, registry ID uniqueness and candidate-directory uniqueness before writing. Static AST checks reject selected dangerous imports, calls, reflective built-in access and file-write primitives. The test runner copies the repository to a disposable temporary directory, skips symbolic links and secret files, passes a minimal environment without inherited API credentials or arbitrary `PYTHONPATH`, and runs the candidate's pytest module with a 120-second timeout. Layer 1 records this as controlled execution, not as an OS-level sandbox. After the test/coverage gate, Software DNA and Governance must approve the promotion before the capability is added through the canonical Layer-9 registry. Failed or unapproved candidates are rolled back. The base `EvolutionEngine` registration/development/evolution-cycle methods fail closed; callers and demos must use the controlled package engine.

**Validation limit:** the temporary project copy protects the active checkout from ordinary test writes, but it is not an OS-level sandbox. It does not fully isolate network access, absolute-path access or every possible Python execution primitive. Do not treat generated-capability execution as safe against hostile code; true OS-level isolation remains open work.

## Offline local voice input

Mia Chat includes an optional local speech-to-text mode backed by faster-whisper. It records audio with the browser's `MediaRecorder`, sends the recording to the local Mia server, and transcribes it with a CPU `int8` model from disk. English and Urdu are supported, with automatic language detection available. Runtime model downloads are disabled: if the model is missing or incomplete, Mia reports the setup requirement and does not contact Hugging Face.

One-time setup while online:

```bash
pip install -r requirements-voice.txt
python scripts/download_voice_model.py --model base
```

The model is stored under `models/voice/faster-whisper-base` and is excluded from Git. `tiny`, `base` and `small` are supported by the setup script. To point Mia at a different already-downloaded CTranslate2 model directory, set `MIA_WHISPER_MODEL_PATH` before starting the server. The browser requires microphone permission; recordings are capped at 60 seconds in the UI and 16 MB at the server boundary, and temporary audio files are deleted after transcription.

## Local system speech output

The **Speak replies** control supports both browser speech and an optional local system-voice backend. The local backend uses voices already installed in Windows SAPI5, macOS NSSpeechSynthesizer or Linux eSpeak through `pyttsx3`; it generates a WAV on the Mia server and returns it to the browser. It does not download speech models or contact a hosted TTS service.

Optional setup:

```bash
pip install -r requirements-tts.txt
```

Choose **Local system voice** in Chat's speech-output selector. Mia matches the requested language against installed voice metadata and reports clearly when an English or Urdu voice is not installed. To add Urdu output, install an Urdu speech voice in the operating system first. Output quality, supported languages and playback behavior depend on the host's speech engine. The current upstream pyttsx3 release metadata lists Python classifiers through 3.13; Python 3.14 installation/driver compatibility has not been verified, so use a compatible Python environment if the optional package fails to install.

**Voice boundary:** Offline input uses the optional faster-whisper model; offline output uses installed OS voices, not a bundled neural voice. Browser SpeechRecognition and browser SpeechSynthesis remain available as fallbacks. Wake-word detection and interruption handling are not yet implemented.

## Local reminders

Mia includes a local reminder queue stored at `runtime/reminders.json`. Reminders have timezone-aware due times, can be completed or deleted, and are claimed only once for browser notification delivery. The **Reminders** view uses the browser's local timezone and can request notification permission. The dashboard polls for due reminders while it is open; reminders remain stored if the browser is closed, but background notifications are not delivered until the dashboard is open again.

In Chat, Mia accepts explicit requests such as `Remind me tomorrow at 9:30 AM to review the build` or `Remind me on 2026-12-02 at 14:15 to check the project build`. It uses the browser-provided IANA timezone, requires a concrete time, rejects past times, and confirms only after the reminder has been saved. Ambiguous reminder requests are not silently scheduled. This reminder queue stores reminders only; it does not execute arbitrary commands or control the computer.

## User-controlled personal memory

Mia has a separate local personal-memory store at `runtime/personal_memories.json`. Users can deliberately save preferences, project facts, goals, workflows, environment details and other facts from the **Saved Memory** view, search the saved entries, and delete them. The service does not automatically promote every chat message into a personal fact. A clearly phrased instruction such as “Remember that I prefer local models” or “Save memory: …” can create a record directly from chat; reminders and ordinary statements are not auto-saved, and obvious credentials are rejected. M2 retrieves a bounded set of relevant saved records alongside prior-chat excerpts and supplies them to the Brain as historical context. The API supports `GET /api/memories`, `POST /api/memories` and `DELETE /api/memories/{id}`. Runtime memory files are excluded from Git.

## Evidence and evaluation

The growth evaluation assets exercise capability routing and autonomous evolution strategies. The scenario count is a benchmark parameter, not an architectural layer or lifecycle phase. The current benchmark contains 490 routing cases, 500 evolution-strategy cases and 10 lifecycle proof cases.

Use:

```bash
python scripts/generate_growth_scenarios.py
python scripts/evaluate_growth_scenarios.py
```

The Colab notebook is `notebooks/sps_ca_evolution_benchmark.ipynb`.

## Documentation map

- [`docs/MIA_STATUS.md`](docs/MIA_STATUS.md) — current Mia implementation, open development and verification status
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — ten-layer architecture and Brain boundary
- [`docs/PIPELINE.md`](docs/PIPELINE.md) — canonical runtime sequencing and growth decision
- [`docs/CAPABILITIES.md`](docs/CAPABILITIES.md) — capability registry, lifecycle and naming rules
- [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) — setup, testing and repository conventions
- [`docs/TROUBLESHOOTING.md`](docs/TROUBLESHOOTING.md) — common local/Colab runtime issues

## Design rules

SPS-CA is maintained as one coherent implementation. The repository does not use staged architecture plans, duplicate capability IDs, or historical planning documents as part of the product surface. Documentation describes the current system, not abandoned implementation timelines.
