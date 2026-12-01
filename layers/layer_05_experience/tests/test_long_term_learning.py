import pytest

from layers.layer_05_experience.long_term_learning import LongTermLearningStore, LongTermLearningStoreError
from layers.layer_05_experience.models import Task


def test_long_term_store_rebuilds_and_persists(tmp_path):
    path = tmp_path / "learning.json"
    store = LongTermLearningStore(path)
    tasks = [
        Task(id="1", user_request="a", target_language="python", selected_capability="CAP-002", status="success"),
        Task(id="2", user_request="b", target_language="python", selected_capability="CAP-002", status="failure", failure_category="routing"),
        Task(id="3", user_request="c", target_language="javascript", selected_capability="CAP-001", status="success"),
    ]
    data = store.rebuild(tasks)
    assert data["total_tasks"] == 3
    assert data["capabilities"]["CAP-002"]["uses"] == 2
    assert data["failure_patterns"]["routing"] == 1
    assert store.context()["total_tasks"] == 3

def test_corrupt_long_term_summary_is_preserved_and_rejected(tmp_path):
    path = tmp_path / "learning.json"
    original = "{not valid json"
    path.write_text(original, encoding="utf-8")
    store = LongTermLearningStore(path)

    with pytest.raises(LongTermLearningStoreError, match="invalid JSON"):
        store.context()

    assert path.read_text(encoding="utf-8") == original


def test_rebuild_recovers_derived_summary_without_reading_corrupt_file(tmp_path):
    path = tmp_path / "learning.json"
    path.write_text("{not valid json", encoding="utf-8")
    store = LongTermLearningStore(path)
    tasks = [
        Task(
            id="task-1",
            user_request="Review parser boundary conditions",
            target_language="python",
            selected_capability="CAP-003",
            status="success",
        )
    ]

    rebuilt = store.rebuild(tasks)

    assert rebuilt["total_tasks"] == 1
    assert store.context()["total_tasks"] == 1

def test_long_term_summary_rejects_valid_json_with_invalid_nested_schema(tmp_path):
    path = tmp_path / "learning.json"
    original = '{"schema_version": 1, "total_tasks": 2, "capabilities": []}'
    path.write_text(original, encoding="utf-8")
    store = LongTermLearningStore(path)

    with pytest.raises(LongTermLearningStoreError, match="capabilities"):
        store.context()

    assert path.read_text(encoding="utf-8") == original

