"""Incremental local source-code knowledge graph for SPS Layer 4.

The index records files, declared symbols, imports and lightweight call edges.
It is intentionally dependency-free and never executes indexed source code.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import posixpath
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


_SOURCE_SUFFIXES = {".py", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".java", ".go", ".cs"}
_IGNORED_DIRS = {
    ".git", ".venv", "venv", "env", "node_modules", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", ".tox", ".nox", "build", "dist", "target",
    "coverage", "htmlcov", "runtime", ".next", ".dart_tool", "vendor", "secrets", "credentials", ".ssh", "private", "artifacts",
}
_MAX_SOURCE_BYTES = 2_000_000
_IDENTIFIER_RE = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
_GENERIC_SYMBOL_RE = re.compile(
    r"(?m)^\s*(?:(?:export|default|public|private|protected|static|async|abstract|final)\s+)*"
    r"(?:function|class|interface|type|enum|const|let|var|def|func)\s+([A-Za-z_$][A-Za-z0-9_$]*)"
)
_GENERIC_IMPORT_RE = re.compile(
    r"""(?:from\s+["']([^"']+)["']|import\s+["']([^"']+)["']|require\(\s*["']([^"']+)["']\s*\))"""
)


class _PythonSymbols(ast.NodeVisitor):
    def __init__(self) -> None:
        self.symbols: list[dict[str, Any]] = []
        self.imports: list[str] = []
        self.calls: list[str] = []
        self.scope: list[str] = []

    def _visit_scope(self, node: ast.AST, name: str, kind: str) -> None:
        qualified = ".".join([*self.scope, name])
        self.symbols.append({
            "name": name,
            "qualified_name": qualified,
            "kind": kind,
            "line": int(getattr(node, "lineno", 0)),
        })
        self.scope.append(name)
        self.generic_visit(node)
        self.scope.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._visit_scope(node, node.name, "function" if not self.scope else "method")

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._visit_scope(node, node.name, "function" if not self.scope else "method")

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._visit_scope(node, node.name, "class")

    def visit_Import(self, node: ast.Import) -> None:
        self.imports.extend(alias.name for alias in node.names)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        prefix = "." * int(node.level or 0)
        if node.module:
            prefix += node.module
        if prefix:
            self.imports.append(prefix)

    def visit_Call(self, node: ast.Call) -> None:
        function = node.func
        if isinstance(function, ast.Name):
            self.calls.append(function.id)
        elif isinstance(function, ast.Attribute):
            self.calls.append(function.attr)
        self.generic_visit(node)


class CodeKnowledgeGraph:
    """Maintain a bounded, persistent graph for a local source tree."""

    SCHEMA_VERSION = 1

    def __init__(
        self,
        root: str | Path,
        store_path: str | Path,
        *,
        max_files: int = 1200,
        max_matches: int = 12,
    ) -> None:
        self.root = Path(root).resolve()
        self.store_path = Path(store_path)
        self.max_files = max(1, int(max_files))
        self.max_matches = min(max(int(max_matches), 1), 30)
        self._lock = threading.RLock()

    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.store_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {"schema_version": self.SCHEMA_VERSION, "files": {}, "nodes": [], "edges": []}
        if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
            return {"schema_version": self.SCHEMA_VERSION, "files": {}, "nodes": [], "edges": []}
        data.setdefault("nodes", [])
        data.setdefault("edges", [])
        return data

    def _save(self, data: dict[str, Any]) -> None:
        self.store_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.store_path.with_suffix(self.store_path.suffix + ".tmp")
        temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        temporary.replace(self.store_path)

    @staticmethod
    def _language(path: Path) -> str:
        return {
            ".py": "python", ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript",
            ".cjs": "javascript", ".ts": "typescript", ".tsx": "typescript", ".java": "java",
            ".go": "go", ".cs": "csharp",
        }.get(path.suffix.lower(), "unknown")

    def _source_paths(self) -> list[Path]:
        if not self.root.is_dir():
            raise FileNotFoundError(f"Code-graph root does not exist: {self.root}")
        found: list[Path] = []
        for current, dirs, filenames in os.walk(self.root):
            dirs[:] = sorted(
                name for name in dirs
                if name not in _IGNORED_DIRS and not name.startswith(".")
            )
            for filename in filenames:
                path = Path(current) / filename
                if path.suffix.lower() not in _SOURCE_SUFFIXES or path.is_symlink():
                    continue
                try:
                    if path.stat().st_size <= _MAX_SOURCE_BYTES:
                        found.append(path)
                except OSError:
                    continue
                if len(found) >= self.max_files:
                    return sorted(found)
        return sorted(found)

    @staticmethod
    def _parse(path: Path, source: str) -> dict[str, Any]:
        language = CodeKnowledgeGraph._language(path)
        symbols: list[dict[str, Any]] = []
        imports: list[str] = []
        calls: list[str] = []
        if language == "python":
            try:
                tree = ast.parse(source, filename=str(path))
                visitor = _PythonSymbols()
                visitor.visit(tree)
                symbols = visitor.symbols
                imports = visitor.imports
                calls = visitor.calls
            except (SyntaxError, ValueError, TypeError):
                # Keep a file node for incomplete/editing buffers; do not execute it.
                pass
        else:
            symbols = [
                {
                    "name": match.group(1),
                    "qualified_name": match.group(1),
                    "kind": "declaration",
                    "line": source.count("\n", 0, match.start()) + 1,
                }
                for match in _GENERIC_SYMBOL_RE.finditer(source)
            ]
            for match in _GENERIC_IMPORT_RE.finditer(source):
                imports.append(next((value for value in match.groups() if value), ""))
            imports = [item for item in imports if item]
        unique_symbols: dict[str, dict[str, Any]] = {}
        for symbol in symbols:
            unique_symbols[str(symbol["qualified_name"])] = symbol
        return {
            "language": language,
            "symbols": list(unique_symbols.values())[:300],
            "imports": list(dict.fromkeys(imports))[:150],
            "calls": list(dict.fromkeys(calls))[:300],
        }

    @staticmethod
    def _module_candidates(import_name: str, *, from_path: str = "") -> list[str]:
        value = (import_name or "").strip().replace("\\", "/")
        if not value or value.startswith(("http://", "https://", "node:", "@")):
            return []
        extensions = (".py", ".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".java", ".go", ".cs")
        if value.startswith(("./", "../")):
            value = posixpath.normpath(posixpath.join(posixpath.dirname(from_path), value))
        elif value.startswith("."):
            level = len(value) - len(value.lstrip("."))
            module_name = value[level:].replace(".", "/")
            base = posixpath.dirname(from_path)
            for _ in range(max(level - 1, 0)):
                base = posixpath.dirname(base)
            value = posixpath.normpath(posixpath.join(base, module_name or "."))
        elif not any(value.endswith(ext) for ext in extensions):
            value = value.replace(".", "/")
        if not value or value == ".." or value.startswith("../"):
            return []
        if any(value.endswith(ext) for ext in extensions):
            return [value]
        return [value + ext for ext in extensions] + [value + "/__init__.py", value + "/index.js", value + "/index.ts"]

    def _build_graph(self, files: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
        nodes: list[dict[str, Any]] = []
        edges: list[dict[str, str]] = []
        module_ids: dict[str, str] = {}
        symbols_by_name: dict[str, list[str]] = {}

        for relative, record in sorted(files.items()):
            module_id = "file:" + relative
            module_ids[relative] = module_id
            nodes.append({
                "id": module_id,
                "kind": "file",
                "name": relative,
                "path": relative,
                "language": record.get("language", "unknown"),
            })
            for symbol in record.get("symbols", []):
                if len(nodes) >= 50000:
                    break
                qualified = str(symbol.get("qualified_name") or symbol.get("name") or "")
                symbol_id = f"symbol:{relative}::{qualified}"
                nodes.append({
                    "id": symbol_id,
                    "kind": str(symbol.get("kind", "symbol")),
                    "name": str(symbol.get("name", "")),
                    "qualified_name": qualified,
                    "path": relative,
                    "line": int(symbol.get("line", 0)),
                    "language": record.get("language", "unknown"),
                })
                if len(edges) < 100000:
                    edges.append({"source": module_id, "target": symbol_id, "type": "defines"})
                symbols_by_name.setdefault(str(symbol.get("name", "")), []).append(symbol_id)

        for relative, record in sorted(files.items()):
            source_id = module_ids[relative]
            for import_name in record.get("imports", []):
                for candidate in self._module_candidates(str(import_name), from_path=relative):
                    if candidate in module_ids:
                        if len(edges) < 100000:
                            edges.append({"source": source_id, "target": module_ids[candidate], "type": "imports"})
                        break
            for call_name in record.get("calls", []):
                if len(edges) >= 100000:
                    break
                targets = symbols_by_name.get(str(call_name), [])
                for target in targets[:3]:
                    if target != source_id and len(edges) < 100000:
                        edges.append({"source": source_id, "target": target, "type": "calls"})
        return nodes, edges

    def refresh(self) -> dict[str, Any]:
        """Incrementally index added/changed/deleted source files."""
        with self._lock:
            data = self._load()
            known = data.get("files", {})
            current_paths = self._source_paths()
            current: set[str] = set()
            changed = 0
            removed = 0
            for path in current_paths:
                try:
                    file_stat = path.stat()
                except OSError:
                    continue
                relative = path.relative_to(self.root).as_posix()
                current.add(relative)
                previous = known.get(relative, {})
                if previous.get("size") == file_stat.st_size and previous.get("mtime_ns") == file_stat.st_mtime_ns:
                    continue
                try:
                    source_bytes = path.read_bytes()
                except OSError:
                    continue
                digest = hashlib.sha256(source_bytes).hexdigest()
                if previous.get("sha256") == digest:
                    previous["mtime_ns"] = file_stat.st_mtime_ns
                    continue
                source = source_bytes.decode("utf-8", errors="replace")
                parsed = self._parse(path, source)
                known[relative] = {
                    "sha256": digest,
                    "size": len(source_bytes),
                    "mtime_ns": file_stat.st_mtime_ns,
                    "language": parsed["language"],
                    "symbols": parsed["symbols"],
                    "imports": parsed["imports"],
                    "calls": parsed["calls"],
                    "indexed_at": datetime.now(timezone.utc).isoformat(),
                }
                changed += 1
            # When the scan hits its configured cap, avoid deleting entries
            # that may simply be beyond the current traversal window.
            if len(current_paths) < self.max_files:
                for obsolete in set(known) - current:
                    del known[obsolete]
                    removed += 1
            nodes, edges = self._build_graph(known)
            data.update({
                "schema_version": self.SCHEMA_VERSION,
                "root": str(self.root),
                "files": known,
                "nodes": nodes,
                "edges": edges,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            })
            self._save(data)
            return {
                "indexed_files": len(known),
                "symbols": sum(len(item.get("symbols", [])) for item in known.values()),
                "nodes": len(nodes),
                "edges": len(edges),
                "changed_files": changed,
                "removed_files": removed,
                "updated_at": data["updated_at"],
            }

    def search(self, query: str, *, current_file: str = "", limit: int | None = None) -> dict[str, Any]:
        """Find source files/symbols relevant to a natural-language task."""
        with self._lock:
            data = self._load()
            files = data.get("files", {})
            terms = {
                token.lower() for token in _IDENTIFIER_RE.findall(query or "")
                if len(token) >= 3
            }
            terms.update(
                token.lower() for token in re.findall(r"[A-Za-z0-9_]{3,}", query or "")
                if len(token) >= 3
            )
            current = (current_file or "").replace("\\", "/")
            while current.startswith("./"):
                current = current[2:]
            ranked: list[tuple[float, dict[str, Any]]] = []
            for relative, record in files.items():
                symbols = record.get("symbols", [])
                names = [relative, *(str(item.get("name", "")) for item in symbols),
                         *(str(item.get("qualified_name", "")) for item in symbols)]
                searchable = " ".join(names).lower()
                hits = [term for term in terms if term in searchable]
                if not hits and current and relative != current:
                    continue
                score = float(len(hits))
                if current and (relative == current or relative.endswith("/" + current)):
                    score += 4.0
                if hits:
                    score += len(set(hits)) / max(len(terms), 1)
                if score <= 0:
                    continue
                ranked.append((score, {
                    "path": relative,
                    "language": record.get("language", "unknown"),
                    "matched_terms": sorted(set(hits)),
                    "symbols": [
                        {
                            "name": item.get("name"),
                            "qualified_name": item.get("qualified_name"),
                            "kind": item.get("kind"),
                            "line": item.get("line"),
                        }
                        for item in symbols
                        if any(term in str(item.get("name", "")).lower() for term in terms)
                    ][:20],
                    "imports": list(record.get("imports", []))[:20],
                }))
            ranked.sort(key=lambda item: (item[0], item[1]["path"]), reverse=True)
            take = self.max_matches if limit is None else min(max(int(limit), 1), self.max_matches)
            matches = [item for _, item in ranked[:take]]
            return {
                "summary": {
                    "indexed_files": len(files),
                    "nodes": len(data.get("nodes", [])),
                    "edges": len(data.get("edges", [])),
                    "updated_at": data.get("updated_at"),
                },
                "matches": matches,
            }

    def refresh_and_search(self, query: str, *, current_file: str = "", limit: int | None = None) -> dict[str, Any]:
        summary = self.refresh()
        result = self.search(query, current_file=current_file, limit=limit)
        result["summary"].update(summary)
        return result


__all__ = ["CodeKnowledgeGraph"]
