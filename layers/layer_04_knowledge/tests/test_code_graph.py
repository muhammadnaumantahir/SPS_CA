from __future__ import annotations

from layers.layer_04_knowledge.code_graph import CodeKnowledgeGraph


def test_code_graph_indexes_symbols_imports_and_calls_incrementally(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "beta.py").write_text(
        "def parse_rows(source):\n    return source.splitlines()\n",
        encoding="utf-8",
    )
    (project / "alpha.py").write_text(
        "from beta import parse_rows\n\ndef run(source):\n    return parse_rows(source)\n",
        encoding="utf-8",
    )
    graph = CodeKnowledgeGraph(project, tmp_path / "graph.json")

    first = graph.refresh_and_search("parse_rows csv", current_file="alpha.py")

    assert first["summary"]["indexed_files"] == 2
    assert first["summary"]["nodes"] >= 4
    assert first["summary"]["edges"] >= 3
    assert any(match["path"] == "beta.py" for match in first["matches"])
    data = graph._load()
    assert any(edge["type"] == "imports" for edge in data["edges"])
    assert any(edge["type"] == "calls" for edge in data["edges"])

    unchanged = graph.refresh()
    assert unchanged["changed_files"] == 0

    (project / "beta.py").write_text(
        "def parse_rows(source):\n    return source.splitlines()\n\ndef parse_json(source):\n    return source\n",
        encoding="utf-8",
    )
    second = graph.refresh_and_search("parse_json")
    assert second["summary"]["changed_files"] == 1
    assert any(
        symbol["name"] == "parse_json"
        for match in second["matches"]
        for symbol in match["symbols"]
    )

    (project / "alpha.py").unlink()
    third = graph.refresh()
    assert third["removed_files"] == 1
    assert third["indexed_files"] == 1


def test_code_graph_supports_typescript_declarations_and_local_imports(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "helper.ts").write_text(
        "export function normalizeName(value: string) { return value.trim(); }\n",
        encoding="utf-8",
    )
    (project / "app.ts").write_text(
        "import { normalizeName } from './helper';\nexport const startApp = () => normalizeName(' Mia ');\n",
        encoding="utf-8",
    )
    graph = CodeKnowledgeGraph(project, tmp_path / "graph.json")

    result = graph.refresh_and_search("normalizeName", current_file="app.ts")
    data = graph._load()

    assert result["summary"]["indexed_files"] == 2
    assert any(symbol["name"] == "normalizeName" for match in result["matches"] for symbol in match["symbols"])
    assert any(edge["type"] == "imports" for edge in data["edges"])


def test_code_graph_skips_generated_and_oversized_directories(tmp_path):
    project = tmp_path / "project"
    (project / "node_modules").mkdir(parents=True)
    (project / "runtime").mkdir()
    (project / "src").mkdir()
    (project / "node_modules" / "dependency.js").write_text("export function hidden() {}", encoding="utf-8")
    (project / "runtime" / "cache.py").write_text("def private_runtime(): pass", encoding="utf-8")
    (project / "src" / "visible.py").write_text("def visible(): return True", encoding="utf-8")
    graph = CodeKnowledgeGraph(project, tmp_path / "graph.json")

    result = graph.refresh()

    assert result["indexed_files"] == 1
    assert "src/visible.py" in graph._load()["files"]
