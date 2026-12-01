from __future__ import annotations

import pytest

from memory.personal_memory import PersonalMemoryStore


def test_explicit_memory_persists_and_is_searchable(tmp_path):
    path = tmp_path / "personal_memories.json"
    store = PersonalMemoryStore(path)
    saved = store.add(
        "Prefer free local Ollama models for Mia development.",
        category="preference",
        tags=["ollama", "local", "cost"],
    )

    reloaded = PersonalMemoryStore(path)
    results = reloaded.search("Mia Ollama local model")

    assert reloaded.count() == 1
    assert results[0]["id"] == saved["id"]
    assert results[0]["category"] == "preference"
    assert "ollama" in results[0]["tags"]


def test_duplicate_explicit_memory_updates_tags_instead_of_duplicating(tmp_path):
    store = PersonalMemoryStore(tmp_path / "memories.json")
    first = store.add("Use main branch by default.", category="workflow", tags=["git"])
    second = store.add("Use main branch by default.", category="workflow", tags=["main"])

    assert first["id"] == second["id"]
    assert store.count() == 1
    assert second["tags"] == ["git", "main"]


def test_memory_validation_and_delete(tmp_path):
    store = PersonalMemoryStore(tmp_path / "memories.json")

    with pytest.raises(ValueError):
        store.add("   ")
    with pytest.raises(ValueError):
        store.add("Something", category="unsupported")
    with pytest.raises(ValueError):
        store.add("x" * 1201)

    saved = store.add("Mia should use a persistent local memory.", category="project")
    assert store.delete(saved["id"]) is True
    assert store.delete(saved["id"]) is False
    assert store.search("persistent memory") == []


def test_search_ignores_generic_words_and_respects_limit(tmp_path):
    store = PersonalMemoryStore(tmp_path / "memories.json")
    store.add("RumiTech uses the Cloudflare platform.", category="project")
    store.add("Imaanly is a Flutter application.", category="project")

    assert store.search("and the please") == []
    assert len(store.search("project application Cloudflare Flutter", limit=1)) == 1

def test_only_explicit_remember_language_creates_a_personal_memory(tmp_path):
    store = PersonalMemoryStore(tmp_path / "personal_memories.json")

    assert store.save_explicit_chat_request("I prefer local Ollama models.") is None
    assert store.save_explicit_chat_request("Remind me to check the build tomorrow.") is None

    saved = store.save_explicit_chat_request(
        "Please remember that I prefer free local Ollama models for Mia."
    )

    assert saved is not None
    assert saved["category"] == "preference"
    assert saved["source"] == "explicit_chat_request"
    assert "ollama" in saved["tags"]
    assert store.count() == 1


def test_explicit_memory_store_rejects_credentials(tmp_path):
    store = PersonalMemoryStore(tmp_path / "personal_memories.json")
    with pytest.raises(ValueError, match="does not save passwords"):
        store.save_explicit_chat_request("Remember that my API key is abc123.")
    assert store.count() == 0

def test_corrupt_personal_memory_store_is_preserved_and_rejected(tmp_path):
    path = tmp_path / "personal_memories.json"
    original = "{not valid json"
    path.write_text(original, encoding="utf-8")
    store = PersonalMemoryStore(path)

    with pytest.raises(ValueError, match="invalid JSON"):
        store.add("This must not overwrite old data", category="fact")

    assert path.read_text(encoding="utf-8") == original

