from pathlib import Path


def test_delete_endpoint_contract_and_ui_confirmation_guard():
    web_app_source = Path("ui/web_app.py").read_text(encoding="utf-8")
    app_source = Path("ui/web/app.js").read_text(encoding="utf-8")
    html_source = Path("ui/web/index.html").read_text(encoding="utf-8")

    assert 'if not path.startswith("/api/sessions/")' in web_app_source
    assert 'sessions.delete(path.rsplit("/", 1)[-1])' in web_app_source
    assert 'window.confirm(`Delete' in app_source
    assert "event.stopPropagation()" in app_source
    assert "const wasActive=state.sessionId===id" in app_source
    assert "await newChat()" in app_source
    assert 'class="session-delete"' in html_source


def test_navigation_removes_overview_and_keeps_core_views():
    html = Path("ui/web/index.html").read_text(encoding="utf-8")

    assert 'data-view="overview"' not in html
    assert 'id="view-overview"' not in html
    for view in ("chat", "agents", "knowledge", "memory", "reminders", "architecture", "capabilities", "evolution"):
        assert f'data-view="{view}"' in html
        assert f'id="view-{view}"' in html


def test_capability_analysis_is_embedded_in_capabilities_view():
    html = Path("ui/web/index.html").read_text(encoding="utf-8")

    capabilities_start = html.index('id="view-capabilities"')
    evolution_start = html.index('id="view-evolution"')
    capabilities_view = html[capabilities_start:evolution_start]

    assert 'Capability analysis' in capabilities_view
    assert 'Seed vs generated population' in capabilities_view
    assert 'id="capabilityAnalytics"' in capabilities_view
    assert '/api/capabilities' in html
    assert 'showCapability' in html
    assert '/api/dashboard' not in html


def test_architecture_is_the_single_architecture_navigation_surface():
    html = Path("ui/web/index.html").read_text(encoding="utf-8")

    assert html.count('data-view="architecture"') == 1
    assert html.count('id="view-architecture"') == 1
    assert 'Architecture graph' not in html
    assert '10-LAYER SPS PIPELINE' not in html


def test_overview_dashboard_api_is_removed():
    source = Path("ui/web_app.py").read_text(encoding="utf-8")
    assert "def dashboard_data" not in source
    assert 'path=="/api/dashboard"' not in source


def test_capabilities_api_contract_remains_available():
    source = Path("ui/web_app.py").read_text(encoding="utf-8")
    assert 'path == "/api/capabilities"' in source
    assert 'capability_directory()' in source


def test_chat_insights_and_core_navigation_are_wired():
    js = Path("ui/web/app.js").read_text(encoding="utf-8")
    assert "renderChatInsights()" in js
    assert "if(view==='architecture') loadArchitecture()" in js
    assert "if(view==='capabilities') loadCapabilities()" in js
    assert "if(view==='evolution') refreshEvolution()" in js
    assert "language" in js and "capabilities" in js and "Evolution" in js


def test_explicit_target_language_aliases_are_detected():
    import sys
    sys.path.insert(0, str(Path(".").resolve()))
    from ui.web_app import requested_target_language

    assert requested_target_language("generate code in JS") == "javascript"
    assert requested_target_language("write this in JavaScript") == "javascript"
    assert requested_target_language("create a Python program") == "python"
    assert requested_target_language("convert this to Java") == "java"
    assert requested_target_language("explain Python") == ""


def test_historical_capability_provenance_is_exposed():
    source = Path("ui/web_app.py").read_text(encoding="utf-8")
    metadata = Path("capabilities/generated/cap_011_parse_error_handler/metadata.json").read_text(encoding="utf-8")
    html = Path("ui/web/index.html").read_text(encoding="utf-8")

    assert "generated_metadata" in source
    assert "historical_migration" in source
    assert "source_commit" in metadata
    assert "historical_migration" in metadata
    assert "Every generated capability" in html
    assert "Trigger evidence" in html
    assert "Source request" in html
    assert "Validation" in html
    assert ".filename-input{display:none!important}" in html

def test_agent_and_code_knowledge_api_contracts_are_exposed():
    source = Path("ui/web_app.py").read_text(encoding="utf-8")
    html = Path("ui/web/index.html").read_text(encoding="utf-8")
    js = Path("ui/web/app.js").read_text(encoding="utf-8")

    assert 'path == "/api/agents"' in source
    assert 'agent_team.list_runs(20)' in source
    assert 'path == "/api/knowledge"' in source
    assert 'code_graph.refresh_and_search(query, limit=20)' in source
    assert 'id="view-agents"' in html
    assert 'id="view-knowledge"' in html
    assert "async function loadAgents()" in js
    assert "async function loadKnowledge(query='')" in js

def test_personal_memory_api_and_user_controls_are_exposed():
    source = Path("ui/web_app.py").read_text(encoding="utf-8")
    html = Path("ui/web/index.html").read_text(encoding="utf-8")
    js = Path("ui/web/app.js").read_text(encoding="utf-8")

    assert 'path == "/api/memories"' in source
    assert 'personal_memories.add(' in source
    assert 'personal_memories.search(query, limit=100)' in source
    assert 'path.startswith("/api/memories/")' in source
    assert 'personal_memories.delete(memory_id)' in source
    assert 'id="view-memory"' in html
    assert 'id="memoryForm"' in html
    assert 'id="memorySearch"' in html
    assert "async function saveMemory(event)" in js
    assert "async function deleteMemory(id)" in js
    assert "async function loadMemories(query='')" in js

def test_failed_chat_turns_are_persisted_with_their_assistant_explanation():
    source = Path("ui/web_app.py").read_text(encoding="utf-8")
    start = source.index('payload = turn.as_dict()')
    end = source.index('self._send(200 if turn.success else 422, payload)', start)
    persistence_path = source[start:end]

    assert 'persisted_conversation = list(turn.conversation)' in persistence_path
    assert 'payload["conversation"] = persisted_conversation' in persistence_path
    assert 'sessions.save(' in persistence_path
    assert 'if not turn.success:' in persistence_path
    assert 'turn.error or payload.get("error", "")' in persistence_path

def test_chat_ui_keeps_recorded_failed_turns_when_api_returns_422():
    js = Path("ui/web/app.js").read_text(encoding="utf-8")
    send_start = js.index("async function send(){")
    send_end = js.index("\nlet activeRecognition", send_start)
    send_source = js[send_start:send_end]

    assert "const response=await fetch('/api/chat'" in send_source
    assert "response.ok" in send_source
    assert "Array.isArray(d.conversation)" in send_source
    assert "state.conversation=(d.conversation||[])" in send_source
    assert "last.turnData=d" in send_source


def test_agent_run_recovery_is_called_at_web_startup():
    source = Path("ui/web_app.py").read_text(encoding="utf-8")
    assert "agent_team.recover_interrupted_runs()" in source

def test_agents_api_exposes_startup_recovery_summary():
    source = Path("ui/web_app.py").read_text(encoding="utf-8")
    js = Path("ui/web/app.js").read_text(encoding="utf-8")

    assert '"startup_recovery": agent_recovery' in source
    assert "data.startup_recovery?.recovered_runs" in js
    assert "Recovered at startup" in js

def test_reminder_api_and_dashboard_controls_are_exposed():
    source = Path("ui/web_app.py").read_text(encoding="utf-8")
    html = Path("ui/web/index.html").read_text(encoding="utf-8")
    js = Path("ui/web/app.js").read_text(encoding="utf-8")

    assert 'path == "/api/reminders/due"' in source
    assert 'path == "/api/reminders"' in source
    assert 'reminders.claim_due(limit=50)' in source
    assert 'reminders.create(' in source
    assert 'reminders.complete(reminder_id)' in source
    assert 'reminders.delete(reminder_id)' in source
    assert 'id="view-reminders"' in html
    assert 'id="reminderForm"' in html
    assert 'id="enableReminderNotifications"' in html
    assert "async function pollReminderNotifications()" in js
    assert "window.setInterval(pollReminderNotifications,30000)" in js

def test_chat_sends_local_timezone_for_explicit_reminder_creation():
    app_source = Path("ui/web_app.py").read_text(encoding="utf-8")
    js_source = Path("ui/web/app.js").read_text(encoding="utf-8")

    assert 'reminder_store=reminders' in app_source
    assert 'local_timezone=str(data.get("timezone", "UTC"))' in app_source
    assert "timezone:reminderTimezone()" in js_source
    assert "create_from_explicit_chat_request" in Path("automation/reminder_store.py").read_text(encoding="utf-8")

def test_reminder_notifications_are_acknowledged_and_failed_claims_released():
    source = Path("ui/web_app.py").read_text(encoding="utf-8")
    js = Path("ui/web/app.js").read_text(encoding="utf-8")
    store = Path("automation/reminder_store.py").read_text(encoding="utf-8")

    assert 'path.endswith("/notified")' in source
    assert 'reminders.acknowledge_notification(reminder_id)' in source
    assert 'path.endswith("/release")' in source
    assert 'reminders.release_notification_claim(reminder_id)' in source
    assert "reminderUrl+'/notified'" in js
    assert "reminderUrl+'/release'" in js
    assert "def acknowledge_notification(" in store
    assert "def release_notification_claim(" in store

def test_agents_dashboard_renders_persisted_m4_subtasks():
    js = Path("ui/web/app.js").read_text(encoding="utf-8")
    html = Path("ui/web/index.html").read_text(encoding="utf-8")
    agent_team = Path("brain/agent_team.py").read_text(encoding="utf-8")
    assistant = Path("core/assistant_service.py").read_text(encoding="utf-8")

    assert 'const subTasks=latest?.tasks||[]' in js
    assert 'id="agentTaskBoard"' in html
    assert "agent_task_plan" in assistant
    assert "self.agent_team.record_task_plan(agent_run_id, planned_tasks)" in assistant
    assert "def start_task(" in agent_team
    assert "def complete_task(" in agent_team
    assert "def fail_task(" in agent_team
    assert "def block_task(" in agent_team

def test_m6_reflections_are_exposed_in_agents_api_and_dashboard():
    source = Path("ui/web_app.py").read_text(encoding="utf-8")
    html = Path("ui/web/index.html").read_text(encoding="utf-8")
    js = Path("ui/web/app.js").read_text(encoding="utf-8")

    assert "from brain.reflection_store import M6ReflectionStore" in source
    assert 'reflection_store=m6_reflections' in source
    assert '"reflections": reflections' in source
    assert '"reflection_error": reflection_error' in source
    assert "except ReflectionStoreError as exc" in source
    assert 'id="agentReflections"' in html
    assert "const reflections=data.reflections||[]" in js
    assert "data.reflection_error" in js
    assert "the reflection file was not reset" in js
    assert "data.startup_reflection_errors||[]" in js
    assert "M6 reflections will appear" in js

def test_startup_recovery_records_m6_reflections_for_interrupted_runs():
    source = Path("ui/web_app.py").read_text(encoding="utf-8")
    team = Path("brain/agent_team.py").read_text(encoding="utf-8")

    assert 'agent_recovery = agent_team.recover_interrupted_runs()' in source
    assert 'for recovered_run_id in agent_recovery.get("recovered_run_ids", [])' in source
    assert 'm6_reflections.record(recovered_run)' in source
    assert '"recovered_run_ids": [run_id for run_id in recovered_run_ids if run_id]' in team

def test_local_offline_voice_api_and_web_controls_are_exposed():
    source = Path("ui/web_app.py").read_text(encoding="utf-8")
    html = Path("ui/web/index.html").read_text(encoding="utf-8")
    js = Path("ui/web/app.js").read_text(encoding="utf-8")
    voice = Path("voice/local_transcriber.py").read_text(encoding="utf-8")

    assert 'path == "/api/voice/status"' in source
    assert 'path == "/api/voice/transcribe"' in source
    assert "base64.b64decode(encoded, validate=True)" in source
    assert "23 * 1024 * 1024 if path == \"/api/voice/transcribe\"" in source
    assert 'id="voiceMode"' in html
    assert '<option value="local">Local offline</option>' in html
    assert '<option value="browser">Browser recognition</option>' in html
    assert "new MediaRecorder" in js
    assert "getUserMedia" in js
    assert "transcribeLocalVoice" in js
    assert "runtime_downloads" in voice
    assert "device=\"cpu\"" in voice
    assert "compute_type=\"int8\"" in voice

def test_local_system_tts_api_and_chat_output_mode_are_exposed():
    source = Path("ui/web_app.py").read_text(encoding="utf-8")
    html = Path("ui/web/index.html").read_text(encoding="utf-8")
    js = Path("ui/web/app.js").read_text(encoding="utf-8")
    tts = Path("voice/local_system_tts.py").read_text(encoding="utf-8")

    assert "from voice.local_system_tts import LocalSystemTTS, LocalSystemTTSError" in source
    assert "status[\"local_tts\"] = local_system_tts.status()" in source
    assert 'path == "/api/voice/synthesize"' in source
    assert "local_system_tts.synthesize(" in source
    assert 'self._send(200, audio, "audio/wav")' in source
    assert 'id="ttsMode"' in html
    assert '<option value="local">Local system voice</option>' in html
    assert "fetch('/api/voice/synthesize'" in js
    assert "new Audio(objectUrl)" in js
    assert "Local speech output unavailable" in js
    assert "runtime_downloads" in tts
    assert "No installed Urdu system voice" in tts

def test_local_system_tts_is_optional_and_returns_audio_wav():
    server = Path("ui/web_app.py").read_text(encoding="utf-8")
    js = Path("ui/web/app.js").read_text(encoding="utf-8")
    html = Path("ui/web/index.html").read_text(encoding="utf-8")
    optional = Path("requirements-tts.txt").read_text(encoding="utf-8")

    assert 'path == "/api/voice/synthesize"' in server
    assert 'self._send(200, audio, "audio/wav")' in server
    assert 'response_type = content_type if content_type.startswith("audio/")' in server
    assert 'id="ttsMode"' in html
    assert "value=\"browser\"" in html
    assert "value=\"local\"" in html
    assert "fetch('/api/voice/synthesize'" in js
    assert "audio.play()" in js
    assert "pyttsx3>=2.99" in optional
    assert "requirements-tts.txt" not in Path("requirements.txt").read_text(encoding="utf-8")

def test_web_voice_service_honors_local_model_environment_override():
    source = Path("ui/web_app.py").read_text(encoding="utf-8")
    transcriber = Path("voice/local_transcriber.py").read_text(encoding="utf-8")

    assert "local_voice = LocalWhisperTranscriber()" in source
    assert 'os.environ.get("MIA_WHISPER_MODEL_PATH")' in transcriber

