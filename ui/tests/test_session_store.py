import pytest
from concurrent.futures import ThreadPoolExecutor

from ui.session_store import SessionStore


def test_session_create_save_reload(tmp_path):
    store = SessionStore(tmp_path / "sessions.json")
    created = store.create()
    assert created["title"] == "New chat"
    saved = store.save(created["id"], [{"role": "user", "content": "hello"}], "print('x')", "main.py", "python", 0.98, "qwen")
    assert saved["conversation"][0]["content"] == "hello"
    assert store.get(created["id"])["code"] == "print('x')"
    assert store.list()[0]["id"] == created["id"]


def test_corrupt_store_is_preserved_and_rejected(tmp_path):
    path = tmp_path / "sessions.json"
    original = "not-json"
    path.write_text(original, encoding="utf-8")
    store = SessionStore(path)

    with pytest.raises(ValueError, match="invalid JSON"):
        store.list()

    assert path.read_text(encoding="utf-8") == original


def test_delete_removes_only_requested_chat(tmp_path):
    store = SessionStore(tmp_path / "sessions.json")
    first = store.create("First")
    second = store.create("Second")

    assert store.delete(first["id"]) is True
    assert store.get(first["id"]) is None
    assert store.get(second["id"])["title"] == "Second"
    assert [s["id"] for s in store.list()] == [second["id"]]


def test_delete_nonexistent_chat_is_safe(tmp_path):
    store = SessionStore(tmp_path / "sessions.json")
    existing = store.create("Existing")

    assert store.delete("does-not-exist") is False
    assert store.get(existing["id"]) is not None

def test_search_memory_finds_relevant_older_conversation_and_excludes_current(tmp_path):
    store = SessionStore(tmp_path / "sessions.json")
    old = store.create("Mia voice and memory")
    store.save(old["id"], [
        {"role": "user", "content": "Please remember that Mia should use Ollama locally and support voice conversations."},
        {"role": "assistant", "content": "Mia will prioritize local Ollama inference and voice interaction."},
    ], "", "main.py", "unknown", 0.0, "qwen")
    current = store.create("Current coding task")
    store.save(current["id"], [{"role": "user", "content": "Fix this bug"}], "", "main.py", "python", 0.9, "qwen")

    results = store.search_memory("Mia Ollama voice", exclude_session_id=current["id"])

    assert results
    assert results[0]["session_id"] == old["id"]
    assert "Ollama" in results[0]["content"] or "Ollama" in results[0]["title"]


def test_search_memory_returns_empty_for_generic_or_unmatched_query(tmp_path):
    store = SessionStore(tmp_path / "sessions.json")
    old = store.create("Old chat")
    store.save(old["id"], [{"role": "user", "content": "Discussed local inference"}], "", "main.py", "unknown", 0.0, "qwen")

    assert store.search_memory("and the please") == []
    assert store.search_memory("unrelated spacecraft topic") == []

def test_concurrent_session_creates_do_not_overwrite_each_other(tmp_path):
    store = SessionStore(tmp_path / "sessions.json")

    with ThreadPoolExecutor(max_workers=8) as executor:
        created = list(executor.map(lambda index: store.create(f"Chat {index}"), range(40)))

    persisted = store.list()
    assert len(created) == 40
    assert len(persisted) == 40
    assert {item["id"] for item in created} == {item["id"] for item in persisted}

