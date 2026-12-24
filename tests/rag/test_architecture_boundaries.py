"""Architecture boundary guardrails and error-handling contracts."""

from __future__ import annotations

import ast
import json
import logging
from pathlib import Path
from types import SimpleNamespace

from elden_rag.application.entry_detail_service import EntryDetailService


ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = ROOT / "src" / "elden_rag"
BOUNDARIES_PATH = ROOT / "config" / "rag" / "architecture-boundaries.json"


def _scan_cross_layer_edges(layers: tuple[str, ...], allowed: dict[str, set[str]]) -> dict[str, set[str]]:
    layer_set = set(layers)
    violations: dict[str, set[str]] = {}
    for py_file in sorted(SRC_ROOT.rglob("*.py")):
        rel = py_file.relative_to(SRC_ROOT).as_posix()
        parts = rel.split("/")
        if len(parts) < 2 or parts[0] not in layer_set:
            continue
        src_layer = parts[0]
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            mods: list[str] = []
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("elden_rag."):
                mods.append(node.module)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("elden_rag."):
                        mods.append(alias.name)
            for mod in mods:
                mp = mod.split(".")
                if len(mp) >= 2 and mp[1] in layer_set and mp[1] != src_layer:
                    dst_layer = mp[1]
                    if dst_layer not in allowed[src_layer]:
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
