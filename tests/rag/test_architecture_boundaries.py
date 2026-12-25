"""Architecture boundary guardrails and error-handling contracts."""

from __future__ import annotations

import ast
from collections.abc import Iterator
from graphlib import TopologicalSorter
from importlib.util import resolve_name
import json
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

from elden_rag.application.entry_detail_service import EntryDetailService


ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = ROOT / "src" / "elden_rag"
BOUNDARIES_PATH = ROOT / "config" / "rag" / "architecture-boundaries.json"


@pytest.mark.parametrize("statement, destination", [
    ("from ..storage.repository import ReadOnlyRepository", "elden_rag.storage.repository"),
    ("from .. import storage as persistence", "elden_rag.storage"),
    ("from elden_rag import storage", "elden_rag.storage"),
    ("import elden_rag.storage as storage", "elden_rag.storage"),
    ("__import__('elden_rag.storage')", "elden_rag.storage"),
    ("from importlib import import_module as load\nload('elden_rag.storage.repository')",
     "elden_rag.storage.repository"),
    ("import importlib as lib\nlib.import_module('..storage', __package__)", "elden_rag.storage"),
    ("from . import equipment", None),
])
def test_scanner_resolves_imports_by_package(tmp_path, statement, destination):
    domain = tmp_path / "domain"
    domain.mkdir()
    (domain / "__init__.py").write_text(statement, encoding="utf-8")
    layers = ("domain", "storage")
    found = _scan_cross_layer_edges(layers, {k: set() for k in layers}, root=tmp_path)
    assert found == ({"domain->storage": {f"domain/__init__.py -> {destination}"}} if destination else {})


def test_nested_package_imports_cannot_bypass_the_boundary(tmp_path):
    folder = tmp_path / "domain" / "nested"
    folder.mkdir(parents=True)
    (folder / "item.py").write_text("from ... import storage, retrieval as r", encoding="utf-8")
    layers = ("domain", "storage", "retrieval")
    assert _scan_cross_layer_edges(layers, {k: set() for k in layers}, root=tmp_path) == {
        f"domain->{layer}": {f"domain/nested/item.py -> elden_rag.{layer}"}
        for layer in ("storage", "retrieval")
    }


@pytest.mark.parametrize("statement", [
    "from pathlib import Path as P\nP('tmp').read_bytes()",
    "import sqlite3 as sql",
    "open('test')",
    "from os import getenv",
    "from urllib.request import urlopen",
    "from urllib import request as network",
    "from http import client",
    "from builtins import input as read",
    "from io import FileIO as reader",
    "import httpx2",
    "from importlib import import_module as load\nload(module_name)",
    "__import__(module_name)",
])
def test_domain_io_detection(statement):
    assert _domain_io(ast.parse(statement))


def test_domain_does_not_perform_io():
    violations = {
        path.relative_to(SRC_ROOT).as_posix(): issues
        for path in (SRC_ROOT / "domain").rglob("*.py")
        if (issues := _domain_io(ast.parse(path.read_text(encoding="utf-8"))))
    }
    assert not violations, violations


def test_in_memory_operations_remain_available_to_domain():
    assert not _domain_io(ast.parse("from urllib.parse import urlsplit\nfrom io import BytesIO"))


def test_declared_layer_graph_is_complete_and_acyclic():
    config = json.loads(BOUNDARIES_PATH.read_text(encoding="utf-8"))
    layers = set(config["layers"])
    assert layers == {p.name for p in SRC_ROOT.iterdir() if (p / "__init__.py").is_file()}
    uncovered = [
        path.relative_to(SRC_ROOT).as_posix() for path in SRC_ROOT.rglob("*.py")
        if path != SRC_ROOT / "__init__.py" and path.relative_to(SRC_ROOT).parts[0] not in layers
    ]
    assert not uncovered, f"Modules outside the configured layer graph: {uncovered}"
    allowed = config["allowed_dependencies"]
    assert allowed.keys() == layers
    assert not allowed["domain"]
    for layer, dependencies in allowed.items():
        assert set(dependencies) <= layers - {layer}
        assert len(dependencies) == len(set(dependencies))
    assert set(TopologicalSorter(allowed).static_order()) == layers
    for key, item in config["registered_legacy_exceptions"].items():
        source, target = key.split("->")
        assert source != "domain" and target not in allowed[source]
        assert item["rationale"].strip() and item["removal_condition"].strip()


def test_convergence_normalization_does_not_construct_databases():
    from elden_rag.evaluation.build.convergence import ConvergenceDetailBuilder
    from elden_rag.ingest import convergence

    assert not hasattr(convergence, "ConvergenceDetailBuilder")
    assert ConvergenceDetailBuilder.__module__ == "elden_rag.evaluation.build.convergence"


def test_answer_runtime_composition_and_legacy_exports_are_identical():
    from elden_rag.answering import runtime
    from elden_rag.application import answer_runtime

    assert runtime.AnswerRuntime.__module__ == "elden_rag.answering.runtime"
    for name in answer_runtime.__all__:
        assert getattr(runtime, name) is getattr(answer_runtime, name)


def test_offline_benchmarks_have_only_evaluation_entry_points():
    from elden_rag.evaluation.fts_benchmark import run_fts_benchmark
    from elden_rag.evaluation.fuzzy_benchmark import run_fuzzy_benchmark
    from elden_rag.evaluation.retrieval_benchmark import run_retriever_benchmark

    assert all(callable(run) for run in (run_fts_benchmark, run_fuzzy_benchmark, run_retriever_benchmark))
    for layer in ("storage", "retrieval"):
        assert not list((SRC_ROOT / layer).glob("*benchmark*.py"))


def _imports(tree: ast.AST, package: str) -> Iterator[str]:
    loaders = {"__import__"}
    libraries = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
            libraries.update(alias.asname or alias.name for alias in node.names if alias.name == "importlib")
        elif isinstance(node, ast.ImportFrom):
            module = resolve_name("." * node.level + (node.module or ""), package)
            if module == "elden_rag":
                yield from (f"{module}.{alias.name}" for alias in node.names)
            else:
                yield module
            if module in {"importlib", "builtins"}:
                loaders.update(
                    alias.asname or alias.name for alias in node.names
                    if alias.name in {"import_module", "__import__"}
                )
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        function = node.func
        direct = isinstance(function, ast.Name) and function.id in loaders
        qualified = (
            isinstance(function, ast.Attribute) and function.attr == "import_module"
            and isinstance(function.value, ast.Name) and function.value.id in libraries
        )
        if not (direct or qualified):
            continue
        literal = node.args[0]
        if isinstance(literal, ast.Constant) and isinstance(literal.value, str):
            yield resolve_name(literal.value, package)


def _domain_io(tree: ast.AST) -> list[str]:
    forbidden = {
        "os", "pathlib", "sqlite3", "socket", "subprocess", "requests", "httpx",
        "shutil", "tempfile", "urllib.request", "http.client", "httpx2", "importlib",
        "builtins.open", "builtins.input", "builtins.print", "builtins.__import__", "io.FileIO",
        "elden_rag.config",
    }
    issues = [
        module for module in _imports(tree, "elden_rag.domain")
        if any(module == name or module.startswith(name + ".") for name in forbidden)
    ]
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in {"open", "input", "print", "__import__"}:
                issues.append(f"{node.func.id} at line {node.lineno}")
            if isinstance(node.func, ast.Attribute) and node.func.attr in {
                "open", "read_bytes", "read_text", "write_bytes", "write_text", "urlopen",
                "__import__", "FileIO",
            }:
                issues.append(f"{node.func.attr} at line {node.lineno}")
        if isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                qualified = f"{node.module}.{alias.name}"
                if qualified == "io.open" or qualified in forbidden:
                    issues.append(f"{qualified} at line {node.lineno}")
    return issues


def _scan_cross_layer_edges(
    layers: tuple[str, ...], allowed: dict[str, set[str]], *, root: Path = SRC_ROOT,
) -> dict[str, set[str]]:
    layer_set = set(layers)
    violations: dict[str, set[str]] = {}
    for py_file in sorted(root.rglob("*.py")):
        rel = py_file.relative_to(root).as_posix()
        parts = rel.split("/")
        if len(parts) < 2 or parts[0] not in layer_set:
            continue
        src_layer = parts[0]
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        package = ".".join(("elden_rag", *parts[:-1]))
        for mod in _imports(tree, package):
            mp = mod.split(".")
            if len(mp) < 2 or mp[0] != "elden_rag" or mp[1] not in layer_set:
                continue
            dst_layer = mp[1]
            if dst_layer != src_layer and dst_layer not in allowed[src_layer]:
                edge_key = f"{src_layer}->{dst_layer}"
                violations.setdefault(edge_key, set()).add(f"{rel} -> {mod}")
    return violations


def test_domain_layer_has_zero_cross_layer_imports() -> None:
    cfg = json.loads(BOUNDARIES_PATH.read_text(encoding="utf-8"))
    layers = tuple(cfg["layers"])
    allowed = {k: set(v) for k, v in cfg["allowed_dependencies"].items()}
    violations = _scan_cross_layer_edges(layers, allowed)
    domain_edges = {k: sorted(v) for k, v in violations.items() if k.startswith("domain->")}
    assert domain_edges == {}, f"domain must stay I/O-free with zero cross-layer imports: {domain_edges}"


def test_no_unregistered_cross_layer_dependencies_added() -> None:
    cfg = json.loads(BOUNDARIES_PATH.read_text(encoding="utf-8"))
    layers = tuple(cfg["layers"])
    allowed = {k: set(v) for k, v in cfg["allowed_dependencies"].items()}
    registered = {
        edge_key: set(entry["edges"])
        for edge_key, entry in cfg["registered_legacy_exceptions"].items()
    }
    actual = _scan_cross_layer_edges(layers, allowed)
    stale = {
        key: sorted(missing)
        for key, edges in registered.items()
        if (missing := edges - actual.get(key, set()))
    }
    assert not stale, f"Remove obsolete architecture exceptions: {stale}"
    for key, edges in registered.items():
        assert edges and len(edges) == len(cfg["registered_legacy_exceptions"][key]["edges"])
    unregistered: dict[str, list[str]] = {}
    for edge_key, edges in actual.items():
        diff = sorted(edges - registered.get(edge_key, set()))
        if diff:
            unregistered[edge_key] = diff
    assert unregistered == {}, (
        "New unregistered cross-layer dependency detected. "
        "Move shared contracts into domain/ or invert dependencies instead of adding new reverse edges: "
        f"{unregistered}"
    )


def test_location_disambiguation_does_not_cache_transient_read_errors(caplog) -> None:
    attempts = {"count": 0}

    def flaky_iter_entities():
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise RuntimeError("transient sqlite read error")
        return iter(
            [
                {
                    "entity_id": "er:place:1",
                    "entity_type": "location",
                    "name_zh": "测试废墟",
                    "name_en": "Test Ruins",
                }
            ]
        )

    repo = SimpleNamespace(
        public_only=False,
        iter_entities=flaky_iter_entities,
        iter_enrichments=lambda kind=None: iter(()),
    )
    search_service = SimpleNamespace(
        repository=repo,
        build_id="test-build",
        profile="local-full",
        serving_dataset_id="eldenring",
    )
    svc = EntryDetailService(search_service)

    with caplog.at_level(logging.WARNING, logger="elden_rag.application.entry_detail_service"):
        first = svc._location_disambiguation()
    assert first == ({}, {})
    assert svc._location_disambiguation_cache is None
    assert any("location_disambiguation" in rec.message and "RuntimeError" in rec.message for rec in caplog.records)

    second = svc._location_disambiguation()
    assert attempts["count"] == 2
    assert svc._location_disambiguation_cache is not None
    assert second == svc._location_disambiguation_cache
