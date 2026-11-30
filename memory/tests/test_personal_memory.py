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
